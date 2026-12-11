import random

import pytest

from gen.remap import remap
from gen.sketch import make
from kable.code_pins import read_pins
from kable.prompt import build_prompt, guess_board
from kable.reconcile import Mismatch, reconcile
from kable.spec import canonical, used_gpios
from tools.build_real import Seen, shingles

SKETCH = """
#include <DHT.h>
#define DHTPIN 4   // DHT22 on GPIO 4
const int ledPins[] = {16, 17};
const int BUTTON = 5, limit = 30;
DHT dht(DHTPIN, DHT22);
void setup() {
  for (int i = 0; i < 2; i++) pinMode(ledPins[i], OUTPUT);
  pinMode(BUTTON, INPUT_PULLUP);
}
void loop() { if (digitalRead(BUTTON) == LOW) digitalWrite(ledPins[0], HIGH); delay(5); }
"""
DHT, LEDS = {"type": "dht22", "pins": {"SDA": "4"}}, [{"type": "led", "pins": {"A": g}} for g in ("16", "17")]
BUTTON = {"type": "button", "pins": {"OUT": "5"}, "active": "low"}
SPEC = canonical({"board": "esp32", "parts": [DHT, *LEDS, BUTTON]})


def test_reads_pins():
    pins = read_pins(SKETCH, "esp32")
    assert pins.driven == {"5", "16", "17"}
    assert pins.scalars["DHTPIN"] == "4" and pins.arrays["ledPins"] == ["16", "17"]
    assert pins.modes["5"] == "INPUT_PULLUP"


def test_reconcile_keeps_a_matching_pair():
    assert reconcile(SPEC, SKETCH) == SPEC


def test_reconcile_removes_parts_the_code_never_uses():
    extra = canonical({"board": "esp32", "parts": [*SPEC["parts"], {"type": "servo", "pins": {"PWM": "27"}},
                                                   {"type": "oled", "pins": {"SDA": "21", "SCL": "22"}}]})
    assert reconcile(extra, SKETCH) == SPEC


def test_reconcile_rejects_disagreement():
    with pytest.raises(Mismatch):
        reconcile(canonical({"board": "esp32", "parts": [DHT, *LEDS]}), SKETCH)      # button in code, not in diagram
    with pytest.raises(Mismatch):
        reconcile(canonical({"board": "esp32", "parts": [DHT, *LEDS, {**BUTTON, "active": "high"}]}), SKETCH)


def test_remap_moves_code_and_answer_together():
    done = [remap(SKETCH, SPEC, random.Random(i)) for i in range(20)]
    assert all(done)
    code, answer = done[0]
    assert len({str(a) for _, a in done}) > 10
    assert reconcile(answer, code) == answer
    assert "delay(5)" in code
    new = next(p["pins"]["SDA"] for p in answer["parts"] if p["type"] == "dht22")
    assert f"#define DHTPIN {new}   // DHT22 on GPIO {new}" in code


def test_remap_on_generated_sketches_never_breaks_the_label():
    worked = 0
    for i in range(400):
        code, spec = make(f"remap-{i}")
        result = remap(code, spec, random.Random(i))
        if result:
            worked += 1
            pins = read_pins(result[0], spec["board"])
            assert pins.driven <= used_gpios(result[1]), result[0]
    assert worked > 100


def test_near_copies_are_found():
    seen = Seen()
    seen.add(shingles(SKETCH))
    assert seen.match(shingles(SKETCH.replace("delay(5)", "delay(900)") + "\n// my version")) == 0
    assert seen.match(shingles(make("unrelated")[0])) is None


def test_prompt_and_board_guess():
    assert "Board: esp32" in build_prompt(SKETCH, "esp32")
    with pytest.raises(ValueError):
        build_prompt(SKETCH, "pico")
    assert guess_board("#include <WiFi.h>") == "esp32"
    assert guess_board("int led = 13;") == "arduino"
