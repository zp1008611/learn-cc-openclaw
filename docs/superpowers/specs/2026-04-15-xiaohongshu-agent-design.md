# 小红书图文自动生成 Agent — 设计文档

## 1. 项目概述

基于 `/HOME/clawroot/local-workspace/agent_tutorial/.worktrees/claude-code-cli-tutorial` 的 agent 教程，构建一个支持 **skill 读取、memory 记忆、cron 定时** 的小红书图文自动生成 Agent。

用户通过 Web 界面与 agent 多轮对话确定主题，agent 按 cron 计划每日自动生成不重复的图文，并发送至用户邮箱。

---

## 2. 技术栈

- **后端**：Python + FastAPI
- **调度**：APScheduler（持久化任务存储，支持服务重启恢复）
- **LLM**：Anthropic SDK（通过 OpenRouter 代理）
- **图文渲染**：复用 `/HOME/clawroot/local-workspace/Auto-Redbook-Skills` 的 `scripts/render_xhs.py`
- **邮件发送**：Resend API
- **流式对话**：SSE（Server-Sent Events）

---

## 3. 目录结构

```
xiaohongshu_agent_demo/
├── main.py                    # FastAPI 入口 + APScheduler 初始化
├── .env                       # 敏感环境变量（Resend/OpenRouter API Key）
├── config.json                # 结构化配置（主题、cron、邮箱等）
├── core/
│   ├── agent.py               # 通用 agent_loop（流式/阻塞两种模式）
│   └── context_compact.py     # 上下文压缩：大输出持久化、micro/macro compact
├── routers/
│   ├── chat.py                # SSE 流式对话接口
│   ├── config.py              # 配置 CRUD 接口
│   └── logs.py                # 日志查询接口
├── services/
│   ├── llm.py                 # LLM 调用封装
│   ├── tools.py               # 工具池注册（render_image、send_email、load_skill 等）
│   ├── scheduler.py           # APScheduler 初始化与任务注册
│   ├── image_gen.py           # render_image 工具底层实现
│   ├── email_sender.py        # Resend 邮件发送封装
│   └── memory_store.py        # memory 统一读写 + 线程锁
├── memory/
│   ├── preferences.md         # 用户风格偏好（Markdown + frontmatter）
│   └── history.jsonl          # 历史生成记录（JSON Lines）
├── skills/
│   └── xiaohongshu_writer/
│       └── SKILL.md           # 小红书文案写作 skill
├── generated/                 # 生成的图片临时存放目录
└── logs/                      # 运行日志
```

---

## 4. 核心架构

### 4.1 agent_loop（core/agent.py）

通用的 LLM 对话-执行循环，支持两种调用模式：

- **流式模式（streaming）**：用于 Web 对话。通过 SSE 逐 token 返回给前端。遇到 `tool_use` 时，先推送 `event: tool_call` 状态事件（携带工具名），前端可展示"正在生成图片…"等提示。执行完工具后再继续流式输出。
- **阻塞模式（blocking）**：用于定时任务。直接跑完整个 loop 直到无 `tool_use` 为止。

两种模式共用同一套 `messages` 维护、`tools` 注册和 `skill` 加载逻辑。

### 4.2 上下文压缩（core/context_compact.py）

参考教程 stage_06，在 `agent_loop` 每次迭代前对 `messages` 做压缩，防止上下文过长导致 token 超限或成本激增。压缩分三层：

1. **大输出持久化**：单条 tool result 超过阈值（如 30KB）时，写入 `.task_outputs/tool-results/{tool_use_id}.txt`，在原消息中替换为 `<persisted-output>` 标记，保留前 2000 字符 preview。
2. **Micro-compact**：保留最近 3 条完整 tool result，更早的旧 tool result 替换为一句话占位符（`[Earlier tool result compacted...]`）。
3. **Macro-compact**：当整体 `messages` 字符数超过阈值（如 50KB）时，将历史对话（除最近 1-2 轮外）发送给 LLM 做摘要，生成包含「当前目标、关键决策、已操作文件、剩余工作」的紧凑总结，然后以该摘要替换掉被压缩的历史消息。

压缩逻辑在每次调用 LLM 前自动执行，对前端和定时任务均透明。

### 4.3 工具池（services/tools.py）

Agent 可调用的工具：

| 工具名 | 用途 | 安全限制 |
|--------|------|----------|
| `load_skill` | 加载 `skills/` 目录下的 SKILL.md 到上下文 | 仅允许读取项目内 `skills/` 目录 |
| `read_file` | 读取本地文件 | 沙箱路径检查，不能越出项目目录 |
| `write_file` | 写入本地文件 | 同上 |
| `render_image` | 根据 markdown 内容渲染小红书图片 | **专用工具**，底层调用 `render_xhs.py`，不暴露通用 bash |
| `send_email` | 通过 Resend 发送邮件 | 调用封装好的 `email_sender.py` |
| `read_memory_history` | 读取 `history.jsonl` 最近 N 条 | 通过 `memory_store.py` 读取 |
| `append_memory_history` | 追加一条 history 记录 | 通过 `memory_store.py` 写入 |

**注意**：不直接提供通用 `bash` 工具给 agent，避免无人值守定时任务下 LLM 幻觉生成危险命令。

### 4.3 Web 对话流程（routers/chat.py）

