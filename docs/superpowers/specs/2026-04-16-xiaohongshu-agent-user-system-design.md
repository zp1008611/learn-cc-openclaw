# 小红书图文自动生成 Agent — 多用户系统设计文档

## 1. 项目概述

基于原单用户版设计，重构为**多用户隔离系统**。每个用户拥有独立的账号、聊天记录、主题配置和定时任务。用户通过邮箱密码登录后进入对话界面，与 Agent 多轮对话确定主题，Agent 按用户设定的 cron 时间每日自动生成不重复图文并发送至用户邮箱。

## 2. 技术栈

- **后端**：Python + FastAPI
- **数据库**：PostgreSQL（用户数据、聊天记录、配置、历史记录、APScheduler Job 持久化）
- **调度**：APScheduler + SQLAlchemyJobStore
- **LLM**：Anthropic SDK（通过 OpenRouter 代理）
- **图文渲染**：复用 `Auto-Redbook-Skills/scripts/render_xhs.py`
- **邮件发送**：Resend API
- **流式对话**：SSE（Server-Sent Events）
- **前端**：原生 HTML + 少量 JS

## 3. 目录结构

```
xiaohongshu_agent_demo/
├── main.py                    # FastAPI 入口 + APScheduler 初始化
├── .env                       # PG 连接串、Resend API Key、FROM_EMAIL 等
├── alembic/                   # 数据库迁移
├── models/                    # SQLAlchemy ORM 模型
│   ├── base.py
│   ├── user.py
│   ├── session.py
│   ├── conversation.py
│   ├── config.py
│   ├── chat.py
│   └── history.py
├── schemas/                   # Pydantic 请求/响应模型
├── services/                  # 业务逻辑
│   ├── db.py
│   ├── auth.py                # 鉴权中间件 + get_current_user
│   ├── session_store.py       # session 存储抽象（V1 用 PG）
│   ├── image_store.py         # 图片存储抽象（V1 本地文件）
│   ├── llm.py
│   ├── tools.py               # Agent 工具池
│   ├── image_gen.py           # 渲染小红书图片
│   ├── email_sender.py        # Resend 封装
│   ├── memory_store.py        # 记忆读写（preferences + history）
│   └── scheduler.py           # APScheduler 初始化 + 任务注册
├── core/
│   ├── agent.py               # agent_loop（流式/阻塞）
│   └── context_compact.py
├── routers/
│   ├── auth.py                # /auth/register /login /logout
│   ├── chat.py                # SSE 流式对话
│   └── config.py              # 用户配置 CRUD
├── skills/
│   └── xiaohongshu_writer/
│       └── SKILL.md
├── generated/{user_id}/       # 本地图片存储（按用户 UUID 隔离）
└── static/                    # 前端 HTML/JS
    ├── login.html
    ├── chat.html
    └── app.js
```

## 4. 数据模型

### 4.1 用户与认证

```sql
users
- id (UUID, PK)
- email (TEXT, UNIQUE, NOT NULL)
- password_hash (TEXT, NOT NULL)           -- bcrypt
- email_verified (BOOLEAN, DEFAULT false)
- is_active (BOOLEAN, DEFAULT true)
- created_at (TIMESTAMPTZ)
- last_login_at (TIMESTAMPTZ)
- updated_at (TIMESTAMPTZ)

user_sessions
- id (UUID, PK)                            -- session_id，写入 Cookie
- user_id (UUID, FK → users.id, NOT NULL)
- expires_at (TIMESTAMPTZ, NOT NULL)
- created_at (TIMESTAMPTZ)
- INDEX (user_id), INDEX (expires_at)

conversations
- id (UUID, PK)
- user_id (UUID, FK → users.id, UNIQUE)    -- V1 一用户一会话
- created_at (TIMESTAMPTZ)
- updated_at (TIMESTAMPTZ)
```

### 4.2 业务配置

```sql
user_configs
- user_id (UUID, FK → users.id, PK)
- cron_expression (TEXT, NOT NULL)         -- 如 '0 9 * * *'
- timezone (TEXT, NOT NULL)                -- 如 'Asia/Shanghai'
- target_email (TEXT, NOT NULL)
- topic (TEXT, nullable)                   -- agent 对话总结后写入，用户只读
- enabled (BOOLEAN, DEFAULT true)
- preferences_json (JSONB, DEFAULT '{}')
- created_at (TIMESTAMPTZ)
- updated_at (TIMESTAMPTZ)
```

