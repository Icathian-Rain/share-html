# HTML 加密分享库 — 使用与接口文档

本文档说明如何通过 **JSON API** 或 **网页后台** 上传 HTML 文件、获取已上传的 HTML 列表以及管理分享链接。

---

## 1. 准备工作与鉴权

### 1.1 服务端配置环境变量

在启动服务前配置 `HTML_SHARE_API_TOKEN` 以启用 API 鉴权（未设置时 Bearer Token 鉴权处于关闭状态）：

```bash
export HTML_SHARE_API_TOKEN="$(openssl rand -hex 24)"
# 可选：反代部署时显式指定对外访问域名，确保返回的 share_url 为 https
export HTML_SHARE_PUBLIC_BASE_URL="https://share.example.com"
# 可选：单文件上传上限（MB，默认 20）
export HTML_SHARE_MAX_UPLOAD_MB=20
```

> 本地快速体验可直接运行内置 Demo 脚本：
> ```bash
> uv run python scripts/run_demo.py
> ```
> 默认地址 `http://127.0.0.1:8000`，管理员账号 `admin` / `demo-password`，API Token 为 `demo-api-token`。

### 1.2 鉴权方式

所有 `/api/shares` 接口均支持以下两种鉴权方式（任选其一）：

1. **Bearer Token（推荐，适用于脚本与程序集成）**
   ```http
   Authorization: Bearer <HTML_SHARE_API_TOKEN>
   ```
2. **管理员 Session Cookie**（通过 `POST /login` 登录后获得）

未通过鉴权时，接口统一返回 `401 Unauthorized`：

```json
{"detail": "Unauthorized"}
```

---

## 2. 上传 HTML 文件

- **接口**：`POST /api/shares`
- **请求格式**：`multipart/form-data`
- **表单字段**：
  - `file`（必填）：`.html` 文件，不能为空，默认最大 20 MB。
  - `password`（可选）：访客提取码。**不传该字段时，服务端会自动生成 6 位随机提取码**。
  - `description`（可选）：一句话描述（自动去除换行并限制 200 字符内）。

### 2.1 `curl` 示例

指定提取码和描述上传：

```bash
curl -X POST "http://127.0.0.1:8000/api/shares" \
  -H "Authorization: Bearer $HTML_SHARE_API_TOKEN" \
  -F "file=@report.html" \
  -F "password=mycode" \
  -F "description=Q4 产品数据周报"
```

不传密码，由服务端自动生成随机提取码：

```bash
curl -X POST "http://127.0.0.1:8000/api/shares" \
  -H "Authorization: Bearer $HTML_SHARE_API_TOKEN" \
  -F "file=@report.html"
```

### 2.2 Python 示例（`httpx`）

```python
import httpx

BASE_URL = "http://127.0.0.1:8000"
API_TOKEN = "demo-api-token"

with open("report.html", "rb") as f:
    resp = httpx.post(
        f"{BASE_URL}/api/shares",
        headers={"Authorization": f"Bearer {API_TOKEN}"},
        files={"file": ("report.html", f, "text/html")},
        data={"password": "mycode"},  # 省略 data 则自动生成 6 位提取码
        timeout=30.0,
    )

resp.raise_for_status()
share = resp.json()
print("分享链接:", share["share_url"])
print("提取码:", share["pickcode"])
print("免密直达链接:", share["password_url"])
print("完整分享文案:\n" + share["share_text"])
```

### 2.3 Node.js 示例（Node 18+ 原生 `fetch`）

```js
import fs from "node:fs";

const form = new FormData();
form.append("file", new Blob([fs.readFileSync("report.html")], { type: "text/html" }), "report.html");
form.append("password", "mycode"); // 可省略，自动生成提取码

const resp = await fetch("http://127.0.0.1:8000/api/shares", {
  method: "POST",
  headers: { Authorization: `Bearer ${process.env.HTML_SHARE_API_TOKEN}` },
  body: form,
});

if (!resp.ok) throw new Error(`Upload failed: ${resp.status} ${await resp.text()}`);
const share = await resp.json();
console.log(share.password_url);
```

### 2.4 成功响应示例（`201 Created`）

```json
{
  "id": 1,
  "slug": "a1b2c3d4e5",
  "original_filename": "report.html",
  "description": "Q4 产品数据周报",
  "file_size_bytes": 2740,
  "file_size": "2.7 KB",
  "pickcode": "mycode",
  "share_url": "http://127.0.0.1:8000/s/a1b2c3d4e5",
  "password_url": "http://127.0.0.1:8000/s/a1b2c3d4e5?pwd=mycode",
  "share_text": "分享链接：http://127.0.0.1:8000/s/a1b2c3d4e5\n提取码：mycode",
  "share_text_with_description": "Q4 产品数据周报\n分享链接：http://127.0.0.1:8000/s/a1b2c3d4e5\n提取码：mycode",
  "password_text_with_description": "Q4 产品数据周报\nhttp://127.0.0.1:8000/s/a1b2c3d4e5?pwd=mycode",
  "created_at": "2026-12-12 05:10:00",
  "updated_at": "2026-12-12 05:10:00"
}
```

### 2.5 常见错误码

| 状态码 | 含义 |
| --- | --- |
| `400` | 文件后缀不是 `.html`、文件内容为空或显式传入空白密码 |
| `401` | 缺少或错误的 Bearer Token / Session |
| `413` | 文件大小超过 `HTML_SHARE_MAX_UPLOAD_MB` 限制 |

---

