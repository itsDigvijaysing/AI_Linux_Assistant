"""Commands said in a plain, fixed way, matched by rules before any model.

Home Assistant and OpenWhispr both match fixed sentences first and keep the model for the rest. Here the small
router scored the user's own plain commands 0.49 to 0.84 against its 0.85 bar ("Open text editor" 0.49,
2026-11-08), which either woke the big model or asked "Did you mean?". A sentence that starts with a command verb
and whose details the tool's own parser can read needs neither. Anything else returns None and goes to the router.
The rules never authorise anything: every action still passes the gate, the denylist and confirmation.
"""

from __future__ import annotations

import re

from ai_linux.engine import apps as appdb
from ai_linux.engine import tools as T

_LEAD = re.compile(r"(?i)^(?:(?:hey|hi|okay|ok|so|um+|uh+|and|now|then|please|kindly|just)\b[, ]*)*"
                   r"(?:(?:can|could|would|will) you\b[, ]*)?(?:(?:please|kindly|just|go ahead and|quickly)\b[, ]*)*")
_TAIL = re.compile(r"(?i)(?:[, ]+(?:please|for me|now|right now|thanks|thank you|quickly|again))*[\s.!?]*$")
_NEG = re.compile(r"(?i)\b(?:don'?t|do not|never|not|no need|shouldn'?t|can'?t|cannot|won'?t|instead of)\b")
_DND = re.compile(r"(?i)\b(?:do not disturb|dnd)\b")
_PRONOUN = re.compile(r"(?i)^(?:it|this|that|this one|that one)(?: (?:app|window|one))?$")
_FOLDER_WORDS = {"photos": "pictures", "photo": "pictures", "images": "pictures", "movies": "videos", "songs": "music"}
_FOLDER = re.compile(r"(?i)^(?:the |my )?(?:(?:home|downloads?|documents?|pictures?|photos?|images|desktop|music|"
                     r"songs|videos?|movies)(?: (?:folder|directory))?|files|file manager|folders?|nautilus)$")
_RUN = (re.compile(r"(?i)^(?:run|execute) (?:the |this |a )?(?:shell |terminal )?command[:,]? (.+)$"),
        re.compile(r"(?i)^(?:run|execute|type) (.+?) (?:in|on) (?:the |a |my )?(?:terminal|shell|command line)$"))
_SWITCH = re.compile(r"(?i)^(?:switch|go|go back|jump|change|move)(?: over| back)? to (?:the |my )?(.+?)"
                     r"(?: (?:app|window))?$")
_CLOSE = re.compile(r"(?i)^(?:close|quit|exit|kill)(?: down| out of)? (?:the |my )?(.+?)(?: (?:app|window))?$")
# "close" and "open" are often heard as "closed" and "opened"; "run Chrome" means open it (2026-11-13)
_PAST = ((re.compile(r"(?i)^closed\b"), "close"), (re.compile(r"(?i)^opened\b"), "open"))
# "summarise what I just copied": the big model routed it to chat, which can't see the clipboard (2026-11-28)
_CLIP_REF = re.compile(r"(?i)\b(?:i(?:'ve| have| had)?\s+(?:just\s+|recently\s+)?copied|did\s+i\s+(?:just\s+)?copy|"
                       r"(?:the|my)\s+clipboard|"
                       r"copied\s+(?:text|content|stuff|things?|part|bit))\b")
_CLIP_ASK = re.compile(r"(?i)\b(?:summar\w*|read|tell|what|explain\w*|check|show|look|gist|brief\w*|short|say|says)\b")
_RUN_APP = re.compile(r"(?i)^run (?:the |my |a )?(.+)$")
_NO_COMMAND = re.compile(r"(?i)^(?:the |this |a )?(?:shell |terminal )?command$")
_OPEN_VERB = re.compile(r"(?i)^(?:open|launch|start|bring up|fire up)\b")
# "open YouTube and on YouTube play the hello music": too long for quick.py's rule, and the router asked (0.63)
_YOUTUBE = re.compile(r"(?i)^(?:open|go to|launch|start) youtube\b.*?\b(play|put on|search for|search|find)\s+(.+?)"
                      r"(?:\s+(?:on|in|from)\s+youtube)?$")
_TERMINAL = re.compile(r"(?i)^(?:open|launch|start|bring up)(?: up)? (?:a |the |my )?(?:new )?(?:terminal|console|"
                       r"command line)(?: window)?$")
