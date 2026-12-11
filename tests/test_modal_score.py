import io
import tarfile

import pytest

from tools.modal_score import reply_rows, unpack


def archive(files: dict[str, bytes]) -> bytes:
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def test_finds_the_adapter_folder(tmp_path):
    found = unpack(archive({"best/adapter_config.json": b"{}", "best/adapter_model.safetensors": b"x"}), tmp_path)
    assert found == tmp_path / "best"


def test_reads_a_zstd_archive_like_adaptions_export(tmp_path):
    import zstandard

    packed = zstandard.ZstdCompressor().compress(archive({"./adapter_config.json": b"{}"}))
    assert unpack(packed, tmp_path) == tmp_path


def test_rejects_an_archive_without_an_adapter(tmp_path):
    with pytest.raises(ValueError, match="adapter_config"):
        unpack(archive({"readme.txt": b"hi"}), tmp_path)


def test_refuses_paths_outside_the_folder(tmp_path):
    with pytest.raises(tarfile.TarError):
        unpack(archive({"../escape/adapter_config.json": b"{}"}), tmp_path / "in")


def test_replies_keep_their_ids():
    assert reply_rows([{"id": 7}, {"id": 9}], ["a", "b"]) == [{"id": 7, "reply": "a"}, {"id": 9, "reply": "b"}]
    with pytest.raises(ValueError):
        reply_rows([{"id": 7}], ["a", "b"])
