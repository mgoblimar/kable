"""Keep a real pair only when its diagram and its code tell the same story."""
from __future__ import annotations

import re

from kable.catalogue import BOARDS, PARTS
from kable.code_pins import CodePins, read_pins
from kable.rules import strip_comments
from kable.spec import canonical, used_gpios

# What the code must contain before we believe a bus part is really used.
BUS_EVIDENCE = {
    "mpu6050": r"MPU|0x68", "ds1307": r"RTC|DS1307|DS3231|0x68", "bmp180": r"BMP|0x77",
    "oled": r"SSD1306|SSD1309|SH110|U8G2|U8X8|u8g|OLED|0x3C", "lcd1602_i2c": r"LiquidCrystal|hd44780|\blcd\b|0x27",
    "lcd2004_i2c": r"LiquidCrystal|hd44780|\blcd\b|0x27", "sd_card": r"\bSD\b|SdFat|SD_MMC", "ili9341": r"ILI9341|TFT|ili9341|LovyanGFX|lgfx",
    "mfrc522": r"MFRC522|RC522|RFID",
}


class Mismatch(ValueError):
    pass


def _trim(part: dict, code: str, pins: CodePins, board: str) -> dict | None:
    """Drop what the code never mentions. None means the whole part is unused."""
    if part["type"] == "other":
        gpio = [g for g in part["gpio"] if g in pins.mentioned]
        if not gpio and set(part["gpio"]) & {*BOARDS[board].i2c.values(), *BOARDS[board].spi.values()}:
            raise Mismatch("unknown bus module")
        return {**part, "gpio": gpio} if gpio else None
    known = PARTS[part["type"]]
    if known.bus and not re.search(BUS_EVIDENCE[part["type"]], code):
        return None
    defaults = getattr(BOARDS[board], known.bus) if known.bus else {}
    if part["type"] == "max7219":
        defaults = {"DIN": BOARDS[board].spi["MOSI"], "CLK": BOARDS[board].spi["SCK"]}
    seen = {p: g for p, g in part["pins"].items() if g in pins.mentioned or defaults.get(p) == g}
    if not seen or (not known.bus and not set(seen) - set(defaults)):
        return None
    required = set(known.signals) - known.optional
    if required - set(seen):
        raise Mismatch(f"{part['type']}: code never mentions a pin it needs")
    if known.bus == "i2c" and any(defaults[p] != g and g not in pins.mentioned for p, g in seen.items()):
        raise Mismatch("I2C pins differ")
    return {**part, "pins": seen}


def reconcile(spec: dict, sketch: str) -> dict:
    """The answer a careful reader of the code could give. Raises Mismatch when there isn't one."""
    board, code = spec["board"], strip_comments(sketch)
    pins = read_pins(sketch, board)
    parts = [p for p in (_trim(p, code, pins, board) for p in spec["parts"]) if p]
    if not parts:
        raise Mismatch("no parts left")
    answer = canonical({"board": board, "parts": parts})
    if pins.driven - used_gpios(answer):
        raise Mismatch("code drives a pin with nothing on it")
    for part in answer["parts"]:
        if part["type"] == "button":
            mode = pins.modes.get(part["pins"]["OUT"], "")
            if (mode, part["active"]) in (("INPUT_PULLUP", "high"), ("INPUT_PULLDOWN", "low"), ("OUTPUT", "low"), ("OUTPUT", "high")):
                raise Mismatch("button can't work as drawn")
        if part["type"] in ("led", "buzzer", "relay"):
            if pins.modes.get(next(iter(part["pins"].values())), "").startswith("INPUT"):
                raise Mismatch(f"{part['type']} is read as an input")
    return answer
