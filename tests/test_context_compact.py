from unittest.mock import MagicMock
from core.context_compact import (
    persist_large_output,
    micro_compact,
    macro_compact,
    summarize_history,
    estimate_context_size,
    compact_messages,
    PERSIST_THRESHOLD,
    KEEP_RECENT_TOOL_RESULTS,
    CONTEXT_LIMIT,
)


def test_persist_large_output_short(tmp_path):
    """短输出不持久化"""
    result = persist_large_output("tool-001", "short output", tmp_path)
    assert result == "short output"


def test_persist_large_output_large(tmp_path):
    """超阈值输出写文件并返回 persisted-output 标记"""
    large = "x" * (PERSIST_THRESHOLD + 1)
    result = persist_large_output("tool-002", large, tmp_path)
    assert "<persisted-output>" in result
    assert (tmp_path / "tool-002.txt").exists()


def test_micro_compact_keeps_recent():
    """micro_compact 保留最近 KEEP_RECENT_TOOL_RESULTS 条 tool result"""
    messages = []
    for i in range(KEEP_RECENT_TOOL_RESULTS + 2):
        messages.append({
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": f"id-{i}", "content": "x" * 200}],
        })
    compacted = micro_compact(messages)
    # 最旧的 2 条应被压缩
    old_results = [
        b for m in compacted[:2]
        for b in m.get("content", [])
        if isinstance(b, dict) and b.get("type") == "tool_result"
    ]
    for b in old_results:
        assert "[Earlier tool result compacted" in b["content"]


def test_micro_compact_does_not_mutate_original():
    original = [
        {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": "id-1", "content": "x" * 200},
                {"type": "tool_result", "tool_use_id": "id-2", "content": "y" * 200},
                {"type": "tool_result", "tool_use_id": "id-3", "content": "z" * 200},
                {"type": "tool_result", "tool_use_id": "id-4", "content": "w" * 200},
            ],
        }
    ]
    micro_compact(original)
    assert original[0]["content"][0]["content"] == "x" * 200


def test_estimate_context_size():
    msgs = [{"role": "user", "content": "hello"}]
    size = estimate_context_size(msgs)
    assert size > 0


def test_summarize_history():
    mock_client = MagicMock()
    mock_client.messages.create.return_value = MagicMock(
        content=[MagicMock(text="  summary text  ")]
    )
    result = summarize_history([{"role": "user", "content": "hi"}], mock_client, "model-x")
    assert result == "summary text"
    mock_client.messages.create.assert_called_once()


def test_summarize_history_empty_response():
    mock_client = MagicMock()
    mock_client.messages.create.return_value = MagicMock(content=[])
    result = summarize_history([{"role": "user", "content": "hi"}], mock_client, "model-x")
    assert result == ""


def test_macro_compact_under_limit():
    mock_client = MagicMock()
    msgs = [{"role": "user", "content": "hello"}]
    result = macro_compact(msgs, mock_client, "model-x")
    assert result == msgs
    mock_client.messages.create.assert_not_called()


def test_macro_compact_over_limit():
    mock_client = MagicMock()
    mock_client.messages.create.return_value = MagicMock(
        content=[MagicMock(text="compact summary")]
    )
    large_content = "x" * (CONTEXT_LIMIT + 100)
    msgs = [
        {"role": "user", "content": "old"},
        {"role": "assistant", "content": "reply"},
        {"role": "user", "content": large_content},
    ]
    result = macro_compact(msgs, mock_client, "model-x")
    assert len(result) == 3
    assert "compact summary" in result[0]["content"]
    assert result[1] == msgs[1]
    assert result[2] == msgs[2]


def test_compact_messages_integrates_persist(tmp_path):
    large = "x" * (PERSIST_THRESHOLD + 1)
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": "tool-99", "content": large}
            ],
        }
    ]
    mock_client = MagicMock()
    mock_client.messages.create.return_value = MagicMock(
        content=[MagicMock(text="summary")]
    )
    result = compact_messages(messages, mock_client, "model-x", tmp_path)
    block = result[0]["content"][0]
    assert "<persisted-output>" in block["content"]
    assert (tmp_path / "tool-99.txt").exists()


def test_compact_messages_does_not_mutate_original(tmp_path):
    original = [{"role": "user", "content": "hello"}]
    mock_client = MagicMock()
    result = compact_messages(original, mock_client, "model-x", tmp_path)
    assert original == [{"role": "user", "content": "hello"}]


def test_micro_compact_skips_short_and_non_string():
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "tool_result", "tool_use_id": "id-1", "content": "short"},
                {"type": "tool_result", "tool_use_id": "id-2", "content": ["image"]},
                {"type": "tool_result", "tool_use_id": "id-3", "content": "x" * 200},
                {"type": "tool_result", "tool_use_id": "id-4", "content": "y" * 200},
                {"type": "tool_result", "tool_use_id": "id-5", "content": "z" * 200},
                {"type": "tool_result", "tool_use_id": "id-6", "content": "w" * 200},
            ],
        }
    ]
    compacted = micro_compact(messages)
    blocks = compacted[0]["content"]
    # 最旧的 3 条中，id-1 (short) 和 id-2 (non-string) 应被跳过，id-3 (long) 应被压缩
    assert blocks[0]["content"] == "short"
    assert blocks[1]["content"] == ["image"]
    assert "[Earlier tool result compacted" in blocks[2]["content"]
    # 最近的 3 条保持不变
    assert blocks[3]["content"] == "y" * 200
    assert blocks[4]["content"] == "z" * 200
    assert blocks[5]["content"] == "w" * 200


def test_compact_messages_triggers_macro_compact(tmp_path):
    large_content = "x" * (CONTEXT_LIMIT + 100)
    messages = [{"role": "user", "content": large_content}]
    mock_client = MagicMock()
    mock_client.messages.create.return_value = MagicMock(
        content=[MagicMock(text="macro summary")]
    )
    result = compact_messages(messages, mock_client, "model-x", tmp_path)
    assert len(result) == 1
    assert "macro summary" in result[0]["content"]
