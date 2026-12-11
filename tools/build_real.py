"""Collected GitHub pairs -> checked answers, one copy each, split by repo owner.

    python -m tools.build_real            # report only
    python -m tools.build_real --write    # save real.jsonl (no split is frozen here)
"""
from __future__ import annotations

import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

from kable.read_wokwi import Unreadable, read_diagram
from kable.reconcile import Mismatch, reconcile
from kable.rules import strip_comments

DATA = Path(__file__).resolve().parent.parent / "data_private"
SHINGLE, SAME = 8, 0.6


def shingles(code: str) -> frozenset[int]:
    """Overlapping runs of tokens, so renamed copies with small edits still match."""
    tokens = re.findall(r"\w+|[^\w\s]", strip_comments(code))
    runs = {" ".join(tokens[i:i + SHINGLE]) for i in range(max(1, len(tokens) - SHINGLE + 1))}
    return frozenset(int.from_bytes(hashlib.blake2b(r.encode(), digest_size=8).digest(), "big") for r in runs)


def overlap(a: frozenset[int], b: frozenset[int]) -> float:
    """Share of the smaller sketch that is also in the other one."""
    return len(a & b) / max(1, min(len(a), len(b)))


class Seen:
    """Finds near copies without comparing every pair."""

    def __init__(self) -> None:
        self.sets: list[frozenset[int]] = []
        self.where: dict[int, list[int]] = {}

    def match(self, marks: frozenset[int]) -> int | None:
        hits = Counter(i for m in marks for i in self.where.get(m, ()))
        return next((i for i, _ in hits.most_common(5) if overlap(marks, self.sets[i]) >= SAME), None)

    def add(self, marks: frozenset[int]) -> None:
        for mark in marks:
            self.where.setdefault(mark, []).append(len(self.sets))
        self.sets.append(marks)


def load_pairs() -> list[dict]:
    path = DATA / "github" / "pairs.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def build(pairs: list[dict]) -> tuple[list[dict], Counter]:
    reasons, rows, seen = Counter(), [], Seen()
    for pair in sorted(pairs, key=lambda p: (p["repo"], p["diagram_path"])):
        try:
            spec = reconcile(read_diagram(json.loads(pair["diagram"])), pair["sketch"])
        except json.JSONDecodeError:
            reasons["diagram is not JSON"] += 1
            continue
        except (Unreadable, Mismatch) as error:
            reasons[f"{type(error).__name__}: {error}"] += 1
            continue
        except (AttributeError, TypeError, KeyError) as error:
            reasons[f"odd diagram: {type(error).__name__}"] += 1
            continue
        marks = shingles(pair["sketch"])
        if seen.match(marks) is not None:
            reasons["near copy"] += 1
            continue
        seen.add(marks)
        rows.append({"owner": pair["repo"].split("/")[0].lower(), "repo": pair["repo"], "sha": pair["sha"],
                     "licence": pair["licence"], "path": pair["sketch_path"], "sketch": pair["sketch"], "spec": spec})
    return rows, reasons


def main() -> None:
    pairs = load_pairs()
    rows, reasons = build(pairs)
    lines = [f"{len(pairs)} pairs -> {len(rows)} usable from {len({r['owner'] for r in rows})} owners"]
    lines += [f"{n:6} {why}" for why, n in reasons.most_common(40)]
    lines.append("parts: " + ", ".join(f"{k} {n}" for k, n in Counter(p["type"] for r in rows for p in r["spec"]["parts"]).most_common()))
    lines.append("boards: " + str(Counter(r["spec"]["board"] for r in rows)))
    sys.stdout.write("\n".join(lines) + "\n")
    if "--write" in sys.argv:
        with (DATA / "real.jsonl").open("w", encoding="utf-8") as handle:
            handle.writelines(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)


if __name__ == "__main__":
    main()