## 3. 获取 HTML 列表与单条详情

### 3.1 获取全部列表

- **接口**：`GET /api/shares`
- **排序**：按创建时间倒序（最新上传在前）。

`curl` 示例：

```bash
curl -s "http://127.0.0.1:8000/api/shares" \
  -H "Authorization: Bearer $HTML_SHARE_API_TOKEN"
```

配合 `jq` 只打印文件名和带密码直达链接：

```bash
curl -s "http://127.0.0.1:8000/api/shares" \
  -H "Authorization: Bearer $HTML_SHARE_API_TOKEN" \
  | jq -r '.items[] | "\(.id)\t\(.original_filename)\t\(.password_url)"'
```

Python 示例：

```python
import httpx

resp = httpx.get(
    "http://127.0.0.1:8000/api/shares",
    headers={"Authorization": "Bearer demo-api-token"},
    timeout=10.0,
)
resp.raise_for_status()
data = resp.json()

print(f"共 {data['total']} 个分享：")
for item in data["items"]:
    print(f"- [{item['id']}] {item['original_filename']} ({item['file_size']}) -> {item['password_url']}")
```

响应示例（`200 OK`）：

```json
{
  "items": [
    {
      "id": 1,
      "slug": "a1b2c3d4e5",
      "original_filename": "report.html",
      "file_size_bytes": 2740,
      "file_size": "2.7 KB",
      "pickcode": "mycode",
      "share_url": "http://127.0.0.1:8000/s/a1b2c3d4e5",
      "password_url": "http://127.0.0.1:8000/s/a1b2c3d4e5?pwd=mycode",
      "share_text": "分享链接：http://127.0.0.1:8000/s/a1b2c3d4e5\n提取码：mycode",
      "created_at": "2026-12-12 05:10:00",
      "updated_at": "2026-12-12 05:10:00"
    }
  ],
  "total": 1
}
```

### 3.2 获取单个分享详情

- **接口**：`GET /api/shares/{share_id}`

```bash
curl -s "http://127.0.0.1:8000/api/shares/1" \
  -H "Authorization: Bearer $HTML_SHARE_API_TOKEN"
```

---

## 4. 替换页面、修改描述、修改提取码与删除分享

### 4.1 替换 HTML 页面（保留原链接与提取码）

- **接口**：`PUT /api/shares/{share_id}/file`
- **请求格式**：`multipart/form-data`
- **表单字段**：
  - `file`（必填）：新的 `.html` 文件，不能为空，默认最大 20 MB。
- **行为说明**：原位原子替换 HTML 文件内容，保留原有的 `slug`（分享链接）、访客提取码和描述；仅同步更新 `original_filename`、`file_size` 和 `updated_at`。校验失败或超限时不会破坏原有页面。

`curl` 示例：

```bash
curl -X PUT "http://127.0.0.1:8000/api/shares/1/file" \
  -H "Authorization: Bearer $HTML_SHARE_API_TOKEN" \
  -F "file=@report_v2.html"
```

Python 示例（`httpx`）：

```python
import httpx

with open("report_v2.html", "rb") as f:
    resp = httpx.put(
        "http://127.0.0.1:8000/api/shares/1/file",
        headers={"Authorization": "Bearer demo-api-token"},
        files={"file": ("report_v2.html", f, "text/html")},
        timeout=30.0,
    )

resp.raise_for_status()
share = resp.json()
print("已替换:", share["original_filename"], "链接不变:", share["share_url"])
```

成功后返回 `200 OK` 以及更新后的完整分享对象。

### 4.2 修改一句话描述

- **接口**：`PATCH /api/shares/{share_id}/description`
- **请求体**：JSON `{"description": "新的描述"}`（传空字符串 `""` 可清空描述）

```bash
curl -X PATCH "http://127.0.0.1:8000/api/shares/1/description" \
  -H "Authorization: Bearer $HTML_SHARE_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"description": "更新后的周报说明"}'
```

### 4.3 修改访客提取码

- **接口**：`PATCH /api/shares/{share_id}/password`
- **请求体**：JSON `{"password": "newcode"}`

```bash
curl -X PATCH "http://127.0.0.1:8000/api/shares/1/password" \
  -H "Authorization: Bearer $HTML_SHARE_API_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"password": "newcode"}'
```

成功后返回 `200 OK` 以及更新后的分享对象（其中的 `pickcode`、`password_url`、`share_text` 会同步更新，旧密码立即失效）。

### 4.4 删除分享

- **接口**：`DELETE /api/shares/{share_id}`

```bash
curl -X DELETE "http://127.0.0.1:8000/api/shares/1" \
  -H "Authorization: Bearer $HTML_SHARE_API_TOKEN"
```

成功后返回 `200 OK`：

```json
{"deleted": true, "id": 1, "slug": "a1b2c3d4e5"}
```

---

## 5. 访客访问方式

分享生成后，访客可通过两种链接访问：

1. **密码门禁链接**（`share_url`）：打开 `/s/{slug}` 后手动输入提取码。
2. **带密码直达链接**（`password_url`）：打开 `/s/{slug}?pwd=<提取码>` 直接渲染 HTML 页面。

---

## 6. 网页后台操作

打开 `/login` 登录后即可在管理后台可视化完成所有操作：

- 拖拽或点击上传 `.html` 文件，支持一键「随机生成」6 位提取码；
- 一键「复制分享文案」或「复制带密码链接」；
- 直接在线替换 HTML 页面（保留原链接和提取码）、修改描述/访客提取码或删除已有分享。
