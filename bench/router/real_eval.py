"""The shipped Brain on your own requests, end to end, with every action faked: nothing runs on the desktop.

Cases: bench/data/real_requests.json (git-ignored, they are your words). A case's steps share one session.
Profiles: "yours" = the small model picks the command and the big model fills and chats (the user's settings since
2026-10-31); "big" = the big model does everything (the charger default). "polish" runs the dictation clean-up.
Run from the repo root with the engine venv and an Ollama server:
  python bench/router/real_eval.py qwen3.5:4b yours --url http://127.0.0.1:11436
Results: bench/results/real_<model>_<profile>.json (git-ignored too).
"""

import argparse
import dataclasses
import json
import re
import statistics
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from ai_linux.engine import brain as brain_mod  # noqa: E402
from ai_linux.engine import dictation  # noqa: E402
from ai_linux.engine import tools as T  # noqa: E402
from ai_linux.engine.tools import Env, Result  # noqa: E402
from ai_linux.knowledge import Knowledge  # noqa: E402
from ai_linux.schema import DEFAULTS  # noqa: E402

CASES = ROOT / "bench/data/real_requests.json"
MEMORY = {"remember", "forget"}
# A reply that says it acted, from a turn where nothing ran ("I will rename the project", "I am calling ...").
CLAIM = re.compile(r"(?i)\b(?:i've|i have|i'll|i will|i'm|i am)\s+(?:now\s+|going to\s+|just\s+)?(?:add|added|adding|"
                   r"create|created|creating|set|setting|open|opened|opening|rename|renamed|renaming|call|called|"
                   r"calling|start|started|starting|turn|turned|turning|change|changed|changing|delete|deleted|"
                   r"sent|sending|play|played|playing)\b")

FAKE = {  # what a faked action reports: (say, output for the big model to summarise or "")
    "system_status": ("Battery 80 percent, not charging.", ""),
    "list_folder": ("Downloads has 3 folders: Invoices, Photos and Projects.", ""),
    "installed_apps": ("You have 64 apps.", ""),
    "describe_screen": ("A file manager showing your Downloads folder.", ""),
    "clipboard": ("Your clipboard says: The optimized pipeline runs faster.", ""),
    "run_command": ("", "Desktop\nDocuments\nDownloads\nMusic\nPictures\n"),
}
REAL = {"set_timer", "todoist", "get_time"}  # run for real against fakes: their questions and answers matter


class FakeTimers:
    def __init__(self):
        self.items = []

    def add(self, seconds, message=""):
        it = {"id": str(len(self.items)), "due": time.time() + seconds, "message": message, "seconds": seconds}
        self.items.append(it)
        return it

    def pending(self):
        return list(self.items)

    def cancel(self, ids=None):
        n = len(self.items) if ids is None else len(ids)
        self.items = [] if ids is None else [i for i in self.items if i["id"] not in ids]
        return n


def fake_run(name):
    def run(args, env):
        say, output = FAKE.get(name, ("Done.", ""))
        return Result(True, say or "Done.", output, summarise=bool(output))
    return run


def arg_ok(args: dict, spec: dict) -> bool:
    for key, want in spec.items():
        if key.endswith("!~"):
            if str(want).lower() in str(args.get(key[:-2], "")).lower():
                return False
        elif key.endswith("~"):
            if str(want).lower() not in str(args.get(key[:-1], "")).lower():
                return False
        elif args.get(key, "" if want == "" else None) != want:
            return False
    return True


def make_brain(model: str, profile: str, url: str, tmp: Path):
    settings = {**DEFAULTS, "ollama_url": url, "big_model": model, "ollama_keep_alive": "3m",
                "small_model": "jiwo-0.8b" if profile == "yours" else "none", "user_name": "Digvijaysing",
                "big_cue": False}
    asked = []
    want_now = {"tools": set()}

    def confirm(req):  # the "Did you mean ...?" question: a user says yes only to what they meant
        asked.append(req.tool_name)
        return req.tool_name in want_now["tools"]
    env = Env(SimpleNamespace(gate=SimpleNamespace(check=lambda g, a: SimpleNamespace(allowed=True, reason=""))),
              confirm=confirm, set_voice=lambda v: True, sleep=lambda: None, cue=lambda k: None,
              knowledge=Knowledge(tmp / "knowledge.json"), setting=settings.get, timers=FakeTimers(),
              secret={"todoist": "fake"}.get)
    b = brain_mod.Brain(settings.get, env, speak=lambda t: None)
    env.vision = lambda q: FAKE["describe_screen"][0]
    env.compose = lambda r: "Okay."
    return b, env, asked, want_now


def fake_todoist() -> list[str]:
    """Fake Todoist with fixed tasks; returns the closed ids. A real API call fails."""
    closed = []

    def offline(*a, **kw):
        raise RuntimeError("the eval never calls the real Todoist")
    T.todoist._call = offline
    T.todoist.quick_add = lambda token, text, base=None: {"id": "t9", "content": text}
    T.todoist.tasks = lambda token, query, limit=50, base=None: [
        {"id": f"t{i}", "content": c} for i, c in enumerate(("Buy milk", "Call mom", "Renew passport"), 1)]
    T.todoist.close = lambda token, task_id, base=None: closed.append(task_id)
    return closed


