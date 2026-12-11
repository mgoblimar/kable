"""The answer format: which parts the sketch uses and the GPIO on each signal.

{"board":"esp32","parts":[{"type":"dht22","pins":{"SDA":"4"}},{"type":"button","pins":{"OUT":"15"},"active":"low"},
                          {"type":"other","name":"TinyGPSPlus","gpio":["16","17"]}]}
"""
from __future__ import annotations

import json
import re
from collections import Counter

from kable.catalogue import BOARDS, PART_ORDER, PARTS

MAX_NAME = 40


class SpecError(ValueError):
    pass


def gpio_key(gpio: str) -> tuple[int, int]:
    return (1, int(gpio[1:])) if gpio.startswith("A") else (0, int(gpio))


def normal_gpio(board: str, value: object) -> str:
    """'4', 4, 'D4', 'GPIO4', 'A0', and 14-19 on an Uno all become the one name we use."""
    text = re.sub(r"^(?:GPIO_NUM_|GPIO|D)(?=\d)", "", str(value).strip().upper())
    if board == "arduino" and text.isdigit() and 14 <= int(text) <= 19:
        text = f"A{int(text) - 14}"
    if text not in BOARDS[board].gpios:
        raise SpecError(f"{value!r} is not a pin on {board}")
    return text


def _clean_other(board: str, part: dict) -> dict:
    gpio = part.get("gpio")
    if not isinstance(gpio, list) or not gpio:
        raise SpecError("'other' needs a list of gpio")
    name = re.sub(r"\s+", " ", str(part.get("name") or "module")).strip()[:MAX_NAME]
    return {"type": "other", "name": name, "gpio": sorted({normal_gpio(board, g) for g in gpio}, key=gpio_key)}


def _clean_part(board: str, part: object) -> dict:
    if not isinstance(part, dict):
        raise SpecError("part is not an object")
    kind = part.get("type")
    if kind == "other":
        return _clean_other(board, part)
    if not isinstance(kind, str) or kind not in PARTS:
        raise SpecError(f"unknown part type {kind!r}")
    known, pins = PARTS[kind], part.get("pins")
    if not isinstance(pins, dict) or not pins:
        raise SpecError(f"{kind} has no pins")
    extra = set(pins) - set(known.signals)
    missing = set(known.signals) - known.optional - set(pins)
    if extra or missing:
        raise SpecError(f"{kind}: unknown pins {sorted(extra)}, missing pins {sorted(missing)}")
    clean = {"type": kind, "pins": {p: normal_gpio(board, pins[p]) for p in known.signals if p in pins}}
    if len(set(clean["pins"].values())) != len(clean["pins"]):
        raise SpecError(f"{kind}: two signals share one gpio")
    if known.choice:
        name, allowed = known.choice
        if part.get(name) not in allowed:
            raise SpecError(f"{kind}: {name} must be one of {allowed}")
        clean[name] = part[name]
    return clean


def _order(part: dict) -> tuple:
    if part["type"] == "other":
        return (len(PART_ORDER), [gpio_key(g) for g in part["gpio"]], part["name"])
    choice = PARTS[part["type"]].choice
    return (PART_ORDER[part["type"]], [gpio_key(g) for g in part["pins"].values()], part[choice[0]] if choice else "")


def canonical(spec: object) -> dict:
    """Validate and put in the one fixed order. Raises SpecError."""
    if not isinstance(spec, dict) or not isinstance(spec.get("board"), str) or spec["board"] not in BOARDS:
        raise SpecError("board must be one of " + ", ".join(BOARDS))
    if not isinstance(spec.get("parts"), list):
        raise SpecError("parts must be a list")
    unique: list[dict] = []
    for part in sorted((_clean_part(spec["board"], p) for p in spec["parts"]), key=_order):
        if part not in unique:
            unique.append(part)
    return {"board": spec["board"], "parts": unique}


