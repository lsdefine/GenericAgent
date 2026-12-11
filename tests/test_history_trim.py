import unittest
from copy import deepcopy
from types import SimpleNamespace

from llmcore import trim_messages_history


def tool_exchange(call_id):
    return [
        {"role": "assistant", "content": [
            {"type": "tool_use", "id": call_id, "name": "file_read", "input": {"path": "notes.txt"}}
        ]},
        {"role": "user", "content": [
            {"type": "tool_result", "tool_use_id": call_id, "content": "A long observation. " * 40}
        ]},
    ]


class TestHistoryTrim(unittest.TestCase):
    def setUp(self):
        self.session = SimpleNamespace(context_win=50, trim_keep_prefix=2)

    def test_oversized_protected_history_keeps_tool_call_and_result(self):
        history = [{"role": "user", "content": "Read the notes"}, *tool_exchange("read-1")]
        expected = deepcopy(history)
        for _ in range(2):
            trim_messages_history(history, self.session)
            self.assertEqual(history, expected)

    def test_actual_trim_removes_tool_call_whose_result_was_dropped(self):
        history = [{"role": "user", "content": "Read the notes"}, *tool_exchange("old")]
        for i in range(7):
            history.extend([{"role": "assistant", "content": f"Answer {i}"},
                            {"role": "user", "content": f"Question {i}"}])
        recent = tool_exchange("recent")
        history.extend(deepcopy(recent))
        original_length = len(history)

        trim_messages_history(history, self.session)

        self.assertLess(len(history), original_length)
        self.assertEqual(history[-2:], recent)
        self.assertEqual(history[1]["content"], [{"type": "text", "text": "..."}])
