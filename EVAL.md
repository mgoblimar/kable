# EVAL: Kable

All scoring is done by programs against frozen answers. Adaption's win rate is not used as the result.

## 1. Test sets

| Set | Rows | Owners | Use |
|---|---|---|---|
| Real test | 214 | 127 | The headline number. Frozen before training (hashes in `data/frozen_manifest.json`). |
| Real dev | 39 | 25 | For checking settings; never trained on. |

The sets come from permissively licensed GitHub repos and are split by owner (see DATA.md).

## 2. Metrics (`kable/spec.py`)

| Metric | Meaning |
|---|---|
| **Exact** | The whole answer matches: board, every part, every pin, button active level, LED common anode/cathode. The name of an `other` module is not scored. **Headline.** |
| GPIOs exact | The set of GPIOs used is right, whatever the part types. |
| Connection F1 | Partial credit over (part type, signal, GPIO) triples. |
| Valid | The reply parses as an answer for the right board. |

`tools/score.py` gives a 95% range for exact match by resampling whole owners 2,000 times, because one person's
sketches are alike. It also reports per board and lists the most common missed and extra part types.

## 3. Contenders

| Contender | How it runs | Status |
|---|---|---|
| No-AI rules (`kable/baseline.py`) | library calls and pin names to parts | **56.5% exact** (95% range 46.2-65.8); ESP32 46.3%, Arduino 73.8%; connection F1 85.6 |
| Untrained Qwen3.5-2B, plain prompt | same prompt as training, Modal L4 GPU (`tools/modal_score.py`) | 0.0% exact: never uses the answer format |
| Untrained Qwen3.5-2B, format and 2 examples in the prompt | `tools.score prompts --guide`, Modal L4 | **15.0% exact** (8.1-21.6), valid 32.2%, connection F1 21.7 |
| Run 1: Qwen3.5-2B trained on our rows | LoRA from AutoScientist run `c77c190a` (Adaption win rate 0.92), Modal L4 | **65.0% exact** (56.7-71.7), valid 93.5% strict / 100% as the command reads it; ESP32 59.7%, Arduino 73.8%; connection F1 83.8; dev 71.8% |
| Run 1 + rules fallback (what `python -m kable` now does) | the rules' answer is used when the model's fails the code check (`kable/check.py`) and the rules' passes; `tools.score replies --fallback` | **68.7% exact** (60.9-75.5), valid 100%; ESP32 61.9%, Arduino 80.0%; connection F1 88.0; dev 74.4%. The fallback was added after seeing run 1's test score; it has no tuned settings |
| Run 2: Qwen3.5-2B trained on Adaptive Data rows | run 1's rows and answers, with the AI's reasoning on the 4,755 rows (35.5%) where its GPIOs matched ours and its trace was clean (`tools/check_adapted.py`; that check missed pins nested under signal names, and the fixed check keeps 7,024 rows); same starting settings as run 1's best (run `cf4a52a0`, Adaption win rate 0.83 after 1 iteration), Modal L4 | **Reasoning off: 67.8% exact** (59.8-74.6), valid 95.3%; ESP32 61.9%, Arduino 77.5%; connection F1 83.9; dev 76.9%. **With rules fallback: 70.6%** (63.0-77.0), valid 100%; dev 79.5%. Reasoning on (writes a trace first, median 1,368 characters): 66.8%, 68.2% with fallback; dev 74.4% / 76.9%. Paired with run 1 on the same sketches (owner bootstrap): reasoning off +2.8 points (-0.9 to +6.5; 11 fixed, 5 broken), with fallback +1.9 (-2.1 to +5.8); reasoning on +1.9 strict, -0.5 with fallback. So the reasoning rows did not hurt and may help a little when the model answers directly, but writing the reasoning out gained nothing |
| Qwen3.5-4B trained | only if 2B falls short | not started |

## 4. Gate

Ship the trained model as the default only if, on the real test set:
- exact match beats the no-AI rules by at least 10 points, and the two 95% ranges barely overlap or don't;
- valid replies are at least 99%.

If the model doesn't clear the gate, the command keeps `--engine rules` as the default, and the next step is the 4B
model or more real training data, not shipping.

## 5. Checks every answer gets in use

Whatever produced the answer, `kable/check.py` compares it with the code: a GPIO in the diagram that the code never
mentions, or a pin the code drives with nothing drawn on it, is shown under "Check these". `kable/rules.py` adds board
warnings (flash pins, input-only pins as outputs, ADC2 with Wi-Fi, strapping pins, Serial pins, shared pins, power).
