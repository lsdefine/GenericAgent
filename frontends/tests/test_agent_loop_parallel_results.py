"""Contract: every tool_use_id in a turn must get exactly one non-empty tool_result.

Regression for issue #895: one parallel tool call raising / asking to exit /
returning no data used to discard all sibling results, and ``NativeToolClient``
then refilled the missing tool_use_ids with ``""`` — the model saw "the tool
said nothing" and re-ran the same command or gave up.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

def _load_module(name):
    """Load a repo-root module by path (other suites already claim these names in sys.modules)."""
    import importlib.util

    spec = importlib.util.spec_from_file_location(f"ga_{name}_895", ROOT / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


_agent_loop = _load_module("agent_loop")
BaseHandler = _agent_loop.BaseHandler
StepOutcome = _agent_loop.StepOutcome
agent_runner_loop = _agent_loop.agent_runner_loop


class _Parent:
    task_dir = None


class _Function:
    def __init__(self, name, args):
        self.name = name
        self.arguments = json.dumps(args)


class _ToolCall:
    def __init__(self, call_id, name, args):
        self.id = call_id
        self.type = "function"
        self.function = _Function(name, args)


class _Response:
    def __init__(self, calls):
        self.tool_calls = calls
        self.content = ""
        self.thinking = ""


class _Client:
    """Minimal stand-in for llmcore.NativeToolClient (chat() is a generator)."""

    def __init__(self, response):
        self.response = response
        self.last_tools = ""

    def chat(self, messages=None, tools=None):
        yield ""
        return self.response


class _Handler(BaseHandler):
    def __init__(self, ran):
        self.parent = _Parent()
        self.current_turn = 0
        self._done_hooks = []
        self.ran = ran
        self.turn_results = []

    def turn_end_callback(self, response, tool_calls, tool_results, turn, next_prompt, exit_reason):
        self.turn_results.append(list(tool_results))
        return next_prompt

    def do_ok(self, args, response):
        self.ran.append(("ok", args.get("v")))
        yield "[ok] ran\n"
        return StepOutcome({"value": args.get("v")}, next_prompt="continue after ok")

    def do_boom(self, args, response):
        self.ran.append(("boom", args.get("v")))
        yield "[start]\n"
        raise RuntimeError("driver crashed")

    def do_exit(self, args, response):
        self.ran.append(("exit", args.get("v")))
        return StepOutcome({"asked": True}, next_prompt="", should_exit=True)


def _run(tools, max_turns=1):
    ran = []
    handler = _Handler(ran)
    calls = [_ToolCall(f"call_{i}", name, args) for i, (name, args) in enumerate(tools)]
    client = _Client(_Response(calls))
    for _ in agent_runner_loop(client, "sys", "go", handler, [], max_turns=max_turns, verbose=False):
        pass
    return handler.turn_results[-1], ran


def _by_id(results):
    return {r["tool_use_id"]: json.loads(r["content"]) for r in results}


def test_parallel_success_keeps_all_results():
    results, ran = _run([("ok", {"v": 1}), ("ok", {"v": 2})])
    assert [r["tool_use_id"] for r in results] == ["call_0", "call_1"]
    assert _by_id(results) == {"call_0": {"value": 1}, "call_1": {"value": 2}}
    assert ran == [("ok", 1), ("ok", 2)]


def test_exception_in_one_call_does_not_discard_siblings():
    results, ran = _run([("boom", {"v": 1}), ("ok", {"v": 2})])
    out = _by_id(results)
    assert list(out) == ["call_0", "call_1"]
    assert out["call_0"]["status"] == "error" and "driver crashed" in out["call_0"]["error"]
    assert out["call_1"] == {"value": 2}
    assert ran == [("boom", 1), ("ok", 2)]  # sibling still executed


def test_exit_fills_skipped_results_for_remaining_calls():
    results, ran = _run([("exit", {"v": 1}), ("ok", {"v": 2})])
    out = _by_id(results)
    assert list(out) == ["call_0", "call_1"]
    assert out["call_0"] == {"asked": True}
    assert out["call_1"]["status"] == "skipped"
    assert ran == [("exit", 1)]  # the rest must not run


def test_unknown_tool_still_reports_something():
    results, ran = _run([("nosuchtool", {}), ("ok", {"v": 2})])
    out = _by_id(results)
    assert list(out) == ["call_0", "call_1"]
    assert out["call_0"]["status"] == "no_data"
    assert out["call_0"]["detail"]  # not an empty string
    assert out["call_1"] == {"value": 2}
    assert ran == [("ok", 2)]


def _load_llmcore():
    return _load_module("llmcore")


def test_llmcore_pending_id_is_filled_with_explicit_marker():
    llmcore = _load_llmcore()
    class _Backend:
        name = "stub"
        model = "stub-model"
        system = ""
        tools = None
        history = ["seed"]  # non-empty so _pending_tool_ids survives

        def __init__(self):
            self.seen = []

        def ask(self, merged):
            self.seen.append(merged)
            yield ""

    client = llmcore.NativeToolClient(_Backend())
    client._pending_tool_ids = ["call_lost"]
    for _ in client.chat(messages=[{"role": "user", "content": "continue", "tool_results": []}], tools=None):
        pass

    blocks = [c for msg in client.backend.seen for c in msg["content"] if c.get("type") == "tool_result"]
    lost = [b for b in blocks if b["tool_use_id"] == "call_lost"]
    assert len(lost) == 1
    assert lost[0]["content"].strip(), "missing tool_result must not be filled with an empty string"
    assert json.loads(lost[0]["content"])["status"] == "no_result"
