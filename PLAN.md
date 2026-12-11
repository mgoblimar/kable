# PLAN: Kable

How Kable is built, and what is left. Data is in [DATA.md](DATA.md), scoring in [EVAL.md](EVAL.md), the picture in
[VIEWER.md](VIEWER.md).

## 1. Prior work

No free tool was found that takes an existing ESP32 or Arduino sketch and gives back checked wiring in Wokwi format.
Closest: EmbedBench (Apache-2.0, 126 cases, description to circuit and code) and PCEval (shows big models are poor at
breadboard layout, which is why layout stays out of the model). Tools like Cirkit Designer and Flux go the other way,
from circuit to code. Wokwi itself is reused, not rebuilt: its part types, pin names and official linter.

## 2. Design: the model answers only what the code says

The first plan had the model write a full netlist with power, ground, resistors and assumptions. That was changed:
those things are not in the code, so a model asked for them would have to guess. Now:

| Piece | Job | File |
|---|---|---|
| Model (or the no-AI rules) | board, parts, GPIO on each signal | `kable/engine.py`, `kable/baseline.py` |
| Answer format | validate, fixed order, scoring | `kable/spec.py` |
| Wiring rules | power, ground, LED resistors, button pulls, HC-SR04 divider on ESP32, DS18B20 pull-up, layout | `kable/wiring.py` |
| Board rules | flash pins, input-only pins, ADC2 with Wi-Fi, strapping pins, Serial pins, shared pins, power | `kable/rules.py` |
| Code check | GPIOs in the answer the code never mentions, pins the code drives with nothing drawn | `kable/check.py` |
| Command | `.ino` to `diagram.json` plus a report | `kable/__main__.py` |

```
.ino ─► model or rules ─► answer ─► wiring rules ─► diagram.json
                            │
                            └─► code check + board rules ─► "Check these" / warnings / assumptions
```

Usage:

```
python -m kable my_sketch.ino                 # the trained model, at KABLE_URL
python -m kable my_sketch.ino --engine rules  # no AI
```

## 3. Model

Qwen3.5-2B, LoRA, trained with Adaption AutoScientist on 13,398 rows (DATA.md §4). AutoScientist trains, tests,
changes settings and repeats, up to 3 iterations here. Qwen3.5-4B is next if 2B doesn't clear the gate.
Adaptive Data and AI-written extra rows are not used, because they would put unchecked pins into answers.

Adaption only gives a downloadable checkpoint, not a hosted model, so scoring runs on Modal (`tools/modal_score.py`,
one L4 GPU).

## 4. Status (2026-12-11)

| Step | State |
|---|---|
| Catalogue, answer format, wiring and board rules, diagram reader | done, tested |
| Generator, pin renumbering of real sketches | done, tested |
| Real data: 494 pairs, split by owner, test set frozen | done |
| No-AI rules on the real test set | 56.5% exact |
| Training Qwen3.5-2B on Adaption | run 1 done (`c77c190a`, win rate 0.92); run 2 with Adaptive Data reasoning: done (`cf4a52a0`, win rate 0.83) |
| Untrained model on the real test set | 0.0% plain, 15.0% with the format in the prompt |
| Trained model on the real test set | run 1: 65.0% exact; with the rules fallback 68.7%, 12.2 points over the rules (gate: 10), ranges still overlap by 5 points |
| Hosted endpoint for the command | not started; only after the model clears the gate |
| Viewer | not started (VIEWER.md) |

## 5. Costs so far

| Item | Cost |
|---|---|
| GitHub API collection | free |
| Adaption training | Adaption credits; amount shown in Adaption's app |
| Adaptive Data for run 2 | 164 credits (estimate) |
| Modal scoring | $0.26 for three runs so far (one failed on a context limit); from `modal billing report` |

## 6. Later

1. Train Qwen3.5-4B if 2B falls short.
2. A feedback loop: when someone fixes a diagram Kable got wrong, keep the sketch and the fixed answer for the next
   training round. Real code with a checked answer is the scarcest data.
3. Serve the model scale-to-zero on Modal (ask first), then the viewer.
4. Stretch: diagram to starter code, Taglish explanations of warnings, breadboard placement, more boards (S3, C3).
