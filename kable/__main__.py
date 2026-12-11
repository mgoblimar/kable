"""Turn an Arduino sketch into a Wokwi diagram.

    python -m kable my_sketch.ino                    # writes diagram.json next to the sketch
    python -m kable my_sketch.ino --engine rules     # no AI
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from kable.catalogue import BOARDS, PARTS
from kable.check import doubts
from kable.engine import EngineError, read_sketch
from kable.prompt import guess_board
from kable.rules import warnings
from kable.wiring import to_diagram


def report(spec: dict, sketch: str, assumptions: list[str], notes: list[str]) -> str:
    lines = [f"Board: {spec['board']}", "", "Parts:"]
    for part in spec["parts"]:
        if part["type"] == "other":
            lines.append(f"  {part['name']} (can't be drawn): {', '.join(part['gpio'])}")
        else:
            lines.append(f"  {PARTS[part['type']].label}: " + ", ".join(f"{p} -> {g}" for p, g in part["pins"].items()))
    sections = (("Check these", [*notes, *(m for _, m in doubts(spec, sketch))]), ("Warnings", [m for _, m in warnings(spec, sketch)]),
                ("Assumed, not in the code", assumptions))
    for title, items in sections:
        if items:
            lines += ["", f"{title}:", *(f"  - {item}" for item in items)]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="kable", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("sketch", type=Path)
    parser.add_argument("--board", choices=sorted(BOARDS), help="guessed from the code when left out")
    parser.add_argument("--engine", choices=["model", "rules"], default="model")
    parser.add_argument("--out", type=Path, help="default: diagram.json next to the sketch")
    parser.add_argument("--force", action="store_true", help="replace an existing diagram")
    args = parser.parse_args(argv)
    out = args.out or args.sketch.with_name("diagram.json")
    if out.exists() and not args.force:
        sys.stderr.write(f"{out} already exists. Use --force to replace it, or --out to save somewhere else.\n")
        return 1
    try:
        sketch = args.sketch.read_text(encoding="utf-8", errors="replace")
        spec, notes = read_sketch(sketch, args.board or guess_board(sketch), args.engine)
    except (OSError, EngineError) as error:
        sys.stderr.write(f"{error}\n")
        return 1
    if not spec["parts"]:
        sys.stderr.write("I found no parts in this sketch, so there is nothing to draw.\n")
        return 1
    diagram, assumptions = to_diagram(spec)
    out.write_text(json.dumps(diagram, indent=2) + "\n", encoding="utf-8")
    sys.stdout.write(f"{report(spec, sketch, assumptions, notes)}\n\nSaved {out}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
