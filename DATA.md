# DATA: Kable

Where the training and test data come from, and how each answer is made trustworthy.

## 1. What the model answers

The model gives only what the code can tell: the board, the parts, and the GPIO on each signal.

```json
{"board":"esp32","parts":[{"type":"dht22","pins":{"SDA":"4"}},{"type":"button","pins":{"OUT":"15"},"active":"low"},
 {"type":"other","name":"TinyGPSPlus","gpio":["16","17"]}]}
```

Power, ground, resistors, layout, assumptions and warnings are added by rules (`kable/wiring.py`, `kable/rules.py`),
so the model can't make them up. `board` is `esp32` or `arduino` (code can't tell an Uno from a Nano). There are 37 part
types (`kable/catalogue.py`). Pin names were checked with Wokwi's own linter (`@wokwi/diagram-lint`).
`other` is for modules Kable can't draw; its name is not scored.

## 2. Real pairs from GitHub

- **wokwi.com is not used.** Its terms forbid collecting projects with automated tools.
- `tools/collect_github.py` searched GitHub code for `diagram.json` files on three boards
  (`board-esp32-devkit-c-v4`, `wokwi-esp32-devkit-v1`, `wokwi-arduino-uno`), using a personal `gh` login and the
  official API at its rate limits. It found 5,399 repos.
- Only repos with MIT, Apache-2.0, BSD, ISC, Unlicense, CC0, CC-BY-4.0, 0BSD or MIT-0 licences were kept, and no forks:
  874 repos. Each row stores repo, commit SHA and licence, so a removal request can be honoured.
- 868 sketch and diagram pairs were downloaded (the one `.ino` next to the diagram, or a lone `main.cpp`).

### Turning a pair into an answer

1. `kable/read_wokwi.py` reads the diagram's wires (breadboards, junctions, series resistors) into an answer.
   Broken or ambiguous diagrams are dropped: an LED wired to 3V3, two GPIOs on one wire, power shorted to ground.
2. `kable/reconcile.py` keeps a pair only if the code agrees with the diagram:
   - parts the code never mentions are removed (people leave unused parts on the canvas);
   - the pair is dropped if the code drives a pin with nothing drawn on it, or never mentions a pin a part needs;
   - a button drawn active-high but read with `INPUT_PULLUP` (and similar contradictions) is dropped.
3. Near copies are removed by comparing runs of 8 tokens (`tools/build_real.py`); a sketch that shares 60% of its runs
   with an earlier one is dropped.

Result: **494 usable pairs from 310 owners** (293 ESP32, 201 Arduino). The main reasons for dropping were:
no parts left after removing unused ones (131: many diagrams had no wired parts, or the pins were in a local
header we didn't download), near copies (83), code driving an undrawn pin (66, often the built-in LED), and LEDs
not wired from a GPIO to ground (28).

Answers keep what the person drew. If someone drew a potentiometer to stand for a soil sensor, the answer says
potentiometer, because that is what their diagram shows. The same rule applies to training and test.

### Split and freeze

Rows are split by repo owner (hash of the owner name), so one person's or one class's sketches never land on both
sides: 214 test (127 owners), 39 dev (25 owners), 224 train (148 owners). Sketches over 16,000 characters are left out.
`python -m tools.build_dataset freeze` wrote the three files once and saved their SHA-256 in
`data/frozen_manifest.json`; it refuses to run again, and every later step checks the hashes.

## 3. Generated sketches (`gen/`)

Each part type has several ways people write its code (`gen/snippets.py`): different libraries, `delay` or `millis`,
interrupts, helper functions, arrays and structs of pins. A style (`gen/style.py`) picks how one imaginary author writes:
`#define`, `const int`, `constexpr`, enums, namespaces, structs or bare numbers; naming case; `GPIO_NUM_x` and `A0` or
`14`; English, Taglish or no comments; tabs or spaces; brace style. `gen/sketch.py` adds Wi-Fi and MQTT code, custom
I2C/SPI pins with `Wire.begin(sda, scl)`, default bus pins, commented-out old pins and other numbers that look like
pins but aren't. The answer is built from the same choices, so it is correct by construction; tests check that every
pin in the answer is in the code and every pin the code drives is in the answer.

`gen/remap.py` gives a real training sketch new pin numbers and changes its answer to match, keeping real code style
while varying the pins. A copy is kept only if re-reading the new code gives exactly the new answer.

## 4. Training file

`python -m tools.build_dataset train --rows 12000` wrote `data_private/train/train.jsonl` (sha256 `e7255e49…`):

| Source | Rows |
|---|---|
| Real training sketches | 224 |
| Real sketches with new pin numbers | 1,182 |
| Generated | 11,992 |
| **Total** | **13,398** |

Each row is `{"prompt", "completion"}`. The prompt is a fixed instruction, the board, and the sketch
(`kable/prompt.py`, shared by training and use). The completion is the answer in one fixed order (`kable/spec.py`).
Leak check: no row's sketch is within the near-copy threshold of a test or dev sketch; 8 generated rows that were
(simple blink-style sketches) were removed. No test or dev sketch appears verbatim.

### Adaptive Data reasoning (run 2)

Adaptive Data added a reasoning trace, an answer of its own and a checklist to each of the 13,398 rows, plus 3,000
sketches of its own. Its answers name exactly our GPIOs in 95.0% of rows; 2.2% add a pin, 0.7% miss one and 2.0% have
no readable pins. A quarter of them are in Kable JSON, the rest in layouts of its own. `tools/check_adapted.py` keeps
our answer on every row and adds the trace only where the pins match ours and the trace, with its draft answer cut,
never shows a different layout. Run 2's file was built when that check read only a value's own key, so it missed pins
named by signal (`{"pins": {"RS": 33}}`) and kept reasoning on 4,755 rows; the fixed check keeps 7,024.

## 5. Not used

- Answers written or rewritten by Adaption's AI, and the 3,000 sketches it added: nothing has checked their pins, and
  answers here must be exact.
- EmbedBench, PCEval and other public sets: not yet checked; possible extra test sets later.
- `data_private/` (all collected code) is never committed.
