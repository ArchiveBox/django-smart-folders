from uuid import uuid4

from django.db import models

from django_smart_folders.models import RuleQuery, SmartFolderMixin


class Folder(SmartFolderMixin, models.Model):
    rule_query = "catalog.models.BookQuery"
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    name = models.CharField(max_length=100)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="children")
    position = models.PositiveIntegerField(default=0)
    rules = models.JSONField(null=True, blank=True)

    def __str__(self):
        return self.name


class Book(models.Model):
    folder = models.ForeignKey(Folder, null=True, blank=True, on_delete=models.SET_NULL)
    title = models.CharField(max_length=200, db_index=True)
    author = models.CharField(max_length=100, db_index=True)
    language = models.CharField(max_length=2)

    def __str__(self):
        return self.title


class BookQuery(RuleQuery):
    model = Book
    field_names = ("author", "title", "language")
    default_sort = "title"


def load_books():
    # Project Gutenberg's catalog (https://www.gutenberg.org/cache/epub/feeds/pg_catalog.csv)
    # gives each edition a stable number. Keep the records here so CI can run offline.
    Book.objects.bulk_create(
        [
            Book(pk=number, title=title, author=author, language=language)
            for number, title, author, language in [
                (11, "Alice's Adventures in Wonderland", "Lewis Carroll", "en"),
                (35, "The Time Machine", "H. G. Wells", "en"),
                (36, "The War of the Worlds", "H. G. Wells", "en"),
                (74, "The Adventures of Tom Sawyer", "Mark Twain", "en"),
                (98, "A Tale of Two Cities", "Charles Dickens", "en"),
                (105, "Persuasion", "Jane Austen", "en"),
                (139, "The Lost World", "Arthur Conan Doyle", "en"),
                (158, "Emma", "Jane Austen", "en"),
                (159, "The Island of Doctor Moreau", "H. G. Wells", "en"),
                (161, "Sense and Sensibility", "Jane Austen", "en"),
                (345, "Dracula", "Bram Stoker", "en"),
                (730, "Oliver Twist", "Charles Dickens", "en"),
                (766, "David Copperfield", "Charles Dickens", "en"),
                (1342, "Pride and Prejudice", "Jane Austen", "en"),
                (1400, "Great Expectations", "Charles Dickens", "en"),
                (1661, "The Adventures of Sherlock Holmes", "Arthur Conan Doyle", "en"),
                (2097, "The Sign of the Four", "Arthur Conan Doyle", "en"),
                (2852, "The Hound of the Baskervilles", "Arthur Conan Doyle", "en"),
                (17489, "Les misérables Tome I: Fantine", "Victor Hugo", "fr"),
                (17519, "Les misérables Tome V: Jean Valjean", "Victor Hugo", "fr"),
            ]
        ]
    )
