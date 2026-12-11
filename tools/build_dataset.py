"""Split real sketches by owner, freeze the test set, then build the training file.

    python -m tools.build_dataset freeze          # once; refuses to change a frozen split
    python -m tools.build_dataset train --rows 12000
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import random
from collections import Counter
from collections.abc import Iterable
from pathlib import Path

from gen.remap import remap
from gen.sketch import make
from gen.snippets import SNIPPETS
from kable.prompt import MAX_SKETCH_CHARS, build_prompt
from kable.spec import dumps
from tools.build_real import DATA, Seen, shingles

FROZEN = DATA / "frozen"
TRAIN = DATA / "train"
MANIFEST = Path(__file__).resolve().parent.parent / "data" / "frozen_manifest.json"
TEST_SHARE, DEV_SHARE = 40, 10     # per cent of owners; the rest is for training
COPIES_PER_REAL = 8                # each real training sketch, with fresh pin numbers
MUST_SHARE = 0.35                  # generated rows that force a rarer part in
log = logging.getLogger("kable.dataset")


def read_rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def write_rows(path: Path, rows: Iterable[dict]) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows)
    path.write_text(text, encoding="utf-8", newline="\n")
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def split_of(owner: str) -> str:
    bucket = int(hashlib.sha256(f"kable-v1:{owner}".encode()).hexdigest(), 16) % 100
    if bucket < TEST_SHARE:
        return "test"
    return "dev" if bucket < TEST_SHARE + DEV_SHARE else "train"


def freeze() -> None:
    if MANIFEST.exists():
        raise SystemExit(f"Already frozen, see {MANIFEST}. The test set must not change after training starts.")
    rows = [r for r in read_rows(DATA / "real.jsonl") if len(r["sketch"]) <= MAX_SKETCH_CHARS]
    parts: dict[str, list[dict]] = {"test": [], "dev": [], "train": []}
    for row in rows:
        parts[split_of(row["owner"])].append(row)
    manifest = {name: {"rows": len(found), "owners": len({r["owner"] for r in found}), "sha256": write_rows(FROZEN / f"{name}.jsonl", found)}
                for name, found in parts.items()}
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    log.info("frozen: %s", manifest)


def frozen(name: str) -> list[dict]:
    """Rows of a frozen split, after checking nobody has changed the file."""
    path, want = FROZEN / f"{name}.jsonl", json.loads(MANIFEST.read_text(encoding="utf-8"))[name]["sha256"]
    if hashlib.sha256(path.read_bytes()).hexdigest() != want:
        raise SystemExit(f"{path} no longer matches the manifest")
    return read_rows(path)


def real_rows(rows: list[dict]) -> Iterable[tuple[str, str, dict]]:
    for row in rows:
        yield "real", row["sketch"], row["spec"]
        seen = {dumps(row["spec"])}
        for copy in range(COPIES_PER_REAL):
            changed = remap(row["sketch"], row["spec"], random.Random(f"{row['repo']}:{row['path']}:{copy}"))
            if changed and dumps(changed[1]) not in seen:
                seen.add(dumps(changed[1]))
                yield "remapped", *changed


def generated_rows(count: int) -> Iterable[tuple[str, str, dict]]:
    kinds = list(SNIPPETS)
    for number in range(count):
        rare = number % 100 < MUST_SHARE * 100
        yield "generated", *make(f"train-v1-{number}", must=kinds[number % len(kinds)] if rare else None)


def train(count: int) -> None:
    held_out = Seen()
    for row in frozen("test") + frozen("dev"):
        held_out.add(shingles(row["sketch"]))
    kept, why, prompts = [], Counter(), set()
    for source, sketch, spec in (*real_rows(frozen("train")), *generated_rows(count)):
        prompt = build_prompt(sketch, spec["board"])
        if prompt in prompts:
            why["repeat"] += 1
        elif held_out.match(shingles(sketch)) is not None:
            why[f"{source}: too close to a test sketch"] += 1
        else:
            prompts.add(prompt)
            why[f"kept {source}"] += 1
            kept.append({"prompt": prompt, "completion": dumps(spec)})
    random.Random(0).shuffle(kept)
    digest = write_rows(TRAIN / "train.jsonl", kept)
    log.info("%d rows, sha256 %s, %s", len(kept), digest, dict(why))


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("step", choices=["freeze", "train"])
    parser.add_argument("--rows", type=int, default=12_000, help="generated rows")
    args = parser.parse_args()
    freeze() if args.step == "freeze" else train(args.rows)


if __name__ == "__main__":
    main()
