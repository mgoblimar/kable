"""Upload the run 2 LoRA adapter to Hugging Face and Kaggle from Modal, always as PRIVATE.

First unpack the AutoScientist download (a zstd tar, despite its .tgz name) into data_private/release/kable-lora/, then:

    modal run tools/release_model.py::hf            # Hugging Face, Modal secret "HF_UPLOAD" (a write token)
    modal run tools/release_model.py::kaggle        # Kaggle, Modal secret "kaggle" (KAGGLE_API_TOKEN)
    modal run tools/release_model.py::check         # read-only: visibility and files on both
    modal run tools/release_model.py::make_public   # only after the owner has said to
    modal run tools/release_model.py::card          # push an edited model card to both

Uploads are private; make_public is for the owner to run once they have checked both pages. The keys stay inside Modal: this script never reads, prints or stores them.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import modal

ROOT = Path(__file__).resolve().parent.parent
ADAPTER_DIR = ROOT / "data_private" / "release" / "kable-lora"
CARD = ROOT / "release" / "MODEL_CARD.md"
BASE_MODEL = "Qwen/Qwen3.5-2B"   # Adaption's export names its internal copy, which is not on Hugging Face
FILES = ("adapter_config.json", "adapter_model.safetensors", "chat_template.jinja", "tokenizer.json",
         "tokenizer_config.json", "special_tokens_map.json", "trainer_state.json")
HF_NAME = "Kable-Qwen3.5-2B-LoRA"
HF_SECRET = "HF_UPLOAD"
HF_TOKEN_KEYS = ("HF_TOKEN", "HF_UPLOAD")
KAGGLE_MODEL = "kable"
KAGGLE_VARIATION = "transformers/qwen3-5-2b-lora"
KAGGLE_TITLE = "Kable: Arduino/ESP32 sketch to wiring"
KAGGLE_SUBTITLE = "Qwen3.5-2B LoRA that lists a sketch's parts and GPIO pins, trained with Adaption AutoScientist"
LICENCE = "Apache 2.0"
NOTES = "Run 2 (AutoScientist cf4a52a0): 67.8% exact, 70.6% with the rules fallback, on 214 held-out sketches"


def release_files(adapter_dir: Path, card: str) -> dict[str, bytes]:
    """The files to publish: the adapter with its base pointed at the public model, plus our card."""
    missing = [name for name in FILES if not (adapter_dir / name).is_file()]
    if missing:
        raise FileNotFoundError(f"missing in {adapter_dir}: {', '.join(missing)}")
    files = {name: (adapter_dir / name).read_bytes() for name in FILES}
    config = {**json.loads(files["adapter_config.json"]), "base_model_name_or_path": BASE_MODEL}
    files["adapter_config.json"] = (json.dumps(config, indent=2) + "\n").encode()
    files["README.md"] = card.encode()
    return files


def without_front_matter(card: str) -> str:
    """The card without its Hugging Face YAML header, for Kaggle's description."""
    if not card.startswith("---\n"):
        return card
    return card.split("\n---\n", 1)[1].lstrip("\n")


app = modal.App("kable-release")
image = modal.Image.debian_slim(python_version="3.12").uv_pip_install("huggingface_hub", "kaggle", "kagglehub", "six")


def write_folder(files: dict[str, bytes], folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (folder / name).write_bytes(data)
    return folder


def hf_api():
    from huggingface_hub import HfApi

    token = next((os.environ[k] for k in HF_TOKEN_KEYS if os.environ.get(k)), None)
    if not token:
        raise RuntimeError(f"Modal secret {HF_SECRET!r} has none of the keys {HF_TOKEN_KEYS}")
    api = HfApi(token=token)
    return api, f"{api.whoami()['name']}/{HF_NAME}"


@app.function(image=image, secrets=[modal.Secret.from_name(HF_SECRET)], timeout=30 * 60)
def hf_remote(files: dict[str, bytes]) -> str:
    api, repo = hf_api()
    api.create_repo(repo, repo_type="model", private=True, exist_ok=True)
    if not api.repo_info(repo, repo_type="model").private:
        raise RuntimeError(f"{repo} already exists and is PUBLIC; nothing uploaded.")
    api.upload_folder(repo_id=repo, folder_path=str(write_folder(files, Path("/tmp/kable"))), repo_type="model",
                      commit_message=NOTES)
    return f"https://huggingface.co/{repo} (private: {api.repo_info(repo, repo_type='model').private})"


def kaggle_owner() -> str:
    import kagglehub

    return kagglehub.whoami()["username"]


def run_kaggle(args: list[str]) -> str:
    """The CLI's output; it sometimes reports errors with exit code 0, so callers read the text too."""
    done = subprocess.run(["kaggle", *args], capture_output=True, text=True)
    return f"{done.stdout}\n{done.stderr}"


def kaggle_is_private(owner: str) -> bool | None:
    """What Kaggle says about the model's visibility; None when the model doesn't exist yet."""
    folder = Path("/tmp/kable-meta")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "model-metadata.json").unlink(missing_ok=True)
    out = run_kaggle(["models", "get", f"{owner}/{KAGGLE_MODEL}", "-p", str(folder)])
    meta = folder / "model-metadata.json"
    if not meta.exists():
        if any(code in out for code in ("403 Client Error", "404 Client Error")):  # Kaggle answers 403 for a missing model
            return None
        raise RuntimeError(f"kaggle models get failed: {out[-800:]}")
    return bool(json.loads(meta.read_text(encoding="utf-8")).get("isPrivate"))


