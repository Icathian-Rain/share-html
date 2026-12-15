import os
import sqlite3

from fastapi.testclient import TestClient


def make_client(tmp_path, monkeypatch, *, admin_password_hash=None, api_token=None):
    monkeypatch.setenv("HTML_SHARE_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("HTML_SHARE_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("HTML_SHARE_UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("HTML_SHARE_ADMIN_USER", "owner")
    monkeypatch.setenv("HTML_SHARE_ADMIN_PASSWORD", "secret")
    if admin_password_hash is not None:
        monkeypatch.setenv("HTML_SHARE_ADMIN_PASSWORD_HASH", admin_password_hash)
    else:
        monkeypatch.delenv("HTML_SHARE_ADMIN_PASSWORD_HASH", raising=False)
    if api_token is not None:
        monkeypatch.setenv("HTML_SHARE_API_TOKEN", api_token)
    else:
        monkeypatch.delenv("HTML_SHARE_API_TOKEN", raising=False)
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
    assert "用户名或密码错误" in failed.text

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
    assert "仅支持上传 .html 文件" in rejected.text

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
    assert "输入访问密码" in gate.text
    assert "Private page" not in gate.text

    wrong = client.post(f"/s/{share['slug']}", data={"password": "wrong"})
    assert wrong.status_code == 401
    assert "访问密码错误" in wrong.text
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
    assert "访问密码错误" in wrong.text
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


def test_session_cookie_is_signed_and_not_raw_secret(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)

    successful = login(client)
    cookie_header = successful.headers["set-cookie"]
    assert "html_share_session=" in cookie_header
    assert "test-session-secret" not in cookie_header
    assert "HttpOnly" in cookie_header

    tampered_client = make_client(tmp_path, monkeypatch)
    tampered_client.cookies.set("html_share_session", "test-session-secret")
    tampered = tampered_client.get("/admin", follow_redirects=False)
    assert tampered.status_code == 303
    assert tampered.headers["location"] == "/login"


def test_upload_rejects_empty_and_oversized_files(tmp_path, monkeypatch):
    monkeypatch.setenv("HTML_SHARE_MAX_UPLOAD_MB", "1")
    client = make_client(tmp_path, monkeypatch)
    login(client)

    empty = client.post(
        "/admin/shares",
        files={"file": ("empty.html", b"", "text/html")},
        data={"password": "abc"},
    )
    assert empty.status_code == 400
    assert "不能为空" in empty.text

    oversized = client.post(
        "/admin/shares",
        files={"file": ("big.html", b"a" * (1024 * 1024 + 10), "text/html")},
        data={"password": "abc"},
    )
    assert oversized.status_code == 413
    assert "超过上限" in oversized.text
    assert list((tmp_path / "uploads").iterdir()) == []


def test_non_utf8_html_renders_without_error_and_sets_no_store(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    login(client)
    gbk_html = "<meta charset='gbk'><h1>你好世界</h1>".encode("gbk")

    client.post(
        "/admin/shares",
        files={"file": ("gbk.html", gbk_html, "text/html")},
        data={"password": "gbk"},
    )
    share = get_only_share(tmp_path)

    response = client.get(f"/s/{share['slug']}?pwd=gbk")
    assert response.status_code == 200
    assert response.content == gbk_html
    assert response.headers.get("cache-control") == "no-store"


def test_admin_share_urls_respect_forwarded_headers(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    login(client)
    client.post(
        "/admin/shares",
        files={"file": ("proxy.html", b"<p>ok</p>", "text/html")},
        data={"password": "p123"},
    )
    share = get_only_share(tmp_path)

    admin = client.get(
        "/admin",
        headers={
            "X-Forwarded-Proto": "https",
            "X-Forwarded-Host": "share.example.com",
        },
    )
    assert admin.status_code == 200
    assert f"https://share.example.com/s/{share['slug']}" in admin.text
    assert f"https://share.example.com/s/{share['slug']}?pwd=p123" in admin.text


def test_api_requires_bearer_token_or_session(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch, api_token="my-secret-token")

    unauth = client.get("/api/shares")
    assert unauth.status_code == 401
    assert unauth.json() == {"detail": "Unauthorized"}

    wrong = client.get("/api/shares", headers={"Authorization": "Bearer wrong-token"})
    assert wrong.status_code == 401

    ok = client.get("/api/shares", headers={"Authorization": "Bearer my-secret-token"})
    assert ok.status_code == 200
    assert ok.json() == {"items": [], "total": 0}


def test_api_crud_lifecycle_with_bearer_token(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch, api_token="api-token-123")
    headers = {"Authorization": "Bearer api-token-123"}

    # Upload with explicit password
    created_resp = client.post(
        "/api/shares",
        headers=headers,
        files={"file": ("report.html", b"<h1>API Report</h1>", "text/html")},
        data={"password": "code123"},
    )
    assert created_resp.status_code == 201
    created = created_resp.json()
    assert created["original_filename"] == "report.html"
    assert created["pickcode"] == "code123"
    assert created["file_size_bytes"] == len(b"<h1>API Report</h1>")
    assert created["share_url"] == f"http://testserver/s/{created['slug']}"
    assert created["password_url"] == f"http://testserver/s/{created['slug']}?pwd=code123"
    assert "提取码：code123" in created["share_text"]

    # Upload without password -> auto-generated 6-char pickcode
    auto_resp = client.post(
        "/api/shares",
        headers=headers,
        files={"file": ("auto.html", b"<p>Auto</p>", "text/html")},
    )
    assert auto_resp.status_code == 201
    auto_share = auto_resp.json()
    assert len(auto_share["pickcode"]) == 6
    opened = client.get(f"/s/{auto_share['slug']}?pwd={auto_share['pickcode']}")
    assert opened.status_code == 200
    assert "<p>Auto</p>" in opened.text

    # List & Get
    listed = client.get("/api/shares", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["total"] == 2
    assert len(listed.json()["items"]) == 2

    fetched = client.get(f"/api/shares/{created['id']}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["slug"] == created["slug"]
    assert client.get("/api/shares/99999", headers=headers).status_code == 404

    # Update password
    bad_patch = client.patch(
        f"/api/shares/{created['id']}/password",
        headers=headers,
        json={"password": "   "},
    )
    assert bad_patch.status_code == 400

    patched = client.patch(
        f"/api/shares/{created['id']}/password",
        headers=headers,
        json={"password": "newpass"},
    )
    assert patched.status_code == 200
    assert patched.json()["pickcode"] == "newpass"
    assert client.get(f"/s/{created['slug']}?pwd=code123").status_code == 401
    assert client.get(f"/s/{created['slug']}?pwd=newpass").status_code == 200

    # Delete
    deleted = client.delete(f"/api/shares/{created['id']}", headers=headers)
    assert deleted.status_code == 200
    assert deleted.json() == {"deleted": True, "id": created["id"], "slug": created["slug"]}
    assert client.delete(f"/api/shares/{created['id']}", headers=headers).status_code == 404
    assert client.get(f"/s/{created['slug']}").status_code == 404


def test_api_upload_validation_and_session_fallback(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch)
    login(client)

    bad_ext = client.post(
        "/api/shares",
        files={"file": ("bad.txt", b"hello", "text/plain")},
    )
    assert bad_ext.status_code == 400
    assert ".html" in bad_ext.json()["detail"]

    empty = client.post(
        "/api/shares",
        files={"file": ("empty.html", b"", "text/html")},
    )
    assert empty.status_code == 400
    assert "不能为空" in empty.json()["detail"]

    ok = client.get("/api/shares")
    assert ok.status_code == 200
    assert ok.json() == {"items": [], "total": 0}


def test_description_upload_edit_and_copy_options_web_and_api(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch, api_token="desc-token")
    headers = {"Authorization": "Bearer desc-token"}

    # Upload via API with description (including newline normalization)
    created = client.post(
        "/api/shares",
        headers=headers,
        files={"file": ("weekly.html", b"<h1>Weekly</h1>", "text/html")},
        data={"password": "w123", "description": "  第一行\n第二行  "},
    )
    assert created.status_code == 201
    body = created.json()
    assert body["description"] == "第一行 第二行"
    assert body["share_text_with_description"].startswith("第一行 第二行\n分享链接：")
    assert body["password_text_with_description"] == f"第一行 第二行\n{body['password_url']}"

    # Visitor gate displays description
    gate = client.get(f"/s/{body['slug']}")
    assert gate.status_code == 200
    assert "第一行 第二行" in gate.text

    # Admin page shows description and copy-with-description toggle
    login(client)
    admin = client.get("/admin")
    assert admin.status_code == 200
    assert "第一行 第二行" in admin.text
    assert "复制时附带描述" in admin.text
    assert admin.text.count('id="description"') == 1

    # Update description via web form
    web_update = client.post(
        f"/admin/shares/{body['id']}/description",
        data={"description": "网页修改后的描述"},
        follow_redirects=False,
    )
    assert web_update.status_code == 303
    assert "网页修改后的描述" in client.get("/admin").text

    # Update description via API (and clear it)
    api_update = client.patch(
        f"/api/shares/{body['id']}/description",
        headers=headers,
        json={"description": "API 新描述"},
    )
    assert api_update.status_code == 200
    assert api_update.json()["description"] == "API 新描述"

    cleared = client.patch(
        f"/api/shares/{body['id']}/description",
        headers=headers,
        json={"description": ""},
    )
    assert cleared.status_code == 200
    assert cleared.json()["description"] == ""
    assert cleared.json()["share_text_with_description"] == cleared.json()["share_text"]
    assert client.patch(
        "/api/shares/99999/description",
        headers=headers,
        json={"description": "x"},
    ).status_code == 404


def test_llms_txt_and_guide_page(tmp_path, monkeypatch):
    client = make_client(tmp_path, monkeypatch, api_token="super-secret-do-not-leak")

    llms = client.get(
        "/llms.txt",
        headers={
            "X-Forwarded-Proto": "https",
            "X-Forwarded-Host": "share.example.com",
        },
    )
    assert llms.status_code == 200
    assert llms.headers["content-type"].startswith("text/markdown")
    assert llms.headers.get("x-robots-tag") == "noindex"
    assert "https://share.example.com/api/shares" in llms.text
    assert "/api/shares/{id}/file" in llms.text
    assert "/api/shares/{id}/description" in llms.text
    assert "super-secret-do-not-leak" not in llms.text

    guide = client.get("/guide")
    assert guide.status_code == 200
    assert guide.headers.get("x-robots-tag") == "noindex"
    assert "AI / API 接入指南" in guide.text
    assert "http://testserver/llms.txt" in guide.text
    assert "复制 AI 接入指令" in guide.text
    assert "super-secret-do-not-leak" not in guide.text


def test_replace_share_file_web_and_api(tmp_path, monkeypatch):
    monkeypatch.setenv("HTML_SHARE_MAX_UPLOAD_MB", "1")
    client = make_client(tmp_path, monkeypatch, api_token="replace-token")
    headers = {"Authorization": "Bearer replace-token"}
    login(client)

    # Create initial share via web
    client.post(
        "/admin/shares",
        files={"file": ("v1.html", b"<h1>Version 1</h1>", "text/html")},
        data={"password": "keepme", "description": "初版说明"},
    )
    share = get_only_share(tmp_path)
    slug = share["slug"]
    share_id = share["id"]

    # Web replace rejects non-html, empty, oversized without corrupting original file
    bad_ext = client.post(
        f"/admin/shares/{share_id}/file",
        files={"file": ("bad.txt", b"text", "text/plain")},
    )
    assert bad_ext.status_code == 400
    assert "仅支持上传 .html 文件" in bad_ext.text

    empty = client.post(
        f"/admin/shares/{share_id}/file",
        files={"file": ("empty.html", b"", "text/html")},
    )
    assert empty.status_code == 400
    assert "不能为空" in empty.text

    oversized = client.post(
        f"/admin/shares/{share_id}/file",
        files={"file": ("huge.html", b"x" * (1024 * 1024 + 10), "text/html")},
    )
    assert oversized.status_code == 413
    assert "超过上限" in oversized.text

    # Original HTML is intact and no leftover .tmp files exist
    assert client.get(f"/s/{slug}?pwd=keepme").text == "<h1>Version 1</h1>"
    assert [p.name for p in (tmp_path / "uploads").iterdir()] == [f"{slug}.html"]

    # Web replace 404 for unknown share
    assert (
        client.post(
            "/admin/shares/99999/file",
            files={"file": ("v2.html", b"<h1>V2</h1>", "text/html")},
        ).status_code
        == 404
    )

    # Web replace succeeds and preserves slug, password, description
    replaced_web = client.post(
        f"/admin/shares/{share_id}/file",
        files={"file": ("v2.html", b"<h1>Version 2</h1>", "text/html")},
        follow_redirects=False,
    )
    assert replaced_web.status_code == 303
    assert client.get(f"/s/{slug}?pwd=keepme").text == "<h1>Version 2</h1>"
    after_web = get_only_share(tmp_path)
    assert after_web["slug"] == slug
    assert after_web["original_filename"] == "v2.html"
    assert after_web["pickcode"] == "keepme"
    assert after_web["description"] == "初版说明"

    # API replace requires auth
    unauth_client = make_client(tmp_path, monkeypatch, api_token="replace-token")
    assert (
        unauth_client.put(
            f"/api/shares/{share_id}/file",
            files={"file": ("v3.html", b"<h1>Version 3</h1>", "text/html")},
        ).status_code
        == 401
    )

    # API replace validation & 404
    assert (
        unauth_client.put(
            f"/api/shares/{share_id}/file",
            headers=headers,
            files={"file": ("bad.md", b"# md", "text/markdown")},
        ).status_code
        == 400
    )
    assert (
        unauth_client.put(
            f"/api/shares/{share_id}/file",
            headers=headers,
            files={"file": ("huge.html", b"y" * (1024 * 1024 + 10), "text/html")},
        ).status_code
        == 413
    )
    assert (
        unauth_client.put(
            "/api/shares/99999/file",
            headers=headers,
            files={"file": ("v3.html", b"<h1>V3</h1>", "text/html")},
        ).status_code
        == 404
    )
    assert unauth_client.get(f"/s/{slug}?pwd=keepme").text == "<h1>Version 2</h1>"

    # API replace succeeds
    v3_bytes = b"<h1>Version 3 from API</h1>"
    replaced_api = unauth_client.put(
        f"/api/shares/{share_id}/file",
        headers=headers,
        files={"file": ("v3.html", v3_bytes, "text/html")},
    )
    assert replaced_api.status_code == 200
    body = replaced_api.json()
    assert body["id"] == share_id
    assert body["slug"] == slug
    assert body["original_filename"] == "v3.html"
    assert body["file_size_bytes"] == len(v3_bytes)
    assert body["pickcode"] == "keepme"
    assert body["description"] == "初版说明"
    assert unauth_client.get(f"/s/{slug}?pwd=keepme").text == "<h1>Version 3 from API</h1>"
    assert [p.name for p in (tmp_path / "uploads").iterdir()] == [f"{slug}.html"]