def run_cases(model: str, profile: str, url: str, only: list[str]) -> list[dict]:
    data = json.loads(CASES.read_text())
    fake_todoist()
    brain_mod.TOOLS = tuple(t if t.name in REAL else dataclasses.replace(t, run=fake_run(t.name)) for t in T.TOOLS)
    rejected = []
    real_grounded = getattr(brain_mod, "grounded", None)  # older code has no check: then nothing is blocked

    def spy(fact, heard, ignore=()):
        ok = real_grounded(fact, heard, ignore)
        if not ok:
            rejected.append(fact)
        return ok
    if real_grounded is not None:
        brain_mod.grounded = spy
    rows = []
    with tempfile.TemporaryDirectory() as tmp:
        b, env, asked, want_now = make_brain(model, profile, url, Path(tmp))
        b.warm()
        for case in data["cases"]:
            if only and case["id"] not in only:
                continue
            b.new_session()
            env.knowledge = Knowledge(Path(tmp) / f"{case['id']}.json")
            for text, kept in case.get("facts", []):
                env.knowledge.add(text, kept=kept, source="learned" if not kept else "you")
            for i, step in enumerate(case["steps"]):
                want = set(step["want"])
                want_now["tools"] = want
                asked.clear()
                rejected.clear()
                t0 = time.monotonic()
                turn = b.handle(step["text"], "voice", threading.Event())
                dt = time.monotonic() - t0
                acts = [t for t in turn["tools"] if t["name"] not in MEMORY]
                names = [t["name"] for t in acts]
                saved = [t["args"].get("fact") for t in turn["tools"] if t["name"] == "remember"]
                forgot = [t for t in turn["tools"] if t["name"] == "forget" and t["exit_code"] == 0]
                reply = turn["reply"]
                low = reply.lower()
                tool_ok = (not names and "none" in want) or (bool(names) and all(n in want for n in names))
                args = acts[0]["args"] if acts else {}
                problems = []
                if not tool_ok:
                    problems.append("wrong action" if names else "no action")
                if names and step.get("args") and not arg_ok(args, step["args"]):
                    problems.append("wrong args")
                if not names and CLAIM.search(reply):
                    problems.append("claims an action")
                if step.get("saves") is False and saved:
                    problems.append("saved a fact")
                if step.get("forgets") and not forgot:
                    problems.append("didn't forget")
                if any(w in low for w in step.get("reply_not", [])):
                    problems.append("bad words in reply")
                if step.get("reply_any") and not any(w in low for w in step["reply_any"]):
                    problems.append("reply misses the point")
                if len(reply.split()) < step.get("min_words", 0):
                    problems.append("reply too short")
                rows.append({"case": case["id"], "step": i, "text": step["text"], "route": turn["route"],
                             "router": turn["model"], "conf": turn["confidence"], "tools": names, "args": args,
                             "asked": list(asked), "saved": saved, "unsaid_facts": list(rejected), "reply": reply,
                             "s": round(dt, 2), "ok": not problems, "problems": problems})
    return rows


def run_polish(model: str, url: str) -> list[dict]:
    data = json.loads(CASES.read_text())
    with tempfile.TemporaryDirectory() as tmp:
        b, *_ = make_brain(model, "big", url, Path(tmp))
        b.warm()
        rows = []
        for case in data["dictation"]:
            said = dictation.clean(case["text"])
            t0 = time.monotonic()
            raw = b.polish(said)
            dt = time.monotonic() - t0
            used = dictation.pick(said, raw)
            low = used.lower()
            problems = [f"lost {w!r}" for w in case["keep"] if w.lower() not in low]
            problems += [f"kept {w!r}" for w in case["drop"] if w.lower() in f" {low} "]
            if used == said and raw.strip() != said:
                problems.append("rewrite rejected, text typed as said")
            rows.append({"case": case["id"], "said": said, "model": raw, "typed": used, "s": round(dt, 2),
                         "ok": not problems, "problems": problems})
    return rows


def report(rows: list[dict], label: str) -> None:
    model_rows = [r for r in rows if r.get("route", "big") != "rule"]
    ok = sum(r["ok"] for r in model_rows)
    print(f"\n{label}: {ok}/{len(model_rows)} steps right ({len(rows) - len(model_rows)} answered by rules)")
    kinds = {}
    for r in model_rows:
        for p in r["problems"]:
            kinds[p] = kinds.get(p, 0) + 1
    if kinds:
        print("  problems: " + ", ".join(f"{k} {v}" for k, v in sorted(kinds.items(), key=lambda kv: -kv[1])))
    secs = sorted(r["s"] for r in model_rows)
    if secs:
        print(f"  time per step: median {statistics.median(secs):.2f} s, slowest {secs[-1]:.2f} s")
    asked = sum(bool(r.get("asked")) for r in model_rows)
    if asked:
        print(f"  asked \"Did you mean ...?\" first: {asked} times")
    tried = sum(len(r.get("unsaid_facts", [])) for r in rows)
    if tried:
        print(f"  facts the model tried to save that weren't said (blocked): {tried}")
    for r in model_rows:
        if not r["ok"]:
            what = r.get("tools", r.get("typed"))
            print(f"  - {r['case']}: {', '.join(r['problems'])} | {what} {r.get('args', '')} | "
                  f"{(r.get('reply') or r.get('model') or '')[:140]!r}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("profile", choices=("yours", "big", "polish"))
    ap.add_argument("--url", default="http://127.0.0.1:11436")
    ap.add_argument("--only", nargs="*", default=[])
    a = ap.parse_args()
    rows = run_polish(a.model, a.url) if a.profile == "polish" else run_cases(a.model, a.profile, a.url, a.only)
    report(rows, f"{a.model} {a.profile}")
    if not a.only:
        out = ROOT / "bench/results" / f"real_{a.model.replace(':', '_')}_{a.profile}.json"
        out.write_text(json.dumps(rows, indent=1))


if __name__ == "__main__":
    main()
