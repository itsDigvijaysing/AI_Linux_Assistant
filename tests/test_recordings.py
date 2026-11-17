"""Keeping what was said as sound files, so a live mishearing can be replayed (off unless the user turns it on)."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from test_states import Rig  # noqa: E402  skips when the engine's requirements are missing


class RecordingTests(unittest.TestCase):
    def rig(self) -> Rig:
        rig = Rig("wake")
        self.addCleanup(rig.close)
        return rig

    def kept(self, rig: Rig) -> list[str]:
        folder = Path(rig.tmp.name) / "recordings"
        return sorted(p.read_text() for p in folder.glob("*.txt")) if folder.is_dir() else []

    def test_nothing_is_kept_by_default(self):
        rig = self.rig()
        rig.say("phoenix what is the time", 25)
        rig.step()
        self.assertEqual(self.kept(rig), [])

    def test_requests_and_dropped_sounds_are_kept_when_on(self):
        rig = self.rig()
        rig.engine.update_settings({"keep_recordings": True})
        rig.say("phoenix what is the time", 25)
        rig.step()
        rig.settle()
        rig.say("", 1)  # one voiced frame: dropped as too short, and that is what a missed "Phoenix" looks like
        rig.step()
        self.assertEqual(self.kept(rig), ["(too short: dropped)", "phoenix what is the time"])
        wavs = list((Path(rig.tmp.name) / "recordings").glob("*.wav"))
        self.assertEqual(len(wavs), 2)
        self.assertEqual((Path(rig.tmp.name) / "recordings").stat().st_mode & 0o777, 0o700)


if __name__ == "__main__":
    unittest.main()
