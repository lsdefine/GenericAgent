"""Shared chat-frontend behaviour: progress forwarding + transcript cleanup."""
import asyncio
import queue as Q
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from chatapp_common import AgentChatMixin, extract_progress, format_elapsed  # noqa: E402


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
        {"done": "最终答复\n"},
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
