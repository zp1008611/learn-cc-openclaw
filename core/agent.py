"""
agent_loop — 两种模式：
- streaming=False（阻塞）：定时任务用，跑完整个 loop 直到无 tool_use
- streaming=True（流式）：Web 对话用，通过 async generator yield SSE 事件字符串
"""

import asyncio
import json
import logging
import re
from pathlib import Path
from typing import AsyncGenerator

from core.context_compact import compact_messages, persist_large_output
from services import tools as tool_registry
from services.llm import get_client, get_model

logger = logging.getLogger(__name__)

TOOL_RESULTS_DIR_NAME = ".task_outputs/tool-results"

TOOL_DESCRIPTIONS = {
    "load_skill": "正在加载创作 Skill...",
    "render_image": "正在渲染小红书图片，请稍候...",
    "send_email": "正在发送邮件...",
    "read_memory_history": "正在读取历史记录...",
    "append_memory_history": "正在保存本次记录...",
    "read_file": "正在读取文件...",
    "write_file": "正在写入配置...",
}


def _make_system_prompt(project_root: Path) -> str:
    """构建 agent system prompt，注入可用 skill 列表。"""
    skills_dir = project_root / "skills"
    skill_lines = []
    if skills_dir.exists():
        for skill_md in sorted(skills_dir.rglob("SKILL.md")):
            text = skill_md.read_text(encoding="utf-8")
            match = re.match(r"^---\n(.*?)\n---\n", text, re.DOTALL)
            if match:
                meta = {}
                for line in match.group(1).strip().splitlines():
                    if ":" in line:
                        k, v = line.split(":", 1)
                        meta[k.strip()] = v.strip()
                name = meta.get("name", skill_md.parent.name)
                desc = meta.get("description", "")
                skill_lines.append(f"- {name}: {desc}")

    skill_catalog = "\n".join(skill_lines) if skill_lines else "(无可用 skill)"
    return (
        "你是一个专业的小红书内容创作 Agent。\n"
        "在开始创作前，使用 load_skill 加载相关 skill。\n\n"
        f"可用 Skills:\n{skill_catalog}\n\n"
        "工具使用原则：\n"
        "- render_image 前先加载 xiaohongshu_writer skill\n"
        "- 生成完图片后用 send_email 发送\n"
        "- 每次生成后用 append_memory_history 记录"
    )


def _execute_tool(name: str, args: dict, project_root: Path, tool_use_id: str) -> str:
    storage_dir = project_root / TOOL_RESULTS_DIR_NAME
    result = tool_registry.handle_tool(name, args, project_root)
    return persist_large_output(tool_use_id, result, storage_dir)


def get_recent_messages_for_agent(user_id: str, conversation_id: str, n: int = 50) -> list:
    from services.db import SessionLocal
    from models.history import ChatMessage

    db = SessionLocal()
    try:
        rows = (
            db.query(ChatMessage)
            .filter(ChatMessage.user_id == user_id, ChatMessage.conversation_id == conversation_id)
            .order_by(ChatMessage.created_at.desc())
            .limit(n)
            .all()
        )
        messages = []
        for r in reversed(rows):
            if r.role == "tool":
                # 工具消息 content 可能是 JSON list of tool_results
                try:
                    content = json.loads(r.content) if r.content else []
                except Exception:
                    content = r.content
            else:
                content = r.content
            messages.append({"role": r.role, "content": content})
        return messages
    finally:
        db.close()


def _persist_user_message(user_id: str, conversation_id: str, role: str, content: str) -> None:
    from services.db import SessionLocal
    from models.history import ChatMessage

    db = SessionLocal()
    try:
        db.add(ChatMessage(
            user_id=user_id,
            conversation_id=conversation_id,
            role=role,
            content=content,
        ))
        db.commit()
    finally:
        db.close()


def _serialize_assistant_content(assistant_content: list) -> str:
    serialized = []
    for block in assistant_content:
        item = {"type": block.type}
        if hasattr(block, "text"):
            item["text"] = block.text
        if hasattr(block, "id"):
            item["id"] = block.id
        if hasattr(block, "name"):
            item["name"] = block.name
        if hasattr(block, "input"):
            item["input"] = block.input
        serialized.append(item)
    return json.dumps(serialized, ensure_ascii=False)


