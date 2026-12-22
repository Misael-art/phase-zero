#!/usr/bin/env python3
"""Install Grok Build from xAI and wire the existing PhaseZero ai-memory."""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib
import urllib.request

ORIGIN = "https://x.ai/cli"
MANUAL_LIMIT = 70_000_000
BINARY_LIMIT = 512 * 1024 * 1024
MEMORY_SETUP = Path(__file__).with_name("setup-memory.sh")


def destination() -> Path:
    return Path(os.environ.get("PZ_LOCAL_BIN") or Path.home() / ".local/bin") / "grok"


def release(version: str | None) -> dict:
    machine = platform.machine()
    if platform.system() != "Linux" or machine not in {"x86_64", "aarch64"}:
        raise ValueError("Grok Build neste fluxo requer Linux x86_64 ou aarch64.")
    if not version:
        with urllib.request.urlopen(f"{ORIGIN}/stable", timeout=15) as response:
            version = response.read(128).decode().strip()
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version):
        raise ValueError("Versão estável do Grok Build inválida.")
    name = f"grok-{version}-linux-{machine}.zst"
    url = f"{ORIGIN}/{name}"
    with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=15) as response:
        size = int(response.headers["Content-Length"])
        hashes = response.headers.get_all("x-goog-hash", [])
    match = re.search(r"(?:^|,\s*)md5=([A-Za-z0-9+/]+={0,2})(?:,|$)", ",".join(hashes))
    if size <= 0 or not match or len(base64.b64decode(match[1], validate=True)) != 16:
        raise ValueError("Metadados de integridade do pacote indisponíveis na xAI.")
    return {"version": version, "name": name, "url": url, "size": size, "md5": match[1],
            "manual": size > MANUAL_LIMIT, "destination": str(destination())}


def status() -> dict:
    command = shutil.which("grok")
    executable = command or (str(destination()) if os.access(destination(), os.X_OK) else None)
    grok_home = Path(os.environ.get("GROK_HOME") or Path.home() / ".grok")
    try:
        with (grok_home / "config.toml").open("rb") as stream:
            memory = tomllib.load(stream).get("mcp_servers", {}).get("ai-memory", {})
    except (OSError, ValueError, AttributeError):
        memory = {}
    try:
        hooks = json.loads((grok_home / "hooks/ai-memory.json").read_text()).get("hooks", {})
    except (OSError, ValueError, AttributeError):
        hooks = {}
    return {"tool": "grok-build", "installed": bool(executable), "path": executable,
            "onPath": bool(command), "memoryRegistered": bool(isinstance(memory, dict) and memory.get("url")),
            "hooksRegistered": bool(hooks),
            "login": "unverified"}


def install(package: dict, local: Path | None) -> None:
    if local is None and package["manual"]:
        local = Path.home() / "Downloads" / package["name"]
        if not local.is_file():
            raise ValueError(f"Baixe {package['url']} ({package['size']} bytes) e use "
                             f"pz ai grok-build install --archive '{local}' --version {package['version']}.")
    target = destination()
    if os.path.lexists(target):
        raise ValueError(f"O destino {target} já existe. Preserve a instalação antes de tentar novamente.")
    if shutil.which("zstd") is None:
        raise ValueError("Instale zstd pelo gerenciador da distribuição e repita a instalação.")
    target.parent.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(target.parent).free < 10 * 1024**3 + BINARY_LIMIT + package["size"]:
        raise ValueError("Espaço insuficiente no destino para preparar e verificar o Grok Build.")
    if local is not None and not local.is_file():
        raise ValueError("Selecione o arquivo .zst oficial baixado da xAI.")
    with tempfile.TemporaryDirectory(prefix=".grok-install-", dir=target.parent) as work:
        archive = Path(work) / "grok.zst"
        binary = Path(work) / "grok"
        digest = hashlib.md5(usedforsecurity=False)
        remaining = package["size"]
        source = local.open("rb") if local else urllib.request.urlopen(package["url"], timeout=30)
        with source, archive.open("wb") as output:
            while remaining and (data := source.read(min(1024 * 1024, remaining))):
                output.write(data)
                digest.update(data)
                remaining -= len(data)
            if remaining or source.read(1):
                raise ValueError("Tamanho do pacote difere do publicado pela xAI.")
        if base64.b64encode(digest.digest()).decode() != package["md5"]:
            raise ValueError("Checksum do pacote difere do publicado pela xAI.")
        with subprocess.Popen(["zstd", "-q", "-dc", "--", archive], stdout=subprocess.PIPE) as decoder:
            with binary.open("wb") as output:
                remaining = BINARY_LIMIT
                while remaining and (data := decoder.stdout.read(min(1024 * 1024, remaining))):
                    output.write(data)
                    remaining -= len(data)
                oversized = not remaining and bool(decoder.stdout.read(1))
            decoder.stdout.close()
            if decoder.wait() or oversized:
                raise ValueError("Pacote Grok Build inválido ou maior que o limite de extração.")
        binary.chmod(0o755)
        result = subprocess.run([binary, "--version"], capture_output=True, text=True, timeout=15)
        if result.returncode or package["version"] not in re.findall(
                r"\b[0-9]+\.[0-9]+\.[0-9]+\b", result.stdout):
            raise ValueError("O executável Grok Build não confirmou a versão esperada.")
        os.link(binary, target)


def main() -> int:
    parser = argparse.ArgumentParser(prog="pz ai grok-build")
    parser.add_argument("action", choices=("status", "plan", "install", "configure"), nargs="?", default="status")
    parser.add_argument("--version")
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    try:
        before = status()
        if args.action == "plan":
            result = {**before, "package": None if before["installed"] else release(args.version),
                      "next": "Instalar e configurar ai-memory" if not before["installed"] else
                      "Configurar ai-memory"}
        elif args.action in {"install", "configure"}:
            if not before["installed"]:
                if args.action == "configure":
                    raise ValueError("Instale o Grok Build primeiro.")
                install(release(args.version), args.archive)
            wired = subprocess.run(["bash", MEMORY_SETUP, "wire-agent", "grok", "grok"]).returncode == 0
            after = status()
            wired = wired and after["memoryRegistered"] and after["hooksRegistered"]
            executable = "grok" if after["onPath"] else after["path"]
            result = {**after, "ok": wired, "next": f"{executable} login" if wired else
                      "Repita pz ai grok-build configure após verificar o serviço ai-memory."}
        else:
            result = before
        print(json.dumps(result, ensure_ascii=False))
        return 0 if result.get("ok", True) else 1
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        print(json.dumps({"ok": False, "error": str(error)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
