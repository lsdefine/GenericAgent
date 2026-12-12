"""Contracts for the DSML history rewind (prion defence).

A leaked DSML pseudo-call is stripped of its markers by the parser, but the
*parameter payload* between the markers survives as plain assistant text.  Once
that message is in history it becomes the model's own previous turn, so the next
attempt imitates the same broken shape -- retries never converge.  The defence:
remember the history length right before ask(), and when the leak guard fires,
drop exactly the messages that turn appended (never one carrying a real tool_use,
whose tool_result pairing must stay intact).
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
LLMCORE = ROOT / "llmcore.py"
GA = ROOT / "ga.py"


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


llmcore = _load("llmcore_under_test", LLMCORE)


class FakeBackend:
    """Minimal stand-in for a session: history is what rewind operates on."""
    name = "fake"
    model = "deepseek-flash"
    system = ""
    tools = None

    def __init__(self, assistant_blocks):
        self._assistant_blocks = assistant_blocks
        self.history = [{"role": "user", "content": [{"type": "text", "text": "task"}]}]

    def ask(self, msg):
        # emulate ask(): whatever the parser produced gets appended to history
        self.history.append({"role": "assistant", "content": list(self._assistant_blocks)})
        yield "chunk"


def _client(assistant_blocks):
    return llmcore.NativeToolClient(FakeBackend(assistant_blocks))


def test_rewind_drops_the_message_the_leaked_turn_added():
    # the leaked pseudo-call leaves only parameter payload text behind
    client = _client([{"type": "text", "text": "F:\\leak.txt"}])
    list(client.chat([{"role": "user", "content": "go"}]))
    assert len(client.backend.history) == 2
    assert client.rewind_leaked_turn() is True
    assert [m["role"] for m in client.backend.history] == ["user"]


def test_rewind_is_idempotent_and_never_eats_good_history():
    client = _client([{"type": "text", "text": "<|｜DSML｜|parameter>leak"}])
    list(client.chat([{"role": "user", "content": "go"}]))
    assert client.rewind_leaked_turn() is True
    assert client.rewind_leaked_turn() is False
    assert [m["role"] for m in client.backend.history] == ["user"]


def test_rewind_refuses_to_drop_a_message_with_a_real_tool_use():
    client = _client([{"type": "tool_use", "id": "t1", "name": "code_run", "input": {}}])
    list(client.chat([{"role": "user", "content": "go"}]))
    assert len(client.backend.history) == 2
    assert client.rewind_leaked_turn() is False
    assert len(client.backend.history) == 2


def test_rewind_without_a_recorded_baseline_is_a_noop():
    client = _client([{"type": "text", "text": "x"}])
    assert client.rewind_leaked_turn() is False
    assert len(client.backend.history) == 1


def test_fix_messages_scrubs_markers_from_a_polluted_history():
    hist = [
        {"role": "user", "content": [{"type": "text", "text": "q"}]},
        {"role": "assistant", "content": [{"type": "text", "text": "ok <|DSML|parameter> leftover"}]},
    ]
    out = llmcore._fix_messages(hist)
    assert "DSML" not in out[1]["content"][0]["text"]


def test_ga_no_tool_rewinds_before_retrying():
    src = GA.read_text(encoding="utf-8")
    assert src.count("self._rewind_leaked_turn(response)") == 2, "both DSML branches must rewind"
    no_tool = src[src.index("def do_no_tool"):]
    latch = no_tool.index("getattr(response, 'dsml_leak', False)")
    branch = no_tool[latch:latch + 900]
    assert "self._rewind_leaked_turn(response)" in branch
    assert branch.index("self._rewind_leaked_turn(response)") < branch.index("_retry_or_exit(")
