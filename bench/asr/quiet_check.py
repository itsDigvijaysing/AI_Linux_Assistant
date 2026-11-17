"""Does the voice detector find a quiet voice over this mic's own noise? Short phrases at falling loudness are mixed
into a recording of the room, and Silero counts voiced frames on the mic as it is and on the louder copy it hears
since 2026-11-13 (`engine/vad.py` Louder). The room is recorded first: stay silent for 10 s.

  PYTHONPATH=src python bench/asr/quiet_check.py            records the room, then measures
  PYTHONPATH=src python bench/asr/quiet_check.py keep       reuses the last room recording
Lab numbers only: the voices are SuperTonic's. Your own voice is checked with Safety -> Keep recordings.
"""
import os
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.modules["openvino_telemetry"] = None
WORK = Path(os.environ.get("AILX_WORK") or os.path.expanduser("~/.cache/ai-linux/asr-bench"))
ROOM = WORK / "room.raw"
PHRASES = ("Phoenix.", "Go to sleep.", "Yes.", "Stop.")
PEAKS = (0.6, 0.2, 0.05, 0.03, 0.02, 0.015, 0.01)
WINDOW = 94  # frames, 3 s


def probs(x, louder=None) -> np.ndarray:
    from ai_linux.engine.vad import VAD
    vad = VAD()
    return np.array([float(vad((louder(x[i:i + 512]) if louder else x[i:i + 512])[None])) for i in range(0, len(x) - 511, 512)])


def resample(x, sr_in, sr_out):
    n = int(round(len(x) * sr_out / sr_in))
    spec = np.fft.rfft(x)
    out = np.zeros(n // 2 + 1, complex)
    m = min(len(spec), len(out))
    out[:m] = spec[:m]
    return (np.fft.irfft(out, n) * (n / len(x))).astype(np.float32)


def main() -> None:
    from ai_linux.engine.tts import SpeechSynthesizer
    from ai_linux.engine.vad import Louder
    if "keep" not in sys.argv[1:] or not ROOM.exists():
        WORK.mkdir(parents=True, exist_ok=True)
        print("recording the room for 10 s: stay silent")
        subprocess.run(["timeout", "10", "pw-record", "--container", "raw", "--rate", "16000", "--channels", "1",
                        "--format", "s16", str(ROOM)], check=False)
    room = np.frombuffer(ROOM.read_bytes(), np.int16).astype(np.float32) / 32768
    p = probs(room)
    starts = [i for i in range(0, len(p) - WINDOW, 10) if p[i:i + WINDOW].max() < 0.2][:3]
    if not starts:
        sys.exit("someone was talking in the room recording: run it again in silence")
    rooms = [room[i * 512:(i + WINDOW) * 512] for i in starts]
    spec = np.abs(np.fft.rfft(rooms[0])) ** 2
    freq = np.fft.rfftfreq(len(rooms[0]), 1 / 16000)
    print(f"room: rms {np.sqrt(np.mean(rooms[0] ** 2)):.4f}, peak {np.abs(rooms[0]).max():.3f}, "
          f"{100 * spec[freq < 100].sum() / spec.sum():.0f} % of it under 100 Hz")
    print("room alone, highest voice score: as it is", " ".join(f"{probs(r).max():.2f}" for r in rooms),
          "| louder", " ".join(f"{probs(r, Louder()).max():.2f}" for r in rooms))
    counts: dict = {}
    for voice in ("M1", "F1", "M3"):
        tts = SpeechSynthesizer(voice=voice)
        for text in PHRASES:
            clean = resample(tts.generate_speech_audio(text, speed=1.3), tts.sample_rate, 16000)
            for peak in PEAKS:
                for r in rooms:
                    x = r.copy()
                    speech = clean * (peak / np.abs(clean).max())
                    x[12000:12000 + len(speech)] += speech[:len(x) - 12000]
                    counts.setdefault((peak, "plain"), []).append(int((probs(x) > 0.5).sum()))
                    counts.setdefault((peak, "louder"), []).append(int((probs(x, Louder()) > 0.5).sum()))
    n = len(counts[(PEAKS[0], "plain")])
    print(f"\nspeech peak | voiced frames on average (clips of {n} with under 3: lost as a request)")
    for peak in PEAKS:
        print(f"  {peak:5.3f}     " + "   ".join(
            f"{kind} {np.mean(counts[(peak, kind)]):5.1f} ({sum(v < 3 for v in counts[(peak, kind)]):2})"
            for kind in ("plain", "louder")))


if __name__ == "__main__":
    main()
