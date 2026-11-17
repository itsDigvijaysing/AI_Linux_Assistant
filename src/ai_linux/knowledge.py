"""What Phoenix knows about you: facts you keep for good, and facts it learned that fade unless you pin them.

One JSON file shared by the app (Knowledge dialog) and the engine (the big model's remember/forget tools and its
instructions). No GTK and no numpy, so both Pythons import it. Limits keep the instructions short for a 4B model.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import re
import tempfile
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

from ai_linux.paths import DATA_DIR

KNOWLEDGE_FILE = DATA_DIR / "knowledge.json"
KEPT_MAX = 20  # facts you keep
LEARNED_MAX = 30  # facts it learned; the oldest goes when a new one comes
LEARNED_DAYS = 14
FACT_CHARS = 200
PROMPT_CHARS = 2400  # about 600 tokens in the big model's instructions
_DAY = 86400.0


@dataclass
class Fact:
    id: str
    text: str
    kept: bool  # True: stays until you delete it; False: learned, fades after LEARNED_DAYS
    source: str  # you | learned
    created: float
    updated: float

    def days_left(self, now: float | None = None) -> int | None:
        if self.kept:
            return None
        now = time.time() if now is None else now
        return max(0, int((self.updated + LEARNED_DAYS * _DAY - now) // _DAY))

    def expired(self, now: float) -> bool:
        return not self.kept and now >= self.updated + LEARNED_DAYS * _DAY


def clean(text: str) -> str:
    """One line, no surrounding quotes or list marks, at most FACT_CHARS."""
    text = " ".join(str(text or "").split()).strip(" \"'-*•")
    return text[:FACT_CHARS].rstrip()


# British and American spellings of one word compare equal: "favourite colour" was saved once and forgotten in
# the other spelling, so the fact stayed (2026-11-08). Speech recognition writes either.
_OUR = re.compile(r"^(col|fav|flav|hon|hum|lab|neighb|behavi|rum|harb|arm|vap|od|sav|endeav|glam|vig)our")
_ISE = re.compile(r"^(organ|real|recogn|apolog|special|memor|priorit|summar|custom|emphas|critic|final|minim|maxim|"
                  r"optim|util|visual|categor|author|character|synchron|standard|normal)is(e|ed|es|ing|ation|ations)$")
_SPELL = {"centre": "center", "centres": "centers", "theatre": "theater", "metre": "meter", "litre": "liter",
          "grey": "gray", "programme": "program", "programmes": "programs", "travelling": "traveling",
          "travelled": "traveled", "cancelled": "canceled", "cancelling": "canceling", "jewellery": "jewelry",
          "tyre": "tire", "tyres": "tires", "cheque": "check", "licence": "license", "defence": "defense",
          "practise": "practice", "aluminium": "aluminum", "mum": "mom", "analyse": "analyze", "catalogue": "catalog",
          "dialogue": "dialog", "favourite": "favorite", "favourites": "favorites", "doughnut": "donut",
          "pyjamas": "pajamas", "moustache": "mustache", "whisky": "whiskey", "fibre": "fiber", "enrol": "enroll"}


def _spell(word: str) -> str:
    if word in _SPELL:
        return _SPELL[word]
    return _ISE.sub(r"\1iz\2", _OUR.sub(r"\1or", word))


def _key(text: str) -> str:
    return " ".join(_spell(w) for w in re.findall(r"[a-z0-9']+", text.lower()))


# Words every fact shares (facts are written "They ... their ..."): matching on them deleted the wrong fact.
_COMMON = {"they", "them", "their", "theirs", "themselves", "they're", "they've", "they'd", "they'll", "i", "me", "my",
           "mine", "is", "are", "was", "were", "be", "been", "am", "has", "have", "had", "do", "does", "did", "the",
           "a", "an", "to", "of", "and", "or", "in", "on", "at", "for", "with", "that", "this", "it", "its", "about",
           "forget", "remember", "please", "you", "can", "user", "user's", "users", "person", "person's", "i'm", "i've",
           "i'd", "i'll"}
_NOT = re.compile(r"not|never|no|none|nothing|nobody|neither|nor|without|cannot|.+n't")
_FRAME = {"name", "named", "called", "also", "really", "very"}  # words the model adds when rewording


def _content(text: str) -> set[str]:
    return set(_key(text).split()) - _COMMON


def _overlap(a: str, b: str) -> float:
    wa, wb = _content(a), _content(b)
    return len(wa & wb) / max(1, min(len(wa), len(wb))) if wa and wb else 0.0


def _fit(request: str, fact: str) -> tuple[float, float, bool]:
    """How well a forget request fits a fact: word overlap, then how much of the request it covers, then whole."""
    wa, wb = _content(request), _content(fact)
    return _overlap(request, fact), len(wa & wb) / max(1, len(wa)), bool(wb) and wb <= wa


def _same(a: str, b: str, names: set[str] = frozenset()) -> bool:
    """The same fact reworded: most words of both match, not counting the user's name or "not"."""
    wa, wb = ({w for w in _content(t) - names if not _NOT.fullmatch(w)} for t in (a, b))
    if not wa or not wb:
        return _key(a) == _key(b)
    return len(wa & wb) / max(len(wa), len(wb)) >= 0.8


