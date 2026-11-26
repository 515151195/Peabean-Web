# Peabean 后端使用与设计

FastAPI + Tortoise ORM，已接入原有算法。MySQL + Redis + ARQ 为完整运行方式；SQLite + 本地后台循环用于不依赖外部服务的接口开发。现有 CLI 与算法文件保持兼容。

目录职责、调用链和推荐阅读顺序见 [后端分层说明](ARCHITECTURE.md)。

## 先在本机启动

```bash
cd /Users/a5151/peabean-web
uv sync --locked
uv run peabean-server
```

打开 http://127.0.0.1:8000/docs 查看并调用接口。`/health` 检查进程，`/ready` 检查数据库及所选任务后端。

不需要先创建 `.env`。默认使用 `data/peabean.sqlite3`，启动时应用已有迁移，文件在 `data/storage/`，测试邮件在 `data/mail/`。签名密钥首次运行生成到 `data/.secret-key`，重启后继续使用。需要自定义时复制 `.env.example` 为 `.env`。

### 注册、验证与登录

1. 调用 `POST /api/v1/auth/register`，填写以下 JSON。
2. 等待本地邮件 Worker 写出 `data/mail/*.eml`，用文本编辑器查看其中链接，浏览器打开并点击确认。GET 打开链接不会直接消耗令牌。
3. 在 Swagger 的 **Authorize** 中填写用户名或邮箱及密码。也可调用 `/auth/login`，前端自行保存返回的 Bearer access token 和 refresh token。

```json
{
  "username": "douyou",
  "email": "douyou@example.com",
  "password": "choose-your-password-123",
  "nickname": "豆友"
}
```

示例密码只用于说明请求结构，请自行选择。未验证邮箱的账号可登录、查看及修改个人资料、重发验证邮件；验证后才可上传、转换和使用作品库。

访问令牌默认 15 分钟，刷新令牌 14 天；刷新会轮换刷新令牌，旧凭据不能再次使用。退出当前设备立即撤销该会话，修改密码、确认新邮箱、退出所有设备会使旧登录失效。

### 转换并保存第一件作品

1. `POST /assets`：multipart 上传图片，字段名 `file`，得到 `asset_id`。
2. `POST /projects`：创建作品，记录返回的 `id` 与 `revision`。
3. `POST /projects/{id}/conversions`：传原图 ID、当前 revision 和转换参数，得到任务 ID。
4. `GET /jobs/{id}`：轮询，直到 `succeeded` 或 `failed`；成功后取得 `result_version_id`。
5. `GET /projects/{id}/versions/{version_id}`：读取图纸数据。
6. `GET /projects/{id}/versions/{version_id}/files/grid.png`：下载图纸。大图按 `grid-r1-c1.png` 等名称分块。

上述相对路径均有 `/api/v1` 前缀。

```json
{
  "asset_id": "上传接口返回的ID",
  "expected_revision": 0,
  "options": {
    "width": 64,
    "max_colors": 32,
    "mode": "area",
    "distance": "lab",
    "outline": 0
  }
}
```

`options` 使用原算法的参数含义；API 中 `max_colors: null` 表示不限色（CLI 用 `--max-colors 0`）。宽高只能给一个，默认保持比例。请求可附 `Idempotency-Key`；相同 key 与相同内容返回原任务，不重复创建；换内容需换 key。

本地 Worker 自动处理队列。ARQ 模式下必须单独启动 Worker；API 只创建持久化任务并入队。

## 已实现的功能

| 模块 | 内容 |
| --- | --- |
| 账号 | 注册、用户名/邮箱登录、邮箱验证、忘记密码、修改密码、修改邮箱 |
| 会话 | JWT access、轮换 refresh、退出当前设备/所有设备、查看和撤销设备会话 |
| 个人资料 | 昵称、简介、头像上传/读取/移除 |
| 账号注销 | 立即停用、撤销会话与分享，7 天内邮件恢复，期满清理 |
| 作品库 | 新建、改名、描述、收藏、搜索、排序、分页、复制 |
| 分类 | 一级文件夹与标签；删除文件夹时作品移到根目录 |
| 回收站 | 软删除、30 天内恢复、主动永久删除、到期自动清理 |
| 版本 | 重新生成、手工网格保存、列表、读取、切换、删除非当前版本 |
| 转换任务 | 状态查询、取消、失败重试、幂等创建、租约恢复 |
| 下载 | 现有 PNG、分块图纸、JSON、CSV、图例等文件 |
| 分享 | 固定版本、30 天默认有效期、创建后可撤销、匿名只读与下载、登录后复制 |
| 管理员 | 用户查询与封禁、任务查询、统计、审计；私有图纸访问需额外权限及原因 |

