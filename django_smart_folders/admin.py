import json
from html import unescape
from time import monotonic
from typing import ClassVar

from django.apps import apps
from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import OperationalError, router
from django.db.models import Exists, OuterRef, Q
from django.http import HttpResponseNotAllowed, JsonResponse
from django.shortcuts import get_object_or_404
from django.urls import path
from django.utils.module_loading import import_string
from django_abx_search.pagination.db import preview_query_budget, preview_timed_out

from .models import OPERATORS

RELATED_LOOKUPS = {"exact", "not_exact", "in", "not_in"}


def _preview_page(base, matches, ordering, size, after=None, shown=()):
    using = base.db
    if after is None:
        # Selective indexes can prove a sparse or empty result much faster than
        # walking the library in display order. Bound the initial sort so a slow
        # plan cannot consume the entire interactive preview budget.
        try:
            with preview_query_budget(using, 90):
                return list(matches.order_by(*ordering).values_list("pk", flat=True)[:size]), None
        except OperationalError as error:
            if not preview_timed_out(error):
                raise

    # Evaluate the exact predicate only for the next ordered candidate window.
    # Counting candidates (including non-matches) lets the next request resume
    # after this window without counting or sorting the entire matching scope.
    ordered = base.order_by(*ordering)
    candidate = matches.filter(pk=OuterRef("pk"))
    candidate.query._candidate_row = True
    deadline = monotonic() + 0.15
    offset, window = after or (0, 1024)
    start_offset = offset
    while True:
        candidates = ordered.values("pk")[offset : offset + window]
        probe = ordered.filter(pk__in=candidates).annotate(_matches=Exists(candidate))
        try:
            milliseconds = max(1, round((deadline - monotonic()) * 1000))
            with preview_query_budget(using, milliseconds):
                rows = list(probe.values_list("pk", "_matches"))
        except OperationalError as error:
            if not preview_timed_out(error):
                raise
            # A later window may have had only a few milliseconds left. Give
            # it a fresh request, reducing it only if a full budget was spent.
            if offset == start_offset:
                if window <= 64:
                    raise
                window //= 2
            return [], (offset, window)
        # New records can shift offsets between requests. Repeated rows do
        # not use up the draft's remaining preview slots.
        ids = [pk for pk, matched in rows if matched and str(pk) not in shown][:size]
        offset += len(rows)
        if len(ids) == size or len(rows) < window:
            return ids, None
        if ids or monotonic() >= deadline:
            return ids, (offset, window)


