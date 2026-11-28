"""Import the official Antigravity App archive without downloading it."""

import argparse
import base64
import json
import os
import platform
import socket
import tarfile
import tempfile
from pathlib import Path


VERSION = "2.36.0"
RELEASE_URL = (
    "https://storage.googleapis.com/antigravity-public/antigravity-hub/"
    f"{VERSION}-5596661662220288"
)
# Content length and CRC32C from the official Google Cloud Storage objects.
RELEASE_ASSETS = {
    "x86_64": ("x64", 213_918_294, "ydBZHA=="),
    "aarch64": ("arm", 206_829_464, "omp7Jg=="),
}
MAX_UNPACKED_BYTES = 1300 * 1024 * 1024


def release() -> dict:
    try:
        arch, size, crc32c = RELEASE_ASSETS[platform.machine()]
    except KeyError:
        raise ValueError(f"Arquitetura sem pacote Antigravity: {platform.machine()}") from None
    return {
        "version": VERSION,
        "url": f"{RELEASE_URL}/linux-{arch}/Antigravity.tar.gz",
        "sizeBytes": size,
        "crc32c": crc32c,
    }


def verify(source, expected: dict) -> None:
    size = os.fstat(source.fileno()).st_size
    if size != expected["sizeBytes"]:
        raise ValueError(f"Tamanho do arquivo: {size} bytes. Esperado: {expected['sizeBytes']} bytes.")
    with socket.socket(socket.AF_ALG, socket.SOCK_SEQPACKET) as algorithm:
        algorithm.bind(("hash", "crc32c"))
        connection, _ = algorithm.accept()
        with connection:
            while chunk := source.read(256 * 1024):
                connection.sendall(chunk, socket.MSG_MORE)
            actual = int.from_bytes(connection.recv(4), "little").to_bytes(4, "big")
    if actual != base64.b64decode(expected["crc32c"]):
        raise ValueError("CRC32C difere do pacote oficial. Baixe o arquivo novamente.")
    source.seek(0)


def unpack(source, destination: Path) -> Path:
    extracted_bytes = 0

    def safe_member(member, path):
        nonlocal extracted_bytes
        extracted_bytes += member.size
        if extracted_bytes > MAX_UNPACKED_BYTES:
            raise ValueError("O pacote excede o limite de extração.")
        return tarfile.data_filter(member, path)

    with tarfile.open(fileobj=source, mode="r|gz") as archive:
        archive.extractall(destination, filter=safe_member)
    candidates = [destination / "antigravity", *destination.glob("*/antigravity")]
    for binary in candidates:
        if binary.is_file() and not binary.is_symlink() and os.access(binary, os.X_OK):
            return binary.parent
    raise ValueError("Executável oficial Antigravity ausente no pacote.")


def install(archive: Path, root: Path, expected: dict) -> None:
    version_root = root / expected["version"]
    if os.path.lexists(version_root):
        raise ValueError(f"Destino já existe: {version_root}")
    root.mkdir(parents=True, exist_ok=True)
    with archive.open("rb") as source, tempfile.TemporaryDirectory(dir=root) as temp:
        verify(source, expected)
        stage = Path(temp)
        payload = stage / "release"
        payload.mkdir()
        unpack(source, stage / "extract").rename(payload / "app")
        (payload / "release.json").write_text(json.dumps(expected) + "\n", encoding="utf-8")
        payload.rename(version_root)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("plan", "verify", "install"))
    parser.add_argument("archive", type=Path, nargs="?")
    parser.add_argument("root", type=Path, nargs="?")
    args = parser.parse_args()
    try:
        expected = release()
        if args.action == "plan":
            print(json.dumps(expected))
        elif args.action == "verify" and args.archive:
            with args.archive.open("rb") as source:
                verify(source, expected)
            print(f"Antigravity {expected['version']}: tamanho e CRC32C verificados.")
        elif args.action == "install" and args.archive and args.root:
            install(args.archive, args.root, expected)
        else:
            parser.error("archive required; install also requires root")
    except (OSError, ValueError, tarfile.TarError, EOFError) as error:
        parser.exit(1, f"Antigravity: {error}\n")


if __name__ == "__main__":
    main()