算法、PDF、前端编辑器、Agent 沿用后续迭代安排。这里已经提供保存前端手工格子的后端接口。

### 作品版本和冲突处理

作品的 `revision` 表示整个作品的修改序号。修改元数据、切换版本、生成新图纸、保存网格、删除旧版本等操作都会增加它。更新请求必须传 `expected_revision`；不匹配返回 `409 revision_conflict`，前端应重新读取并提示用户，不自动覆盖。

转换任务也绑定创建时的 revision。如果用户在等待转换时改了作品，旧任务不会覆盖新状态；会失败并提示冲突。用户确认后，可以用当前 revision 显式重试。

手工编辑时，向 `POST /projects/{id}/versions` 发送 `base_version_id`、`expected_revision` 和完整 `cells` 二维数组。网格尺寸须与基础版本一致，每格为该版本色卡中的色号或 `null`。服务端重算用量并创建版本，不信任客户端提供的统计。

版本号单调增加，不因删除旧版本重新使用。作品最多保留 50 个版本。撤销、重做的逐笔交互由前端实现；后端保存用户明确提交的检查点。

### 分享的具体边界

- 私有资源每次请求检查 owner；管理员不会绕过普通作品接口的 owner 限制。
- 分享令牌只在创建时返回，数据库仅存哈希；忘记链接可撤销后重新创建。
- 分享固定到某个版本。后来编辑原作品不会改变已分享的图纸格子。
- 分享不提供原图、原图对比图或采样图；公开 JSON 会移除原图文件名与摘要。
- 接收者复制后得到独立作品，不能反向修改原作，也不会获得原图。
- 移入回收站、账号注销或封禁会撤销分享；恢复作品和解封不会自动恢复旧链接。
- 分享标题与简介使用作品当前元数据，图纸内容使用被固定的版本。

## 配额

| 项目 | 默认限制 |
| --- | --- |
| 作品 | 200 件，含回收站 |
| 文件夹 / 标签 | 100 / 200 |
| 每件作品版本 | 50 |
| 存储 | 500 MiB |
| 每日新转换任务 | 100 次，UTC 零点重置 |
| 同时排队或处理任务 | 每人 2 个 |
| 单张原图 | 20 MiB、2500 万像素，沿用算法限制 |
| 头像 | 输入 5 MiB，重编码为最长边 512 像素的 PNG |
| 每件作品有效分享链接 | 20 条 |

存储计入原图、头像、图纸 JSON 和导出文件；JSON 在数据库与导出文件的两份存储均计入。删除作品不会返还已用的当天转换次数。完成/失败/取消任务的原图，若没有版本或活动任务引用，超过 24 小时后回收。清理后旧失败任务可能无法再用原图重试，需要重新上传。

各主要配额可通过 `PEABEAN_` 环境变量调整，示例见 `.env.example`。此外，登录、邮件操作、上传、保存和分享有独立频率限制。

## MySQL + Redis + ARQ + Mailpit

### 本地 Docker Compose

需要先安装并启动 Docker。使用独立数据卷，不接管电脑上已有的 MySQL 数据。

```bash
cd /Users/a5151/peabean-web
python3 scripts/configure_compose.py
docker compose up --build
```

配置脚本只生成新的 `.env`，拒绝覆盖已有文件。如果你已经复制过 `.env.example`，在现有 `.env` 追加三个独立随机值：`MYSQL_PASSWORD`、`MYSQL_ROOT_PASSWORD`、`PEABEAN_SECRET_KEY`。可分别用 `python3 -c 'import secrets; print(secrets.token_urlsafe(48))'` 生成。