def _turned(words: list[str]) -> bool:
    return any(_NOT.fullmatch(w) for w in words)


def _clauses(text: str):
    for part in re.split(r"[,.;:!?]|\bbut\b", text.lower()):
        words = _key(part).split()
        if words[:1] in (["no"], ["nope"], ["nah"]):  # "No I live in Pune": a reply, not a "not"
            words = words[1:]
        if words:
            yield words


def _same_word(a: str, b: str) -> bool:
    return a == b or (len(a) >= 4 and len(b) >= 4 and a[:4] == b[:4])  # live/lives


def grounded(fact: str, heard: str, ignore=()) -> bool:
    """The fact's words were said (all of 1-2 words, two thirds of more), with the same "not"."""
    skip = _COMMON | _FRAME | {t for name in ignore for t in _key(str(name)).split()}
    words = {w for w in _key(fact).split() if w not in skip and not _NOT.fullmatch(w)}
    found, turned = set(), False
    for clause in _clauses(heard):
        got = {w for w in words if any(_same_word(w, h) for h in clause if h not in _COMMON)}
        if got:
            found |= got
            turned = turned or _turned(clause)
    need = len(words) if len(words) <= 2 else -(-2 * len(words) // 3)
    return bool(words) and len(found) >= need and turned == _turned(_key(fact).split())


class Knowledge:
    """Reads the file again whenever it changed on disk, so both processes see each other's edits."""

    def __init__(self, path: Path | str = KNOWLEDGE_FILE, on_change=None, names=None):
        self.path = Path(path)
        self.on_change = on_change
        self.names = names  # the user's name, ignored when comparing
        self._facts: list[Fact] = []
        self._stamp: tuple | None = None

    # reading

    def _read(self) -> None:
        try:
            st = self.path.stat()
        except FileNotFoundError:
            self._facts, self._stamp = [], None
            return
        stamp = (st.st_mtime_ns, st.st_size)
        if stamp == self._stamp:
            return
        try:
            raw = json.loads(self.path.read_text())
            facts = [Fact(**{k: f[k] for k in Fact.__dataclass_fields__}) for f in raw.get("facts", [])]
        except (OSError, ValueError, KeyError, TypeError):
            facts = []  # a broken file reads as empty; the next save replaces it
        self._facts, self._stamp = facts, stamp

    def facts(self, now: float | None = None) -> list[Fact]:
        """Kept facts first, then learned ones newest first; faded ones are left out."""
        now = time.time() if now is None else now
        self._read()
        live = [f for f in self._facts if not f.expired(now)]
        return sorted(live, key=lambda f: (not f.kept, -f.updated if not f.kept else f.created))

    def kept(self, now: float | None = None) -> list[Fact]:
        return [f for f in self.facts(now) if f.kept]

    def learned(self, now: float | None = None) -> list[Fact]:
        return [f for f in self.facts(now) if not f.kept]

    def prompt(self, now: float | None = None) -> str:
        """The facts for the big model's instructions, kept ones first, cut at PROMPT_CHARS."""
        facts = self.facts(now)
        out, used = [], 0
        for title, group in (("Facts they keep", [f for f in facts if f.kept]),
                             ("Learned in recent conversations, may be out of date", [f for f in facts if not f.kept])):
            lines = []
            for f in group:
                if used + len(f.text) + 2 > PROMPT_CHARS:
                    break
                lines.append(f.text.rstrip(".") + ".")
                used += len(f.text) + 2
            if lines:
                out.append(f"{title}: " + " ".join(lines))
        return " ".join(out)

    # changes (read, change, write under a lock: the app and the engine both write)

    @contextlib.contextmanager
    def _edit(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path.with_suffix(".lock"), "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self._stamp = None
            self._read()
            now = time.time()
            self._facts = [f for f in self._facts if not f.expired(now)]
            yield now
            self._write()
        if self.on_change is not None:
            self.on_change()

    def _write(self) -> None:
        data = json.dumps({"version": 1, "facts": [asdict(f) for f in self._facts]}, indent=1)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".knowledge-")
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w") as fh:
                fh.write(data)
            os.replace(tmp, self.path)
        except BaseException:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            raise
        st = self.path.stat()
        self._stamp = (st.st_mtime_ns, st.st_size)

    def add(self, text: str, kept: bool = False, source: str = "you") -> tuple[Fact | None, str]:
        """Returns (fact, "") or (None, why). A fact already known is refreshed instead of repeated."""
        text = clean(text)
        if len(_key(text)) < 3:
            return None, "That is too short to remember."
        with self._edit() as now:
            names = self._name_words()
            same = next((f for f in self._facts if _key(f.text) == _key(text) or _same(f.text, text, names)), None)
            if same is not None:  # the same fact, or one saying more about it: keep the fuller wording
                flipped = _turned(_key(text).split()) != _turned(_key(same.text).split())  # "now they eat meat"
                if flipped or len(_content(text)) > len(_content(same.text)):
                    same.text = text
                same.updated = now
                same.kept = same.kept or kept
                return same, ""
            if kept and sum(f.kept for f in self._facts) >= KEPT_MAX:
                return None, f"You already keep {KEPT_MAX} facts. Delete one first."
            fact = Fact(uuid.uuid4().hex[:12], text, kept, source, now, now)
            self._facts.append(fact)
            learned = sorted((f for f in self._facts if not f.kept), key=lambda f: f.updated)
            for old in learned[:max(0, len(learned) - LEARNED_MAX)]:
                self._facts.remove(old)
            return fact, ""

    def update(self, fact_id: str, text: str | None = None, kept: bool | None = None) -> str:
        """"" when done, else why not."""
        with self._edit() as now:
            fact = next((f for f in self._facts if f.id == fact_id), None)
            if fact is None:
                return "That fact is gone."
            if kept and not fact.kept and sum(f.kept for f in self._facts) >= KEPT_MAX:
                return f"You already keep {KEPT_MAX} facts. Delete one first."
            if text is not None and len(_key(clean(text))) >= 3:
                fact.text = clean(text)
            if kept is not None:
                fact.kept = kept
            fact.updated = now
            return ""

    def delete(self, fact_id: str) -> None:
        with self._edit():
            self._facts = [f for f in self._facts if f.id != fact_id]

    def clear_learned(self) -> None:
        with self._edit():
            self._facts = [f for f in self._facts if f.kept]

    def _name_words(self) -> set[str]:
        try:
            return set(_key(str(self.names() or "")).split()) if self.names is not None else set()
        except Exception:
            return set()

    def forget(self, text: str) -> list[str]:
        """Delete the fact that best matches ``text``; returns what went. A tie goes only if it is one fact twice."""
        with self._edit():
            scored = [(_fit(text, f.text), f) for f in self._facts]
            top = max((score for score, _ in scored), default=(0.0, 0.0, False))
            best = [f for score, f in scored if score == top]
            names = self._name_words()
            if top[0] < 0.6 or any(not _same(a.text, b.text, names) for a in best for b in best):
                return []
            gone = {f.id for f in best}
            self._facts = [f for f in self._facts if f.id not in gone]
            return [f.text for f in best]


def migrate_about_me(settings, store: Knowledge) -> None:
    """The old "About you" text becomes facts you keep; your name stays a setting. What doesn't fit (the kept
    facts are full) stays in the old text, so nothing is lost."""
    about = str(settings.get("about_me") or "").strip()
    if not about:
        return
    left = []
    for part in re.split(r"(?<=[.!?])\s+|\n+", about):
        if part.strip():
            fact, why = store.add(part, kept=True)  # a fact already known is refreshed, not repeated
            if fact is None and "too short" not in why:
                left.append(part.strip())
    if left:
        settings.set("about_me", " ".join(left))
    else:
        settings.reset("about_me")
