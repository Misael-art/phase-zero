#!/usr/bin/env python3
"""Codex account profiles in the existing PhaseZero accounts domain.

Metadata contains no credentials. Codex and the Web bridge own their own login
stores. The current installation is referenced in place, never imported/copied.
"""
from __future__ import annotations

import argparse
import colorsys
import datetime as dt
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import uuid

try:
    import fcntl
except ImportError:  # Importable by the shared Windows account page; execution is Linux-only.
    fcntl = None

if __package__ in {None, ""}:
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from linux.lib.pz_hostbackup import backup_file, ledger_record

COLORS = {"azul": "#2563eb", "verde": "#15803d", "roxo": "#7e22ce", "laranja": "#c2410c"}
for _index in range(61):
    # Fixed palette: 64 custom colours plus the reserved primary blue.
    _rgb = colorsys.hsv_to_rgb((_index * 0.61803398875 + 0.02) % 1, 0.72, 0.78)
    COLORS[f"cor-{_index + 5:02d}"] = '#' + ''.join(f'{round(c * 255):02x}' for c in _rgb)
PROFILE_ID = re.compile(r"pz-[0-9a-f]{12}\Z")
DOT_HOME_URL = "https://chatgpt.com/dots/home"
DOT_SHORTCUT_NAME = "Mem · Computador na nuvem"
CHATGPT_UUID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
DOT_CONVERSATION = re.compile(
    rf"https://chatgpt\.com/(?:c/{CHATGPT_UUID}|dots/{CHATGPT_UUID}~[0-9a-f]{{32}})"
)
CURRENT = {"id": "current", "label": "Principal", "color": "azul", "slot": 0}
MAX_PROFILES = 64
WEB_COLORS = {}
for _index in range(MAX_PROFILES + 1):
    # Separate accent family: Web windows never reuse a native account colour.
    _rgb = colorsys.hsv_to_rgb((_index * 0.61803398875 + 0.43) % 1, 0.91, 0.92)
    WEB_COLORS[f"web-{_index + 1:02d}"] = '#' + ''.join(f'{round(c * 255):02x}' for c in _rgb)


def _next_web_color(used: set[str], native: list[str]) -> str:
    def rgb(value):
        return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))
    occupied = [rgb(color) for color in native] + [rgb(WEB_COLORS[key]) for key in used]
    return max((key for key in WEB_COLORS if key not in used),
               key=lambda key: min(sum((a - b) ** 2 for a, b in zip(rgb(WEB_COLORS[key]), other))
                                   for other in occupied))


class ProfileError(RuntimeError):
    pass


def _text(value: str) -> str:
    value = value.strip()
    if not 1 <= len(value) <= 60 or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ProfileError("Apelido deve conter 1–60 caracteres de texto simples.")
    return value


def _private(path: Path) -> None:
    if path.is_symlink():
        raise ProfileError("Diretório de perfil não pode ser um link simbólico.")
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.chmod(0o700)


