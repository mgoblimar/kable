"""Write scoring/kable_colab.ipynb: answers the test questions on a free Colab GPU.

    python -m tools.make_notebook
"""
from __future__ import annotations

import json
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "scoring" / "kable_colab.ipynb"

CELLS = [
    ("markdown", """# Kable: answer the test sketches

1. **Runtime → Change runtime type → T4 GPU**, then **Runtime → Run all**.
2. When asked, upload `test_prompts.jsonl` and the checkpoint `.tgz` from Adaption (results page → Weights export).
   Upload no `.tgz` to get the untrained model's answers instead.
3. Download `replies_trained.jsonl` (or `replies_base.jsonl`) and put it in the project's `scoring/` folder.

The notebook only reads the files you upload. Nothing is sent anywhere else."""),
    ("code", "!pip -q install vllm"),
    ("code", """import glob, json, os, tarfile
from google.colab import files

uploaded = files.upload()   # test_prompts.jsonl, plus the checkpoint .tgz if you have it
adapter = None
for name in uploaded:
    if name.endswith((".tgz", ".tar.gz", ".tar")):
        os.makedirs("adapter", exist_ok=True)
        with tarfile.open(name) as archive:
            archive.extractall("adapter", filter="data")
        found = glob.glob("adapter/**/adapter_config.json", recursive=True)
        adapter = os.path.dirname(found[0]) if found else None
        print("adapter:", adapter or "not found in the archive")
rows = [json.loads(line) for line in open("test_prompts.jsonl", encoding="utf-8")]
print(len(rows), "questions")"""),
    ("code", """from vllm import LLM, SamplingParams
from vllm.lora.request import LoRARequest

BASE = "Qwen/Qwen3.5-2B"
llm = LLM(model=BASE, dtype="half", max_model_len=8192, enable_lora=adapter is not None, max_lora_rank=64,
          gpu_memory_utilization=0.9, limit_mm_per_prompt={"image": 0})
lora = LoRARequest("kable", 1, adapter) if adapter else None
settings = SamplingParams(temperature=0, max_tokens=1500)
chats = [[{"role": "user", "content": r["prompt"]}] for r in rows]
outputs = llm.chat(chats, settings, lora_request=lora, chat_template_kwargs={"enable_thinking": False})
name = "replies_trained.jsonl" if adapter else "replies_base.jsonl"
with open(name, "w", encoding="utf-8") as handle:
    for row, out in zip(rows, outputs):
        handle.write(json.dumps({"id": row["id"], "reply": out.outputs[0].text}, ensure_ascii=False) + "\\n")
print(outputs[0].outputs[0].text[:300])
files.download(name)"""),
]


def main() -> None:
    cells = [{"cell_type": kind, "metadata": {}, "source": text.splitlines(keepends=True),
              **({"outputs": [], "execution_count": None} if kind == "code" else {})} for kind, text in CELLS]
    notebook = {"cells": cells, "metadata": {"accelerator": "GPU", "kernelspec": {"name": "python3", "display_name": "Python 3"}},
                "nbformat": 4, "nbformat_minor": 5}
    OUT.write_text(json.dumps(notebook, indent=1) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
