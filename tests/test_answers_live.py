"""Answering the assistant's own question by voice, from the live test of 2026-11-08: a short "yes" was dropped,
the question then waited 55 s, and its own "Say yes or no" was once heard as the answer."""

from __future__ import annotations

import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from test_states import Rig, service  # noqa: E402  skips when the engine's requirements are missing

from ai_linux.engine import answers  # noqa: E402


class SpokenAnswerTests(unittest.TestCase):
    def rig(self, **kw) -> Rig:
        rig = Rig("wake", **kw)
        self.addCleanup(rig.close)
        return rig

    def ask(self, rig: Rig) -> None:
        rig.say("phoenix delete the old logs", 25)
        rig.until(lambda: rig.engine.confirming, "no question")

    def asked(self, rig: Rig) -> None:
        """The question has been spoken to its end."""
        rig.until(lambda: rig.engine.confirming and not rig.playing.is_set() and rig.engine.say_q.empty()
                  and not rig.engine.speaking, "the question never ended")

    def verdicts(self, rig: Rig) -> list[bool]:
        return [ev["allowed"] for ev in rig.events if ev.get("ev") == "confirm_done"]

    def spoken(self, rig: Rig) -> list[str]:
        return [c.args[0] for c in rig.engine.tts.generate_speech_audio.call_args_list]

    def test_a_short_yes_is_heard(self):
        rig = self.rig()
        self.ask(rig)
        self.asked(rig)
        rig.say("yes", 4)  # a quick "yes" has 3 to 7 voiced frames (engine.log, 2026-11-08)
        rig.until(lambda: self.verdicts(rig), "the yes was dropped")
        self.assertEqual(self.verdicts(rig), [True])

    def test_a_click_is_not_an_answer(self):
        rig = self.rig()
        self.ask(rig)
        self.asked(rig)
        rig.say("yes", 2)  # 2-frame noises were written as "Yeah." (engine.log, 2026-11-08): never a yes to a command
        self.assertEqual(self.verdicts(rig), [])

    def test_silence_asks_once_more_then_gives_up_soon(self):
        self.enterContext(mock.patch.object(service, "ANSWER_WAIT_S", 0.15))
        self.enterContext(mock.patch.object(service, "CONFIRM_S", 30.0))
        rig = self.rig()
        t0 = time.monotonic()
        self.ask(rig)
        rig.until(lambda: self.verdicts(rig), "the question never gave up", timeout=5)
        self.assertEqual(self.verdicts(rig), [False])
        self.assertLess(time.monotonic() - t0, 3.0)  # was CONFIRM_S of doing nothing
        questions = [s for s in self.spoken(rig) if "rm -r old_logs" in s]
        self.assertEqual(len(questions), 2, self.spoken(rig))

    def test_the_question_never_says_the_answer(self):
        rig = self.rig()
        self.ask(rig)
        self.asked(rig)
        said = " ".join(self.spoken(rig)).lower()
        self.assertFalse({"yes", "no"} & set(answers.words(said).split()), said)  # its echo was heard as "Yes."

    def test_its_own_words_over_the_question_are_not_the_answer(self):
        self.enterContext(mock.patch.object(service, "CONFIRM_S", 30.0))
        rig = self.rig(think=0.0)
        rig.say("phoenix delete the old logs", 25)
        rig.until(lambda: rig.engine.confirming and rig.playing.is_set(), "no question")
        rig.say("should i run", 12)  # the question leaking past echo cancelling
        self.assertEqual(self.verdicts(rig), [])
        self.assertTrue(rig.engine.confirming, rig.describe())
        self.assertEqual([t for t, _ in rig.handled if "should" in t], [])  # nor a new request
        self.asked(rig)  # cut short by its own echo: said again, whole
        self.assertEqual(len([s for s in self.spoken(rig) if "rm -r old_logs" in s]), 2, self.spoken(rig))
        rig.say("yes", 5)
        rig.until(lambda: self.verdicts(rig), "the yes after it was lost")
        self.assertEqual(self.verdicts(rig), [True])


class AnswerWordTests(unittest.TestCase):
    def test_a_no_after_okay_is_a_no(self):
        for reply in ("Okay, no.", "ok no", "Yeah, no.", "Sure, don't.", "alright never mind"):
            self.assertTrue(answers.says_no(reply), reply)
            self.assertFalse(answers.says_yes(reply), reply)

    def test_plain_answers(self):
        for reply in ("Yes.", "yeah", "Yes please", "okay", "go ahead", "Yes, do it"):
            self.assertTrue(answers.says_yes(reply), reply)
            self.assertFalse(answers.says_no(reply), reply)
        for reply in ("No.", "nope", "No thanks", "don't", "cancel"):
            self.assertTrue(answers.says_no(reply), reply)


if __name__ == "__main__":
    unittest.main()
