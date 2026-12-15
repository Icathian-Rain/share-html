import os
import secrets
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from uuid import uuid4

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

from app import db
from app.security import (
    create_session_token,
    hash_password,
    verify_password,
    verify_session_token,
)

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))
CHUNK_SIZE = 64 * 1024
SESSION_MAX_AGE_SECONDS = 60 * 60 * 24 * 7
PICKCODE_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"


class PasswordUpdatePayload(BaseModel):
    password: str


class DescriptionUpdatePayload(BaseModel):
    description: str


def normalize_description(description: str | None) -> str:
    return " ".join((description or "").splitlines()).strip()[:200]


class Settings:
    def __init__(self) -> None:
        self.data_dir = Path(os.getenv("HTML_SHARE_DATA_DIR", "data"))
        self.db_path = Path(os.getenv("HTML_SHARE_DB", str(self.data_dir / "app.db")))
        self.upload_dir = Path(os.getenv("HTML_SHARE_UPLOAD_DIR", str(self.data_dir / "uploads")))
        self.admin_username = os.getenv("HTML_SHARE_ADMIN_USER", "admin")
        self.admin_password = os.getenv("HTML_SHARE_ADMIN_PASSWORD", "change-me")
        self.admin_password_hash = os.getenv("HTML_SHARE_ADMIN_PASSWORD_HASH")
        self.api_token = os.getenv("HTML_SHARE_API_TOKEN", "").strip()
        self.session_cookie = "html_share_session"
        self.session_secret = os.getenv("HTML_SHARE_SESSION_SECRET", secrets.token_hex(32))
        self.public_base_url = os.getenv("HTML_SHARE_PUBLIC_BASE_URL", "").strip().rstrip("/")
        max_mb_raw = os.getenv("HTML_SHARE_MAX_UPLOAD_MB", "20")
        try:
            max_mb = max(1, int(max_mb_raw))
        except ValueError:
            max_mb = 20
        self.max_upload_bytes = max_mb * 1024 * 1024

    def verify_admin_password(self, password: str) -> bool:
        if self.admin_password_hash:
            return verify_password(password, self.admin_password_hash)
        return secrets.compare_digest(password, self.admin_password)

    def verify_api_token(self, token: str) -> bool:
        if not self.api_token:
            return False
        return secrets.compare_digest(token, self.api_token)


def generate_pickcode(length: int = 6) -> str:
    return "".join(secrets.choice(PICKCODE_ALPHABET) for _ in range(length))


def is_https_request(request: Request) -> bool:
    forwarded_proto = request.headers.get("x-forwarded-proto", "")
    if forwarded_proto:
        return forwarded_proto.split(",")[0].strip().lower() == "https"
    return request.url.scheme == "https"


def get_public_base_url(request: Request, settings: Settings) -> str:
    if settings.public_base_url:
        return settings.public_base_url
    forwarded_proto = request.headers.get("x-forwarded-proto", "").split(",")[0].strip()
    forwarded_host = request.headers.get("x-forwarded-host", "").split(",")[0].strip()
    if forwarded_proto or forwarded_host:
        scheme = forwarded_proto or request.url.scheme
        host = forwarded_host or request.headers.get("host") or request.url.netloc
        return f"{scheme}://{host}"
    return str(request.base_url).rstrip("/")


def build_share_urls(request: Request, settings: Settings, slug: str, pickcode: str) -> tuple[str, str]:
    base = get_public_base_url(request, settings)
    share_url = f"{base}/s/{slug}"
    password_url = f"{share_url}?{urlencode({'pwd': pickcode})}"
    return share_url, password_url


