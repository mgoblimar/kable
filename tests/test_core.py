import json
import subprocess
from pathlib import Path

import pytest

from kable import rules
from kable import spec as S
from kable.catalogue import BOARDS, PARTS
from kable.read_wokwi import Unreadable, read_diagram
from kable.wiring import to_diagram

LINT = Path(__file__).resolve().parent.parent / "tools" / "lint"
ESP32_POOL = ["4", "13", "14", "16", "17", "18", "19", "23", "25", "26", "27", "32"]


def sample(kind, board, optional, choice):
    part = PARTS[kind]
    pool = iter(ESP32_POOL if board == "esp32" else [str(n) for n in range(2, 14)])
    names = [p for p in part.signals if optional or p not in part.optional] or list(part.signals)[:1]
    made = {"type": kind, "pins": {p: next(pool) for p in names}}
    if part.choice:
        made[part.choice[0]] = part.choice[1][choice]
    return {"board": board, "parts": [made]}


ALL = [sample(k, b, o, c) for k in PARTS for b in BOARDS for o in (True, False)
       for c in ((0, 1) if PARTS[k].choice else (0,))]


@pytest.mark.parametrize("spec", ALL, ids=lambda s: f"{s['board']}-{s['parts'][0]['type']}")
def test_every_part_survives_spec_to_diagram_to_spec(spec):
    assert read_diagram(to_diagram(spec)[0]) == S.canonical(spec)


def test_wokwi_linter_accepts_every_part():
    if not (LINT / "node_modules").exists():
        pytest.skip("run npm install in tools/lint")
    lines = "\n".join(json.dumps(to_diagram(s)[0]) for s in ALL)
    out = subprocess.run(["node", "lint.mjs"], cwd=LINT, input=lines, capture_output=True, encoding="utf-8", check=True)
    issues = [json.loads(line) for line in out.stdout.splitlines()]
    assert len(issues) == len(ALL)
    bad = {f"{s['parts'][0]['type']}: {i}" for s, found in zip(ALL, issues) for i in found if not i.startswith("info")}
    assert not bad


def test_parse_accepts_fences_and_rejects_junk():
    text = '{"board":"esp32","parts":[{"type":"led","pins":{"A":"GPIO4"}}]}'
    assert S.parse(f"```json\n{text}\n```")["parts"][0]["pins"] == {"A": "4"}
    for bad in ("", "hello", "[]", '{"board":"esp32"}', '{"board":["x"],"parts":[]}',
                '{"board":"esp32","parts":[{"type":"led","pins":{"A":"99"}}]}',
                '{"board":"esp32","parts":[{"type":"laser","pins":{"A":"4"}}]}',
                '{"board":"esp32","parts":[{"type":"hcsr04","pins":{"TRIG":"4"}}]}'):
        with pytest.raises(S.SpecError):
            S.parse(bad)


def test_parse_skips_reasoning_with_or_without_the_opening_tag():
    text = '{"board":"esp32","parts":[{"type":"led","pins":{"A":"4"}}]}'
    for reply in (f"<think>\nLED on 4.\n</think>\n\n{text}", f"LED on 4.\n</think>\n\n{text}"):
        assert S.parse(reply)["parts"][0]["pins"] == {"A": "4"}
    with pytest.raises(S.SpecError):
        S.parse(f"LED on 4. {text}")


def test_salvage_keeps_good_parts_and_reads_unknown_types_as_other():
    reply = json.dumps({"board": "esp32", "parts": [
        {"type": "led", "pins": {"A": "4"}},
        {"type": "max30102", "pins": {"SDA": "21", "SCL": "22"}},
        {"type": "ldr", "pins": {"AO": "A0"}}]})
    spec, notes = S.salvage(reply)
    assert spec["parts"] == [{"type": "led", "pins": {"A": "4"}}, {"type": "other", "name": "max30102", "gpio": ["21", "22"]}]
    assert len(notes) == 2 and "max30102" in notes[0] and "left out" in notes[1]
    with pytest.raises(S.SpecError):
        S.parse(reply)


