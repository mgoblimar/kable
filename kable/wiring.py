"""Spec -> Wokwi diagram.json. Everything the code can't say is decided here, by rule, and listed."""
from __future__ import annotations

from dataclasses import dataclass, field

from kable.catalogue import BOARDS, PARTS
from kable.spec import canonical

STRIP_PIXELS = 8
NO_PULL_UP = ("34", "35", "36", "39")
COLOURS = {"GND": "black", "3V3": "red", "5V": "orange", "SDA": "blue", "SCL": "gold"}
LED_COLOURS = ("red", "green", "blue", "yellow", "orange", "purple")


@dataclass
class Build:
    """Parts and wires being collected for one diagram."""
    board: str
    parts: list[dict] = field(default_factory=list)
    wires: list[tuple[str, str, str]] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)

    def add(self, kind: str, prefix: str, attrs: dict | None = None) -> str:
        name = f"{prefix}{1 + sum(p['id'].startswith(prefix) for p in self.parts)}"
        self.parts.append({"type": kind, "id": name, "attrs": dict(attrs or {})})
        return name

    def wire(self, start: str, end: str, colour: str = "green") -> None:
        self.wires.append((start, end, colour))

    def gpio(self, gpio: str) -> str:
        return f"board:{BOARDS[self.board].pin_of[gpio]}"

    def resistor(self, ohms: str) -> str:
        return self.add("wokwi-resistor", "res_", {"value": ohms})

    def power(self, pin: str, rail: str) -> None:
        """rail is GND, 3V3, 5V or LOGIC (the board's own signal voltage)."""
        board = BOARDS[self.board]
        if rail == "LOGIC":
            rail = "3V3" if self.board == "esp32" else "5V"
        if rail == "GND":
            used = sum(w[2] == COLOURS["GND"] for w in self.wires)
            self.wire(pin, f"board:{board.grounds[used % len(board.grounds)]}", COLOURS["GND"])
        else:
            self.wire(pin, f"board:{board.volts[rail]}", COLOURS[rail])

    def assume(self, text: str) -> None:
        if text not in self.assumptions:
            self.assumptions.append(text)


def _button(build: Build, part: dict, name: str) -> None:
    gpio, low = part["pins"]["OUT"], part["active"] == "low"
    build.wire(build.gpio(gpio), f"{name}:1.l")
    build.power(f"{name}:2.r", "GND" if low else "LOGIC")
    if low and not (build.board == "esp32" and gpio in NO_PULL_UP):
        build.assume("Buttons that read LOW when pressed rely on INPUT_PULLUP, so no resistor is drawn.")
        return
    pull = build.resistor("10000")
    build.wire(build.gpio(gpio), f"{pull}:1")
    build.power(f"{pull}:2", "LOGIC" if low else "GND")
    build.assume(f"10k pull-{'up' if low else 'down'} resistor added to the button on pin {gpio}.")


def _echo_divider(build: Build, name: str, gpio: str) -> None:
    top, bottom = build.resistor("1000"), build.resistor("2000")
    build.wire(f"{name}:ECHO", f"{top}:1")
    build.wire(f"{top}:2", build.gpio(gpio))
    build.wire(f"{top}:2", f"{bottom}:1")
    build.power(f"{bottom}:2", "GND")
    build.assume("HC-SR04 ECHO is 5 V, so a 1k/2k divider brings it down to 3.3 V for the ESP32.")


def _attrs(build: Build, part: dict) -> dict:
    kind = part["type"]
    attrs = dict(PARTS[kind].attrs)
    if "common" in part:
        attrs["common"] = part["common"]
    if kind == "led":
        attrs["color"] = LED_COLOURS[sum(p["type"] == "wokwi-led" for p in build.parts) % len(LED_COLOURS)]
    if kind == "seven_segment":
        attrs["digits"] = str(max(1, sum(p.startswith("DIG") for p in part["pins"])))
    if kind == "keypad":
        attrs["columns"] = "4" if "C4" in part["pins"] else "3"
    if kind == "neopixel":
        attrs["pixels"] = str(STRIP_PIXELS)
        build.assume(f"NeoPixels are drawn as a strip of {STRIP_PIXELS}; change the count to match yours.")
    return attrs