def agent_loop_blocking(
    user_id: str,
    conversation_id: str,
    new_message: str,
    project_root: Path,
    extra_system: str = "",
) -> None:
    """阻塞模式：定时任务使用。加载历史、持久化消息并跑完整个 loop。"""
    client = get_client()
    model = get_model()
    system = _make_system_prompt(project_root)
    if extra_system:
        system = extra_system + "\n\n" + system
    storage_dir = project_root / TOOL_RESULTS_DIR_NAME

    messages = get_recent_messages_for_agent(user_id, conversation_id)
    messages.append({"role": "user", "content": new_message})
    _persist_user_message(user_id, conversation_id, "user", new_message)

    while True:
        messages[:] = compact_messages(messages, client, model, storage_dir)

        response = client.messages.create(
            model=model,
            system=system,
            messages=messages,
            tools=tool_registry.TOOL_SCHEMAS,
            max_tokens=8000,
        )
        messages.append({"role": "assistant", "content": response.content})
        _persist_user_message(user_id, conversation_id, "assistant", _serialize_assistant_content(response.content))

        if response.stop_reason != "tool_use":
            break

        results = []
        for block in response.content:
            if block.type != "tool_use":
                continue
            output = _execute_tool(block.name, block.input, project_root, block.id)
            logger.info(f"[tool] {block.name}: {output[:200]}")
            results.append({
                "type": "tool_result",
                "tool_use_id": block.id,
                "content": output,
            })
        messages.append({"role": "user", "content": results})
        _persist_user_message(user_id, conversation_id, "tool", json.dumps(results, ensure_ascii=False))


async def agent_loop_streaming(
    user_id: str,
    conversation_id: str,
    new_message: str,
    project_root: Path,
    extra_system: str = "",
) -> AsyncGenerator[str, None]:
    """
    流式模式：Web 对话使用。
    yield SSE 格式字符串：
      - 'data: {"type":"text","delta":"..."}\n\n'
      - 'data: {"type":"tool_call","tool":"render_image","description":"..."}\n\n'
      - 'data: {"type":"done"}\n\n'
    """
    client = get_client()
    model = get_model()
    system = _make_system_prompt(project_root)
    if extra_system:
        system = extra_system + "\n\n" + system
    storage_dir = project_root / TOOL_RESULTS_DIR_NAME

    messages = get_recent_messages_for_agent(user_id, conversation_id)
    messages.append({"role": "user", "content": new_message})
    _persist_user_message(user_id, conversation_id, "user", new_message)

    while True:
        messages[:] = compact_messages(messages, client, model, storage_dir)

        # 流式调用 LLM（在独立线程中运行同步 stream，避免阻塞事件循环）
        assistant_content = []
        stop_reason = None
        stream = client.messages.stream(
            model=model,
            system=system,
            messages=messages,
            tools=tool_registry.TOOL_SCHEMAS,
            max_tokens=8000,
        )

        def _next_event(it):
            try:
                return next(it)
            except StopIteration:
                return None

        with stream as stream_obj:
            stream_iter = iter(stream_obj)
            while True:
                event = await asyncio.to_thread(_next_event, stream_iter)
                if event is None:
                    break
                if hasattr(event, "type") and event.type == "content_block_delta":
                    delta = getattr(event.delta, "text", None)
                    if delta:
                        yield f'data: {json.dumps({"type": "text", "delta": delta}, ensure_ascii=False)}\n\n'

            final_msg = await asyncio.to_thread(stream_obj.get_final_message)
            assistant_content = final_msg.content
            stop_reason = final_msg.stop_reason

        messages.append({"role": "assistant", "content": assistant_content})
        _persist_user_message(user_id, conversation_id, "assistant", _serialize_assistant_content(assistant_content))

        if stop_reason != "tool_use":
            break

        results = []
        for block in assistant_content:
            if not hasattr(block, "type") or block.type != "tool_use":
                continue
            # 推送 tool_call 状态事件
            desc = TOOL_DESCRIPTIONS.get(block.name, f"正在调用 {block.name}...")
            yield f'data: {json.dumps({"type": "tool_call", "tool": block.name, "description": desc}, ensure_ascii=False)}\n\n'

            output = _execute_tool(block.name, block.input, project_root, block.id)
            results.append({
                "type": "tool_result",
                "tool_use_id": block.id,
                "content": output,
            })

        messages.append({"role": "user", "content": results})
        _persist_user_message(user_id, conversation_id, "tool", json.dumps(results, ensure_ascii=False))

    yield f'data: {json.dumps({"type": "done"})}\n\n'
