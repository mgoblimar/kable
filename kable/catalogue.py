"""What Kable knows about boards and parts.

Pin names were read from wokwi/wokwi-elements, wokwi/wokwi-boards and wokwi/wokwi-docs (2026-12-10).
"""
from __future__ import annotations

from dataclasses import dataclass, field

# --- boards -----------------------------------------------------------------

_ESP32_PLAIN = (0, 2, 4, 5, 12, 13, 14, 15, 16, 17, 18, 19, 21, 22, 23, 25, 26, 27, 32, 33, 34, 35)
_DEVKIT_C = {str(n): str(n) for n in _ESP32_PLAIN} | {
    "VP": "36", "VN": "39", "TX": "1", "RX": "3",
    "CLK": "6", "D0": "7", "D1": "8", "D2": "9", "D3": "10", "CMD": "11"}
_DEVKIT_V1 = {f"D{n}": str(n) for n in _ESP32_PLAIN} | {
    "VP": "36", "VN": "39", "TX0": "1", "RX0": "3", "RX2": "16", "TX2": "17"}
_UNO = {str(n): str(n) for n in range(14)} | {f"A{n}": f"A{n}" for n in range(6)} | {
    "A4.2": "A4", "A5.2": "A5"}

# Wokwi board type -> (our board name, {wokwi pin: gpio})
WOKWI_BOARDS = {
    "board-esp32-devkit-c-v4": ("esp32", _DEVKIT_C),
    "wokwi-esp32-devkit-v1": ("esp32", _DEVKIT_V1),
    "wokwi-arduino-uno": ("arduino", _UNO),
}


@dataclass(frozen=True)
class Board:
    wokwi: str
    gpios: tuple[str, ...]
    pin_of: dict[str, str]          # gpio -> wokwi pin
    grounds: tuple[str, ...]
    volts: dict[str, str]           # "3V3"/"5V" -> wokwi pin
    i2c: dict[str, str]
    spi: dict[str, str]


def _invert(pins: dict[str, str]) -> dict[str, str]:
    return {gpio: name for name, gpio in pins.items() if "." not in name}


BOARDS = {
    "esp32": Board("board-esp32-devkit-c-v4", tuple(sorted(_DEVKIT_C.values(), key=int)), _invert(_DEVKIT_C),
                   ("GND.1", "GND.2", "GND.3"), {"3V3": "3V3", "5V": "5V"},
                   {"SDA": "21", "SCL": "22"}, {"SCK": "18", "MISO": "19", "MOSI": "23"}),
    "arduino": Board("wokwi-arduino-uno", tuple(_invert(_UNO)), _invert(_UNO),
                     ("GND.1", "GND.2", "GND.3"), {"3V3": "3.3V", "5V": "5V"},
                     {"SDA": "A4", "SCL": "A5"}, {"SCK": "13", "MISO": "12", "MOSI": "11"}),
}

# --- parts ------------------------------------------------------------------

OUT, IN, BOTH, ANALOG = "out", "in", "both", "analog"   # seen from the board


@dataclass(frozen=True)
class Part:
    label: str
    wokwi: str
    signals: dict[str, tuple[str, str]]      # our pin -> (wokwi pin, direction)
    power: dict[str, str] = field(default_factory=dict)   # wokwi pin -> GND | 3V3 | 5V | LOGIC
    optional: frozenset[str] = frozenset()
    attrs: dict[str, str] = field(default_factory=dict)
    choice: tuple[str, tuple[str, ...]] | None = None     # extra spec field and its allowed values
    series_ohms: str = ""                    # resistor in line with each signal (except choice/common pins)
    chain_in: str = ""                       # pin that is fed by the previous unit when chained
    bus: str = ""                            # "i2c" or "spi"
    any_of: bool = False                     # all pins optional, at least one needed
    volts_out: str = ""                      # pin that drives 5 V back into the board


def _same(direction: str, *pins: str) -> dict[str, tuple[str, str]]:
    return {p: (p, direction) for p in pins}