@app.function(image=image, secrets=[modal.Secret.from_name("kaggle")], timeout=30 * 60)
def kaggle_remote(files: dict[str, bytes], description: str) -> str:
    import kagglehub

    owner = kaggle_owner()
    if kaggle_is_private(owner) is None:
        folder = write_folder({"model-metadata.json": json.dumps({
            "ownerSlug": owner, "slug": KAGGLE_MODEL, "title": KAGGLE_TITLE, "subtitle": KAGGLE_SUBTITLE,
            "isPrivate": True, "description": description, "publishTime": "", "provenanceSources": ""}).encode()},
            Path("/tmp/kable-model"))
        out = run_kaggle(["models", "create", "-p", str(folder)])
        if "error" in out.lower():
            raise RuntimeError(f"kaggle models create failed: {out[-800:]}")
    if not kaggle_is_private(owner):
        raise RuntimeError(f"{owner}/{KAGGLE_MODEL} is PUBLIC; nothing uploaded.")
    kagglehub.model_upload(f"{owner}/{KAGGLE_MODEL}/{KAGGLE_VARIATION}", str(write_folder(files, Path("/tmp/kable"))),
                           license_name=LICENCE, version_notes=NOTES)
    return f"https://www.kaggle.com/models/{owner}/{KAGGLE_MODEL} (private: {kaggle_is_private(owner)})"


@app.function(image=image, secrets=[modal.Secret.from_name(HF_SECRET), modal.Secret.from_name("kaggle")],
              timeout=5 * 60)
def check_remote() -> str:
    api, repo = hf_api()
    try:
        info = api.model_info(repo, files_metadata=True)
        hf = f"HF {repo}: private={info.private}\n" + "\n".join(
            f"  {s.rfilename:30s} {s.size or 0:>12,}" for s in info.siblings)
    except Exception as error:  # a missing repo is an answer here, not a failure
        hf = f"HF {repo}: {type(error).__name__}"
    owner = kaggle_owner()
    files = run_kaggle(["models", "instances", "versions", "files", f"{owner}/{KAGGLE_MODEL}/{KAGGLE_VARIATION}/1"])
    return f"{hf}\nKaggle {owner}/{KAGGLE_MODEL}: private={kaggle_is_private(owner)}\n{files.strip()[-1500:]}"


@app.function(image=image, secrets=[modal.Secret.from_name(HF_SECRET), modal.Secret.from_name("kaggle")],
              timeout=5 * 60)
def make_public_remote() -> str:
    """Only after the owner has checked both pages and said to. Returns the visibility read back afterwards."""
    api, repo = hf_api()
    api.update_repo_settings(repo, private=False, repo_type="model")
    owner = kaggle_owner()
    out = kaggle_update_page(owner, isPrivate=False)
    return (f"HF {repo}: private={api.model_info(repo).private}\n"
            f"Kaggle {owner}/{KAGGLE_MODEL}: private={kaggle_is_private(owner)} ({out.strip()[-200:]})")


def kaggle_update_page(owner: str, **changes: object) -> str:
    """Change fields of the Kaggle model page (isPrivate, description, ...) and keep the others as they are."""
    folder = Path("/tmp/kable-meta")
    if kaggle_is_private(owner) is None:                     # also leaves the current model-metadata.json in folder
        raise RuntimeError(f"{owner}/{KAGGLE_MODEL} does not exist")
    meta = {**json.loads((folder / "model-metadata.json").read_text(encoding="utf-8")), **changes}
    (folder / "model-metadata.json").write_text(json.dumps(meta), encoding="utf-8")
    out = run_kaggle(["models", "update", "-p", str(folder)])
    if "error" in out.lower():
        raise RuntimeError(f"kaggle models update failed: {out[-800:]}")
    return out


@app.function(image=image, secrets=[modal.Secret.from_name(HF_SECRET), modal.Secret.from_name("kaggle")],
              timeout=30 * 60)
def card_remote(files: dict[str, bytes], description: str) -> str:
    """Publish a corrected card: README.md on Hugging Face, the page text and a new file version on Kaggle."""
    import kagglehub

    api, repo = hf_api()
    api.upload_file(path_or_fileobj=files["README.md"], path_in_repo="README.md", repo_id=repo, repo_type="model",
                    commit_message="Corrected model card")
    owner = kaggle_owner()
    kaggle_update_page(owner, description=description)
    kagglehub.model_upload(f"{owner}/{KAGGLE_MODEL}/{KAGGLE_VARIATION}", str(write_folder(files, Path("/tmp/kable"))),
                           license_name=LICENCE, version_notes="Corrected model card")
    return f"HF {repo}: README.md updated\nKaggle {owner}/{KAGGLE_MODEL}: description and files updated"


@app.local_entrypoint()
def make_public() -> None:
    print(make_public_remote.remote())


@app.local_entrypoint()
def card() -> None:
    """After editing release/MODEL_CARD.md on an already published model."""
    files = local_files()
    print(card_remote.remote(files, without_front_matter(files["README.md"].decode())))


def local_files() -> dict[str, bytes]:
    return release_files(ADAPTER_DIR, CARD.read_text(encoding="utf-8"))


@app.local_entrypoint()
def hf() -> None:
    print("Uploaded:", hf_remote.remote(local_files()))


@app.local_entrypoint()
def kaggle() -> None:
    files = local_files()
    print("Uploaded:", kaggle_remote.remote(files, without_front_matter(files["README.md"].decode())))


@app.local_entrypoint()
def check() -> None:
    print(check_remote.remote())
