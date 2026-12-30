from catalog.models import Book, BookQuery, Folder
from django import forms
from django.contrib import admin
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import path

from django_smart_folders.admin import SmartFolderAdminMixin


@admin.register(Folder)
class FolderAdmin(SmartFolderAdminMixin, admin.ModelAdmin):
    pass


admin.site.register(Book)


class FolderForm(forms.ModelForm):
    class Meta:
        model = Folder
        fields = ("rules",)


def books(request, pk):
    folder = get_object_or_404(Folder, pk=pk)
    form = FolderForm(request.POST or None, instance=folder)
    if request.method == "POST" and form.is_valid():
        form.save()
        return redirect("books", pk=pk)
    matches = Book.objects.filter(BookQuery().folder(pk)).order_by(*BookQuery.ordering(folder))
    return render(request, "books.html", {"folders": Folder.ordered_tree(), "folder": folder, "matches": matches, "form": form})


urlpatterns = [
    path("admin/", admin.site.urls),
    path("books/<uuid:pk>/", admin.site.admin_view(books), name="books"),
]