class SmartFolderAdminMixin:
    """Add this mixin to the folder admin to expose the `rules/` endpoint. Register the record model in the same
    admin site.

    The editor uses GET to read field choices and POST to preview a draft against records the user may
    see. It returns up to six matches without saving the draft. Pass the returned `next` token as
    `after` to continue.
    """

    related_choices: ClassVar = {}
    preview_fields = ()
    preview_key = "results"

    def get_urls(self):
        opts = self.model._meta
        return [
            path("rules/", self.admin_site.admin_view(self.rule_schema), name=f"{opts.app_label}_{opts.model_name}_rules"),
            *super().get_urls(),
        ]

    def search_rule_related(self, queryset, query, fields):
        search = Q()
        for field in fields:
            search |= Q(**{f"{field}__icontains": query})
        return queryset.filter(search)

    def rule_related_label(self, obj, fields):
        return str(getattr(obj, fields[0]) or "")

    def rule_context(self, current):
        return {}

    def preview_queryset(self, request, record_admin, using):
        """Choose records the current user may preview. By default, the record admin supplies its filtered queryset."""
        return record_admin.get_queryset(request).using(using)

    def preview_row(self, obj):
        """Return the preview data for one record. Override this method to add fields beyond its ID and display name."""
        return {"id": obj.pk, "name": str(obj)}

    def _rule_related_admin(self, request, model_label):
        if model_label not in self.related_choices:
            return None
        model = apps.get_model(model_label)
        if not self.admin_site.is_registered(model):
            return None
        related_admin = self.admin_site.get_model_admin(model)
        return related_admin if related_admin.has_view_or_change_permission(request) else None

    def _rule_related_values(self, request, model_label, related_admin, *, query=None, selected=()):
        fields = self.related_choices[model_label]
        queryset = related_admin.get_queryset(request).order_by()
        if query is None:
            pk = queryset.model._meta.pk
            cleaned = []
            for value in selected[:100]:
                try:
                    cleaned.append(pk.to_python(value))
                except (ValidationError, ValueError, TypeError):
                    continue
            queryset = queryset.filter(pk__in=cleaned)
        else:
            queryset = self.search_rule_related(queryset, query, fields).order_by(fields[0], "pk")

        visible = [obj for obj in queryset[: 100 if query is None else 20] if related_admin.has_view_or_change_permission(request, obj)]
        if model_label == self.model._meta.label_lower:
            return self.model.picker_choices(visible, visible=self.get_queryset(request))
        return [{"id": obj.pk, "name": unescape(self.rule_related_label(obj, fields))} for obj in visible]

    def rule_schema(self, request):
        RuleQuery = import_string(self.model.rule_query)

        if request.method == "POST":
            return self.preview_rules(request)
        if request.method != "GET":
            return HttpResponseNotAllowed(["GET", "POST"])
        if not self.has_view_or_change_permission(request):
            raise PermissionDenied
        fields = RuleQuery.schema()
        # Derive targets from existing RuleQuery paths, never from a model name
        # supplied by the browser. Related ModelAdmin scoping still applies.
        model_admins = {}
        for label in {field.get("related_model") for field in fields}:
            if related_admin := self._rule_related_admin(request, label):
                model_admins[label] = related_admin
        if path := request.GET.get("related_field"):
            field = next((field for field in fields if field["name"] == path), None)
            label = field.get("related_model") if field else None
            if label not in model_admins:
                raise PermissionDenied
            query = request.GET.get("q", "").strip()[:100]
            return JsonResponse({"choices": self._rule_related_values(request, label, model_admins[label], query=query)})

        current = None
        if folder_id := request.GET.get("folder_id"):
            try:
                current = self.get_queryset(request).select_related("parent").filter(pk=self.model._meta.pk.to_python(folder_id)).first()
            except (ValidationError, ValueError):
                return JsonResponse({"error": "Invalid folder."}, status=400)
        if current and not self.has_view_or_change_permission(request, current):
            raise PermissionDenied
        # One query per relation type for saved selections, not one per chip.
        relations = {field["name"]: field["related_model"] for field in fields if field.get("related_model") in model_admins}
        saved = {}
        pending = [current.rules] if current and current.rules else []
        for _ in range(100):
            if not pending:
                break
            node = pending.pop()
            if not isinstance(node, dict):
                continue
            if isinstance(node.get("rules"), list):
                pending.extend(node["rules"][:2])
            elif node.get("lookup") in RELATED_LOOKUPS and (label := relations.get(node.get("field"))):
                value = node.get("value")
                saved.setdefault(label, []).extend(value[:100] if isinstance(value, list) else [value])
            elif (
                node.get("field") == "folder"
                and node.get("value") not in (None, "*", "self")
                and self.model._meta.label_lower in model_admins
            ):
                saved.setdefault(self.model._meta.label_lower, []).append(node["value"])
        selected = {
            label: self._rule_related_values(
                request,
                label,
                model_admins[label],
                selected=list(dict.fromkeys(str(value) for value in values)),
            )
            for label, values in saved.items()
        }
        parent_choice = None
        if current and current.parent_id and getattr(current, "parent_visible", True):
            parent_choice = self.model.picker_choices([current.parent], visible=self.get_queryset(request))[0]
        return JsonResponse(
            {
                **self.rule_context(current),
                "fields": fields,
                "related_selected": selected,
                "related_fields": relations,
                "sort_fields": RuleQuery.sort_fields(),
                "viewers": {name: {"title": view["title"], "query": view["query"]} for name, view in RuleQuery.viewers().items()},
                "operators": OPERATORS,
                "parent_choice": parent_choice,
                "rules": current.rules if current else None,
                "container": current.is_container if current else False,
                "can_delete": bool(current and self.has_delete_permission(request, current)),
            },
        )

    def preview_rules(self, request):
        RuleQuery = import_string(self.model.rule_query)

        record_admin = self.admin_site.get_model_admin(RuleQuery.model)
        if not record_admin.has_view_or_change_permission(request):
            raise PermissionDenied
        try:
            raw_id = request.POST.get("folder_id")
            folder_id = self.model._meta.pk.to_python(raw_id) if raw_id else None
            raw_parent = request.POST.get("parent")
            parent_id = self.model._meta.pk.to_python(raw_parent) if raw_parent else None
            serialized = request.POST.get("rules", "")
            if not 0 < len(serialized) <= 16_384:
                raise ValueError
            rules = json.loads(serialized)
            if not isinstance(rules, dict) or not rules:
                raise ValueError
        except (ValidationError, ValueError, RecursionError):
            return JsonResponse({"error": "Invalid rules."}, status=400)

        # An unsaved folder's stable shuffle is seeded by its ID. Carry that
        # ID and the remaining row allowance across this exact draft's pages.
        salt = f"folder-preview:{request.user.pk}:{folder_id}:{parent_id}:{serialized}"
        window, shown, draft_id = None, [], None
        if after := request.POST.get("after"):
            try:
                window, shown, draft_id = signing.loads(after, salt=salt)
            except signing.BadSignature:
                return JsonResponse({"error": "Invalid preview cursor."}, status=400)
        folder = get_object_or_404(self.get_queryset(request), pk=folder_id) if folder_id else self.model(parent_id=parent_id)
        if draft_id and not folder_id:
            folder.pk = self.model._meta.pk.to_python(draft_id)
        allowed = self.has_change_permission(request, folder) if folder_id else self.has_add_permission(request)
        if not allowed:
            raise PermissionDenied
        folder.rules = rules
        using = router.db_for_read(RuleQuery.model)
        try:
            with preview_query_budget(using):
                folders = {str(item.pk): item for item in self.get_queryset(request)}
                folders[str(folder.pk)] = folder
                validator = RuleQuery(folders.values(), validate=True)
                validator.folder(folder.pk)
                ordering = RuleQuery.ordering(folder)
                size = min(rules.get("limit", 6), 6) - len(shown)
                # Only a viewer filtering the limited selection needs the
                # original boundary. Otherwise the top six matches suffice.
                if not RuleQuery.viewer_query(rules):
                    folder.rules = {key: value for key, value in rules.items() if key != "limit"}
                base = self.preview_queryset(request, record_admin, using)
                compiler = RuleQuery(folders.values(), scope=base)
                matches = RuleQuery.filter_viewer(base.filter(compiler.folder(folder.pk)), rules)
            ids, window = _preview_page(base, matches, ordering, size, window, shown)
            rows = base.only(*self.preview_fields).in_bulk(ids) if self.preview_fields else base.in_bulk(ids)
        except (TypeError, ValidationError) as error:
            return JsonResponse({"error": " ".join(error.messages) if isinstance(error, ValidationError) else "Invalid rules."}, status=400)
        except OperationalError as error:
            if not preview_timed_out(error):
                raise
            return JsonResponse({"error": "Preview timed out."}, status=503)
        shown.extend(str(pk) for pk in ids if pk in rows)
        return JsonResponse(
            {
                "next": signing.dumps([window, shown, str(folder.pk) if folder.pk is not None else None], salt=salt) if window else "",
                self.preview_key: [self.preview_row(rows[pk]) for pk in ids if pk in rows],
            },
        )
