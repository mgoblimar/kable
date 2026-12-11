"""Real Wokwi diagram.json -> spec, so human-made diagrams can be used as answers."""
from __future__ import annotations

import re

from kable.catalogue import PARTS, WOKWI_ALIASES, WOKWI_BOARDS
from kable.spec import SpecError, canonical

IGNORED = {"wokwi-text", "wokwi-logic-analyzer", "wokwi-ir-remote", "wokwi-wifi-ap", "wokwi-vcc", "wokwi-gnd",
           "wokwi-junction", "wokwi-resistor", "wokwi-breadboard", "wokwi-breadboard-half", "wokwi-breadboard-mini"}
BOARD_TYPE = re.compile(r"board-(esp|pi-|st|xiao|franz|wemos|aitewin|arduino|m5)|wokwi-(arduino|esp32|pi-pico|attiny|franz)")
VOLTS, GROUND = "#V", "#G"


class Unreadable(ValueError):
    """This diagram can't be turned into a trustworthy answer."""


# LCDs need a look at their attributes, so they are handled in _kind.
WOKWI_TO_TYPE = {p.wokwi: name for name, p in PARTS.items() if not name.startswith("lcd")} | WOKWI_ALIASES


class Nets:
    """Union-find over pins that are joined by wire."""

    def __init__(self) -> None:
        self.parent: dict[str, str] = {}

    def find(self, pin: str) -> str:
        self.parent.setdefault(pin, pin)
        while self.parent[pin] != pin:
            self.parent[pin] = self.parent[self.parent[pin]]
            pin = self.parent[pin]
        return pin

    def join(self, a: str, b: str) -> None:
        self.parent[self.find(a)] = self.find(b)

    def same(self, a: str, b: str) -> bool:
        return self.find(a) == self.find(b)


def _node(end: str, types: dict[str, str]) -> str:
    """One name for pins that are the same piece of metal."""
    part, _, pin = end.partition(":")
    kind = types.get(part, "")
    if kind.startswith(("wokwi-breadboard", "wokwi-pushbutton")):
        pin = pin.split(".")[0]
    elif kind == "wokwi-gnd" or (kind in WOKWI_BOARDS and pin.startswith("GND")):
        return GROUND
    elif kind == "wokwi-vcc" or (kind in WOKWI_BOARDS and re.match(r"3V3|3\.3V|5V|VIN|IOREF", pin)):
        return VOLTS
    elif kind == "wokwi-junction":
        pin = "J"
    return f"{part}:{pin}"


class Reader:
    def __init__(self, diagram: dict) -> None:
        parts = [p for p in diagram.get("parts", []) if isinstance(p, dict) and p.get("id") and p.get("type")]
        self.types = {p["id"]: p["type"] for p in parts}
        boards = [p["id"] for p in parts if BOARD_TYPE.match(p["type"])]
        if len(boards) != 1 or self.types[boards[0]] not in WOKWI_BOARDS:
            raise Unreadable("needs exactly one supported board")
        self.board_id = boards[0]
        self.board, self.pins = WOKWI_BOARDS[self.types[self.board_id]]
        self.parts = [p for p in parts if p["id"] != self.board_id]
        self.nets = Nets()
        for wire in diagram.get("connections", []):
            if isinstance(wire, list) and len(wire) >= 2 and all(isinstance(e, str) for e in wire[:2]):
                self.nets.join(_node(wire[0], self.types), _node(wire[1], self.types))
        if self.nets.same(GROUND, VOLTS):
            raise Unreadable("power and ground are shorted")
        self.resistors = [(f"{p['id']}:1", f"{p['id']}:2") for p in self.parts if p["type"] == "wokwi-resistor"]
        # Follow resistors in line with a signal, but not pull-ups or pull-downs.
        for a, b in self.resistors:
            if not any(self.nets.same(end, rail) for end in (a, b) for rail in (GROUND, VOLTS)):
                self.nets.join(a, b)
        self.on_net: dict[str, set[str]] = {}
        for pin, gpio in self.pins.items():
            self.on_net.setdefault(self.nets.find(f"{self.board_id}:{pin}"), set()).add(gpio)

    def gpio(self, part: dict, pin: str) -> str | None:
        found = self.on_net.get(self.nets.find(_node(f"{part['id']}:{pin}", self.types)), set())
        if len(found) > 1:
            raise Unreadable("one wire joins several GPIOs")
        return next(iter(found), None)

    def rail(self, part: dict, pin: str) -> str | None:
        """GROUND or VOLTS, directly or through one resistor."""
        node = _node(f"{part['id']}:{pin}", self.types)
        ends = [node]
        for a, b in self.resistors:
            if self.nets.same(a, node):
                ends.append(b)
            elif self.nets.same(b, node):
                ends.append(a)
        for end in ends:
            for rail in (GROUND, VOLTS):
                if self.nets.same(end, rail):
                    return rail
        return None


