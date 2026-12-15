# HTML Share Vault

Self-hosted FastAPI app for uploading password-gated HTML pages.

## Features

- Owner login/logout for the admin area.
- Upload `.html` files only.
- Store uploaded HTML on disk and share metadata in SQLite.
- Hash visitor passwords with PBKDF2 before storing them.
- List, open, replace HTML files in place, update descriptions/passwords for, and delete shares.
- Admin share list includes Baidu-netdisk-style copy text plus a `?pwd=` embedded-password link.
- Public `/s/{slug}` password gate before rendering the uploaded HTML, with optional `/s/{slug}?pwd=<code>` access.

## Local Development

Install `uv`, then sync the project:

```bash
uv sync --dev
```

Set an admin password before running locally:

```bash
export HTML_SHARE_ADMIN_USER=admin
export HTML_SHARE_ADMIN_PASSWORD='replace-this-password'
export HTML_SHARE_SESSION_SECRET='replace-this-random-secret'
```

For production, prefer a password hash instead of a plaintext admin password:

```bash
uv run html-share-vault-hash-password
export HTML_SHARE_ADMIN_PASSWORD_HASH='pbkdf2_sha256$...'
```

Start the app:

```bash
uv run uvicorn app.main:app --reload
```

Open <http://127.0.0.1:8000>. Uploaded files and the SQLite database are stored in `data/` by default.

You can also run the script entry point:

```bash
uv run html-share-vault
```

The script entry point reads `HTML_SHARE_HOST`, `HTML_SHARE_PORT`, and `HTML_SHARE_RELOAD`.
Defaults are `127.0.0.1`, `8000`, and `true`.

## Docker Deployment

Build and run with Docker Compose:

```bash
export HTML_SHARE_SESSION_SECRET="$(openssl rand -hex 32)"
export HTML_SHARE_ADMIN_USER=admin
export HTML_SHARE_ADMIN_PASSWORD_HASH='pbkdf2_sha256$...'
docker compose up -d --build
```

Generate `HTML_SHARE_ADMIN_PASSWORD_HASH` with:

```bash
uv run html-share-vault-hash-password
```

The Compose file publishes the app on <http://127.0.0.1:18080> and keeps the container's
Uvicorn process bound to `0.0.0.0:8000`. Uploaded HTML files and SQLite data persist in
`./data`, mounted at `/app/data` inside the container.

You can use `HTML_SHARE_ADMIN_PASSWORD` instead of `HTML_SHARE_ADMIN_PASSWORD_HASH`, but if
both are set the hash is used.

### Caddy Reverse Proxy

Point Caddy at the local-only Docker port:

```caddyfile
share.example.com {
    reverse_proxy 127.0.0.1:18080
}
```

Then run Caddy on the host or in a separate reverse-proxy setup that can reach
`127.0.0.1:18080`.

## Deployment Collaboration

Use [DEPLOY_STATUS.md](DEPLOY_STATUS.md) as the shared deployment handoff template.
See [docs/AGENT_COLLABORATION.md](docs/AGENT_COLLABORATION.md) for the short workflow
between a local coding agent and a server deployment agent coordinating through GitHub.

## JSON API (Scripts & Automation)

See [docs/API_USAGE.md](docs/API_USAGE.md) for the full Chinese usage & API guide (including `curl`, Python, and Node.js examples for uploading HTML and listing shares).

Set `HTML_SHARE_API_TOKEN` to enable Bearer token authentication (logged-in admin session cookies are also accepted):

```bash
export HTML_SHARE_API_TOKEN="$(openssl rand -hex 24)"
```

Upload an HTML file (if `password` is omitted, a 6-character pickcode is generated automatically):

```bash
curl -X POST https://share.example.com/api/shares \
  -H "Authorization: Bearer $HTML_SHARE_API_TOKEN" \
  -F "file=@report.html" \
  -F "password=mycode"
```

List all shares:

```bash
curl https://share.example.com/api/shares \
  -H "Authorization: Bearer $HTML_SHARE_API_TOKEN"
```

Get a single share, replace its HTML file, update password, or delete:

```bash
curl https://share.example.com/api/shares/1 \
  -H "Authorization: Bearer $HTML_SHARE_API_TOKEN"

curl -X PUT https://share.example.com/api/shares/1/file \
  -H "Authorization: Bearer $HTML_SHARE_API_TOKEN" \
  -F "file=@report_v2.html"

curl -X PATCH https://share.example.com/api/shares/1/password \
  -H "Authorization: Bearer $HTML_SHARE_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"password": "newcode"}'

curl -X DELETE https://share.example.com/api/shares/1 \
  -H "Authorization: Bearer $HTML_SHARE_API_TOKEN"
```

## Configuration

Environment variables:

- `HTML_SHARE_ADMIN_USER`: owner username, default `admin`.
- `HTML_SHARE_ADMIN_PASSWORD_HASH`: PBKDF2 admin password hash. Preferred for production.
- `HTML_SHARE_ADMIN_PASSWORD`: owner password, default `change-me`. Ignored when `HTML_SHARE_ADMIN_PASSWORD_HASH` is set.
- `HTML_SHARE_API_TOKEN`: Bearer token for `/api/shares` endpoints. Disabled when unset or empty.
- `HTML_SHARE_PUBLIC_BASE_URL`: optional public base URL (e.g. `https://share.example.com`) used when building share links.
- `HTML_SHARE_MAX_UPLOAD_MB`: maximum `.html` upload size in MB, default `20`.
- `HTML_SHARE_SESSION_SECRET`: cookie secret. A random value is generated at process start if omitted.
- `HTML_SHARE_DATA_DIR`: data directory, default `data`.
- `HTML_SHARE_DB`: SQLite database path, default `data/app.db`.
- `HTML_SHARE_UPLOAD_DIR`: upload directory, default `data/uploads`.
- `HTML_SHARE_HOST`: script entry point bind host, default `127.0.0.1`.
- `HTML_SHARE_PORT`: script entry point port, default `8000`.
- `HTML_SHARE_RELOAD`: script entry point reload flag, default `true`.

## Tests

Sync dependencies first:

```bash
uv sync --dev
```

Run the test suite with:

```bash
uv run pytest -q
```

The tests cover health checks, basic auth behavior, hashed admin login, HTML-only upload
validation, hashed visitor password storage, the public password gate, password updates, and
deletion.
