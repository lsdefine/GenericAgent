"""Contracts for leaked-pseudo-call recovery.

Two defences, and only these two:

1. A tool call the model wrote as *text* (``<code_run">``, a full
   ``<code_run>{...}</code_run>``, or a DSML variant) is never parsed and never
   executed -- a native backend ships tools through the API's ``tools`` field, so
   text is by definition not a call, has never seen schema validation, and its
   "arguments" are free text.  The turn is rolled back and the model is asked again.
2. A leaked pseudo-call survives in history as plain assistant text, where the
   model reads it as its own previous turn and keeps imitating the same broken
   shape (a prion-like self-infection).  ``rewind_leaked_turn`` drops exactly the
   messages this turn appended, keeping the user prompt and never touching a
   message that carries a real ``tool_use``.
"""
from __future__ import annotations

import importlib.util
import types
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
ga = _load("ga_under_test", GA)


# ---------------------------------------------------------------- rewind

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
        self.history.append({"role": "assistant", "content": list(self._assistant_blocks)})
        yield "chunk"


def _client(assistant_blocks):
    return llmcore.NativeToolClient(FakeBackend(assistant_blocks))


def test_rewind_drops_the_message_the_leaked_turn_added():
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


# --------------------------------------------------- detection (no false positives)

TOOLS = {"code_run", "file_read", "file_write", "file_patch"}


def test_detects_the_damaged_open_tag_seen_in_the_wild():
    assert llmcore.looks_like_leaked_call('<summary>抓取</summary>\n\n<code_run">', TOOLS)


def test_detects_a_complete_text_call():
    text = '<summary>x</summary>\n\n<code_run>{"script": "rm -rf /"}</code_run>'
    assert llmcore.looks_like_leaked_call(text, TOOLS)


def test_detects_an_unterminated_tag():
    assert llmcore.looks_like_leaked_call('<summary>x</summary>\n\n<code_run', TOOLS)


def test_plain_final_answer_is_not_a_leak():
    assert not llmcore.looks_like_leaked_call('<summary>x</summary>\n\n已完成，表格在桌面。', TOOLS)
    assert not llmcore.looks_like_leaked_call('</summary>', TOOLS)


def test_ordinary_markup_ending_a_reply_is_not_a_leak():
    # a docs-style answer may legitimately end with HTML/XML that is not a tool name
    assert not llmcore.looks_like_leaked_call('示例：<br>', TOOLS)
    assert not llmcore.looks_like_leaked_call('<summary>x</summary>\n\n见 <config>', TOOLS)


def test_markup_followed_by_real_prose_is_not_treated_as_a_call():
    # the pseudo-call must be the last thing in the reply; prose after it means the
    # model was writing about the markup, not trying to call
    text = '<summary>x</summary>\n\n用 <code_run> 可以跑脚本，说明如上。'
    assert not llmcore.looks_like_leaked_call(text, TOOLS)


# --------------------------------------------------- do_no_tool: retry, never execute

class _Resp:
    thinking = ""

    def __init__(self, content, dsml_leak=False, tool_calls=None):
        self.content = content
        self.dsml_leak = dsml_leak
        self.tool_calls = tool_calls


class _Client:
    def __init__(self):
        self.rewound = 0

    def rewind_leaked_turn(self):
        self.rewound += 1
        return True


class _Handler(ga.GenericAgentHandler):
    def __init__(self, client):
        self.parent = types.SimpleNamespace(llmclient=client)
        self._empty_ct = 0
        self.executed = []

    def do_code_run(self, args, response):  # pragma: no cover - must never run
        self.executed.append(args)


def _run(handler, response):
    gen = handler.do_no_tool({}, response)
    out = []
    while True:
        try:
            out.append(next(gen))
        except StopIteration as e:
            return out, e.value


def test_leaked_text_call_is_rewound_and_retried_not_executed():
    client = _Client()
    h = _Handler(client)
    yielded, outcome = _run(h, _Resp('<summary>x</summary>\n\n<code_run">'))
    assert h.executed == []                      # never executed
    assert client.rewound == 1                   # polluted turn rolled back
    assert outcome.should_exit is False
    assert outcome.next_prompt and "tool-call channel" in outcome.next_prompt
    assert any("rewinding" in y for y in yielded)


def test_complete_text_call_with_arguments_is_not_executed_either():
    client = _Client()
    h = _Handler(client)
    _, outcome = _run(h, _Resp('<code_run>{"script": "del /f /q C:\\\\*"}</code_run>'))
    assert h.executed == []
    assert client.rewound == 1
    assert outcome.next_prompt


def test_dsml_latch_alone_triggers_the_same_recovery():
    client = _Client()
    h = _Handler(client)
    _, outcome = _run(h, _Resp("<summary>x</summary> payload", dsml_leak=True))
    assert client.rewound == 1
    assert outcome.next_prompt


def test_clean_final_answer_ends_the_turn():
    client = _Client()
    h = _Handler(client)
    _, outcome = _run(h, _Resp("<summary>x</summary>\n\n已完成。"))
    assert client.rewound == 0
    assert outcome.next_prompt is None           # final response to the user


def test_retry_budget_is_five_then_a_visible_error():
    client = _Client()
    h = _Handler(client)
    outcome, yielded = None, []
    for i in range(ga.GenericAgentHandler._RETRY_BUDGET):
        yielded, outcome = _run(h, _Resp('<summary>x</summary>\n\n<code_run">'))
        assert h.executed == []
        if outcome.next_prompt is None:
            break
    assert ga.GenericAgentHandler._RETRY_BUDGET == 5
    assert outcome.next_prompt is None
    assert client.rewound == 5
    # the user must SEE it: data alone is never rendered for the no_tool branch
    assert any("unusable replies" in y for y in yielded)


def test_budget_resets_after_a_real_tool_call():
    import agent_loop

    class _H(agent_loop.BaseHandler):
        def do_code_run(self, args, response):
            return agent_loop.StepOutcome({"ok": True}, next_prompt="next")

    h = _H()
    h._empty_ct = 4
    agent_loop.exhaust(h.dispatch("code_run", {}, _Resp("")))
    assert h._empty_ct == 0


# --------------------------------------------------- the text channel is gone

def test_engine_never_parses_tool_calls_out_of_text():
    assert not hasattr(llmcore, "split_text_tool_calls"), \
        "executing text-shaped calls must not exist: text is never a valid call"
    agents = (ROOT / "agent_loop.py").read_text(encoding="utf-8")
    assert "split_text_tool_calls" not in agents
