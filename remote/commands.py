"""Turn spoken or typed phrases into remote actions.

parse("open netflix") -> [{"type": "launch", "service": "netflix"}]

Each action is a plain dict so the server can run it and the tests can
check it without an Apple TV. Unknown phrases return [].
"""

import re

from .services import find_service

NUMBER_WORDS = {
    "a": 1, "an": 1, "one": 1, "once": 1, "two": 2, "twice": 2, "to": 2, "too": 2,
    "three": 3, "four": 4, "for": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
    "nine": 9, "ten": 10, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40,
    "forty five": 45, "fifty": 50, "sixty": 60, "ninety": 90, "a few": 3, "a couple": 2,
    "couple": 2, "few": 3, "half a": 0.5, "a half": 0.5,
}

FILLER = [
    r"^(hey|ok|okay)\s+(apple\s*tv|tv|remote)[,]?\s+",
    r"^(can|could|would|will)\s+you\s+(please\s+)?",
    r"^please\s+",
    r"\s+please$",
    r"\s+for me$",
    r"^i want to\s+",
    r"^i'd like to\s+",
    r"^let's\s+",
    r"^lets\s+",
]

LAUNCH_VERBS = r"(open|launch|start|go to|goto|switch to|put on|load|run|bring up|show me|show)"

KEYS = {
    "up": "up", "down": "down", "left": "left", "right": "right",
    "select": "select", "ok": "select", "okay": "select", "enter": "select",
    "click": "select", "press": "select", "choose": "select", "tap": "select",
    "back": "menu", "go back": "menu", "menu": "menu", "exit": "menu",
    "home": "home", "go home": "home", "home screen": "home", "main menu": "home",
    "play": "play", "resume": "play", "unpause": "play", "keep playing": "play",
    "continue": "play", "start playing": "play",
    "pause": "pause", "hold on": "pause", "wait": "pause", "freeze": "pause",
    "play pause": "play_pause", "toggle play": "play_pause",
    "stop": "stop",
    "next": "next", "next episode": "next", "next track": "next", "next song": "next",
    "skip episode": "next", "next chapter": "next",
    "previous": "previous", "previous episode": "previous", "last episode": "previous",
    "previous track": "previous",
    "screensaver": "screensaver", "screen saver": "screensaver",
    "control center": "control_center", "control centre": "control_center",
    "app switcher": "app_switcher", "switch apps": "app_switcher", "recent apps": "app_switcher",
    "guide": "guide", "channel up": "channel_up", "channel down": "channel_down",
    "top menu": "top_menu",
}

DIRECTION_WORDS = {
    "up": "up", "down": "down", "left": "left", "right": "right",
}

START_WORDS = {
    "open", "launch", "start", "go", "goto", "switch", "put", "load", "run", "bring",
    "show", "play", "pause", "resume", "stop", "next", "previous", "skip", "rewind",
    "fast", "forward", "back", "jump", "volume", "turn", "louder", "quieter",
    "softer", "up", "down", "left", "right", "select", "ok", "okay", "enter",
    "click", "press", "home", "menu", "search", "find", "type", "look", "sleep",
    "wake", "power", "mute", "move", "scroll", "watch", "restart", "screensaver",
    "control", "what", "what's", "whats", "exit", "clear",
}


def _num(word: str):
    word = word.strip()
    if not word:
        return None
    if re.fullmatch(r"\d+(\.\d+)?", word):
        value = float(word)
        return int(value) if value.is_integer() else value
    return NUMBER_WORDS.get(word)


