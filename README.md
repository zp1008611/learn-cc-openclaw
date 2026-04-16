# 小红书创作 Agent

一个基于 FastAPI + Claude 的小红书图文内容自动生成 Agent。支持 Web 对话、定时任务、配置管理和日志查看。

## 项目结构

```
.
├── main.py              # FastAPI 入口（含 lifespan、静态文件、路由注册）
├── routers/             # API 路由
│   ├── auth.py          # 注册、登录、登出
│   ├── chat.py          # SSE 流式对话
│   ├── config.py        # 配置读写
│   └── logs.py          # 日志查询
├── services/            # 业务服务
│   ├── auth.py          # 认证与会话管理
│   ├── db.py            # 数据库连接与会话
│   ├── history.py       # 生成历史记录服务
│   ├── llm.py           # LLM 客户端封装
│   ├── tools.py         # Agent Tool 池
│   ├── image_gen.py     # 小红书图片渲染
│   ├── email_sender.py  # 邮件发送
│   └── scheduler.py     # APScheduler 定时任务
├── core/                # 核心模块
│   ├── agent.py         # Agent Loop（阻塞/流式双模式）
│   └── context_compact.py # 上下文压缩
├── static/              # 前端页面
│   ├── login.html
│   ├── chat.html
│   ├── config.html
│   ├── logs.html
│   └── app.js
├── skills/              # Skill 定义
│   └── xiaohongshu_writer/SKILL.md
├── tests/               # 单元测试
├── requirements.txt     # Python 依赖
└── pytest.ini          # pytest 配置
```

## 运行方式

### 1. 激活虚拟环境并安装依赖

```bash
source .venv/bin/activate
pip install -r requirements.txt
```

### 3. 配置环境变量

```bash
cp .env.example .env
```

编辑 `.env`，按需填写：

| 变量 | 说明 | 是否必填 |
|------|------|----------|
| `OPENROUTER_API_KEY` | OpenRouter API Key | 是 |
| `OPENROUTER_BASE_URL` | OpenRouter 代理地址 | 否（默认 `https://openrouter.ai/api/v1`） |
| `OPENROUTER_MODEL` | 使用的模型 | 否（默认 `moonshotai/kimi-k2.5`） |
| `RESEND_API_KEY` | 邮件发送 API Key | 否 |
| `RENDER_XHS_SCRIPT` | 小红书图片渲染脚本路径 | 否 |

### 4. 启动服务

```bash
uvicorn main:app --reload --host 0.0.0.0 --port 7880
```

### 5. 访问服务

- 首页：`http://localhost:{port}/`
- 对话页面：`http://localhost:{port}/static/chat.html`
- 配置页面：`http://localhost:{port}/static/config.html`
- 日志页面：`http://localhost:{port}/static/logs.html`
- API 文档：`http://localhost:{port}/docs`

映射到本地：ssh -L 7880:127.0.0.1:7880 clawroot@47.102.146.120


## 运行测试

```bash
source .venv/bin/activate
pytest tests/ -q
```

## 主要功能

- **Web 对话**：通过 SSE 流式返回 Agent 思考过程和结果。
- **定时生成**：根据 `config.json` 中的 `cron_expression` 每日自动生成内容。
- **上下文压缩**：大输出持久化、Micro-compact、Macro-compact 三层压缩策略，防止上下文溢出。
- **记忆管理**：自动记录生成历史，支持读取和追加。
- **图片渲染**：调用外部脚本生成小红书风格图片。
- **邮件推送**：生成完成后自动发送邮件通知。
