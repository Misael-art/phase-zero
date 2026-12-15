from __future__ import annotations

import base64
import hashlib
import subprocess

import pytest

from linux.ai import grok_build


def test_install_validates_archive_and_preserves_existing_binary(tmp_path, monkeypatch):
    target = tmp_path / "bin/grok"
    monkeypatch.setattr(grok_build, "destination", lambda: target)
    monkeypatch.setattr(grok_build.shutil, "disk_usage",
                        lambda _: type("Disk", (), {"free": 20 * 1024**3})())
    payload = b'#!/bin/sh\nprintf "grok 1.2.3\\n"\n'
    archive = tmp_path / "grok.zst"
    with archive.open("wb") as output:
        subprocess.run(["zstd", "-q", "-c"], input=payload, stdout=output, check=True)
    package = {"version": "1.2.3", "size": archive.stat().st_size,
               "md5": base64.b64encode(hashlib.md5(archive.read_bytes(), usedforsecurity=False).digest()).decode(),
               "manual": False}
    with pytest.raises(ValueError, match="Checksum"):
        grok_build.install({**package, "md5": ""}, archive)
    assert not target.exists()
    grok_build.install(package, archive)
    assert target.read_bytes() == payload
    with pytest.raises(ValueError, match="já existe"):
        grok_build.install(package, archive)
    assert target.read_bytes() == payload


def test_large_package_stops_before_network(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    package = {"version": "1.2.3", "size": 75_000_000, "manual": True,
               "name": "grok-1.2.3-linux-x86_64.zst", "url": "https://x.ai/cli/example.zst"}
    with pytest.raises(ValueError, match="Baixe.*--archive"):
        grok_build.install(package, None)
    assert not (tmp_path / ".local").exists()