`preferences_json` schema：
```json
{
  "style": "干货型",
  "emoji_usage": "克制，每段最多1个",
  "tag_count": "5-8个",
  "tone": "理性种草，不过度煽情",
  "format": "分段清晰，多用 emoji 列表",
  "avoid": ["夸张标题党", "过度滤镜描述"]
}
```

### 4.3 聊天记录与生成历史

```sql
chat_messages
- id (UUID, PK)
- user_id (UUID, FK, NOT NULL)
- conversation_id (UUID, FK → conversations.id, NOT NULL)
- role (TEXT, NOT NULL)                    -- system / user / assistant / tool
- content (TEXT)
- metadata (JSONB, NULL)                   -- 工具名、输入、结果等结构化数据
- created_at (TIMESTAMPTZ)
- INDEX (user_id, conversation_id, created_at)

generation_history
- id (UUID, PK)
- user_id (UUID, FK, NOT NULL)
- topic (TEXT)
- title (TEXT)
- angle (TEXT)
- summary (TEXT)
- tags (TEXT[])
- image_paths (TEXT[])                     -- 相对路径 generated/{user_id}/...
- status (TEXT)                            -- success / failed
- error_msg (TEXT, nullable)
- created_at (TIMESTAMPTZ)
- INDEX (user_id, created_at DESC)
```

## 5. 认证与会话

### 5.1 注册与登录

- **注册**：`POST /auth/register`，bcrypt 哈希密码，写入 `users` 和 `conversations`，`user_configs` 写入默认值
- **登录**：`POST /auth/login`，bcrypt 校验，创建 `user_sessions`，设置 `session_id` HTTP-only Cookie
- **登出**：`POST /auth/logout`，删除 session，清 Cookie

### 5.2 Cookie 设置

- `HttpOnly=true`
- `Secure=true`（生产环境 HTTPS）
- `SameSite=Lax`

### 5.3 鉴权中间件

- 位置：`services/auth.py`
- 行为：读取 `Cookie: session_id`，查 `user_sessions` 表且未过期
- 失败：Web 请求重定向 `/login`；API 请求返回 `401 {"detail": "Unauthorized"}`
- 使用方式：`Depends(get_current_user)`

### 5.4 Session 清理

- APScheduler 每日 03:00 UTC 执行：`DELETE FROM user_sessions WHERE expires_at < NOW()`
- Session 有效期：7–30 天（写入配置，不硬编码）

## 6. 后端架构

### 6.1 核心抽象（预留扩展点）

| 抽象接口 | V1 实现 | 未来扩展 |
|---------|--------|---------|
| `session_store` | `PGSessionStore` | `RedisSessionStore` |
| `image_store` | `LocalImageStore` | `S3ImageStore` |
| `memory_store` | 直接读 `user_configs` / `generation_history` 表 | 可能加向量检索层 |

### 6.2 Agent 调度策略

- **每个用户一个独立 cron job**，动态注册到 APScheduler
- 用户注册或修改 `cron_expression` / `timezone` 时，调用 `scheduler.reschedule_user_job(user_id, cron_expression, timezone)`
- APScheduler 使用 `SQLAlchemyJobStore` 持久化到同一 PG，服务重启后 job 自动恢复
- **多 worker 限制**：V1 部署限定 `uvicorn --workers 1`，避免重复调度

### 6.3 图片存储与清理策略

- 存储路径：`generated/{user_id}/{date}/cover.png` 等
- 邮件发送成功：**保留 24 小时后删除**
- 邮件发送失败：**保留 3 天后删除**
- `generation_history.image_paths` 记录相对路径，文件实际存磁盘，未来迁 S3 时只改 `image_store` 读写层

### 6.4 运行日志

- **不暴露任何 Web API**，仅写入本地文件 `logs/app.log`
- 开发者通过 SSH 或外部日志平台查看

## 7. 前端页面设计

### 7.1 `/login`（`static/login.html`）

- 邮箱输入框
- 密码输入框
- 登录按钮 + 「去注册」切换链接
- 注册态增加确认密码输入框
- 成功跳转 `/chat`，失败 toast「邮箱或密码错误」

### 7.2 `/chat`（`static/chat.html` + `static/app.js`）

布局：顶部标题栏 + 对话消息区（占满剩余高度）+ 底部输入栏 + 右上角「用户配置」按钮。

#### 对话消息区
- 新消息底部堆叠
- SSE 流式逐字渲染 assistant 消息
- `event: tool_call` 插入临时状态气泡（如"正在生成图片…"）
- 页面加载时 `GET /chat/messages` 拉取历史消息恢复上下文

