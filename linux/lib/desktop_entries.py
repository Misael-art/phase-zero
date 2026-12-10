"""Freedesktop desktop-directory lookup and Exec argument escaping."""
from pathlib import Path
import re


def desktop_directory(home: Path, config: Path) -> Path:
    try:
        text = (config / "user-dirs.dirs").read_text(encoding="utf-8")
    except FileNotFoundError:
        text = ""
    match = re.search(r'(?m)^XDG_DESKTOP_DIR="([^"]+)"', text)
    return Path(match.group(1).replace("$HOME", str(home))) if match else home / "Desktop"


def desktop_exec_path(path: Path) -> str:
    # Exec has its own quoting and string escaping, distinct from shell quoting.
    return (str(path).replace("\\", "\\\\\\\\").replace('"', '\\\\"')
            .replace("`", "\\\\`").replace("$", "\\\\$").replace("%", "%%"))
