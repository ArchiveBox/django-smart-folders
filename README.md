# django-smart-folders

[![Tests](https://github.com/ArchiveBox/django-smart-folders/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/ArchiveBox/django-smart-folders/actions/workflows/tests.yml)
![Django 5.2+](https://img.shields.io/badge/Django-5.2%2B-306998?logo=django&logoColor=white)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-306998?logo=python&logoColor=white)

📂 **Turn a saved search into a folder that automatically shows matching records.**

- Organize records manually or by rule.
- Combine folders or exclude their contents.
- Sort results and limit how many appear.
- Preview matches before saving changes.

![A saved author rule selects four books in the catalog](https://raw.githubusercontent.com/ArchiveBox/django-smart-folders/main/docs/images/books.png)

1. **Install**

   ```sh
   uv add git+https://github.com/ArchiveBox/django-smart-folders.git
   ```

2. **`settings.py` · Rule editor and preview**

   ```python
   INSTALLED_APPS += ["django_rules_engine", "django_smart_folders"]
   ```

3. **`catalog/models.py` · [Complete example](https://github.com/ArchiveBox/django-smart-folders/blob/main/tests/catalog/models.py)**

   ```python
   from uuid import uuid4
   from django.db import models
   from django_smart_folders.models import RuleQuery, SmartFolderMixin


   class Folder(SmartFolderMixin, models.Model):
       rule_query = "catalog.models.BookQuery"
       id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
       name = models.CharField(max_length=100)
       parent = models.ForeignKey("self", null=True, blank=True, related_name="children", on_delete=models.SET_NULL)
       position = models.PositiveIntegerField(default=0)
       rules = models.JSONField(null=True, blank=True)


   class Book(models.Model):
       folder = models.ForeignKey(Folder, null=True, blank=True, on_delete=models.SET_NULL)
       title = models.CharField(max_length=200)
       author = models.CharField(max_length=100)

       def __str__(self):
           return self.title


   class BookQuery(RuleQuery):
       model = Book
       field_names = ("author", "title")
       default_sort = "title"
   ```

4. **Django shell · Save a filter and read its matches**

   ```python
   from catalog.models import Book, BookQuery, Folder

   folder = Folder(
       name="Jane Austen",
       rules={
           "field": "author",
           "lookup": "exact",
           "value": "Jane Austen",
       },
   )
   folder.full_clean()
   folder.save()
   books = Book.objects.filter(BookQuery().folder(folder.pk)).order_by(*BookQuery.ordering(folder))
   ```

5. **`catalog/admin.py` · [Editor and preview](https://github.com/ArchiveBox/django-smart-folders/blob/main/tests/templates/books.html)**

   ```python
   from django.contrib import admin
   from django_smart_folders.admin import SmartFolderAdminMixin
   from .models import Book, Folder


   @admin.register(Folder)
   class FolderAdmin(SmartFolderAdminMixin, admin.ModelAdmin):
       pass


   admin.site.register(Book)
   ```

- **[Edit the rules](https://github.com/ArchiveBox/django-smart-folders/blob/main/tests/urls.py)** and [preview the matches](https://github.com/ArchiveBox/django-smart-folders/blob/main/tests/templates/books.html) before replacing a saved filter.
![Previewing a title filter before saving the changes](https://raw.githubusercontent.com/ArchiveBox/django-smart-folders/main/docs/images/preview.png)

- **Manual folder** · `rules=None` selects records assigned through the `folder` field.
- **Parent folder** · `CHILDREN_RULES` combines matches from child folders.
- **Ordering** · `sort="-title"` reverses the title order. `sort="?"` gives the same shuffle across pages of the same folder.

```python
from django_smart_folders.models import CHILDREN_RULES

classics = Folder(name="Classics", rules={**CHILDREN_RULES, "sort": "title", "limit": 20})
classics.full_clean()
classics.save()
folder.parent = classics
folder.full_clean()
folder.save()
```

![The rule editor and matching books at phone width](https://raw.githubusercontent.com/ArchiveBox/django-smart-folders/main/docs/images/mobile.png)

[Django Q objects](https://docs.djangoproject.com/en/5.2/topics/db/queries/#complex-lookups-with-q-objects) · [django-rules-engine](https://github.com/ArchiveBox/django-rules-engine) · [django-record-picker](https://github.com/ArchiveBox/django-record-picker) · [django-abx-search](https://github.com/ArchiveBox/django-abx-search) · [ArchiveBox folder admin](https://github.com/ArchiveBox/ArchiveBox/blob/dev/archivebox/core/admin_folders.py)

## API Reference

[`rules/`](#rules) · [`window.SmartFolderPreview`](#windowsmartfolderpreview) · [`SmartFolderAdminMixin`](#smartfolderadminmixin) · [`SmartFolderMixin`](#smartfoldermixin) · [`RuleQuery`](#rulequery)

### `rules/`

[SmartFolderAdminMixin](https://github.com/ArchiveBox/django-smart-folders/blob/main/django_smart_folders/admin.py) registers this route under the folder
admin. Use the URL name `admin:<app_label>_<model_name>_rules` with the app and model names.
GET with `folder_id` loads the saved rules and field choices. POST the draft as JSON text in
`rules` with a CSRF token to preview it. Include `folder_id` when editing an existing folder.

### `window.SmartFolderPreview`

Set `data-rules-url` on the [form](https://github.com/ArchiveBox/django-smart-folders/blob/main/tests/templates/books.html) to the route above. Call
`window.SmartFolderPreview(form, matches, editor)` with the results element and the rule editor.
Call the returned function when the draft changes. The [preview](https://github.com/ArchiveBox/django-smart-folders/blob/main/django_smart_folders/static/django_smart_folders/preview.js)
reads the form’s `rules` input, cancels an older request and replaces the displayed matches. For a long
search, **Continue preview** resumes where the previous request stopped.

### `SmartFolderAdminMixin`

[`from django_smart_folders.admin import SmartFolderAdminMixin`](https://github.com/ArchiveBox/django-smart-folders/blob/main/django_smart_folders/admin.py#L71)

```python
class SmartFolderAdminMixin:
    def get_urls(self): ...

    def search_rule_related(self, queryset, query, fields): ...

    def rule_related_label(self, obj, fields): ...

    def rule_context(self, current): ...

    def preview_queryset(self, request, record_admin, using): ...

    def preview_row(self, obj): ...

    def rule_schema(self, request): ...

    def preview_rules(self, request): ...
```

Add this mixin to the folder admin to expose the `rules/` endpoint. Register the record model in the same
admin site.

The editor uses GET to read field choices and POST to preview a draft against records the user may
see. It returns up to six matches without saving the draft. Pass the returned `next` token as
`after` to continue.

#### `SmartFolderAdminMixin.preview_queryset`

```python
def preview_queryset(self, request, record_admin, using): ...
```

Choose records the current user may preview. By default, the record admin supplies its filtered queryset.

#### `SmartFolderAdminMixin.preview_row`

```python
def preview_row(self, obj): ...
```

Return the preview data for one record. Override this method to add fields beyond its ID and display name.

### `SmartFolderMixin`

[`from django_smart_folders.models import SmartFolderMixin`](https://github.com/ArchiveBox/django-smart-folders/blob/main/django_smart_folders/models.py#L26)

```python
class SmartFolderMixin(TreeMixin):
    def clean(self): ...

    @property
    def is_smart(self): ...

    @property
    def is_container(self): ...
```

Add this mixin to a folder model with a nullable `rules` JSON field and a `parent` relation with
`related_name="children"`. Set `rule_query` to the dotted path of the [`RuleQuery`](#rulequery) subclass.

The form saves filters in `rules`. Django checks the folder tree and references during model
validation. Call `full_clean()` before saving outside a form. A folder with `rules=None` uses direct
record assignments.

#### `SmartFolderMixin.clean`

```python
def clean(self): ...
```

Validate the folder tree and saved rules. Call `full_clean()` before saving a folder outside a Django form.

#### `SmartFolderMixin.is_smart`

```python
@property
def is_smart(self): ...
```

True when the folder has a saved filter.

#### `SmartFolderMixin.is_container`

```python
@property
def is_container(self): ...
```

True when the folder uses `CHILDREN_RULES` to combine its children. It may also specify a sort order or limit.

### `RuleQuery`

[`from django_smart_folders.models import RuleQuery`](https://github.com/ArchiveBox/django-smart-folders/blob/main/django_smart_folders/models.py#L71)

```python
class RuleQuery(django_rules_engine.RuleQuery):
    @classmethod
    def model_fields(cls): ...

    @classmethod
    def schema(cls): ...

    @staticmethod
    def viewer_only(rules): ...

    @classmethod
    def viewer_query(cls, rules, viewer=None): ...

    @classmethod
    def filter_viewer(cls, queryset, rules, viewer=None): ...

    def __init__(self, folders=None, *, validate=False, freeze_limits=False, scope=None): ...

    @cached_property
    def folders(self): ...

    @cached_property
    def children(self): ...

    @classmethod
    def sort_fields(cls): ...

    @classmethod
    def ordering(cls, folder): ...

    def limit(self, folder, query): ...

    def folder(self, folder_id, stack=()): ...

    def named_folders(self, value, stack, *, public=False): ...

    def compile(self, rules, stack=(), **context): ...

    def public_folders(self, folders) -> Iterable: ...

    def search_predicate(self, scope, query, stack) -> Q | bool: ...

    @classmethod
    def filter_query(cls, queryset, query) -> models.QuerySet | None: ...

    def compile_node(self, node, build, depth, *, stack=(), **context): ...

    def compile_field(self, name, lookup, value, *, stack=()): ...
```

Subclass this for a record model with a [`folder`](#rulequeryfolder) foreign key. Set `model` and `field_names` to choose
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

#### `RuleQuery.schema`

```python
@classmethod
def schema(cls): ...
```

List the fields and comparisons available to the rule editor, including folder membership.
The editor can request a schema before a compiler exists. Cache
only field descriptions, never an instance or its visible records.

#### `RuleQuery.ordering`

```python
@classmethod
def ordering(cls, folder): ...
```

Return arguments for `order_by()` using the saved sort and a primary key to break ties. Use `?` for a repeatable shuffle.

#### `RuleQuery.folder`

```python
def folder(self, folder_id, stack=()): ...
```

Return a Django `Q` condition for records in a folder, including its saved limit. Missing folders match no records.

#### `RuleQuery.compile`

```python
def compile(self, rules, stack=(), **context): ...
```

Validate a rule or group of rules and return a Django `Q` condition. Use this to try a filter before saving a folder.
A viewer can be the only condition on a new folder. Never interpret
a missing viewer or an empty draft as a match for the whole library.

#### `RuleQuery.search_predicate`

```python
def search_predicate(self, scope, query, stack) -> Q | bool: ...
```

Override this method to support free-text rules. Return a Django `Q` condition that applies the search within `scope`.
A free-text expression needs the application's own search semantics.
Reject unconfigured queries rather than broadening a saved selection.
