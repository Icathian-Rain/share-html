# Deployment Status

Use this file as the shared handoff point between the local coding agent and the server deployment agent. Keep updates short, factual, and current.

## Current Deployment

- Environment: production
- Branch: main
- Commit: 6a57f407710ae6420c79ef739f250dd8397792ed
- App URL: https://share.icathia.icu
- Deployed at: 2026-06-02T08:46:14Z / 2026-06-02 16:46:14 CST
- Deployed by: Hermes server deployment agent

## Change In Flight

- Owner: server deployment agent
- Goal: Update production deployment to latest `origin/main` and rotate admin password hash.
- Source branch: main
- Expected commit: 6a57f407710ae6420c79ef739f250dd8397792ed
- Required env/config changes: `HTML_SHARE_ADMIN_PASSWORD_HASH` updated in `/opt/sites/share/app.env`; server-only Compose keeps `env_file.format: raw` and local upstream `127.0.0.1:18080`.
- Data migration needed: no

## Validation

- `uv sync --dev`: passed
- `uv run pytest -q`: passed — `8 passed, 1 warning in 1.38s`
- Server health check: passed
  - `curl http://127.0.0.1:18080/healthz` -> `HTTP/1.1 200 OK`, `{"status":"ok"}`
  - `curl -k https://share.icathia.icu/healthz` -> `HTTP/1.1 200 OK`, `{"status":"ok"}`
- Manual smoke test: passed
  - `GET https://share.icathia.icu/login` -> `HTTP/1.1 200 OK`
  - `POST https://share.icathia.icu/login` with updated admin password -> `HTTP/1.1 303 See Other`, `location: /admin`
  - `POST https://share.icathia.icu/login` with wrong password -> `HTTP/1.1 401 Unauthorized`

## Server Deployment Details

- Server: `root@icathia.icu`
- OS: Ubuntu 22.04.4 LTS, Linux 5.15.0-101-generic x86_64
- Docker: Docker version 27.5.1, build 9f9e405
- Docker Compose: Docker Compose version v2.32.4
- Site directory: `/opt/sites/share`
- Nginx enabled link: `/www/server/panel/vhost/nginx/share.conf -> /opt/sites/share/nginx.conf`
- Docker container: `share`
- Upstream binding: `127.0.0.1:18080 -> 8000/tcp`
- Current compose state:

```text
NAME      IMAGE         COMMAND                  SERVICE   STATUS        PORTS
share     share-share   "python -m uvicorn a…"   share     Up            127.0.0.1:18080->8000/tcp
```

## Deployment Commands / Notes

Remote update was done by syncing the latest local checkout to `/opt/sites/share` while preserving server runtime files:

```bash
rsync -az --delete \
  --exclude '.git/' \
  --exclude '.venv/' \
  --exclude 'data/' \
  --exclude 'site.yaml' \
  --exclude 'nginx.conf' \
  --exclude 'logs/' \
  --exclude '.env' \
  --exclude 'app.env' \
  /Users/fanqihang/workspace/share-html/ root@icathia.icu:/opt/sites/share/
```

The server cannot reliably download dependencies from PyPI during Docker builds, so deployment still uses a locally generated offline wheelhouse copied to `/opt/sites/share/wheelhouse/`.

Server-only Dockerfile used for production image build:

```Dockerfile
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HTML_SHARE_DATA_DIR=/app/data

WORKDIR /app

COPY wheelhouse /wheelhouse
RUN python -m pip install --no-cache-dir --no-index --find-links=/wheelhouse html-share-vault

EXPOSE 8000

CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

Server-only Compose config keeps the stable site-tool deployment shape:

```yaml
services:
  share:
    build: .
    container_name: share
    restart: unless-stopped
    ports:
      - "127.0.0.1:${SITE_TOOL_HOST_PORT}:${SITE_TOOL_CONTAINER_PORT}"
    env_file:
      - path: app.env
        format: raw
    volumes:
      - ./data:/app/data
```

The `format: raw` setting is required because PBKDF2 hashes contain `$`, which Docker Compose otherwise treats as interpolation syntax.

## Notes

- Blockers: none active.
- Rollback target: previous production commit `a3cc72cc86b429bdd0e6323272e42faa1256f237` plus previous `HTML_SHARE_ADMIN_PASSWORD_HASH` if rollback of credentials is required.
- Next action: optional — have local coding agent add a deployment-friendly Dockerfile/Compose variant or document the server wheelhouse workflow.
