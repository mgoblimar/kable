"""Give a real sketch new pin numbers and change its answer to match.

Only numbers that sit where a pin is declared or passed to a pin function are touched. The result is
checked against the new answer, and thrown away if they don't agree.
"""
from __future__ import annotations

import random
import re

from kable.catalogue import ANALOG, BOARDS, IN, PARTS
from kable.code_pins import read_pins
from kable.reconcile import Mismatch, reconcile
from kable.rules import ADC1, ADC2, INPUT_ONLY
from kable.spec import canonical, used_gpios

_COMMENT = re.compile(r"//[^\n]*|/\*.*?\*/", re.S)
_PIN = r"(?:GPIO_NUM_|GPIO|D)?\d{1,2}|A\d"
# A declaration or call, with the part after it that may hold pin numbers.
_PLACES = [
    re.compile(rf"(#[ \t]*define[ \t]+\w+[ \t]+\(?)({_PIN})\b"),
    re.compile(rf"(\b(?:int|byte|uint8_t|short|gpio_num_t|char|auto)\s+(?:const\s+)?\w+\s*=\s*)({_PIN})(?=\s*[;,])"),
    re.compile(rf"(\b(?:pinMode|digitalWrite|digitalRead|analogRead|analogWrite|tone|noTone|ledcAttachPin|ledcAttach|pulseIn|digitalPinToInterrupt|attach)\s*\(\s*)({_PIN})(?=\s*[,)])"),
]
_LIST = re.compile(r"(\b(?:int|byte|uint8_t|short|char)\s+(?:const\s+)?\w*(?:[pP]in|PIN|[lL]ed|LED|[bB]utton|BUTTON|[rR]ow|[cC]ol)\w*\s*\[[^\]]*\]\s*=\s*\{)([^{}]*)(\})")
_OBJECT = re.compile(r"(\b(?:DHT|OneWire|NewPing|LiquidCrystal|TM1637Display|HX711|IRrecv|Servo|MFRC522|Ultrasonic)\s+\w+(?:\s*=\s*\w+)?\s*\()([^()]*)(\))")


def _pool(board: str, ways: set[str]) -> set[str]:
    if board == "arduino":
        return {f"A{n}" for n in range(4)} if ANALOG in ways else {str(n) for n in range(2, 14)}
    usable = set(BOARDS[board].gpios) - {"0", "1", "3", "6", "7", "8", "9", "10", "11"}
    if ANALOG in ways:
        return usable & (ADC1 | ADC2)
    return usable if ways == {IN} else usable - INPUT_ONLY


def _new_pins(spec: dict, rng: random.Random) -> dict[str, str]:
    """old gpio -> new gpio. Bus pins stay, because the code often leaves them to the library."""
    fixed = {*BOARDS[spec["board"]].i2c.values(), *BOARDS[spec["board"]].spi.values()}
    ways: dict[str, set[str]] = {}
    for part in spec["parts"]:
        if part["type"] == "other":
            fixed |= set(part["gpio"])
            continue
        if PARTS[part["type"]].bus:
            fixed |= {g for p, g in part["pins"].items() if p in ("SDA", "SCL", "SCK", "MOSI", "MISO")}
        for pin, gpio in part["pins"].items():
            ways.setdefault(gpio, set()).add(PARTS[part["type"]].signals[pin][1])
    moves, taken = {}, set(fixed)
    for gpio in sorted(set(ways) - fixed):
        free = sorted(_pool(spec["board"], ways[gpio]) - taken)
        if not free:
            return {}
        moves[gpio] = rng.choice(free)
        taken.add(moves[gpio])
    return moves


def _bare(text: str) -> str:
    return re.sub(r"^(?:GPIO_NUM_|GPIO|D)(?=\d)", "", text)


def _swap(text: str, moves: dict[str, str]) -> str:
    new = moves.get(_bare(text))
    if not new:
        return text
    prefix = text[:len(text) - len(_bare(text))]
    return new if new.startswith("A") else prefix + new


def remap(sketch: str, spec: dict, rng: random.Random) -> tuple[str, dict] | None:
    moves = _new_pins(spec, rng)
    if not moves:
        return None
    def in_list(match: re.Match) -> str:
        return match[1] + re.sub(rf"(?<![\w.])(?:{_PIN})(?![\w.])", lambda m: _swap(m[0], moves), match[2]) + match[3]
    def in_comment(match: re.Match) -> str:
        return re.sub(r"(?i)(\b(?:pin|gpio|d)[ _]*#?)(\d{1,2})\b", lambda m: m[1] + moves.get(m[2], m[2]), match[0])
    code = _COMMENT.sub(in_comment, sketch)
    for place in _PLACES:
        code = place.sub(lambda m: m[1] + _swap(m[2], moves), code)
    for group in (_LIST, _OBJECT):
        code = group.sub(in_list, code)
    parts = [p if p["type"] == "other" else {**p, "pins": {k: moves.get(g, g) for k, g in p["pins"].items()}} for p in spec["parts"]]
    answer = canonical({"board": spec["board"], "parts": parts})
    before, after = read_pins(sketch, spec["board"]), read_pins(code, spec["board"])
    moved = {moves.get(g, g) for g in before.driven}
    same_names = {n: moves.get(g, g) for n, g in before.scalars.items()}
    stale = (set(moves) - set(moves.values())) & (after.driven | set(after.scalars.values()) & used_gpios(spec))
    try:
        agrees = reconcile(answer, code) == answer
    except Mismatch:
        return None
    if not agrees or after.driven != moved or stale or any(after.scalars.get(n) != g for n, g in same_names.items()):
        return None
    return code, answer
