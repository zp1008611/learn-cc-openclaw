"""
三层上下文压缩：
1. 大输出持久化：单条 tool result 超阈值写文件，替换为 <persisted-output> 标记
2. Micro-compact：保留最近 KEEP_RECENT_TOOL_RESULTS 条完整 tool result，更早的替换占位符
3. Macro-compact：整体消息字符数超 CONTEXT_LIMIT 时，调用 LLM 摘要并替换历史
"""

import copy
import json
from pathlib import Path

CONTEXT_LIMIT = 50_000
KEEP_RECENT_TOOL_RESULTS = 3
PERSIST_THRESHOLD = 30_000
PREVIEW_CHARS = 2_000


def estimate_context_size(messages: list) -> int:
    return len(str(messages))


def persist_large_output(tool_use_id: str, output: str, storage_dir: Path) -> str:
    if len(output) <= PERSIST_THRESHOLD:
        return output
    storage_dir.mkdir(parents=True, exist_ok=True)
    stored_path = storage_dir / f"{tool_use_id}.txt"
    if not stored_path.exists():
        stored_path.write_text(output, encoding="utf-8")
    preview = output[:PREVIEW_CHARS]
    return (
        "<persisted-output>\n"
        f"Full output saved to: {stored_path}\n"
        "Preview:\n"
        f"{preview}\n"
        "</persisted-output>"
    )


def _collect_tool_result_blocks(messages: list) -> list[tuple[int, int, dict]]:
    blocks = []
    for mi, message in enumerate(messages):
        content = message.get("content")
        if message.get("role") != "user" or not isinstance(content, list):
            continue
        for bi, block in enumerate(content):
            if isinstance(block, dict) and block.get("type") == "tool_result":
                blocks.append((mi, bi, block))
    return blocks


def micro_compact(messages: list) -> list:
    """Micro-compact：保留最近 KEEP_RECENT_TOOL_RESULTS 条完整 tool result，更早的替换占位符。"""
    messages = copy.deepcopy(messages)
    tool_results = _collect_tool_result_blocks(messages)
    if len(tool_results) <= KEEP_RECENT_TOOL_RESULTS:
        return messages
    for _, _, block in tool_results[:-KEEP_RECENT_TOOL_RESULTS]:
        content = block.get("content", "")
        if not isinstance(content, str) or len(content) <= 120:
            continue
        block["content"] = "[Earlier tool result compacted. Re-run the tool if you need full detail.]"
    return messages


def summarize_history(messages: list, llm_client, model: str) -> str:
    conversation = json.dumps(messages, default=str)[:80_000]
    prompt = (
        "Summarize this agent conversation so work can continue.\n"
        "Preserve: current goal, key decisions, files changed, remaining work.\n"
        "Be compact but concrete.\n\n"
        f"{conversation}"
    )
    response = llm_client.messages.create(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        max_tokens=2000,
    )
    text = ""
    if response.content and hasattr(response.content[0], "text"):
        text = response.content[0].text or ""
    return text.strip()


def macro_compact(messages: list, llm_client, model: str) -> list:
    """整体压缩：用 LLM 摘要替换历史消息（保留最近 2 轮）。"""
    if estimate_context_size(messages) <= CONTEXT_LIMIT:
        return messages
    keep_recent = 2
    history_to_summarize = messages[:-keep_recent] if len(messages) > keep_recent else messages
    recent = messages[-keep_recent:] if len(messages) > keep_recent else []
    summary = summarize_history(history_to_summarize, llm_client, model)
    compacted = [
        {
            "role": "user",
            "content": (
                "Conversation compacted. Summary:\n\n" + summary
            ),
        }
    ]
    if recent:
        compacted.extend(recent)
    return compacted


def compact_messages(messages: list, llm_client, model: str, storage_dir: Path) -> list:
    """对外暴露的统一压缩入口，在每次 agent_loop 迭代前调用。"""
    messages = copy.deepcopy(messages)
    for mi, bi, block in _collect_tool_result_blocks(messages):
        content = block.get("content", "")
        if isinstance(content, str):
            tool_use_id = block.get("tool_use_id", f"block-{mi}-{bi}")
            block["content"] = persist_large_output(tool_use_id, content, storage_dir)
    messages = micro_compact(messages)
    if estimate_context_size(messages) > CONTEXT_LIMIT:
        messages = macro_compact(messages, llm_client, model)
    return messages