#### 底部工具栏
- **清空按钮**：调用 `POST /chat/clear`，清空当前会话消息（不影响 topic / config / history）
- **输入框 + 发送按钮**：Enter 发送，Shift+Enter 换行

#### 用户配置面板（弹窗/侧滑）

| 字段 | 可编辑 | 说明 |
|------|--------|------|
| 邮箱 | ✅ | 接收每日图文 |
| Cron 时间 | ✅ | 前端输入格式 `HH:MM:SS`（每天一次），后端自动转为 `0 HH MM * * *` 标准 cron 表达式存入 `user_configs.cron_expression` |
| 启用定时任务 | ✅ | 开关 |
| 小红书主题 | ❌ | 只读，提示"如需修改请返回对话框与 Agent 对话" |
| 清空聊天记录 | ✅ | 按钮 |

### 7.3 API 清单

| 前端操作 | 接口 |
|---------|------|
| 注册 | `POST /auth/register` |
| 登录 | `POST /auth/login` |
| 登出 | `POST /auth/logout` |
| 拉取历史消息 | `GET /chat/messages` |
| SSE 对话 | `POST /chat/stream` |
| 清空聊天记录 | `POST /chat/clear` |
| 获取用户配置 | `GET /config` |
| 更新用户配置 | `PUT /config` |

## 8. 关键数据流

### 8.1 注册 → 首次对话 → 主题确定

1. 用户 `/login` 注册邮箱+密码
2. 后端创建 `users` + `conversations` + `user_configs`（默认值）
3. 登录成功，跳转 `/chat`
4. 用户发送消息 → `POST /chat/stream` SSE
5. Agent 多轮对话后确认主题 → 调用工具更新 `user_configs.topic`
6. SSE 提示"主题已保存"，用户可在配置面板只读查看

### 8.2 每日定时生成

1. APScheduler `CronTrigger` 到点触发（按用户时区）
2. 执行 `generate_for_user(user_id)`
3. 检查 `user_configs.enabled=true` 且 `topic` 非空
4. 构造 prompt（含 `generation_history` 最近 30 条去重参考）
5. `agent_loop(blocking=True)` → `render_image` → `send_email`
6. 写入 `generation_history`（`status=success`，`image_paths=[...]`）
7. 24 小时后清理图片文件
8. 失败时：`status=failed`，发送失败通知邮件

### 8.3 修改 Cron 时间

1. 用户在配置面板修改 `cron_expression`
2. `PUT /config` 更新 `user_configs`
3. 后端调用 `scheduler.reschedule_user_job`
4. APScheduler 更新该用户的 `CronTrigger`

### 8.4 清空聊天记录

1. 用户点击「清空」
2. `POST /chat/clear`
3. 后端删除该用户当前 `conversation_id` 的所有 `chat_messages`
4. 前端清空对话区，`topic` 保留不变

## 9. 安全与可靠性

### 9.1 敏感信息隔离

- `RESEND_API_KEY`、`OPENROUTER_API_KEY`、`DATABASE_URL`、`FROM_EMAIL` 放在 `.env`
- `FROM_EMAIL` 仅由管理员配置，不暴露给用户

### 9.2 渲染工具沙箱

- 不暴露通用 `bash` 工具给 Agent
- `render_image` 专用工具，`output_dir` 严格限定在 `generated/{user_id}/`

### 9.3 密码安全

- `password_hash` 使用 bcrypt（Python `passlib[bcrypt]`）
- 最低 8 位，不强制复杂度
- 登录失败返回"邮箱或密码错误"，不精确区分

## 10. 部署限制

- V1 必须单进程部署：`uvicorn main:app --workers 1`
- 多 worker 会导致 APScheduler 重复触发同一用户的生成任务
- 未来扩展方案：独立调度 worker 或 PG advisory lock

## 11. V1 范围与后续迭代

### V1 必做
- [ ] 邮箱密码注册/登录/登出
- [ ] Session Cookie 鉴权
- [ ] `/chat` SSE 流式对话 + 历史消息恢复
- [ ] Agent 对话总结 topic 并写入 `user_configs`
- [ ] 用户配置面板（cron、邮箱、开关、topic 只读、清空聊天）
- [ ] APScheduler 按用户 cron 定时生成图文
- [ ] 邮件发送图文
- [ ] 历史记录去重
- [ ] 图片生成后 24h 清理

### V1 不做（后续迭代）
- 邮箱验证流程
- 找回密码
- 密码错误次数锁定
- 运行日志 Web 展示
- 多会话支持