1. 用户访问 `/chat` 页面，看到对话窗口。
2. 用户发送消息 → `POST /chat/stream` 建立 SSE 连接。
3. 后端调 `agent_loop(streaming=True)`，返回 assistant 的流式回复。
4. 若 assistant 决定调用工具，SSE 先推送 `event: tool_call {"tool": "render_image", "description": "正在生成图片..."}`。
5. 工具执行完成后，结果返回 agent，继续流式输出。
6. 当 agent 确认主题已足够清晰（95% 把握），调用 `write_file` 将主题写入 `config.json`，并提示用户已保存。

### 4.4 定时生成流程（services/scheduler.py）

APScheduler 的 cron 任务触发后：

1. 检查 `config.json` 的 `enabled` 字段，为 `false` 则跳过。
2. 构造 prompt：
   ```
   当前主题为：{topic}
   最近 {N} 条历史生成记录如下：
   {history_jsonl}

   请根据主题生成今日小红书图文，注意与历史记录去重。
   生成完成后渲染图片并通过邮件发送。
   ```
3. 调用 `agent_loop(blocking=True)`。
4. 任务结束后，agent 通过 `append_memory_history` 写入本次记录（`status: success` 或 `failed`）。
5. 若失败，同时触发一封「今日生成失败」邮件通知用户，错误详情写入日志并在 Web 上展示。

---

## 5. 数据模型

### 5.1 配置文件（config.json）

```json
{
  "topic": "效率工具推荐",
  "cron_expression": "0 9 * * *",
  "target_email": "user@example.com",
  "from_email": "agent@yourdomain.com",
  "mode": "auto",
  "enabled": true,
  "max_history_records": 30,
  "default_theme": "sketch"
}
```

### 5.2 历史记录（memory/history.jsonl）

每行一条 JSON 记录：

```json
{
  "timestamp": "2026-04-15T09:00:00",
  "topic": "效率工具",
  "title": "5个效率神器让工作翻倍",
  "angle": "工具推荐",
  "summary": "推荐Notion、Toggl等5款工具，从任务管理到时间追踪逐一介绍使用场景",
  "tags": ["效率", "工具", "职场"],
  "status": "success"
}
```

- `angle`：切入角度标签（如"工具推荐"、"个人经验"、"对比评测"），用于快速去重扫描。
- `summary`：一两句话的内容摘要，供 LLM 细粒度去重判断。
- `status`：`"success"` 或 `"failed"`，失败也记录，便于后续排查。

### 5.3 用户偏好（memory/preferences.md）

```markdown
---
name: xiaohongshu_preferences
description: 用户的小红书内容偏好
type: feedback
---

- 风格：干货型，情绪克制
- emoji：少用，每段最多 1 个
- 标签：结尾固定 5-8 个 SEO 标签
```

---

## 6. 安全与可靠性

### 6.1 敏感信息隔离

- `RESEND_API_KEY`、`OPENROUTER_API_KEY` 等放在 `.env`，通过 `python-dotenv` 读取。
- `config.json` 不存储任何 API Key，降低泄露风险。

### 6.2 渲染工具沙箱

- 不提供通用 `bash` 工具。
- `render_image` 是专用工具，内部调用 `render_xhs.py`，对输入参数做校验：
  - `output_dir` 限定在项目目录下的 `generated/`
  - `theme` 只能是白名单内的主题名

### 6.3 Memory 并发控制

- 所有 `memory/` 读写统一经过 `services/memory_store.py`。
- 内部使用 `threading.Lock()`，避免 Web 对话和定时任务并发写坏文件。

### 6.4 错误通知

- 生成或邮件发送失败时，除写入日志外，发送一封「今日生成失败」邮件给用户。
- Web 界面的 `/logs` 接口可查看最近错误详情。

---

## 7. 前端页面规划

极简 HTML + 少量 JS，无需复杂框架：

- **/chat**：对话页面，支持 SSE 流式展示和 tool_call 状态提示。
- **/config**：配置表单，可修改主题、cron 时间、邮箱、模式等。
- **/logs**：日志查看页，展示最近运行记录和错误信息。

---

## 8. 开发优先级

按以下顺序实现，降低风险：

1. **Web 对话（chat + agent_loop streaming）** —— 交互最复杂，优先跑通
2. **Skill 加载 + 图文渲染（render_image）** —— 让 agent 具备核心能力
3. **Memory 系统（preferences + history）** —— 支持去重和偏好记忆
4. **邮件发送（send_email）** —— 接入 Resend
5. **APScheduler 定时任务 + 手动触发** —— 最后接入自动调度

---

## 9. 依赖清单

```
fastapi
uvicorn
python-dotenv
anthropic
apscheduler
markdown
pyyaml
playwright
requests
```

额外需要安装 Playwright Chromium：
```bash
playwright install chromium
```

---

## 10. 验收标准

- [ ] 用户可在 `/chat` 页面与 agent 多轮对话确定主题
- [ ] 主题确认后自动写入 `config.json`
- [ ] agent 能加载 `skills/xiaohongshu_writer/SKILL.md` 并依此创作
- [ ] 每日按 cron 时间自动生成图文，图片为 1 张封面 + 若干正文卡片
- [ ] 新生成内容与历史记录去重（通过 angle + summary）
- [ ] 图文自动发送至用户指定邮箱
- [ ] 生成失败时发送失败通知邮件，并在 Web 上展示错误日志
- [ ] 支持手动「立即生成」按钮
