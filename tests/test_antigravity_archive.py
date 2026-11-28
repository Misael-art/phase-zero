import base64
import io
import tarfile

import pytest

from linux.ai import antigravity_archive


def crc32c_reference(data: bytes) -> str:
    """Independent reference calculation for the small test archives."""
    crc = 0xFFFFFFFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = (crc >> 1) ^ (0x82F63B78 if crc & 1 else 0)
    return base64.b64encode((crc ^ 0xFFFFFFFF).to_bytes(4, "big")).decode()


def archive_fixture(path, executable):
    body = b"#!/bin/sh\nexit 0\n"
    with tarfile.open(path, "w:gz") as bundle:
        member = tarfile.TarInfo(executable)
        member.mode = 0o755
        member.size = len(body)
        bundle.addfile(member, io.BytesIO(body))
    data = path.read_bytes()
    return {"version": "2.36.0", "sizeBytes": len(data), "crc32c": crc32c_reference(data)}


@pytest.mark.parametrize("executable", ["antigravity", "Antigravity-x64/antigravity"])
def test_imports_official_layout_atomically(tmp_path, executable):
    archive = tmp_path / "Antigravity.tar.gz"
    expected = archive_fixture(archive, executable)
    destination = tmp_path / "runtime"

    antigravity_archive.install(archive, destination, expected)

    installed = destination / expected["version"]
    assert (installed / "app/antigravity").stat().st_mode & 0o100
    assert (installed / "release.json").is_file()
    assert list(destination.iterdir()) == [installed]
    with pytest.raises(ValueError, match="Destino já existe"):
        antigravity_archive.install(archive, destination, expected)


def test_rejects_different_package_with_same_size(tmp_path):
    archive = tmp_path / "Antigravity.tar.gz"
    expected = archive_fixture(archive, "Antigravity-x64/antigravity")
    data = archive.read_bytes()
    archive.write_bytes(bytes([data[0] ^ 1]) + data[1:])
    destination = tmp_path / "runtime"

    with pytest.raises(ValueError, match="CRC32C"):
        antigravity_archive.install(archive, destination, expected)

    assert not list(destination.iterdir())


def test_rejects_inconsistent_archive_without_installing(tmp_path):
    archive = tmp_path / "Antigravity.tar.gz"
    expected = archive_fixture(archive, "app-without-launcher")
    destination = tmp_path / "runtime"

    with pytest.raises(ValueError, match="Executável oficial Antigravity ausente"):
        antigravity_archive.install(archive, destination, expected)

    assert not list(destination.iterdir())