_SETTINGS = re.compile(r"(?i)^(?:open|launch|show|go to|bring up)(?: up)? (?:the |my )?(?:system )?"
                       r"(?:[\w -]+ )?settings$")
_LOCK = re.compile(r"(?i)^lock (?:the |my |this )?(?:screen|computer|laptop|pc|session|system)$")
_SHOT = re.compile(r"(?i)^(?:take|grab|capture|get)(?: me)? (?:a |the )?(?:screenshot|screen shot|screen capture)"
                   r"(?: of (?:the |my )?(?:whole |entire |full )?screen)?$")
_TIME = re.compile(r"(?i)^(?:what(?:'s| is) the (?:time|date|day)|what time is it|tell me the (?:time|date)|"
                   r"what(?:'s| is) today'?s date|what day is it|what(?:'s| is) the (?:current )?time)"
                   r"(?: (?:right now|now|today|currently))*$")
_STATUS_ASK = re.compile(r"(?i)^(?:how much|how(?:'s| is)|what(?:'s| is)|check|show|tell me|do i have|am i|is|are)\b")
_STATUS_ABOUT = re.compile(r"(?i)\b(?:my|the|this|left|free|usage|level|status|percent|percentage|load|space|"
                           r"connected|online|remaining)\b")
_TIMER = re.compile(rf"(?i)\b(?:{T._TIMER_WORDS}|remind me|wake me)\b")
_MEDIA = re.compile(r"(?i)^(?:play|pause|resume|continue|stop|skip|next|previous|go back)(?: (?:the|this|that|a|to the))?"
                    r"(?: (?:next|previous|last))?(?: (?:music|song|track|video|one|it|playback|playing))?$")
_SEARCH = re.compile(r"(?i)^(?:search|google|look up|look for)\b")
_VOICE = re.compile(r"(?i)^(?:change|switch|swap|use|set|try|give me|speak|talk)\b.*\bvoice\b")
_VOLUME = re.compile(r"(?i)\b(?:volume|louder|quieter|unmute|mute)\b")
_BRIGHT = re.compile(r"(?i)\b(?:brightness|brighter|dimmer)\b|\bdim (?:the |my )?screen\b")
_MY_TASKS = re.compile(r"(?i)\b(?:my|todoist|to[- ]?do|list|today|tomorrow|overdue|week)\b")
_QUESTION = re.compile(r"(?i)^(?:what|what's|whats|why|how|is|are|was|does|do|did|who|which|when|where|should)\b")
_SCREEN = re.compile(r"(?i)^(?:what(?:'s| is) on (?:my|the) screen|(?:look at|see|read|describe|explain|check)(?: out)? "
                     r"(?:my|the|this) screen\b.*|what does (?:this|that|the) (?:error|message|page|screen|window) "
                     r"(?:mean|say).*)$")
_WRITE = re.compile(r"(?i)^(?:write|wrote|draft|compose)\b(?: (?:a|an|the|my|me|them|him|her))*"
                    r"(?: (?:quick|short|polite|nice|brief))? (?:reply|response|message|email|mail|answer|comment)\b")
_APPS_ALL = re.compile(r"(?i)^(?:what|which) (?:apps|applications|programs)(?: do i have| are installed| have i got)"
                       r"(?: installed| here| on (?:this|my) (?:computer|laptop|pc))?$|"
                       r"^(?:list|show)(?: me)?(?: all)? (?:my |the )?(?:installed )?(?:apps|applications|programs)$")
_APPS_FOR = (
    re.compile(r"(?i)^(?:which|what) (?:apps?|applications?|programs?|software)\b(?: (?:can|could|should|do|would|is|"
               r"are|to|for|i|we|you|use|have|there|installed|here|got|that|which))* (.+)$"),
    re.compile(r"(?i)^(?:do|did) (?:i|we|you) have (?:an? |any |some )?(?:apps?|applications?|programs?|software) "
               r"(?:for|to|that can|which can|that could) (.+)$"),
    re.compile(r"(?i)^(?:do|did) (?:i|we|you) have (?:an? |any |some )?(.+?) (?:apps?|applications?|programs?|"
               r"software)(?: installed| here)?$"),
    re.compile(r"(?i)^is there (?:an? |any |some )?(?:apps?|applications?|programs?|software) "
               r"(?:for|to|that can|which can) (.+)$"),
)


