"""Put parts and a style together into one sketch and its answer.

    python -m gen.sketch 5        # print a few
"""
from __future__ import annotations

import random
import re
import sys
import textwrap
from dataclasses import dataclass, field

from gen.snippets import I2C_OTHERS, OTHER_PIN_WORDS, OTHERS, SNIPPETS, SPI_OTHERS, Snippet
from gen.style import PART_WORDS, Style, in_case
from kable.catalogue import ANALOG, BOARDS, IN, PARTS
from kable.rules import ADC1, ADC2, INPUT_ONLY
from kable.spec import canonical

POPULAR = {"led": 9, "button": 7, "dht22": 5, "hcsr04": 5, "servo": 4, "buzzer": 5, "oled": 4, "lcd1602_i2c": 5,
           "potentiometer": 4, "relay": 4, "pir": 3, "ldr": 3, "rgb_led": 2, "keypad": 2, "neopixel": 2, "lcd1602": 2}
BIG = {"keypad", "seven_segment", "lcd1602", "lcd2004"}
# Parts whose code would look the same without a name, so bare numbers need a comment.
NEEDS_NAME = {"led", "button", "switch", "potentiometer", "relay", "pir", "ldr", "gas_sensor", "ntc", "buzzer", "other", "joystick"}
ESP32_PINS = {"2": 3, "4": 4, "5": 4, "12": 2, "13": 3, "14": 3, "15": 3, "16": 3, "17": 3, "18": 4, "19": 4, "21": 1, "22": 1,
              "23": 4, "25": 4, "26": 4, "27": 4, "32": 3, "33": 3, "34": 3, "35": 3, "36": 1, "39": 1, "0": 0.3, "1": 0.05,
              "3": 0.05, "6": 0.03, "7": 0.03, "8": 0.03, "9": 0.03, "10": 0.03, "11": 0.03}
TOKEN = re.compile(r"@([A-Za-z]\w*)")
PROJECTS = ["Smart home monitor", "Automatic plant watering", "Parking sensor", "Weather station", "Security alarm",
            "Traffic light", "Door lock system", "Final project", "Lab activity 3", "Thesis prototype", "Capstone project",
            "Smart trash bin", "Water level monitor", "Temperature logger", "Reaction game", "Activity 5"]


class NoPins(Exception):
    """Not enough free pins for this mix of parts."""


@dataclass
class Draft:
    includes: list[str] = field(default_factory=list)
    glob: list[str] = field(default_factory=list)
    funcs: list[str] = field(default_factory=list)
    setup: list[str] = field(default_factory=list)
    loop: list[str] = field(default_factory=list)
    parts: list[dict] = field(default_factory=list)


class Pins:
    """Hands out GPIOs that suit the job, with the odd poor choice as real people make."""

    def __init__(self, rng: random.Random, board: str) -> None:
        self.rng, self.board, self.used = rng, board, set()
        info = BOARDS[board]
        self.i2c, self.spi = dict(info.i2c), dict(info.spi)
        self.custom_i2c = self.custom_spi = False

    def take(self, way: str) -> str:
        if self.board == "arduino":
            analog = [f"A{n}" for n in range(6)]
            digital = [str(n) for n in range(2, 14)]
            pool = analog if way == ANALOG else digital * 4 + (analog[:4] if self.rng.random() < 0.2 else [])
            weights = None
        else:
            pool = list(ESP32_PINS)
            if way == ANALOG:
                pool = [p for p in pool if p in ADC1] * 5 + [p for p in pool if p in ADC2]
            elif way != IN and self.rng.random() > 0.01:
                pool = [p for p in pool if p not in INPUT_ONLY]
            weights = None if way == ANALOG else [ESP32_PINS[p] for p in pool]
        free = [(p, 1 if weights is None else w) for p, w in zip(pool, weights or pool) if p not in self.used]
        if not free:
            raise NoPins
        gpio = self.rng.choices([p for p, _ in free], [w for _, w in free])[0]
        self.used.add(gpio)
        return gpio

    def open_bus(self, name: str) -> dict[str, str]:
        bus = getattr(self, name)
        if set(bus.values()) <= self.used:
            return bus
        custom = self.board == "esp32" and self.rng.random() < 0.25
        if custom:
            bus = {pin: self.take("both") for pin in bus}
            setattr(self, name, bus)
            setattr(self, f"custom_{name}", True)
        elif set(bus.values()) & self.used:
            raise NoPins
        self.used |= set(bus.values())
        return bus


