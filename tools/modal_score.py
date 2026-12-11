"""Answer the frozen test questions on one Modal GPU. Costs money: ask the user before running.

    modal run tools/modal_score.py                                   # untrained Qwen3.5-2B
    modal run tools/modal_score.py --adapter scoring/checkpoint.tgz  # the trained model
    modal run tools/modal_score.py --adapter scoring/run2.tgz --name run2 --thinking  # trained to reason first

Writes scoring/replies_<base|trained>_<split>.jsonl; score them with tools.score.
Each run stops after TIMEOUT_S, which caps what one attempt can cost.
"""
from __future__ import annotations

import io
import json
import tarfile
from pathlib import Path

import modal

BASE = "Qwen/Qwen3.5-2B"
GPU = "L4"
TIMEOUT_S = 30 * 60
SPLITS = ("test", "dev")
MAX_REPLY_TOKENS = 1500
MAX_THINKING_TOKENS = 6000         # reasoning first, then the answer
SCORING = Path(__file__).resolve().parent.parent / "scoring"

app = modal.App("kable-score")
image = modal.Image.debian_slim(python_version="3.12").uv_pip_install("vllm", "zstandard")
ZSTD_MAGIC = b"\x28\xb5\x2f\xfd"     # Adaption's "Weights export" is a zstd tar, despite the .tgz name
cache = modal.Volume.from_name("kable-hf-cache", create_if_missing=True)


def unpack(archive: bytes, into: Path) -> Path:
    """The folder inside a checkpoint archive (gzip or zstd tar) that holds the LoRA adapter."""
    if archive.startswith(ZSTD_MAGIC):
        import zstandard

        archive = zstandard.ZstdDecompressor().stream_reader(io.BytesIO(archive)).read()
    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(into, filter="data")
    found = sorted(into.rglob("adapter_config.json"))
    if not found:
        raise ValueError("No adapter_config.json in the archive. Is this the Adaption checkpoint?")
    return found[0].parent


def reply_rows(rows: list[dict], texts: list[str]) -> list[dict]:
    return [{"id": row["id"], "reply": text} for row, text in zip(rows, texts, strict=True)]


@app.function(image=image, gpu=GPU, timeout=TIMEOUT_S, volumes={"/root/.cache/huggingface": cache}, scaledown_window=2)
def answer(questions: dict[str, list[dict]], archive: bytes | None, thinking: bool = False) -> dict[str, list[dict]]:
    from vllm import LLM, SamplingParams
    from vllm.lora.request import LoRARequest

    adapter = str(unpack(archive, Path("/tmp/adapter"))) if archive else None
    llm = LLM(model=BASE, max_model_len=24576, enable_lora=adapter is not None, max_lora_rank=64,
              limit_mm_per_prompt={"image": 0, "video": 0})
    lora = LoRARequest("kable", 1, adapter) if adapter else None
    settings = SamplingParams(temperature=0, max_tokens=MAX_THINKING_TOKENS if thinking else MAX_REPLY_TOKENS)
    replies = {}
    for split, rows in questions.items():
        chats = [[{"role": "user", "content": row["prompt"]}] for row in rows]
        outputs = llm.chat(chats, settings, lora_request=lora, chat_template_kwargs={"enable_thinking": thinking})
        replies[split] = reply_rows(rows, [out.outputs[0].text for out in outputs])
    cache.commit()
    return replies


@app.local_entrypoint()
def main(adapter: str = "", tag: str = "", name: str = "", thinking: bool = False) -> None:
    """tag picks scoring/<split>_prompts<_tag>.jsonl, e.g. --tag guided for the prompts with the format spelled out.
    name labels the reply files (default: trained or base); thinking lets the model reason before answering."""
    suffix = f"_{tag}" if tag else ""
    questions = {split: [json.loads(line) for line in (SCORING / f"{split}_prompts{suffix}.jsonl").read_text(encoding="utf-8").splitlines()]
                 for split in SPLITS}
    archive = Path(adapter).read_bytes() if adapter else None
    replies = answer.remote(questions, archive, thinking)
    name = (name or ("trained" if adapter else "base")) + suffix
    for split, rows in replies.items():
        out = SCORING / f"replies_{name}_{split}.jsonl"
        out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        print(f"saved {out}")