def core(text: str) -> str:
    """The sentence without "hey, can you please" in front and "please, now." behind."""
    t = " ".join(str(text or "").split())
    t = _LEAD.sub("", t, count=1)
    return _TAIL.sub("", t).strip()


def spoken_command(words: str) -> str:
    """A shell command as it was said: "L s" is ls; the first word is never capitalised."""
    cmd = re.sub(r"(?i)(?:^|\s+)(?:in|on) (?:the |a |my )?(?:terminal|shell|command line)$", "", words.strip(" .!?"))
    parts = cmd.split()
    if len(parts) > 1 and all(len(p) == 1 and p.isalpha() for p in parts):
        return "".join(parts).lower()
    if parts:
        parts[0] = parts[0].lower()
    return " ".join(parts)


def _folder(target: str) -> dict | None:
    if not _FOLDER.match(target):
        return None
    low = target.lower()
    for said, key in _FOLDER_WORDS.items():
        low = re.sub(rf"\b{said}\b", key, low)
    return T._p_files(low, None)  # type: ignore[arg-type]  the parser reads only the words


def _app(name: str, env: T.Env):
    return T._find_app(name, env) if name else None


def match(text: str, env: T.Env, names: set[str] | frozenset[str], last_app: str = "",
          prev: str = "") -> tuple[str, dict] | str | None:
    """(tool, args) for a plain command, a reply to say when it only lacks its object, or None.
    ``last_app`` is what "close it" means; ``prev`` is the request before, for "which app do I have for it"."""
    c = core(text)
    if c and len(c.split()) <= 24 and _clipboard(c):  # "I have copied some content, can you tell me..." is long
        return ("clipboard", _clipboard(c)) if "clipboard" in names else None
    if not c or len(c.split()) > 14:
        return None
    hit = _match(c, text, env, last_app)
    if isinstance(hit, tuple) and hit[0] not in names:
        return None  # switched off, or not connected: the router's menu decides
    if isinstance(hit, tuple) and hit[0] == "installed_apps" and _PRONOUN.match(str(hit[1].get("for") or "x")):
        if not appdb.task_words(prev):
            return None
        hit[1]["for"] = prev
    return hit


def _clipboard(c: str) -> dict | None:
    """Reading or summarising what the user copied; None for "copy X", "paste it" or "don't"."""
    if not (_CLIP_REF.search(c) and _CLIP_ASK.search(c)) or _NEG.search(c) or re.match(r"(?i)^(?:copy|paste)\b", c):
        return None
    return {"action": "read", "summary": True} if T._CLIP_SUMMARY.search(c) else {"action": "read"}


