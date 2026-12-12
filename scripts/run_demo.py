#!/usr/bin/env python3
"""Start a local HTML Share Vault demo server with realistic sample HTML shares.

Usage:
    uv run python scripts/run_demo.py
    uv run python scripts/run_demo.py --port 8080 --reset
    uv run python scripts/run_demo.py --seed-only
"""

from __future__ import annotations

import argparse
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import httpx

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = PROJECT_ROOT / "data" / "demo"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
DEFAULT_ADMIN_USER = "admin"
DEFAULT_ADMIN_PASSWORD = "demo-password"
DEFAULT_API_TOKEN = "demo-api-token"

SAMPLE_PAGES: list[dict[str, str | None]] = [
    {
        "filename": "q4-product-metrics.html",
        "password": "metrics2026",
        "description": "Q4 产品核心指标周报（含 WAU、API 调用量与留存率）",
        "html": """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Q4 产品数据周报</title>
  <style>
    body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", sans-serif; background: #f8fafc; color: #0f172a; padding: 40px 20px; }
    .wrap { max-width: 820px; margin: 0 auto; }
    .hero { background: linear-gradient(135deg, #0f766e, #0284c7); color: #fff; padding: 28px 32px; border-radius: 16px; margin-bottom: 24px; }
    .hero h1 { margin: 0 0 6px; font-size: 1.7rem; }
    .hero p { margin: 0; opacity: 0.9; }
    .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 16px; margin-bottom: 24px; }
    .card { background: #fff; border: 1px solid #e2e8f0; border-radius: 12px; padding: 20px; }
    .metric { font-size: 2rem; font-weight: 700; color: #0f766e; margin: 6px 0; }
    .delta { font-size: 0.85rem; color: #15803d; font-weight: 600; }
    .bar-row { margin: 14px 0; }
    .bar-label { display: flex; justify-content: space-between; font-size: 0.9rem; margin-bottom: 6px; }
    .bar-track { height: 10px; background: #e2e8f0; border-radius: 999px; overflow: hidden; }
    .bar-fill { height: 100%; background: #0f766e; border-radius: 999px; }
  </style>
</head>
<body>
  <div class="wrap">
    <section class="hero">
      <h1>Q4 产品核心指标周报</h1>
      <p>内部加密分享页面 · 数据周期：2026-12-01 至 2026-12-12</p>
    </section>
    <section class="grid">
      <div class="card">
        <div>周活跃用户 (WAU)</div>
        <div class="metric">48,920</div>
        <div class="delta">+14.6% 环比增长</div>
      </div>
      <div class="card">
        <div>API 日均调用</div>
        <div class="metric">1.28M</div>
        <div class="delta">+22.3% 环比增长</div>
      </div>
      <div class="card">
        <div>次月留存率</div>
        <div class="metric">67.4%</div>
        <div class="delta">+3.1pp 提升</div>
      </div>
    </section>
    <section class="card">
      <h2 style="margin-top:0;">渠道转化分布</h2>
      <div class="bar-row">
        <div class="bar-label"><span>自然搜索</span><span>46%</span></div>
        <div class="bar-track"><div class="bar-fill" style="width:46%;"></div></div>
      </div>
      <div class="bar-row">
        <div class="bar-label"><span>开发者文档 / API</span><span>31%</span></div>
        <div class="bar-track"><div class="bar-fill" style="width:31%;"></div></div>
      </div>
      <div class="bar-row">
        <div class="bar-label"><span>老用户邀请</span><span>23%</span></div>
        <div class="bar-track"><div class="bar-fill" style="width:23%;"></div></div>
      </div>
    </section>
  </div>
</body>
</html>
""",
    },
    {
        "filename": "release-notes-v2.html",
        "password": "v2release",
        "description": "HTML 加密分享库 v2.0 发布说明与新特性汇总",
        "html": """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Release Notes v2.0</title>
  <style>
    body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; background: #fff; color: #1e293b; padding: 48px 20px; line-height: 1.7; }
    article { max-width: 720px; margin: 0 auto; }
    .tag { display: inline-block; padding: 3px 10px; border-radius: 999px; background: #f0fdfa; color: #0f766e; font-size: 0.82rem; font-weight: 600; }
    h1 { font-size: 2rem; margin: 12px 0 8px; }
    .item { border-left: 3px solid #0f766e; padding: 4px 0 4px 16px; margin: 18px 0; }
    code { background: #f1f5f9; padding: 2px 6px; border-radius: 4px; font-size: 0.9em; }
  </style>
</head>
<body>
  <article>
    <span class="tag">v2.0.0-rc1</span>
    <h1>HTML Share Vault 发布说明</h1>
    <p>本页面用于演示密码门禁下的技术文档 / 发布说明分发。</p>
    <div class="item">
      <strong>全新前端 UI</strong>
      <p>支持拖拽上传、随机生成提取码、密码显隐切换与删除二次确认。</p>
    </div>
    <div class="item">
      <strong>JSON API 支持</strong>
      <p>提供 <code>/api/shares</code> 全套接口，支持 Bearer Token 鉴权，方便 CI/CD 与自动化脚本直接推送 HTML 报告。</p>
    </div>
    <div class="item">
      <strong>安全与稳定性增强</strong>
      <p>采用 HMAC 签名会话 Cookie、上传体积限制、非 UTF-8 编码兼容及 SQLite 连接自动关闭。</p>
    </div>
  </article>
</body>
</html>
""",
    },
    {
        "filename": "design-review-checklist.html",
        "password": None,  # Demonstrate auto-generated 6-char pickcode via API
        "description": "上线前设计评审检查清单（暗色主题交互版）",
        "html": """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>设计评审清单</title>
  <style>
    body { margin: 0; font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", sans-serif; background: #0f172a; color: #e2e8f0; padding: 44px 20px; }
    main { max-width: 680px; margin: 0 auto; background: #1e293b; border: 1px solid #334155; border-radius: 16px; padding: 28px 32px; }
    h1 { margin-top: 0; color: #fff; }
    label { display: flex; align-items: center; gap: 10px; padding: 12px 14px; background: #0f172a; border-radius: 10px; margin-bottom: 10px; cursor: pointer; }
    input[type="checkbox"] { width: 18px; height: 18px; accent-color: #14b8a6; }
  </style>
</head>
<body>
  <main>
    <h1>上线前设计评审清单</h1>
    <p style="color:#94a3b8;">此页面通过 API 自动生成随机提取码上传。</p>
    <label><input type="checkbox" checked> 移动端与桌面端响应式布局检查</label>
    <label><input type="checkbox" checked> 空状态与错误提示文案清晰明确</label>
    <label><input type="checkbox"> 键盘 Tab 焦点顺序与对比度校验</label>
    <label><input type="checkbox"> 反代 HTTPS 下复制链接协议正确</label>
  </main>
</body>
</html>
""",
    },
]


