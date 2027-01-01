"""/new must switch the agent's log to a brand-new model_responses_<logid>.txt file.

Before the fix, `continue_cmd.reset_conversation` only snapped/cleared the log of
`model_responses_<pid>.txt` (a stale pid-based name), so /new kept appending every
new session to the process's birth log file and /resume could not tell sessions apart.
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import continue_cmd  # noqa: E402


class _Backend:
    def __init__(self):
        self.history = ["old"]


class _Client:
    def __init__(self):
        self.log_path = None
        self.backend = _Backend()
        self.last_tools = "x"


class _Agent:
    def __init__(self, log_path):
        self.log_path = log_path
        self.history = ["old"]
        self.handler = object()
        self.llmclient = _Client()
        self.aborted = False

    def abort(self):
        self.aborted = True


def _patch_log_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(continue_cmd, "_LOG_DIR", str(tmp_path))
    monkeypatch.setattr(continue_cmd, "_LOCK_DIR", str(tmp_path / ".locks"))


def test_reset_conversation_switches_to_new_log_file(tmp_path, monkeypatch):
    _patch_log_dir(tmp_path, monkeypatch)
    old = tmp_path / "model_responses_123456.txt"
    old.write_text("=== Prompt ===\nold turn\n=== Response ===\nold answer\n", encoding="utf-8")
    agent = _Agent(str(old))

    msg = continue_cmd.reset_conversation(agent)

    assert msg
    assert agent.aborted
    assert agent.log_path != str(old)
    assert os.path.basename(agent.log_path).startswith("model_responses_")
    assert os.path.dirname(agent.log_path) == str(tmp_path)
    assert agent.llmclient.log_path == agent.log_path
    assert agent.history == [] and agent.llmclient.backend.history == []
    assert agent.handler is None
    # 旧日志原样保留(不再被截断/清空)
    assert old.read_text(encoding="utf-8").startswith("=== Prompt ===")


def test_consecutive_new_calls_each_get_distinct_file(tmp_path, monkeypatch):
    _patch_log_dir(tmp_path, monkeypatch)
    birth = str(tmp_path / "model_responses_000001.txt")
    agent = _Agent(birth)
    seen = set()
    for _ in range(20):
        continue_cmd.reset_conversation(agent)
        seen.add(agent.log_path)
    assert len(seen) == 20
    assert birth not in seen
