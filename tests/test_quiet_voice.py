"""A quiet voice must still be detected. On 2026-11-13 the user's "Phoenix" and "go to sleep" scored 2 to 5 voiced
frames or none: the mic's noise is mostly rumble under 100 Hz and Silero scores quiet speech low (0.6 of 14 frames
at a speech peak of 0.015). The detector now hears a copy without the rumble, four times louder."""

from __future__ import annotations

import importlib.util
import io
import queue
import sys
import threading
import unittest
from pathlib import Path

if importlib.util.find_spec("onnxruntime") is None:
    raise unittest.SkipTest("needs the engine's requirements")

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import numpy as np  # noqa: E402

from ai_linux.engine import audio as audio_mod  # noqa: E402
from ai_linux.engine.vad import GAIN, Louder  # noqa: E402


def tone(hz: float, peak: float, n: int = 16000) -> np.ndarray:
    return (peak * np.sin(2 * np.pi * hz * np.arange(n) / 16000)).astype(np.float32)


def through(x: np.ndarray) -> np.ndarray:
    louder = Louder()
    return np.concatenate([louder(x[i:i + 512]) for i in range(0, len(x) - 511, 512)])


class LouderTests(unittest.TestCase):
    def test_rumble_goes_and_the_voice_band_is_louder(self):
        self.assertLess(np.abs(through(tone(50, 0.1))[4000:]).max(), 0.01)  # the mic's hum and fan
        for hz in (200, 1000, 3000):
            self.assertAlmostEqual(np.abs(through(tone(hz, 0.02))[4000:]).max() / 0.02, GAIN, delta=0.15, msg=hz)

    def test_frames_join_without_a_click(self):
        out = through(tone(440, 0.05))
        self.assertLess(np.abs(np.diff(out[4000:])).max(), 0.05)  # a break at a frame edge would be a jump

    def test_a_loud_voice_is_clipped_not_wrapped(self):
        out = through(tone(440, 0.9))
        self.assertLessEqual(np.abs(out).max(), 1.0)
        self.assertEqual(out.dtype, np.float32)


class FakeEcho:
    ok = True

    def __init__(self, idle: bool) -> None:
        self._idle = idle

    def idle(self) -> bool:
        return self._idle

    def clean(self, frame):
        return frame


class ReadLoopTests(unittest.TestCase):
    def run_loop(self, echo) -> tuple[list[float], list[float]]:
        """Feeds a quiet 1 kHz tone; returns the peaks the detector saw and the peaks the engine got."""
        io_ = audio_mod.PipeWireAudioIO.__new__(audio_mod.PipeWireAudioIO)
        seen: list[float] = []
        plain: list[float] = []
        self.plain, self.io = plain, io_
        io_._vad_model = lambda x: seen.append(float(np.abs(x).max())) or np.float32(0.0)
        io_._vad_plain = lambda x: plain.append(float(np.abs(x).max())) or np.float32(0.5)
        io_._louder = Louder()
        io_._echo = echo
        io_._sample_queue = queue.Queue()
        io_._stop_rec = threading.Event()
        pcm = (tone(1000, 0.01, 512 * 20) * 32768).astype(np.int16).tobytes()
        io_._rec_proc = type("P", (), {"stdout": io.BytesIO(pcm)})()
        io_._read_loop()
        got = []
        self.scores = []
        while not io_._sample_queue.empty():
            frame, score = io_._sample_queue.get()
            got.append(float(np.abs(frame).max()))
            self.scores.append(score)
        return seen, got

    def test_the_detector_hears_the_louder_copy_and_the_engine_the_real_sound(self):
        for echo in (None, FakeEcho(idle=True)):
            seen, got = self.run_loop(echo)
            self.assertAlmostEqual(seen[-1], 0.01 * GAIN, delta=0.004)
            self.assertAlmostEqual(got[-1], 0.01, delta=0.001)  # speech to text gets the mic as it is

    def test_the_detector_starts_fresh_after_a_quiet_spell(self):
        """Minutes of room noise dulled it: the user's "Phoenix" scored 3 frames live and 20 replayed (2026-11-13)."""
        io_ = audio_mod.PipeWireAudioIO.__new__(audio_mod.PipeWireAudioIO)
        scores = iter([0.0] * (audio_mod.QUIET_RESET + 5) + [0.9] * 5 + [0.0] * (audio_mod.QUIET_RESET - 1))
        resets: list[int] = []

        class Detector:
            def __call__(self, x):
                return np.float32(next(scores))

            def reset_states(self):
                resets.append(io_._sample_queue.qsize())
        io_._vad_model, io_._louder, io_._echo = Detector(), Louder(), None
        io_._vad_plain = lambda x: np.float32(0.0)
        io_._sample_queue, io_._stop_rec = queue.Queue(), threading.Event()
        n = audio_mod.QUIET_RESET * 2 + 9
        io_._rec_proc = type("P", (), {"stdout": io.BytesIO(bytes(512 * 2 * n))})()
        io_._read_loop()
        self.assertEqual(resets, [audio_mod.QUIET_RESET - 1])  # once in the quiet, never around the voice

    def test_while_we_make_a_sound_the_old_detector_decides(self):
        """Its own detector, on the plain signal and never reset, as the barge-in numbers were measured: with the
        fresh one our own voice interrupted 5 of 14 replies (2026-11-13 evening; 1 of 14 that morning)."""
        self.run_loop(FakeEcho(idle=False))
        self.assertEqual(len(self.plain), 20)  # every frame, so its memory is the one it always had
        self.assertAlmostEqual(self.plain[-1], 0.01, delta=0.001)
        self.assertEqual(set(self.scores), {0.5})
        self.run_loop(FakeEcho(idle=True))
        self.assertEqual((len(self.plain), set(self.scores)), (20, {0.0}))


if __name__ == "__main__":
    unittest.main()
