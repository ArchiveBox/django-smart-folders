import json
import os
from pathlib import Path

import pytest
from catalog.models import Book, BookQuery, Folder, load_books
from django.core.exceptions import ValidationError
from django.urls import reverse
from django_abx_search.language import parse
from playwright.sync_api import expect, sync_playwright

from django_smart_folders.admin import _preview_page
from django_smart_folders.models import CHILDREN_RULES


def author(name, **options):
    return {"field": "author", "lookup": "exact", "value": name, **options}


@pytest.fixture
def catalog(db):
    load_books()
    classics = Folder.objects.create(name="Classics", rules=CHILDREN_RULES)
    austen = Folder.objects.create(name="Jane Austen", rules=author("Jane Austen"), parent=classics)
    Folder.objects.create(name="Charles Dickens", rules=author("Charles Dickens"), parent=classics)
    return austen


def test_anchored_folder_names_and_paths(catalog):
    query = BookQuery()
    for operand in ('^"Jane Austen"$', '^"Jane "', "Austen$", '^"Classics / Jane Austen"$'):
        term = parse(f"folder:{operand}", operators={"folder"})
        assert set(Book.objects.filter(query.named_folders(term, ()))) == set(Book.objects.filter(author="Jane Austen"))
    partial = parse("folder:^Jane$", operators={"folder"})
    assert not Book.objects.filter(query.named_folders(partial, ())).exists()


def test_parent_union_and_live_changes(catalog):
    assert catalog.is_smart and catalog.parent.is_container
    assert Book.objects.filter(BookQuery().folder(catalog.parent.pk)).count() == 8
    assert set(Book.objects.filter(BookQuery().named_folders("Classics / Jane Austen", ()))) == set(
        Book.objects.filter(author="Jane Austen")
    )
    catalog.rules = author("Jane Austen", sort="title", limit=2)
    catalog.full_clean()
    catalog.save()
    assert Book.objects.filter(BookQuery().folder(catalog.parent.pk)).count() == 6
    for freeze in (False, True):
        predicate = BookQuery(freeze_limits=freeze).folder(catalog.pk)
        assert list(Book.objects.filter(predicate).order_by("title").values_list("title", flat=True)) == ["Emma", "Persuasion"]
    Book.objects.filter(title="Emma").delete()
    assert set(Book.objects.filter(BookQuery().folder(catalog.pk)).values_list("title", flat=True)) == {"Persuasion", "Pride and Prejudice"}


@pytest.mark.parametrize(
    "rules", [None, author("Jane Austen", limit=0), author("Jane Austen", sort="publisher"), {"op": "AND", "rules": []}]
)
def test_invalid_rules_rejected(catalog, rules):
    catalog.rules = rules
    with pytest.raises(ValidationError):
        catalog.full_clean()


def test_cycle_and_child_selection(catalog):
    catalog.rules = {"field": "folder", "lookup": "in_folder", "value": str(catalog.parent_id)}
    with pytest.raises(ValidationError, match="cycle"):
        catalog.full_clean()
    physical = Folder.objects.create(name="French", parent=catalog.parent)
    Book.objects.filter(language="fr").update(folder=physical)
    assert Book.objects.filter(BookQuery().folder(catalog.parent_id)).count() == 10
    assert Book.objects.filter(BookQuery().folder(physical.pk)).count() == 2


def test_preview_windows(catalog):
    books = Book.objects.all()
    matches = books.filter(author=catalog.name)
    titles = matches.order_by("title").values_list("pk", flat=True)
    ids, after = _preview_page(books, matches, ["title", "pk"], 3, (0, 1024), [str(titles.first())])
    assert ids == list(titles[1:])
    assert after is None


def test_preview_permissions_and_no_writes(catalog, admin_client, client, django_user_model):
    endpoint = reverse("admin:catalog_folder_rules")
    draft = {"folder_id": catalog.pk, "rules": json.dumps(author("H. G. Wells", limit=2))}
    assert client.post(endpoint, draft).status_code == 302
    staff = django_user_model.objects.create_user("librarian", is_staff=True)
    client.force_login(staff)
    assert client.post(endpoint, draft).status_code == 403
    assert admin_client.post(endpoint, {**draft, "after": "invalid"}).status_code == 400
    assert [item["name"] for item in admin_client.post(endpoint, draft).json()["results"]] == [
        "The Island of Doctor Moreau",
        "The Time Machine",
    ]
    catalog.refresh_from_db()
    assert catalog.rules == author("Jane Austen")


def test_browser_smart_folder_preview_updates_without_saving(live_server, catalog, admin_user):
    admin_user.set_password("library")
    admin_user.save()
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 810, "height": 850})
        page.goto(live_server.url + reverse("books", args=[catalog.pk]))
        page.get_by_label("Username").fill(admin_user.username)
        page.get_by_label("Password").fill("library")
        page.get_by_role("button", name="Log in").click()
        titles = page.get_by_role("listitem")
        expect(page.get_by_label("Value", exact=True)).to_have_value("Jane Austen")
        expect(titles).to_have_count(4)
        expect(titles.first).to_have_text("Emma")
        if output := os.environ.get("SCREENSHOT_DIR"):
            page.locator("main").screenshot(path=Path(output) / "books.png")
        page.get_by_label("Field", exact=True).select_option("title")
        page.get_by_label("Comparison").select_option("icontains")
        page.get_by_label("Value", exact=True).fill("Adventures")
        page.get_by_role("button", name="Preview").click()
        expect(page.get_by_role("heading", name="Preview")).to_be_visible()
        expect(titles).to_have_count(3)
        if output:
            page.locator("main").screenshot(path=Path(output) / "preview.png")
        page.get_by_label("Value", exact=True).fill("Middlemarch")
        page.get_by_role("button", name="Preview").click()
        expect(page.get_by_text("No matches.")).to_be_visible()
        page.context.set_offline(True)
        page.get_by_label("Value", exact=True).fill("Emma")
        page.get_by_role("button", name="Preview").click()
        retry = page.get_by_role("button", name="Retry")
        expect(retry).to_be_visible()
        page.context.set_offline(False)
        retry.click()
        expect(titles).to_have_text(["Emma"])
        page.get_by_role("link", name="Charles Dickens").click()
        page.set_viewport_size({"width": 390, "height": 844})
        expect(page.get_by_label("Value", exact=True)).to_have_value("Charles Dickens")
        expect(titles.first).to_have_text("A Tale of Two Cities")
        assert page.locator("html").evaluate("root => root.scrollWidth <= root.clientWidth")
        if output:
            page.locator("main").screenshot(path=Path(output) / "mobile.png")
        page.get_by_label("Value", exact=True).fill("H. G. Wells")
        page.get_by_role("button", name="Save folder").click()
        expect(titles).to_have_count(3)
        browser.close()
    catalog.refresh_from_db()
    assert catalog.rules == author("Jane Austen")
    assert Folder.objects.get(name="Charles Dickens").rules == author("H. G. Wells")
