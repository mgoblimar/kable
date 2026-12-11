"""The exact text the model sees. Training and use must match, so both import this."""
from __future__ import annotations

import re

from kable.catalogue import BOARDS

INSTRUCTION = ("List every part this Arduino sketch uses and the GPIO on each signal. "
               "Reply with Kable JSON only.")
MAX_SKETCH_CHARS = 16_000
ESP32_HINTS = re.compile(r"\bWiFi\b|ESP32|esp_|ledc|GPIO_NUM_|BluetoothSerial|HardwareSerial|analogReadMilliVolts|SERIAL_8N1|Preferences\.h"
                         r"|INPUT_PULLDOWN|DHTesp|BLEDevice|xTaskCreate|\btouchRead\b")


def build_prompt(sketch: str, board: str) -> str:
    if board not in BOARDS:
        raise ValueError(f"board must be one of {', '.join(BOARDS)}")
    return f"{INSTRUCTION}\nBoard: {board}\n\n{sketch.strip()}"


def format_guide(examples: list[tuple[str, str]]) -> str:
    """The answer format spelled out, for testing models that were never trained on it."""
    from kable.catalogue import PARTS

    lines = ["Answer format: {\"board\": ..., \"parts\": [...]}. Each part is {\"type\": T, \"pins\": {SIGNAL: \"GPIO\"}}.",
             "GPIOs are strings: \"4\" on ESP32, \"7\" or \"A0\" on Arduino. Bus parts list their I2C or SPI pins too.",
             "Modules not in this list: {\"type\": \"other\", \"name\": ..., \"gpio\": [...]}. Types and signals:"]
    for name, part in PARTS.items():
        signals = ", ".join(f"{s}{'?' if s in part.optional else ''}" for s in part.signals)
        extra = f"; \"{part.choice[0]}\": {' or '.join(part.choice[1])}" if part.choice else ""
        lines.append(f"- {name}: {signals}{extra}")
    for number, (prompt, answer) in enumerate(examples, 1):
        lines += [f"\nExample {number}:\n{prompt}", f"Answer: {answer}"]
    return "\n".join(lines)


def guess_board(sketch: str) -> str:
    """Only used when the person doesn't say which board they have."""
    pins = [int(n) for n in re.findall(r"(?:#define\s+\w+\s+|=\s*|pinMode\(\s*)(\d{1,2})\b", sketch)]
    return "esp32" if ESP32_HINTS.search(sketch) or any(20 < p < 40 for p in pins) else "arduino"
