# 后端目录与分层

应用代码位于 `src/peabean/api/`。先按职责分层，再在每层里按账号、作品、版本、任务等业务拆文件。

```text
src/peabean/
├── converter.py / color.py / palette.py / exports.py  原有独立算法与导出
└── api/
    ├── main.py                FastAPI 应用组装入口
    ├── cli.py                 server/admin/db/maintain 命令入口
    ├── worker.py              保留原来的 ARQ 启动入口
    ├── routes/                路径、请求参数、身份依赖、HTTP 响应
    │   ├── auth.py / users.py / assets.py
    │   ├── classification.py / projects.py / versions.py
    │   ├── jobs.py / shares.py / admin.py
    │   ├── dependencies.py    登录、验证邮箱、管理员检查及上下文构造
    │   └── responses.py       下载结果 → HTTP 响应
    ├── services/              业务流程、事务、所有权、配额和版本规则
    │   ├── auth.py / users.py / assets.py
    │   ├── classification.py / projects.py / versions.py
    │   ├── jobs.py / shares.py / admin.py
    │   ├── access.py          用户锁、归属、revision 与容量检查
    │   ├── limits.py          操作频率限制
    │   ├── deletion.py        永久删除作品的事务与文件清理
    │   ├── patterns.py        图纸校验及算法/导出适配
    │   └── artifacts.py       下载范围与分享内容检查
    ├── models/                Tortoise ORM 表和关系定义
    │   └── accounts.py / library.py / jobs.py / sharing.py / system.py
    ├── schemas/               Pydantic 请求模型及响应数据整形
    │   └── accounts.py / projects.py / conversion.py / responses.py / ...
    ├── infrastructure/        外部服务与文件基础设施
    │   └── database.py / storage.py / mail.py / queue.py
    ├── workers/               后台执行、重投与周期维护
    │   └── conversion.py / local.py / arq.py / maintenance.py
    ├── core/                  配置、安全、公共错误和服务上下文
    │   └── config.py / security.py / context.py / downloads.py / uploads.py
    ├── middleware/            请求体限制、请求 ID、日志及响应头
    ├── bootstrap/             启停生命周期及异常处理注册
    └── migrations/            原有历史数据库迁移
```

## 一次请求怎样流转

```mermaid
flowchart LR
    A[HTTP 请求] --> B[routes 参数与身份校验]
    B --> C[services 业务与事务]
    C --> D[models ORM 查询]
    C --> E[infrastructure 文件、邮件、队列]
    C --> F[数据或下载描述]
    F --> G[routes HTTP 响应]
    E --> H[workers 后台执行]
    H --> I[独立图像算法]
```

- **routes** 声明 URL、Query/Header/Form、Pydantic 请求体和登录依赖，将已经解析好的参数交给 services。业务路由不直接写 ORM 查询。
- **services** 负责业务决策：谁能修改、是否超过配额、事务锁顺序、版本冲突和任务状态。服务不读取 HTTP Request；所需的配置、存储、Redis、会话 ID 等通过 `ServiceContext` 明确传入。
- **models** 定义表结构与关系；**schemas** 定义输入格式与输出结构，两者分别维护。
- **infrastructure** 封装数据库连接、私有文件存储、邮件 outbox 与 Redis 投递。
- **workers** 负责执行与调度。ARQ Worker 的计算继续在独立进程里运行；本地 Worker 继续支持无 Redis 调试。

服务返回文件下载描述，由路由统一转换为 `FileResponse` 或 `Response`。上传服务依赖可读取和关闭的文件协议，具体的 FastAPI `UploadFile` 留在路由层。

## 推荐阅读顺序

以保存作品元数据为例：

1. `main.py`：看应用如何注册生命周期、中间件和路由。
2. `routes/projects.py`：找到 `update_project`，了解入口参数。
3. `schemas/projects.py`：查看 `ProjectPatch` 的字段与校验。
4. `services/projects.py`：查看业务流程和事务。
5. `services/access.py`：查看所有权、锁和 revision 检查。
6. `models/library.py`：查看作品、版本、原图之间的关系。

图像转换链路为：`routes/jobs.py` → `services/jobs.py` → `infrastructure/queue.py` → `workers/conversion.py` → `services/patterns.py` → 原有算法。

## 兼容性约定

- URL、请求参数、响应描述和 operation ID 保持原有契约。
- 启动仍使用 `peabean-server` 或 `peabean.api.main:app`；ARQ 仍使用 `peabean.api.worker.WorkerSettings`。
- Tortoise 配置入口更新为 `peabean.api.infrastructure.database.TORTOISE_ORM`，已在 `pyproject.toml` 配好。
- ORM 模型仍从 `peabean.api.models` 统一导出，app label 和表名不变。
- 历史迁移逐字保留。ID 默认函数保留历史公开导入路径，避免移动文件被识别为数据库字段变化。
- 原有算法及 CLI 模块保持独立。

`tests/test_layers.py` 约束依赖方向，`tests/test_api.py` 验证功能流程，`tests/test_conversion.py` 验证独立算法。