def _write(path: Path, text: str, mode: int = 0o600) -> None:
    if path.is_symlink():
        raise ProfileError("Arquivo gerenciado não pode ser um link simbólico.")
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(dir=path.parent, prefix=".codex-profile-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.chmod(temporary, mode)
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def _desktop_exec_path(path: Path) -> str:
    # Desktop Entry Exec has its own quoting, distinct from shell quoting.
    return str(path).replace("\\", "\\\\\\\\").replace('"', '\\\\"').replace("`", "\\\\`").replace("$", "\\\\$").replace("%", "%%")


def _dot_shortcut_text(url: str) -> str:
    return (f"[Desktop Entry]\nType=Link\nName={DOT_SHORTCUT_NAME}\n"
            f"Icon=network-server\nURL={url}\nX-PhaseZero-Managed=codex-dot\n")


class CodexProfiles:
    def __init__(self, env: dict[str, str] | None = None) -> None:
        self.env = dict(os.environ if env is None else env)
        for key in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME"):
            anchor = self.env.get("PZ_CODEX_ACCOUNTS_" + key)
            if anchor:
                self.env[key] = anchor
        self.home = Path(self.env.get("HOME") or Path.home())
        self.data = Path(self.env.get("XDG_DATA_HOME") or self.home / ".local/share")
        self.config = Path(self.env.get("XDG_CONFIG_HOME") or self.home / ".config")
        self.root = self.data / "phasezero/ai-accounts/codex-profiles"
        self.runtime_root = self.data / "phasezero/codex"
        self.registry = self.root / "profiles.json"
        self._current = dict(CURRENT)

    def rows(self) -> list[dict]:
        if self.root.is_symlink() or self.registry.is_symlink():
            raise ProfileError("Registro de perfis é um link simbólico; nada foi alterado.")
        try:
            if self.registry.stat().st_size > 64 * 1024:
                raise ProfileError("Registro de perfis excede limite de metadados; arquivo preservado.")
            document = json.loads(self.registry.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self._current = dict(CURRENT)
            return []
        except (OSError, ValueError):
            raise ProfileError("Registro de perfis ilegível; restaure o backup antes de continuar.") from None
        if not isinstance(document, dict) or document.get("schemaVersion") != 1:
            raise ProfileError("Versão desconhecida do registro de perfis.")
        current = document.get("current", {"label": CURRENT["label"], "color": CURRENT["color"]})
        if (not isinstance(current, dict) or not isinstance(current.get("label"), str)
                or current.get("color") not in COLORS):
            raise ProfileError("Identificação da conta atual inválida.")
        self._current = {**CURRENT, "label": _text(current["label"])}
        for key in ("webColor", "webEnabled"):
            if key in current:
                self._current[key] = current[key]
        rows = document.get("profiles")
        if not isinstance(rows, list) or len(rows) > MAX_PROFILES:
            raise ProfileError("Registro de perfis inválido.")
        ids, slots = set(), set()
        for row in rows:
            if (not isinstance(row, dict) or not PROFILE_ID.fullmatch(str(row.get("id", "")))
                    or set(row) - {"id", "label", "color", "slot", "archived", "webColor", "webEnabled"}
                    or row.get("color") not in COLORS or type(row.get("slot")) is not int
                    or not 1 <= row["slot"] <= MAX_PROFILES
                    or row["id"] in ids or row["slot"] in slots
                    or type(row.get("archived", False)) is not bool
                    or not isinstance(row.get("label"), str)):
                raise ProfileError("Registro de perfis inválido; nenhuma conta foi selecionada.")
            _text(row["label"])
            ids.add(row["id"])
            slots.add(row["slot"])
        web_colors = set()
        for row in [self._current, *rows]:
            if "webEnabled" in row and type(row["webEnabled"]) is not bool:
                raise ProfileError("Preferência Web inválida; registro preservado.")
            if "webColor" in row:
                if (not isinstance(row["webColor"], str) or row["webColor"] not in WEB_COLORS
                        or row["webColor"] in web_colors):
                    raise ProfileError("Cor Web inválida ou repetida; registro preservado.")
                web_colors.add(row["webColor"])
        return rows

    @contextmanager
    def locked(self):
        if fcntl is None:
            raise ProfileError("Perfis Codex gerenciados estão disponíveis neste fluxo apenas no Linux.")
        _private(self.root)
        fd = os.open(self.root / "registry.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "w") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX)
            yield

    def _save(self, rows: list[dict]) -> None:
        backup_file(self.registry, module="ai-codex-profiles")
        _write(self.registry, json.dumps({"schemaVersion": 1, "profiles": rows,
                                         "current": {key: self._current[key] for key in
                                                     ("label", "color", "webColor", "webEnabled")
                                                     if key in self._current}}, indent=2) + "\n")
        ledger_record(module="ai-codex-profiles", action="metadata", modified=[str(self.registry)],
                      reversible=True)

    def get(self, profile_id: str) -> dict:
        if profile_id == "current":
            self.rows()
            return dict(self._current)
        for row in self.rows():
            if row["id"] == profile_id:
                return row
        raise ProfileError("Perfil não encontrado. Atualize a lista de contas.")

    def web_colors(self) -> dict[str, str]:
        rows = self.rows()
        profiles = [self._current, *rows]
        assigned = {r["id"]: r["webColor"] for r in profiles if "webColor" in r}
        used = set(assigned.values())
        for row in profiles:
            if row["id"] not in assigned:
                color = _next_web_color(used, [COLORS[r['color']] for r in profiles])
                assigned[row["id"]] = color
                used.add(color)
        return assigned

    def web_access(self, row: dict) -> dict:
        from linux.ai.quota_meter import subscription_claims, parse_time
        try:
            claims = subscription_claims(self.native_home(row) / "auth.json")
        except (OSError, ValueError, TypeError, AttributeError):
            claims = {}
        until = parse_time(claims.get("subscriptionUntil"))
        expired = until is not None and until <= dt.datetime.now(dt.timezone.utc)
        plan = claims.get("plan")
        default = plan in {"Pro", "Pro Lite"} and not expired
        return {"plan": plan or "unknown", "source": "local-subscription-claims",
                "expired": expired, "defaultEnabled": default,
                "preference": "auto" if "webEnabled" not in row else "on" if row["webEnabled"] else "off",
                "enabled": row.get("webEnabled", default)}

    def set_web_policy(self, profile_id: str, mode: str) -> dict:
        if mode not in {"auto", "on", "off"}:
            raise ProfileError("Preferência Web desconhecida.")
        with self.locked():
            rows = self.rows()
            row = self._current if profile_id == "current" else next((r for r in rows if r["id"] == profile_id), None)
            if row is None:
                raise ProfileError("Perfil não encontrado.")
            if mode == "auto":
                row.pop("webEnabled", None)
            else:
                row["webEnabled"] = mode == "on"
            self._save(rows)
        return {"profileId": profile_id, "webAccess": self.web_access(row), "runningSessionsPreserved": True}

    def require_web_enabled(self, row: dict) -> None:
        if not self.web_access(row)["enabled"]:
            raise ProfileError("Codex Web desabilitado nesta conta. O modo automático habilita Pro e Pro Lite. "
                               "Ajuste Acesso Web no painel.")

    def add(self, label: str, color: str | None = None) -> dict:
        label = _text(label)
        with self.locked():
            rows = self.rows()
            if len(rows) >= MAX_PROFILES:
                raise ProfileError('Limite local de 64 perfis atingido.')
            used_colors = {'azul', *(row['color'] for row in rows)}
            if color is None:
                color = next((key for key in COLORS if key not in used_colors), None)
            if color not in COLORS or color in used_colors:
                raise ProfileError('Cor indisponível ou já usada por outro perfil. Escolha outra cor.')
            used = {row["slot"] for row in rows}
            available = sorted(set(range(1, MAX_PROFILES + 1)) - used)
            if not available:
                raise ProfileError("Limite local de 64 perfis atingido.")
            row = {"id": "pz-" + uuid.uuid4().hex[:12], "label": label,
                   "color": color, "slot": available[0]}
            assigned = self.web_colors()
            self._current["webColor"] = assigned["current"]
            row["webColor"] = _next_web_color(set(assigned.values()),
                                              [COLORS[r['color']] for r in [self._current, *rows, row]])
            rows.append(row)
            self._save(rows)
        return row

    def rename(self, profile_id: str, label: str, color: str) -> dict:
        label = _text(label)
        if color not in COLORS:
            raise ProfileError("Cor desconhecida.")
        with self.locked():
            rows = self.rows()
            row = self._current if profile_id == "current" else next((r for r in rows if r["id"] == profile_id), None)
            if row is None:
                raise ProfileError("Perfil não encontrado.")
            if ((profile_id == 'current' and color != 'azul')
                    or (profile_id != 'current' and (color == 'azul' or any(
                        r['id'] != profile_id and r['color'] == color for r in rows)))):
                raise ProfileError('Cor reservada ou já usada por outro perfil. Escolha outra cor.')
            row.update(label=label, color=color)
            self._save(rows)
        self.sync_appearance(row)
        if not row.get("archived"):
            self.shortcuts(profile_id, existing_only=True)
        return row

    def archive(self, profile_id: str, *, restore: bool = False) -> dict:
        if profile_id == "current":
            raise ProfileError("Instalação atual é preservada; gerencie seu logout dentro do Codex.")
        with self.locked():
            rows = self.rows()
            row = next((r for r in rows if r["id"] == profile_id), None)
            if row is None:
                raise ProfileError("Perfil não encontrado.")
            row["archived"] = not restore
            self._save(rows)
        if not restore:
            for folder in (self.data / "applications", self.desktop_dir()):
                for surface in ("desktop", "cli", "web", "browser"):
                    target = folder / f"phasezero-codex-{profile_id}-{surface}.desktop"
                    if (target.is_file() and not target.is_symlink()
                            and "X-PhaseZero-Managed=codex-profiles" in target.read_text(encoding="utf-8")):
                        backup_file(target, module="ai-codex-profiles")
                        target.unlink()
        return {"profileId": profile_id, "archived": not restore,
                "sessionsPreserved": True, "runningAppsTouched": False}

    def require_active(self, profile_id: str) -> dict:
        row = self.get(profile_id)
        self._check_paths(row)
        if row.get("archived"):
            raise ProfileError("Perfil arquivado. Restaure este ID antes de abrir ou criar atalhos.")
        return row

    def _profile_processes(self, row: dict) -> list[int]:
        """Read-only ownership probe; never stop apps or match profile nicknames."""
        base = str(self.profile_base(row))
        found = []
        for entry in Path('/proc').iterdir():
            if not entry.name.isdigit():
                continue
            try:
                if entry.stat().st_uid != os.getuid():
                    continue
                # Zombies have no live handles and must not block recovery.
                if (entry / 'stat').read_text().rsplit(')', 1)[1].split()[0] == 'Z':
                    continue
                # Desktop daemons such as kwin/sd-pam are non-dumpable even
                # for their user. Their private environment is not needed;
                # keep checking public argv and executable independently.
                try:
                    values = (entry / 'environ').read_bytes().split(b'\0')
                except PermissionError:
                    values = []
                owned = any(
                    key in {b'CODEX_HOME', b'XDG_CONFIG_HOME', b'XDG_STATE_HOME',
                            b'XDG_CACHE_HOME', b'CODEX_ELECTRON_USER_DATA_DIR',
                            b'CODEX_WEB_GPT_LAUNCHER_DATA_DIR', b'PZ_CHATGPT_WEB_ROOT'}
                    and os.fsdecode(value).startswith(base + '/')
                    for item in values if b'=' in item
                    for key, value in [item.split(b'=', 1)]
                )
                # Electron/Chromium may clear their environment and collapse argv.
                command = os.fsdecode((entry / 'cmdline').read_bytes())
                owned |= bool(re.search(r'(?:^|[\s\x00=])' + re.escape(base) + r'/', command))
                try:
                    owned |= os.readlink(entry / 'exe').startswith(base + '/')
                except PermissionError:
                    pass
                if owned:
                    found.append(int(entry.name))
            except (FileNotFoundError, ProcessLookupError):
                continue
            except PermissionError:
                raise ProfileError('Não foi possível verificar processos do usuário; limpeza bloqueada.') from None
        return sorted(found)

    def _removal_plan(self, row: dict) -> dict:
        if row['id'] == 'current':
            raise ProfileError('Codex padrão e seu Codex Web são protegidos contra exclusão.')
        self._check_paths(row)
        if self._profile_processes(row):
            raise ProfileError('Perfil ainda em uso. Use Sair no Desktop e feche CLI/navegador deste perfil antes de excluir.')
        bridge = self.bridge(row)
        if bridge.launcher_active():
            raise ProfileError('Codex Web deste perfil está ativo. Encerre seu launcher antes de excluir.')
        targets = [self.profile_base(row)]
        for folder in (self.data / 'applications', self.desktop_dir()):
            targets.extend(folder / f"phasezero-codex-{row['id']}-{surface}.desktop"
                           for surface in ('desktop', 'cli', 'web', 'browser'))
            targets.extend(folder / name for name in bridge.paths.shortcut_entries.values())
        targets.append(bridge.paths.managed_autostart)
        if bridge.paths.runtime:
            targets.append(bridge.paths.runtime)
        runtime = self.env.get('XDG_RUNTIME_DIR')
        desktop_runtime = set()
        if runtime:
            for mode in ('native', 'web'):
                port = self.profile_env(row, mode)['CODEX_WEBVIEW_PORT']
                directory = Path(runtime) / 'codex-desktop/instances' / f'port-{port}'
                if directory.exists():
                    if bridge.runner.port_in_use(int(port)):
                        raise ProfileError('Porta Desktop ainda em uso; limpeza bloqueada para preservar a instância.')
                    desktop_runtime.add(directory)
                    targets.append(directory)
        existing = []
        for target in dict.fromkeys(targets):
            if any(parent.is_symlink() for parent in (target, *target.parents)):
                raise ProfileError('Caminho de limpeza redirecionado por link simbólico; nada removido.')
            if not target.exists():
                continue
            if target == self.profile_base(row) or target == bridge.paths.runtime or target in desktop_runtime:
                if not target.is_dir() or target.stat().st_uid != os.getuid():
                    raise ProfileError('Diretório do perfil com proprietário/tipo inesperado; preservado.')
            else:
                mode = target.stat()
                if not stat.S_ISREG(mode.st_mode) or mode.st_uid != os.getuid() or mode.st_size > 65536:
                    raise ProfileError('Atalho de perfil alterado por terceiros; preservado.')
                text = target.read_text(encoding='utf-8')
                if target == bridge.paths.managed_autostart:
                    managed = text == bridge.autostart_entry_text()
                elif target.name in bridge.paths.shortcut_entries.values():
                    managed = str(bridge.paths.root) in text
                else:
                    managed = 'X-PhaseZero-Managed=codex-profiles' in text
                if not managed:
                    raise ProfileError('Atalho de perfil alterado por terceiros; preservado.')
            existing.append(target)
        ephemeral = {bridge.paths.runtime, *desktop_runtime}
        return {'row': row, 'paths': [p for p in existing if p not in ephemeral],
                'runtime': [p for p in existing if p in ephemeral]}

    def remove(self, profile_id: str | None = None, *, all_custom: bool = False,
               dry_run: bool = False) -> dict:
        """Detach custom installations; retain private, inactive recovery data.

        Preflight every account before touching any. Unknown/live ownership blocks
        cleanup instead of killing a primary app or losing an in-flight write.
        """
        if all_custom == (profile_id is not None):
            raise ProfileError('Selecione um perfil ou todas as instalações personalizadas.')
        with self.locked():
            rows = self.rows()
            selected = rows if all_custom else [self.get(profile_id)]
            plans = [self._removal_plan(row) for row in selected]
            result = {'removed': 0, 'selected': len(plans), 'primaryPreserved': True,
                      'primaryWebPreserved': True, 'dryRun': dry_run,
                      'remoteRevocation': False}
            if dry_run or not plans:
                return result
            recovery_root = self.root / 'removed'
            _private(recovery_root)
            recovery = recovery_root / uuid.uuid4().hex
            _private(recovery)
            # Same-filesystem rename keeps credentials out of logs and avoids
            # duplicating package/session data. Runtime sockets are disposable,
            # not copied across filesystems (copytree cannot copy Unix sockets).
            previous = self.registry.read_text() if self.registry.exists() else None
            moves = []
            try:
                manifest = {'schemaVersion': 1, 'profiles': selected, 'moves': []}
                for plan in plans:
                    for source in plan['paths']:
                        destination = recovery / str(len(manifest['moves']))
                        manifest['moves'].append({'source': str(source), 'backup': str(destination)})
                _write(recovery / 'manifest.json', json.dumps(manifest, indent=2) + '\n')
                for item in manifest['moves']:
                    source, destination = Path(item['source']), Path(item['backup'])
                    shutil.move(str(source), str(destination))
                    moves.append((source, destination))
                removed = {row['id'] for row in selected}
                self._save([row for row in rows if row['id'] not in removed])
                ledger_record(module='ai-codex-profiles', action='remove',
                              modified=[str(self.registry), *(str(source) for source, _ in moves)],
                              backups=[str(recovery / 'manifest.json')],
                              reversible=True)
            except Exception:
                for source, destination in reversed(moves):
                    shutil.move(str(destination), str(source))
                if previous is not None:
                    _write(self.registry, previous)
                raise
            runtime_remaining = []
            for plan in plans:
                for directory in plan.get('runtime', []):
                    try:
                        shutil.rmtree(directory)
                    except FileNotFoundError:
                        pass
                    except OSError:
                        runtime_remaining.append(str(directory))
            return {**result, 'removed': len(plans), 'recovery': str(recovery),
                    'ok': not runtime_remaining,
                    'runtimeRemaining': runtime_remaining,
                    'guidance': 'Dados fora do ambiente ativo, em recuperação privada. '
                                'Conectores e túneis remotos não são revogados pela limpeza local.'}

    def profile_base(self, row: dict) -> Path:
        # Linux AF_UNIX paths are limited to 107 bytes. Keep runtime homes
        # shorter than the account metadata domain; never symlink credentials.
        return self.root / 'primary' if row['id'] == 'current' else self.runtime_root / row["id"]

    def browser_home(self, row: dict) -> Path:
        legacy = self.runtime_root / 'current/browser'
        if row['id'] == 'current' and legacy.exists():
            if any(p.is_symlink() for p in (legacy, *legacy.parents)):
                raise ProfileError('Perfil de navegador redirecionado; sessão preservada.')
            return legacy
        return self.profile_base(row) / 'browser'

    @staticmethod
    def check_desktop_socket_path(codex_home: Path) -> None:
        if len(os.fsencode(codex_home / "ipc/ipc.sock")) > 107:
            raise ProfileError("Caminho do perfil excede limite de socket Linux (107 bytes). Use XDG_DATA_HOME mais curto para novos perfis.")

    def _check_paths(self, row: dict) -> None:
        if row["id"] == "current":
            return
        base = self.profile_base(row)
        native_desktop = base / "desktop/native"
        paths = [self.root, self.runtime_root, base, *(base / name for name in ("native", "web", "browser", "desktop")),
                 native_desktop, *(native_desktop / name for name in ("config", "state", "cache", "electron")),
                 *(base / "web" / name for name in ("core-home", "codex-home", "launcher-data", "packages"))]
        if any(path.is_symlink() for path in paths):
            raise ProfileError("Perfil redirecionado por link simbólico; acesso bloqueado para preservar contas.")

    def native_home(self, row: dict) -> Path:
        self._check_paths(row)
        return self.home / ".codex" if row["id"] == "current" else self.profile_base(row) / "native"

    @staticmethod
    def desktop_profiles_supported() -> bool:
        """The Linux launcher must isolate Electron as well as CODEX_HOME."""
        from linux.ai.chatgpt_web_bridge import desktop_profiles_supported
        return desktop_profiles_supported()

    def profile_env(self, row: dict, mode: str = "native") -> dict[str, str]:
        env = dict(self.env)
        for key, folder in (("XDG_DATA_HOME", ".local/share"), ("XDG_CONFIG_HOME", ".config"),
                            ("XDG_STATE_HOME", ".local/state"), ("XDG_CACHE_HOME", ".cache")):
            env["PZ_CODEX_ACCOUNTS_" + key] = self.env.get(key) or str(self.home / folder)
        # Calling from a Web/another Codex window must never inherit its route,
        # API-key provider, authentication override or Electron instance.
        for key in list(env):
            if key.startswith(("CODEX_", "PZ_CHATGPT_WEB_", "PZ_LIVE_CODEX_", "OPENAI_")):
                env.pop(key)
        env.pop("ELECTRON_RUN_AS_NODE", None)
        env["CODEX_HOME"] = str(self.native_home(row))
        if row["id"] != "current":
            base = self.profile_base(row) / "desktop" / mode
            for name, folder in (("XDG_CONFIG_HOME", "config"), ("XDG_STATE_HOME", "state"),
                                 ("XDG_CACHE_HOME", "cache")):
                env[name] = str(base / folder)
            port = 22100 + row["slot"] * 4 + (1 if mode == "web" else 0)
            env["CODEX_WEBVIEW_PORT"] = str(port)
            # Fixed port keeps the launcher's Electron storage path stable.
            env["CODEX_MULTI_LAUNCH_PORT_RANGE"] = f"{port}-{port}"
            env["CODEX_ELECTRON_USER_DATA_DIR"] = str(base / "electron")
        return env

    def prepare_native(self, row: dict) -> None:
        if row["id"] == "current":
            return
        _private(self.root)
        _private(self.runtime_root)
        _private(self.profile_base(row))
        native = self.native_home(row)
        _private(native)
        target = native / "config.toml"
        if not target.exists():
            _write(target, '# PhaseZero isolated Codex account; Codex owns authentication.\n'
                   'cli_auth_credentials_store = "file"\nforced_login_method = "chatgpt"\n'
                   'sandbox_mode = "workspace-write"\napproval_policy = "on-request"\n')
            ledger_record(module="ai-codex-profiles", action="prepare", created=[str(target)],
                          reversible=True)
        self.prepare_desktop_dirs(row)
        self.sync_appearance(row)

    def sync_appearance(self, row: dict) -> int:
        """Native accounts keep their colour; every Web window has a separate one."""
        self._check_paths(row)
        from linux.ai.chatgpt_web_bridge import BridgeError, sync_account_appearance
        accent = COLORS[row['color']]
        web_accent = WEB_COLORS[row.get('webColor') or self.web_colors()[row['id']]]
        bridge = self.bridge(row)
        changed = 0
        targets = [(bridge.paths.codex_config, web_accent)]
        if row['id'] != 'current':
            targets.append((self.native_home(row) / 'config.toml', accent))
        for path, selected_accent in targets:
            if not path.is_file():
                continue
            try:
                updated = sync_account_appearance(
                    path, selected_accent, lambda target: backup_file(target, module='ai-codex-profiles'))
            except BridgeError as error:
                raise ProfileError(str(error)) from None
            if updated:
                changed += 1
                ledger_record(module='ai-codex-profiles', action='appearance',
                              modified=[str(path)], reversible=True)
        if bridge.paths.state.is_file():
            state = bridge.load_state()
            if state.get('accountAppearanceAccent') != web_accent:
                backup_file(bridge.paths.state, module='ai-codex-profiles')
                state['accountAppearanceAccent'] = web_accent
                bridge.save_state(state)
        return changed

    def prepare_desktop_dirs(self, row: dict) -> int:
        """Repair folder discovery for existing/new native and Web desktops."""
        if row["id"] == "current":
            return 0
        from linux.ai.chatgpt_web_bridge import sync_desktop_user_dirs
        self._check_paths(row)
        changed = 0
        for mode in ("native", "web"):
            target = self.profile_base(row) / "desktop" / mode / "config"
            existed = (target / "user-dirs.dirs").exists()
            if sync_desktop_user_dirs(self.home, self.config, target,
                                      lambda path: backup_file(path, module="ai-codex-profiles")):
                changed += 1
                ledger_record(module="ai-codex-profiles", action="desktop-directories",
                              created=[] if existed else [str(target / "user-dirs.dirs")],
                              modified=[str(target / "user-dirs.dirs")] if existed else [], reversible=True)
        return changed

    def bridge(self, row: dict):
        from linux.ai.chatgpt_web_bridge import Bridge
        env = self.profile_env(row, "web")
        # Bridge's persistent paths use the account domain, not the desktop XDG.
        env["XDG_DATA_HOME"] = str(self.data)
        env["XDG_CONFIG_HOME"] = str(self.config)
        env["PZ_LIVE_CODEX_HOME"] = str(self.native_home(row))
        env["PZ_CHATGPT_WEB_NO_DOWNLOAD"] = "1"
        if row["id"] != "current":
            env["PZ_CHATGPT_WEB_INSTANCE"] = row["id"]
            env["PZ_CHATGPT_WEB_SLOT"] = str(row["slot"])
            env["PZ_CHATGPT_WEB_ROOT"] = str(self.profile_base(row) / "web")
        web_color = row.get('webColor') or self.web_colors().get(row['id'])
        if web_color:
            env['PZ_CHATGPT_WEB_ACCOUNT_COLOR'] = WEB_COLORS[web_color]
        return Bridge(env=env)

    def local_activity(self, profile_id: str, *, hidden: bool = True, include_web: bool = True):
        """Read per-thread accounting metadata for the local dialog only."""
        import hashlib
        import sqlite3
        from contextlib import closing

        def sample(home: Path):
            db = home / "state_5.sqlite"
            try:
                if (db.resolve() != db or not db.is_file()
                        or any(Path(str(db) + suffix).is_symlink() for suffix in ("-wal", "-shm", "-journal"))):
                    return None
                with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True, timeout=0.05)) as conn:
                    conn.execute("PRAGMA trusted_schema=OFF")
                    # In current Codex, title may be the entire first user message.
                    # Only request explicit names when the panel allows identities.
                    columns = {row[1] for row in conn.execute("PRAGMA table_info(threads)")}
                    fields = ["model", "updated_at", "created_at"]
                    if not hidden:
                        fields += ["name", "agent_nickname", "cwd"]
                    selected = ", ".join(key if key in columns else "NULL" for key in fields)
                    # Never compare truncated lists. A thread outside the first
                    # sample would appear to consume its entire history.
                    rows = conn.execute(f"SELECT id, tokens_used, {selected} FROM threads LIMIT 5001").fetchall()
                    if len(rows) > 5000:
                        return None
                    data = {}
                    for key, tokens, *values in rows:
                        if not isinstance(key, str) or not isinstance(tokens, int) or tokens < 0:
                            return None
                        item = dict(zip(fields, values))
                        item["tokens"] = tokens
                        if "cwd" in item:
                            item["project"] = Path(item.pop("cwd") or "").name
                        data[hashlib.sha256(key.encode()).hexdigest()] = item
                    return data
            except (OSError, RuntimeError, sqlite3.Error, TypeError, ValueError):
                return None

        row = self.get(profile_id)
        if row.get("archived"):
            raise ProfileError("Perfil arquivado.")
        result = {"Codex instalado": sample(self.native_home(row))}
        if include_web:
            result["Codex Web"] = sample(self.bridge(row).paths.codex_home)
        return result

    def web_snapshot(self, row: dict) -> dict:
        from linux.ai.chatgpt_web_bridge import BridgeError, DEFAULT_WEB_MODE
        bridge = self.bridge(row)
        try:
            state = bridge.load_state()
        except BridgeError:
            return {"configured": False, "supported": False, "stateUnreadable": True}
        config = bridge.upstream_config() or {}
        package = bridge.package_state(verify=False)
        version = bridge.package_plan(bridge.asset()) if package["state"] != "unsupported" else None
        shared = (bridge.paths.pin_root / "packages" / version["version"] / bridge.asset()["name"]
                  if bridge.paths.instance and version else None)
        try:
            reusable = bool(shared and shared.is_file() and shared.stat().st_size == version["size"])
        except OSError:
            reusable = False
        return {"configured": bool(state.get("optIn") and config.get("mode") in {"browser-only", "full"}),
                "mode": config.get("mode"), "desiredMode": state.get("desiredMode", DEFAULT_WEB_MODE),
                "optIn": bool(state.get("optIn")), "supported": bool(version),
                "downloadAvailable": bool(version and bridge.downloaded_appimage(bridge.asset())),
                "packageAvailable": package["state"] == "present-unchecked" or reusable,
                "visibleModels": bridge.visible_web_models(),
                "lastWebDelivery": bridge.last_web_delivery(),
                "temporaryChats": config.get("useTemporaryChats"),
                "sandboxMode": bridge.sandbox_status()["effectiveSandbox"],
                "package": version, "lastToolTest": bridge.last_tool_test(state)}

    def status(self) -> dict:
        profiles = self.rows()
        rows = [dict(self._current), *(row for row in reversed(profiles) if not row.get("archived")),
                *(row for row in reversed(profiles) if row.get("archived"))]
        colors = self.web_colors()
        rows = [{**row, "webColor": colors[row['id']]} for row in rows]
        # Local evidence only. Presence must never be called authenticated.
        profiles = []
        for row in rows:
            try:
                self._check_paths(row)
            except ProfileError:
                # Never follow a redirected path, even to discover credentials.
                profiles.append({**row, "pathBlocked": True, "nativeCredential": "unknown",
                                 "session": "unverified", "quota": "unknown",
                                 "web": {"configured": False, "supported": False},
                                 "webConfigured": False, "webAccess": {"enabled": False}})
                continue
            web = self.web_snapshot(row)
            credential = (self.native_home(row) / "auth.json").is_file()
            profiles.append({**row, "nativeCredential": "present" if credential else "unknown",
                             "session": "unverified", "quota": "unknown", "web": web,
                             "webConfigured": web["configured"], "webAccess": self.web_access(row)})
        web_desktop = self.bridge(self._current).desktop_runtime()
        return {"schemaVersion": 1, "profiles": profiles,
            "cliInstalled": bool(shutil.which("codex", path=self.env.get("PATH"))),
            "desktopInstalled": bool(web_desktop or shutil.which("codex-desktop", path=self.env.get("PATH"))),
            "webDesktopAvailable": web_desktop is not None}

    @staticmethod
    def icon_svg(row: dict, *, web_color: str | None = None) -> str:
        template = (Path(__file__).with_name('assets') / 'codex-account.svg').read_text()
        if row['id'] == 'current' and web_color is None:
            return template
        accent = WEB_COLORS[web_color] if web_color else COLORS[row['color']]
        rgb = tuple(int(accent[i:i + 2], 16) for i in (1, 3, 5))
        top = '#' + ''.join(f'{round(c + (255-c)*0.38):02x}' for c in rgb)
        bottom = '#' + ''.join(f'{round(c*0.90):02x}' for c in rgb)
        return template.replace('#aaa0ff', top).replace('#433bff', bottom)

    def launch(self, profile_id: str, surface: str) -> dict:
        with self.locked():
            return self._launch(profile_id, surface)

    def _launch(self, profile_id: str, surface: str) -> dict:
        row = self.require_active(profile_id)
        if surface == "web":
            self.require_web_enabled(row)
            bridge = self.bridge(row)
            bridge.require_opt_in(bridge.load_state())
            bridge.require_surface("desktop")
            if row["id"] != "current":
                self.check_desktop_socket_path(bridge.paths.codex_home)
            self.prepare_native(row)
            if not bridge.upstream_config():
                raise ProfileError("Prepare o Codex Web antes de abrir.")
            return bridge.open_profile("web")
        self.prepare_native(row)
        env = self.profile_env(row)
        if surface == "browser":
            browser = next((shutil.which(name, path=self.env.get("PATH")) for name in
                            ("chromium", "google-chrome", "chromium-browser")
                            if shutil.which(name, path=self.env.get("PATH"))), None)
            if not browser:
                raise ProfileError("Chromium/Chrome não encontrado; instale pelo painel Aplicativos.")
            profile = self.browser_home(row)
            _private(self.runtime_root)
            _private(profile.parent)
            _private(profile)
            command = [browser, f"--user-data-dir={profile}", f"--class=phasezero-codex-{profile_id}-browser",
                       "--new-window", "https://chatgpt.com/codex"]
        elif surface == "desktop":
            from linux.ai.chatgpt_web_bridge import find_official_desktop, focus_desktop_instance

            isolated = profile_id != "current"
            executable = shutil.which("codex-desktop", path=env.get("PATH"))
            if isolated:
                self.check_desktop_socket_path(self.native_home(row))
            if executable and (not isolated or self.desktop_profiles_supported()):
                command = [executable]
                if isolated:
                    with socket.socket() as probe:
                        probe.settimeout(0.2)
                        port = int(env["CODEX_WEBVIEW_PORT"])
                        if probe.connect_ex(("127.0.0.1", port)) == 0:
                            pid = focus_desktop_instance(env)
                            if pid is not None:
                                return {"started": False, "focused": True, "profileId": profile_id,
                                        "surface": surface, "pid": pid}
                            raise ProfileError("Janela deste perfil já aberta ou porta ocupada. Selecione a janela pelo ícone da conta.")
                    command.append("--new-instance")
            elif official := find_official_desktop():
                command = [official]
                if isolated:
                    electron = Path(env.pop("CODEX_ELECTRON_USER_DATA_DIR"))
                    _private(electron.parent)
                    _private(electron)
                    env.pop("CODEX_WEBVIEW_PORT")
                    env.pop("CODEX_MULTI_LAUNCH_PORT_RANGE")
                    env["CODEX_ELECTRON_USER_DATA_PATH"] = str(electron)
                    command.append(f"--user-data-dir={electron}")
            else:
                if executable:
                    raise ProfileError("Launcher Desktop sem isolamento de múltiplas contas comprovado. CLI continua disponível.")
                raise ProfileError("Codex Desktop não instalado; use Preparar Codex Desktop no painel.")
            if isolated:
                command.append(f"--class=phasezero-codex-{profile_id}")
        else:
            raise ProfileError("Superfície desconhecida.")
        process = subprocess.Popen(command, env=env, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   start_new_session=True)
        return {"started": True, "profileId": profile_id, "surface": surface, "pid": process.pid}

    def cli_command(self, profile_id: str, args: list[str], *, login: bool = False) -> tuple[list[str], dict]:
        row = self.require_active(profile_id)
        executable = shutil.which("codex", path=self.env.get("PATH"))
        if not executable:
            raise ProfileError("Codex CLI não instalado; use pz ai setup codex.")
        self.prepare_native(row)
        return [executable, *(["login"] if login else args)], self.profile_env(row)

    def terminal(self, profile_id: str, task: str) -> dict:
        with self.locked():
            return self._terminal(profile_id, task)

    def _terminal(self, profile_id: str, task: str) -> dict:
        row = self.require_active(profile_id)
        if task.startswith("web-"):
            self.require_web_enabled(row)
        pz = Path(__file__).resolve().parents[1] / "pz"
        command = [str(pz), "ai", "codex-profiles"]
        if task == "web-key":
            command += ["web", profile_id, "tunnel", "key", "store"]
            if shutil.which("kdialog", path=self.env.get("PATH")):
                command.append("--password-dialog")
        elif task in {"web-setup", "web-setup-browser"}:
            command += ["web", profile_id, "setup"]
            if task == "web-setup-browser":
                command += ["--mode", "browser-only"]
        else:
            command += [task, profile_id]
        terminal = next((name for name in ("konsole", "gnome-terminal", "xterm")
                         if shutil.which(name, path=self.env.get("PATH"))), None)
        if terminal is None:
            raise ProfileError("Terminal não encontrado. Execute login pelo comando do perfil.")
        title = "Codex · " + self.get(profile_id)["label"]
        hold = ["--hold"] if task.startswith("web-") else []
        prefix = {"konsole": ["konsole", "--separate", *hold, "-p", f"tabtitle={title}", "-e"],
                  "gnome-terminal": ["gnome-terminal", "--title", title, "--"],
                  "xterm": ["xterm", *(["-hold"] if hold else []), "-T", title, "-e"]}[terminal]
        process = subprocess.Popen(prefix + command, env=self.env, stdin=subprocess.DEVNULL,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   start_new_session=True)
        return {"started": True, "profileId": profile_id, "task": task, "pid": process.pid}

    def desktop_dir(self) -> Path:
        try:
            text = (self.config / "user-dirs.dirs").read_text(encoding="utf-8")
        except FileNotFoundError:
            text = ""
        match = re.search(r'(?m)^XDG_DESKTOP_DIR="([^"]+)"', text)
        return Path(match.group(1).replace("$HOME", str(self.home))) if match else self.home / "Desktop"

    def dot_shortcut_path(self) -> Path:
        desktop = self.desktop_dir()
        if not desktop.is_absolute() or desktop == self.home or not desktop.is_dir():
            raise ProfileError("A pasta Área de trabalho não está disponível.")
        return desktop / f"{DOT_SHORTCUT_NAME}.desktop"

    def dot_conversation(self) -> str | None:
        path = self.dot_shortcut_path()
        try:
            if not stat.S_ISREG(path.lstat().st_mode):
                raise ProfileError("Já existe um item com esse nome na Área de trabalho.")
            with path.open(encoding="utf-8") as handle:
                content = handle.read(1024)
        except FileNotFoundError:
            return None
        except (OSError, UnicodeError):
            raise ProfileError("Não foi possível ler o atalho do Mem na Área de trabalho.") from None
        match = re.search(r"(?m)^URL=(.+)$", content)
        if match and DOT_CONVERSATION.fullmatch(match[1]) and content == _dot_shortcut_text(match[1]):
            return match[1]
        raise ProfileError("Já existe um item com esse nome na Área de trabalho. Renomeie-o para criar o atalho.")

    def save_dot_shortcut(self, value: str) -> None:
        url = value.strip()
        if len(value) >= 1024 or not DOT_CONVERSATION.fullmatch(url):
            raise ProfileError("Use o endereço da conversa privada do Dot no ChatGPT, sem parâmetros ou fragmentos.")
        path = self.dot_shortcut_path()
        self.dot_conversation()
        try:
            _write(path, _dot_shortcut_text(url))
        except OSError:
            raise ProfileError("Não foi possível gravar o atalho do Mem na Área de trabalho.") from None

    def shortcuts(self, profile_id: str, *, existing_only: bool = False) -> dict:
        row = self.require_active(profile_id)
        self.sync_appearance(row)
        folders = [self.data / "applications"]
        if self.desktop_dir().is_dir():
            folders.append(self.desktop_dir())
        if existing_only and not any(
                (folder / self.entry_name(row, surface)).is_file()
                for folder in folders for surface in ("desktop", "cli", "web", "browser")):
            return {"installed": False, "profileId": profile_id, "count": 0}
        base = self.profile_base(row)
        _private(self.runtime_root)
        _private(base)
        # Stable source root; project policy has one canonical checkout. Missing
        # checkout fails visibly, never selects a different account.
        pz = Path(__file__).resolve().parents[1] / "pz"
        icon = base / "account.svg"
        _write(icon, self.icon_svg(row))
        web_icon = base / "account-web.svg"
        _write(web_icon, self.icon_svg(row, web_color=self.web_colors()[row['id']]))
        paths = []
        wrappers = []
        for surface, label, terminal in (("desktop", "Desktop", False), ("cli", "CLI", True),
                                          ("web", "Web Desktop", False), ("browser", "Navegador", False)):
            wrapper = base / f"open-{surface}.sh"
            args = [str(pz), "ai", "codex-profiles", "cli" if surface == "cli" else "open", profile_id]
            if surface != "cli":
                args += ["--surface", surface]
            # Capture base XDG roots so launching from another isolated profile
            # cannot resolve this ID in that profile's settings.
            exports = {"HOME": str(self.home), "XDG_DATA_HOME": str(self.data),
                       "XDG_CONFIG_HOME": str(self.config),
                       "XDG_STATE_HOME": self.env.get("XDG_STATE_HOME", str(self.home / ".local/state")),
                       "XDG_CACHE_HOME": self.env.get("XDG_CACHE_HOME", str(self.home / ".cache"))}
            exports.update({"PZ_CODEX_ACCOUNTS_" + key: value for key, value in list(exports.items())
                            if key.startswith("XDG_")})
            script = "#!/bin/sh\nset -eu\n" + "".join(f"export {key}={shlex.quote(value)}\n" for key, value in exports.items())
            script += "exec " + shlex.join(args) + "\n"
            _write(wrapper, script, 0o700)
            wrappers.append(str(wrapper))
            for folder in folders:
                target = folder / self.entry_name(row, surface)
                if folder == self.desktop_dir() and surface in {'cli', 'browser'}:
                    if target.is_file() and 'X-PhaseZero-Managed=codex-profiles' in target.read_text():
                        backup_file(target, module='ai-codex-profiles')
                        target.unlink()
                    continue
                if existing_only and (not target.is_file() or
                        not any(marker in target.read_text(encoding="utf-8") for marker in
                                ('X-PhaseZero-Managed=codex-profiles', 'X-PhaseZero-Managed=chatgpt-web'))):
                    continue
                label_text = row["label"].replace("\\", "\\\\")
                content = ("[Desktop Entry]\nType=Application\n"
                           f"Name=Codex{' Web' if surface == 'web' else ''} {label_text}"
                           + (f' — {label}' if surface in {'cli', 'browser'} else '') + '\n'
                           f'Exec="{_desktop_exec_path(wrapper)}"\nIcon={web_icon if surface == "web" else icon}\n'
                           f"Terminal={str(terminal).lower()}\nCategories=Development;\n"
                           + (f"StartupWMClass=phasezero-codex-{profile_id}-browser\n" if surface == "browser"
                              else "StartupWMClass=codex-desktop\n" if surface in {"desktop", "web"} else "") +
                           "X-PhaseZero-Managed=codex-profiles\n")
                if surface in {'cli', 'browser'}:
                    content += 'NoDisplay=true\n'
                if surface == 'desktop':
                    if profile_id == 'current':
                        # Preserve packaged protocol handling, flags and actions.
                        system = self.primary_desktop_entry()
                        if system:
                            content = self.patch_desktop_entry(system.read_text(), {
                                'Name': f'Codex {label_text}', 'Icon': str(icon),
                                'NoDisplay': 'false', 'Hidden': 'false',
                                'X-PhaseZero-Managed': 'codex-profiles'})
                    else:
                        content += ('Actions=CLI;Browser;\n\n[Desktop Action CLI]\nName=Abrir CLI\n'
                                    f'Exec="{_desktop_exec_path(base / "open-cli.sh")}"\n'
                                    '\n[Desktop Action Browser]\nName=Abrir no navegador\n'
                                    f'Exec="{_desktop_exec_path(base / "open-browser.sh")}"\n')
                if target.exists():
                    if ("X-PhaseZero-Managed=codex-profiles" not in target.read_text(encoding="utf-8")
                            and not (profile_id == 'current' and (surface == 'desktop' or
                                'X-PhaseZero-Managed=chatgpt-web' in target.read_text()))):
                        raise ProfileError("Atalho alterado por terceiros; arquivo preservado.")
                    backup_file(target, module="ai-codex-profiles")
                _write(target, content, 0o755)
                paths.append(str(target))
        bridge = self.bridge(row)
        if bridge.paths.state.is_file():
            state = bridge.load_state()
            if state.get('accountShortcuts') != 'codex-profiles' or state.get('accountShortcutsRemoved'):
                backup_file(bridge.paths.state, module='ai-codex-profiles')
                state['accountShortcuts'] = 'codex-profiles'
                state.pop('accountShortcutsRemoved', None)
                bridge.save_state(state)
        if profile_id == 'current':
            # Earlier account shortcuts used different IDs from the native
            # package/bridge. Retire only those explicitly owned aliases.
            for folder in folders:
                for surface in ('desktop', 'web'):
                    old = folder / f'phasezero-codex-current-{surface}.desktop'
                    if (old.is_file() and not old.is_symlink()
                            and 'X-PhaseZero-Managed=codex-profiles' in old.read_text()):
                        backup_file(old, module='ai-codex-profiles')
                        old.unlink()
        ledger_record(module="ai-codex-profiles", action="shortcuts", created=paths + wrappers + [str(icon), str(web_icon)],
                      reversible=True)
        return {"installed": True, "profileId": profile_id, "count": len(paths)}

    @staticmethod
    def entry_name(row: dict, surface: str) -> str:
        if row['id'] == 'current' and surface in {'desktop', 'web'}:
            return 'codex-desktop.desktop' if surface == 'desktop' else 'phasezero-chatgpt-web.desktop'
        return f"phasezero-codex-{row['id']}-{surface}.desktop"

    def primary_desktop_entry(self) -> Path | None:
        # XDG override keeps the existing desktop ID and taskbar/protocol links.
        for folder in (self.data / 'applications', Path('/usr/local/share/applications'),
                       Path('/usr/share/applications')):
            candidate = folder / 'codex-desktop.desktop'
            if candidate.is_file() and not candidate.is_symlink():
                return candidate
        return None

    @staticmethod
    def patch_desktop_entry(text: str, fields: dict[str, str]) -> str:
        main, separator, actions = text.partition('\n[Desktop Action')
        lines = main.splitlines()
        for key, value in fields.items():
            lines = [line for line in lines if not line.startswith(key + '=')
                     and not line.startswith(key + '[')]
            lines.append(f'{key}={value}')
        return '\n'.join(lines) + '\n' + (separator.lstrip('\n') + actions if separator else '')

    def organize(self, *, dry_run: bool = False) -> dict:
        """Reconcile presentation through the accounts owner; never uninstall apps."""
        if dry_run:
            rows = self.rows()
            return {'organized': False, 'dryRun': True, 'accounts': len(rows) + 1,
                    'visibleLaunchersPerActiveAccount': 2, 'primaryFirst': True,
                    'preservesApplicationsAndSessions': True}
        with self.locked():
            rows = self.rows()
            used = {'azul'}
            unavailable = {'azul', *(row['color'] for row in rows)}
            for row in rows:
                if row['color'] in used:
                    row['color'] = next(key for key in COLORS if key not in unavailable)
                    unavailable.add(row['color'])
                used.add(row['color'])
            assigned = self.web_colors()
            if self._current['label'] == 'Conta atual':
                self._current['label'] = 'Principal'
            self._current['webColor'] = assigned['current']
            for row in rows:
                row['webColor'] = assigned[row['id']]
            self._save(rows)
        for row in [self.get('current'), *rows]:
            if not row.get('archived'):
                self.shortcuts(row['id'])
        hidden = []
        # Old bridge's extra Tools entry remains invocable, but not a duplicate
        # menu item. Its desktop copy is backed up and removed.
        for folder in (self.data / 'applications', self.desktop_dir()):
            candidate = folder / 'phasezero-chatgpt-web-tools.desktop'
            if candidate.is_file() and not candidate.is_symlink():
                text = candidate.read_text()
                if 'X-PhaseZero-Managed=chatgpt-web' in text:
                    backup_file(candidate, module='ai-codex-profiles')
                    if folder == self.desktop_dir():
                        candidate.unlink()
                    else:
                        _write(candidate, self.patch_desktop_entry(text, {'NoDisplay': 'true'}), 0o755)
                    hidden.append(str(candidate))
        for candidate in (self.data / 'applications').glob('appimagekit_*.desktop'):
            if candidate.is_symlink() or not candidate.is_file():
                continue
            text = candidate.read_text()
            if ('X-AppImage-Old-Name=Codex Desktop' in text
                    and re.search(r'(?m)^Exec=[^\n]*codex-desktop[^\n]*\.AppImage(?: |$)', text)):
                backup_file(candidate, module='ai-codex-profiles')
                _write(candidate, self.patch_desktop_entry(text, {
                    'NoDisplay': 'true', 'X-PhaseZero-HiddenBy': 'codex-profiles'}), 0o755)
                hidden.append(str(candidate))
        # Existing bridge wrappers run their stable snapshot after reboot.
        for row in [self.get('current'), *rows]:
            bridge = self.bridge(row)
            if bridge.paths.manager_script.is_file():
                for path in (bridge.paths.manager_script, bridge.paths.manager_secret_store,
                             bridge.paths.manager_windows_secret_store):
                    backup_file(path, module='ai-codex-profiles')
                bridge.install_managed_entrypoint()
        ledger_record(module='ai-codex-profiles', action='organize-menu',
                      modified=hidden, reversible=True)
        return {'organized': True, 'accounts': len(rows) + 1, 'hiddenDuplicates': len(hidden)}

    def install_panel_shortcut(self) -> dict:
        """Expose this checkout's account panel without replacing the installed app."""
        _private(self.root)
        launcher = Path(__file__).resolve().parents[1] / "ui/native.sh"
        wrapper = self.root / "open-panel.sh"
        exports = {"HOME": str(self.home), "XDG_DATA_HOME": str(self.data), "XDG_CONFIG_HOME": str(self.config),
                   "XDG_STATE_HOME": self.env.get("XDG_STATE_HOME", str(self.home / ".local/state")),
                   "XDG_CACHE_HOME": self.env.get("XDG_CACHE_HOME", str(self.home / ".cache"))}
        exports.update({"PZ_CODEX_ACCOUNTS_" + key: value for key, value in list(exports.items())
                        if key.startswith("XDG_")})
        script = "#!/bin/sh\nset -eu\n" + "".join(f"export {key}={shlex.quote(value)}\n" for key, value in exports.items())
        _write(wrapper, script + "exec " + shlex.join(
            [str(launcher), "--category", "Contas Codex"]) + "\n", 0o700)
        content = ("[Desktop Entry]\nType=Application\nName=PhaseZero — Contas Codex\n"
                   "Comment=Gerenciar contas e permissões de edição do Codex Web\n"
                   "Keywords=Codex Web;Permissões;Edição;Arquivos;\n"
                   f'Exec="{_desktop_exec_path(wrapper)}"\nIcon=system-users\n'
                   "Terminal=false\nCategories=Development;\nX-PhaseZero-Managed=codex-profiles\n")
        paths = []
        for folder in (self.data / "applications", self.desktop_dir()):
            if folder == self.desktop_dir() and not folder.is_dir():
                continue
            path = folder / "phasezero-codex-accounts.desktop"
            if path.exists():
                if "X-PhaseZero-Managed=codex-profiles" not in path.read_text(encoding="utf-8"):
                    raise ProfileError("Atalho do painel alterado por terceiros; preservado.")
                backup_file(path, module="ai-codex-profiles")
            _write(path, content, 0o755)
            paths.append(str(path))
        ledger_record(module="ai-codex-profiles", action="panel-shortcut", created=paths + [str(wrapper)],
                      reversible=True)
        return {"installed": True, "count": len(paths)}


def main(argv: list[str] | None = None) -> int:
    from linux.ai.chatgpt_web_bridge import BridgeError, PLAN_MCP_CAPABILITY, WEB_OPT_IN

    parser = argparse.ArgumentParser(prog="pz ai codex-profiles")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--redacted", action="store_true", help="omite identificação local na saída")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    sub.add_parser("dot-shortcut", help="cria o atalho do Mem a partir do endereço recebido pela entrada padrão")
    sub.add_parser("install-panel-shortcut")
    organize = sub.add_parser('organize')
    organize.add_argument('--dry-run', action='store_true')
    remove = sub.add_parser('remove')
    selection = remove.add_mutually_exclusive_group(required=True)
    selection.add_argument('--id')
    selection.add_argument('--all-custom', action='store_true')
    remove.add_argument('--dry-run', action='store_true')
    add = sub.add_parser("add")
    add.add_argument("--label")
    add.add_argument("--metadata-stdin", action="store_true")
    add.add_argument("--color", choices=COLORS)
    rename = sub.add_parser("rename")
    rename.add_argument("id")
    rename.add_argument("--label")
    rename.add_argument("--metadata-stdin", action="store_true")
    rename.add_argument("--color", choices=COLORS, default="azul")
    policy = sub.add_parser("web-policy")
    policy.add_argument("id")
    policy.add_argument("--mode", choices=("auto", "on", "off"), required=True)
    consent = sub.add_parser("web-opt-in")
    consent.add_argument("id")
    consent.add_argument("--acknowledge-web-risks", action="store_true", required=True)
    tools = sub.add_parser("web-tools")
    tools.add_argument("id")
    tools.add_argument("--action", choices=("status", "enable", "test", "disable", "refresh-models", "workspace", "isolated"), default="status")
    tools.add_argument("--tunnel-id")
    tools.add_argument("--connector-wait", type=int, default=0)
    tools.add_argument("--connector-name-suffix")
    tools.add_argument("--acknowledge-turn", action="store_true")
    archive = sub.add_parser("web-archive")
    archive.add_argument("id")
    archive.add_argument("action", choices=("plan", "import", "check-update", "update"))
    archive.add_argument("--file")
    eligibility = sub.add_parser("web-eligibility")
    eligibility.add_argument("id")
    eligibility.add_argument("--plan", choices=sorted(PLAN_MCP_CAPABILITY), required=True)
    eligibility.add_argument("--developer-mode", choices=("yes", "no", "unknown"), required=True)
    eligibility.add_argument("--tunnel-permission", choices=("none", "use", "manage"), required=True)
    eligibility.add_argument("--single-user-trusted", choices=("yes", "no"), required=True)
    for verb in ("open", "login", "shortcuts", "web", "archive", "restore"):
        command = sub.add_parser(verb)
        command.add_argument("id")
        if verb == "open":
            command.add_argument("--surface", choices=("desktop", "web", "browser"), default="desktop")
        if verb == "web":
            command.add_argument("args", nargs=argparse.REMAINDER)
    terminal = sub.add_parser("terminal")
    terminal.add_argument("id")
    terminal.add_argument("--task", choices=("login", "cli", "web-setup", "web-setup-browser", "web-key"),
                          required=True)
    cli = sub.add_parser("cli")
    cli.add_argument("id")
    cli.add_argument("args", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    manager = CodexProfiles()
    try:
        if args.redacted and args.command in {"web", "cli", "login"}:
            raise ProfileError("Resumo redigido não encaminha comandos interativos. Use terminal próprio.")
        if args.command in {"add", "rename"}:
            if args.metadata_stdin:
                try:
                    metadata = json.loads(sys.stdin.read(4097))
                except ValueError:
                    raise ProfileError("Identificação local inválida.") from None
                if (not isinstance(metadata, dict) or set(metadata) != {"label", "color"}
                        or not isinstance(metadata["label"], str) or not isinstance(metadata["color"], str)):
                    raise ProfileError("Identificação local inválida.")
                args.label, args.color = metadata["label"], metadata["color"]
            if args.label is None:
                raise ProfileError("Informe apelido pelo painel ou --label.")
        if args.command == "list":
            result = manager.status()
        elif args.command == "dot-shortcut":
            manager.save_dot_shortcut(sys.stdin.read(1024))
            result = {"ok": True, "installed": True}
        elif args.command == "install-panel-shortcut":
            result = manager.install_panel_shortcut()
        elif args.command == 'organize':
            result = manager.organize(dry_run=args.dry_run)
        elif args.command == 'remove':
            result = manager.remove(args.id, all_custom=args.all_custom, dry_run=args.dry_run)
        elif args.command == "add":
            result = manager.add(args.label, args.color)
            manager.shortcuts(result['id'])
        elif args.command == "rename":
            result = manager.rename(args.id, args.label, args.color)
        elif args.command == "web-policy":
            result = manager.set_web_policy(args.id, args.mode)
        elif args.command == "web-opt-in":
            row = manager.require_active(args.id)
            manager.require_web_enabled(row)
            result = manager.bridge(row).opt_in(WEB_OPT_IN)
        elif args.command == "web-archive":
            row = manager.require_active(args.id)
            manager.require_web_enabled(row)
            bridge = manager.bridge(row)
            if args.action == "plan":
                result = bridge.plan("desktop")
                if args.file:
                    info = result["package"]
                    chosen = Path(args.file).expanduser()
                    if not info or not chosen.is_file() or chosen.stat().st_size != info["size"]:
                        raise ProfileError("Selecione o AppImage da versão e do tamanho informados no plano.")
            elif args.action == "import":
                if not args.file:
                    raise ProfileError("Selecione o AppImage baixado.")
                result = bridge.import_package(Path(args.file).expanduser())
            elif args.action == "check-update":
                result = bridge.update_check()
            else:
                result = bridge.update(package=Path(args.file).expanduser() if args.file else None)
        elif args.command == "web-eligibility":
            row = manager.require_active(args.id)
            manager.require_web_enabled(row)
            result = manager.bridge(row).record_eligibility(
                args.plan, args.developer_mode, args.tunnel_permission, args.single_user_trusted)
        elif args.command == "web-tools":
            row = manager.require_active(args.id)
            bridge = manager.bridge(row)
            if args.action != "status":
                manager.require_web_enabled(row)
            if args.action == "enable":
                bridge.tools_enable(args.tunnel_id or None, connector_wait=args.connector_wait,
                                    connector_name_suffix=args.connector_name_suffix or None)
            elif args.action in ("workspace", "isolated"):
                with bridge.opening_profile():
                    if bridge.runner.codex_processes(bridge.paths.codex_home):
                        raise BridgeError("Feche o Codex Web deste perfil antes de trocar permissões.", "codex-running")
                    bridge.sandbox_set(args.action)
            elif args.action == "refresh-models":
                bridge.refresh_models()
            elif args.action == "disable":
                bridge.tools_disable()
            proof = bridge.tools_test(args.acknowledge_turn) if args.action == "test" else None
            state = bridge.load_state()
            checklist = (bridge.tools_steps() if state.get("optIn") else
                         {"ready": False, "steps": [{"id": "setup", "ok": False}], "next": {"id": "setup"}})
            health = bridge.tools_check() if checklist["ready"] else {"ready": False}
            last_test = proof or bridge.last_tool_test(state) or {}
            sandbox = bridge.sandbox_status()
            next_step = (checklist.get("next") or {}).get("id")
            tips = {
                "setup": "Importe o AppImage e use Preparar / login Web.",
                "eligibility": "Use Registrar permissões nesta conta.",
                "plan": "Confira se o plano e o workspace oferecem MCP no ChatGPT.",
                "plan-full": "Confira a permissão de ações do conector neste workspace.",
                "developer-mode": "Ative o modo desenvolvedor no ChatGPT e atualize as permissões.",
                "tunnel-permission": "Confira a permissão do túnel na plataforma OpenAI.",
                "single-user": "Confirme as sessões locais antes de registrar permissões.",
                "runtime-key": "Use Guardar chave do túnel. A chave precisa de Tunnels Read + Use.",
                "auto-approve": "Desligue a aprovação automática na página MCP do launcher.",
                "full-runtime": "Confira a versão do runtime em Ver atualização.",
                "launcher-mode": "Use Conectar Full e informe o ID do túnel na primeira conexão.",
                "tunnel": "Confira o túnel na plataforma OpenAI e use Conectar Full.",
                "connector": "Reconecte o conector ao túnel no ChatGPT e verifique de novo.",
            }
            if next_step in {"tunnel", "connector"} and not bridge.launcher_active():
                tips[next_step] = "Abra o Codex Web pelo atalho para iniciar a conexão desta conta."
            result = {"ok": proof["ok"] if proof else True,
                      "connectionReady": health["ready"], "executionVerified": bool(last_test.get("ok")),
                      "lastToolTestAt": last_test.get("at"),
                      "checks": {step["id"]: step["ok"] for step in checklist["steps"]},
                      "nextStep": next_step or ("bridge" if not health["ready"] else None),
                      "sandbox": {"mode": sandbox["effectiveSandbox"], "approval": sandbox["effectiveApproval"],
                                  "applied": sandbox["applied"]},
                      "lastWebDelivery": bridge.last_web_delivery(),
                      "guidance": ("Túnel Full e conector disponíveis. Confira (Web) no modo Codex." if health["ready"] else
                                   tips.get(next_step, "Retome Preparar / login Web para reparar a rota."))}
        elif args.command == "shortcuts":
            result = manager.shortcuts(args.id)
        elif args.command in {"archive", "restore"}:
            result = manager.archive(args.id, restore=args.command == "restore")
        elif args.command == "open":
            result = manager.launch(args.id, args.surface)
        elif args.command == "terminal":
            result = manager.terminal(args.id, args.task)
        elif args.command == "web":
            from linux.ai.chatgpt_web_bridge import main as bridge_main
            bridge = manager.bridge(manager.require_active(args.id))
            command = next((value for value in args.args if value != "--json"), "")
            if command in {"setup", "fetch", "install", "launch", "desktop", "codex", "tunnel",
                           "smoke", "tools", "update", "eligibility", "import-package"}:
                row = manager.require_active(args.id)
                manager.require_web_enabled(row)
                if command == "setup":
                    manager.prepare_native(row)
            # main's explicit env seam keeps one bridge implementation.
            exit_code = bridge_main(args.args, env=bridge.env)
            if command == "setup" and bridge.upstream_config() and args.id != "current":
                manager.shortcuts(args.id)
            return exit_code
        else:
            # Keep creation/exec atomic relative to remove. registry.lock is
            # CLOEXEC: the new CLI's scoped environment becomes visible in
            # /proc before another cleaner can acquire this lock.
            with manager.locked():
                command, env = manager.cli_command(args.id, args.args if args.command == "cli" else [],
                                                    login=args.command == "login")
                os.execvpe(command[0], command, env)
            return 0
    except (ProfileError, OSError) as error:
        print(json.dumps({"ok": False, "error": str(error)}, ensure_ascii=False))
        return 1
    except BridgeError as error:
        messages = {
            "codex-running": "Feche o Codex Web desta conta e tente novamente.",
            "opening": "Esta conta já está sendo preparada. Aguarde.",
            "key-locked": "Desbloqueie o chaveiro na janela do sistema e tente novamente.",
            "key-missing": "Use Guardar chave do túnel nesta conta.",
            "connector-unavailable": "Confira o conector na conta do ChatGPT aberta na bandeja.",
            "tunnel-unavailable": "Túnel indisponível. Use Verificar conexão nesta conta.",
            "desktop-missing": "Instale o launcher Codex Desktop compatível pelo painel.",
            "desktop-isolation": "Este launcher Desktop não isola a conta selecionada.",
            "tools-not-ready": "Full pendente. Use Verificar conexão nesta conta.",
            "manual-download": "Selecione o AppImage indicado no plano de instalação ou atualização.",
            "hash-mismatch": "O SHA-256 do arquivo difere do publicado. Baixe o AppImage outra vez.",
            "size-mismatch": "O tamanho do arquivo difere do publicado. Confira a versão ou conclua o download.",
            "opt-in-required": "Conclua Preparar / login Web nesta conta para aceitar a integração.",
            "tunnel-missing": "Informe o ID do túnel no passo Conectar Full.",
            "tools-enable-failed": "A configuração anterior foi restaurada. Confira o túnel e o conector no ChatGPT.",
            "fresh-conversation-conflict": "Desligue conversa nova por turno no launcher em modo manual.",
            "turn-consent-required": "Confirme o uso de um turno antes de testar ferramenta.",
        }
        detail = messages.get(error.code, "Operação Web pendente. Confira os requisitos desta conta.")
        print(json.dumps({"ok": False, "code": error.code,
                          "error": detail if args.redacted else str(error)}, ensure_ascii=False))
        return 1
    if args.redacted:
        if args.command == "list":
            result = {"schemaVersion": 1, "total": len(result["profiles"]),
                      "secretsRedacted": True, "identityRedacted": True}
        elif args.command == "web-archive":
            summary = {key: result[key] for key in ("package", "imported", "sha256", "defaultMode",
                       "current", "latest", "available", "recoveryPending", "update", "version", "from", "to")
                       if key in result}
            if isinstance(summary.get("package"), dict):
                summary["package"] = {key: value for key, value in summary["package"].items()
                                      if key != "destination"}
            if "preflight" in result:
                summary["blocked"] = result["preflight"]["blocked"]
            result = {"ok": True, **summary}
        elif args.command != "dot-shortcut":
            summary = {key: result[key] for key in ('removed', 'selected', 'dryRun',
                       'primaryPreserved', 'primaryWebPreserved', 'remoteRevocation',
                       'accounts', 'organized', 'hiddenDuplicates', 'visibleLaunchersPerActiveAccount',
                       'primaryFirst', 'preservesApplicationsAndSessions',
                       'connectionReady', 'executionVerified', 'lastToolTestAt', 'sandbox',
                       'checks', 'nextStep', 'guidance', 'lastWebDelivery') if key in result}
            if 'runtimeRemaining' in result:
                summary['runtimeRemainingCount'] = len(result['runtimeRemaining'])
            result = {"ok": result.get('ok', True), "operation": args.command,
                      "identityRedacted": True, **summary}
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1 if result.get('ok') is False else 0


if __name__ == "__main__":
    raise SystemExit(main())
