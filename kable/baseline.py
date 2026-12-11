"""The no-AI rival: library calls and pin names -> parts. The model has to beat this to be worth having."""
from __future__ import annotations

import re

from kable.catalogue import BOARDS, PARTS
from kable.code_pins import CodePins, _gpio, read_pins
from kable.rules import strip_comments
from kable.spec import SpecError, canonical

# type, pattern whose groups are pin arguments, the pins those groups fill
_NAME = r"\w+(?:\s*=\s*\w+)?"
CALLS: list[tuple[str, str, tuple[str, ...]]] = [
    ("dht22", rf"\bDHT\w*\s+{_NAME}\s*\(\s*([\w:.]+)\s*,", ("SDA",)),
    ("dht22", r"\.setup\(\s*([\w:.]+)\s*,\s*DHTesp", ("SDA",)),
    ("ds18b20", rf"\bOneWire\s+{_NAME}\s*\(\s*([\w:.]+)\s*\)", ("DQ",)),
    ("hcsr04", rf"\b(?:NewPing|Ultrasonic|HCSR04|UltraSonicDistanceSensor)\s+{_NAME}\s*\(\s*([\w:.]+)\s*,\s*([\w:.]+)", ("TRIG", "ECHO")),
    ("neopixel", rf"\bAdafruit_NeoPixel\s+{_NAME}\s*\(\s*[\w:.]+\s*,\s*([\w:.]+)", ("DIN",)),
    ("neopixel", r"addLeds\s*<\s*\w+\s*,\s*([\w:.]+)", ("DIN",)),
    ("ir_receiver", rf"\bIRrecv\s+{_NAME}\s*\(\s*([\w:.]+)", ("DAT",)),
    ("ir_receiver", r"\bIrReceiver\.begin\(\s*([\w:.]+)", ("DAT",)),
    ("tm1637", rf"\bTM1637\w*\s+{_NAME}\s*\(\s*([\w:.]+)\s*,\s*([\w:.]+)", ("CLK", "DIO")),
    ("stepper_driver", rf"\bAccelStepper\s+{_NAME}\s*\(\s*(?:1|AccelStepper::DRIVER|\w*DRIVER\w*)\s*,\s*([\w:.]+)\s*,\s*([\w:.]+)", ("STEP", "DIR")),
    ("max7219", rf"\bLedControl\s+{_NAME}\s*\(\s*([\w:.]+)\s*,\s*([\w:.]+)\s*,\s*([\w:.]+)", ("DIN", "CLK", "CS")),
    ("mfrc522", rf"\bMFRC522\s+{_NAME}\s*\(\s*([\w:.]+)\s*,\s*([\w:.]+)", ("CS", "RST")),
    ("ili9341", rf"\bAdafruit_ILI9341\s+{_NAME}\s*\(\s*([\w:.]+)\s*,\s*([\w:.]+)\s*,\s*([\w:.]+)\s*\)", ("CS", "DC", "RST")),
    ("ili9341", rf"\bAdafruit_ILI9341\s+{_NAME}\s*\(\s*([\w:.]+)\s*,\s*([\w:.]+)\s*\)", ("CS", "DC")),
    ("sd_card", r"\bSD\.begin\(\s*([\w:.]+)", ("CS",)),
    ("lcd1602", rf"\bLiquidCrystal\s+{_NAME}\s*\(\s*" + r"\s*,\s*".join([r"([\w:.]+)"] * 6) + r"\s*\)", ("RS", "E", "D4", "D5", "D6", "D7")),
]
I2C = [("oled", r"SSD1306|SH110\w"), ("mpu6050", r"\bMPU6050|Adafruit_MPU6050"), ("ds1307", r"RTC_DS1307|DS1307"), ("bmp180", r"BMP085|BMP180")]
# Pin name or nothing else to go on -> type, in order of preference.
OUTPUT_WORDS = [("buzzer", r"buz|speaker|piezo|beep|alarm"), ("relay", r"relay|rele|pump|fan|lamp|heater|valve"), ("led", r"led|light|lamp|red|green|yellow|blue")]
DIGITAL_WORDS = [("pir", r"pir|motion"), ("switch", r"slide|toggle|switch"), ("button", r"")]
ANALOG_WORDS = [("ldr", r"ldr|light|photo|lux"), ("gas_sensor", r"gas|mq|smoke"), ("ntc", r"ntc|therm|temp"), ("potentiometer", r"")]


