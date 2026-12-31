import os
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from queue import SimpleQueue
from types import SimpleNamespace

import pytest


ROOT = Path(__file__).resolve().parents[2]
SPEC = spec_from_file_location("continue_cmd_under_test", ROOT / "frontends" / "continue_cmd.py")
assert SPEC and SPEC.loader
continue_cmd = module_from_spec(SPEC)
SPEC.loader.exec_module(continue_cmd)

LOG_CONTENT = (
    "=== Prompt === 2026-01-01 00:00:00\nhello\n\n"
    "=== Response === 2026-01-01 00:00:01 model=test\nworld\n\n"
)


def _agent(log_path):
    backend = SimpleNamespace(history=["backend turn"])
    client = SimpleNamespace(backend=backend, last_tools="cached tools")
    return SimpleNamespace(
        abort=lambda: None, log_path=log_path, history=["agent turn"],
        llmclients=[client], llmclient=client, handler=object(),
    )


def test_reset_snapshots_the_agents_active_log(tmp_path, monkeypatch):
    active_log = tmp_path / f"model_responses_{os.getpid() + 1}.txt"
    active_log.write_text(LOG_CONTENT, encoding="utf-8")
    agent = _agent(str(active_log))
    monkeypatch.setattr(continue_cmd, "_LOG_DIR", str(tmp_path))

    continue_cmd.reset_conversation(agent)

    snapshots = list(tmp_path.glob("model_responses_snapshot_*.txt"))
    assert active_log.read_text(encoding="utf-8") == ""
    assert len(snapshots) == 1
    assert snapshots[0].read_text(encoding="utf-8") == LOG_CONTENT
    assert agent.history == []
    assert agent.llmclient.backend.history == []
    assert agent.llmclient.last_tools == ""
    assert agent.handler is None


def test_reset_does_not_touch_pid_log_when_logging_is_disabled(tmp_path, monkeypatch):
    pid_log = tmp_path / f"model_responses_{os.getpid()}.txt"
    pid_log.write_text(LOG_CONTENT, encoding="utf-8")
    monkeypatch.setattr(continue_cmd, "_LOG_DIR", str(tmp_path))

    continue_cmd.reset_conversation(_agent(False))

    assert pid_log.read_text(encoding="utf-8") == LOG_CONTENT
    assert not list(tmp_path.glob("model_responses_snapshot_*.txt"))


def test_snapshot_retains_the_legacy_pid_fallback(tmp_path, monkeypatch):
    pid_log = tmp_path / "model_responses_123456.txt"
    pid_log.write_text(LOG_CONTENT, encoding="utf-8")
    monkeypatch.setattr(continue_cmd, "_LOG_DIR", str(tmp_path))

    snapshot = continue_cmd._snapshot_current_log(123456)

    assert pid_log.read_text(encoding="utf-8") == ""
    assert Path(snapshot).read_text(encoding="utf-8") == LOG_CONTENT


@pytest.fixture
def active_session(tmp_path, monkeypatch):
    monkeypatch.setattr(continue_cmd, "_LOG_DIR", str(tmp_path))
    monkeypatch.setattr(continue_cmd, "_LOG_GLOB", str(tmp_path / "model_responses_*.txt"))
    monkeypatch.setattr(continue_cmd, "_ROUNDS_CACHE_PATH", str(tmp_path / "rounds.json"))
    monkeypatch.setattr(continue_cmd, "_rounds_cache", {})
    active = tmp_path / f"model_responses_{os.getpid() + 1}.txt"
    active.write_text(
        '=== Prompt ===\n{"role":"user","content":[{"type":"text","text":"active turn"}]}\n'
        '=== Response ===\n[{"type":"text","text":"answer"}]\n', encoding="utf-8",
    )
    return _agent(str(active))


def _queued_command(agent, command):
    queue = SimpleQueue()
    assert continue_cmd.handle(agent, command, queue) is None
    return queue.get_nowait()["done"]


@pytest.mark.parametrize("send", [continue_cmd.handle_frontend_command, _queued_command])
def test_continue_cannot_reset_its_only_active_session(active_session, send):
    active = Path(active_session.log_path)
    before = active.read_bytes()

    assert "没有可恢复" in send(active_session, "/continue")
    assert "没有可恢复" in send(active_session, "/continue 1")
    assert active.read_bytes() == before
    assert active_session.llmclient.backend.history == ["backend turn"]


def test_continue_replays_the_selected_log_and_can_restore_the_snapshot(active_session, tmp_path):
    active = Path(active_session.log_path)
    previous = tmp_path / f"model_responses_{os.getpid() + 2}.txt"
    previous.write_bytes(active.read_bytes().replace(b"active turn", b"older turn"))
    os.utime(previous, (1_600_000_000, 1_600_000_000))

    listing = _queued_command(active_session, "/continue")
    assert "older turn" in listing and "active turn" not in listing
    _, target = continue_cmd.continue_with_path(active_session, "/continue 1")
    assert Path(target) == previous
    assert continue_cmd.extract_ui_messages(target)[0]["content"] == "older turn"
    assert active_session.llmclient.backend.history[0]["content"][0]["text"] == "older turn"

    assert "active turn" in continue_cmd.handle_frontend_command(active_session, "/continue")
    _queued_command(active_session, "/continue 1")
    assert active_session.llmclient.backend.history[0]["content"][0]["text"] == "active turn"