def wait_for_health(base_url: str, server: subprocess.Popen, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if server.poll() is not None:
            raise RuntimeError(f"Demo server exited early with code {server.returncode}")
        try:
            resp = httpx.get(f"{base_url}/healthz", timeout=1.0)
            if resp.status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    raise RuntimeError(f"Server did not become healthy at {base_url} within {timeout}s")


def seed_via_api(base_url: str, api_token: str) -> list[dict]:
    headers = {"Authorization": f"Bearer {api_token}"}
    existing = httpx.get(f"{base_url}/api/shares", headers=headers, timeout=5.0)
    existing.raise_for_status()
    existing_items = existing.json()["items"]
    existing_names = {item["original_filename"] for item in existing_items}

    created: list[dict] = []
    for sample in SAMPLE_PAGES:
        filename = str(sample["filename"])
        if filename in existing_names:
            continue
        html_bytes = str(sample["html"]).encode("utf-8")
        data: dict[str, str] = {}
        if sample["password"]:
            data["password"] = sample["password"]
        if sample.get("description"):
            data["description"] = str(sample["description"])
        resp = httpx.post(
            f"{base_url}/api/shares",
            headers=headers,
            files={"file": (filename, html_bytes, "text/html")},
            data=data,
            timeout=10.0,
        )
        resp.raise_for_status()
        created.append(resp.json())

    final_list = httpx.get(f"{base_url}/api/shares", headers=headers, timeout=5.0)
    final_list.raise_for_status()
    return final_list.json()["items"]


def print_summary(
    *,
    base_url: str,
    data_dir: Path,
    admin_user: str,
    admin_password: str,
    api_token: str,
    shares: list[dict],
) -> None:
    print("\n" + "=" * 68)
    print("  HTML Share Vault Demo Ready")
    print("=" * 68)
    print(f"  Admin URL : {base_url}/login")
    print(f"  Username  : {admin_user}")
    print(f"  Password  : {admin_password}")
    print(f"  API Token : {api_token}")
    print(f"  Data Dir  : {data_dir}")
    print("-" * 68)
    print(f"  Seeded Shares ({len(shares)}):")
    for item in shares:
        print(f"    • {item['original_filename']} ({item['file_size']})")
        print(f"      Gate   : {item['share_url']}  (提取码: {item['pickcode']})")
        print(f"      Direct : {item['password_url']}")
    print("-" * 68)
    print("  Quick API examples:")
    print(f"    curl -H 'Authorization: Bearer {api_token}' {base_url}/api/shares")
    print(
        f"    curl -X POST -H 'Authorization: Bearer {api_token}' "
        f"-F 'file=@page.html' -F 'password=1234' {base_url}/api/shares"
    )
    print("=" * 68 + "\n")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run HTML Share Vault demo with seeded test data.")
    parser.add_argument("--host", default=DEFAULT_HOST, help=f"Bind host (default: {DEFAULT_HOST})")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help=f"Bind port (default: {DEFAULT_PORT})")
    parser.add_argument(
        "--data-dir",
        type=Path,
        default=DEFAULT_DATA_DIR,
        help=f"Isolated demo data directory (default: {DEFAULT_DATA_DIR})",
    )
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Delete existing demo data directory before seeding.",
    )
    parser.add_argument(
        "--seed-only",
        action="store_true",
        help="Seed demo data and exit without keeping the server running.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    data_dir: Path = args.data_dir.resolve()
    if args.reset and data_dir.exists():
        shutil.rmtree(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env.update(
        {
            "HTML_SHARE_DATA_DIR": str(data_dir),
            "HTML_SHARE_DB": str(data_dir / "app.db"),
            "HTML_SHARE_UPLOAD_DIR": str(data_dir / "uploads"),
            "HTML_SHARE_ADMIN_USER": DEFAULT_ADMIN_USER,
            "HTML_SHARE_ADMIN_PASSWORD": DEFAULT_ADMIN_PASSWORD,
            "HTML_SHARE_API_TOKEN": DEFAULT_API_TOKEN,
            "HTML_SHARE_SESSION_SECRET": "demo-session-secret-local-only",
        }
    )
    env.pop("HTML_SHARE_ADMIN_PASSWORD_HASH", None)

    base_url = f"http://{args.host}:{args.port}"
    cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "app.main:app",
        "--host",
        args.host,
        "--port",
        str(args.port),
    ]

    server = subprocess.Popen(cmd, cwd=PROJECT_ROOT, env=env)
    try:
        wait_for_health(base_url, server)
        shares = seed_via_api(base_url, DEFAULT_API_TOKEN)
        print_summary(
            base_url=base_url,
            data_dir=data_dir,
            admin_user=DEFAULT_ADMIN_USER,
            admin_password=DEFAULT_ADMIN_PASSWORD,
            api_token=DEFAULT_API_TOKEN,
            shares=shares,
        )
        if args.seed_only:
            return 0

        print("Demo server is running. Press Ctrl+C to stop.")
        while True:
            if server.poll() is not None:
                return server.returncode or 0
            time.sleep(0.5)
    except KeyboardInterrupt:
        print("\nStopping demo server...")
        return 0
    finally:
        if server.poll() is None:
            server.send_signal(signal.SIGTERM)
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()


if __name__ == "__main__":
    raise SystemExit(main())
