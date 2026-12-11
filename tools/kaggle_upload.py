"""Upload data_private/kaggle/ to Kaggle from Modal, using the Modal secret named "kaggle".

    modal run tools/kaggle_upload.py              # creates the dataset as PRIVATE, or adds a new version
    modal run tools/kaggle_upload.py --public     # only after the user has said to make it public
    modal run tools/kaggle_upload.py --check-only # what Kaggle has: status and files
    modal run tools/kaggle_upload.py --page-only  # update the page (title, description) from README.md; a new
                                                  # version alone keeps the old description

The Kaggle key stays inside Modal: this script never reads, prints or stores it.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import modal

FOLDER = Path(__file__).resolve().parent.parent / "data_private" / "kaggle"
FILES = ("adaption_adaptive_data.parquet", "kable_train_reasoning.parquet", "sources.csv", "stats.json", "README.md")
SLUG = "kable-arduino-sketch-to-wiring"
TITLE = "Kable Arduino Sketch-to-Wiring (Adaptive Data)"
SUBTITLE = "ESP32 and Arduino sketches with checked pin answers and AI reasoning traces"
RESOURCES = {
    "adaption_adaptive_data.parquet": "Adaption's Adaptive Data output: 16,398 rows with reasoning traces, its own answers and checklists",
    "kable_train_reasoning.parquet": "The cleaned training file: 13,398 rows with checked answers, reasoning on 4,755",
    "sources.csv": "GitHub sources of the real sketches, with commit links and licences",
    "stats.json": "Row counts",
    "README.md": "The same text as this page",
}

app = modal.App("kable-kaggle")
image = modal.Image.debian_slim(python_version="3.12").uv_pip_install("kaggle", "kagglehub", "six")


def metadata(owner: str, description: str) -> dict:
    return {"title": TITLE, "subtitle": SUBTITLE, "id": f"{owner}/{SLUG}", "description": description,
            "licenses": [{"name": "other"}],
            "resources": [{"path": name, "description": text} for name, text in RESOURCES.items()]}


@app.function(image=image, secrets=[modal.Secret.from_name("kaggle")], timeout=30 * 60)
def upload(files: dict[str, bytes], public: bool) -> str:
    owner = os.environ.get("KAGGLE_USERNAME") or account_name()
    folder = Path("/tmp/kable")
    folder.mkdir()
    for name, data in files.items():
        (folder / name).write_bytes(data)
    (folder / "dataset-metadata.json").write_text(json.dumps(metadata(owner, files["README.md"].decode())), encoding="utf-8")
    done = run_kaggle(["datasets", "create", "-p", str(folder), *(["--public"] if public else [])])
    if "already" in done.lower():
        done = run_kaggle(["datasets", "version", "-p", str(folder), "-m", "Update"])
    if "error" in done.lower():
        raise RuntimeError(f"kaggle failed: {done[-1500:]}")
    return f"{done.strip()[-600:]}\nhttps://www.kaggle.com/datasets/{owner}/{SLUG}"


def account_name() -> str:
    """The Kaggle user a KAGGLE_API_TOKEN belongs to (new-style tokens carry no username)."""
    import kagglehub

    try:
        return kagglehub.whoami()["username"]
    except Exception as error:  # the CLI's own message says what is wrong with the token
        names = sorted(k for k in os.environ if k.startswith("KAGGLE"))
        raise RuntimeError(f"Couldn't find the Kaggle username from the secret (it has: {names}): {error}") from error


def run_kaggle(args: list[str]) -> str:
    """The CLI's output; it sometimes reports errors with exit code 0, so callers read the text too."""
    done = subprocess.run(["kaggle", *args], capture_output=True, text=True)
    out = f"{done.stdout}\n{done.stderr}"
    if done.returncode != 0 and "already" not in out.lower():
        raise RuntimeError(f"kaggle {args[1]} failed: {out[-1500:]}")
    return out


@app.function(image=image, secrets=[modal.Secret.from_name("kaggle")], timeout=5 * 60)
def update_page(description: str) -> str:
    owner = os.environ.get("KAGGLE_USERNAME") or account_name()
    folder = Path("/tmp/kable-page")
    folder.mkdir()
    (folder / "dataset-metadata.json").write_text(json.dumps(metadata(owner, description)), encoding="utf-8")
    done = run_kaggle(["datasets", "metadata", "-p", str(folder), "--update", f"{owner}/{SLUG}"])
    if "error" in done.lower():
        raise RuntimeError(f"kaggle failed: {done[-1500:]}")
    return done.strip()[-600:]


@app.function(image=image, secrets=[modal.Secret.from_name("kaggle")], timeout=5 * 60)
def check() -> str:
    ref = f"{os.environ.get('KAGGLE_USERNAME') or account_name()}/{SLUG}"
    return "\n".join(run_kaggle(["datasets", *args, ref]).strip() for args in (["status"], ["files"]))


@app.local_entrypoint()
def main(public: bool = False, check_only: bool = False, page_only: bool = False) -> None:
    if check_only:
        print(check.remote())
        return
    if page_only:
        print(update_page.remote((FOLDER / "README.md").read_text(encoding="utf-8")))
        return
    files = {name: (FOLDER / name).read_bytes() for name in FILES}
    print(upload.remote(files, public))
