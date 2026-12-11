import json
import subprocess
from pathlib import Path

import pytest

from gen.sketch import make
from gen.snippets import SNIPPETS
from kable import spec as S
from kable.catalogue import PARTS
from kable.code_pins import read_pins
from kable.read_wokwi import read_diagram
from kable.wiring import to_diagram

LINT = Path(__file__).resolve().parent.parent / "tools" / "lint"
ROWS = [make(f"test-{i}", must=list(SNIPPETS)[i % len(SNIPPETS)]) for i in range(1500)]


def test_every_part_has_code():
    assert set(SNIPPETS) == set(PARTS)
    assert {p["type"] for _, spec in ROWS for p in spec["parts"]} == set(PARTS) | {"other"}


def test_same_seed_same_row():
    assert make("x") == make("x")


def test_no_placeholders_left():
    for code, _ in ROWS:
        assert "@" not in code and "~" not in code and "{n}" not in code


def test_every_pin_in_the_answer_is_in_the_code_or_a_bus_default():
    for code, spec in ROWS:
        defaults = {"21", "22", "18", "19", "23", "A4", "A5", "11", "12", "13"}
        missing = S.used_gpios(spec) - read_pins(code, spec["board"]).mentioned - defaults
        assert not missing, code


def test_every_pin_the_code_drives_is_in_the_answer():
    for code, spec in ROWS:
        assert read_pins(code, spec["board"]).driven <= S.used_gpios(spec), code


def test_nothing_shares_a_pin_except_buses():
    for _, spec in ROWS:
        seen = [g for p in spec["parts"] if p["type"] != "other" and not PARTS[p["type"]].bus and p["type"] != "max7219"
                for g in p["pins"].values()]
        assert len(seen) == len(set(seen))


def test_diagrams_lint_clean_and_read_back():
    if not (LINT / "node_modules").exists():
        pytest.skip("run npm install in tools/lint")
    diagrams = [to_diagram(spec)[0] for _, spec in ROWS]
    out = subprocess.run(["node", "lint.mjs"], cwd=LINT, input="\n".join(map(json.dumps, diagrams)), capture_output=True,
                         encoding="utf-8", check=True)
    issues = [i for line in out.stdout.splitlines() for i in json.loads(line)]
    assert len(out.stdout.splitlines()) == len(ROWS)
    # Text notes stand in for parts we can't draw, so they have no wires on purpose.
    assert not [i for i in issues if not i.startswith("info") and "note_" not in i]
    for (_, spec), diagram in zip(ROWS, diagrams):
        drawable = {**spec, "parts": [p for p in spec["parts"] if p["type"] != "other"]}
        assert read_diagram(diagram) == S.canonical(drawable)