class Writer:
    def __init__(self, rng: random.Random, board: str) -> None:
        self.rng, self.board = rng, board
        self.style, self.pins, self.draft = Style(rng, board), Pins(rng, board), Draft()

    def _fill(self, text: str, names: dict[str, str]) -> str:
        def swap(match: re.Match) -> str:
            token = match.group(1)
            if token == "N":
                return str(self.rng.choice([5, 8, 10, 12, 16, 20, 25, 30, 50, 100, 150, 200, 250, 500, 1000, 2000]))
            if token not in names:    # @v, @vState, @fn, @obj
                base = {"obj": names["~obj"], "fn": names["~fn"]}.get(token) or names["~word"] + (token[1:] or "Value")
                names[token] = self.style.unique(base)
            return names[token]
        return TOKEN.sub(swap, text)

    def _local_names(self, kind: str, word: str) -> dict[str, str]:
        base = in_case((word or kind.replace("_", " ")).split(), "camel")
        objects = {"lcd1602_i2c": "lcd", "lcd2004_i2c": "lcd", "lcd1602": "lcd", "lcd2004": "lcd", "oled": "display", "ili9341": "tft",
                   "servo": "myServo", "mfrc522": "rfid", "keypad": "keypad", "ds1307": "rtc", "dht22": "dht", "neopixel": "strip"}
        return {"~obj": self.rng.choice([objects.get(kind, base + "Obj"), objects.get(kind, "my" + base[0].upper() + base[1:])]),
                "~fn": self.rng.choice(["update", "handle", "run", "do"]) + base[0].upper() + base[1:], "~word": base}

    def add(self, kind: str, snippet: Snippet, label: str) -> None:
        text = "\n".join((snippet.glob, snippet.func, snippet.setup, snippet.loop))
        tokens = [t for t in dict.fromkeys(TOKEN.findall(text)) if t.isupper() and t != "N"]
        word = self.rng.choice(PART_WORDS.get(kind, [""]))
        if kind == "other":
            word = label.split()[0].lower().replace("-", "")
        names, gpios = self._local_names(kind, word), {}
        if kind != "other":
            known = PARTS[kind]
            if known.bus and not (kind == "ili9341" and "MOSI" in tokens):
                bus = self.pins.open_bus(known.bus)
                gpios |= {p: bus[p] for p in known.signals if p in bus}
            if snippet.hidden:
                bus = self.pins.open_bus("spi")
                gpios |= {pin: bus[signal] for pin, signal in snippet.hidden.items()}
        for token in tokens:
            way = "both" if kind == "other" else PARTS[kind].signals[token][1]
            gpios[token] = self.pins.take(way)
            spoken = label if len(tokens) == 1 else f"{label} {token}" if kind != "other" else label
            spelled = OTHER_PIN_WORDS.get(label, ["data"])[int(token[1:]) - 1] if kind == "other" else token
            names[token] = self.style.pin(kind, word, spelled, gpios[token], spoken)
        if kind == "other":
            for bus_name, members in (("i2c", I2C_OTHERS), ("spi", SPI_OTHERS)):
                if label in members:
                    gpios |= self.pins.open_bus(bus_name)
            self.draft.parts.append({"type": "other", "name": label, "gpio": list(gpios.values())})
        else:
            self.draft.parts.append({"type": kind, "pins": gpios, **snippet.choice})
        self._write(kind, snippet, label, names)

    def _write(self, kind: str, snippet: Snippet, label: str, names: dict[str, str]) -> None:
        draft = self.draft
        draft.includes += [i for i in snippet.inc.split(",") if i and i not in draft.includes]
        blocks = {k: self._fill(getattr(snippet, k), names) for k in ("glob", "func", "setup", "loop")}
        must = kind in NEEDS_NAME and self.style.declare == "#"
        if must or self.rng.random() < self.style.comments * 0.4:
            where = "setup" if blocks["setup"] else "loop"
            blocks[where] = f"// {label}\n{blocks[where]}"
        if blocks["loop"] and self.rng.random() < 0.2:     # move the loop code into a helper
            helper = self.style.unique(names["~fn"] + "Task")
            blocks["func"] = (blocks["func"] + "\n\n" if blocks["func"] else "") + f"void {helper}() {{\n{textwrap.indent(blocks['loop'], '  ')}\n}}"
            blocks["loop"] = f"{helper}();"
        for target, key in ((draft.glob, "glob"), (draft.funcs, "func"), (draft.setup, "setup"), (draft.loop, "loop")):
            if blocks[key]:
                target.append(blocks[key].strip("\n"))

    def add_array(self, kind: str) -> None:
        """Several LEDs, buttons or relays kept in one array."""
        count, pin = self.rng.randint(2, 6), {"led": "A", "button": "OUT", "relay": "IN"}[kind]
        gpios = [self.pins.take(PARTS[kind].signals[pin][1]) for _ in range(count)]
        extra = {"active": "low"} if kind == "button" else {}
        self.draft.parts += [{"type": kind, "pins": {pin: g}, **extra} for g in gpios]
        name = self.style.unique(in_case([kind, "pins"], self.style.case))
        values = [self.style.pin_value(g) for g in gpios]
        mode = "INPUT_PULLUP" if kind == "button" else "OUTPUT"
        if self.rng.random() < 0.25:     # array of structs with a number that is not a pin
            rows = ", ".join(f"{{{v}, {self.rng.choice([100, 250, 300, 500, 1000])}}}" for v in values)
            kind_name = kind.capitalize()
            glob = f"struct {kind_name}Item {{\n  int pin;\n  int wait;\n}};\n{kind_name}Item {name}[] = {{{rows}}};"
            item = f"{name}[i].pin"
        else:
            glob = f"{self.rng.choice(['const int', 'int', 'byte', 'const uint8_t'])} {name}[] = {{{', '.join(values)}}};"
            item = f"{name}[i]"
        head = f"for (int i = 0; i < {count}; i++) {{\n"
        body = (f"  if (digitalRead({item}) == LOW) {{\n    Serial.println(i);\n  }}\n}}" if kind == "button" else
                f"  digitalWrite({item}, HIGH);\n  delay(200);\n  digitalWrite({item}, LOW);\n}}")
        self.draft.glob.append(glob)
        self.draft.setup.append(f"{head}  pinMode({item}, {mode});\n}}")
        self.draft.loop.append(head + body)

    def _buses(self) -> list[str]:
        lines = []
        if self.pins.custom_i2c:
            sda, scl = (self.pins.i2c[p] for p in ("SDA", "SCL"))
            if self.rng.random() < 0.5:
                self.draft.glob.insert(0, f"#define I2C_SDA {sda}\n#define I2C_SCL {scl}")
                sda, scl = "I2C_SDA", "I2C_SCL"
            lines.append(f"Wire.begin({sda}, {scl});")
        elif "Wire.h" in self.draft.includes and self.rng.random() < 0.6:
            lines.append("Wire.begin();")
        if self.pins.custom_spi:
            lines.append("SPI.begin({SCK}, {MISO}, {MOSI});".format(**self.pins.spi))
        elif "SPI.h" in self.draft.includes and self.rng.random() < 0.5:
            lines.append("SPI.begin();")
        return lines

    def _network(self) -> None:
        if self.board != "esp32" or self.rng.random() > 0.3:
            return
        self.draft.includes.insert(0, "WiFi.h")
        self.draft.glob.insert(0, 'const char* ssid = "Wokwi-GUEST";\nconst char* password = "";')
        self.draft.setup.append('WiFi.begin(ssid, password);\nwhile (WiFi.status() != WL_CONNECTED) {\n  delay(500);\n  Serial.print(".");\n}')
        if self.rng.random() < 0.4:
            self.draft.includes.append("PubSubClient.h")
            self.draft.glob.append('const char* mqtt_server = "broker.hivemq.com";\nconst int mqttPort = 1883;\nWiFiClient espClient;\nPubSubClient client(espClient);')
            self.draft.setup.append("client.setServer(mqtt_server, mqttPort);")
            self.draft.loop.append('client.loop();\nclient.publish("home/status", "ok");')

    def _distractors(self) -> None:
        """Numbers that look like pins but aren't."""
        options = ["const int THRESHOLD = {n};", "#define MAX_COUNT {n}", "int counter = {n};", "unsigned long interval = {n}000;",
                   "const int numReadings = {n};", "// #define OLD_SENSOR_PIN {n}", "//int lumangPin = {n};  // di na ginagamit", "float limit = {n}.5;"]
        for text in self.rng.sample(options, self.rng.choice([0, 0, 1, 1, 2, 3])):
            self.draft.glob.append(text.format(n=self.rng.randint(1, 39)))

    def finish(self) -> tuple[str, dict]:
        rng, draft, style = self.rng, self.draft, self.style
        self._network()
        self._distractors()
        baud = rng.choice([115200] * 4 + [9600]) if self.board == "esp32" else rng.choice([9600] * 4 + [115200])
        setup = [f"Serial.begin({baud});", *self._buses(), *draft.setup]
        rng.shuffle(draft.loop)
        if rng.random() < 0.6:
            draft.loop.append(f"delay({rng.choice([10, 50, 100, 500, 1000])});")
        includes = [f"#include <{i}>" for i in draft.includes]
        if rng.random() < 0.15:
            includes.insert(0, "#include <Arduino.h>")
        header = []
        if rng.random() < 0.35:
            header.append(f"// {rng.choice(PROJECTS)}" + rng.choice(["", "", " - ESP32" if self.board == "esp32" else " - Arduino Uno"]))
        glob = "\n".join(g for g in (style.declarations(), *draft.glob) if g)
        sections = ["\n".join(header + includes), glob]
        functions = "\n\n".join(draft.funcs)
        tail = [_function("setup", setup), _function("loop", draft.loop)]
        sections += [functions, *tail] if rng.random() < 0.6 else [*tail, functions]
        code = "\n\n".join(s for s in sections if s)
        return style.format(code) + "\n", canonical({"board": self.board, "parts": draft.parts})


