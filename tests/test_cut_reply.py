"""Offline: python -m unittest discover -s tests -p test_cut_reply.py"""
import json
import unittest

import agent_loop
import llmcore


def drain(gen):
    chunks = []
    try:
        while True: chunks.append(next(gen))
    except StopIteration as e: return "".join(c for c in chunks if c), e.value


def sse(*events, done=True):
    lines = [f"data: {json.dumps(e)}".encode() for e in events]
    return drain(llmcore._parse_openai_sse(lines + [b"data: [DONE]"] * done, stats={}))


def chunk(finish=None, **delta): return {"choices": [{"delta": delta, "finish_reason": finish}]}


CUT_CALL = [{"index": 0, "id": "c1", "function": {"name": "code_run", "arguments": '{"script": "print(1'}}]


class CutReplyTests(unittest.TestCase):
    def test_stream_cut_by_the_token_limit_is_marked(self):
        shown, blocks = sse(chunk(content="Plan:"), chunk("length"))
        self.assertTrue(blocks[-1]["text"].endswith("max_tokens !!!]"))
        self.assertEqual(shown, blocks[-1]["text"])

    def test_stream_without_a_terminator_is_marked(self):
        self.assertIn("[!!! 流异常中断", sse(chunk(content="Plan:"), done=False)[1][-1]["text"])

    def test_complete_streams_are_unchanged(self):
        for events, done in (([chunk(content="ok"), chunk("stop")], False), ([chunk(content="ok")], True)):
            self.assertEqual(sse(*events, done=done), ("ok", [{"type": "text", "text": "ok"}]))

    def test_empty_stream_still_reaches_the_retry(self):
        self.assertEqual(sse(done=False), ("", []))

    def test_json_reply_cut_by_the_token_limit_is_marked_before_the_tool_call(self):
        data = {"choices": [{"message": {"content": "Plan:", "tool_calls": CUT_CALL}, "finish_reason": "length"}]}
        _, blocks = drain(llmcore._parse_openai_json(data, stats={}))
        self.assertEqual([b["type"] for b in blocks], ["text", "text", "tool_use"])
        self.assertIn("max_tokens !!!]", blocks[1]["text"])

    def test_cut_tool_call_is_not_executed(self):
        ran = []

        class Handler(agent_loop.BaseHandler):
            def do_code_run(self, args, response): ran.append(args)

        _, blocks = sse(chunk(tool_calls=CUT_CALL), chunk("length"))
        call = blocks[-1]
        _, outcome = drain(Handler().dispatch(call["name"], call["input"], None))
        self.assertEqual(ran, [])
        self.assertIn("nothing was executed", outcome.data)


if __name__ == "__main__":
    unittest.main()
