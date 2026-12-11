"""Read pins out of a sketch with plain rules. Used to check real pairs and as the no-AI baseline."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from kable.rules import strip_comments
from kable.spec import SpecError, normal_gpio

_TYPE = r"(?:(?:static|const|constexpr|volatile|unsigned|signed)\s+)*(?:int|byte|uint8_t|int8_t|uint16_t|uint32_t|short|long|char|gpio_num_t|auto|unsigned|size_t|PROGMEM)"
_DEFINE = re.compile(r"^[ \t]*#[ \t]*define[ \t]+(\w+)[ \t]+\(?([\w]+)\)?[ \t]*;?[ \t]*$", re.M)
_SCALARS = re.compile(rf"\b{_TYPE}\s+(?:const\s+)?((?:\w+\s*=\s*[^,;(){{}}]+,\s*)*\w+\s*=\s*[^,;(){{}}]+);")
_ARRAY = re.compile(rf"\b{_TYPE}\s+(?:const\s+)?(\w+)\s*\[[^\]]*\]\s*=\s*\{{([^{{}}]*)\}}")
_ENUM = re.compile(r"\benum\b[^{;]*\{([^}]*)\}")
_CALL = re.compile(
    r"\b(pinMode|digitalWrite|digitalRead|analogRead|analogReadMilliVolts|analogWrite|tone|noTone|ledcAttachPin|ledcAttach|pulseIn"
    r"|digitalPinToInterrupt|touchRead|dacWrite)\s*\(\s*([^,()]+)")
_MODE = re.compile(r"\bpinMode\s*\(\s*([^,()]+?)\s*,\s*(\w+)")


@dataclass
class CodePins:
    scalars: dict[str, str] = field(default_factory=dict)      # name -> gpio
    arrays: dict[str, list[str]] = field(default_factory=dict)  # name -> gpios
    driven: set[str] = field(default_factory=set)              # pins passed to pinMode, digitalWrite ...
    modes: dict[str, str] = field(default_factory=dict)        # gpio -> INPUT_PULLUP ...
    calls: dict[str, set[str]] = field(default_factory=dict)   # gpio -> function names
    mentioned: set[str] = field(default_factory=set)           # every number that could be a pin


def _gpio(board: str, text: str) -> str | None:
    text = re.sub(r"^\(\s*gpio_num_t\s*\)\s*", "", text.strip())
    if not re.fullmatch(r"(?:GPIO_NUM_|GPIO|D)?\d{1,2}|A\d{1,2}", text):
        return None
    if board == "esp32" and re.fullmatch(r"A\d{1,2}", text):
        esp32_analog = {"A0": "36", "A3": "39", "A4": "32", "A5": "33", "A6": "34", "A7": "35", "A10": "4", "A11": "0", "A12": "2",
                        "A13": "15", "A14": "13", "A15": "12", "A16": "14", "A17": "27", "A18": "25", "A19": "26"}
        return esp32_analog.get(text)
    try:
        return normal_gpio(board, text)
    except SpecError:
        return None


def _constants(code: str, board: str) -> tuple[dict[str, str], dict[str, list[str]]]:
    raw = dict(_DEFINE.findall(code))
    for group in _SCALARS.findall(code):
        for item in group.split(","):
            name, _, value = item.partition("=")
            raw.setdefault(name.strip(), value.strip())
    for body in _ENUM.findall(code):
        for item in body.split(","):
            name, has_value, value = item.partition("=")
            if has_value:
                raw.setdefault(name.strip(), value.strip())

    def resolve(text: str, depth: int = 0) -> str | None:
        found = _gpio(board, text)
        if found or depth > 5 or text.strip() not in raw:
            return found
        return resolve(raw[text.strip()], depth + 1)

    scalars = {name: gpio for name in raw if (gpio := resolve(name))}
    arrays = {}
    for name, body in _ARRAY.findall(code):
        values = [resolve(v) for v in body.split(",") if v.strip()]
        if values and all(values):
            arrays[name] = [v for v in values if v]
    return scalars, arrays


def read_pins(sketch: str, board: str) -> CodePins:
    code = strip_comments(sketch)
    scalars, arrays = _constants(code, board)
    found = CodePins(scalars, arrays)

    def pins_of(text: str) -> list[str]:
        text = re.sub(r"^\(\s*gpio_num_t\s*\)\s*", "", text.strip())
        single = _gpio(board, text) or scalars.get(re.split(r"::|\.", text)[-1])
        if single:
            return [single]
        return arrays.get(text.split("[")[0].strip(), []) if "[" in text else []

    for function, argument in _CALL.findall(code):
        for gpio in pins_of(argument):
            found.driven.add(gpio)
            found.calls.setdefault(gpio, set()).add(function)
    for argument, mode in _MODE.findall(code):
        for gpio in pins_of(argument):
            found.modes[gpio] = mode
    for word in re.findall(r"(?<![\w.])(?:GPIO_NUM_\d+|GPIO\d+|D\d+|A\d+|\d{1,2})(?![\w.])", code):
        gpio = _gpio(board, word)
        if gpio:
            found.mentioned.add(gpio)
    return found
