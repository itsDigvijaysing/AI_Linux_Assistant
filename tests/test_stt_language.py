"""English-only speech to text: Parakeet v3 wrote the user's "Phoenix" in Russian letters (2026-11-08)."""

from __future__ import annotations

import importlib.util
import sys
import unittest
from pathlib import Path

for _mod in ("numpy", "onnxruntime", "soundfile", "yaml"):
    if importlib.util.find_spec(_mod) is None:
        raise unittest.SkipTest(f"needs {_mod} (the engine's requirements)")

import numpy as np  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from ai_linux.engine.asr import tdt_asr  # noqa: E402
from ai_linux.schema import DEFAULTS  # noqa: E402

LABELS = ["<unk>", "▁Ph", "oenix", "▁Феникс", "▁go", "é", "."]  # 3: "Феникс"


class FakeModel:
    """A joiner that hears "Phoenix" but likes the Cyrillic spelling a little more, as on 2026-11-08."""

    def __init__(self):
        self.step = 0

    def get_decoder_initial_state(self, batch_size=1):
        return np.zeros(1), np.zeros(1)

    def run_decoder(self, token, s0, s1):
        return np.zeros(1), s0, s1

    def run_joiner(self, enc, dec):
        blank = len(LABELS)
        scores = np.full(blank + 1 + 2, -5.0, np.float32)  # tokens, blank, two durations
        want = [(3, 1), (blank, None)][min(self.step, 1)] if self.step < 2 else (blank, None)
        if self.step == 0:
            scores[3], scores[1] = 2.0, 1.5  # "Феникс" over "Ph"
        elif self.step == 1:
            scores[2] = 2.0  # "oenix"
        else:
            scores[blank] = 2.0
        self.step += 1
        scores[blank + 2] = 1.0  # each step moves one frame on
        del want
        return scores


def transcriber(language: str) -> tdt_asr.AudioTranscriber:
    t = object.__new__(tdt_asr.AudioTranscriber)
    t.model = FakeModel()
    t.idx2token = {**dict(enumerate(LABELS)), len(LABELS): "<blank>"}
    t.blank_id = len(LABELS)
    t.tdt_durations = [0, 1]
    t.token_ban = tdt_asr.english_only(LABELS) if language == "en" else None
    return t


class EnglishOnlyTests(unittest.TestCase):
    def test_only_tokens_with_other_letters_are_banned(self):
        ban = tdt_asr.english_only(LABELS)
        self.assertEqual([i for i, v in enumerate(ban) if v == -np.inf], [3, 5])
        self.assertEqual(len(ban), len(LABELS) + 1)  # the blank token stays

    def test_the_name_comes_out_in_english_letters(self):
        frames = np.zeros((1, 4, 3), np.float32)
        any_lang = transcriber("any")
        self.assertEqual(any_lang._post_process_text(any_lang._decode_tdt(frames)), "Фениксoenix")
        en = transcriber("en")
        self.assertEqual(en._post_process_text(en._decode_tdt(frames)), "Phoenix")

    def test_english_is_the_default(self):
        self.assertEqual(DEFAULTS["stt_language"], "en")


if __name__ == "__main__":
    unittest.main()
