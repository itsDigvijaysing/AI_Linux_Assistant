"""wl-copy leaves a child serving the clipboard, and the child keeps the output pipes open. Reading its output
waited out the whole 20 s timeout, the copy counted as failed and the paste keys were never pressed (measured
2026-11-13 with the real wl-copy; the paste tests all faked the executor, so they passed)."""

from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_linux.safety import ActionGate, Executor  # noqa: E402

# what wl-copy does: the parent returns at once, a child stays behind with the same stdout and stderr
LIKE_WL_COPY = "import os, time\nif os.fork():\n    os._exit(0)\ntime.sleep(3)\n"


class LeftBehindChildTests(unittest.TestCase):
    def run_it(self, **kw) -> tuple[dict, float]:
        ex = Executor(ActionGate(armed=True, confirm_globs=[]))
        t0 = time.monotonic()
        r = ex.run_argv([sys.executable, "-c", LIKE_WL_COPY], tool_name="desktop.clipboard", resource_caps=False,
                        timeout=2, **kw)
        return r, time.monotonic() - t0

    def test_reading_the_output_waits_for_the_child(self):
        r, took = self.run_it()
        self.assertIn("timed out", r.get("error", ""))  # the old behaviour, kept as the proof of the cause

    def test_without_reading_it_returns_at_once(self):
        r, took = self.run_it(capture=False)
        self.assertEqual(r.get("returncode"), 0, r)
        self.assertLess(took, 1.0)


class LaunchWaitTests(unittest.TestCase):
    def test_setsid_wait_returns_the_launchers_exit_code_at_once(self):
        # how searches run xdg-open: its exit code comes back, the browser it starts is not waited for
        ex = Executor(ActionGate(armed=True, confirm_globs=[]))
        launcher = "import os, sys, time\nif os.fork():\n    sys.exit(3)\ntime.sleep(3)\n"
        t0 = time.monotonic()
        r = ex.run_argv(["setsid", "-f", "-w", sys.executable, "-c", launcher], tool_name="desktop.open_app_or_link",
                        resource_caps=False, capture=False, timeout=2)
        self.assertEqual(r.get("returncode"), 3, r)
        self.assertLess(time.monotonic() - t0, 1.0)


if __name__ == "__main__":
    unittest.main()