_VG = {"VCC": "LOGIC", "GND": "GND"}
_VG5 = {"VCC": "5V", "GND": "GND"}
_I2C = _same(BOTH, "SDA", "SCL")
_LCD = {p: (p, OUT) for p in ("RS", "E", "D4", "D5", "D6", "D7")}
_LCD_POWER = {"VSS": "GND", "VDD": "5V", "V0": "GND", "RW": "GND", "A": "5V", "K": "GND"}
_SEGMENTS = ("A", "B", "C", "D", "E", "F", "G", "DP")
_DIGITS = ("DIG1", "DIG2", "DIG3", "DIG4")
_COMMON = ("common", ("anode", "cathode"))


def _analog_digital(label: str, wokwi: str, analog: str, digital: str) -> Part:
    return Part(label, wokwi, {analog: (analog, ANALOG), digital: (digital, IN)}, _VG,
                optional=frozenset({analog, digital}), any_of=True)


PARTS: dict[str, Part] = {
    "led": Part("LED", "wokwi-led", {"A": ("A", OUT)}, {"C": "GND"}, series_ohms="220"),
    "rgb_led": Part("RGB LED", "wokwi-rgb-led", _same(OUT, "R", "G", "B"), choice=_COMMON, series_ohms="220"),
    "neopixel": Part("NeoPixel strip", "wokwi-led-strip", {"DIN": ("DIN", OUT)},
                     {"VDD": "5V", "VSS": "GND"}, chain_in="DIN"),
    "button": Part("Push button", "wokwi-pushbutton", {"OUT": ("1.l", IN)}, choice=("active", ("low", "high"))),
    "switch": Part("Slide switch", "wokwi-slide-switch", {"OUT": ("2", IN)}, {"1": "GND", "3": "LOGIC"}),
    "potentiometer": Part("Potentiometer", "wokwi-potentiometer", {"SIG": ("SIG", ANALOG)}, _VG),
    "joystick": Part("Joystick", "wokwi-analog-joystick",
                     {"HORZ": ("HORZ", ANALOG), "VERT": ("VERT", ANALOG), "SEL": ("SEL", IN)}, _VG,
                     optional=frozenset({"HORZ", "VERT", "SEL"}), any_of=True),
    "encoder": Part("Rotary encoder (KY-040)", "wokwi-ky-040", _same(IN, "CLK", "DT", "SW"), _VG,
                    optional=frozenset({"SW"})),
    "keypad": Part("Membrane keypad", "wokwi-membrane-keypad",
                   _same(BOTH, "R1", "R2", "R3", "R4", "C1", "C2", "C3", "C4"), optional=frozenset({"C4"})),
    "buzzer": Part("Buzzer", "wokwi-buzzer", {"SIG": ("2", OUT)}, {"1": "GND"}),
    "servo": Part("Servo", "wokwi-servo", {"PWM": ("PWM", OUT)}, {"V+": "5V", "GND": "GND"}),
    "relay": Part("Relay module", "wokwi-relay-module", {"IN": ("IN", OUT)}, _VG5),
    "stepper_driver": Part("A4988 stepper driver", "wokwi-a4988", _same(OUT, "STEP", "DIR", "ENABLE"),
                           {"VDD": "LOGIC", "GND": "GND"}, optional=frozenset({"ENABLE"})),
    "dht22": Part("DHT22 / DHT11", "wokwi-dht22", {"SDA": ("SDA", BOTH)}, _VG),
    "ds18b20": Part("DS18B20", "board-ds18b20", {"DQ": ("DQ", BOTH)}, _VG),
    "hcsr04": Part("HC-SR04", "wokwi-hc-sr04", {"TRIG": ("TRIG", OUT), "ECHO": ("ECHO", IN)}, _VG5,
                   volts_out="ECHO"),
    "pir": Part("PIR motion sensor", "wokwi-pir-motion-sensor", {"OUT": ("OUT", IN)}, _VG5),
    "ldr": _analog_digital("Light sensor (LDR)", "wokwi-photoresistor-sensor", "AO", "DO"),
    "ntc": Part("NTC temperature sensor", "wokwi-ntc-temperature-sensor", {"OUT": ("OUT", ANALOG)}, _VG),
    "gas_sensor": _analog_digital("Gas sensor (MQ)", "wokwi-gas-sensor", "AOUT", "DOUT"),
    "ir_receiver": Part("IR receiver", "wokwi-ir-receiver", {"DAT": ("DAT", IN)}, _VG),
    "hx711": Part("HX711 load cell", "wokwi-hx711", {"DT": ("DT", IN), "SCK": ("SCK", OUT)}, _VG),
    "mpu6050": Part("MPU6050", "wokwi-mpu6050", _I2C, _VG, bus="i2c"),
    "ds1307": Part("DS1307 clock", "wokwi-ds1307", _I2C, {"5V": "5V", "GND": "GND"}, bus="i2c"),
    "bmp180": Part("BMP180", "board-bmp180", _I2C, _VG, bus="i2c"),
    "oled": Part("OLED (SSD1306)", "board-ssd1306", _I2C, _VG, bus="i2c"),
    "lcd1602_i2c": Part("LCD 16x2 (I2C)", "wokwi-lcd1602", _I2C, _VG5, attrs={"pins": "i2c"}, bus="i2c"),
    "lcd2004_i2c": Part("LCD 20x4 (I2C)", "wokwi-lcd2004", _I2C, _VG5, attrs={"pins": "i2c"}, bus="i2c"),
    "lcd1602": Part("LCD 16x2", "wokwi-lcd1602", _LCD, _LCD_POWER, attrs={"pins": "full"}),
    "lcd2004": Part("LCD 20x4", "wokwi-lcd2004", _LCD, _LCD_POWER, attrs={"pins": "full"}),
    "tm1637": Part("TM1637 display", "wokwi-tm1637-7segment", {"CLK": ("CLK", OUT), "DIO": ("DIO", BOTH)}, _VG),
    "max7219": Part("MAX7219 LED matrix", "wokwi-max7219-matrix", _same(OUT, "DIN", "CS", "CLK"),
                    {"V+": "5V", "GND": "GND"}, chain_in="DIN"),
    "seven_segment": Part("7-segment display", "wokwi-7segment", _same(OUT, *_SEGMENTS, *_DIGITS),
                          optional=frozenset({"DP", *_DIGITS}), choice=_COMMON, series_ohms="220"),
    "shift_register": Part("74HC595", "wokwi-74hc595", _same(OUT, "DS", "SHCP", "STCP"),
                           {"VCC": "LOGIC", "MR": "LOGIC", "GND": "GND", "OE": "GND"}, chain_in="DS"),
    "sd_card": Part("microSD card", "wokwi-microsd-card",
                    {"CS": ("CS", OUT), "SCK": ("SCK", OUT), "MOSI": ("DI", OUT), "MISO": ("DO", IN)}, _VG,
                    bus="spi"),
    "ili9341": Part("ILI9341 TFT", "wokwi-ili9341",
                    {"CS": ("CS", OUT), "DC": ("D/C", OUT), "RST": ("RST", OUT), "SCK": ("SCK", OUT),
                     "MOSI": ("MOSI", OUT)},
                    {"VCC": "LOGIC", "GND": "GND", "LED": "LOGIC"}, optional=frozenset({"RST"}), bus="spi"),
    "mfrc522": Part("MFRC522 RFID reader", "board-mfrc522",
                    {"CS": ("SDA", OUT), "RST": ("RST", OUT), "SCK": ("SCK", OUT), "MOSI": ("MOSI", OUT),
                     "MISO": ("MISO", IN)},
                    {"3.3V": "3V3", "GND": "GND"}, optional=frozenset({"RST"}), bus="spi"),
}
PART_ORDER = {name: i for i, name in enumerate(PARTS)}

# Other Wokwi parts that look the same from the code's side.
WOKWI_ALIASES = {
    "wokwi-pushbutton-6mm": "button", "wokwi-slide-potentiometer": "potentiometer",
    "wokwi-neopixel": "neopixel", "wokwi-led-ring": "neopixel", "wokwi-led-matrix": "neopixel",
    "wokwi-neopixel-canvas": "neopixel", "wokwi-neopixel-matrix": "neopixel",
    "wokwi-dht11": "dht22", "wokwi-ds18b20": "ds18b20", "wokwi-ssd1306": "oled", "wokwi-sh1107": "oled",
    "board-grove-oled-sh1107": "oled", "wokwi-tm1637-7segment": "tm1637",
    "board-ili9341-cap-touch": "ili9341", "wokwi-drv8825": "stepper_driver",
}