def _extras(build: Build, part: dict, name: str) -> None:
    """Wiring a part needs beyond its signals and its supply."""
    kind = part["type"]
    if "common" in part and not any(p.startswith("DIG") for p in part["pins"]):
        pin = "COM.1" if kind == "seven_segment" else "COM"
        build.power(f"{name}:{pin}", "LOGIC" if part["common"] == "anode" else "GND")
    if kind == "ds18b20":
        pull = build.resistor("4700")
        build.wire(build.gpio(part["pins"]["DQ"]), f"{pull}:1")
        build.power(f"{pull}:2", "LOGIC")
        build.assume("4.7k pull-up added to the DS18B20 data line.")
    if kind == "stepper_driver":
        motor = build.add("wokwi-stepper-motor", "motor_")
        for driver_pin, coil in (("2B", "A-"), ("2A", "A+"), ("1A", "B+"), ("1B", "B-")):
            build.wire(f"{name}:{driver_pin}", f"{motor}:{coil}")
        build.wire(f"{name}:RESET", f"{name}:SLEEP")
        build.assume("Motor power (VMOT, 8-35 V) is not drawn. Give the A4988 its own supply and join the grounds.")


def _known_part(build: Build, part: dict) -> None:
    known = PARTS[part["type"]]
    name = build.add(known.wokwi, part["type"] + "_", _attrs(build, part))
    if part["type"] == "button":
        _button(build, part, name)
        return
    for pin, gpio in part["pins"].items():
        wokwi_pin = f"{name}:{known.signals[pin][0]}"
        if pin == known.volts_out and build.board == "esp32":
            _echo_divider(build, name, gpio)
        elif known.series_ohms and not pin.startswith("DIG"):
            series = build.resistor(known.series_ohms)
            build.wire(build.gpio(gpio), f"{series}:1")
            build.wire(f"{series}:2", wokwi_pin)
            build.assume(f"{known.series_ohms} ohm resistors added in line with the LEDs.")
        else:
            build.wire(build.gpio(gpio), wokwi_pin, COLOURS.get(pin, "green") if known.bus == "i2c" else "green")
    for pin, rail in known.power.items():
        build.power(f"{name}:{pin}", rail)
    _extras(build, part, name)


def _layout(parts: list[dict]) -> list[dict]:
    """Resistors in a column beside the board, everything else in columns further out."""
    placed, part_y, resistor_y, column = [], 0, 0, 0
    for part in parts:
        if part["id"] == "board":
            spot = {"top": 0, "left": 0}
        elif part["type"] == "wokwi-resistor":
            spot = {"top": resistor_y, "left": 330}
            resistor_y += 30
        else:
            spot = {"top": part_y, "left": 460 + 330 * column}
            part_y += 190
            if part_y > 900:
                part_y, column = 0, column + 1
        placed.append({**part, **spot})
    return placed


def to_diagram(spec: dict) -> tuple[dict, list[str]]:
    """(Wokwi diagram.json as a dict, list of assumptions)."""
    spec = canonical(spec)
    build = Build(spec["board"])
    build.parts.append({"type": BOARDS[spec["board"]].wokwi, "id": "board", "attrs": {}})
    if spec["board"] == "arduino":
        build.assume("Drawn as an Arduino Uno. The code looks the same for a Nano.")
    for part in spec["parts"]:
        if part["type"] != "other":
            _known_part(build, part)
            continue
        pins = ", ".join(part["gpio"])
        build.add("wokwi-text", "note_", {"text": f"{part['name']}: pins {pins} (not drawn)"})
        build.assume(f"{part['name']} uses pins {pins} but Kable can't draw it. Check its own wiring guide.")
    wires = [[a, b, colour, []] for a, b, colour in build.wires]
    if spec["board"] == "esp32":
        wires = [["board:TX", "$serialMonitor:RX", "", []], ["board:RX", "$serialMonitor:TX", "", []], *wires]
    diagram = {"version": 1, "author": "Kable", "editor": "wokwi", "parts": _layout(build.parts), "connections": wires}
    return diagram, build.assumptions
