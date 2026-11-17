"""Short spoken answers to a question: yes, no, or neither. Confirmations and the tools' own questions share them."""

from __future__ import annotations

import re

YES = frozenset({"yes", "yeah", "yep", "yup", "sure", "ok", "okay", "alright", "proceed", "confirm", "allow",
                 "go ahead", "do it", "go for it", "yes please", "of course", "please do"})
NO = frozenset({"no", "nope", "nah", "cancel", "stop", "deny", "don't", "dont", "do not", "never mind", "not now",
                "no thanks", "leave it", "wait", "hold on"})
_GIVE_UP = NO | {"nevermind", "forget it", "forget about it", "don't bother", "no need", "skip it", "nothing", "none",
                 "not really", "no thank you", "it's fine", "its fine"}
_SOFT = re.compile(r"^(?:oh|um|uh|well|actually)\s+|\s+(?:please|thanks|thank you|then|anyway|for now)$")


def words(text: str) -> str:
    return " ".join(re.findall(r"[a-z']+", str(text or "").lower()))


def starts_no(text: str) -> bool:
    """A no to a confirmation, maybe with more after it ("no, don't")."""
    w = words(text)
    return w in NO or any(w.startswith(n + " ") for n in NO)


def starts_yes(text: str) -> bool:
    w = words(text)
    return w in YES or any(w.startswith(y + " ") for y in YES)


def says_no(text: str) -> bool:
    """A no, also after a soft start: "Okay, no" once counted as a yes (2026-11-08)."""
    w = words(text)
    if starts_no(w):
        return True
    head = next((y for y in sorted(YES, key=len, reverse=True) if w.startswith(y + " ")), None)
    return head is not None and starts_no(w[len(head):])


def says_yes(text: str) -> bool:
    return starts_yes(text) and not says_no(text)


def gives_up(text: str) -> bool:
    """The whole reply is a no ("nah, never mind", "not now"), so "Cancel my Netflix" is not."""
    w = words(text)
    while (cut := _SOFT.sub("", w)) != w:
        w = cut
    while w:
        head = next((n for n in sorted(_GIVE_UP, key=len, reverse=True) if w == n or w.startswith(n + " ")), None)
        if head is None:
            return False
        w = w[len(head):].strip()
    return True