def build_llms_txt(base_url: str, max_upload_mb: int) -> str:
    return f"""# HTML Share Vault — AI / Agent API Guide

Base URL: {base_url}
OpenAPI Schema: {base_url}/openapi.json

Self-hosted service for uploading password-protected `.html` pages and generating shareable links.

## Authentication

All `/api/shares` endpoints require Bearer token authentication:

    Authorization: Bearer <HTML_SHARE_API_TOKEN>

(An authenticated admin session cookie is also accepted.)

## Endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/api/shares` | Upload a `.html` file (`multipart/form-data`) |
| GET | `/api/shares` | List all uploaded shares (newest first) |
| GET | `/api/shares/{{id}}` | Get details for a single share |
| PUT | `/api/shares/{{id}}/file` | Replace the `.html` file while keeping link & password |
| PATCH | `/api/shares/{{id}}/description` | Update or clear one-line description |
| PATCH | `/api/shares/{{id}}/password` | Update visitor password / pickcode |
| DELETE | `/api/shares/{{id}}` | Delete share metadata and HTML file |

## 1. Upload HTML (`POST /api/shares`)

- Content-Type: `multipart/form-data`
- Fields:
  - `file` (required): `.html` file, non-empty, max {max_upload_mb} MB
  - `password` (optional): visitor password; omit to auto-generate a 6-character pickcode
  - `description` (optional): one-line description (max 200 chars, newlines collapsed)

Example:

```bash
curl -X POST "{base_url}/api/shares" \\
  -H "Authorization: Bearer $HTML_SHARE_API_TOKEN" \\
  -F "file=@report.html" \\
  -F "password=mycode" \\
  -F "description=Q4 product metrics report"
```

Response (`201 Created`):

```json
{{
  "id": 1,
  "slug": "a1b2c3d4e5",
  "original_filename": "report.html",
  "description": "Q4 product metrics report",
  "file_size_bytes": 2048,
  "file_size": "2.0 KB",
  "pickcode": "mycode",
  "share_url": "{base_url}/s/a1b2c3d4e5",
  "password_url": "{base_url}/s/a1b2c3d4e5?pwd=mycode",
  "share_text": "分享链接：{base_url}/s/a1b2c3d4e5\\n提取码：mycode",
  "share_text_with_description": "Q4 product metrics report\\n分享链接：{base_url}/s/a1b2c3d4e5\\n提取码：mycode",
  "password_text_with_description": "Q4 product metrics report\\n{base_url}/s/a1b2c3d4e5?pwd=mycode",
  "created_at": "2026-12-12 05:00:00",
  "updated_at": "2026-12-12 05:00:00"
}}
```

## 2. List Shares (`GET /api/shares`)

```bash
curl -s "{base_url}/api/shares" \\
  -H "Authorization: Bearer $HTML_SHARE_API_TOKEN"
```

Response (`200 OK`): `{{"items": [ ... ], "total": N}}`

## 3. Replace HTML File (`PUT /api/shares/{{id}}/file`)

Replaces the `.html` page content in place while preserving the existing share URL (`slug`), visitor password, and description.

- Content-Type: `multipart/form-data`
- Fields:
  - `file` (required): `.html` file, non-empty, max {max_upload_mb} MB

```bash
curl -X PUT "{base_url}/api/shares/1/file" \\
  -H "Authorization: Bearer $HTML_SHARE_API_TOKEN" \\
  -F "file=@report_v2.html"
```

Response (`200 OK`): Updated share JSON object.

## 4. Update Description (`PATCH /api/shares/{{id}}/description`)

```bash
curl -X PATCH "{base_url}/api/shares/1/description" \\
  -H "Authorization: Bearer $HTML_SHARE_API_TOKEN" \\
  -H "Content-Type: application/json" \\
  -d '{{"description": "Updated one-line summary"}}'
```

## 5. Update Password (`PATCH /api/shares/{{id}}/password`)

```bash
curl -X PATCH "{base_url}/api/shares/1/password" \\
  -H "Authorization: Bearer $HTML_SHARE_API_TOKEN" \\
  -H "Content-Type: application/json" \\
  -d '{{"password": "newcode"}}'
```

## 6. Delete Share (`DELETE /api/shares/{{id}}`)

```bash
curl -X DELETE "{base_url}/api/shares/1" \\
  -H "Authorization: Bearer $HTML_SHARE_API_TOKEN"
```
"""


def format_file_size(size_bytes: int | None) -> str:
    if size_bytes is None:
        return "—"
    if size_bytes < 1024:
        return f"{size_bytes} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    return f"{size_bytes / (1024 * 1024):.2f} MB"