class Guess:
    def __init__(self, sketch: str, board: str) -> None:
        self.board, self.code = board, strip_comments(sketch)
        self.pins: CodePins = read_pins(sketch, board)
        self.parts: list[dict] = []
        self.used: set[str] = set()

    def resolve(self, text: str) -> str | None:
        return _gpio(self.board, text) or self.pins.scalars.get(re.split(r"::|\.", text)[-1])

    def add(self, kind: str, pins: dict[str, str], **extra: str) -> None:
        part = {"type": kind, "pins": pins, **extra}
        try:
            canonical({"board": self.board, "parts": [part]})
        except SpecError:
            return
        self.parts.append(part)
        self.used |= set(pins.values())

    def named(self, pattern: str) -> list[str]:
        """GPIOs whose name matches, in the order they were declared."""
        return [g for name, g in self.pins.scalars.items() if re.search(pattern, name, re.I) and g not in self.used]

    def bus(self, name: str) -> dict[str, str]:
        bus = dict(getattr(BOARDS[self.board], name))
        start = re.search(r"\bWire\.begin\(\s*([\w:.]+)\s*,\s*([\w:.]+)" if name == "i2c" else
                          r"\bSPI\.begin\(\s*([\w:.]+)\s*,\s*([\w:.]+)\s*,\s*([\w:.]+)", self.code)
        for pin, text in zip(bus, start.groups() if start else ()):
            bus[pin] = self.resolve(text) or bus[pin]
        return bus

    def libraries(self) -> None:
        for kind, pattern, names in CALLS:
            for match in re.finditer(pattern, self.code):
                pins = {n: g for n, g in zip(names, map(self.resolve, match.groups())) if g}
                if PARTS[kind].bus:
                    pins = {p: g for p, g in self.bus("spi").items() if p in PARTS[kind].signals} | pins
                self.add(kind, pins)
        for kind, pattern in I2C:
            if re.search(pattern, self.code):
                self.add(kind, self.bus("i2c"))
        lcd = re.search(r"\bLiquidCrystal_I2C\s+\w+\s*\(\s*\w+\s*,\s*(\w+)", self.code)
        if lcd:
            wide = "20" in (lcd.group(1), *re.findall(rf"\b{lcd.group(1)}\b\s*=?\s*(\d+)", self.code)[:1])
            self.add("lcd2004_i2c" if wide else "lcd1602_i2c", self.bus("i2c"))
        rows, cols = (next((v for k, v in self.pins.arrays.items() if re.search(w, k, re.I)), []) for w in ("row", "col"))
        if "Keypad" in self.code and len(rows) == 4 and len(cols) in (3, 4):
            self.add("keypad", {f"R{i + 1}": g for i, g in enumerate(rows)} | {f"C{i + 1}": g for i, g in enumerate(cols)})
        scale = re.search(r"\.begin\(\s*([\w:.]+)\s*,\s*([\w:.]+)", self.code) if "HX711" in self.code else None
        if scale:
            self.add("hx711", {n: g for n, g in zip(("DT", "SCK"), map(self.resolve, scale.groups())) if g})
        shift = re.search(r"\bshiftOut\(\s*([\w:.]+)\s*,\s*([\w:.]+)", self.code)
        latch = self.named(r"latch|stcp|rclk")
        if shift and latch:
            data, clock = map(self.resolve, shift.groups())
            if data and clock:
                self.add("shift_register", {"DS": data, "SHCP": clock, "STCP": latch[0]})
        if re.search(r"#\s*include\s*<(?:ESP32)?Servo\.h>", self.code):
            for text in re.findall(r"\.attach\(\s*([\w:.]+)", self.code):
                gpio = self.resolve(text)
                if gpio:
                    self.add("servo", {"PWM": gpio})

    def groups(self) -> None:
        for trig, echo in zip(self.named(r"trig"), self.named(r"echo")):
            self.add("hcsr04", {"TRIG": trig, "ECHO": echo})
        colours = [self.named(rf"^(?:pin_?|rgb_?|led_?)*{c}") for c in (r"r(?:ed)?(?:_?pin|_?led)*$", r"g(?:reen)?(?:_?pin|_?led)*$", r"b(?:lue)?(?:_?pin|_?led)*$")]
        if all(colours) and not self.named(r"yellow"):
            self.add("rgb_led", {p: c[0] for p, c in zip("RGB", colours)}, common="cathode")
        clk, dt = self.named(r"clk"), self.named(r"(?:^|_|enc\w*)dt")
        if clk and dt:
            switch = self.named(r"sw")
            self.add("encoder", {"CLK": clk[0], "DT": dt[0], **({"SW": switch[0]} if switch else {})})
        x, y = self.named(r"joy.*x|vrx|horz|x_?pin"), self.named(r"joy.*y|vry|vert|y_?pin")
        if x and y:
            button = self.named(r"joy.*(?:sw|b)|sel")
            self.add("joystick", {"HORZ": x[0], "VERT": y[0], **({"SEL": button[0]} if button else {})})

    def single_pins(self) -> None:
        names: dict[str, str] = {}
        for name, gpio in [*self.pins.scalars.items(), *((k, g) for k, v in self.pins.arrays.items() for g in v)]:
            names[gpio] = names.get(gpio, "") + " " + name
        for gpio in sorted(self.pins.driven - self.used):
            mode, calls, name = self.pins.modes.get(gpio, ""), self.pins.calls.get(gpio, set()), names.get(gpio, "")
            if calls & {"analogRead", "analogReadMilliVolts"}:
                kind = next(k for k, words in ANALOG_WORDS if re.search(words, name, re.I))
            elif mode.startswith("INPUT") or "digitalRead" in calls:
                kind = next(k for k, words in DIGITAL_WORDS if re.search(words, name, re.I))
            elif calls & {"tone", "noTone"}:
                kind = "buzzer"
            else:
                kind = next((k for k, words in OUTPUT_WORDS if re.search(words, name, re.I)), "led")
            pin = next(iter(PARTS[kind].signals))
            self.add(kind, {pin: gpio}, **({"active": "low" if mode == "INPUT_PULLUP" else "high"} if kind == "button" else {}))


def guess(sketch: str, board: str) -> dict:
    found = Guess(sketch, board)
    found.libraries()
    found.groups()
    found.single_pins()
    return canonical({"board": board, "parts": found.parts})
