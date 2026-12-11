"""Collect real sketch + Wokwi diagram pairs from permissively licensed GitHub repos.

Uses the official API through the user's own `gh` login. Read-only, resumable.
Never touches wokwi.com (its terms forbid collecting). Output stays in data_private/.

    python -m tools.collect_github
"""
from __future__ import annotations

import base64
import json
import posixpath
import subprocess
import time
from pathlib import Path
from urllib.parse import quote

OUT_DIR = Path(__file__).resolve().parent.parent / "data_private" / "github"
BOARDS = ("board-esp32-devkit-c-v4", "wokwi-esp32-devkit-v1", "wokwi-arduino-uno")
SIZES = ("<800", "800..1300", "1300..1900", "1900..2600", "2600..3500",
         "3500..5000", "5000..8000", ">8000")
PERMISSIVE = {"MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "Unlicense",
              "CC0-1.0", "CC-BY-4.0", "0BSD", "MIT-0"}
SEARCH_PAUSE_S = 7
MAX_PER_REPO = 15
MAX_SKETCH_BYTES = 24_000


def gh(*args: str) -> dict | list | None:
    for attempt in range(4):
        done = subprocess.run(["gh", "api", *args], capture_output=True, encoding="utf-8")
        if done.returncode == 0:
            return json.loads(done.stdout)
        if "rate limit" not in (done.stderr + done.stdout).lower():
            return None
        time.sleep(65 * (attempt + 1))
    return None


def read_json(path: Path, default):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default


def write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value), encoding="utf-8")


def search() -> dict[str, list[str]]:
    """repo -> diagram.json paths."""
    path = OUT_DIR / "search.json"
    state = read_json(path, {"done": [], "repos": {}})
    for board in BOARDS:
        for size in SIZES:
            key = f"{board} {size}"
            if key in state["done"]:
                continue
            complete = True
            for page in range(1, 11):
                result = gh("-X", "GET", "search/code", "-f", f"q=filename:diagram.json {board} size:{size}",
                            "-F", "per_page=100", "-F", f"page={page}")
                time.sleep(SEARCH_PAUSE_S)
                if result is None:
                    complete = False  # leave it out of "done" so the next run retries it
                    break
                items = result.get("items", [])
                for item in items:
                    if posixpath.basename(item["path"]) != "diagram.json":
                        continue
                    paths = state["repos"].setdefault(item["repository"]["full_name"], [])
                    if item["path"] not in paths:
                        paths.append(item["path"])
                if len(items) < 100:
                    break
            if complete:
                state["done"].append(key)
            write_json(path, state)
            print(f"searched {key}: {len(state['repos'])} repos so far", flush=True)
    return state["repos"]


def licences(repos: list[str]) -> dict[str, dict]:
    """repo -> {licence, sha, fork}; only for repos GitHub could read."""
    path = OUT_DIR / "licences.json"
    known = read_json(path, {})
    todo = [r for r in repos if r not in known]
    for start in range(0, len(todo), 50):
        batch = todo[start:start + 50]
        fields = " ".join(
            f'r{i}: repository(owner: {json.dumps(r.split("/")[0])}, name: {json.dumps(r.split("/")[1])}) '
            "{ isFork licenseInfo { spdxId } defaultBranchRef { target { oid } } }"
            for i, r in enumerate(batch))
        # A missing repo makes gh exit non-zero although the rest is fine, so parse stdout directly.
        done = subprocess.run(["gh", "api", "graphql", "-f", f"query={{ {fields} }}"],
                              capture_output=True, encoding="utf-8")
        try:
            data = json.loads(done.stdout).get("data") or {}
        except json.JSONDecodeError:
            print("licence batch failed:", done.stderr[:200], flush=True)
            continue
        for i, repo in enumerate(batch):
            info = data.get(f"r{i}") or {}
            known[repo] = {
                "licence": (info.get("licenseInfo") or {}).get("spdxId"),
                "sha": ((info.get("defaultBranchRef") or {}).get("target") or {}).get("oid"),
                "fork": info.get("isFork"),
            }
        write_json(path, known)
    return known


def file_text(repo: str, path: str, sha: str) -> str | None:
    result = gh("-X", "GET", f"repos/{repo}/contents/{quote(path)}", "-f", f"ref={sha}")
    if not isinstance(result, dict) or result.get("encoding") != "base64":
        return None
    return base64.b64decode(result["content"]).decode("utf-8", errors="replace")


def find_sketch(files: list[str], diagram: str) -> str | None:
    """The one Arduino source next to the diagram, or in its src/ folder."""
    folder = posixpath.dirname(diagram)
    near = [f for f in files if posixpath.dirname(f) in (folder, posixpath.join(folder, "src"))]
    inos = [f for f in near if f.endswith(".ino")]
    if len(inos) == 1:
        return inos[0]
    mains = [f for f in near if posixpath.basename(f) == "main.cpp"]
    return mains[0] if not inos and len(mains) == 1 else None


def collect(repos: dict[str, list[str]], info: dict[str, dict]) -> None:
    done_path, pairs_path = OUT_DIR / "done.json", OUT_DIR / "pairs.jsonl"
    done = set(read_json(done_path, []))
    good = [r for r in sorted(repos)
            if info.get(r, {}).get("licence") in PERMISSIVE and not info[r]["fork"] and info[r]["sha"]]
    print(f"{len(good)} permissive repos of {len(repos)}", flush=True)
    for count, repo in enumerate(good):
        if repo in done:
            continue
        sha = info[repo]["sha"]
        tree = gh(f"repos/{repo}/git/trees/{sha}?recursive=1")
        if tree is None:
            print(f"no file list for {repo}, will retry next run", flush=True)
            continue
        sizes = {t["path"]: t.get("size", 0) for t in tree.get("tree", []) if t["type"] == "blob"}
        for diagram in repos[repo][:MAX_PER_REPO]:
            sketch = find_sketch(list(sizes), diagram)
            if not sketch or sizes[sketch] > MAX_SKETCH_BYTES:
                continue
            row = {"repo": repo, "sha": sha, "licence": info[repo]["licence"],
                   "diagram_path": diagram, "sketch_path": sketch,
                   "diagram": file_text(repo, diagram, sha), "sketch": file_text(repo, sketch, sha)}
            if row["diagram"] and row["sketch"]:
                with pairs_path.open("a", encoding="utf-8") as handle:
                    handle.write(json.dumps(row) + "\n")
        done.add(repo)
        write_json(done_path, sorted(done))
        if count % 50 == 0:
            print(f"fetched {count}/{len(good)} repos", flush=True)


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    repos = search()
    collect(repos, licences(sorted(repos)))
    print("DONE", flush=True)


if __name__ == "__main__":
    main()
