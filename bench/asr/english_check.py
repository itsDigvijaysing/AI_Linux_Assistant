"""Does English-only speech to text lose anything? Three ways to hear the same clips:
  tdt-any  Parakeet TDT 0.6B v3 as it ships (25 languages; wrote "Phoenix" in Russian letters on 2026-11-08)
  tdt-en   the same model, tokens with non-English letters blocked in the decoder (the default since 2026-11-13)
  ctc      Parakeet TDT-CTC 110M, an English-only model (already in models/ASR)

Run from the repo root with the engine venv, under the 6 GB scope:
  PYTHONPATH=src python bench/asr/english_check.py synth          SuperTonic voices, 4 conditions (lab numbers only)
  PYTHONPATH=src python bench/asr/english_check.py dir <folder>   your own .wav recordings, side by side
For `dir`, name a clip after what was said ("phoenix open my files.wav") to get it scored; any name works.
Record with: arecord -f S16_LE -r 16000 -c 1 -d 4 "phoenix open my files.wav"
"""
import json
import os
import re
import sys
import time
from pathlib import Path

import numpy as np
import soundfile as sf

sys.modules["openvino_telemetry"] = None
WORK = Path(os.environ.get("AILX_WORK") or os.path.expanduser("~/.cache/ai-linux/asr-bench"))
# What the user said in the live test of 2026-11-08, as it should have been heard.
SENTENCES = [
    "Phoenix.", "Hey Phoenix.", "Phoenix, go to sleep.", "Phoenix, what is the time right now?",
    "Phoenix, open text editor.", "Phoenix, switch to files.", "Open my pictures folder.", "Close the files.",
    "Turn the volume up.", "What's my battery level?", "Which app can edit video?", "Run the command ls.",
    "Set a timer for five minutes.", "Remind me to drink water in two minutes.", "Create a task for me.",
    "Play hello on YouTube.", "Change your voice.", "Yes.", "No.", "Remember my favourite colour is blue.",
]
VOICES = ("M1", "F1", "M3")
NUMS = {"five": "5", "two": "2"}


def resample(x, sr_in, sr_out):
    n = int(round(len(x) * sr_out / sr_in))
    spec = np.fft.rfft(x)
    out = np.zeros(n // 2 + 1, complex)
    m = min(len(spec), len(out))
    out[:m] = spec[:m]
    return (np.fft.irfft(out, n) * (n / len(x))).astype(np.float32)


def words(text: str) -> list[str]:
    return [NUMS.get(w, w) for w in re.findall(r"[a-z0-9']+", text.lower().replace("favorite", "favourite"))]


def errors(ref: list[str], hyp: list[str]) -> int:
    d = list(range(len(hyp) + 1))
    for i, r in enumerate(ref, 1):
        prev, d[0] = d[0], i
        for j, h in enumerate(hyp, 1):
            prev, d[j] = d[j], min(d[j] + 1, d[j - 1] + 1, prev + (r != h))
    return d[-1]


def foreign(text: str) -> bool:
    return any(ord(ch) > 127 for ch in text)


def make() -> list[dict]:
    from ai_linux.engine.tts import SpeechSynthesizer
    rng = np.random.default_rng(7)
    items = []
    for voice in VOICES:
        tts = SpeechSynthesizer(voice=voice)
        for i, text in enumerate(SENTENCES):
            pad = np.zeros(8000, np.float32)
            clean = np.concatenate([pad, resample(tts.generate_speech_audio(text, speed=1.05), tts.sample_rate, 16000), pad])
            fast = np.concatenate([pad, resample(tts.generate_speech_audio(text, speed=1.35), tts.sample_rate, 16000), pad])
            p = float(np.mean(clean[np.abs(clean) > 1e-4] ** 2))
            noise = rng.normal(size=len(clean)).astype(np.float32) * np.sqrt(p / 10)  # 10 dB
            quiet = clean * (0.04 / max(1e-6, float(np.abs(clean).max())))  # peak 0.04: the user's quiet "yes"
            for kind, a in (("clean", clean), ("fast", fast), ("noise10", clean + noise), ("quiet", quiet)):
                path = WORK / "english" / f"{voice}-{i:02d}-{kind}.wav"
                path.parent.mkdir(parents=True, exist_ok=True)
                sf.write(path, a.astype(np.float32), 16000)
                items.append({"path": str(path), "text": text, "kind": kind})
    return items


def from_dir(folder: str) -> list[dict]:
    items = []
    for path in sorted(Path(folder).glob("*.wav")):
        said = re.sub(r"[-_ ]*\d+$", "", path.stem).replace("_", " ")
        items.append({"path": str(path), "text": said, "kind": "yours"})
    return items


def engines() -> dict:
    from ai_linux.engine.asr import get_transcriber
    return {"tdt-any": get_transcriber("parakeet-tdt", "cpu", "any"), "tdt-en": get_transcriber("parakeet-tdt", "cpu", "en"),
            "ctc": get_transcriber("parakeet-ctc")}


def main() -> None:
    from ai_linux.wake import strip_wake
    mode = sys.argv[1] if len(sys.argv) > 1 else "synth"
    items = from_dir(sys.argv[2]) if mode == "dir" else make()
    out = {}
    for name, asr in engines().items():
        rows, t0 = [], time.time()
        for it in items:
            audio, sr = sf.read(it["path"], dtype="float32", always_2d=True)
            audio = audio.mean(axis=1)
            audio = resample(audio, sr, 16000) if sr != 16000 else audio
            heard = (asr.transcribe(audio) or "").strip()
            ref = words(it["text"])
            named = "phoenix" in ref
            rows.append({**it, "heard": heard, "foreign": foreign(heard), "errors": errors(ref, words(heard)),
                         "words": len(ref), "named": named, "woke": named and strip_wake(heard, "phoenix") is not None})
        out[name] = rows
        kinds = sorted({r["kind"] for r in rows})
        print(f"\n{name}: {time.time() - t0:.0f} s for {len(rows)} clips")
        for kind in kinds:
            rs = [r for r in rows if r["kind"] == kind]
            named = [r for r in rs if r["named"]]
            wer = 100 * sum(r["errors"] for r in rs) / max(1, sum(r["words"] for r in rs))
            print(f"  {kind:8} word errors {wer:5.1f} %   other alphabets {sum(r['foreign'] for r in rs):3}   "
                  f"name heard {sum(r['woke'] for r in named)}/{len(named)}")
    if mode == "dir":
        print()
        for i, it in enumerate(items):
            print(Path(it["path"]).name)
            for name in out:
                print(f"    {name:8} {out[name][i]['heard']!r}")
    else:
        bad = [(r["kind"], r["text"], out["tdt-any"][i]["heard"], r["heard"]) for i, r in enumerate(out["tdt-en"])
               if r["errors"] > out["tdt-any"][i]["errors"]]
        print(f"\ntdt-en worse than tdt-any on {len(bad)} clips:")
        for row in bad[:20]:
            print("  ", row)
    res = WORK / f"english_{mode}.json"
    res.write_text(json.dumps(out, indent=1))
    print("\nsaved", res)


if __name__ == "__main__":
    main()
