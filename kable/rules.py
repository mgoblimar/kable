"""Pin warnings worked out from the spec and the sketch. No model involved."""
from __future__ import annotations

import re
from collections import defaultdict

from kable.catalogue import ANALOG, BOTH, OUT, PARTS
from kable.spec import canonical

FLASH = {"6", "7", "8", "9", "10", "11"}
INPUT_ONLY = {"34", "35", "36", "39"}
STRAPPING = {"0", "2", "5", "12", "15"}
ADC1 = {"32", "33", "34", "35", "36", "39"}
ADC2 = {"0", "2", "4", "12", "13", "14", "15", "25", "26", "27"}
SHARED_PINS = {"SDA", "SCL", "SCK", "MOSI", "MISO"}
WIFI = re.compile(r"\bWiFi\w*|\besp_now\w*|\bBlynk\w*")


def strip_comments(code: str) -> str:
    """Remove comments but leave strings alone."""
    return re.sub(r'("(?:\\.|[^"\\\n])*")|//[^\n]*|/\*.*?\*/', lambda m: m.group(1) or " ", code, flags=re.S)


def _uses(spec: dict) -> list[tuple[str, str, str, str]]:
    """(gpio, direction, part label, pin name). Unknown modules have no direction."""
    known = [(gpio, PARTS[p["type"]].signals[pin][1], PARTS[p["type"]].label, pin)
             for p in spec["parts"] if p["type"] != "other" for pin, gpio in p["pins"].items()]
    return known + [(gpio, "", p["name"], "") for p in spec["parts"] if p["type"] == "other" for gpio in p["gpio"]]


def _esp32(gpio: str, way: str, where: str, wifi: bool) -> list[tuple[str, str]]:
    found = []
    if gpio in FLASH:
        found.append(("E_FLASH_PIN", f"{where}: this pin runs the flash chip. The board will crash or not boot."))
    if gpio in INPUT_ONLY and way in (OUT, BOTH):
        found.append(("E_INPUT_ONLY", f"{where}: this pin can only read, it can't drive anything."))
    if way == ANALOG and gpio not in ADC1 | ADC2:
        found.append(("E_NOT_ANALOG", f"{where}: this pin can't do analogRead."))
    if way == ANALOG and gpio in ADC2 and wifi:
        found.append(("W_ADC2_WIFI", f"{where}: analogRead fails here while Wi-Fi is on. Use GPIO 32-39."))
    if gpio in STRAPPING:
        found.append(("W_STRAPPING", f"{where}: this pin is read at boot. If uploads or startup fail, move it."))
    if gpio in ("1", "3"):
        found.append(("W_SERIAL", f"{where}: this pin is shared with USB serial."))
    return found


def _arduino(gpio: str, way: str, where: str, serial: bool) -> list[tuple[str, str]]:
    if way == ANALOG and not gpio.startswith("A"):
        return [("E_NOT_ANALOG", f"{where}: only A0-A5 can do analogRead.")]
    if gpio in ("0", "1") and serial:
        return [("W_SERIAL", f"{where}: this pin is shared with USB serial.")]
    return []


def warnings(spec: dict, sketch: str = "") -> list[tuple[str, str]]:
    """List of (code, message)."""
    spec, code = canonical(spec), strip_comments(sketch)
    wifi, serial = bool(WIFI.search(code)), "Serial.begin" in code
    found, owners = [], defaultdict(list)
    for gpio, way, label, pin in _uses(spec):
        where = f"{label} {pin}".strip() + f" on pin {gpio}"
        found += _esp32(gpio, way, where, wifi) if spec["board"] == "esp32" else _arduino(gpio, way, where, serial)
        if pin not in SHARED_PINS:
            owners[gpio].append(f"{label} {pin}".strip())
    for gpio, names in owners.items():
        if len(names) > 1:
            found.append(("W_SHARED_PIN", f"Pin {gpio} is used by {' and '.join(names)}."))
    kinds = [p["type"] for p in spec["parts"]]
    if kinds.count("servo") > 1 or "neopixel" in kinds:
        found.append(("W_POWER", "Several servos or many NeoPixels draw more than USB gives. "
                                 "Use a separate 5 V supply and join the grounds."))
    return found