def dumps(spec: dict) -> str:
    return json.dumps(canonical(spec), ensure_ascii=False, separators=(",", ":"))


def _load(text: str) -> object:
    """The JSON in a model reply. Accepts a code fence or a think block before it, nothing looser.
    The opening <think> may be missing: with thinking on, the chat template writes it, not the model."""
    body = text.rsplit("</think>", 1)[-1].strip()
    body = re.sub(r"^```(?:json)?\s*|\s*```$", "", body)
    try:
        return json.loads(body)
    except (json.JSONDecodeError, RecursionError) as error:
        raise SpecError(f"not JSON: {error}") from error


def parse(text: str) -> dict:
    """Read a model reply strictly: one bad part makes the whole reply unusable."""
    return canonical(_load(text))


def _as_other(board: str, part: object) -> dict | None:
    """A part type outside the catalogue, read as 'other' the way the answer format asks for."""
    if not isinstance(part, dict) or not isinstance(part.get("type"), str) or part["type"] in PARTS or part["type"] == "other":
        return None
    pins = part.get("pins")
    if not isinstance(pins, dict) or not pins:
        return None
    try:
        return _clean_other(board, {"name": part["type"], "gpio": list(pins.values())})
    except SpecError:
        return None


def salvage(text: str) -> tuple[dict, list[str]]:
    """Read a model reply, keeping the good parts of one with a few bad ones.
    Returns the answer and a note for each part that was read as 'other' or left out."""
    data = _load(text)
    try:
        return canonical(data), []
    except SpecError:
        if not isinstance(data, dict) or not isinstance(data.get("board"), str) or data["board"] not in BOARDS \
                or not isinstance(data.get("parts"), list):
            raise
    board, kept, notes = data["board"], [], []
    for part in data["parts"]:
        try:
            kept.append(_clean_part(board, part))
            continue
        except SpecError as error:
            problem = str(error)
        other = _as_other(board, part)
        if other:
            kept.append(other)
            notes.append(f"The model named a part I don't know ({problem.removeprefix('unknown part type ')}), so it isn't drawn.")
        else:
            notes.append(f"I left out a part the model got wrong: {problem}.")
    return canonical({"board": board, "parts": kept}), notes


def used_gpios(spec: dict) -> set[str]:
    return {g for p in spec["parts"] for g in (p["gpio"] if p["type"] == "other" else p["pins"].values())}


# --- scoring ----------------------------------------------------------------

def _nameless(spec: dict) -> dict:
    """The free-text name of an 'other' module is not scored."""
    parts = [{**p, "name": "x"} if p["type"] == "other" else p for p in spec["parts"]]
    return canonical({**spec, "parts": parts})


def connections(spec: dict) -> Counter:
    found: Counter = Counter()
    for part in spec["parts"]:
        if part["type"] == "other":
            found.update(("other", "", g) for g in part["gpio"])
        else:
            found.update((part["type"], pin, g) for pin, g in part["pins"].items())
    return found


def score(gold: dict, predicted: dict | None) -> dict:
    """predicted is None when the reply was not a valid spec."""
    want = connections(gold)
    got = connections(predicted) if predicted else Counter()
    return {
        "valid": predicted is not None,
        "exact": predicted is not None and _nameless(gold) == _nameless(predicted),
        "gpios_exact": predicted is not None and used_gpios(gold) == used_gpios(predicted),
        "hit": sum((want & got).values()), "want": sum(want.values()), "got": sum(got.values()),
    }


def summary(scores: list[dict]) -> dict:
    count = len(scores)
    if not count:
        return {"n": 0}
    hit, want, got = (sum(s[k] for s in scores) for k in ("hit", "want", "got"))
    return {"n": count,
            **{k: round(100 * sum(s[k] for s in scores) / count, 1) for k in ("valid", "exact", "gpios_exact")},
            "connection_f1": round(200 * hit / (want + got), 1) if want + got else 100.0}
