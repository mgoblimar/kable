"""Compare an answer with the code it came from. Catches most made-up and forgotten pins."""
from __future__ import annotations

from kable.catalogue import BOARDS
from kable.code_pins import read_pins
from kable.spec import gpio_key, used_gpios


def doubts(spec: dict, sketch: str) -> list[tuple[str, str]]:
    """(code, message) for every pin where the answer and the code disagree."""
    board, pins, used = BOARDS[spec["board"]], read_pins(sketch, spec["board"]), used_gpios(spec)
    seen = pins.mentioned | pins.driven | set(board.i2c.values()) | set(board.spi.values())
    prefix = "GPIO" if spec["board"] == "esp32" else "pin "
    found = [("D_NOT_IN_CODE", f"{prefix}{g} is in the diagram but I can't find it in the code.") for g in sorted(used - seen, key=gpio_key)]
    found += [("D_NOT_DRAWN", f"The code uses {prefix}{g} but nothing is drawn on it.") for g in sorted(pins.driven - used, key=gpio_key)]
    return found