def normalize(text: str) -> str:
    text = text.lower().strip()
    text = text.replace("’", "'")
    text = re.sub(r"disney\s*\+", "disney plus", text)
    text = re.sub(r"apple\s*tv\s*\+", "apple tv plus", text)
    text = re.sub(r"[^\w\s'+:]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    changed = True
    while changed:
        changed = False
        for pattern in FILLER:
            new = re.sub(pattern, "", text).strip()
            if new != text:
                text, changed = new, True
    return text


def split_commands(text: str) -> list[str]:
    """Split "open netflix and then search for bluey" into two parts."""
    parts = re.split(r"\s+(?:and then|then|after that|and)\s+", text)
    merged: list[str] = []
    for part in parts:
        first = part.split(" ", 1)[0] if part else ""
        if merged and first not in START_WORDS:
            # "and" was part of a title, e.g. "search for tom and jerry"
            joiner = " and " if " and " in text else " then "
            merged[-1] = merged[-1] + joiner + part
        else:
            merged.append(part)
    return [p for p in merged if p]


def parse(text: str) -> list[dict]:
    text = normalize(text)
    if not text:
        return []
    actions: list[dict] = []
    for part in split_commands(text):
        actions.extend(_parse_one(part))
    return actions


def _seconds(amount: str | None, unit: str | None, default: int) -> int:
    value = _num(amount) if amount else None
    if value is None:
        value = 1 if (amount or unit) else None
    if value is None:
        return default
    if unit and unit.startswith("min"):
        return int(value * 60)
    return int(value)


def _parse_one(text: str) -> list[dict]:
    # Power
    if re.fullmatch(r"(turn|switch|power) (it |the tv |the apple tv |apple tv |tv )?on( the (apple )?tv)?|wake( it)?( up)?( the (apple )?tv)?|power on", text):
        return [{"type": "power", "on": True}]
    if re.fullmatch(r"(turn|switch|power) (it |the tv |the apple tv |apple tv |tv |everything )?off( the (apple )?tv)?|(go to )?sleep|power off|shut (it )?(down|off)|good ?night", text):
        return [{"type": "power", "on": False}]

    # What's playing
    if re.fullmatch(r"(what's|whats|what is) (playing|on|this)( now| right now)?|now playing", text):
        return [{"type": "now_playing"}]

    # Volume
    m = re.fullmatch(r"(?:turn (?:it |the volume |volume )?|volume |sound )(up|down)(?: by)?(?: (\w+(?: \w+)?))?(?: notches| steps| times| clicks)?", text)
    if m:
        steps = _num(m.group(2) or "") or 1
        return [{"type": "volume", "direction": m.group(1), "steps": int(min(steps, 15))}]
    m = re.fullmatch(r"turn (up|down) (?:the )?(?:volume|sound)", text)
    if m:
        return [{"type": "volume", "direction": m.group(1), "steps": 2}]
    m = re.fullmatch(r"(?:turn it |make it |a (?:bit|little) )?(louder|quieter|softer|lower)(?: a (?:bit|little))?", text)
    if m:
        return [{"type": "volume", "direction": "up" if m.group(1) == "louder" else "down", "steps": 2}]
    m = re.fullmatch(r"(?:set (?:the )?)?volume (?:to )?(\d+)(?: percent|%)?", text)
    if m:
        return [{"type": "volume_set", "level": max(0, min(100, int(m.group(1))))}]
    if text in ("mute", "mute it", "mute the tv", "silence"):
        return [{"type": "volume_set", "level": 0}]

    # Skip / rewind
    m = re.fullmatch(r"(?:rewind|skip back|skip backward|jump back|go back|back up)(?: by)? (\w+(?: \w+)?) (seconds?|secs?|minutes?|mins?)", text)
    if m:
        return [{"type": "skip", "seconds": -_seconds(m.group(1), m.group(2), 10)}]
    m = re.fullmatch(r"(?:skip|jump|go|fast forward|forward|move)(?: ahead| forward| forwards)?(?: by)? (\w+(?: \w+)?) (seconds?|secs?|minutes?|mins?)(?: ahead| forward)?", text)
    if m:
        return [{"type": "skip", "seconds": _seconds(m.group(1), m.group(2), 30)}]
    if text in ("rewind", "skip back", "jump back", "back a bit", "go back a bit", "what did they say", "replay that"):
        return [{"type": "skip", "seconds": -10}]
    if text in ("fast forward", "skip ahead", "jump ahead", "skip forward", "skip"):
        return [{"type": "skip", "seconds": 30}]
    if text in ("skip intro", "skip the intro", "skip recap", "skip the recap"):
        return [{"type": "key", "key": "select", "times": 1}]
    if text in ("start over", "restart", "from the beginning", "play from the beginning", "restart it"):
        return [{"type": "seek", "position": 0}]

    # Search / type
    m = re.fullmatch(r"(?:search|look|find|look up|search for|look for|find me)(?: for)? (.+?)(?: on (.+))?", text)
    if m:
        actions = []
        if m.group(2):
            launch = _launch(m.group(2))
            if launch:
                actions.append(launch)
        actions.append({"type": "text", "text": m.group(1), "mode": "search"})
        return actions
    m = re.fullmatch(r"(?:type|enter text|write)(?: in)? (.+)", text)
    if m:
        return [{"type": "text", "text": m.group(1), "mode": "type"}]
    if text in ("clear", "clear text", "clear the text", "delete text", "clear search"):
        return [{"type": "text_clear"}]

    # Navigation with repeats: "down 3", "move right twice", "go up three times"
    m = re.fullmatch(r"(?:move|go|scroll|press|swipe)? ?(up|down|left|right)(?: (\w+))?(?: times)?", text)
    if m:
        times = _num(m.group(2) or "") or 1
        return [{"type": "key", "key": m.group(1), "times": int(min(times, 20))}]

    if text in ("hold select", "long press", "press and hold", "hold"):
        return [{"type": "key", "key": "select", "times": 1, "action": "hold"}]

    # Launching an app: "open netflix", "netflix", "put on tsn", "watch disney plus"
    m = re.fullmatch(LAUNCH_VERBS + r" (?:the )?(.+?)(?: app)?", text)
    if m:
        launch = _launch(m.group(2))
        if launch:
            return [launch]
    m = re.fullmatch(r"(?:watch|play) (.+?) on (.+)", text)
    if m:
        launch = _launch(m.group(2))
        if launch:
            return [launch, {"type": "text", "text": m.group(1), "mode": "search"}]
    m = re.fullmatch(r"(?:watch|play) (?:the )?(.+?)(?: app)?", text)
    if m and find_service(m.group(1)) and find_service(m.group(1))[1] == m.group(1):
        return [_launch(m.group(1))]

    if text in KEYS:
        return [{"type": "key", "key": KEYS[text], "times": 1}]

    service = find_service(text)
    if service and service[1] == text:
        return [{"type": "launch", "service": service[0]["id"]}]

    return []


def _launch(name: str) -> dict | None:
    name = name.strip()
    name = re.sub(r"^(the )", "", name)
    name = re.sub(r" app$", "", name)
    if not name:
        return None
    service = find_service(name)
    if service and service[1] == name:
        return {"type": "launch", "service": service[0]["id"]}
    return {"type": "launch", "app": name}


def describe(action: dict) -> str:
    """Short text for the UI after running an action."""
    kind = action["type"]
    if kind == "launch":
        return "Opening " + (action.get("label") or action.get("service") or action.get("app", "app")).title()
    if kind == "key":
        label = action["key"].replace("_", " ")
        times = action.get("times", 1)
        return f"{label.title()}" + (f" × {times}" if times > 1 else "")
    if kind == "skip":
        s = action["seconds"]
        return f"{'Forward' if s > 0 else 'Back'} {abs(s)} seconds"
    if kind == "seek":
        return "Starting over"
    if kind == "volume":
        return f"Volume {action['direction']}"
    if kind == "volume_set":
        return "Muted" if action["level"] == 0 else f"Volume {action['level']}%"
    if kind == "power":
        return "Turning on" if action["on"] else "Going to sleep"
    if kind == "text":
        return f"Typing “{action['text']}”"
    if kind == "text_clear":
        return "Cleared text"
    if kind == "now_playing":
        return "Now playing"
    return kind
