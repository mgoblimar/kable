"""How one imaginary author writes: names, pin declarations, comments, layout."""
from __future__ import annotations

import random
import re

# Words for each pin. {p} is the part's own word, picked once per part.
PART_WORDS: dict[str, list[str]] = {
    "led": ["led", "red led", "green led", "yellow led", "blue led", "status led", "alarm led", "led red", "led green",
            "indicator led", "wifi led", "ilaw", "warning led", "led 1", "led 2", "power led", "white led"],
    "rgb_led": ["", "", "rgb", "led", "rgb led"],
    "neopixel": ["neopixel", "led strip", "strip", "leds", "pixel", "ring", "ws2812"],
    "button": ["button", "btn", "push button", "reset button", "start button", "mode button", "stop button", "bell button",
               "pindutan", "btn up", "btn down", "button a", "select button", "door button"],
    "switch": ["switch", "slide switch", "mode switch", "toggle switch", "sw"],
    "potentiometer": ["pot", "potentiometer", "knob", "volume pot", "speed pot", "pot 1", "dial"],
    "joystick": ["joy", "joystick", "js", ""],
    "encoder": ["encoder", "enc", "rotary", ""],
    "keypad": [""],
    "buzzer": ["buzzer", "buzz", "speaker", "alarm buzzer", "piezo", "beeper"],
    "servo": ["servo", "servo motor", "door servo", "gate servo", "lock servo", "servo 1", "pan servo"],
    "relay": ["relay", "pump relay", "fan relay", "lamp relay", "relay 1", "relay 2", "heater relay", "lock relay", "relay module"],
    "stepper_driver": ["", "stepper", "motor", "x"],
    "dht22": ["dht", "dht data", "temp sensor", "dht 22", "humidity sensor"],
    "ds18b20": ["one wire bus", "ds18b20", "temp sensor", "one wire"],
    "hcsr04": ["", "", "ultrasonic", "sonar", "us", "front", "tank"],
    "pir": ["pir", "motion", "motion sensor", "pir sensor"],
    "ldr": ["ldr", "light sensor", "photoresistor", "light"],
    "ntc": ["ntc", "thermistor", "temp sensor", "temperature"],
    "gas_sensor": ["gas", "mq2", "smoke", "gas sensor", "mq 135"],
    "ir_receiver": ["ir", "ir receiver", "recv", "remote"],
    "hx711": ["loadcell", "hx711", "scale", ""],
    "tm1637": ["", "display", "tm1637"],
    "max7219": ["", "matrix", "max7219"],
    "lcd1602": ["", "lcd"], "lcd2004": ["", "lcd"],
    "seven_segment": ["", "seg"],
    "shift_register": [""],
    "sd_card": ["sd", "sd card", "chip select"],
    "ili9341": ["tft", "lcd", "display"],
    "mfrc522": ["", "rfid", "rc522"],
    "other": ["module", "sensor"],
}
# Words for the pin itself when a part has more than one.
PIN_WORDS: dict[str, list[str]] = {
    "R": ["red", "r"], "G": ["green", "g"], "B": ["blue", "b"],
    "HORZ": ["horz", "x", "vrx"], "VERT": ["vert", "y", "vry"], "SEL": ["sel", "sw", "button"],
    "CLK": ["clk"], "DT": ["dt", "dout"], "SW": ["sw", "button"],
    "STEP": ["step"], "DIR": ["dir"], "ENABLE": ["enable", "en"],
    "TRIG": ["trig", "trigger"], "ECHO": ["echo"],
    "AO": ["ao", "analog"], "DO": ["do", "digital"], "AOUT": ["aout", "analog"], "DOUT": ["dout", "digital"],
    "SCK": ["sck", "clk"], "DIO": ["dio"], "DIN": ["din", "data"], "CS": ["cs", "ss"], "DC": ["dc"], "RST": ["rst", "reset"],
    "MOSI": ["mosi"], "DS": ["data", "ds", "ser"], "SHCP": ["clock", "shcp", "srclk"], "STCP": ["latch", "stcp", "rclk"],
    "RS": ["rs"], "E": ["en", "e"],
}
SOLO = {"led", "neopixel", "button", "switch", "potentiometer", "buzzer", "servo", "relay", "dht22", "ds18b20", "pir", "ntc",
        "ir_receiver", "sd_card"}
CASES = ("camel", "upper", "snake", "pascal")
DECLARE = ("define", "const int", "int", "constexpr int", "const uint8_t", "static const int", "const byte", "#", "enum", "namespace", "struct")
DECLARE_WEIGHTS = (34, 22, 12, 3, 4, 1, 3, 10, 2, 2, 3)

