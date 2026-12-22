#!/usr/bin/env bash
# Exercise the portable path with a local package, no account or network.
set -euo pipefail
export PZ_ROOT
unset PZ_CLAUDE_ROOT PZ_CLAUDE_CACHE PZ_LOCAL_BIN PZ_STATE PZ_DATA PZ_CONFIG
PZ_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
fixture="$(mktemp -d)"
export HOME="$fixture/home"
export XDG_DATA_HOME="$HOME/.local/share"
export XDG_CACHE_HOME="$HOME/.cache"
export XDG_CONFIG_HOME="$HOME/.config"
export XDG_STATE_HOME="$HOME/.local/state"
echo "Claude fixture: $fixture"
trap 'rm -rf -- "${fixture:?}"' EXIT
mkdir -p "$HOME/Downloads" "$XDG_DATA_HOME/applications"
# Use functions from the real backend with only remote metadata and PID lookup replaced.
source <(sed '$d' "$PZ_ROOT/linux/ai/desktop-apps.sh")

app_fixture() {
    local app="$1/usr/lib/claude-desktop"
    mkdir -p "$app/resources" "$1/usr/bin"
    cp /usr/bin/true "$app/claude-desktop"
    ln -s ../lib/claude-desktop/claude-desktop "$1/usr/bin/claude-desktop"
    python3 - "$app/resources/app.asar" "$2" <<'PY'
import json, struct, sys
body = json.dumps({"version": sys.argv[2]}).encode()
header = json.dumps({"files": {"package.json": {"size": len(body), "offset": "0"}}}).encode()
with open(sys.argv[1], "wb") as f:
    f.write(struct.pack("<IIII", 4, len(header)+8, 0, len(header)) + header + body)
PY
}

app_fixture "$CLAUDE_PORTABLE" 1.0.0
printf 'Exec=%s/usr/bin/claude-desktop %%U\n' "$CLAUDE_PORTABLE" > "$CLAUDE_ENTRY"
if claude_portable; then exit 1; fi
echo 'X-EmuAtlas-Managed=true' >> "$CLAUDE_ENTRY"
claude_portable
app_fixture "$fixture/new" 2.0.0
bsdtar -czf "$fixture/data.tar.gz" -C "$fixture/new" usr
package="$HOME/Downloads/claude.deb"
bsdtar -cf "$package" -C "$fixture" data.tar.gz
digest="$(sha256sum "$package" | cut -d' ' -f1)"
read_claude_metadata() {
    CLAUDE_VERSION=2.0.0
    CLAUDE_FILENAME=pool/claude.deb
    CLAUDE_SIZE="$(stat -c %s "$package")"
    CLAUDE_SHA256="$digest"
}
claude_running_pids() { echo 777; }
if (install_claude); then exit 1; fi
[ "$(installed_claude_version)" = 1.0.0 ]
claude_running_pids() { :; }
(install_claude)
[ "$(installed_claude_version)" = 2.0.0 ]
[ "$(claude_portable_version "$HOME/.local/opt/.claude-backup-1.0.0")" = 1.0.0 ]
(install_claude)
[ ! -e "$CLAUDE_ROOT/current" ]
echo "PASS Claude Desktop portable"
