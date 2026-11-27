"""Where the pill sits: above a bottom dock that hides itself, since the work area leaves no room for it."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

if importlib.util.find_spec("gi") is None:
    raise unittest.SkipTest("no PyGObject")

from ai_linux.ui import pill  # noqa: E402


class FakeDock:
    def __init__(self, position="BOTTOM", fixed=False, icon=48):
        self.values = {"dock-position": position, "dock-fixed": fixed, "dash-max-icon-size": icon}

    def get_string(self, key):
        return self.values[key]

    def get_boolean(self, key):
        return self.values[key]

    def get_int(self, key):
        return self.values[key]


class DockRoomTests(unittest.TestCase):
    def test_a_bottom_dock_that_hides_gets_room(self):
        # the pill sat on Ubuntu Dock (auto-hide, 48 px icons, 2026-11-18): 10 + 6 + 48 + 6 + 14 + 4 px tall
        self.assertEqual(pill.dock_room(FakeDock(), reaches_bottom=True), 88)
        self.assertEqual(pill.dock_room(FakeDock(icon=64), reaches_bottom=True), 104)

    def test_no_extra_room_when_the_work_area_already_leaves_it(self):
        self.assertEqual(pill.dock_room(FakeDock(fixed=True), reaches_bottom=True), 0)
        self.assertEqual(pill.dock_room(FakeDock(), reaches_bottom=False), 0)  # a fixed dock's strut

    def test_no_room_for_a_side_dock_or_no_dock(self):
        self.assertEqual(pill.dock_room(FakeDock(position="LEFT"), reaches_bottom=True), 0)
        self.assertEqual(pill.dock_room(None, reaches_bottom=True), 0)


if __name__ == "__main__":
    unittest.main()
