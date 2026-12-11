---
license: apache-2.0
base_model: Qwen/Qwen3.5-2B
library_name: peft
pipeline_tag: text-generation
tags:
  - lora
  - arduino
  - esp32
  - wokwi
  - embedded
  - code
  - adaption
  - autoscientist
language:
  - en
---

# Kable-Qwen3.5-2B-LoRA

Reads an Arduino or ESP32 sketch and lists every part it uses and the GPIO on each signal, as Kable JSON. The
[Kable command](https://github.com/mgoblimar/kable) turns that answer into a Wokwi `diagram.json`, adding power, ground,
resistors and layout with plain rules, and checks the model's answer against the code.

A LoRA adapter for [Qwen/Qwen3.5-2B](https://huggingface.co/Qwen/Qwen3.5-2B), trained with **AutoScientist by
Adaption** on data refined with **Adaptive Data by Adaption**.

## Results

214 real sketches from public GitHub projects, by 127 owners none of whose code was used in training. **Exact** = board,
every part, every pin, a button's active level and an RGB LED's common pin all right. 95% range: bootstrap over owners.

| Model | Exact | 95% range | Valid JSON |
|---|---|---|---|
| Qwen3.5-2B, untrained, plain prompt | 0.0% | | |
| Qwen3.5-2B, untrained, answer format and 2 examples in the prompt | 15.0% | 8.1-21.6 | 32.2% |
| No-AI rules | 56.5% | 46.2-65.8 | 100% |
| **This model** | **67.8%** | 59.8-74.6 | 95.3% |
| **This model + rules fallback** (the Kable command) | **70.6%** | 63.0-77.0 | 100% |

ESP32 sketches: 64.9%, Arduino Uno: 80.0% (with fallback). On the 39 dev sketches: 76.9%, 79.5% with fallback.
The same base trained on the rows without reasoning (run 1) scored 65.0% / 68.7%; on the same sketches this model fixed
11 and broke 5 (+2.8 points, paired 95% range -0.9 to +6.5).

## Use

Answer directly, with thinking off: this model was trained with reasoning traces on some rows, but writing them out at
answer time scored lower (66.8%).

```python
from vllm import LLM, SamplingParams
from vllm.lora.request import LoRARequest
from huggingface_hub import snapshot_download

adapter = snapshot_download("xenix278/Kable-Qwen3.5-2B-LoRA")
llm = LLM("Qwen/Qwen3.5-2B", enable_lora=True, max_lora_rank=32, limit_mm_per_prompt={"image": 0, "video": 0})
sketch = open("my_sketch.ino").read()
prompt = ("List every part this Arduino sketch uses and the GPIO on each signal. Reply with Kable JSON only.\n"
          f"Board: esp32\n\n{sketch.strip()}")                       # board: "esp32" or "arduino"
out = llm.chat([{"role": "user", "content": prompt}], SamplingParams(temperature=0, max_tokens=1500),
               lora_request=LoRARequest("kable", 1, adapter), chat_template_kwargs={"enable_thinking": False})
print(out[0].outputs[0].text)
```

Or serve it for the Kable command: `vllm serve Qwen/Qwen3.5-2B --enable-lora --lora-modules
kable=xenix278/Kable-Qwen3.5-2B-LoRA --max-lora-rank 32`, then `KABLE_URL=http://localhost:8000 KABLE_MODEL=kable
python -m kable my_sketch.ino`.

Example answer:

```json
{"board":"esp32","parts":[{"type":"dht22","pins":{"SDA":"4"}},{"type":"button","pins":{"OUT":"15"},"active":"low"},
 {"type":"other","name":"TinyGPSPlus","gpio":["16","17"]}]}
```

37 part types (LEDs, buttons, sensors, displays, motors and more), each with named signals; anything else is `other`
with its GPIOs.

## Training

- **Data:** 13,398 rows: 224 real sketches from permissively licensed GitHub repositories, 1,182 of those with their
  pins renumbered, and 11,992 generated sketches whose answers are right by construction. Published as the Kaggle
  dataset [`macxenixoblimar/kable-arduino-sketch-to-wiring`](https://www.kaggle.com/datasets/macxenixoblimar/kable-arduino-sketch-to-wiring);
  charts of it from Adaption's Visualize: [kable.adaptionlabs.app](https://kable.adaptionlabs.app).
- **Adaptive Data:** added a reasoning trace to each row. Every answer is the checked one; a trace was kept where
  Adaption's own answer named exactly the checked pins (95% of rows) and the trace, with its draft answer removed, never
  used a different format. This model was trained with traces on 4,755 rows: the check then missed pins nested under
  signal names, and the fixed check keeps 7,024.
- **AutoScientist:** LoRA r32, alpha 64, dropout 0, all attention and MLP projections, 3 epochs, lr 2e-4 (cosine, 5%
  warm-up), loss on answers only; best of 1 iteration, win rate 0.83 (target 0.70). Run `cf4a52a0`.
- **Secrets** (Wi-Fi passwords, API keys, MQTT logins) in real sketches were replaced with placeholders before upload.

## Limits

- Pins the code never names (default I2C or SPI pins, a library's built-in pins) are the most common miss.
- Parts outside the 37 types come back as `other`.
- Trained on single-file Arduino C++ for ESP32 DevKit and Arduino Uno only.
- It reads code, not intent: wrong code gives matching wrong wiring. Check before powering a circuit.

## Licence

Apache-2.0, like the base model. The training data's licences are listed on its Kaggle page.
