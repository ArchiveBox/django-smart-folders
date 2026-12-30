# django-smart-folders

[![Tests](https://github.com/ArchiveBox/django-smart-folders/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/ArchiveBox/django-smart-folders/actions/workflows/tests.yml)
![Django 5.2+](https://img.shields.io/badge/Django-5.2%2B-306998?logo=django&logoColor=white)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-306998?logo=python&logoColor=white)

📂 A smart folder saves a filter. When someone opens it, Django finds the records that match now. Parent folders can combine their children, and editors can preview a rule before saving it.

![A saved author rule selects four books in the catalog](docs/images/books.png)

1. **Install**

   ```sh
   uv add git+https://github.com/ArchiveBox/django-smart-folders.git
   ```

2. **`catalog/models.py` · [Complete example](tests/catalog/models.py)**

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

4. **`catalog/admin.py` · [Editor and preview](tests/templates/books.html)**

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

![Previewing a title filter before saving the changes](docs/images/preview.png)

```mermaid
flowchart LR
    A["Saved rules"] --> B["Django filter"] --> C["Sort and limit"] --> D["Matching records"]
```

![The rule editor and matching books at phone width](docs/images/mobile.png)

[Django Q objects](https://docs.djangoproject.com/en/5.2/topics/db/queries/#complex-lookups-with-q-objects) · [django-rule-query](https://github.com/ArchiveBox/django-rule-query) · [django-record-picker](https://github.com/ArchiveBox/django-record-picker) · [django-queryset-pagination](https://github.com/ArchiveBox/django-queryset-pagination) · [django-search-query-language](https://github.com/ArchiveBox/django-search-query-language)
