import os
import sqlite3

from fastapi.testclient import TestClient


def make_client(tmp_path, monkeypatch, *, admin_password_hash=None):
    monkeypatch.setenv("HTML_SHARE_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("HTML_SHARE_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("HTML_SHARE_UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("HTML_SHARE_ADMIN_USER", "owner")
    monkeypatch.setenv("HTML_SHARE_ADMIN_PASSWORD", "secret")
    if admin_password_hash is not None:
        monkeypatch.setenv("HTML_SHARE_ADMIN_PASSWORD_HASH", admin_password_hash)
    else:
        monkeypatch.delenv("HTML_SHARE_ADMIN_PASSWORD_HASH", raising=False)
    monkeypatch.setenv("HTML_SHARE_SESSION_SECRET", "test-session-secret")

    from app.main import create_app

    return TestClient(create_app())


def login(client):
    return client.post(
        "/login",
        data={"username": "owner", "password": "secret"},
        follow_redirects=False,
    )


def get_only_share(tmp_path):
    with sqlite3.connect(tmp_path / "test.db") as connection:
        connection.row_factory = sqlite3.Row
        return connection.execute("SELECT * FROM shares").fetchone()


def test_healthz(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)

    response = client.get("/healthz")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_admin_requires_login_and_accepts_valid_credentials(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)

    protected = client.get("/admin", follow_redirects=False)
    assert protected.status_code == 303
    assert protected.headers["location"] == "/login"

    failed = client.post("/login", data={"username": "owner", "password": "wrong"})
    assert failed.status_code == 401
    assert "Invalid username or password" in failed.text

    successful = login(client)
    assert successful.status_code == 303
    assert successful.headers["location"] == "/admin"
    assert "html_share_session" in successful.headers["set-cookie"]


def test_admin_login_prefers_password_hash(tmp_path, monkeypatch):
    from app.security import hash_password

    client = make_client(tmp_path, monkeypatch, admin_password_hash=hash_password("hashed-secret"))

    plaintext_fallback = client.post(
        "/login",
        data={"username": "owner", "password": "secret"},
    )
    assert plaintext_fallback.status_code == 401

    successful = client.post(
        "/login",
        data={"username": "owner", "password": "hashed-secret"},
        follow_redirects=False,
    )
    assert successful.status_code == 303
    assert successful.headers["location"] == "/admin"


def test_upload_accepts_html_only_and_stores_hashed_password(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    login(client)

    rejected = client.post(
        "/admin/shares",
        files={"file": ("note.txt", b"not html", "text/plain")},
        data={"password": "visitor"},
    )
    assert rejected.status_code == 400
    assert "Only .html files are accepted" in rejected.text

    uploaded = client.post(
        "/admin/shares",
        files={"file": ("page.html", b"<h1>Hello</h1>", "text/html")},
        data={"password": "visitor"},
        follow_redirects=False,
    )
    assert uploaded.status_code == 303

    share = get_only_share(tmp_path)
    assert share is not None
    assert share["original_filename"] == "page.html"
    assert share["password_hash"] != "visitor"
    assert share["password_hash"].startswith("pbkdf2_sha256$")
    assert (tmp_path / "uploads" / share["filename"]).read_text() == "<h1>Hello</h1>"


def test_public_share_requires_correct_password(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    login(client)
    client.post(
        "/admin/shares",
        files={"file": ("page.html", b"<h1>Private page</h1>", "text/html")},
        data={"password": "visitor"},
    )
    share = get_only_share(tmp_path)

    gate = client.get(f"/s/{share['slug']}")
    assert gate.status_code == 200
    assert "Enter password" in gate.text
    assert "Private page" not in gate.text

    wrong = client.post(f"/s/{share['slug']}", data={"password": "wrong"})
    assert wrong.status_code == 401
    assert "Incorrect password" in wrong.text
    assert "Private page" not in wrong.text

    correct = client.post(f"/s/{share['slug']}", data={"password": "visitor"})
    assert correct.status_code == 200
    assert correct.headers["content-type"].startswith("text/html")
    assert "<h1>Private page</h1>" in correct.text


def test_admin_shows_baidu_style_share_text_and_embedded_password_link(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    login(client)
    client.post(
        "/admin/shares",
        files={"file": ("demo.html", b"<h1>Demo share</h1>", "text/html")},
        data={"password": "pickcode"},
    )
    share = get_only_share(tmp_path)

    admin = client.get("/admin")

    assert admin.status_code == 200
    assert "分享链接：" in admin.text
    assert f"http://testserver/s/{share['slug']}" in admin.text
    assert "提取码：pickcode" in admin.text
    assert f"http://testserver/s/{share['slug']}?pwd=pickcode" in admin.text
    assert "复制分享文案" in admin.text
    assert "复制带密码链接" in admin.text


def test_embedded_password_link_opens_share_on_get(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    login(client)
    client.post(
        "/admin/shares",
        files={"file": ("demo.html", b"<h1>Embedded password</h1>", "text/html")},
        data={"password": "openme"},
    )
    share = get_only_share(tmp_path)

    wrong = client.get(f"/s/{share['slug']}?pwd=wrong")
    assert wrong.status_code == 401
    assert "Incorrect password" in wrong.text
    assert "Embedded password" not in wrong.text

    correct = client.get(f"/s/{share['slug']}?pwd=openme")
    assert correct.status_code == 200
    assert correct.headers["content-type"].startswith("text/html")
    assert "<h1>Embedded password</h1>" in correct.text


def test_password_update_and_delete_share(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    login(client)
    client.post(
        "/admin/shares",
        files={"file": ("page.html", b"<p>Updated gate</p>", "text/html")},
        data={"password": "old"},
    )
    share = get_only_share(tmp_path)

    updated = client.post(
        f"/admin/shares/{share['id']}/password",
        data={"password": "new"},
        follow_redirects=False,
    )
    assert updated.status_code == 303
    assert client.post(f"/s/{share['slug']}", data={"password": "old"}).status_code == 401
    assert client.post(f"/s/{share['slug']}", data={"password": "new"}).status_code == 200

    deleted = client.post(f"/admin/shares/{share['id']}/delete", follow_redirects=False)
    assert deleted.status_code == 303
    assert client.get(f"/s/{share['slug']}").status_code == 404
    assert not os.path.exists(tmp_path / "uploads" / share["filename"])