ENGLISH = ["{label} pin", "{label}", "{label} connected to pin {gpio}", "pin for the {label}", "{label} -> GPIO{gpio}"]
TAGLISH = ["pin ng {label}", "dito nakakabit yung {label}", "{label} naka-connect sa pin {gpio}", "para sa {label}", "{label} pin, wag galawin"]


def in_case(words: list[str], case: str) -> str:
    words = [w for w in words if w]
    if case == "upper":
        return "_".join(words).upper()
    if case == "snake":
        return "_".join(words).lower()
    text = "".join(w.capitalize() for w in words)
    return text if case == "pascal" else text[0].lower() + text[1:]


class Style:
    def __init__(self, rng: random.Random, board: str) -> None:
        self.rng, self.board = rng, board
        self.declare = rng.choices(DECLARE, DECLARE_WEIGHTS)[0]   # "#" means bare numbers in the code
        self.case = "upper" if self.declare in ("define", "enum") and rng.random() < 0.8 else rng.choice(CASES)
        self.pin_word = rng.choice(["after", "after", "after", "before", "none"])
        self.comments = rng.choice([0.0, 0.2, 0.6, 1.0])
        self.taglish = rng.random() < 0.25
        self.indent = rng.choice(["  ", "  ", "    ", "\t"])
        self.next_line_brace = rng.random() < 0.15
        self.gpio_macro = board == "esp32" and rng.random() < 0.05
        self.taken: set[str] = set()
        self.declared: list[tuple[str, str, str]] = []     # name, value, comment

    def unique(self, name: str) -> str:
        candidate, count = name, 1
        while candidate.lower() in self.taken:
            count += 1
            candidate = f"{name}{count}" if not name[-1].isdigit() else f"{name}_{count}"
        self.taken.add(candidate.lower())
        return candidate

    def pin_value(self, gpio: str) -> str:
        if self.gpio_macro:
            return f"GPIO_NUM_{gpio}"
        if gpio.startswith("A") and self.rng.random() < 0.06:
            return str(14 + int(gpio[1:]))
        return gpio

    def pin_name(self, kind: str, part_word: str, pin: str) -> str:
        words = part_word.split()
        if kind not in SOLO:
            words += self.rng.choice(PIN_WORDS.get(pin, [pin.lower()])).split()
        short = len("".join(words)) < 3
        if self.pin_word == "after" or (short and self.pin_word == "none"):
            words = [*words, "pin"]
        elif self.pin_word == "before":
            words = ["pin", *words]
        return self.unique(in_case(words, self.case))

    def comment(self, label: str, gpio: str) -> str:
        if self.rng.random() >= self.comments:
            return ""
        text = self.rng.choice(TAGLISH if self.taglish else ENGLISH)
        return "  // " + text.format(label=label, gpio=gpio)

    def pin(self, kind: str, part_word: str, pin: str, gpio: str, label: str) -> str:
        """Declare the pin if this author does that, and return how the code refers to it."""
        if self.declare == "#":
            return self.pin_value(gpio)
        name = self.pin_name(kind, part_word, pin)
        self.declared.append((name, self.pin_value(gpio), self.comment(label, gpio)))
        return {"namespace": f"Pins::{name}", "struct": f"pins.{name}"}.get(self.declare, name)

    def declarations(self) -> str:
        pins = self.declared
        if not pins:
            return ""
        if self.declare == "define":
            return "\n".join(f"#define {n} {v}{c}" for n, v, c in pins)
        if self.declare == "enum":
            return "enum PinMap {\n" + "\n".join(f"  {n} = {v},{c}" for n, v, c in pins) + "\n};"
        if self.declare == "namespace":
            return "namespace Pins {\n" + "\n".join(f"  constexpr int {n} = {v};{c}" for n, v, c in pins) + "\n}"
        if self.declare == "struct":
            return "struct PinConfig {\n" + "\n".join(f"  const int {n} = {v};{c}" for n, v, c in pins) + "\n};\nPinConfig pins;"
        if self.rng.random() < 0.1 and not any(c for _, _, c in pins):
            return f"{self.declare} " + ", ".join(f"{n} = {v}" for n, v, _ in pins) + ";"
        return "\n".join(f"{self.declare} {n} = {v};{c}" for n, v, c in pins)

    def format(self, code: str) -> str:
        """Re-indent two-space code to this author's layout."""
        if self.next_line_brace:
            code = re.sub(r"^( *)((?:void|if|else|for|while)\b[^\n]*?) ?\{$", r"\1\2\n\1{", code, flags=re.M)
        if self.indent == "  ":
            return code
        return re.sub(r"^(?:  )+", lambda m: self.indent * (len(m.group()) // 2), code, flags=re.M)
