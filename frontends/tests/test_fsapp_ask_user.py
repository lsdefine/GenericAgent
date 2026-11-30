"""Feishu ask_user interrupt should show the question and options, not complete the task.

Run: pytest frontends/tests/test_fsapp_ask_user.py -v
"""
import ast
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent.parent
SOURCE = (ROOT / "frontends" / "fsapp.py").read_text(encoding="utf-8")


def _load(*names):
    tree = ast.parse(SOURCE)
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in names]
    ns = {"getattr": getattr}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "fsapp.py", "exec"), ns)
    return ns


HELPERS = _load("_extract_ask_user_event", "_render_ask_user_text", "_make_task_hook")
extract = HELPERS["_extract_ask_user_event"]
render = HELPERS["_render_ask_user_text"]
make_hook = HELPERS["_make_task_hook"]


def _interrupt_ctx(question, candidates, content=""):
    payload = {
        "status": "INTERRUPT",
        "intent": "HUMAN_INTERVENTION",
        "data": {"question": question, "candidates": candidates},
    }
    parent = SimpleNamespace(_fs_active_task_id="task-1")
    return {
        "self": SimpleNamespace(parent=parent),
        "exit_reason": {"result": "EXITED", "data": payload},
        "response": SimpleNamespace(content=content),
        "summary": None,
    }


def test_extracts_question_and_options():
    event = extract(_interrupt_ctx("喜欢哪种颜色？", ["红色", "绿色", "蓝色"]))
    assert event["question"] == "喜欢哪种颜色？"
    assert event["candidates"] == ["红色", "绿色", "蓝色"]
    text = render(event)
    assert "喜欢哪种颜色？" in text
    assert "1. 红色" in text
    assert "2. 绿色" in text
    assert "3. 蓝色" in text
    assert "正在等待你的回答" in text


def test_extracts_question_without_candidates():
    event = extract(_interrupt_ctx("你的名字是？", []))
    assert event["question"] == "你的名字是？"
    assert event["candidates"] == []
    assert "你的名字是？" in render(event)
    assert "1." not in render(event)


def test_ignores_ordinary_exit():
    parent = SimpleNamespace(_fs_active_task_id="task-1")
    ctx = {
        "self": SimpleNamespace(parent=parent),
        "exit_reason": {"result": "CURRENT_TASK_DONE", "data": {}},
        "response": SimpleNamespace(content="done"),
    }
    assert extract(ctx) is None


def test_hook_asks_and_skips_on_final():
    asked, finished = [], []
    hook = make_hook(SimpleNamespace(), "task-1", finished.append, asked.append)
    hook(_interrupt_ctx("选一个", ["A", "B"], content="我先问一下"))
    assert len(asked) == 1
    assert asked[0]["candidates"] == ["A", "B"]
    assert finished == []


def test_hook_still_finalizes_ordinary_exit():
    asked, finished = [], []
    hook = make_hook(SimpleNamespace(), "task-1", finished.append, asked.append)
    parent = SimpleNamespace(_fs_active_task_id="task-1")
    hook({
        "self": SimpleNamespace(parent=parent),
        "exit_reason": {"result": "CURRENT_TASK_DONE", "data": {}},
        "response": SimpleNamespace(content="模型正文"),
    })
    assert asked == []
    assert finished == ["模型正文"]