def create_app() -> FastAPI:
    settings = Settings()
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    db.init_db(settings.db_path)

    app = FastAPI(title="HTML Share Vault")
    app.state.settings = settings

    def is_authenticated(request: Request) -> bool:
        cookie_value = request.cookies.get(settings.session_cookie)
        if not cookie_value:
            return False
        return verify_session_token(cookie_value, settings.admin_username, settings.session_secret)

    def has_valid_api_token(request: Request) -> bool:
        auth_header = request.headers.get("authorization", "")
        scheme, _, token = auth_header.partition(" ")
        if scheme.lower() != "bearer" or not token.strip():
            return False
        return settings.verify_api_token(token.strip())

    def require_admin(request: Request) -> None:
        if not is_authenticated(request):
            raise HTTPException(
                status_code=status.HTTP_303_SEE_OTHER,
                headers={"Location": "/login"},
            )

    def require_api_auth(request: Request) -> None:
        if not (has_valid_api_token(request) or is_authenticated(request)):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Unauthorized",
                headers={"WWW-Authenticate": "Bearer"},
            )

    def serialize_share(request: Request, row: Any) -> dict[str, Any]:
        share_dict = db.row_to_dict(row)
        share_url, password_url = build_share_urls(
            request, settings, share_dict["slug"], share_dict["pickcode"]
        )
        file_path = settings.upload_dir / Path(share_dict["filename"]).name
        size_bytes = file_path.stat().st_size if file_path.exists() else None
        description = share_dict.get("description") or ""
        share_text = f"分享链接：{share_url}\n提取码：{share_dict['pickcode']}"
        share_text_with_description = f"{description}\n{share_text}" if description else share_text
        password_text_with_description = f"{description}\n{password_url}" if description else password_url
        return {
            "id": share_dict["id"],
            "slug": share_dict["slug"],
            "original_filename": share_dict["original_filename"],
            "description": description,
            "file_size_bytes": size_bytes,
            "file_size": format_file_size(size_bytes),
            "pickcode": share_dict["pickcode"],
            "share_url": share_url,
            "password_url": password_url,
            "share_text": share_text,
            "share_text_with_description": share_text_with_description,
            "password_text_with_description": password_text_with_description,
            "created_at": share_dict["created_at"],
            "updated_at": share_dict["updated_at"],
        }

    def build_share_view_models(request: Request) -> list[dict[str, Any]]:
        return [serialize_share(request, row) for row in db.list_shares(settings.db_path)]

    def write_uploaded_html_file(
        file: UploadFile,
        destination: Path,
    ) -> tuple[str | None, tuple[int, str] | None]:
        original_filename = Path(file.filename or "").name
        if not original_filename.lower().endswith(".html"):
            file.file.close()
            return None, (status.HTTP_400_BAD_REQUEST, "仅支持上传 .html 文件。")

        temp_path = destination.parent / f".{destination.name}.{uuid4().hex}.tmp"
        total_bytes = 0
        try:
            with temp_path.open("wb") as output:
                while True:
                    chunk = file.file.read(CHUNK_SIZE)
                    if not chunk:
                        break
                    total_bytes += len(chunk)
                    if total_bytes > settings.max_upload_bytes:
                        output.close()
                        temp_path.unlink(missing_ok=True)
                        max_mb = settings.max_upload_bytes // (1024 * 1024)
                        return None, (
                            status.HTTP_413_CONTENT_TOO_LARGE,
                            f"文件大小超过上限（最大 {max_mb} MB）。",
                        )
                    output.write(chunk)
        except Exception:
            temp_path.unlink(missing_ok=True)
            raise
        finally:
            file.file.close()

        if total_bytes == 0:
            temp_path.unlink(missing_ok=True)
            return None, (status.HTTP_400_BAD_REQUEST, "上传的 HTML 文件不能为空。")

        os.replace(temp_path, destination)
        return original_filename, None

    def save_uploaded_share(
        file: UploadFile,
        password: str | None,
        description: str | None = "",
        *,
        allow_auto_password: bool = False,
    ) -> tuple[Any | None, tuple[int, str] | None]:
        if password is None and allow_auto_password:
            cleaned_password = generate_pickcode()
        else:
            cleaned_password = (password or "").strip()
            if not cleaned_password:
                file.file.close()
                return None, (status.HTTP_400_BAD_REQUEST, "请输入访客访问密码。")

        cleaned_description = normalize_description(description)

        slug = unique_slug(settings.db_path)
        stored_filename = f"{slug}.html"
        destination = settings.upload_dir / stored_filename
        original_filename, err = write_uploaded_html_file(file, destination)
        if err is not None or original_filename is None:
            return None, err

        share_id = db.create_share(
            settings.db_path,
            slug=slug,
            filename=stored_filename,
            original_filename=original_filename,
            password_hash=hash_password(cleaned_password),
            pickcode=cleaned_password,
            description=cleaned_description,
        )
        return db.get_share_by_id(settings.db_path, share_id), None

    def replace_uploaded_share_file(
        share_id: int,
        file: UploadFile,
    ) -> tuple[Any | None, tuple[int, str] | None]:
        share = db.get_share_by_id(settings.db_path, share_id)
        if share is None:
            file.file.close()
            return None, (status.HTTP_404_NOT_FOUND, "Share not found.")

        destination = settings.upload_dir / Path(share["filename"]).name
        original_filename, err = write_uploaded_html_file(file, destination)
        if err is not None or original_filename is None:
            return None, err

        db.update_share_file(settings.db_path, share_id, original_filename)
        return db.get_share_by_id(settings.db_path, share_id), None

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request) -> Response:
        if is_authenticated(request):
            return RedirectResponse("/admin", status_code=status.HTTP_303_SEE_OTHER)
        return RedirectResponse("/login", status_code=status.HTTP_303_SEE_OTHER)

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/llms.txt", response_class=PlainTextResponse)
    def llms_txt(request: Request) -> PlainTextResponse:
        base_url = get_public_base_url(request, settings)
        max_upload_mb = settings.max_upload_bytes // (1024 * 1024)
        return PlainTextResponse(
            build_llms_txt(base_url, max_upload_mb),
            media_type="text/markdown; charset=utf-8",
            headers={"X-Robots-Tag": "noindex"},
        )

    @app.get("/guide", response_class=HTMLResponse)
    def api_guide(request: Request) -> HTMLResponse:
        base_url = get_public_base_url(request, settings)
        max_upload_mb = settings.max_upload_bytes // (1024 * 1024)
        llms_url = f"{base_url}/llms.txt"
        openapi_url = f"{base_url}/openapi.json"
        ai_prompt = (
            f"请先阅读 {llms_url} 了解 HTML 加密分享库的 API 规范。\n"
            f"使用我提供的 Bearer Token（Authorization: Bearer <TOKEN>）调用 {base_url}/api/shares "
            f"上传 HTML 文件（可附带 password 和 description），完成后把返回的 share_text_with_description "
            f"和 password_url 发给我。"
        )
        response = templates.TemplateResponse(
            request,
            "guide.html",
            {
                "base_url": base_url,
                "llms_url": llms_url,
                "openapi_url": openapi_url,
                "ai_prompt": ai_prompt,
                "llms_markdown": build_llms_txt(base_url, max_upload_mb),
                "is_admin": is_authenticated(request),
            },
        )
        response.headers["X-Robots-Tag"] = "noindex"
        return response

    @app.get("/login", response_class=HTMLResponse)
    def login_form(request: Request, error: str | None = None) -> HTMLResponse:
        return templates.TemplateResponse(
            request,
            "login.html",
            {"error": error, "admin_username": settings.admin_username},
        )

    @app.post("/login")
    def login(request: Request, username: str = Form(...), password: str = Form(...)) -> Response:
        valid_user = secrets.compare_digest(username, settings.admin_username)
        valid_password = settings.verify_admin_password(password)
        if not (valid_user and valid_password):
            return templates.TemplateResponse(
                request,
                "login.html",
                {"error": "用户名或密码错误。", "admin_username": settings.admin_username},
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        token = create_session_token(
            settings.admin_username,
            settings.session_secret,
            max_age_seconds=SESSION_MAX_AGE_SECONDS,
        )
        response = RedirectResponse("/admin", status_code=status.HTTP_303_SEE_OTHER)
        response.set_cookie(
            settings.session_cookie,
            token,
            max_age=SESSION_MAX_AGE_SECONDS,
            httponly=True,
            samesite="lax",
            secure=is_https_request(request),
        )
        return response

    @app.post("/logout")
    def logout(_: None = Depends(require_admin)) -> Response:
        response = RedirectResponse("/login", status_code=status.HTTP_303_SEE_OTHER)
        response.delete_cookie(settings.session_cookie)
        return response

    @app.get("/admin", response_class=HTMLResponse)
    def admin(request: Request, _: None = Depends(require_admin)) -> HTMLResponse:
        response = templates.TemplateResponse(
            request,
            "admin.html",
            {
                "shares": build_share_view_models(request),
                "message": request.query_params.get("message"),
                "max_upload_mb": settings.max_upload_bytes // (1024 * 1024),
            },
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/admin/shares")
    def upload_share(
        request: Request,
        file: UploadFile = File(...),
        password: str = Form(...),
        description: str = Form(default=""),
        _: None = Depends(require_admin),
    ) -> Response:
        _, err = save_uploaded_share(file, password, description, allow_auto_password=False)
        if err is not None:
            status_code, message = err
            return admin_error(request, message, status_code=status_code)
        return RedirectResponse(
            f"/admin?{urlencode({'message': '分享已上传'})}",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    @app.post("/admin/shares/{share_id}/file")
    def replace_share_file(
        request: Request,
        share_id: int,
        file: UploadFile = File(...),
        _: None = Depends(require_admin),
    ) -> Response:
        _, err = replace_uploaded_share_file(share_id, file)
        if err is not None:
            status_code, message = err
            if status_code == status.HTTP_404_NOT_FOUND:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
            return admin_error(request, message, status_code=status_code)
        return RedirectResponse(
            f"/admin?{urlencode({'message': 'HTML 页面已替换'})}",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    @app.post("/admin/shares/{share_id}/description")
    def update_description(
        share_id: int,
        description: str = Form(default=""),
        _: None = Depends(require_admin),
    ) -> Response:
        if db.get_share_by_id(settings.db_path, share_id) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)

        db.update_share_description(settings.db_path, share_id, normalize_description(description))
        return RedirectResponse(
            f"/admin?{urlencode({'message': '描述已更新'})}",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    @app.post("/admin/shares/{share_id}/password")
    def update_password(
        request: Request,
        share_id: int,
        password: str = Form(...),
        _: None = Depends(require_admin),
    ) -> Response:
        cleaned_password = password.strip()
        if not cleaned_password:
            return admin_error(request, "请输入访客访问密码。")
        if db.get_share_by_id(settings.db_path, share_id) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)

        db.update_share_password(
            settings.db_path, share_id, hash_password(cleaned_password), cleaned_password
        )
        return RedirectResponse(
            f"/admin?{urlencode({'message': '访问密码已更新'})}",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    @app.post("/admin/shares/{share_id}/delete")
    def delete_share(share_id: int, _: None = Depends(require_admin)) -> Response:
        share = db.delete_share(settings.db_path, share_id)
        if share is not None:
            safe_name = Path(share["filename"]).name
            (settings.upload_dir / safe_name).unlink(missing_ok=True)
        return RedirectResponse(
            f"/admin?{urlencode({'message': '分享已删除'})}",
            status_code=status.HTTP_303_SEE_OTHER,
        )

    @app.get("/api/shares")
    def api_list_shares(request: Request, _: None = Depends(require_api_auth)) -> JSONResponse:
        items = [serialize_share(request, row) for row in db.list_shares(settings.db_path)]
        return JSONResponse(
            {"items": items, "total": len(items)},
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/shares/{share_id}")
    def api_get_share(
        request: Request,
        share_id: int,
        _: None = Depends(require_api_auth),
    ) -> JSONResponse:
        share = db.get_share_by_id(settings.db_path, share_id)
        if share is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Share not found.")
        return JSONResponse(
            serialize_share(request, share),
            headers={"Cache-Control": "no-store"},
        )

    @app.post("/api/shares", status_code=status.HTTP_201_CREATED)
    def api_upload_share(
        request: Request,
        file: UploadFile = File(...),
        password: str | None = Form(default=None),
        description: str = Form(default=""),
        _: None = Depends(require_api_auth),
    ) -> JSONResponse:
        share, err = save_uploaded_share(file, password, description, allow_auto_password=True)
        if err is not None:
            status_code, message = err
            raise HTTPException(status_code=status_code, detail=message)
        return JSONResponse(
            serialize_share(request, share),
            status_code=status.HTTP_201_CREATED,
            headers={"Cache-Control": "no-store"},
        )

    @app.put("/api/shares/{share_id}/file")
    def api_replace_share_file(
        request: Request,
        share_id: int,
        file: UploadFile = File(...),
        _: None = Depends(require_api_auth),
    ) -> JSONResponse:
        share, err = replace_uploaded_share_file(share_id, file)
        if err is not None:
            status_code, message = err
            raise HTTPException(status_code=status_code, detail=message)
        return JSONResponse(
            serialize_share(request, share),
            headers={"Cache-Control": "no-store"},
        )

    @app.patch("/api/shares/{share_id}/description")
    def api_update_description(
        request: Request,
        share_id: int,
        payload: DescriptionUpdatePayload,
        _: None = Depends(require_api_auth),
    ) -> JSONResponse:
        if db.get_share_by_id(settings.db_path, share_id) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Share not found.")

        db.update_share_description(
            settings.db_path, share_id, normalize_description(payload.description)
        )
        updated = db.get_share_by_id(settings.db_path, share_id)
        return JSONResponse(
            serialize_share(request, updated),
            headers={"Cache-Control": "no-store"},
        )

    @app.patch("/api/shares/{share_id}/password")
    def api_update_password(
        request: Request,
        share_id: int,
        payload: PasswordUpdatePayload,
        _: None = Depends(require_api_auth),
    ) -> JSONResponse:
        cleaned_password = payload.password.strip()
        if not cleaned_password:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="A visitor password is required.",
            )
        if db.get_share_by_id(settings.db_path, share_id) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Share not found.")

        db.update_share_password(
            settings.db_path, share_id, hash_password(cleaned_password), cleaned_password
        )
        updated = db.get_share_by_id(settings.db_path, share_id)
        return JSONResponse(
            serialize_share(request, updated),
            headers={"Cache-Control": "no-store"},
        )

    @app.delete("/api/shares/{share_id}")
    def api_delete_share(
        share_id: int,
        _: None = Depends(require_api_auth),
    ) -> JSONResponse:
        share = db.delete_share(settings.db_path, share_id)
        if share is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Share not found.")
        safe_name = Path(share["filename"]).name
        (settings.upload_dir / safe_name).unlink(missing_ok=True)
        return JSONResponse(
            {"deleted": True, "id": share_id, "slug": share["slug"]},
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/s/{slug}", response_class=HTMLResponse)
    def share_gate(request: Request, slug: str, error: str | None = None, pwd: str | None = None) -> Response:
        share = db.get_share_by_slug(settings.db_path, slug)
        if share is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
        if pwd is not None:
            return render_share_if_password_matches(request, share, pwd)
        return templates.TemplateResponse(request, "share_gate.html", {"share": share, "error": error})

    @app.post("/s/{slug}", response_class=HTMLResponse)
    def view_share(request: Request, slug: str, password: str = Form(...)) -> Response:
        share = db.get_share_by_slug(settings.db_path, slug)
        if share is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
        return render_share_if_password_matches(request, share, password)

    def render_share_if_password_matches(request: Request, share, password: str) -> Response:
        if not verify_password(password.strip(), share["password_hash"]):
            return templates.TemplateResponse(
                request,
                "share_gate.html",
                {"share": share, "error": "访问密码错误，请重试。"},
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        html_path = settings.upload_dir / Path(share["filename"]).name
        if not html_path.exists():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
        raw_bytes = html_path.read_bytes()
        try:
            text = raw_bytes.decode("utf-8")
            response: Response = HTMLResponse(text)
        except UnicodeDecodeError:
            response = Response(content=raw_bytes, media_type="text/html")
        response.headers["Cache-Control"] = "no-store"
        return response

    def admin_error(
        request: Request,
        message: str,
        status_code: int = status.HTTP_400_BAD_REQUEST,
    ) -> HTMLResponse:
        response = templates.TemplateResponse(
            request,
            "admin.html",
            {
                "shares": build_share_view_models(request),
                "error": message,
                "message": None,
                "max_upload_mb": settings.max_upload_bytes // (1024 * 1024),
            },
            status_code=status_code,
        )
        response.headers["Cache-Control"] = "no-store"
        return response

    return app


def unique_slug(db_path: Path) -> str:
    while True:
        slug = uuid4().hex[:10]
        if db.get_share_by_slug(db_path, slug) is None:
            return slug


app = create_app()
