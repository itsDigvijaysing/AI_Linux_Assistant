"""A chat reply that says something was done on the computer when no tool did it.

Chat gets no action tools, yet the model said "Opening text editor." and "Adding renew passport to your Todoist
tasks." (2026-11-08); the prompt alone didn't stop it. The idea and the shape of the patterns follow OpenWhispr's
actionClaims.ts (MIT, LICENSES/OpenWhispr.txt): narrow, first-person, and silent when unsure.
"""

from __future__ import annotations

import re

_DID = ("opened|launched|started|closed|added|created|set|saved|sent|deleted|removed|scheduled|turned|switched|"
        "played|paused|locked|muted|unmuted|searched|ran|taken|took|updated|changed|moved|copied|installed|noted")
_DOING = ("opening|launching|starting|closing|adding|creating|setting|saving|sending|deleting|removing|scheduling|"
          "turning|switching|playing|pausing|locking|muting|searching|running|taking|updating|changing|moving|"
          "copying|installing")
_WILL = ("open|launch|start|close|add|create|set|save|send|delete|remove|schedule|turn|switch|play|pause|lock|mute|"
         "search|run|take|update|change|move|copy|install|remind")
_ADV = r"(?:(?:just|already|now|also|successfully|quickly)\s+)*"
# "Okay, Dee." or "Sure!" before the claim
_OK = (r"(?:(?:okay|ok|sure|alright|all right|got it|right|certainly|of course|no problem|done|yes)\b[,.!]?\s+)*"
       r"(?:[A-Z][a-z]+[,.!]\s+)?")
_CLAIMS = (
    re.compile(rf"(?i)^\W*{_OK}i(?:['’]ve| have)?\s+(?:(?:went|gone) ahead and\s+)?{_ADV}(?:{_DID})\b"),
    re.compile(rf"(?i)^\W*{_OK}i(?:['’]ll| will|['’]m going to| am going to)\s+{_ADV}(?:{_WILL})\b"),
    re.compile(rf"(?i)^\W*{_OK}(?:i['’]m |i am )?{_ADV}(?:{_DOING})\b"),
    re.compile(r"(?i)^\W*(?:done|all set|all done)[.!]"),
    re.compile(rf"(?i)^\W*{_OK}{_ADV}(?:{_DID.replace('|set|', '|')})\s+(?:the|your|it|that|this|a|an)\b"),  # "Closed the text editor."
    re.compile(rf"(?i)^\W*{_OK}(?:it|that|your [\w ]{{1,30}}?)(?:['’]s| is| has been| was)\s+{_ADV}(?:now\s+)?(?:{_DID}|open|on|off)\b"),
)
_NOT_A_CLAIM = re.compile(r"(?i)^\W*(?:if|once|when|after|until|unless|to)\b|\?\s*$")
_CREATIVE = re.compile(r"(?i)\b(?:story|poem|joke|song|essay|imagine|pretend|role ?play|write|translate|explain|"
                       r"what does|what do|meaning)\b")
_STATES = re.compile(r"(?i)\b(?:is|are|was|were|helps?|makes?|can|could|will|would|means|takes|requires|needs)\b")
SORRY = "I can't do that one. If I misheard you, say it in other words."


def unbacked(sentence: str, request: str = "") -> bool:
    """The sentence reports an action on the computer in the assistant's own voice."""
    s = " ".join(str(sentence or "").split())
    if not s or len(s) > 300 or _NOT_A_CLAIM.search(s) or _CREATIVE.search(request or ""):
        return False
    if _CLAIMS[2].search(s) and not re.match(r"(?i)^\W*(?:\w+[,.!]\s+)*i\b", s) and (_STATES.search(s) or len(s.split()) > 12):
        return False  # "Setting goals helps you focus": a gerund as the subject, not a report
    return any(p.search(s) for p in _CLAIMS)
