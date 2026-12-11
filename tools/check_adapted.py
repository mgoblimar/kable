"""Check what Adaption's Adaptive Data wrote before any of it is trained on.

What its download holds (seen 2026-12-11): our prompt and completion unchanged, plus
- reasoning_trace: an AI tracing each pin, ending in a draft answer in JSON;
- enhanced_completion: that AI's answer, a quarter of them in Kable JSON and the rest in layouts of its own;
  its GPIOs match ours in 95% of rows;
- checklist_*: grades of the AI's own answer, so of no use here.

Run 2 trains on the same checked answers as run 1. A row gets the AI's reasoning in front of our answer only if
- the AI's answer names exactly the GPIOs ours does, and
- the reasoning, with its draft answer cut off, never shows or talks about a layout other than ours.
Sketches the AI added are left out: their answers are in the AI's layout and nothing has checked them.
Rows are written as prompt, completion (our answer) and reasoning_trace (empty when there is none), the columns
Adaption trains reasoning from.

    python -m tools.check_adapted data_private/adapted/run2.jsonl
"""
from __future__ import annotations

import argparse
import json
import logging
import random
import re
from collections import Counter
from collections.abc import Iterator
from pathlib import Path

from kable.prompt import INSTRUCTION
from kable.spec import SpecError, normal_gpio, parse, used_gpios
from tools.build_dataset import TRAIN, read_rows, write_rows

log = logging.getLogger("kable.adapted")
MAX_REASONING_CHARS = 6000          # p99 of the AI's traces was 4,635
BLOCK_START = re.compile(r"(?m)^[ \t]*(?:```(?:json)?[ \t]*\n[ \t]*)?[\[{]")
THEIR_KEYS = re.compile(r'"(?:part|gpio|signal|signals|name|pin|pins)"\s*:')
FORMAT_TALK = re.compile(r"\bJSON\b|\bformat", re.I)


def read_prompt(prompt: str) -> tuple[str, str] | None:
    """(board, sketch) if the prompt is in our exact format, else None."""
    head, _, sketch = prompt.partition("\n\n")
    lines = head.split("\n")
    if len(lines) != 2 or lines[0] != INSTRUCTION or not lines[1].startswith("Board: "):
        return None
    return lines[1].removeprefix("Board: "), sketch


def _leaves(value: object, path: tuple[str, ...] = ()) -> Iterator[tuple[tuple[str, ...], object]]:
    """Every plain value with the keys above it, so {"pins": {"RS": 33}} gives (("pins", "rs"), 33)."""
    if isinstance(value, dict):
        for name, inner in value.items():
            yield from _leaves(inner, (*path, str(name).lower()))
    elif isinstance(value, list):
        for inner in value:
            yield from _leaves(inner, path)
    elif isinstance(value, (str, int)) and not isinstance(value, bool):
        yield path, value


def their_gpios(text: str, board: str) -> set[str] | None:
    """Every GPIO in the AI's answer, whatever its layout: values under any key that mentions a pin or GPIO.

    Until 2026-12-11 only a value's own key was looked at, so pins named by signal ({"pins": {"RS": 33}}) were
    missed and 42% of rows looked wrong when 5% were. Run 2's training file was built with that older check."""
    body = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        data = json.loads(body)
    except (json.JSONDecodeError, RecursionError):
        return None
    found = set()
    for path, value in _leaves(data):
        if any("gpio" in key or "pin" in key for key in path):
            try:
                found.add(normal_gpio(board, value))
            except SpecError:
                continue
    return found


def trim_reasoning(trace: str) -> str | None:
    """The trace without its draft answer, or None if what is left still shows or discusses the AI's layout."""
    decoder, last = json.JSONDecoder(), None
    for match in BLOCK_START.finditer(trace):
        try:
            _, end = decoder.raw_decode(trace, match.end() - 1)
        except json.JSONDecodeError:
            continue
        if last is None or end > last[1]:
            last = (match.start(), end)
    body = trace[:last[0]] if last else trace
    paragraphs = [p for p in re.split(r"\n\s*\n", body.strip()) if p.strip()]
    while paragraphs and (FORMAT_TALK.search(paragraphs[-1]) or paragraphs[-1].rstrip().endswith(":")):
        paragraphs.pop()
    text = "\n\n".join(paragraphs).strip()
    if not text or len(text) > MAX_REASONING_CHARS or THEIR_KEYS.search(text) or FORMAT_TALK.search(text):
        return None
    return text


def training_row(prompt: str, answer: str, reasoning: str | None = None) -> dict:
    return {"prompt": prompt, "completion": answer, "reasoning_trace": reasoning or ""}


class Checker:
    def __init__(self, sent: dict[str, str]) -> None:
        self.sent, self.seen = sent, set()

    def check(self, row: dict) -> tuple[str, dict | None]:
        """(verdict, training row or None) for one row of Adaption's download."""
        prompt = row.get("prompt") or ""
        read, gold = read_prompt(prompt), self.sent.get(prompt)
        if read is None:
            return "prompt not in our format", None
        if gold is None:
            return "added by the AI: answer unchecked", None
        if prompt in self.seen:
            return "repeat", None
        self.seen.add(prompt)
        theirs = their_gpios(row.get("enhanced_completion") or "", read[0])
        if theirs != used_gpios(parse(gold)):
            return "ours, no reasoning: the AI's GPIOs differ", training_row(prompt, gold)
        reasoning = trim_reasoning(row.get("reasoning_trace") or "")
        if reasoning is None:
            return "ours, no reasoning: trace shows the AI's layout", training_row(prompt, gold)
        return "ours, with reasoning", training_row(prompt, gold, reasoning)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("adapted", type=Path, help="Adaption's download, as jsonl")
    parser.add_argument("--out", type=Path, default=TRAIN / "train_reasoning.jsonl")
    args = parser.parse_args()

    sent = {row["prompt"]: row["completion"] for row in read_rows(TRAIN / "train.jsonl")}
    checker, kept, verdicts = Checker(sent), [], Counter()
    for row in read_rows(args.adapted):
        verdict, out = checker.check(row)
        verdicts[verdict] += 1
        if out:
            kept.append(out)
    missing = len(sent) - len(checker.seen)
    if missing:
        log.warning("%d of our rows are not in the download; they are added back without reasoning", missing)
        kept += [training_row(p, c) for p, c in sent.items() if p not in checker.seen]
    random.Random(0).shuffle(kept)
    digest = write_rows(args.out, kept)
    log.info("%d rows written to %s, sha256 %s", len(kept), args.out, digest)
    for verdict, count in verdicts.most_common():
        log.info("%6d  %s", count, verdict)


if __name__ == "__main__":
    main()