def _button(read: Reader, part: dict) -> dict | None:
    first, second = read.gpio(part, "1.l"), read.gpio(part, "2.l")
    if first and second:
        raise Unreadable("button between two GPIOs")
    if not first and not second:
        return None
    rail = read.rail(part, "2.l" if first else "1.l")
    if not rail:
        raise Unreadable("button goes nowhere")
    return {"type": "button", "pins": {"OUT": first or second}, "active": "low" if rail == GROUND else "high"}


def _two_ended(read: Reader, part: dict, kind: str) -> dict | None:
    """LED and buzzer: one end on a GPIO, the other on ground."""
    first, second = ("A", "C") if kind == "led" else ("2", "1")
    a, b = read.gpio(part, first), read.gpio(part, second)
    if not a and not b:
        return None
    if (a and b) or (kind == "led" and b) or read.rail(part, second if a else first) == VOLTS:
        raise Unreadable(f"{kind} is not wired GPIO to ground")
    return {"type": kind, "pins": {"A" if kind == "led" else "SIG": a or b}}


def _common(read: Reader, part: dict) -> str:
    for pin in ("COM", "COM.1", "COM.2"):
        rail = read.rail(part, pin)
        if rail:
            return "cathode" if rail == GROUND else "anode"
    named = (part.get("attrs") or {}).get("common") or "anode"   # Wokwi's own default
    if named not in ("anode", "cathode"):
        raise Unreadable("can't tell anode from cathode")
    return named


def _switch(read: Reader, part: dict) -> dict | None:
    """Normally the middle pin is the signal, but people also wire an outer pin."""
    found = [g for g in (read.gpio(part, p) for p in ("2", "1", "3")) if g]
    if len(set(found)) > 1:
        raise Unreadable("switch between two GPIOs")
    return {"type": "switch", "pins": {"OUT": found[0]}} if found else None


def _other(read: Reader, part: dict) -> dict | None:
    prefix, gpios = part["id"] + ":", set()
    for node in list(read.nets.parent):
        if node.startswith(prefix):
            gpios |= read.on_net.get(read.nets.find(node), set())
    name = re.sub(r"^(wokwi|board|chip)-", "", part["type"]).replace("-", " ")
    return {"type": "other", "name": name, "gpio": sorted(gpios)} if gpios else None


def _kind(part: dict) -> str | None:
    if part["type"] in ("wokwi-lcd1602", "wokwi-lcd2004"):
        i2c = (part.get("attrs") or {}).get("pins") == "i2c"
        return part["type"].removeprefix("wokwi-") + ("_i2c" if i2c else "")
    return WOKWI_TO_TYPE.get(part["type"])


def _pin_name(kind: str, part: dict, pin: str) -> str:
    if part["type"] == "wokwi-ssd1306":
        return {"SDA": "DATA", "SCL": "CLK"}[pin]
    return PARTS[kind].signals[pin][0]


def _read(read: Reader, part: dict) -> dict | None:
    kind = _kind(part)
    if not kind:
        return _other(read, part)
    if kind == "button":
        return _button(read, part)
    if kind in ("led", "buzzer"):
        return _two_ended(read, part, kind)
    if kind == "switch":
        return _switch(read, part)
    known = PARTS[kind]
    wired = {pin: read.gpio(part, _pin_name(kind, part, pin)) for pin in known.signals}
    pins = {pin: gpio for pin, gpio in wired.items() if gpio}
    if not pins or (known.chain_in and known.chain_in not in pins):
        return None   # unused, or fed by the unit before it in a chain
    return {"type": kind, "pins": pins, **({known.choice[0]: _common(read, part)} if known.choice else {})}


def read_diagram(diagram: dict) -> dict:
    """Raises Unreadable when the diagram is broken or ambiguous."""
    read = Reader(diagram)
    found = [_read(read, p) for p in read.parts if p["type"] not in IGNORED]
    parts = [p for p in found if p]
    busy = {g for p in parts if p["type"] not in ("led", "other") for g in p["pins"].values()}
    # An LED on a pin that already drives something else is only an indicator; the code can't show it.
    parts = [p for p in parts if not (p["type"] == "led" and p["pins"]["A"] in busy)]
    try:
        return canonical({"board": read.board, "parts": parts})
    except SpecError as error:
        raise Unreadable(str(error)) from error
