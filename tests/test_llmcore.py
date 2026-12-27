import unittest
from unittest.mock import Mock

import llmcore


class NativeToolClientTests(unittest.TestCase):
    def test_idless_results_keep_call_order_before_user_text(self):
        backend = Mock(history=[])
        backend.ask.return_value = iter(())
        client = llmcore.NativeToolClient(backend)
        client.log_path = False
        results = [{'tool_use_id': '', 'content': 'first'},
                   {'tool_use_id': 'call_1', 'content': 'native'},
                   {'tool_use_id': '', 'content': 'second'}]
        list(client.chat([{'role': 'user', 'content': 'next', 'tool_results': results}]))
        backend.ask.assert_called_once_with({'role': 'user', 'content': [
            {'type': 'tool_result', 'tool_use_id': 'call_1', 'content': 'native'},
            {'type': 'text', 'text': '<tool_result>first</tool_result>'},
            {'type': 'text', 'text': '<tool_result>second</tool_result>'},
            {'type': 'text', 'text': 'next'},
        ]})
