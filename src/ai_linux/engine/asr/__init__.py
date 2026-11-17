"""Parakeet speech-to-text (ONNX; the TDT encoder can use the Intel GPU).

Adapted from GLaDOS (MIT): LICENSES/GLaDOS.txt.
"""

from __future__ import annotations


def get_transcriber(engine: str = "parakeet-tdt", device: str = "cpu", language: str = "en"):
    """``device`` intel-gpu puts TDT's encoder on the Intel GPU (falls back to the CPU); CTC always uses the CPU.
    ``language`` "en" keeps TDT (25 languages) to English letters; CTC is an English-only model."""
    if engine in ("tdt", "parakeet-tdt"):
        from .tdt_asr import AudioTranscriber

        return AudioTranscriber(device=device, language=language)
    if engine in ("ctc", "parakeet-ctc"):
        from .ctc_asr import AudioTranscriber

        return AudioTranscriber()
    raise ValueError(f"unknown speech-to-text engine {engine!r}")
