"""Score replies on a frozen set of real sketches.

    python -m tools.score rules                      # the no-AI baseline
    python -m tools.score prompts --out prompts.jsonl # questions only, to run on a GPU elsewhere
    python -m tools.score replies replies.jsonl      # one {"id": 0, "reply": "..."} per line
"""
from __future__ import annotations

import argparse
import json
import logging
import random
from collections import Counter
from collections.abc import Callable
from pathlib import Path

from gen.sketch import make
from kable.baseline import guess
from kable.engine import with_fallback
from kable.prompt import build_prompt, format_guide
from kable.spec import SpecError, dumps, parse, salvage, score, summary
from tools.build_dataset import frozen, read_rows, write_rows

RESAMPLES = 2000
log = logging.getLogger("kable.score")


def guide_text() -> str:
    """Two generated examples, never real ones, so no test sketch leaks into the prompt."""
    examples = []
    for seed, must in (("guide-1", "dht22"), ("guide-2", "oled")):
        sketch, spec = make(seed, must=must)
        examples.append((build_prompt(sketch, spec["board"]), dumps(spec)))
    return format_guide(examples)


def try_parse(reply: str, board: str, forgiving: bool = False) -> dict | None:
    """forgiving reads replies the way the command does: good parts kept, unknown types as 'other'."""
    try:
        spec = salvage(reply)[0] if forgiving else parse(reply)
    except SpecError:
        return None
    return spec if spec["board"] == board else None


def interval(scores: list[dict], owners: list[str]) -> tuple[float, float]:
    """95% range for exact match. Resamples whole owners, because one person's sketches are alike."""
    groups: dict[str, list[bool]] = {}
    for owner, one in zip(owners, scores, strict=True):
        groups.setdefault(owner, []).append(one["exact"])
    rng, names, means = random.Random(0), sorted(groups), []
    for _ in range(RESAMPLES):
        drawn = [hit for name in rng.choices(names, k=len(names)) for hit in groups[name]]
        means.append(100 * sum(drawn) / len(drawn))
    means.sort()
    return round(means[int(RESAMPLES * 0.025)], 1), round(means[int(RESAMPLES * 0.975)], 1)


def evaluate(rows: list[dict], answer: Callable[[int, dict], dict | None]) -> dict:
    replies = [answer(i, row) for i, row in enumerate(rows)]
    scores = [score(row["spec"], reply) for row, reply in zip(rows, replies, strict=True)]
    low, high = interval(scores, [r["owner"] for r in rows])
    wrong = Counter()
    for row, reply in zip(rows, replies, strict=True):
        gold, got = (Counter(p["type"] for p in s["parts"]) if s else Counter() for s in (row["spec"], reply))
        wrong.update({f"missed {k}": n for k, n in (gold - got).items()})
        wrong.update({f"extra {k}": n for k, n in (got - gold).items()})
    boards = {b: summary([s for s, r in zip(scores, rows, strict=True) if r["spec"]["board"] == b]) for b in ("esp32", "arduino")}
    return {**summary(scores), "exact_95": [low, high], "boards": boards, "mistakes": dict(wrong.most_common(12))}


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=["rules", "prompts", "replies"])
    parser.add_argument("file", type=Path, nargs="?")
    parser.add_argument("--split", choices=["test", "dev"], default="test")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--guide", action="store_true", help="spell out the answer format, for untrained models")
    parser.add_argument("--forgiving", action="store_true", help="read replies the way the command does, not strictly")
    parser.add_argument("--fallback", action="store_true", help="as the command does: plain rules when the model's answer fails the code check")
    args = parser.parse_args()
    rows = frozen(args.split)
    if args.what == "prompts":
        if not args.out:
            parser.error("prompts needs --out")
        guide = f"{guide_text()}\n\nNow this one:\n" if args.guide else ""
        write_rows(args.out, ({"id": i, "prompt": guide + build_prompt(r["sketch"], r["spec"]["board"])} for i, r in enumerate(rows)))
        return
    if args.what == "rules":
        result = evaluate(rows, lambda _, row: guess(row["sketch"], row["spec"]["board"]))
    else:
        if not args.file:
            parser.error("replies needs a file")
        replies = {r["id"]: r["reply"] for r in read_rows(args.file)}
        missing = len(rows) - len(set(replies) & set(range(len(rows))))
        if missing:
            log.warning("%d sketches have no reply and count as wrong", missing)
        def answer(i: int, row: dict) -> dict | None:
            spec = try_parse(replies.get(i, ""), row["spec"]["board"], args.forgiving or args.fallback)
            return with_fallback(row["sketch"], row["spec"]["board"], spec, [])[0] if args.fallback else spec

        result = evaluate(rows, answer)
    log.info(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
