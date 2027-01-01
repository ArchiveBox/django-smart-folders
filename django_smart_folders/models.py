from collections.abc import Iterable
from functools import cached_property, lru_cache
from typing import ClassVar

import django_rules_engine
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import F, Q, Value
from django.db.models.functions import MD5, Cast, Concat
from django.utils.module_loading import import_string
from django_abx_search.language import Term, literal_pattern
from django_record_picker.models import TreeMixin

CHILDREN_RULES = {"field": "folder", "lookup": "in_children", "value": "self"}
OPERATORS = {
    **django_rules_engine.OPERATORS,
    "in_folder": "is in folder",
    "not_in_folder": "is not in folder",
    "in_children": "is in children of",
}


NEGATIVE_LOOKUPS = {**django_rules_engine.NEGATIVE_LOOKUPS, "not_in_folder": "in_folder"}


class SmartFolderMixin(TreeMixin):
    """Add this mixin to a folder model with a nullable `rules` JSON field and a `parent` relation with
    `related_name="children"`. Set `rule_query` to the dotted path of the `RuleQuery` subclass.

    The form saves filters in `rules`. Django checks the folder tree and references during model
    validation. Call `full_clean()` before saving outside a form. A folder with `rules=None` uses direct
    record assignments.
    """

    def clean(self):
        """Validate the folder tree and saved rules. Call `full_clean()` before saving a folder outside a Django form."""
        super().clean()
        if self.has_cycle():
            raise ValidationError({"parent": "Folders cannot contain a cycle."})

        if not self._state.adding:
            previous = type(self).objects.filter(pk=self.pk).values("rules").first()
            if previous and (previous["rules"] is None) != (self.rules is None):
                raise ValidationError({"rules": "Folder type cannot be changed."})
        # The record model can only declare its foreign key after its folder
        # model exists. Resolve the compiler after both have been registered.
        RuleQuery = import_string(self.rule_query)

        folders = {str(folder.pk): folder for folder in type(self).objects.all()}
        folders[str(self.pk)] = self
        compiler = RuleQuery(folders.values(), validate=True)
        for folder in folders.values():
            compiler.folder(folder.pk)
        if self.pk is not None and self.children.exists() and not self.is_container:
            raise ValidationError({"rules": "A parent folder selects its children."})

    @property
    def is_smart(self):
        """True when the folder has a saved filter."""
        return self.rules is not None

    @property
    def is_container(self):
        """True when the folder uses `CHILDREN_RULES` to combine its children. It may also specify a sort order or limit."""
        return (
            self.rules is not None
            and {key: value for key, value in self.rules.items() if key not in {"limit", "sort", "viewer"}} == CHILDREN_RULES
        )