def _function(name: str, lines: list[str]) -> str:
    return f"void {name}() {{\n{textwrap.indent(chr(10).join(lines), '  ')}\n}}"


def _pick_kinds(rng: random.Random, must: str | None) -> list[str]:
    count = rng.choices([1, 2, 3, 4, 5, 6], [14, 24, 26, 18, 12, 6])[0]
    names = [*SNIPPETS, "other"]
    weights = [POPULAR.get(n, 5 if n == "other" else 1) for n in names]
    kinds = ([must] if must else []) + rng.choices(names, weights, k=count)
    once = {k for k in kinds if k != "other" and (PARTS[k].bus or k in BIG)}   # two of these is rare and ambiguous
    result: list[str] = []
    for kind in kinds[:max(count, 1)]:
        if not (kind in result and (kind in once or kind == "other")):
            result.append(kind)
    lcds = [k for k in result if k.startswith("lcd")]
    return [k for k in result if k not in lcds[1:]]


def make(seed: str, must: str | None = None) -> tuple[str, dict]:
    """(sketch, answer). The same seed always gives the same row."""
    rng = random.Random(seed)
    while True:
        board = rng.choices(["esp32", "arduino"], [70, 30])[0]
        writer = Writer(rng, board)
        try:
            for kind in _pick_kinds(rng, must):
                if kind in ("led", "button", "relay") and rng.random() < 0.15:
                    writer.add_array(kind)
                elif kind == "other":
                    label, snippet = rng.choice([o for o in OTHERS if o[1].board in ("", board)])
                    writer.add(kind, snippet, label)
                else:
                    writer.add(kind, rng.choice([s for s in SNIPPETS[kind] if s.board in ("", board)]), _label(rng, kind))
            return writer.finish()
        except NoPins:
            continue


def _label(rng: random.Random, kind: str) -> str:
    plain = {"dht22": "DHT sensor", "ldr": "LDR", "gas_sensor": "gas sensor", "led": "LED", "button": "button", "encoder": "encoder",
             "stepper_driver": "A4988", "hx711": "load cell", "shift_register": "74HC595", "relay": "relay", "mfrc522": "RFID"}
    return plain.get(kind, PARTS[kind].label) if rng.random() < 0.8 else PARTS[kind].label


def main() -> None:
    for number in range(int(sys.argv[1]) if len(sys.argv) > 1 else 3):
        code, spec = make(f"demo-{number}")
        sys.stdout.write(f"{code}\n>>> {spec}\n{'=' * 80}\n")


if __name__ == "__main__":
    main()
