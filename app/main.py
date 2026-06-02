import os
import secrets
import shutil
from pathlib import Path
from uuid import uuid4

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from app import db
from app.security import hash_password, verify_password

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))


class Settings:
    def __init__(self) -> None:
        self.data_dir = Path(os.getenv("HTML_SHARE_DATA_DIR", "data"))
        self.db_path = Path(os.getenv("HTML_SHARE_DB", str(self.data_dir / "app.db")))
        self.upload_dir = Path(os.getenv("HTML_SHARE_UPLOAD_DIR", str(self.data_dir / "uploads")))
        self.admin_username = os.getenv("HTML_SHARE_ADMIN_USER", "admin")
        self.admin_password = os.getenv("HTML_SHARE_ADMIN_PASSWORD", "change-me")
        self.admin_password_hash = os.getenv("HTML_SHARE_ADMIN_PASSWORD_HASH")
        self.session_cookie = "html_share_session"
        self.session_secret = os.getenv("HTML_SHARE_SESSION_SECRET", secrets.token_hex(32))

    def verify_admin_password(self, password: str) -> bool:
        if self.admin_password_hash:
            return verify_password(password, self.admin_password_hash)
        return secrets.compare_digest(password, self.admin_password)


def create_app() -> FastAPI:
    settings = Settings()
    settings.upload_dir.mkdir(parents=True, exist_ok=True)
    db.init_db(settings.db_path)

    app = FastAPI(title="HTML Share Vault")
    app.state.settings = settings

    def is_authenticated(request: Request) -> bool:
        cookie_value = request.cookies.get(settings.session_cookie)
        return bool(cookie_value) and secrets.compare_digest(cookie_value, settings.session_secret)

    def require_admin(request: Request) -> None:
        if not is_authenticated(request):
            raise HTTPException(
                status_code=status.HTTP_303_SEE_OTHER,
                headers={"Location": "/login"},
            )

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request) -> Response:
        if is_authenticated(request):
            return RedirectResponse("/admin", status_code=status.HTTP_303_SEE_OTHER)
        return RedirectResponse("/login", status_code=status.HTTP_303_SEE_OTHER)

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/login", response_class=HTMLResponse)
    def login_form(request: Request, error: str | None = None) -> HTMLResponse:
        return templates.TemplateResponse(
            request,
            "login.html",
            {"error": error, "admin_username": settings.admin_username},
        )

    @app.post("/login")
    def login(request: Request, username: str = Form(...), password: str = Form(...)) -> Response:
        if username != settings.admin_username or not settings.verify_admin_password(password):
            return templates.TemplateResponse(
                request,
                "login.html",
                {"error": "Invalid username or password.", "admin_username": settings.admin_username},
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        response = RedirectResponse("/admin", status_code=status.HTTP_303_SEE_OTHER)
        response.set_cookie(
            settings.session_cookie,
            settings.session_secret,
            httponly=True,
            samesite="lax",
        )
        return response

    @app.post("/logout")
    def logout(_: None = Depends(require_admin)) -> Response:
        response = RedirectResponse("/login", status_code=status.HTTP_303_SEE_OTHER)
        response.delete_cookie(settings.session_cookie)
        return response

    @app.get("/admin", response_class=HTMLResponse)
    def admin(request: Request, _: None = Depends(require_admin)) -> HTMLResponse:
        return templates.TemplateResponse(
            request,
            "admin.html",
            {"shares": db.list_shares(settings.db_path), "message": request.query_params.get("message")},
        )

    @app.post("/admin/shares")
    def upload_share(
        request: Request,
        file: UploadFile = File(...),
        password: str = Form(...),
        _: None = Depends(require_admin),
    ) -> Response:
        original_filename = Path(file.filename or "").name
        if not original_filename.lower().endswith(".html"):
            return admin_error(request, "Only .html files are accepted.")
        if not password.strip():
            return admin_error(request, "A visitor password is required.")

        slug = unique_slug(settings.db_path)
        stored_filename = f"{slug}.html"
        destination = settings.upload_dir / stored_filename
        with destination.open("wb") as output:
            shutil.copyfileobj(file.file, output)

        db.create_share(
            settings.db_path,
            slug=slug,
            filename=stored_filename,
            original_filename=original_filename,
            password_hash=hash_password(password.strip()),
            pickcode=password.strip(),
        )
        return RedirectResponse("/admin?message=Share+uploaded", status_code=status.HTTP_303_SEE_OTHER)

    @app.post("/admin/shares/{share_id}/password")
    def update_password(
        request: Request,
        share_id: int,
        password: str = Form(...),
        _: None = Depends(require_admin),
    ) -> Response:
        if not password.strip():
            return admin_error(request, "A visitor password is required.")
        if db.get_share_by_id(settings.db_path, share_id) is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)

        db.update_share_password(settings.db_path, share_id, hash_password(password.strip()), password.strip())
        return RedirectResponse("/admin?message=Password+updated", status_code=status.HTTP_303_SEE_OTHER)

    @app.post("/admin/shares/{share_id}/delete")
    def delete_share(share_id: int, _: None = Depends(require_admin)) -> Response:
        share = db.delete_share(settings.db_path, share_id)
        if share is not None:
            (settings.upload_dir / share["filename"]).unlink(missing_ok=True)
        return RedirectResponse("/admin?message=Share+deleted", status_code=status.HTTP_303_SEE_OTHER)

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
                {"share": share, "error": "Incorrect password."},
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        html_path = settings.upload_dir / share["filename"]
        if not html_path.exists():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND)
        return HTMLResponse(html_path.read_text(encoding="utf-8"))

    def admin_error(request: Request, message: str) -> HTMLResponse:
        return templates.TemplateResponse(
            request,
            "admin.html",
            {"shares": db.list_shares(settings.db_path), "error": message, "message": None},
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    return app


def unique_slug(db_path: Path) -> str:
    while True:
        slug = uuid4().hex[:10]
        if db.get_share_by_slug(db_path, slug) is None:
            return slug


app = create_app()
