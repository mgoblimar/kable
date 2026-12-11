# Kable: Arduino / ESP32 sketch to wiring

Give Kable an Arduino or ESP32 sketch (`.ino`) and it tells you how to wire it: every part the code uses, the GPIO on
each signal, power, ground and resistors. It writes a [Wokwi](https://wokwi.com) `diagram.json` you can paste into a new
Wokwi project and run, plus a list of things to check.

A small model (Qwen3.5-2B, fine-tuned with [Adaption](https://adaptionlabs.ai)) reads the code and answers only what the
code says: the board, the parts and their pins. Plain rules do the rest (power, ground, resistors, layout) and check the
model's answer against the code.

| | |
|---|---|
| Model | Hugging Face: [`xenix278/Kable-Qwen3.5-2B-LoRA`](https://huggingface.co/xenix278/Kable-Qwen3.5-2B-LoRA) · Kaggle: [`macxenixoblimar/kable`](https://www.kaggle.com/models/macxenixoblimar/kable) |
| Dataset | Kaggle: [`macxenixoblimar/kable-arduino-sketch-to-wiring`](https://www.kaggle.com/datasets/macxenixoblimar/kable-arduino-sketch-to-wiring) |
| Model card | [release/MODEL_CARD.md](release/MODEL_CARD.md) |
| Charts | Adaption Visualize dashboard: [kable.adaptionlabs.app](https://kable.adaptionlabs.app) |

## Results

214 real sketches from public GitHub projects, by 127 owners none of whose code was used in training. **Exact** means
the whole answer is right: board, every part, every pin, a button's active level, an RGB LED's common pin. The range
is a 95% bootstrap over owners.

| Model | Exact | 95% range |
|---|---|---|
| Untrained Qwen3.5-2B, plain prompt | 0.0% | |
| Untrained Qwen3.5-2B, answer format and 2 examples in the prompt | 15.0% | 8.1-21.6 |
| No-AI rules (`--engine rules`) | 56.5% | 46.2-65.8 |
| Run 1: Qwen3.5-2B trained on our rows (AutoScientist) | 65.0% | 56.7-71.7 |
| Run 2: trained on our rows plus Adaptive Data's reasoning | 67.8% | 59.8-74.6 |
| **Run 2 + rules fallback (what `python -m kable` does)** | **70.6%** | **63.0-77.0** |

Run 2 against run 1 on the same sketches: 11 fixed, 5 broken (+2.8 points, paired range -0.9 to +6.5), a small gain
that is not yet proven. Asking run 2 to write its reasoning out before answering did not help (66.8%). Details in
[EVAL.md](EVAL.md).

## Try it

The command needs only Python 3.12; it has no other dependencies.

```bash
python -m kable my_sketch.ino --engine rules      # no AI, works offline
```

To use the trained model, serve it from any OpenAI-style server, for example vLLM with the LoRA adapter:

```bash
vllm serve Qwen/Qwen3.5-2B --enable-lora --lora-modules kable=xenix278/Kable-Qwen3.5-2B-LoRA --max-lora-rank 32
```

then point the command at it:

```bash
export KABLE_URL=http://localhost:8000 KABLE_MODEL=kable
python -m kable my_sketch.ino
```

It prints the wiring and anything to check, and saves `diagram.json` next to the sketch. When the model's answer
disagrees with the code and the rules' answer doesn't, the rules' answer is used and the command says so.

## How it was built

1. **Real sketches.** 868 Wokwi projects from GitHub repositories with permissive licences (MIT, Apache-2.0, BSD, CC0,
   CC-BY, Unlicense), never from wokwi.com, whose terms forbid collecting. 494 passed the checks; they were split by
   owner into test (214), dev (39) and train (224), and the test and dev sets were frozen before any training
   (`data/frozen_manifest.json`). `tools/collect_github.py`, `tools/build_real.py`.
2. **Generated sketches.** A template generator (`gen/`) writes 11,992 sketches in many coding styles whose answers are
   right by construction, plus 1,182 real training sketches with their pins renumbered. 13,398 training rows in all.
3. **Adaptive Data (Adaption).** The 13,398 rows went through Adaptive Data, which added a reasoning trace to each row,
   an answer of its own and a quality checklist, plus 3,000 new sketches. Its answers name exactly our GPIOs in 95% of
   rows (a quarter of them even in Kable JSON). `tools/check_adapted.py` keeps only what can be checked: always our
   answer, with Adaption's reasoning where its pins match ours exactly and its trace never shows a different answer
   layout. Run 2 was trained with 4,755 such rows; that check missed pins nested under signal names
   (`{"pins": {"RS": 33}}`), and the fixed check keeps 7,024. The 3,000 new sketches were toy code without checkable
   answers and were left out.
4. **AutoScientist (Adaption).** Run 1 trained Qwen3.5-2B on the plain rows (LoRA r32, 3 epochs, lr 2e-4, win rate
   0.92). Run 2 started from the same settings on the rows with reasoning (win rate 0.83).
5. **Visualize (Adaption)** charted the adapted dataset ([kable.adaptionlabs.app](https://kable.adaptionlabs.app)). Asking it how
   often Adaption's answers kept our pins is how we found the bug in our own check (95%, not the 58% we first reported).
6. **Scoring.** `tools/modal_score.py` runs the base model plus the downloaded LoRA on a Modal L4 GPU with vLLM;
   `tools/score.py` scores the replies against the frozen answers.
7. **Release.** `tools/release_model.py` uploads the adapter and `release/MODEL_CARD.md` to Hugging Face and Kaggle.

Secrets found in real sketches (Wi-Fi passwords, API keys, MQTT logins) were replaced with placeholders before any data
left the laptop (`tools/scrub.py`).

## Reproduce

```bash
pip install pytest modal zstandard pyarrow
python -m pytest -q                                                 # 222 tests
python -m tools.score rules                                         # the no-AI baseline
python -m tools.score prompts --out scoring/test_prompts.jsonl      # prompts for a model
python -m tools.score prompts --split dev --out scoring/dev_prompts.jsonl
modal run tools/modal_score.py --adapter <checkpoint.tgz> --name run2   # vLLM on a Modal L4
python -m tools.score replies scoring/replies_run2_test.jsonl --fallback
```

The frozen test and dev sketches are not in this repository, so the scores stay a clean benchmark; `data/frozen_manifest.json`
holds their hashes. `tools/collect_github.py` and `tools/build_real.py` rebuild the real set from GitHub.

## Limits

- 37 part types. Anything else becomes `other` with its GPIOs, and the layout does not draw it.
- Pins the code never names (default I2C or SPI pins, a library's built-in pins) are the most common miss.
- Real ESP32 sketches are harder than Arduino ones (64.9% against 80.0% exact with the fallback).
- The model reads code, not intent: if the code is wrong, the wiring will match the wrong code.

## Docs

| File | What's in it |
|---|---|
| [PLAN.md](PLAN.md) | Prior work, design, model, costs |
| [DATA.md](DATA.md) | Sources, licences, generator, splits, training file |
| [EVAL.md](EVAL.md) | Metrics, contenders, all scores |
| [VIEWER.md](VIEWER.md) | Plans for a picture of the wiring |

## Licence

Code: MIT ([LICENSE](LICENSE)). Model weights: Apache-2.0, like the base model. The dataset's licences are on its Kaggle
page: GitHub sketches keep their original licences.