class RuleQuery(django_rules_engine.RuleQuery):
    """Subclass this for a record model with a `folder` foreign key. Set `model` and `field_names` to choose
    searchable fields.

    Create an instance when a user opens a folder. Pass `folder(folder_id)` to `filter()` and unpack
    `ordering(folder)` into `order_by()`. The instance caches conditions for referenced folders, so
    create a fresh one after editing rules.

    - **Search text** · Override `search_predicate(scope, query, stack)` to combine text search with the saved
      field rules.
    - **Bulk changes** · `freeze_limits=True` keeps a limited folder from pulling in more records as the selected
      ones move out.
    - **Folder links** · `BookQuery().named_folders("Classics / Jane Austen", ())` builds a condition for
      `Book.objects.filter()`.
    """

    field_names = ()
    field_options: ClassVar[dict] = {}
    default_sort = None
    viewers = staticmethod(dict)

    @classmethod
    @lru_cache
    def model_fields(cls):
        return django_rules_engine.model_fields(cls.model, cls.field_names, **cls.field_options)

    @classmethod
    @lru_cache
    def schema(cls):
        """List the fields and comparisons available to the rule editor, including folder membership.
        The editor can request a schema before a compiler exists. Cache
        only field descriptions, never an instance or its visible records.
        """
        return [
            {
                "name": "folder",
                "label": "Folder",
                "type": "folder",
                "operators": ["in_folder", "not_in_folder", "in_children"],
                "choices": [],
                "units": [],
            },
            *(
                django_rules_engine.field_spec(cls.model, name, field)
                for name, (field, _) in cls.model_fields().items()
                if name != "folder"
            ),
        ]

    @staticmethod
    def viewer_only(rules):
        return isinstance(rules, dict) and "viewer" in rules and not rules.keys() & {"query", "field", "op"}

    @classmethod
    def viewer_query(cls, rules, viewer=None):
        if viewer is None:
            viewer = rules.get("viewer") if isinstance(rules, dict) else None
        if not isinstance(viewer, str):
            return ""
        return cls.viewers().get(viewer, {}).get("query", "")

    @classmethod
    def filter_viewer(cls, queryset, rules, viewer=None):
        # Layer the viewer over the folder's own (possibly limited) selection.
        # Never splice it into the editable expression or its nested OR groups.
        query = cls.viewer_query(rules, viewer)
        if not query or query == rules.get("query") or cls.viewer_only(rules):
            return queryset
        filtered = cls.filter_query(queryset, query)
        return filtered if filtered is not None else queryset.none()

    def __init__(self, folders=None, *, validate=False, freeze_limits=False, scope=None):
        self.fields = self.model_fields()
        self.scope = scope
        self._folders = folders
        self.validate = validate
        self.freeze_limits = freeze_limits
        self.cache = {}
        self.specs = {spec["name"]: spec for spec in self.schema()}

    @cached_property
    def folders(self):
        # Most searches use only record fields. Load the tree
        # only if a condition actually references folder membership.
        Folder = self.model._meta.get_field("folder").related_model

        return {str(f.pk): f for f in (self._folders if self._folders is not None else Folder.objects.all())}

    @cached_property
    def children(self):
        children = {}
        for folder in self.folders.values():
            children.setdefault(str(folder.parent_id), []).append(folder)
        return children

    @classmethod
    @lru_cache
    def sort_fields(cls):
        return {
            field.name: str(field.verbose_name).capitalize()
            for field in cls.model._meta.concrete_fields
            if not field.is_relation and not isinstance(field, (models.JSONField, models.BinaryField))
        }

    @classmethod
    def ordering(cls, folder):
        """Return arguments for `order_by()` using the saved sort and a primary key to break ties. Use `?` for a repeatable shuffle."""
        sort = (folder.rules or {}).get("sort", cls.default_sort or cls.model._meta.pk.name)
        if sort == "?":
            # Stable shuffle: pagination, exports and bulk moves see the same set.
            return [MD5(Concat(Cast("pk", models.CharField()), Value(str(folder.pk)))).asc(), "pk"]
        if not isinstance(sort, str) or sort.removeprefix("-") not in cls.sort_fields():
            raise ValidationError("Choose a supported sort field.")
        field, descending = sort.removeprefix("-"), sort.startswith("-")
        order = sort
        if cls.model._meta.get_field(field).null:
            order = F(field).desc(nulls_last=True) if descending else F(field).asc(nulls_last=True)
        return [order, "-pk" if descending else "pk"]

    def limit(self, folder, query):
        ordering = self.ordering(folder)
        limit = folder.rules.get("limit")
        if limit is None:
            return query
        if type(limit) is not int or not 1 <= limit <= 2**63 - 1:
            raise ValidationError("Limit must be a positive whole number, or blank.")
        if self.validate:
            return query
        matches = self.model.objects.filter(query).order_by(*ordering)
        if not self.freeze_limits:
            # Keep the saved sort and limit inside the membership subquery.
            # Otherwise each page, count and nested rule binds the whole
            # playlist again before applying the user's filters and sort.
            return Q(pk__in=matches.values("pk")[:limit])
        if limit <= 1000:
            from django_abx_search.pagination.paginators import queryset_page

            # Reuse the bounded order-index probe for small playlists, avoiding
            # a full sort of a large folder before applying its limit.
            ids = queryset_page(
                matches.values_list("pk", flat=True),
                base_queryset=self.model.objects.values_list("pk", flat=True),
                start=0,
                size=limit,
            )
            return Q(pk__in=ids)
        # Freeze a scalar boundary before writes so a limited folder cannot
        # refill and move more than the initially selected set. No ID list/lock.
        first = ordering[0]
        expression = F(first.lstrip("-")) if isinstance(first, str) else first.expression
        descending = first.startswith("-") if isinstance(first, str) else first.descending
        matches = matches.alias(_folder_order=expression)
        boundary = list(matches.annotate(_value=expression).values_list("_value", "pk")[limit - 1 : limit])
        if not boundary:
            return query
        value, pk = boundary[0]
        comparison = "gte" if descending else "lte"
        cutoff = Q(_folder_order=value, **{f"pk__{comparison}": pk})
        cutoff |= Q(_folder_order__isnull=False) if value is None else Q(**{f"_folder_order__{'gt' if descending else 'lt'}": value})
        return Q(pk__in=matches.filter(cutoff).order_by().values("pk"))

    def folder(self, folder_id, stack=()):
        """Return a Django `Q` condition for records in a folder, including its saved limit. Missing folders match no records."""
        key = str(folder_id)
        if len(stack) > 64:
            raise ValidationError("Use at most 64 levels of folder references.")
        if key in stack:
            raise ValidationError("Smart folder rules cannot contain a cycle.")
        if key in self.cache:
            return self.cache[key]
        folder = self.folders.get(key)
        if folder is None:
            return Q(pk__in=[])
        children = self.children.get(key, ())
        if folder.is_smart:
            query = self.compile(folder.rules, (*stack, key))
        else:
            query = Q(folder_id=folder.pk)
        # Validate the future union before nesting a folder. Its old membership
        # remains readable while the independently committed move is in progress.
        if children and not folder.is_container:
            for child in children:
                query |= self.folder(child.pk, (*stack, key))
        if folder.is_smart:
            query = self.limit(folder, query)
        self.cache[key] = query
        return query

    def named_folders(self, value, stack, *, public=False):
        by_id = {folder.pk: folder for folder in self.folders.values()}
        candidates = self.public_folders(by_id.values()) if public else by_id.values()
        pattern = literal_pattern(value)
        if isinstance(value, Term):
            value = value.value
        result = Q(pk__in=[])
        for folder in candidates:
            # An ancestor in a breadcrumb is not an extra match. A parent's
            # rules and limit determine which descendants belong to that folder.
            matches = str(folder.pk) == value or pattern.search(folder.name)
            if not matches and " / " in value:
                label = " / ".join(folder.path_parts(by_id))
                matches = any(match.end() > len(label) - len(folder.name) for match in pattern.finditer(label))
            if matches:
                result |= self.folder(folder.pk, stack)
        return result

    def compile(self, rules, stack=(), **context):
        """Validate a rule or group of rules and return a Django `Q` condition. Use this to try a filter before saving a folder.
        A viewer can be the only condition on a new folder. Never interpret
        a missing viewer or an empty draft as a match for the whole library.
        """
        if self.viewer_only(rules):
            if viewer_query := self.viewer_query(rules):
                return super().compile({"query": viewer_query}, stack=stack, **context)
            if isinstance(rules["viewer"], str) and rules["viewer"] not in self.viewers():
                return Q(pk__in=[])
        return super().compile(rules, stack=stack, **context)

    def public_folders(self, folders) -> Iterable:
        # Publication is optional. Restrict public lookups to explicit grants.
        return ()

    def search_predicate(self, scope, query, stack) -> Q | bool:
        """Override this method to support free-text rules. Return a Django `Q` condition that applies the search within `scope`.
        A free-text expression needs the application's own search semantics.
        Reject unconfigured queries rather than broadening a saved selection.
        """
        raise ValidationError("Choose a supported model field and comparison.")

    @classmethod
    def filter_query(cls, queryset, query) -> models.QuerySet | None:
        return queryset.filter(cls(scope=queryset).search_predicate(queryset, query, ()))

    def compile_node(self, node, build, depth, *, stack=(), **context):
        if "query" not in node:
            return super().compile_node(node, build, depth, stack=stack, **context)

        try:
            if not isinstance(node["query"], str) or not node["query"].strip():
                raise ValueError("Enter a search expression.")
            # Stored builder conditions intersect the search, so matching
            # peers must also satisfy those conditions before grouping.
            scope = self.scope if self.scope is not None else self.model.objects.all()
            advanced = None
            if "field" in node or "op" in node:
                advanced = build({key: value for key, value in node.items() if key != "query"}, depth)
                scope = scope.filter(advanced)
            query = self.search_predicate(scope, node["query"], stack)
        except (ValueError, OverflowError, RecursionError) as error:
            raise ValidationError(str(error)) from error
        # Historical rule trees stay in their typed, lossless representation.
        # Adding search intersects the entire tree, including a negated root.
        if advanced is not None:
            query &= advanced
        return query

    def compile_field(self, name, lookup, value, *, stack=()):
        if name != "folder":
            return super().compile_field(name, lookup, value)
        negative = lookup in NEGATIVE_LOOKUPS
        lookup = NEGATIVE_LOOKUPS.get(lookup, lookup)
        if lookup == "in_children":
            parent = stack[-1] if value == "self" and stack else str(value)
            if parent not in self.folders and self.validate:
                raise ValidationError("Choose an existing parent folder.")
            result = Q(pk__in=[])
            physical, pending, visited = [], [parent], set()
            while pending:
                key = pending.pop()
                if key in visited:
                    raise ValidationError("Folders cannot contain a cycle.")
                visited.add(key)
                # Include any remaining source rows during a partial move.
                children = self.children.get(key, ())
                if key in self.folders and (self.folders[key].is_container or children):
                    physical.append(key)
                for child in children:
                    if child.is_container and not child.rules.get("limit"):
                        pending.append(str(child.pk))
                    elif child.is_smart:
                        result |= self.folder(child.pk, stack)
                    else:
                        physical.append(str(child.pk))
            result |= Q(folder_id__in=physical)
        else:
            if value != "*" and str(value) not in self.folders and self.validate:
                raise ValidationError("Choose an existing folder or ANY.")
            if value == "*":
                result, negative = Q(folder__isnull=negative), False
            else:
                result = self.folder(value, stack)
        return ~result if negative else result
