"""### `rules/`

[SmartFolderAdminMixin](django_smart_folders/admin.py) registers this route under the folder
admin. Use the URL name `admin:<app_label>_<model_name>_rules` with the app and model names.
GET with `folder_id` loads the saved rules and field choices. POST the draft as JSON text in
`rules` with a CSRF token to preview it. Include `folder_id` when editing an existing folder.

### `window.SmartFolderPreview`

Set `data-rules-url` on the [form](tests/templates/books.html) to the route above. Call
`window.SmartFolderPreview(form, matches, editor)` with the results element and the rule editor.
Call the returned function when the draft changes. The [preview](django_smart_folders/static/django_smart_folders/preview.js)
reads the form’s `rules` input, cancels an older request and replaces the displayed matches. For a long
search, **Continue preview** resumes where the previous request stopped.
"""
