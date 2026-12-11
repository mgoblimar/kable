import json

import pytest

from tools.release_model import BASE_MODEL, release_files, without_front_matter


def adapter_folder(tmp_path, base="togethercomputer/Qwen3.5-2B"):
    (tmp_path / "adapter_config.json").write_text(json.dumps({"base_model_name_or_path": base, "r": 32}))
    for name in ("adapter_model.safetensors", "chat_template.jinja", "tokenizer.json", "tokenizer_config.json",
                 "special_tokens_map.json", "trainer_state.json"):
        (tmp_path / name).write_bytes(b"x")
    (tmp_path / "README.md").write_text("Adaption's empty template card")
    return tmp_path


def test_points_the_adapter_at_the_public_base_model(tmp_path):
    files = release_files(adapter_folder(tmp_path), "card")
    assert json.loads(files["adapter_config.json"])["base_model_name_or_path"] == BASE_MODEL
    assert json.loads(files["adapter_config.json"])["r"] == 32


def test_ships_our_card_not_the_template_one(tmp_path):
    files = release_files(adapter_folder(tmp_path), "# Kable card")
    assert files["README.md"] == b"# Kable card"


def test_refuses_when_a_file_is_missing(tmp_path):
    folder = adapter_folder(tmp_path)
    (folder / "adapter_model.safetensors").unlink()
    with pytest.raises(FileNotFoundError, match="adapter_model.safetensors"):
        release_files(folder, "card")


def test_kaggle_description_drops_the_hugging_face_header():
    assert without_front_matter("---\nlicense: apache-2.0\n---\n\n# Kable\ntext\n") == "# Kable\ntext\n"
    assert without_front_matter("# No header\n") == "# No header\n"
