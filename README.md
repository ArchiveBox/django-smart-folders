# django-smart-folders

[![Tests](https://github.com/ArchiveBox/django-smart-folders/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/ArchiveBox/django-smart-folders/actions/workflows/tests.yml)
![Django 5.2+](https://img.shields.io/badge/Django-5.2%2B-306998?logo=django&logoColor=white)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-306998?logo=python&logoColor=white)

📂 A smart folder saves a filter. When someone opens it, Django finds the records that match now. Parent folders can combine their children, and editors can preview a rule before saving it.

![A saved author rule selects four books in the catalog](https://raw.githubusercontent.com/ArchiveBox/django-smart-folders/main/docs/images/books.png)

1. **Install**

   ```sh
   uv add git+https://github.com/ArchiveBox/django-smart-folders.git
   ```

2. **`catalog/models.py` · [Complete example](https://github.com/ArchiveBox/django-smart-folders/blob/main/tests/catalog/models.py)**

   ```python
   from django.db import models
   from django_smart_folders.models import RuleQuery, SmartFolderMixin


   class Folder(SmartFolderMixin, models.Model):
       rule_query = "catalog.models.BookQuery"
       name = models.CharField(max_length=100)
       parent = models.ForeignKey("self", null=True, blank=True, related_name="children", on_delete=models.SET_NULL)
       position = models.PositiveIntegerField(default=0)
       rules = models.JSONField(null=True, blank=True)


   class Book(models.Model):
       folder = models.ForeignKey(Folder, null=True, on_delete=models.SET_NULL)
       title = models.CharField(max_length=200)
       author = models.CharField(max_length=100)


   class BookQuery(RuleQuery):
       model = Book
       field_names = ("author", "title")
       default_sort = "title"
   ```

3. **Django shell**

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

4. **`catalog/admin.py` · [Editor and preview](https://github.com/ArchiveBox/django-smart-folders/blob/main/tests/templates/books.html)**

   ```python
   from django.contrib import admin
   from django_smart_folders.admin import SmartFolderAdminMixin
   from .models import Book, Folder


   @admin.register(Folder)
   class FolderAdmin(SmartFolderAdminMixin, admin.ModelAdmin):
       pass


   admin.site.register(Book)
   ```

- **Preview** · `GET /admin/catalog/folder/rules/` returns the field schema. A POST with `rules` as JSON text returns up to six matches. Send `next` as `after` to continue.
- **Membership** · `rules=None` uses the stored folder assignment. `CHILDREN_RULES` combines child folders.
- **Ordering** · `sort` chooses a field, `-` reverses it and `limit` caps membership.

![Previewing a title filter before saving the changes](https://raw.githubusercontent.com/ArchiveBox/django-smart-folders/main/docs/images/preview.png)

```mermaid
flowchart LR
    A["Saved rules"] --> B["Django filter"] --> C["Sort and limit"] --> D["Matching records"]
```

![The rule editor and matching books at phone width](https://raw.githubusercontent.com/ArchiveBox/django-smart-folders/main/docs/images/mobile.png)

[Django Q objects](https://docs.djangoproject.com/en/5.2/topics/db/queries/#complex-lookups-with-q-objects) · [django-rules-engine](https://github.com/ArchiveBox/django-rules-engine) · [django-record-picker](https://github.com/ArchiveBox/django-record-picker) · [django-abx-search](https://github.com/ArchiveBox/django-abx-search)

## API Reference

[`rules/`](#rules) · [`window.SmartFolderPreview`](#windowsmartfolderpreview) · [`SmartFolderAdminMixin`](#smartfolderadminmixin) · [`SmartFolderMixin`](#smartfoldermixin) · [`RuleQuery`](#rulequery)

### `rules/`

[SmartFolderAdminMixin](https://github.com/ArchiveBox/django-smart-folders/blob/main/django_smart_folders/admin.py) registers this route under the folder
admin. Use the URL name `admin:<app_label>_<model_name>_rules` with your app and model names.
GET with `folder_id` loads the saved rules and field choices. POST the draft as JSON text in
`rules` with a CSRF token to preview it. Include `folder_id` when editing an existing folder.

### `window.SmartFolderPreview`

Set `data-rules-url` on the [form](https://github.com/ArchiveBox/django-smart-folders/blob/main/tests/templates/books.html) to the route above. Call
`window.SmartFolderPreview(form, matches, editor)` with the results element and the rule editor.
Call the returned function when the draft changes. The [preview](https://github.com/ArchiveBox/django-smart-folders/blob/main/django_smart_folders/static/django_smart_folders/preview.js)
reads the form’s `rules` input, cancels an older request and replaces the displayed matches.

### `SmartFolderAdminMixin`

[`from django_smart_folders.admin import SmartFolderAdminMixin`](https://github.com/ArchiveBox/django-smart-folders/blob/main/django_smart_folders/admin.py#L71)

Add this mixin to your folder admin to expose the `rules/` endpoint. Register the record model in the same admin site.

The editor uses GET to read field choices and POST to preview a draft against records the user may
see. It returns up to six matches without saving the draft. Pass the returned `next` token as
`after` to continue.

### `SmartFolderMixin`

[`from django_smart_folders.models import SmartFolderMixin`](https://github.com/ArchiveBox/django-smart-folders/blob/main/django_smart_folders/models.py#L26)

Add this mixin to a folder model with a nullable `rules` JSON field and a `parent` relation with
`related_name="children"`. Set `rule_query` to the dotted path of your [`RuleQuery`](#rulequery) subclass.

Your form saves filters in `rules`. Django checks the folder tree and references during model
validation. Call `full_clean()` before saving outside a form. A folder with `rules=None` uses direct
record assignments.

### `RuleQuery`

[`from django_smart_folders.models import RuleQuery`](https://github.com/ArchiveBox/django-smart-folders/blob/main/django_smart_folders/models.py#L71)

Subclass this for a record model with a `folder` foreign key. Set `model` and `field_names` to choose searchable fields.

Create an instance when a user opens a folder. Pass `folder(folder_id)` to `filter()` and unpack
`ordering(folder)` into `order_by()`. The instance caches conditions for referenced folders, so
create a fresh one after editing rules.

`RuleQuery(folders=None, *, validate=False, freeze_limits=False, scope=None)`
