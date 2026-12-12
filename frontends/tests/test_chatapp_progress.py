"""Shared chat-frontend behaviour: progress forwarding + transcript cleanup."""
import asyncio
import queue as Q
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from chatapp_common import (  # noqa: E402
    AgentChatMixin,
    build_done_text,
    clean_transcript,
    extract_progress,
    format_elapsed,
    strip_transcript,
)


# --------------------------------------------------------------------------- #
# helper level
# --------------------------------------------------------------------------- #
def test_extract_progress_returns_newest_summary():
    transcript = (
        "LLM Running (Turn 1) ...\n<summary>读代码</summary>\n"
        "LLM Running (Turn 2) ...\n<summary>\n  跑   测试\n</summary>\n"
    )
    assert extract_progress(transcript) == "跑 测试"


def test_extract_progress_truncates_and_handles_absence():
    assert extract_progress("没有摘要") == ""
    long = "<summary>" + "x" * 400 + "</summary>"
    assert len(extract_progress(long, limit=50)) == 50


def test_format_elapsed():
    assert format_elapsed(0) == "0s"
    assert format_elapsed(-5) == "0s"
    assert format_elapsed(42) == "42s"
    assert format_elapsed(75) == "1m15s"
    assert format_elapsed(3600) == "60m00s"


# --------------------------------------------------------------------------- #
# transcript cleanup
# --------------------------------------------------------------------------- #
def test_strip_transcript_drops_turn_markers_only():
    raw = "LLM Running (Turn 1) ...\n\n答案在这里。\n\nLLM Running (Turn 2) ...\n"
    assert strip_transcript(raw) == "答案在这里。"


def test_strip_transcript_drops_tool_echo_blocks():
    raw = (
        "LLM Running (Turn 1) ...\n"
        "🛠️ code_run\n"
        "✅ STDOUT: ok\n"
        "\n"
        "<summary>跑了一次脚本</summary>\n"
        "LLM Running (Turn 2) ...\n"
        "结论：通过。\n"
    )
    assert strip_transcript(raw) == "结论：通过。"


def test_strip_transcript_drops_leaked_raw_tool_call():
    raw = (
        "LLM Running (Turn 1) ...\n"
        '<code_run script="true">import subprocess, os\n'
        "print(1)\n"
        "LLM Running (Turn 2) ...\n"
        "好的，我来解释一下。\n"
    )
    assert strip_transcript(raw) == "好的，我来解释一下。"


def test_strip_transcript_keeps_markdown_and_code_fences():
    raw = (
        "LLM Running (Turn 3) ...\n"
        "## 结论\n\n"
        "```python\nprint('<summary>不是标记</summary>')\n```\n"
        "完毕。\n"
    )
    body = strip_transcript(raw)
    assert body.startswith("## 结论")
    assert "print(" in body and "完毕。" in body


def test_build_done_text_keeps_file_list_and_drops_noise(tmp_path):
    f = tmp_path / "report.md"
    f.write_text("x", encoding="utf-8")
    raw = f"LLM Running (Turn 1) ...\n正文\n[FILE:{f}]\n"
    body = build_done_text(raw)
    assert "LLM Running" not in body
    assert "正文" in body
    assert f"生成文件: {f}" in body


# --------------------------------------------------------------------------- #
# mixin level
# --------------------------------------------------------------------------- #
class FakeAgent:
    is_running = True

    def __init__(self, items):
        self.q = Q.Queue()
        for item in items:
            self.q.put(item)
        self.prompts = []

    def put_task(self, prompt, source=None):
        self.prompts.append(prompt)
        return self.q


class FakeChat(AgentChatMixin):
    label = "Fake"
    source = "fake"
    progress_interval = 0
    progress_max = 5

    def __init__(self, agent):
        super().__init__(agent, {})
        self.sent = []

    async def send_text(self, chat_id, content, **ctx):
        self.sent.append(content)


def run(chat, text="hi"):
    return asyncio.run(chat.run_agent("chat", text))


def test_run_agent_forwards_steps_then_final_answer():
    agent = FakeAgent([
        {"next": "<summary>读文件</summary>"},
        {"next": "<summary>读文件</summary>"},          # 同一步骤不重复推
        {"next": "<summary>跑测试</summary>"},
        {"done": "LLM Running (Turn 1) ...\n\n最终答复\n"},
    ])
    chat = FakeChat(agent)
    run(chat)
    assert chat.sent == ["思考中...", "步骤1：读文件", "步骤2：跑测试", "最终答复"]
    assert agent.prompts and agent.prompts[0].endswith("hi")


def test_progress_is_bounded_by_progress_max():
    agent = FakeAgent(
        [{"next": f"<summary>步骤 {i}</summary>"} for i in range(1, 6)]
        + [{"done": "收尾\n"}]
    )
    chat = FakeChat(agent)
    chat.progress_max = 2
    run(chat)
    steps = [s for s in chat.sent if s.startswith("步骤")]
    assert steps == ["步骤1：步骤 1", "步骤2：步骤 2"]


def test_progress_forward_can_be_disabled():
    agent = FakeAgent([{"next": "<summary>读文件</summary>"}, {"done": "答复\n"}])
    chat = FakeChat(agent)
    chat.progress_forward = False
    run(chat)
    assert chat.sent == ["思考中...", "答复"]


def test_failed_progress_message_does_not_break_the_run():
    agent = FakeAgent([{"next": "<summary>读文件</summary>"}, {"done": "答复\n"}])
    chat = FakeChat(agent)
    calls = {"n": 0}

    async def flaky(chat_id, content, **ctx):
        calls["n"] += 1
        if calls["n"] == 1:
            raise RuntimeError("channel closed")
        chat.sent.append(content)

    chat.send_text = flaky
    run(chat)
    assert chat.sent == ["答复"]


def test_stop_flag_reports_terminated():
    agent = FakeAgent([])
    chat = FakeChat(agent)

    async def stop_now(chat_id, content, **ctx):
        chat.sent.append(content)
        chat.user_tasks[chat_id]["running"] = False   # 用户点了 /stop

    chat.send_text = stop_now
    run(chat)
    assert chat.sent[0] == "思考中..."
    assert chat.sent[-1].startswith("⏹️")
def test_clean_transcript_keeps_attachment_markers():
    """Telegram collects files from the cleaned text, so markers must survive."""
    transcript = (
        "LLM Running (Turn 1) ...\n\n"
        "报告见附件。\n"
        "[FILE:C:/tmp/report.pdf]\n"
        "🛠️ file_write(path='C:/tmp/report.pdf')\n"
        "\nLLM Running (Turn 2) ...\n\n"
        "已经写好了。\n"
    )
    out = clean_transcript(transcript)
    assert "LLM Running" not in out and "🛠️" not in out
    assert "[FILE:C:/tmp/report.pdf]" in out          # 附件标记必须留着
    assert "报告见附件。" in out and "已经写好了。" in out


def test_strip_transcript_drops_attachment_markers():
    transcript = (
        "LLM Running (Turn 1) ...\n\n正文。\n[FILE:C:/tmp/report.pdf]\n"
    )
    out = strip_transcript(transcript)
    assert "[FILE:" not in out and "LLM Running" not in out
    assert out == "正文。"


def test_build_done_text_keeps_attachment_markers():
    transcript = (
        "LLM Running (Turn 1) ...\n\n附件如下。\n[FILE:C:/tmp/a.png]\n"
        "🛠️ image_gen(prompt='x')\n\nLLM Running (Turn 2) ...\n\n完成。\n"
    )
    body = build_done_text(transcript)
    assert body == "附件如下。\n\n完成。"
