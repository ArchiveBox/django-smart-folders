# django-smart-folders

[![Tests](https://github.com/ArchiveBox/django-smart-folders/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/ArchiveBox/django-smart-folders/actions/workflows/tests.yml)
![Django 5.2+](https://img.shields.io/badge/Django-5.2%2B-306998?logo=django&logoColor=white)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-306998?logo=python&logoColor=white)

📂 **Turn a search people repeat into a folder they can open.** A smart folder stores a filter and shows the records that match it now. Add a book by Jane Austen and it appears in her folder the next time a reader opens it.

- **Mix manual and automatic folders.** Assign records directly, select them by rules, or combine everything in child folders.
- **Reuse a selection.** Include or exclude another folder in a rule. Find folders by name, ID or a path like `Classics / Jane Austen`.
- **Sort and limit results.** Keep the 20 newest invoices in a folder, or use a repeatable shuffle for a reading list.
- **Try edits before saving.** Preview up to six matches from records the editor can see. Django validates the rules and checks for circular folder references.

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

- **Editor** · The [catalog form](https://github.com/ArchiveBox/django-smart-folders/blob/main/tests/urls.py) saves the rules. The [template](https://github.com/ArchiveBox/django-smart-folders/blob/main/tests/templates/books.html) loads `rules.js` and `preview.js` to edit them and preview a draft separately.
- **Preview** · `GET /admin/catalog/folder/rules/` returns the available fields and comparisons. POST a draft to see what would change. Here a title filter replaces the saved author condition.

![Previewing a title filter before saving the changes](https://raw.githubusercontent.com/ArchiveBox/django-smart-folders/main/docs/images/preview.png)

- **Manual folder** · `rules=None` selects records assigned through the `folder` field.
- **Parent folder** · `CHILDREN_RULES` combines the children’s current matches. Each child keeps its own sort and limit.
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
admin. Use the URL name `admin:<app_label>_<model_name>_rules` with your app and model names.
GET with `folder_id` loads the saved rules and field choices. POST the draft as JSON text in
`rules` with a CSRF token to preview it. Include `folder_id` when editing an existing folder.

### `window.SmartFolderPreview`

Set `data-rules-url` on the [form](https://github.com/ArchiveBox/django-smart-folders/blob/main/tests/templates/books.html) to the route above. Call
`window.SmartFolderPreview(form, matches, editor)` with the results element and the rule editor.
Call the returned function when the draft changes. The [preview](https://github.com/ArchiveBox/django-smart-folders/blob/main/django_smart_folders/static/django_smart_folders/preview.js)
reads the form’s `rules` input, cancels an older request and replaces the displayed matches. For a long search, **Continue preview** resumes where the previous request stopped.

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

- **Search text** · Override `search_predicate(scope, query, stack)` to combine your app’s text search with the saved field rules.
- **Bulk changes** · `freeze_limits=True` keeps a limited folder from pulling in more records as the selected ones move out.
- **Folder links** · `BookQuery().named_folders("Classics / Jane Austen", ())` builds a condition for `Book.objects.filter()`.

`RuleQuery(folders=None, *, validate=False, freeze_limits=False, scope=None)`
