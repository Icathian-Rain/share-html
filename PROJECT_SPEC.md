# html-share-vault

Self-hosted HTML sharing service.

## Product goal

Build a small web app where authenticated users can upload and manage HTML pages. Each shared HTML page can have its own visitor password. Visitors open a share URL, enter the password, and then view the HTML page.

## MVP requirements

- Python project managed by `uv`.
- Web framework: prefer FastAPI unless there is a strong reason otherwise.
- SQLite persistence.
- User authentication for the owner/admin area.
- Users can:
  - log in and log out;
  - upload `.html` files;
  - see their uploaded shares;
  - set or update a visitor password per share;
  - delete shares;
  - copy/open the public share URL.
- Public visitors can:
  - open `/s/{slug}`;
  - enter the share password;
  - view the uploaded HTML when the password is correct.
- Passwords must be hashed, not stored in plaintext.
- Uploaded HTML should be stored on disk, with metadata in SQLite.
- Use a safe default: only `.html` files are accepted.
- Include simple but usable templates.
- Include tests for upload, password gate, and basic auth behavior.
- Include README instructions for local dev with `uv`.

## Non-goals for MVP

- Multi-tenant billing.
- Rich analytics.
- Object storage.
- Complex WYSIWYG editor.
