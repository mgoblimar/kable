import json

from kable.prompt import build_prompt
from tools.check_adapted import Checker, read_prompt, their_gpios, trim_reasoning

SKETCH = """#define LED_PIN 5
#define BTN 18
void setup() { pinMode(LED_PIN, OUTPUT); pinMode(BTN, INPUT_PULLUP); }
void loop() { digitalWrite(LED_PIN, !digitalRead(BTN)); }"""
PROMPT = build_prompt(SKETCH, "esp32")
GOLD = '{"board":"esp32","parts":[{"type":"led","pins":{"A":"5"}},{"type":"button","pins":{"OUT":"18"},"active":"low"}]}'
THEIRS = json.dumps([{"part": "LED", "signal": "LED_PIN", "gpio": 5}, {"part": "Button", "signal": "BTN", "gpio": "18"}])
TRACE = ("Let me trace the pins.\n\n`LED_PIN` is 5, written as an output.\n\n`BTN` is 18, read with a pull-up.\n\n"
         "So the parts are:\n1. LED on 5\n2. Button on 18\n\nNow the answer as JSON:\n```json\n" + THEIRS + "\n```\n\nThat looks right.")


def adapted(**changes) -> dict:
    return {"prompt": PROMPT, "completion": GOLD, "enhanced_completion": THEIRS, "reasoning_trace": TRACE, **changes}


def test_their_gpios_reads_the_ais_own_layout():
    nested = json.dumps([{"part": "LED", "signals": [{"name": "A", "gpio": 5}]}, {"part": "Pot", "pin": "GPIO34"}])
    assert their_gpios(f"```json\n{nested}\n```", "esp32") == {"5", "34"}
    assert their_gpios("LED on 5", "esp32") is None


def test_their_gpios_reads_pins_named_by_signal_under_a_pins_key():
    kable_layout = json.dumps({"board": "esp32", "parts": [{"type": "lcd1602", "pins": {"RS": "33", "E": "14"}},
                                                           {"type": "button", "pins": {"OUT": "21"}}]})
    their_layout = json.dumps([{"part": "LCD 16x2", "pins": {"RS": 33, "D4": 26}}, {"part": "Button", "pin": 21}])
    assert their_gpios(kable_layout, "esp32") == {"33", "14", "21"}
    assert their_gpios(their_layout, "esp32") == {"33", "26", "21"}


def test_trim_cuts_the_draft_answer_and_the_talk_about_it():
    assert trim_reasoning(TRACE) == ("Let me trace the pins.\n\n`LED_PIN` is 5, written as an output.\n\n"
                                     "`BTN` is 18, read with a pull-up.\n\nSo the parts are:\n1. LED on 5\n2. Button on 18")


def test_trim_cuts_at_the_outer_block_not_a_nested_one():
    trace = 'Pins traced: LED on 5.\n\n[\n  {\n    "part": "LED",\n    "gpio": 5\n  }\n]'
    assert trim_reasoning(trace) == "Pins traced: LED on 5."


def test_trim_refuses_a_trace_that_still_shows_the_ais_layout():
    assert trim_reasoning('First try: {"part": "LED", "gpio": 4} was wrong.\n\nLED is on 5.') is None
    assert trim_reasoning("The Kable JSON format is a list of parts.\n\nLED is on 5.") is None


def test_read_prompt_needs_our_exact_format():
    assert read_prompt(PROMPT) == ("esp32", SKETCH)
    assert read_prompt("Please list the parts.\n\n" + SKETCH) is None


def test_row_gets_reasoning_when_the_ai_found_the_same_gpios():
    verdict, row = Checker({PROMPT: GOLD}).check(adapted())
    assert verdict == "ours, with reasoning"
    assert row["completion"] == GOLD
    assert row["reasoning_trace"].startswith("Let me trace the pins.") and row["reasoning_trace"].endswith("Button on 18")


def test_row_keeps_our_answer_without_reasoning_when_the_ai_missed_a_pin():
    missed = json.dumps([{"part": "LED", "gpio": 5}])
    verdict, row = Checker({PROMPT: GOLD}).check(adapted(enhanced_completion=missed))
    assert verdict == "ours, no reasoning: the AI's GPIOs differ"
    assert row == {"prompt": PROMPT, "completion": GOLD, "reasoning_trace": ""}


def test_answer_always_comes_from_our_file_not_the_download():
    _, row = Checker({PROMPT: GOLD}).check(adapted(completion='{"board":"esp32","parts":[]}'))
    assert row["completion"] == GOLD


def test_sketches_the_ai_added_are_left_out():
    assert Checker({}).check(adapted()) == ("added by the AI: answer unchecked", None)


def test_second_copy_of_a_prompt_is_dropped():
    check = Checker({PROMPT: GOLD})
    check.check(adapted())
    assert check.check(adapted()) == ("repeat", None)