def _match(c: str, text: str, env: T.Env, last_app: str) -> tuple[str, dict] | str | None:
    if _DND.search(c) and not _QUESTION.match(c):
        args = T._p_dnd(_DND.sub("", c), env)
        return ("set_do_not_disturb", args) if args else None
    if _NEG.search(c):
        return None  # "don't open it", "not the music": a model reads what is meant
    for old, new in _PAST:
        c = old.sub(new, c)
    for i, pat in enumerate(_RUN):
        m = pat.match(c)
        if m and (not spoken_command(m.group(1)) or _NO_COMMAND.match(m.group(1))):
            return "Which command should I run?" if i == 0 or _NO_COMMAND.match(m.group(1)) else None
        if m:
            return "run_command", {"command": spoken_command(m.group(1))}
    m = _RUN_APP.match(c)
    if m and (_TERMINAL.match("open " + m.group(1)) or _app(m.group(1), env) is not None):
        c = "open " + m.group(1)
    if _TERMINAL.match(c):
        return "open_terminal", {}
    if _SETTINGS.match(c):
        return "open_settings", T._p_settings(c, env) or {"panel": ""}
    if _LOCK.match(c):
        return "lock_screen", {}
    if _SHOT.match(c):
        return "take_screenshot", {}
    if _TIME.match(c):
        return "get_time", {}
    if T._OPEN_TO_SEARCH.match(c):  # "open the browser and search for ...": the search is the request
        args = T._p_search(c, env)
        return ("search_web", args) if args else None
    m = _SWITCH.match(c)
    if m:
        app = _app(m.group(1), env)
        if app is not None:
            return "switch_to_app", {"app": app.id}
        if T._is_url(m.group(1)):
            return "open_app_or_link", {"target": m.group(1)}
        folder = _folder(m.group(1))
        return ("open_file_manager", folder) if folder is not None else None
    m = _CLOSE.match(c)
    if m:
        if _PRONOUN.match(m.group(1)):
            return ("close_app", {"app": last_app}) if last_app else "Which app should I close?"
        app = _app(m.group(1), env)
        return ("close_app", {"app": app.id}) if app is not None else None
    m = _YOUTUBE.match(c)
    if m and m.group(2).lower() not in ("it", "something", "a video", "music"):
        play = {"play": True} if m.group(1).lower() in ("play", "put on") else {}
        return "search_web", {"query": re.sub(r"(?i)^the\s+", "", m.group(2)), "site": "youtube", **play}
    if _OPEN_VERB.match(c):
        return _open(c, env)
    if "night light" in c.lower() and not _QUESTION.match(c):
        args = T._p_toggle(c, env)
        return ("toggle_night_light", args) if args else None
    if _VOLUME.search(c) and not _QUESTION.match(c):
        args = T._p_volume(c, env)
        return ("set_volume", args) if args else None
    if _BRIGHT.search(c) and not _QUESTION.match(c):
        args = T._p_level(c)
        return ("set_screen_brightness", args) if args else None
    args = T._p_todoist(c, env)
    if args and (args.get("action") != "list" or _MY_TASKS.search(c)):  # "what is a task" is a question
        return "todoist", args
    if _TIMER.search(c) and (T._SET_START.search(c) or T._CANCEL_RE.search(c) or T._LIST_TIMERS.search(c)):
        args = T._p_timer(c, env)
        return ("set_timer", args) if args else None
    if _MEDIA.match(c) or T._PLAY_MUSIC.search(c):
        args = T._p_media(c, env)
        return ("control_media", args) if args else None
    if _SEARCH.match(c):
        args = T._p_search(c, env)
        return ("search_web", args) if args else None
    if _VOICE.match(c):
        args = T._p_voice(c, env)
        return ("set_voice", args) if args else None
    if _APPS_ALL.match(c):
        return "installed_apps", {}
    for pat in _APPS_FOR:
        m = pat.match(c)
        if m:
            return "installed_apps", {"for": m.group(1).strip()}
    if _STATUS_ASK.match(c) and _STATUS_ABOUT.search(c) and len(c.split()) <= 9:
        args = T._p_status(c, env)
        if args:
            return "system_status", args
    args = T._p_list_folder(c, env)
    if args:
        return "list_folder", args
    if _SCREEN.match(c):
        return "describe_screen", {"question": text.strip()}
    if _WRITE.match(c):
        return "write_text", {"request": re.sub(r"(?i)^wrote\b", "Write", c)}  # "write" is often heard as "wrote"
    return None


def _open(c: str, env: T.Env) -> tuple[str, dict] | str | None:
    target = T.open_target(c)
    if target is None:
        return None
    if T._is_url(target) or target.startswith(("/", "~")):
        return "open_app_or_link", {"target": target}
    app, score = appdb.match(target, env.apps())
    if app is not None and score >= 1.0:  # an app called Music wins over the Music folder
        return "open_app_or_link", {"target": app.id}
    folder = _folder(target)
    if folder is not None:
        return "open_file_manager", folder
    if app is not None and score >= 0.8:
        return "open_app_or_link", {"target": app.id}
    kind = appdb.for_task(target, env.apps()) if len(target.split()) <= 3 else []
    if len(kind) == 1:  # "open the video editor" with one installed; with two, the router's choice asks
        return "open_app_or_link", {"target": kind[0].id}
    return None


_ACTION_VERB = re.compile(r"(?i)^(?:open|close|launch|quit|start|run|execute|delete|remove|install|uninstall|switch|"
                          r"turn|set|lock|mute|unmute|pause|send|move|copy|rename|download|restart|reboot|shut ?down|"
                          r"kill|enable|disable|increase|decrease|raise|lower|add)\b")


def command_like(text: str) -> bool:
    """A short order to do something on the computer: when no rule or router could place it, the big model has
    no tool for it either, and only ever answered it by claiming or guessing."""
    c = core(text)
    return bool(_ACTION_VERB.match(c)) and len(c.split()) <= 9
