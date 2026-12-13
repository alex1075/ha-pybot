"""Understands lines about the home's own entities: commands, questions and lists.

Pure Python (no Home Assistant imports): the agent builds the Ent/Area lists from the
registries on every question, so new or renamed devices are known at once, and only
entities exposed to Assist are ever offered here.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re

# ------------------------------------------------------------------ data


@dataclass
class Ent:
    entity_id: str
    name: str
    aliases: list[str] = field(default_factory=list)
    area_id: str | None = None
    state: str = "unknown"
    attributes: dict = field(default_factory=dict)
    said: str | None = None  # the name the line used for it, set by parse()

    @property
    def label(self) -> str:
        """The name to say back: the one the person used, else the shortest of its names."""
        return self.said or min(self.names, key=len)

    @property
    def domain(self) -> str:
        return self.entity_id.split(".", 1)[0]

    @property
    def device_class(self) -> str | None:
        return self.attributes.get("device_class")

    @property
    def names(self) -> list[str]:
        return [self.name, *self.aliases]


@dataclass
class Area:
    area_id: str
    name: str
    aliases: list[str] = field(default_factory=list)
    floor_id: str | None = None
    floor_names: list[str] = field(default_factory=list)  # the floor's name and aliases
    temperature_entity_id: str | None = None
    humidity_entity_id: str | None = None


@dataclass
class Command:
    action: str  # on off toggle open close lock unlock brightness temperature colour pause play query list
    targets: list[Ent]
    value: float | str | None = None
    relative: bool = False  # value is a +/- step, not an absolute
    where: str | None = None  # the area or floor named, for replies
    confirm: bool = False  # needs a "yes" before it runs
    kind: str | None = None  # for list: what was asked about ("lights", "doors")
    floor: bool = False  # where is a floor ("on the First Floor") rather than an area
    heard: str | None = None  # the line as corrected for speech-to-text slips, when it was


# ------------------------------------------------------------------ words

GENERIC = {"the", "a", "an", "my", "light", "lamp", "switch", "sensor", "plug", "socket", "status",
           "door", "window", "radiator", "heating", "temperature", "on", "off", "in", "of", "and",
           "open", "closed", "shut", "is", "are"}

DOMAIN_NOUNS = {
    "light": ("light",), "lamp": ("light",), "bulb": ("light",), "lighting": ("light",),
    "switch": ("switch", "input_boolean"), "plug": ("switch", "light"), "socket": ("switch",),
    "fan": ("fan",), "heating": ("climate",), "heater": ("climate",), "radiator": ("climate",),
    "thermostat": ("climate",), "aircon": ("climate",),
    "blind": ("cover",), "curtain": ("cover",), "shutter": ("cover",), "garage": ("cover",),
    "lock": ("lock",), "tv": ("media_player",), "television": ("media_player",),
    "speaker": ("media_player",), "music": ("media_player",),
    "scene": ("scene",), "script": ("script",), "automation": ("automation",),
    "vacuum": ("vacuum",), "hoover": ("vacuum",),
}

ON_OFF = {"light", "switch", "fan", "input_boolean", "media_player", "climate", "automation", "siren",
          "humidifier", "remote", "water_heater", "group", "scene", "script", "vacuum"}
SENSITIVE_COVER = {"garage", "door", "gate"}

COLOURS = {"red", "green", "blue", "yellow", "orange", "purple", "pink", "white", "warmwhite",
           "cyan", "magenta", "violet", "turquoise", "gold", "lime", "teal", "indigo"}

BINARY_WORDS = {
    "door": ("open", "closed"), "window": ("open", "closed"), "opening": ("open", "closed"),
    "garage_door": ("open", "closed"), "motion": ("detecting motion", "clear"),
    "occupancy": ("occupied", "clear"), "presence": ("detecting someone", "clear"),
    "moisture": ("wet", "dry"), "battery": ("low", "fine"), "lock": ("unlocked", "locked"),
    "smoke": ("detecting smoke", "clear"), "gas": ("detecting gas", "clear"),
    "carbon_monoxide": ("detecting carbon monoxide", "clear"), "problem": ("reporting a problem", "OK"),
    "connectivity": ("connected", "disconnected"), "plug": ("plugged in", "unplugged"),
    "power": ("powered", "off"), "heat": ("hot", "normal"), "cold": ("cold", "normal"),
    "running": ("running", "not running"), "vibration": ("vibrating", "still"),
}
OPENING_CLASSES = {"door", "window", "opening", "garage_door"}

STATE_WORDS = {"playing": "playing", "paused": "paused", "idle": "idle", "home": "at home",
               "not_home": "away", "heat": "heating", "cool": "cooling", "heat_cool": "on auto",
               "auto": "on auto", "dry": "drying", "fan_only": "on fan only", "above_horizon": "up",
               "below_horizon": "down", "unavailable": "unavailable", "unknown": "unknown"}

NUMBER_WORDS = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
                "eight": 8, "nine": 9, "ten": 10, "fifteen": 15, "sixteen": 16, "seventeen": 17,
                "eighteen": 18, "nineteen": 19, "twenty": 20, "twenty one": 21, "twenty two": 22,
                "twenty three": 23, "twenty four": 24, "twenty five": 25, "thirty": 30, "forty": 40,
                "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90, "hundred": 100,
                "half": 50, "full": 100}

YES = re.compile(r"^(yes|yeah|yep|yup|sure|ok|okay|confirm|confirmed|do it|go ahead|please do)\b")


# ------------------------------------------------------------------ text helpers

def norm(text: str) -> str:
    text = text.lower().replace("&", " and ")
    text = re.sub(r"[^\w\s%.°-]", " ", text)
    text = re.sub(r"(?<!\d)[.-]|[.-](?!\d)", " ", text)
    return re.sub(r"\s+", " ", text).strip()


SYNONYMS = {"left": "l", "right": "r", "lamp": "light", "doughnut": "donut", "telly": "tv"}


def stem(token: str) -> str:
    token = SYNONYMS.get(token, token)
    if len(token) > 3 and token.endswith("es") and token[:-2].endswith(("ch", "sh", "x")):
        return token[:-2]
    if len(token) > 3 and token.endswith("s") and not token.endswith("ss"):
        return token[:-1]
    return token


def tokens(text: str) -> list[str]:
    return [stem(t) for t in norm(text).split()]


def _contains(hay: list[str], needle: list[str]) -> bool:
    n = len(needle)
    return n > 0 and any(hay[i:i + n] == needle for i in range(len(hay) - n + 1))


def _words_to_numbers(text: str) -> str:
    for word, number in sorted(NUMBER_WORDS.items(), key=lambda kv: -len(kv[0])):
        text = re.sub(rf"\b{word}\b", str(number), text)
    return text


# ------------------------------------------------------------------ action

def read_action(t: str) -> tuple[str | None, float | str | None, bool]:
    """(action, value, relative) from normalised text."""
    t = _words_to_numbers(t)
    if m := re.search(r"\b(?:set|change|put|make|turn)\b.*?\bto (-?\d+(?:\.\d+)?)\s*(%|percent|per cent)", t) \
            or re.search(r"\b(?:dim|brighten)\b.*?\bto (\d+)", t) or re.search(r"\b(\d+)\s*(%|percent)\s*bright", t):
        return "brightness", float(m.group(1)), False
    if m := re.search(r"\b(?:set|change|put|turn)\b.*?\bto (-?\d+(?:\.\d+)?)\s*(?:°|degree|deg|c\b|celsius)?", t):
        return "temperature", float(m.group(1)), False
    if re.search(r"\b(warmer|turn up the heat|heat up|turn the heating up|turn up the heating)\b", t):
        return "temperature", 1.0, True
    if re.search(r"\b(cooler|colder|turn down the heat|turn the heating down|turn down the heating)\b", t):
        return "temperature", -1.0, True
    if re.search(r"\b(brighter|brighten|turn up the light|turn the light\w* up)\b", t):
        return "brightness", 20.0, True
    if re.search(r"\b(dimmer|dim|darker|turn down the light|turn the light\w* down)\b", t):
        return "brightness", -20.0, True
    if m := re.search(rf"\b(?:make|turn|set|change)\b.*\b({'|'.join(sorted(COLOURS))})\b", t):
        return "colour", m.group(1), False
    if re.search(r"\bunlock\b", t):
        return "unlock", None, False
    if re.search(r"^(?:please )?lock\b|\block (?:the|up)\b", t):
        return "lock", None, False
    if re.search(r"^(?:please )?pause\b|\bpause (?:the|it|my)\b", t):
        return "pause", None, False
    if re.search(r"^(?:please )?(?:resume|unpause|carry on with)\b|^(?:please )?play (?:the |my )?(?:[\w ]+ )?(?:tv|television|telly|speaker)$", t):
        return "play", None, False
    if re.search(r"\b(turn|switch|power|put|flick)\b.*\bon\b|\b(turn|switch|power) on\b|\b(activate|enable|start|run)\b", t):
        return "on", None, False
    if re.search(r"\b(turn|switch|power|shut|flick)\b.*\boff\b|\b(turn|switch|power) off\b|\b(deactivate|disable|stop|kill)\b", t):
        return "off", None, False
    if re.search(r"\btoggle\b", t):
        return "toggle", None, False
    if re.search(r"^(?:please )?(?:open|raise)\b|\b(?:open|raise) (?:the|up)\b", t):
        return "open", None, False
    if re.search(r"^(?:please )?(?:close|shut|lower)\b|\b(?:close|shut|lower) (?:the)\b", t):
        return "close", None, False
    if re.search(r"^(?:which|what)\b.*\b(?:are|is)\b.*\b(on|off|open|closed|playing|running|unlocked|home|away)$"
                 r"|^(?:are|is) (?:there )?any\b|^(?:list|show)\b|^what(?: s|s| is) on\b", t):
        return "list", None, False
    if re.search(r"^(?:is|are|was|what|whats|what s|how|hows|how s|where|wheres|did|does|has|have|tell me|check|status)\b", t):
        return "query", None, False
    if re.search(r"\b(?:on|off)$", t) and len(t.split()) <= 6:
        return ("on" if t.endswith("on") else "off"), None, False  # "table light on"
    return None, None, False


# ------------------------------------------------------------------ places

def find_place(t_tokens: list[str], areas: list[Area]) -> tuple[list[str], str | None, bool]:
    """(area_ids, label, is_floor) for the longest area or floor named in the line."""
    best: tuple[int, list[str], str, bool] = (0, [], "", False)
    floors: dict[str, tuple[list[str], list[str]]] = {}
    for a in areas:
        for name in (a.name, *a.aliases):
            tk = tokens(name)
            if _contains(t_tokens, tk) and len(tk) > best[0]:
                best = (len(tk), [a.area_id], a.name, False)
        if a.floor_id:
            names, ids = floors.setdefault(a.floor_id, (a.floor_names, []))
            ids.append(a.area_id)
    for _fid, (names, ids) in floors.items():
        for name in names:
            tk = tokens(name)
            if _contains(t_tokens, tk) and len(tk) > best[0]:
                best = (len(tk), ids, names[0] if names else name, True)
    return best[1], (best[2] or None), best[3]


def _domain_hint(t_tokens: list[str]) -> set[str]:
    out: set[str] = set()
    for tok in t_tokens:
        out.update(DOMAIN_NOUNS.get(tok, ()))
    return out


# ------------------------------------------------------------------ matching

def _supports(ent: Ent, action: str) -> bool:
    d = ent.domain
    if action in ("on", "off", "toggle"):
        if d in ("scene", "script"):
            return action == "on"
        return d in ON_OFF or (d == "cover" and action != "toggle")
    if action in ("open", "close"):
        return d in ("cover", "valve", "lock") if action == "open" else d in ("cover", "valve")
    if action in ("lock", "unlock"):
        return d == "lock"
    if action in ("pause", "play"):
        return d == "media_player"
    if action in ("brightness", "colour"):
        return d == "light"
    if action == "temperature":
        return d in ("climate", "water_heater")
    return True  # query / list


def _longest_run(a: list[str], b: list[str]) -> list[str]:
    best: list[str] = []
    for i in range(len(a)):
        for j in range(len(b)):
            k = 0
            while i + k < len(a) and j + k < len(b) and a[i + k] == b[j + k]:
                k += 1
            if k > len(best):
                best = a[i:i + k]
    return best


def _place_words(tt: list[str], areas: list[Area], area_ids: list[str]) -> set[str]:
    words: set[str] = set()
    for a in areas:
        for name in (a.name, *a.aliases, *a.floor_names):
            tk = tokens(name)
            if _contains(tt, tk):
                words.update(tk)
    return words


def ent_names_without(e: Ent, place_words: set[str]) -> list[str]:
    """Each of the entity's names with the place's words taken out ("" if nothing is left)."""
    if not place_words:
        return list(e.names)
    return [" ".join(x for x in norm(n).split() if stem(x) not in place_words) for n in e.names]


def raw_tokens(text: str) -> list[str]:
    return [t[:-1] if len(t) > 3 and t.endswith("s") and not t.endswith("ss") else t for t in norm(text).split()]


def score(ent: Ent, t_tokens: list[str], t_raw: list[str] | None = None) -> tuple[int, int, str | None]:
    """(score, matched name length, name): a whole-name phrase in the line scores highest."""
    best: tuple[int, int, str | None] = (0, 0, None)
    for i, name in enumerate(ent.names):
        nt = tokens(name)
        if not nt:
            continue
        meaningful = [x for x in nt if x not in GENERIC]
        if _contains(t_tokens, nt):
            # a whole name; an alias the person set counts as distinctive even if it is "heating"
            s = 10 * len(nt) + (5 if meaningful or i > 0 else 0)
            if _contains(raw_tokens(" ".join(t_raw)) if t_raw else [], raw_tokens(name)):
                s += 3  # said exactly as named, not via a synonym ("lights" is not "lamp")
        else:
            run = _longest_run(nt, t_tokens)
            hit = [x for x in meaningful if x in t_tokens]
            if len(run) >= 2 and any(x not in GENERIC for x in run):
                # part of a long device name: "back door" in "Living Room Back Door Door"
                s = 6 * len(run) + 2 * (len(hit) - len([x for x in run if x not in GENERIC]))
            elif meaningful and len(hit) >= max(1, round(0.75 * len(meaningful))):
                # most distinctive words, in any order
                s = 6 * len(hit) + sum(2 for x in nt if x in GENERIC and x in t_tokens)
            else:
                continue
        if s > best[0]:
            best = (s, len(nt), name)
    return best


def parse(text: str, ents: list[Ent], areas: list[Area], here: str | None = None) -> Command | None:
    """A Command for a line about the home, or None to leave the line to the other tools. A line
    that names nothing is tried once more as speech-to-text may have misheard it ("table late on").
    `here` is the area of the satellite that heard it: when the line names no place, things there come
    first ("pause the tv" in the living room is the living room's TV)."""
    if cmd := _parse_line(text, ents, areas, here):
        return cmd
    again = heard_as(text, ents, areas)
    if again and (cmd := _parse_line(again, ents, areas, here)) and cmd.action not in ("query", "list"):
        cmd.heard = again
        return cmd
    return None


# ------------------------------------------------------------------ misheard lines

# What Whisper makes of a short command's first word, with no context to go on.
MISHEARD_START = [
    (re.compile(r"^(?:please )?(?:post|paws|pours|pores|porch|paul s|pauls|paul|pause s|pa s)\b"), "pause"),
    (re.compile(r"^(?:please )?(?:turned|ternal|tern)\b"), "turn"),
]


def sound(word: str) -> str:
    """A rough sound key: first letter and the consonants after it, silent gh and repeats dropped
    ("light" and "late" are both "lt"; "lamp" is "lmp")."""
    w = re.sub(r"gh", "", word.lower())
    w = w.replace("ph", "f").replace("ck", "k").replace("q", "k").replace("z", "s").replace("x", "ks")
    out = w[:1]
    for c in w[1:]:
        c = "k" if c == "c" else c
        if c in "aeiouyhw" or c == out[-1]:
            continue
        out += c
    return out


def heard_as(text: str, ents: list[Ent], areas: list[Area]) -> str | None:
    """The line with likely mishearings put right, or None when nothing changed. Only a word that
    is no name in the home and sounds like exactly one word of the home's names is changed, and
    only in a line that already says at least one of them, so the television's chatter stays chatter."""
    t = norm(text)
    for pattern, verb in MISHEARD_START:
        t = pattern.sub(verb, t, count=1)
    vocab: set[str] = {"turn", "switch", "on", "off", "pause", "play", "light", "lamp", "tv"}
    for e in ents:
        for n in e.names:
            vocab.update(norm(n).split())
    for a in areas:
        for n in (a.name, *a.aliases):
            vocab.update(norm(n).split())
    words = t.split()
    if not any(w in vocab and w not in GENERIC for w in words):
        return None
    by_sound: dict[str, set[str]] = {}
    for v in vocab:
        if len(v) >= 3:
            by_sound.setdefault(sound(v), set()).add(v)
    fixed = []
    for w in words:
        alike = by_sound.get(sound(w), set()) if len(w) >= 3 and w not in vocab else set()
        alike = {v for v in alike if abs(len(v) - len(w)) <= 2}
        fixed.append(next(iter(alike)) if len(alike) == 1 else w)
    out = " ".join(fixed)
    return out if out != norm(text) else None


def _parse_line(text: str, ents: list[Ent], areas: list[Area], here: str | None = None) -> Command | None:
    t = norm(text)
    tt = tokens(text)
    action, value, relative = read_action(t)
    if action is None:
        return None
    area_ids, where, is_floor = find_place(tt, areas)
    # the satellite's own area, when the line names none
    here_area = next((a for a in areas if a.area_id == here), None) if not area_ids else None
    hint = _domain_hint(tt)
    area_of = {e.entity_id: e.area_id for e in ents}

    # the area's own temperature/humidity sensor answers "how warm is the bedroom"
    if action == "query" and ((area_ids and not is_floor) or here_area) \
            and re.search(r"\b(temperature|warm|cold|hot|humid|humidity)\b", t):
        area = here_area or next(a for a in areas if a.area_id == area_ids[0])
        where = where or area.name
        sensor = area.humidity_entity_id if "humid" in t else area.temperature_entity_id
        if found := [e for e in ents if e.entity_id == sensor]:
            return Command("query", found, where=where, kind="area_climate")

    # list: "which lights are on", "are any windows open"
    if action == "list":
        kind, want = _list_filter(t, tt, hint)
        if want is None:
            return None
        pool = [e for e in ents if (not area_ids or e.area_id in area_ids) and want(e)]
        for e in pool:
            e.said = None
        return Command("list", pool, where=where, kind=kind, floor=is_floor)

    # named entities
    scored: list[tuple[int, int, Ent]] = []
    hint = hint | {"lock": {"lock"}, "unlock": {"lock"}, "temperature": {"climate", "water_heater"},
                   "pause": {"media_player"}, "play": {"media_player"},
                   "brightness": {"light"}, "colour": {"light"}}.get(action, set())
    # The place is matched separately: "living room lights" is the lights of the Living Room,
    # so its words are taken out of both the line and each name before names are compared.
    place_words = _place_words(tt, areas, area_ids)
    tt_rest = [x for x in tt if x not in place_words]
    raw_rest = [x for x in t.split() if stem(x) not in place_words]
    for e in ents:
        stripped = ent_names_without(e, place_words)
        place_only = "" in stripped  # a name that is just the room ("Kitchen" for its radiator)
        kept = [(orig, n) for orig, n in zip(e.names, stripped, strict=False) if n]
        s, length, said = score(Ent(e.entity_id, kept[0][1] if kept else "", [n for _, n in kept[1:]]),
                                tt_rest, raw_rest) if kept else (0, 0, None)
        said = next((orig for orig, n in kept if n == said), None)
        if s == 0 and place_only and e.domain in hint:
            s = 10
        if s == 0 and action in ("pause", "play") and e.domain in hint and set(tt_rest) & set(DOMAIN_NOUNS) & {x for n in e.names for x in tokens(n)}:
            s = 10  # "pause the tv": a media player with "TV" in its name, when nothing names one better
        if s == 0:
            continue
        if area_ids:
            named_there = place_only or any(set(tokens(n)) & place_words for n in e.names)
            s += 6 if (e.area_id in area_ids or named_there) else -4 if e.area_id else 0
        elif here_area and e.area_id == here_area.area_id:
            s += 6  # in the room the satellite is in
        if hint and e.domain in hint:
            s += 4
        elif hint and not any(DOMAIN_NOUNS.get(x) for x in tokens(said or "")):
            # "kitchen lights" is not the kitchen radiator, though its alias is "Kitchen"
            s -= 12
        e.said = said
        if action in ("query",) and re.search(r"\b(open|closed|shut)\b", t) and e.device_class in OPENING_CLASSES:
            s += 8
        if action not in ("query",) and not _supports(e, action):
            continue
        scored.append((s, length, e))
    scored.sort(key=lambda x: (-x[0], -x[1]))

    plural_group = bool(re.search(r"\b(all|every|everything)\b", t)) or any(
        w.endswith("s") and stem(w) in DOMAIN_NOUNS for w in t.split())

    targets: list[Ent] = []
    if scored and scored[0][0] >= 14:
        top = scored[0][0]
        targets = [e for s, _, e in scored if s == top]
    elif (area_ids or plural_group or here_area) and hint and action != "query":
        if not area_ids and here_area and not re.search(r"\b(all|every|everything)\b", t):
            # "turn off the lights" said in the living room: the living room's lights
            area_ids, where = [here_area.area_id], here_area.name
        # "turn off the kitchen lights" with no entity of that name: everything of that kind there
        targets = [e for e in ents if e.domain in hint and _supports(e, action)
                   and (not area_ids or area_of.get(e.entity_id) in area_ids)]
        for e in targets:
            e.said = None
        if len(targets) > 25:
            return None
    if not targets:
        return None
    if action in ("pause", "play") and len(targets) > 1:
        # of two TVs, pause the one playing (resume the one paused)
        busy = [e for e in targets if e.state == ("playing" if action == "pause" else "paused")]
        awake = [e for e in targets if e.state not in ("off", "standby", "unavailable", "unknown")]
        targets = busy or awake or targets

    confirm = action == "unlock" or (
        action == "open" and any(e.domain == "cover" and e.device_class in SENSITIVE_COVER for e in targets)
    ) or (action == "open" and any(e.domain == "lock" for e in targets))
    if action == "open" and any(e.domain == "lock" for e in targets):
        action = "unlock"
    return Command(action, targets, value, relative, where, confirm, floor=is_floor)


def _list_filter(t: str, tt: list[str], hint: set[str]):
    want_state = None
    for word in ("on", "off", "open", "closed", "playing", "running", "unlocked", "home", "away"):
        if re.search(rf"\b{word}\b", t):
            want_state = word
    if any(x in tt for x in ("door", "window")) or want_state in ("open", "closed"):
        classes = {"door": {"door", "garage_door"}, "window": {"window"}}
        allowed = set().union(*(classes[x] for x in ("door", "window") if x in tt)) or OPENING_CLASSES
        is_open = want_state != "closed"
        label = " and ".join(x + "s" for x in ("door", "window") if x in tt) or "doors and windows"

        def want(e: Ent):
            if e.domain == "binary_sensor" and e.device_class in allowed:
                return (e.state == "on") == is_open
            if e.domain == "cover":
                return (e.state == "open") == is_open
            return False
        return label, want
    if not hint:
        if want_state in ("on", "running", "playing"):
            hint = {"light", "switch", "fan", "media_player"}
        elif want_state in ("home", "away"):
            hint = {"person"}
        else:
            return None, None
    target = {"off": "off", "away": "not_home", "unlocked": "unlocked", "playing": "playing"}.get(want_state, "on")
    if "person" in hint:
        target = "not_home" if want_state == "away" else "home"
    label = "/".join(sorted(hint))

    def want(e: Ent):
        return e.domain in hint and e.state == target
    return label, want


# ------------------------------------------------------------------ describing


def _num(value) -> str:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return str(value)
    return str(int(f)) if f.is_integer() else f"{f:.1f}"


def describe_state(e: Ent, where: str | None = None, area_climate: bool = False) -> str:
    name, s, a = e.label, e.state, e.attributes
    if area_climate and where and s not in ("unavailable", "unknown"):
        unit = a.get("unit_of_measurement") or ""
        return f"It's {_num(s)}{unit} in the {where}"
    out = _describe(name, s, a, e)
    if name.lower().endswith("s") and not name.lower().endswith("ss"):
        out = out.replace(f"{name} is ", f"{name} are ", 1)
    return out


def _describe(name: str, s: str, a: dict, e: Ent) -> str:
    if s in ("unavailable", "unknown"):
        return f"{name} is {s}"
    if e.domain == "binary_sensor":
        on, off = BINARY_WORDS.get(e.device_class or "", ("on", "off"))
        return f"{name} is {on if s == 'on' else off}"
    if e.domain == "sensor":
        unit = a.get("unit_of_measurement") or ""
        sep = "" if unit in ("%", "°C", "°F") else " "
        return f"{name} is {_num(s)}{sep}{unit}".rstrip()
    if e.domain == "climate":
        line = f"{name} is {STATE_WORDS.get(s, s)}"
        if a.get("current_temperature") is not None:
            line += f", it's {_num(a['current_temperature'])}°"
        if s != "off" and a.get("temperature") is not None:
            line += f", set to {_num(a['temperature'])}°"
        return line
    if e.domain == "light" and s == "on" and a.get("brightness"):
        return f"{name} is on at {round(a['brightness'] / 255 * 100)}%"
    if e.domain == "media_player" and s == "playing" and a.get("media_title"):
        artist = f" by {a['media_artist']}" if a.get("media_artist") else ""
        return f"{name} is playing {a['media_title']}{artist}"
    if e.domain in ("person", "device_tracker"):
        return f"{name} is {STATE_WORDS.get(s, 'at ' + s)}"
    return f"{name} is {STATE_WORDS.get(s, s.replace('_', ' '))}"


def describe_list(cmd: Command) -> str:
    where = f" {'on' if cmd.floor else 'in'} the {cmd.where}" if cmd.where else ""
    if not cmd.targets:
        return f"None{where}."
    names = sorted({e.label for e in cmd.targets})
    if len(names) > 8:
        return f"{len(names)}{where}, including " + ", ".join(names[:6]) + "."
    return ", ".join(names[:-1]) + (" and " if len(names) > 1 else "") + names[-1] + f"{where}."


PAST = {"on": "Turned on", "off": "Turned off", "toggle": "Toggled", "open": "Opened", "close": "Closed",
        "lock": "Locked", "unlock": "Unlocked", "pause": "Paused", "play": "Resumed"}


def describe_done(cmd: Command) -> str:
    names = [e.label for e in cmd.targets]
    who = names[0] if len(names) == 1 else (
        f"{len(names)} {cmd.targets[0].domain.replace('_', ' ')}s" + (f" {'on' if cmd.floor else 'in'} the {cmd.where}" if cmd.where else "")
        if len(names) > 3 else ", ".join(names[:-1]) + " and " + names[-1])
    if cmd.action == "on" and all(e.domain == "scene" for e in cmd.targets):
        return f"Activated {who}."
    if cmd.action == "on" and all(e.domain == "script" for e in cmd.targets):
        return f"Started {who}."
    if cmd.action == "brightness":
        return (f"Made {who} {'brighter' if cmd.value > 0 else 'dimmer'}." if cmd.relative
                else f"Set {who} to {_num(cmd.value)}%.")
    if cmd.action == "temperature":
        return (f"Turned {who} {'up' if cmd.value > 0 else 'down'} a degree." if cmd.relative
                else f"Set {who} to {_num(cmd.value)}°.")
    if cmd.action == "colour":
        return f"Made {who} {cmd.value}."
    return f"{PAST.get(cmd.action, cmd.action.title())} {who}."


def describe_confirm(cmd: Command) -> str:
    names = ", ".join(e.label for e in cmd.targets)
    verb = "unlock" if cmd.action == "unlock" else "open"
    # Ends with "?" on purpose: Home Assistant keeps a voice satellite listening only then.
    return f"Say yes to confirm: shall I {verb} {names}?"


def describe_query(cmd: Command) -> str:
    lines = [describe_state(e, cmd.where, cmd.kind == "area_climate") for e in cmd.targets[:4]]
    return ". ".join(lines) + "."


def is_yes(text: str) -> bool:
    return bool(YES.search(norm(text)))


# ------------------------------------------------------------------ services


def service_calls(cmd: Command) -> list[tuple[str, str, dict, list[str]]]:
    """[(domain, service, data, entity_ids)] that carry out a Command."""
    calls: dict[tuple[str, str, str], tuple[dict, list[str]]] = {}

    def add(domain, service, data, eid):
        key = (domain, service, repr(sorted(data.items())))
        calls.setdefault(key, (data, []))[1].append(eid)

    for e in cmd.targets:
        d, a = e.domain, cmd.action
        if a in ("on", "off", "toggle"):
            if d == "cover":
                add(d, "open_cover" if a == "on" else "close_cover", {}, e.entity_id)
            elif d == "vacuum":
                add(d, "start" if a == "on" else "return_to_base", {}, e.entity_id)
            elif d in ("scene", "script"):
                add(d, "turn_on", {}, e.entity_id)
            else:
                add(d, f"turn_{a}" if a != "toggle" else "toggle", {}, e.entity_id)
        elif a in ("open", "close"):
            if d == "valve":
                add(d, f"{a}_valve", {}, e.entity_id)
            else:
                add(d, f"{a}_cover", {}, e.entity_id)
        elif a in ("lock", "unlock"):
            add(d, a, {}, e.entity_id)
        elif a in ("pause", "play"):
            add(d, f"media_{a}", {}, e.entity_id)
        elif a == "brightness":
            key = "brightness_step_pct" if cmd.relative else "brightness_pct"
            add(d, "turn_on", {key: max(-100, min(100, cmd.value))}, e.entity_id)
        elif a == "colour":
            add(d, "turn_on", {"color_name": cmd.value}, e.entity_id)
        elif a == "temperature":
            target = cmd.value
            if cmd.relative:
                current = e.attributes.get("temperature") or e.attributes.get("current_temperature") or 20
                target = float(current) + cmd.value
            add(d, "set_temperature", {"temperature": target}, e.entity_id)
    return [(k[0], k[1], v[0], v[1]) for k, v in calls.items()]
