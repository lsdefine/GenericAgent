"""Offline: python -m unittest discover -s tests -p test_code_run.py"""
import tempfile
import threading
import time
import unittest

import ga


def _run_code(code, code_type="python", timeout=10, stop_signal=None):
    with tempfile.TemporaryDirectory() as tmp:
        gen = ga.code_run(
            code,
            code_type=code_type,
            timeout=timeout,
            cwd=tmp,
            code_cwd=tmp,
            stop_signal=stop_signal,
            myprint=lambda *a, **k: None,
        )
        try:
            while True:
                next(gen)
        except StopIteration as e:
            return e.value


class CodeRunTests(unittest.TestCase):
    def test_quick_python_exits_never_lose_exit_code(self):
        for i in range(20):
            res = _run_code(f"print('ok', {i})")
            self.assertEqual(res["exit_code"], 0, f"iter {i}: {res}")
            self.assertEqual(res["status"], "success", f"iter {i}: {res}")
            self.assertIn(f"ok {i}", res["stdout"])

    def test_nonzero_exit_code_preserved(self):
        res = _run_code("import sys; print('boom'); sys.exit(7)")
        self.assertEqual(res["exit_code"], 7, res)
        self.assertEqual(res["status"], "error", res)
        self.assertIn("boom", res["stdout"])

    def test_close_stdout_before_exit_waits_for_real_exit_code(self):
        res_ok = _run_code(
            "import os, time; print('flushed', flush=True); "
            "os.close(1); os.close(2); time.sleep(0.2)"
        )
        self.assertEqual(res_ok["exit_code"], 0, res_ok)
        self.assertEqual(res_ok["status"], "success", res_ok)
        self.assertIn("flushed", res_ok["stdout"])

        res_err = _run_code(
            "import os, sys, time; print('closing', flush=True); "
            "os.close(1); os.close(2); time.sleep(0.2); sys.exit(5)"
        )
        self.assertEqual(res_err["exit_code"], 5, res_err)
        self.assertEqual(res_err["status"], "error", res_err)

    def test_timeout_with_open_and_closed_stdout(self):
        t0 = time.monotonic()
        res_open = _run_code("import time; print('start', flush=True); time.sleep(10)", timeout=1)
        elapsed_open = time.monotonic() - t0
        self.assertEqual(res_open["status"], "error", res_open)
        self.assertIsNotNone(res_open["exit_code"], res_open)
        self.assertNotEqual(res_open["exit_code"], 0, res_open)
        self.assertIn("[Timeout Error]", res_open["stdout"])
        self.assertLess(elapsed_open, 5.0)

        t0 = time.monotonic()
        res_closed = _run_code(
            "import os, time; print('start', flush=True); "
            "os.close(1); os.close(2); time.sleep(10)",
            timeout=1,
        )
        elapsed_closed = time.monotonic() - t0
        self.assertEqual(res_closed["status"], "error", res_closed)
        self.assertIsNotNone(res_closed["exit_code"], res_closed)
        self.assertNotEqual(res_closed["exit_code"], 0, res_closed)
        self.assertIn("[Timeout Error]", res_closed["stdout"])
        self.assertLess(elapsed_closed, 5.0)

    def test_stop_signal_after_stdout_closed(self):
        stop = []
        threading.Timer(0.3, lambda: stop.append(1)).start()
        t0 = time.monotonic()
        res = _run_code(
            "import os, time; print('running', flush=True); "
            "os.close(1); os.close(2); time.sleep(10)",
            timeout=10,
            stop_signal=stop,
        )
        elapsed = time.monotonic() - t0
        self.assertEqual(res["status"], "error", res)
        self.assertIsNotNone(res["exit_code"], res)
        self.assertNotEqual(res["exit_code"], 0, res)
        self.assertIn("[Stopped]", res["stdout"])
        self.assertLess(elapsed, 4.0)


if __name__ == "__main__":
    unittest.main()