def test_salvage_leaves_good_replies_alone_and_still_rejects_junk():
    good = '{"board":"esp32","parts":[{"type":"led","pins":{"A":"4"}}]}'
    assert S.salvage(good) == (S.parse(good), [])
    for bad in ("hello", "[]", '{"board":"uno","parts":[]}', '{"board":["x"],"parts":[]}', '{"board":"esp32"}'):
        with pytest.raises(S.SpecError):
            S.salvage(bad)


def test_order_and_repeats_do_not_matter():
    a = {"type": "led", "pins": {"A": "4"}}
    b = {"type": "servo", "pins": {"PWM": "13"}}
    assert S.dumps({"board": "esp32", "parts": [b, a, a]}) == S.dumps({"board": "esp32", "parts": [a, b]})


def test_uno_analog_numbers_are_the_same_pin():
    assert S.normal_gpio("arduino", 14) == "A0"


def test_score():
    sonar = {"type": "hcsr04", "pins": {"TRIG": "5", "ECHO": "18"}}
    gps = {"type": "other", "name": "gps", "gpio": ["16"]}
    gold = S.canonical({"board": "esp32", "parts": [sonar, gps]})
    renamed = S.canonical({"board": "esp32", "parts": [{**gps, "name": "NEO-6M"}, sonar]})
    swapped = S.canonical({"board": "esp32", "parts": [{"type": "hcsr04", "pins": {"TRIG": "18", "ECHO": "5"}}, gps]})
    assert S.score(gold, renamed)["exact"]
    result = S.score(gold, swapped)
    assert not result["exact"] and result["gpios_exact"] and result["hit"] == 1
    total = S.summary([S.score(gold, renamed), S.score(gold, None)])
    assert total["exact"] == 50.0 and total["valid"] == 50.0


def codes(spec, sketch=""):
    return {c for c, _ in rules.warnings(spec, sketch)}


def test_rules():
    def led(pin):
        return {"board": "esp32", "parts": [{"type": "led", "pins": {"A": pin}}]}
    pot = {"board": "esp32", "parts": [{"type": "potentiometer", "pins": {"SIG": "4"}}]}
    assert "E_FLASH_PIN" in codes(led("6"))
    assert "E_INPUT_ONLY" in codes(led("34"))
    assert "W_STRAPPING" in codes(led("12"))
    assert codes(led("4")) == set()
    assert "W_ADC2_WIFI" in codes(pot, "#include <WiFi.h>")
    assert "W_ADC2_WIFI" not in codes(pot, "// no WiFi here")


WIRED = {"parts": [{"id": "esp", "type": "wokwi-esp32-devkit-v1"}, {"id": "bb", "type": "wokwi-breadboard-half"},
                   {"id": "b", "type": "wokwi-pushbutton"}, {"id": "r", "type": "wokwi-resistor"},
                   {"id": "l", "type": "wokwi-led"}, {"id": "r2", "type": "wokwi-resistor"}],
         "connections": [["esp:D4", "bb:5t.a", "", []], ["bb:5t.c", "b:1.l", "", []], ["b:2.r", "esp:3V3", "", []],
                         ["b:1.r", "r:1", "", []], ["r:2", "esp:GND.1", "", []],
                         ["esp:RX2", "l:A", "", []], ["l:C", "r2:1", "", []], ["r2:2", "esp:GND.2", "", []]]}


def test_reads_breadboard_and_ignores_pull_down():
    assert read_diagram(WIRED)["parts"] == [{"type": "led", "pins": {"A": "16"}},
                                            {"type": "button", "pins": {"OUT": "4"}, "active": "high"}]


def test_rejects_short_circuit():
    with pytest.raises(Unreadable):
        read_diagram({**WIRED, "connections": WIRED["connections"] + [["esp:3V3", "esp:GND.1", "", []]]})
