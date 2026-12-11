"""Build the Kaggle dataset folder: Adaption's Adaptive Data output, our cleaned training file, and the sources.

    python -m tools.kaggle_pack            # writes data_private/kaggle/

Every row is scrubbed of secrets first (tools/scrub.py), then checked: no secret-looking value may be left, and every
checked answer must be exactly what it was. The frozen test and dev sketches are not included, so the benchmark
stays clean.
"""
from __future__ import annotations

import csv
import json
import logging
from collections import Counter
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from kable.prompt import build_prompt
from tools.build_dataset import DATA, TRAIN, frozen, generated_rows, read_rows, real_rows
from tools.scrub import scrub_row, secrets

log = logging.getLogger("kable.kaggle")
OUT = DATA / "kaggle"
ADAPTED = DATA / "adapted" / "run2_download.jsonl"
GENERATED_ROWS = 12_000             # what tools.build_dataset train --rows used
SLUG = "kable-arduino-sketch-to-wiring"
TITLE = "Kable Arduino Sketch-to-Wiring (Adaptive Data)"
SUBTITLE = "ESP32 and Arduino sketches with checked pin answers and AI reasoning traces"


def origins() -> dict[str, dict]:
    """Where each training prompt came from: real, real with pins renumbered, or generated."""
    found: dict[str, dict] = {}
    for row in frozen("train"):
        for source, sketch, spec in real_rows([row]):
            found.setdefault(build_prompt(sketch, spec["board"]), {"source": source, "repo": row["repo"], "path": row["path"]})
    for source, sketch, spec in generated_rows(GENERATED_ROWS):
        found.setdefault(build_prompt(sketch, spec["board"]), {"source": source, "repo": "", "path": ""})
    return found


def scrubbed(rows: list[dict]) -> tuple[list[dict], int]:
    out, total = [], 0
    for row in rows:
        clean, count = scrub_row(row)
        out.append(clean)
        total += count
    left = sum(bool(secrets(v)) for row in out for v in row.values() if isinstance(v, str))
    if left:
        raise SystemExit(f"{left} fields still look like they hold a secret")
    return out, total


def adaption_rows(where: dict[str, dict]) -> list[dict]:
    rows = []
    for row in read_rows(ADAPTED):
        origin = where.get(row["prompt"], {"source": "added by Adaption", "repo": "", "path": ""})
        rows.append({"source": origin["source"], "github_repo": origin["repo"], "github_path": origin["path"],
                     **{key: value for key, value in row.items() if key != "expand_row_source"}})
    return rows


def cleaned_rows(where: dict[str, dict]) -> list[dict]:
    sent = {row["prompt"]: row["completion"] for row in read_rows(TRAIN / "train.jsonl")}
    rows = []
    for row in read_rows(TRAIN / "train_reasoning.jsonl"):
        if row["completion"] != sent[row["prompt"]]:
            raise SystemExit("an answer in the cleaned file differs from the checked one")
        origin = where[row["prompt"]]
        rows.append({"source": origin["source"], "github_repo": origin["repo"], "github_path": origin["path"], **row})
    return rows


def write_sources(path: Path) -> Counter:
    licences = Counter()
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(["repo", "path", "commit", "licence", "url"])
        for row in frozen("train"):
            licences[row["licence"]] += 1
            writer.writerow([row["repo"], row["path"], row["sha"], row["licence"],
                             f"https://github.com/{row['repo']}/blob/{row['sha']}/{row['path']}"])
    return licences


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    OUT.mkdir(parents=True, exist_ok=True)
    where = origins()
    adaption, adaption_secrets = scrubbed(adaption_rows(where))
    cleaned, cleaned_secrets = scrubbed(cleaned_rows(where))
    answers = {row["prompt"]: row["completion"] for row in cleaned}
    for row in adaption:
        if row["source"] != "added by Adaption" and row["completion"] != answers.get(row["prompt"]):
            raise SystemExit("scrubbing changed an answer in Adaption's rows")
    pq.write_table(pa.Table.from_pylist(adaption), OUT / "adaption_adaptive_data.parquet", compression="zstd")
    pq.write_table(pa.Table.from_pylist(cleaned), OUT / "kable_train_reasoning.parquet", compression="zstd")
    licences = write_sources(OUT / "sources.csv")
    stats = {
        "adaption_rows": len(adaption), "adaption_sources": dict(Counter(r["source"] for r in adaption)),
        "cleaned_rows": len(cleaned), "with_reasoning": sum(bool(r["reasoning_trace"]) for r in cleaned),
        "secrets_replaced_in_adaption_rows": adaption_secrets, "secrets_replaced_in_cleaned_rows": cleaned_secrets,
        "licences": dict(licences),
    }
    (OUT / "stats.json").write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    for name in sorted(p.name for p in OUT.iterdir()):
        log.info("%-34s %8.1f MB", name, (OUT / name).stat().st_size / 1e6)
    log.info(json.dumps(stats, indent=2))


if __name__ == "__main__":
    main()