- API / Swagger：http://127.0.0.1:8000/docs
- Mailpit 收件箱：http://127.0.0.1:8025
- MySQL：`127.0.0.1:3307`，数据库与用户名均为 `peabean`，密码见本地 `.env`
- Redis：`127.0.0.1:6380`

Compose 先运行迁移容器，再启动 API 与 Worker。API 和 Worker 共享文件卷，MySQL、Redis 各自持久化。此 Compose 是本地完整栈配置，端口仅绑定回环地址，邮件被 Mailpit 捕获。

停止用 `docker compose down`，它保留数据卷。更新代码后重新 `docker compose up --build`。

### 使用已有的 MySQL 和 Redis

新建专用数据库和数据库账号，填入 `.env`：

```dotenv
PEABEAN_DATABASE_URL=mysql://peabean:URL编码后的密码@127.0.0.1:3306/peabean
PEABEAN_TASK_BACKEND=arq
PEABEAN_REDIS_URL=redis://127.0.0.1:6379/0
```

```bash
uv run peabean-db
uv run peabean-server
# 另一个终端、同一个项目目录：
uv run arq peabean.api.worker.WorkerSettings
```

ARQ 中的图像计算在独立进程执行；本地模式在后台线程执行。任务先写数据库，Redis 短暂故障由 Worker 定时重新投递；租约到期可恢复中断任务，提交时检查租约令牌与作品 revision，重复执行不会重复创建版本。

## 管理员

无默认管理员或硬编码密码。在项目环境内运行：

```bash
uv run peabean-admin --username your_admin --email your_admin@example.com
```

新账号交互输入密码；同用户名、同邮箱的现有可用账号会提升权限。该命令将邮箱标记为已验证。默认无私有图纸访问权，需要显式加 `--allow-private-content`。私有内容检查接口必须提供原因并留下审计记录。日常管理员接口不提供通过 HTTP 自行提升该权限的能力。

Compose 内用 `docker compose exec api peabean-admin --username ... --email ...`。

## 数据库迁移、检查与维护

```bash
uv run peabean-db
uv run python -m tortoise history
# 以后修改 models.py 后生成新的迁移：
uv run python -m tortoise makemigrations --name describe_change
uv run peabean-db

uv run pytest -q
uv run ruff check src/peabean/api tests scripts
uv run peabean-maintain
```

本地模式定时执行维护；ARQ 模式每 5 分钟执行维护并每 15 秒重新投递待处理任务和邮件。手动维护命令不会修改原有输入图片目录，只处理后端自有的数据。

测试使用独立临时 SQLite 数据库和合成图片，覆盖真实迁移及账号、权限、版本、配额、分享、清理等流程。本机若没有 Docker / Redis，不能据此声称 MySQL + Redis + ARQ 的整个部署已经实际联调；这些需要启动完整栈后确认。

## 公开部署时的配置

正式部署将 `PEABEAN_ENVIRONMENT=production`，必须提供至少 32 字符密钥、MySQL、ARQ、真实 SMTP 和 HTTPS `PUBLIC_URL`。SMTP TLS 根据服务商设置 `SMTP_STARTTLS` 或 `SMTP_USE_TLS`。API 与 Worker 共享持久化文件目录，迁移单独运行，设置 `PEABEAN_AUTO_MIGRATE=false`。

Bear​er token 在前端请求头传递，不使用跨站 Cookie。请求日志记录路由模板，不记录邮箱操作 token、分享令牌或密码；若自行用 uvicorn 启动，也应关闭包含原始请求 URL 的 access log。

## 模板来源

参考并改编 FastAPI 官方 [full-stack-fastapi-template](https://github.com/fastapi/full-stack-fastapi-template)，固定参考提交 `77e550a73bb49dd2967622c5ed11bf7a49603c93`。采用其 `security.py` 的 Argon2 / PyJWT 基础写法，按本项目扩展会话和令牌用途。该模板的 SQLModel / PostgreSQL 数据层未直接搬入；作品库、任务和 Tortoise 模型按本项目业务实现。

MIT 许可随包保留在 `src/peabean/api/FASTAPI_TEMPLATE_LICENSE.txt`，详见 `THIRD_PARTY_NOTICES.md`。
