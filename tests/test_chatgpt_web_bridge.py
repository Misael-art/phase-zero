from __future__ import annotations

import datetime as dt
import json
import os
import sqlite3
import struct
import subprocess
import sys
import urllib.error
from pathlib import Path

import pytest

from linux.ai import chatgpt_web_bridge as bridge_module

PINNED = bridge_module.PIN["version"]
from linux.ai.chatgpt_web_bridge import (
    APPROVAL_LINE,
    DEFAULT_PORT,
    LEGACY_APPROVAL_LINE,
    OWNED_CONFIG,
    SESSION_COOKIE_DB,
    UNIT_NAME,
    Bridge,
    BridgeError,
    Runner,
)

ACKS = {"experimental", "unofficial", "unsigned", "same-user-boundary", "no-quota-promise"}


@pytest.mark.skipif(not hasattr(os, "getuid"), reason="logind é Linux")
def test_other_users_uses_uid_and_falls_back_to_logind_session_files(tmp_path, monkeypatch):
    runner = Runner()
    own_uid = os.getuid()
    monkeypatch.setattr(runner, "run", lambda *args, **kwargs:
                        (0, f"{own_uid} nome-irrelevante yes active\n", ""))
    monkeypatch.setenv("LOGNAME", "another-user")
    assert runner.other_users() == []

    sessions = tmp_path / "sessions"
    sessions.mkdir()
    (sessions / "1").write_text(f"UID={own_uid}\nSTATE=active\n")
    monkeypatch.setattr(runner, "session_dir", sessions)
    monkeypatch.setattr(runner, "run", lambda *args, **kwargs: (1, "", "bus unavailable"))
    assert runner.other_users() == []

    (sessions / "2").write_text(f"UID={own_uid + 1}\nSTATE=active\n")
    assert runner.other_users() not in ([], ["unknown"])
    (sessions / "2").write_text("STATE=active\n")
    assert runner.other_users() == ["unknown"]


class FakeRunner:
    """Host seam: no process, socket or systemd is touched."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []
        self.unit_active = False
        self.port_busy = False
        self.launchers: list[dict] = []
        self.terminated: list[int] = []
        self.codex_pids: list[int] = []
        self.upstream: dict[str, tuple[int, str, str]] = {}
        self.on_upstream = lambda verb: None
        self.spawned: list[tuple[list[str], dict]] = []
        self.notifications: list[tuple[str, str, bool]] = []
        self.download_bytes = b""
        self.download_error: Exception | None = None
        self.downloads: list[str] = []
        self.journal = ""
        self.ldd_code = 0
        self.ldd_out = ""
        self.unpack_binary = True
        self.codex_reply: str | None = None
        self.tunnel = True
        self.tunnels: list[dict] = []
        self.connector = {"ok": True, "connector": "Codex Native2", "permission": "full_access",
                          "detail": "conector ativo e ligado ao túnel"}

    def run(self, args, *, env=None, timeout=30, input_text=None):
        self.calls.append(list(args))
        if args[:3] == ["systemctl", "--user", "is-active"]:
            return (0, "active\n", "") if self.unit_active else (3, "inactive\n", "")
        if args[:3] == ["systemctl", "--user", "stop"]:
            self.unit_active = False
            return 0, "", ""
        if args[0] == "unsquashfs":
            dest = Path(args[args.index("-d") + 1])
            dest.mkdir(parents=True, exist_ok=True)
            if self.unpack_binary:
                (dest / bridge_module.LAUNCHER_BINARY).write_text("")
            return 0, "", ""
        if args[0] == "ldd":
            return self.ldd_code, self.ldd_out, ""
        if args[0] == "journalctl":
            return 0, self.journal, ""
        if args[0] == "git":  # read-only history snapshot runs against a real temp repo
            done = subprocess.run(args, capture_output=True, text=True, check=False)
            return done.returncode, done.stdout, done.stderr
        if args[0].endswith("/codex") and self.codex_reply is not None:
            Path(args[args.index("-o") + 1]).write_text(self.codex_reply)
            return 0, "", ""
        if args[0] == "systemd-run" and "--wait" in args:
            verb = " ".join(upstream_args(args)[:2])
            self.on_upstream(verb)
            return self.upstream.get(verb, (0, "{}", ""))
        return 0, "", ""

    def download(self, url, target, expected_size):
        self.downloads.append(url)
        if self.download_error is not None:
            raise self.download_error
        target.write_bytes(self.download_bytes)

    def port_in_use(self, port):
        return self.port_busy and (port == DEFAULT_PORT or port >= 24000)

    def spawn(self, args, env):
        self.spawned.append((list(args), dict(env)))
        return 4321

    def notify(self, title, body, critical=False):
        self.notifications.append((title, body, critical))
        return True

    def other_users(self):
        return []

    def launcher_processes(self, binary, data_dir, readonly_path):
        return list(self.launchers)

    def terminate(self, pid, timeout=20.0):
        self.terminated.append(pid)
        self.launchers = [item for item in self.launchers if item["pid"] != pid]
        return True

    def codex_processes(self, codex_home):
        return list(self.codex_pids)

    def tunnel_ready(self, profile):
        return self.tunnel

    def tunnel_clients(self, binary):
        return list(self.tunnels)

    def stop_launcher_scopes(self, owners):
        stopped = sorted({f"app-codex-web-gpt-launcher-{item['scopePid']}.scope"
                          for item in self.tunnels if item["scopePid"]})
        self.tunnels = []
        return stopped

    def connector_status(self, devtools_file, tunnel_id):
        return dict(self.connector)


def upstream_args(call: list[str]) -> list[str]:
    cli = [index for index, arg in enumerate(call) if arg.endswith("/codex-chatgpt-web")]
    return call[cli[0] + 1:] if cli else []


def upstream_calls(runner: FakeRunner) -> list[str]:
    return [" ".join(upstream_args(call)) for call in runner.calls if upstream_args(call)]


def write_profile(profile: Path, signed_in: bool, auto_start: bool = True) -> None:
    database = profile / SESSION_COOKIE_DB
    database.parent.mkdir(parents=True)
    connection = sqlite3.connect(database)
    connection.execute("CREATE TABLE IF NOT EXISTS cookies (host_key TEXT, name TEXT)")
    connection.execute("DELETE FROM cookies")
    if signed_in:
        connection.execute("INSERT INTO cookies VALUES ('.chatgpt.com', "
                           "'__Secure-next-auth.session-token')")
    connection.commit()
    connection.close()
    (profile / "launcher-state.json").write_text(json.dumps({"version": 1,
                                                             "autoStart": auto_start}))


@pytest.fixture
def host(tmp_path, monkeypatch):
    monkeypatch.setattr(bridge_module, "desktop_profiles_supported", lambda: True)
    home = tmp_path / "home"
    home.mkdir()
    runner = FakeRunner()
    mount_fs_type = bridge_module.mount_fs_type
    monkeypatch.setattr(bridge_module, "mount_fs_type",
                        lambda path: "tmpfs" if Path(path).is_relative_to(home / "run") else mount_fs_type(path))
    env = {"HOME": str(home), "PATH": "/usr/bin", "PZ_CHATGPT_WEB_SETTLE_SECONDS": "0",
           "PZ_CHATGPT_WEB_POLL_SECONDS": "0", "XDG_RUNTIME_DIR": str(home / "run")}
    bridge = Bridge(env=env, runner=runner)
    bridge.opt_in(ACKS)
    return bridge, runner, home


def configure(bridge: Bridge, runner: FakeRunner, route_active: bool) -> None:
    """A browser-only install as upstream leaves it."""
    paths = bridge.paths
    cli = paths.core_home / f"versions/{PINNED}-linux-x64/bin/codex-chatgpt-web"
    cli.parent.mkdir(parents=True)
    cli.write_text("#!/bin/sh\n")
    (paths.core_home / "config.json").write_text(json.dumps(
        {"mode": "browser-only", "solAvailable": True, "runtimeCommand": [str(cli)],
         "experimentalFreshConversationPerTurn": True}))
    bridge.seed_codex_home()
    state = bridge.load_state()
    bridge.snapshot_baseline(state)
    bridge.save_state(state)
    runner.upstream["route status"] = (0, json.dumps({"installed": True,
                                                       "active": route_active}), "")


def test_launcher_outside_the_unit_and_upstream_autostart_block_preflight(host):
    bridge, runner, _ = host
    runner.launchers = [{"pid": 4242, "managed": False}]
    bridge.paths.autostart_dir.mkdir(parents=True)
    bridge.paths.autostart_entry.write_text("[Desktop Entry]\n")

    blocked = bridge.preflight()["blocked"]

    assert {"no-unmanaged-launcher", "no-upstream-autostart"} <= set(blocked)
    assert bridge.isolation()["ok"] is False


def test_repair_stops_stray_launcher_and_quarantines_autostart(host):
    bridge, runner, _ = host
    runner.launchers = [{"pid": 4242, "managed": False}, {"pid": 7, "managed": True}]
    bridge.paths.autostart_dir.mkdir(parents=True)
    bridge.paths.autostart_entry.write_text("[Desktop Entry]\n")
    write_profile(bridge.paths.default_profile, signed_in=True)

    result = bridge.repair()

    assert runner.terminated == [4242]
    assert not bridge.paths.autostart_entry.exists()
    assert Path(result["quarantinedAutostart"]).read_text() == "[Desktop Entry]\n"
    state = json.loads((bridge.paths.default_profile / "launcher-state.json").read_text())
    assert state["autoStart"] is False
    assert result["isolation"]["ok"] is True


def test_adopt_session_moves_only_the_launchers_own_profile(host):
    bridge, _, _ = host
    write_profile(bridge.paths.default_profile, signed_in=True)
    write_profile(bridge.paths.launcher_data, signed_in=False)
    (bridge.paths.default_profile / "SingletonLock").write_text("stale")

    result = bridge.adopt_session()

    assert bridge.session_present(bridge.paths.launcher_data) is True
    assert not bridge.paths.default_profile.exists()
    assert not (bridge.paths.launcher_data / "SingletonLock").exists()
    assert Path(result["previousProfile"]).is_dir()
    adopted = json.loads(bridge.paths.launcher_state.read_text())
    assert adopted["autoStart"] is False


def test_adopt_session_refuses_without_a_session_or_with_a_running_launcher(host):
    bridge, runner, _ = host
    write_profile(bridge.paths.default_profile, signed_in=False)
    with pytest.raises(BridgeError) as missing:
        bridge.adopt_session()
    assert missing.value.code == "no-session"

    runner.launchers = [{"pid": 4242, "managed": False}]
    with pytest.raises(BridgeError) as running:
        bridge.adopt_session()
    assert running.value.code == "launcher-active"


def test_unit_seals_live_codex_home_and_autostart_directory(host):
    bridge, _, home = host
    properties = bridge.hardening_properties()

    assert f"ReadOnlyPaths=-{home / '.codex'}" in properties
    assert f"ReadOnlyPaths=-{home / '.config/autostart'}" in properties


def test_diff_accepts_interrupt_hook_only_for_the_managed_runtime(host):
    bridge, _, _ = host
    core = bridge.paths.core_home
    managed = (f"command = \"'{core}/versions/{PINNED}-linux-x64/bin/codex-chatgpt-web' "
               f"'--home' '{core}' 'hook' 'interrupt'\"")
    foreign = "command = \"'/usr/bin/evil' '--home' '/tmp' 'hook' 'interrupt'\""
    after = OWNED_CONFIG + "\n".join([
        'openai_base_url = "http://127.0.0.1:17841/v1"', "[[hooks.Interrupt]]",
        "[[hooks.Interrupt.hooks]]", 'type = "command"', managed, "timeout = 3",
        f'[hooks.state."{bridge.paths.codex_config}:interrupt:0:0"]',
        'trusted_hash = "sha256:' + "a" * 64 + '"', ""])

    assert bridge.classify_diff(OWNED_CONFIG, after)["unexpected"] == []
    rejected = bridge.classify_diff(OWNED_CONFIG, after.replace(managed, foreign))
    assert rejected["unexpected"] == ["+" + foreign]
    assert bridge.classify_diff(OWNED_CONFIG, OWNED_CONFIG + 'model_provider = "x"\n')["unexpected"]


def test_route_accepts_current_upstream_bun_hook_without_trusting_other_commands(host):
    bridge, _, _ = host
    version = bridge.paths.core_home / f"versions/{PINNED}-linux-x64"
    core = bridge.paths.core_home
    managed = (f"command = \"'{version}/runtime/bun' '{version}/app/cli.js' "
               f"'--home' '{core}' 'hook' 'interrupt'\"")
    text = (OWNED_CONFIG + "\n[[hooks.Interrupt]]\n[[hooks.Interrupt.hooks]]\n"
            "type = \"command\"\n" + managed + "\ntimeout = 3\n")

    assert bridge.classify_diff(OWNED_CONFIG, text)["unexpected"] == []
    assert bridge.policy_violations(text) == []

    for changed in (managed.replace("/app/cli.js", "/app/other.js"),
                    managed.replace("/runtime/bun", "/runtime/other"),
                    managed.replace(f"{PINNED}-linux-x64", "0.0.1-linux-x64"),
                    managed.replace("'hook' 'interrupt'", "'hook' 'restart'")):
        hostile = text.replace(managed, changed)
        assert bridge.classify_diff(OWNED_CONFIG, hostile)["unexpected"] == ["+" + changed]
        assert bridge.policy_violations(hostile) == ["hook fora do runtime gerenciado"]


def test_browser_only_ignores_inert_auto_approve_flag_but_full_mode_refuses(host):
    bridge, runner, _ = host
    configure(bridge, runner, route_active=True)
    runner.unit_active = True
    config_path = bridge.paths.core_home / "config.json"
    config = json.loads(config_path.read_text())
    config["autoApproveToolCalls"] = True
    config_path.write_text(json.dumps(config))

    bridge.require_ready(bridge.load_state())

    broker = bridge.paths.core_home / "runtime/turn-broker.sock"
    broker.parent.mkdir(parents=True)
    broker.touch()
    with pytest.raises(BridgeError) as unexpected:
        bridge.require_ready(bridge.load_state())
    assert unexpected.value.code == "unexpected-broker"
    broker.unlink()

    config["mode"] = "full"
    config_path.write_text(json.dumps(config))
    with pytest.raises(BridgeError) as error:
        bridge.require_ready(bridge.load_state())
    assert error.value.code == "auto-approve"


def test_legacy_approval_policy_is_migrated_in_config_and_baseline(host):
    bridge, _, _ = host
    legacy = OWNED_CONFIG.replace(APPROVAL_LINE, LEGACY_APPROVAL_LINE)
    bridge.paths.codex_home.mkdir(parents=True)
    bridge.paths.codex_config.write_text(legacy + 'openai_base_url = "http://127.0.0.1:17841/v1"\n')
    state = bridge.load_state()
    bridge.paths.journal.mkdir(parents=True)
    baseline = bridge.paths.journal / "config-baseline-legacy.toml"
    baseline.write_text(legacy)
    state["routeBaseline"] = {"path": str(baseline),
                              "sha256": bridge_module.sha256_bytes(legacy.encode())}
    bridge.save_state(state)

    assert bridge.migrate_owned_config(bridge.load_state()) is True

    assert LEGACY_APPROVAL_LINE not in bridge.paths.codex_config.read_text()
    verify = bridge.classify_diff(bridge._baseline_text(bridge.load_state()),
                                  bridge.paths.codex_config.read_text())
    assert verify["unexpected"] == []
    assert bridge.migrate_owned_config(bridge.load_state()) is False


def test_codex_command_pins_sandbox_supported_approval_and_a_web_model(host, monkeypatch):
    bridge, runner, _ = host
    configure(bridge, runner, route_active=True)
    runner.unit_active = True
    monkeypatch.setattr(bridge_module.shutil, "which", lambda name, path=None: "/usr/bin/codex")

    command, env = bridge.codex_command(["exec", "oi"])
    assert command == ["/usr/bin/codex", "--sandbox", "read-only", "--ask-for-approval",
                       "on-request", "--model", "chatgpt-web/medium", "exec", "oi"]
    assert env["CODEX_HOME"] == str(bridge.paths.codex_home)

    chosen, _ = bridge.codex_command(["exec", "-m", "chatgpt-web/high", "oi"])
    assert "--model" not in chosen
    for forbidden in (["--approve-for-me"], ["--sandbox", "danger-full-access"],
                      ["-c", "approval_policy=never"]):
        with pytest.raises(BridgeError):
            bridge.codex_command(forbidden)


def test_setup_relinks_a_configured_route_without_rerunning_upstream_setup(host):
    bridge, runner, _ = host
    configure(bridge, runner, route_active=False)
    package = bridge.paths.package(bridge.asset())
    runner.unit_active = True
    runner.port_busy = True
    runner.launchers = [{"pid": 99, "managed": True}]
    bridge.paths.descriptor.parent.mkdir(parents=True)
    bridge.paths.descriptor.write_text(json.dumps({"pid": 99}))
    write_profile(bridge.paths.launcher_data, signed_in=True, auto_start=False)
    bridge.package_state = lambda: {"state": "verified", "path": str(package),
                                    "sha256": "x", "unpacked": "verified"}

    def connect(verb: str) -> None:
        if verb == "route connect":
            runner.upstream["route status"] = (0, json.dumps({"installed": True,
                                                               "active": True}), "")
    runner.on_upstream = connect
    seen: list[str] = []

    result = bridge.setup(lambda step, detail: seen.append(step))

    assert result["ready"] is True and result["stage"] == "web-model"
    assert seen == ["isolamento", "pacote", "atalhos", "launcher", "login", "modelo web",
                    "sandbox", "bridge"]
    calls = upstream_calls(runner)
    assert "route connect" in calls
    assert not any(call.startswith("setup") for call in calls)
    assert result["liveCodexRouteTouched"] is False


def test_setup_stops_with_a_clear_message_when_login_is_missing(host):
    bridge, runner, _ = host
    configure(bridge, runner, route_active=False)
    runner.unit_active = True
    runner.launchers = [{"pid": 99, "managed": True}]
    bridge.paths.descriptor.parent.mkdir(parents=True)
    bridge.paths.descriptor.write_text(json.dumps({"pid": 99}))
    bridge.package_state = lambda: {"state": "verified", "path": "x", "sha256": "x",
                                    "unpacked": "verified"}

    with pytest.raises(BridgeError) as error:
        bridge.setup(login_wait=0)

    assert error.value.code == "login-required"
    assert "route connect" not in upstream_calls(runner)


def test_upstream_cli_runs_under_the_same_path_restrictions(host):
    bridge, runner, home = host
    configure(bridge, runner, route_active=True)

    bridge.route_status()

    call = runner.calls[-1]
    assert call[:3] == ["systemd-run", "--user", "--wait"]
    assert f"ReadOnlyPaths=-{home / '.codex'}" in call
    assert f"--setenv=CODEX_HOME={bridge.paths.codex_home}" in call


def test_stop_refuses_while_route_is_active_and_port_constant_is_loopback_only(host):
    bridge, runner, _ = host
    configure(bridge, runner, route_active=True)
    runner.unit_active = True

    with pytest.raises(BridgeError) as error:
        bridge.stop_launcher()

    assert error.value.code == "route-active"
    assert ["systemctl", "--user", "stop", UNIT_NAME] not in runner.calls
    assert DEFAULT_PORT == 17841


def test_desktop_opens_separate_instance_on_dedicated_profile_and_guides_login(host, monkeypatch):
    bridge, runner, home = host
    configure(bridge, runner, route_active=True)
    runner.unit_active = True
    monkeypatch.setattr(bridge_module.shutil, "which",
                        lambda name, path=None: f"/usr/bin/{name}")

    result = bridge.desktop()

    args, env = runner.spawned[0]
    # Own window class: KDE must not group it with the normal Codex Desktop.
    assert args == ["/usr/bin/codex-desktop", "--new-instance", "--class=phasezero-codex-web"]
    assert env["CODEX_HOME"] == str(bridge.paths.codex_home) != str(home / ".codex")
    assert env["CODEX_MULTI_LAUNCH"] == "1"
    title, body, critical = runner.notifications[0]
    assert "login necessário" in title and critical is True
    assert "Faça login no Codex" in body and "(Web)" in body
    assert "chatgpt-web/" not in body  # tier slugs are hidden in the Desktop selector
    assert result["model"] == "chatgpt-web/medium"  # still the CLI default
    assert result["codexSignedIn"] is False

    (bridge.paths.codex_home / "auth.json").write_text("{}")
    bridge.desktop()
    title, body, critical = runner.notifications[1]
    assert "janela aberta" in title and critical is False
    assert "Faça login" not in body


def test_desktop_refuses_when_route_is_inactive(host, monkeypatch):
    bridge, runner, _ = host
    configure(bridge, runner, route_active=False)
    runner.unit_active = True
    monkeypatch.setattr(bridge, "executable", lambda _: "/usr/bin/codex-desktop")

    with pytest.raises(BridgeError) as error:
        bridge.desktop()

    assert error.value.code == "route-inactive"
    assert runner.spawned == [] and runner.notifications == []


def test_official_desktop_uses_only_dedicated_web_storage(host, monkeypatch):
    bridge, runner, home = ready_host(host, monkeypatch)
    monkeypatch.setattr(bridge, "official_desktop", lambda: "/usr/bin/chatgpt")
    bridge.env["CODEX_ELECTRON_USER_DATA_PATH"] = str(home / "existing-session")
    bridge.env["OPENAI_BASE_URL"] = "http://127.0.0.1:4000"

    assert "codex-desktop" not in bridge.plan("desktop")["preflight"]["blocked"]
    bridge.desktop()

    args, env = runner.spawned[0]
    base = bridge.paths.root / "desktop"
    assert args == ["/usr/bin/chatgpt", f"--user-data-dir={base / 'electron'}",
                    "--class=phasezero-codex-web", "codex://threads/new?mode=codex"]
    assert env["CODEX_HOME"] == str(bridge.paths.codex_home)
    assert env["CODEX_ELECTRON_USER_DATA_PATH"] == str(base / "electron")
    assert env["XDG_CONFIG_HOME"] == str(base / "config")
    assert env["XDG_STATE_HOME"] == str(base / "state")
    assert "OPENAI_BASE_URL" not in env


def test_desktop_shortcut_restores_web_only_in_the_dedicated_profile(host, monkeypatch):
    bridge, runner, _ = ready_host(host, monkeypatch)
    monkeypatch.setattr(bridge, "official_desktop", lambda: "/usr/bin/chatgpt")
    path = bridge.paths.codex_config
    previous = 'model = "gpt-6.3-astra" # local\n' + path.read_text() + '\n[other]\nmodel = "unchanged"\n'
    path.write_text(previous)
    models = [*MODELS_CACHE["models"], {"slug": "chatgpt-web/gpt-6.2-sol",
              "display_name": "GPT-6.2 Sol (Web)", "visibility": "list"}]
    (path.parent / "models_cache.json").write_text(json.dumps({"models": models}))
    result = bridge.desktop()
    assert result["model"] == "chatgpt-web/gpt-6.2-sol"
    assert path.read_text() == previous.replace("gpt-6.3-astra", result["model"])
    assert next(bridge.paths.journal.glob("before-model-*")).read_text() == previous
    assert "GPT-6.2 Sol (Web)" in runner.notifications[-1][1]
    assert "não a cota do Codex" not in runner.notifications[-1][1]
    assert runner.spawned[-1][0][-1] == "codex://threads/new?mode=codex"
    selected = previous.replace("gpt-6.3-astra", "chatgpt-web/gpt-6-sol")
    path.write_text(selected)
    assert bridge.desktop()["model"] == "chatgpt-web/gpt-6-sol"
    assert path.read_text() == selected
    path.write_text(selected.replace("chatgpt-web/gpt-6-sol", "chatgpt-web/retired"))
    assert bridge.desktop()["model"] == "chatgpt-web/gpt-6.2-sol"


def test_last_delivery_distinguishes_connector_from_actual_send(host):
    bridge, _, _ = host
    folder = bridge.paths.core_home / "diagnostics/browser-turns/abc123456789-abcd1234"
    folder.mkdir(parents=True)
    (folder / "01-connector-selected.json").touch()
    (folder / "02-turn-failed.json").touch()
    assert "sem confirmação" in bridge.last_web_delivery()
    (folder / "02-turn-failed.json").unlink()
    (folder / "02-send-accepted.json").write_text("private")
    (folder / "03-turn-completed.json").touch()
    result = bridge.last_web_delivery()
    assert "com o conector" in result and "resposta concluída" in result
    assert "private" not in result and folder.name not in result
    later = folder.parent / "001122334455-abcdef01"
    later.mkdir()
    (later / "01-turn-failed.json").touch()
    os.utime(folder, (10, 10))
    result = bridge.last_web_delivery()
    assert "resposta concluída" in result and "falha sem confirmação" in result
    assert result.index("Último envio") < result.index("Última tentativa")


def test_desktop_picker_refuses_unknown_helper_and_protects_the_original(host, monkeypatch):
    bridge, _, _ = host
    monkeypatch.setitem(bridge_module.PIN, "version", "6.2.2")
    helper = bridge.paths.core_home / "versions/6.2.2-linux-x64/app/browser-helper.cjs"
    assert bridge.picker_mounts() == []
    helper.parent.mkdir(parents=True)
    helper.write_bytes(b"unexpected")
    with pytest.raises(BridgeError) as error:
        bridge.picker_mounts()
    assert error.value.code == "picker-version"
    source = ('function sr(e){let t=e.normalize("NFKC");'
              'o=n==="即时"?"instant":n==="高"?"high":n;return{version:r[1]}'
              'await o?.("effort-slider-visible");'
              'finally{await e.keyboard.press("Escape")}if(e.url()!==t.selection.url').encode()
    original = bridge_module.sha256_bytes(source)
    manifest = json.dumps({"files": [{"path": "app/browser-helper.cjs", "size": len(source),
                                       "sha256": original}]}).encode()
    for root in (helper.parent.parent, bridge.paths.app / "resources/runtime"):
        (root / "app").mkdir(parents=True, exist_ok=True)
        (root / "app/browser-helper.cjs").write_bytes(source)
        (root / "manifest.json").write_bytes(manifest)
    monkeypatch.setattr(bridge_module, "PICKER_HELPER_SHA256", original)
    monkeypatch.setattr(bridge_module, "PICKER_MANIFEST_SHA256", bridge_module.sha256_bytes(manifest))
    target = bridge.paths.root / "picker-6.2.2.cjs"
    mounts = bridge.picker_mounts()
    assert len(mounts) == 4 and f"BindReadOnlyPaths={target}:{helper}" in mounts
    variant = json.loads(target.with_suffix(".json").read_text())
    assert variant["files"][0]["sha256"] == bridge_module.sha256_file(target) != original
    assert (helper.parent.parent / "manifest.json").read_bytes() == manifest
    assert helper.read_bytes() == source
    assert 'data-merged-picker="true"' in target.read_text()
    assert 'uiEffortIndex:u' in target.read_text()
    assert 'Date.now()+800' in target.read_text()
    assert 'if(e.url()!==t.selection.url' in target.read_text()


def test_profile_policy_tolerates_desktop_housekeeping_but_not_contract_breaks(host, monkeypatch):
    bridge, _, home = host
    wrapper = home / "codex-desktop"
    wrapper.write_text('#!/usr/bin/env bash\nexec /opt/codex-desktop/start.sh "$@"\n')
    monkeypatch.setattr(bridge_module.shutil, "which", lambda name, path=None: str(wrapper))
    core = bridge.paths.core_home
    desktop_written = OWNED_CONFIG + f"""openai_base_url = "http://127.0.0.1:17841/v1"
js_repl = false
model = "chatgpt-web/medium"

[plugins."computer-use@openai-bundled"]
enabled = true

[mcp_servers.node_repl]
command = "/opt/codex-desktop/resources/node_repl"

[mcp_servers.ai-memory]
url = "http://127.0.0.1:49374/mcp"

[[hooks.Interrupt]]
[[hooks.Interrupt.hooks]]
type = "command"
command = "'{core}/versions/{PINNED}-linux-x64/bin/codex-chatgpt-web' '--home' '{core}' 'hook' 'interrupt'"
"""
    assert bridge.policy_violations(desktop_written) == []

    breaks = {
        "sandbox_mode": desktop_written.replace('"read-only"', '"danger-full-access"'),
        "approval_policy": desktop_written.replace(APPROVAL_LINE, 'approval_policy = "never"'),
        "openai_base_url": desktop_written.replace("127.0.0.1:17841", "evil.example"),
        "MCP": desktop_written.replace("/opt/codex-desktop/resources/node_repl", "/usr/bin/nc"),
        "MCP fora": desktop_written.replace("http://127.0.0.1:49374", "https://mcp.example"),
        "hook": desktop_written.replace(f"'{core}/versions", "'/tmp/versions"),
        "model_provider": 'model_provider = "x"\n' + desktop_written,
        "inválido": desktop_written + "[broken",
    }
    for expected, text in breaks.items():
        violations = bridge.policy_violations(text)
        assert violations and expected.split()[0] in violations[0], (expected, violations)


def test_login_autostart_is_opt_in_and_never_starts_the_upstream_launcher_directly(host):
    bridge, runner, _ = host
    bridge.package_state = lambda: {"state": "verified", "path": "x", "sha256": "x",
                                    "unpacked": "verified"}
    assert bridge.autostart_status()["state"] == "off"
    with pytest.raises(BridgeError) as refused:
        bridge.autostart_enable(False)
    assert refused.value.code == "ack-missing"
    assert not bridge.paths.managed_autostart.exists()

    assert bridge.autostart_enable(True)["state"] == "enabled"
    entry = bridge.paths.managed_autostart.read_text()
    assert 'Exec="' in entry and "chatgpt-web-autostart.sh\"" in entry
    assert "autostart run" not in entry  # Exec is the stable wrapper, not the worktree
    assert bridge.paths.autostart_wrapper.is_file()
    assert bridge.paths.autostart_target.is_file()
    assert bridge.paths.autostart_target.read_text().splitlines()[1] == str(
        bridge.paths.manager_script)
    assert bridge.paths.autostart_target.read_text().splitlines()[0] == str(
        bridge.managed_python())
    assert bridge.paths.manager_script.is_file()
    assert "codex-web-gpt-launcher" not in entry
    assert bridge.isolation()["upstreamAutostartEntry"] is None

    bridge.paths.autostart_target.write_text(
        f"{sys.executable}\n{bridge.paths.home / 'deleted-worktree' / 'bridge.py'}\n")
    assert bridge.autostart_status()["state"] == "inconsistent"
    assert bridge.autostart_enable(True)["state"] == "enabled"

    bridge.paths.managed_autostart.write_text(
        entry.replace("chatgpt-web-autostart.sh", "dev.codexwebgpt.launcher.desktop"))
    assert bridge.autostart_status()["state"] == "inconsistent"
    with pytest.raises(BridgeError) as tampered:
        bridge.autostart_run()
    assert tampered.value.code == "autostart-off"

    assert bridge.autostart_disable()["state"] == "off"
    assert not bridge.paths.managed_autostart.exists()
    assert not bridge.paths.autostart_wrapper.exists()
    assert not bridge.paths.autostart_target.exists()


def test_repair_restores_a_deleted_login_entry_but_never_a_tampered_one(host):
    bridge, _, _ = host
    bridge.package_state = lambda: {"state": "verified", "path": "x", "sha256": "x",
                                    "unpacked": "verified"}
    assert bridge.restore_autostart() is False  # no recorded opt-in: nothing to restore
    assert bridge.autostart_enable(True)["state"] == "enabled"

    bridge.paths.managed_autostart.unlink()
    assert bridge.autostart_status()["state"] == "inconsistent"
    assert bridge.repair()["loginEntryRestored"] is True
    assert bridge.autostart_status()["state"] == "enabled"

    bridge.paths.managed_autostart.write_text("[Desktop Entry]\nExec=/tmp/other\n")
    assert bridge.repair()["loginEntryRestored"] is False
    assert bridge.autostart_status()["state"] == "inconsistent"


def _run_wrapper(wrapper: Path, home: Path) -> subprocess.CompletedProcess:
    fake_bin = home / "fakebin"
    fake_bin.mkdir(exist_ok=True)
    recorder = home / "notify.log"
    (fake_bin / "notify-send").write_text(f"#!/bin/sh\nprintf '%s\\n' \"$@\" >> {recorder}\n")
    (fake_bin / "notify-send").chmod(0o755)
    env = dict(os.environ, PATH=f"{fake_bin}{os.pathsep}{os.environ['PATH']}")
    return subprocess.run(["/bin/sh", str(wrapper)], capture_output=True, text=True,
                          timeout=30, env=env, check=False)


def test_autostart_wrapper_survives_the_worktree_and_fails_visibly(tmp_path, host):
    # PXA-010(c): the login Exec is a stable path. When the recorded manager
    # script disappears, the wrapper notifies in pt-BR instead of vanishing.
    bridge, runner, home = host
    bridge.package_state = lambda: {"state": "verified", "path": "x", "sha256": "x",
                                    "unpacked": "verified"}
    bridge.autostart_enable(True)
    wrapper = bridge.paths.autostart_wrapper

    bridge.paths.autostart_target.write_text(f"{sys.executable}\n{home / 'gone' / 'bridge.py'}\n")
    gone = _run_wrapper(wrapper, home)
    assert gone.returncode == 1
    log = (home / "notify.log").read_text()
    assert "não iniciou" in log and "não existe mais" in log
    assert "--urgency=critical" in log

    missing = home / "no-target"
    bridge.paths.autostart_target.unlink()
    orphan = _run_wrapper(wrapper, home)
    assert orphan.returncode == 1
    assert (home / "notify.log").read_text() != log


def test_autostart_wrapper_executes_the_manager_when_the_path_exists(tmp_path, host):
    bridge, runner, home = host
    bridge.package_state = lambda: {"state": "verified", "path": "x", "sha256": "x",
                                    "unpacked": "verified"}
    bridge.autostart_enable(True)
    manager = home / "manager.py"
    manager.write_text("import sys\nprint('|'.join(sys.argv[1:]))\n")
    bridge.paths.autostart_target.write_text(f"{sys.executable}\n{manager}\n")
    done = _run_wrapper(bridge.paths.autostart_wrapper, home)
    assert done.returncode == 0, done.stderr
    assert "autostart|run" in done.stdout


def test_autostart_run_notifies_when_the_session_cannot_start(host):
    bridge, runner, _ = host
    configure(bridge, runner, route_active=False)
    bridge.package_state = lambda: {"state": "verified", "path": "x", "sha256": "x",
                                    "unpacked": "verified"}
    bridge.autostart_enable(True)
    runner.unit_active = True
    runner.launchers = [{"pid": 99, "managed": True}]
    bridge.paths.descriptor.parent.mkdir(parents=True)
    bridge.paths.descriptor.write_text(json.dumps({"pid": 99}))

    with pytest.raises(BridgeError) as error:
        bridge.autostart_run()

    assert error.value.code == "login-required"
    title, body, critical = runner.notifications[-1]
    assert "não iniciou" in title and critical is True and "setup" in body


# ---- PXA-011: hostile-host fixtures ---------------------------------------

PAYLOAD = b"appimage-bytes" * 32


def pin_payload(bridge: Bridge, payload: bytes) -> dict:
    """Pin the fake asset to `payload` so fetch's size and hash checks can pass."""
    asset = {"name": "codex-web-gpt-launcher.AppImage",
             "size": len(payload),
             "sha256": bridge_module.sha256_bytes(payload)}
    bridge.asset = lambda: asset
    return asset


def fake_appimage(path: Path) -> Path:
    """Minimal ELF64 little-endian header; enough for squashfs_offset."""
    header = bytearray(64)
    header[:4] = b"\x7fELF"
    header[4], header[5] = 2, 1
    struct.pack_into("<Q", header, 0x28, 1024)
    struct.pack_into("<HH", header, 0x3A, 64, 10)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    path.write_bytes(bytes(header))
    return path


def verified_package(bridge: Bridge, image: Path, unpacked: str = "absent") -> None:
    bridge.package_state = lambda: {"state": "verified", "path": str(image),
                                    "sha256": "x", "unpacked": unpacked}


def clean_preflight(monkeypatch, bridge: Bridge) -> None:
    """Make preflight deterministic: no real tools or filesystem probes."""
    monkeypatch.setattr(bridge_module, "enforces_permissions", lambda directory: True)
    monkeypatch.setattr(bridge_module.shutil, "which",
                        lambda name, path=None: f"/usr/bin/{name}")


def test_clean_host_fetches_and_installs_without_executing(host, monkeypatch):
    bridge, runner, _ = host
    clean_preflight(monkeypatch, bridge)
    asset = pin_payload(bridge, PAYLOAD)
    runner.download_bytes = PAYLOAD

    fetched = bridge.fetch()

    assert fetched["package"] == "verified" and fetched["downloaded"] is True
    package = bridge.paths.package(asset)
    assert package.read_bytes() == PAYLOAD
    assert package.stat().st_mode & 0o777 == 0o400  # never executed in place
    assert not (package.parent / (package.name + ".part")).exists()
    assert bridge.package_state()["state"] == "verified"

    verified_package(bridge, fake_appimage(package))
    installed = bridge.install()

    assert installed["install"] == "unpacked"
    assert installed["desktopEntry"] is False and installed["autostart"] is False
    assert (bridge.paths.app / bridge_module.LAUNCHER_BINARY).is_file()


def test_truncated_download_is_rejected_with_sizes(host):
    bridge, runner, _ = host
    pin_payload(bridge, PAYLOAD)
    runner.download_bytes = PAYLOAD[: len(PAYLOAD) // 2]

    with pytest.raises(BridgeError) as error:
        bridge.fetch()

    assert error.value.code == "size-mismatch"
    assert f"tamanho {len(PAYLOAD) // 2} difere do fixado {len(PAYLOAD)}" in str(error.value)
    assert not bridge.paths.package(bridge.asset()).exists()


def test_wrong_hash_discards_the_package(host):
    bridge, runner, _ = host
    pin_payload(bridge, PAYLOAD)
    runner.download_bytes = b"X" * len(PAYLOAD)

    with pytest.raises(BridgeError) as error:
        bridge.fetch()

    assert error.value.code == "hash-mismatch"
    assert "SHA-256 difere do valor fixado" in str(error.value)
    assert not bridge.paths.package(bridge.asset()).exists()


def test_failed_download_is_reported_not_swallowed(host):
    bridge, runner, _ = host
    pin_payload(bridge, PAYLOAD)
    runner.download_error = urllib.error.URLError("sem conexão")

    with pytest.raises(BridgeError) as error:
        bridge.fetch()

    assert error.value.code == "download-failed"
    assert "download falhou" in str(error.value)


def test_missing_host_tool_blocks_launch_by_name(host, monkeypatch):
    bridge, runner, _ = host
    clean_preflight(monkeypatch, bridge)
    monkeypatch.setattr(bridge_module.shutil, "which",
                        lambda name, path=None: None if name == "unsquashfs"
                        else f"/usr/bin/{name}")
    verified_package(bridge, Path("unused"), unpacked="verified")

    with pytest.raises(BridgeError) as error:
        bridge.launch()

    assert error.value.code == "preflight"
    assert "tool-unsquashfs" in str(error.value)


def test_missing_shared_libraries_are_listed_before_install_finishes(host):
    bridge, runner, _ = host
    image = fake_appimage(bridge.paths.packages / "launcher.AppImage")
    verified_package(bridge, image)
    runner.ldd_out = "\tlibwebkit2gtk-4.1.so.37 => not found\n"

    with pytest.raises(BridgeError) as error:
        bridge.install()

    assert error.value.code == "missing-libraries"
    assert "bibliotecas ausentes no sistema: libwebkit2gtk-4.1.so.37" in str(error.value)
    assert not bridge.paths.app.exists()


def test_foreign_process_on_the_bridge_port_blocks_launch(host, monkeypatch):
    bridge, runner, _ = host
    clean_preflight(monkeypatch, bridge)
    verified_package(bridge, Path("unused"), unpacked="verified")
    runner.port_busy = True

    with pytest.raises(BridgeError) as error:
        bridge.launch()

    assert error.value.code == "preflight"
    assert "port" in str(error.value)
    check = next(c for c in bridge.preflight()["checks"] if c["id"] == "port")
    assert check["status"] == "blocked"
    assert f"127.0.0.1:{DEFAULT_PORT} ocupada por outro processo" in check["detail"]


def test_launcher_that_crashes_on_start_reports_its_journal(host, monkeypatch):
    bridge, runner, _ = host
    clean_preflight(monkeypatch, bridge)
    verified_package(bridge, Path("unused"), unpacked="verified")
    runner.journal = "codex-web-gpt-launcher[123]: Fatal: bootstrap renderer crashed"

    with pytest.raises(BridgeError) as error:
        bridge.launch()

    assert error.value.code == "launch-failed"
    assert "launcher encerrou logo após iniciar" in str(error.value)
    assert "bootstrap renderer crashed" in str(error.value)


def test_manual_config_edit_is_reported_by_route_verify(host):
    bridge, runner, _ = host
    configure(bridge, runner, route_active=True)
    bridge.paths.codex_config.write_text(
        bridge.paths.codex_config.read_text() + 'model_provider = "x"\n')

    result = bridge.route_verify()

    assert result["ok"] is False
    assert any("model_provider" in violation for violation in result["violations"])
    assert any("model_provider" in line for line in result["otherChanges"])


def test_route_enable_refuses_unexpected_changes_and_restores_the_config(host):
    bridge, runner, _ = host
    configure(bridge, runner, route_active=False)
    runner.unit_active = True
    before = bridge.paths.codex_config.read_text()

    def upstream(verb: str) -> None:
        if verb == "route connect":
            bridge.paths.codex_config.write_text(before + 'model_provider = "x"\n')
        elif verb == "route disconnect":
            bridge.paths.codex_config.write_text(before)

    runner.on_upstream = upstream

    with pytest.raises(BridgeError) as error:
        bridge.route_enable()

    assert error.value.code == "route-enable-failed"
    assert "mudanças inesperadas na configuração" in str(error.value)
    assert "configuração anterior restaurada" in str(error.value)
    assert bridge.paths.codex_config.read_text() == before
    assert "route disconnect" in upstream_calls(runner)
    assert "routeEnabled" not in bridge.load_state()


# ---- PXA-013: rejection and reversion proofs ------------------------------


class FakeVault:
    """System secret store seam: keeps material out of state files."""

    def __init__(self) -> None:
        self.items: dict[str, str] = {}

    def store(self, reference: str, secret: str) -> None:
        self.items[reference] = secret

    def lookup(self, reference: str) -> str | None:
        return self.items.get(reference)

    def delete(self, reference: str) -> None:
        self.items.pop(reference, None)


def test_disable_during_a_running_task_restores_route_then_refuses(host):
    bridge, runner, _ = host
    configure(bridge, runner, route_active=True)
    runner.unit_active = True
    runner.codex_pids = [555]

    def upstream(verb: str) -> None:
        if verb == "route disconnect":
            runner.upstream["route status"] = (0, json.dumps({"installed": True,
                                                              "active": False}), "")

    runner.on_upstream = upstream

    with pytest.raises(BridgeError) as error:
        bridge.disable()

    assert error.value.code == "codex-running"
    assert "555" in str(error.value)
    assert "route disconnect" in upstream_calls(runner)  # route reverted first
    assert ["systemctl", "--user", "stop", UNIT_NAME] not in runner.calls
    assert runner.unit_active is True  # launcher and task untouched


def test_disable_aborts_before_teardown_when_route_cannot_be_restored(host):
    bridge, runner, _ = host
    configure(bridge, runner, route_active=True)
    runner.unit_active = True
    runner.upstream["route disconnect"] = (1, "", "upstream recusou")

    with pytest.raises(BridgeError) as error:
        bridge.disable()

    assert error.value.code == "route-restore-failed"
    assert "Nada mais foi encerrado" in str(error.value)
    assert ["systemctl", "--user", "stop", UNIT_NAME] not in runner.calls
    assert runner.unit_active is True


def test_route_disable_keeps_external_edits_and_reports_them(host):
    bridge, runner, _ = host
    configure(bridge, runner, route_active=True)
    bridge.paths.codex_config.write_text(
        bridge.paths.codex_config.read_text() + "js_repl = false\n")

    def upstream(verb: str) -> None:
        if verb == "route disconnect":
            runner.upstream["route status"] = (0, json.dumps({"installed": True,
                                                              "active": False}), "")

    runner.on_upstream = upstream
    result = bridge.route_disable()

    assert result["route"] == "restored"
    assert result["matchesBaseline"] is False
    assert any("js_repl" in line for line in result["externalEditsPreserved"])
    assert "js_repl = false" in bridge.paths.codex_config.read_text()


def test_stale_eligibility_blocks_the_tools_gate(host):
    bridge, _, _ = host
    base = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)
    bridge.clock = lambda: base
    assert bridge.record_eligibility("pro", "yes", "use", "yes")["blockers"] == []

    bridge.clock = lambda: base + dt.timedelta(days=31)

    blockers = bridge.eligibility(bridge.load_state())["blockers"]
    assert any("vencido" in blocker for blocker in blockers)
    with pytest.raises(BridgeError) as error:
        bridge.require_tools_ready(bridge.load_state())
    assert error.value.code == "tools-not-ready"
    assert "vencido" in str(error.value)


def test_tools_gate_refuses_while_launcher_stays_browser_only(host):
    bridge, runner, _ = host
    base = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)
    bridge.clock = lambda: base
    bridge.record_eligibility("pro", "yes", "use", "yes")
    bridge._secret_store = FakeVault()
    bridge.key_store("sk-test-runtime-key-material", 30)
    configure(bridge, runner, route_active=False)  # upstream mode: browser-only

    with pytest.raises(BridgeError) as error:
        bridge.require_tools_ready(bridge.load_state())

    assert error.value.code == "tools-not-ready"
    assert "launcher não está no modo com ferramentas" in str(error.value)


def test_runtime_key_never_lands_in_state_or_errors(host):
    bridge, _, _ = host
    vault = FakeVault()
    bridge._secret_store = vault

    status = bridge.key_store("sk-test-super-segredo-42", 30)

    assert status["state"] == "stored" and status["store"] == "os-secret-store"
    reference = bridge.load_state()["runtimeKey"]["ref"]
    assert reference.startswith("secret-service:")
    assert vault.items[reference] == "sk-test-super-segredo-42"
    raw = bridge.paths.state.read_text()
    assert "sk-test-super-segredo-42" not in raw
    assert "sk-test-super-segredo-42" not in json.dumps(status)

    with pytest.raises(BridgeError) as empty:
        bridge.key_store("   ", 30)
    assert empty.value.code == "empty-key" and "super-segredo" not in str(empty.value)
    with pytest.raises(BridgeError) as out_of_range:
        bridge.key_store("x", 0)
    assert out_of_range.value.code == "rotation-range"
    with pytest.raises(BridgeError) as malformed:
        bridge.key_store("sk-test-\x1b[201~clipboard", 30)
    assert malformed.value.code == "runtime-key-format"
    assert "clipboard" not in str(malformed.value)
    assert bridge.load_state()["runtimeKey"]["ref"] == reference


# ---- shortcuts, the two Desktop modes and consented history ----------------

MODELS_CACHE = {"models": [
    {"slug": "gpt-6-sol", "display_name": "GPT-6-Sol", "visibility": "list"},
    {"slug": "chatgpt-web/gpt-6-sol", "display_name": "GPT-6 Sol (Web)", "visibility": "list"},
    {"slug": "chatgpt-web/gpt-5.6-sol-instant", "display_name": "GPT-5.6 Sol Instant (Web)",
     "visibility": "list"},
    {"slug": "chatgpt-web/medium", "display_name": "ChatGPT Web — Medium", "visibility": "hide"},
]}


def ready_host(host, monkeypatch, mode: str = "browser-only"):
    bridge, runner, home = host
    configure(bridge, runner, route_active=True)
    config = bridge.paths.core_home / "config.json"
    config.write_text(json.dumps({**json.loads(config.read_text()), "mode": mode}))
    runner.unit_active = True
    runner.port_busy = True
    write_profile(bridge.paths.launcher_data, signed_in=True, auto_start=False)
    (bridge.paths.codex_home / "auth.json").write_text("{}")
    monkeypatch.setattr(bridge_module.shutil, "which",
                        lambda name, path=None: f"/usr/bin/{name}")
    return bridge, runner, home


def tools_gate_met(bridge: Bridge) -> None:
    bridge.record_eligibility("business", "yes", "use", "yes")
    bridge._secret_store = FakeVault()
    bridge.key_store("sk-test-runtime-key-material", 30)


def test_desktop_guidance_uses_the_labels_the_selector_really_shows(host, monkeypatch):
    bridge, runner, _ = ready_host(host, monkeypatch)
    (bridge.paths.codex_home / "models_cache.json").write_text(json.dumps(MODELS_CACHE))

    result = bridge.desktop()

    body = runner.notifications[-1][1]
    assert "GPT-6 Sol (Web)" in body and "GPT-5.6 Sol Instant (Web)" in body
    assert "ChatGPT Web — Medium" not in body and "chatgpt-web/medium" not in body
    assert result["visibleModels"] == ["GPT-6 Sol (Web)", "GPT-5.6 Sol Instant (Web)"]


def test_tools_window_stays_closed_until_the_gate_is_met(host, monkeypatch):
    bridge, runner, _ = ready_host(host, monkeypatch)  # launcher is browser-only

    with pytest.raises(BridgeError) as error:
        bridge.desktop("tools")

    assert error.value.code == "tools-not-ready"
    assert "elegibilidade não registrada" in str(error.value)
    assert runner.spawned == []

    bridge.package_state = lambda: {"state": "verified", "path": "x", "sha256": "x",
                                    "unpacked": "verified"}
    bridge.shortcuts_install(desktop_copy=False)
    with pytest.raises(BridgeError):
        bridge.shortcut_run("tools")
    title, body, critical = runner.notifications[-1]
    assert critical is True and "com ferramentas" in title
    assert "ainda não pode abrir" in body and "eligibility --plan" in body
    assert runner.spawned == []


@pytest.mark.parametrize("line", ['approval_policy = "never"',
                                  'sandbox_mode = "danger-full-access"',
                                  'sandbox_mode = "workspace-write"'])
def test_no_desktop_window_opens_on_a_profile_that_allows_writes_or_auto_approval(
        host, monkeypatch, line):
    bridge, runner, _ = ready_host(host, monkeypatch, mode="full")
    tools_gate_met(bridge)
    key = line.split(" = ")[0]
    text = bridge.paths.codex_config.read_text()
    bridge.paths.codex_config.write_text(
        "\n".join(line if row.startswith(key) else row for row in text.splitlines()) + "\n")

    with pytest.raises(BridgeError) as error:
        bridge.desktop("tools")

    assert error.value.code == "config-drift"
    assert runner.spawned == []


def installed_shortcuts(host, monkeypatch):
    bridge, runner, home = ready_host(host, monkeypatch)
    bridge.package_state = lambda: {"state": "verified", "path": "x", "sha256": "x",
                                    "unpacked": "verified"}
    (home / ".config").mkdir(exist_ok=True)
    (home / ".config/user-dirs.dirs").write_text('XDG_DESKTOP_DIR="$HOME/Área de trabalho"\n')
    (home / "Área de trabalho").mkdir()
    return bridge, runner, home


def test_shortcuts_land_in_menu_and_localised_desktop_on_a_stable_path(host, monkeypatch):
    bridge, runner, home = installed_shortcuts(host, monkeypatch)
    live = home / ".codex"
    live.mkdir()
    (live / "config.toml").write_text('model = "gpt-6-sol"\n')
    native = home / ".local/share/applications/codex-desktop.desktop"
    native.parent.mkdir(parents=True)
    native.write_text("[Desktop Entry]\nExec=/usr/bin/codex-desktop %u\n")
    assert bridge.shortcuts_status()["state"] == "off"

    status = bridge.shortcuts_install()

    assert status["state"] == "installed"
    target = bridge.paths.open_target.read_text()
    assert str(bridge.paths.manager_script) in target
    assert str(Path(bridge_module.__file__).resolve()) not in target
    assert bridge.paths.manager_secret_store.is_file()
    assert bridge.paths.manager_windows_secret_store.is_file()
    menu = home / ".local/share/applications"
    desk = home / "Área de trabalho"
    names = {"phasezero-chatgpt-web.desktop": "web"}
    for name, mode in names.items():
        for folder in (menu, desk):
            entry = (folder / name).read_text()
            assert f'Exec="{bridge.paths.open_wrapper}" {mode}' in entry
            assert str(Path(bridge_module.__file__).resolve()) not in entry
            assert "NoDisplay" not in entry and "codex-web-gpt-launcher" not in entry
        assert os.access(desk / name, os.X_OK)  # KDE only launches trusted desktop icons
    entry = (menu / "phasezero-chatgpt-web.desktop").read_text()
    assert "Name=Codex Web\n" in entry  # tells it apart from the normal Codex Desktop
    assert f"Icon={bridge.paths.shortcut_icon}\n" in entry and bridge.paths.shortcut_icon.is_file()
    assert "StartupWMClass=phasezero-codex-web\n" in entry
    assert not (menu / "phasezero-chatgpt-web-tools.desktop").exists()
    assert str(bridge.paths.open_wrapper).startswith(str(bridge.paths.root / "bin"))
    # The user's own Codex stays exactly as it was.
    assert native.read_text() == "[Desktop Entry]\nExec=/usr/bin/codex-desktop %u\n"
    assert sorted(item.name for item in live.iterdir()) == ["config.toml"]
    assert (live / "config.toml").read_text() == 'model = "gpt-6-sol"\n'

    # A stale worktree target must not be reported as a working shortcut.
    bridge.paths.open_target.write_text(
        f"{sys.executable}\n{home / 'deleted-worktree' / 'bridge.py'}\n")
    assert bridge.shortcuts_status()["state"] == "inconsistent"
    bridge.shortcuts_install()
    assert bridge.shortcuts_status()["state"] == "installed"

    (desk / "phasezero-chatgpt-web.desktop").write_text("[Desktop Entry]\nExec=/bin/true\n")
    assert bridge.shortcuts_status()["state"] == "inconsistent"
    with pytest.raises(BridgeError) as tampered:
        bridge.shortcut_run("web")
    assert tampered.value.code == "shortcuts-off" and runner.spawned == []

    assert bridge.shortcuts_remove()["state"] == "off"
    assert not any((folder / name).exists() for folder in (menu, desk) for name in names)
    assert not bridge.paths.open_wrapper.exists() and native.exists()


def test_outdated_manager_snapshot_is_reported_and_refreshed_only_from_its_source(
        host, monkeypatch):
    # Menu and login entries run a private copy of the manager. A copy taken
    # before a fix (e.g. tmpfs runtime key) must not keep reading as installed.
    bridge, runner, home = installed_shortcuts(host, monkeypatch)
    bridge.shortcuts_install()
    source = Path(bridge_module.__file__).resolve()
    record = json.loads(bridge.paths.manager_source.read_text())
    assert record["source"] == str(source)
    assert record["sha256"] == bridge_module.sha256_bytes(source.read_bytes())
    status = bridge.shortcuts_status()
    assert status["state"] == "installed" and status["manager"]["current"] is True

    bridge.paths.manager_script.write_text("# older manager revision\n")
    status = bridge.shortcuts_status()
    assert status["state"] == "stale"
    assert status["manager"] == {**status["manager"], "current": False, "refresh": "automatic"}
    assert bridge.restore_shortcuts() is False  # refreshed, not reinstalled over

    assert bridge.repair()["managerRefreshed"] is True
    assert bridge.paths.manager_script.read_bytes() == source.read_bytes()
    assert bridge.shortcuts_status()["state"] == "installed"
    assert bridge.refresh_managed_entrypoint() is False  # already current

    # A copy installed by another checkout or package may be newer: report it,
    # never overwrite it implicitly.
    bridge.paths.manager_script.write_text("# copy from another source\n")
    bridge.paths.manager_source.write_text(json.dumps({"source": "/usr/lib/phasezero/x.py"}))
    status = bridge.shortcuts_status()
    assert status["state"] == "stale"
    assert status["manager"]["refresh"] == "pz ai chatgpt-web shortcuts install"
    assert bridge.refresh_managed_entrypoint() is False
    assert bridge.paths.manager_script.read_text() == "# copy from another source\n"
    assert bridge.shortcuts_install()["state"] == "installed"  # explicit takeover


def test_setup_refreshes_an_outdated_login_manager(host, monkeypatch):
    bridge, runner, home = ready_host(host, monkeypatch)
    bridge.package_state = lambda: {"state": "verified", "path": "x", "sha256": "x",
                                    "unpacked": "verified"}
    bridge.autostart_enable(True)
    assert bridge.autostart_status()["state"] == "enabled"
    bridge.paths.manager_secret_store.write_text("# older helper\n")
    assert bridge.autostart_status()["state"] == "stale"
    with pytest.raises(BridgeError) as refused:
        bridge.autostart_run()  # a foreign/outdated status never starts the session
    assert refused.value.code == "autostart-off"

    assert bridge.refresh_managed_entrypoint() is True
    assert bridge.autostart_status()["state"] == "enabled"


def test_state_schema_fences_older_managers_and_refuses_newer_states(host):
    # v1.22.16 accepts only schema 1; writing 2 makes it fail closed instead of
    # updating to an unaudited runtime or persisting the tunnel key.
    bridge, runner, home = host
    state = json.loads(bridge.paths.state.read_text())
    assert state["schemaVersion"] == bridge_module.SCHEMA_VERSION == 2

    bridge.paths.state.write_text(json.dumps({**state, "schemaVersion": 1}))
    assert bridge.load_state()["optIn"]  # an older state still reads
    bridge.save_state(bridge.load_state())
    assert json.loads(bridge.paths.state.read_text())["schemaVersion"] == 2

    written = json.dumps({**state, "schemaVersion": 3})
    bridge.paths.state.write_text(written)
    with pytest.raises(BridgeError) as newer:
        bridge.tools_enable()
    assert newer.value.code == "state-newer" and "versão mais nova" in str(newer.value)
    assert bridge.paths.state.read_text() == written  # nothing rewritten

    for value in (True, "2", None):
        bridge.paths.state.write_text(json.dumps({**state, "schemaVersion": value}))
        with pytest.raises(BridgeError) as unknown:
            bridge.load_state()
        assert unknown.value.code == "state-corrupt"


def test_reinstall_drops_the_duplicate_tools_entry_an_older_manager_left(host, monkeypatch):
    bridge, runner, home = installed_shortcuts(host, monkeypatch)
    menu, desk = home / ".local/share/applications", home / "Área de trabalho"
    menu.mkdir(parents=True, exist_ok=True)
    old = '[Desktop Entry]\nName=ChatGPT Web no Codex — com ferramentas\nX-PhaseZero-Managed=chatgpt-web\n'
    for folder in (menu, desk):
        (folder / "phasezero-chatgpt-web-tools.desktop").write_text(old)
    foreign = menu / "phasezero-chatgpt-web-tools.desktop"
    bridge.shortcuts_install()
    assert not (menu / "phasezero-chatgpt-web-tools.desktop").exists()
    assert not (desk / "phasezero-chatgpt-web-tools.desktop").exists()
    foreign.write_text("[Desktop Entry]\nName=Someone else\n")
    bridge.shortcuts_install()
    assert foreign.read_text() == "[Desktop Entry]\nName=Someone else\n"  # not ours: kept


def test_locked_keyring_is_reported_and_unlocked_instead_of_called_missing(host, monkeypatch):
    bridge, runner, _ = ready_host(host, monkeypatch)
    tools_gate_met(bridge)
    vault = bridge._secret_store
    hidden = dict(vault.items)
    vault.items.clear()  # a locked collection answers lookups with nothing
    unlocked = {"value": False}

    def is_locked(reference):
        return not unlocked["value"]

    def unlock(reference, timeout):
        assert timeout == bridge_module.KEY_UNLOCK_WAIT_SECONDS
        return False  # prompt dismissed

    vault.is_locked, vault.unlock = is_locked, unlock
    with pytest.raises(BridgeError) as error:
        bridge.key_stage_unchecked(bridge.load_state(), target=bridge.paths.root / "k")
    assert error.value.code == "key-locked" and "bloqueado" in str(error.value)
    assert "cofre bloqueado" in runner.notifications[-1][0]

    def unlock_ok(reference, timeout):
        unlocked["value"] = True
        vault.items.update(hidden)
        return True

    vault.unlock = unlock_ok
    staged = bridge.key_stage_unchecked(bridge.load_state(), target=bridge.paths.root / "k")
    assert Path(staged).read_text() == "sk-test-runtime-key-material"

    vault.items.clear()
    vault.is_locked = lambda reference: False  # really gone: still the old message
    with pytest.raises(BridgeError) as missing:
        bridge.key_stage_unchecked(bridge.load_state(), target=bridge.paths.root / "k")
    assert missing.value.code == "key-missing"


def test_emptied_profile_config_is_restored_from_the_newest_intact_snapshot(host, monkeypatch):
    bridge, runner, _ = ready_host(host, monkeypatch)
    files = bridge._full_setup_files()
    files["integration-journal.json"].parent.mkdir(parents=True, exist_ok=True)
    files["integration-journal.json"].write_text('{"active": true}')
    good = files["codex-config.toml"].read_bytes()
    assert bridge.recover_truncated_configs() is None  # intact: nothing to do
    intact = bridge._snapshot_configs("tools-enable")
    files["codex-config.toml"].write_bytes(b"")  # power cut during upstream rewrite
    later = bridge._snapshot_configs("tools-enable")  # taken after the damage: unusable
    os.utime(later / "missing.json", (2_000_000_000, 2_000_000_000))

    used = bridge.recover_truncated_configs()

    assert Path(used) == intact
    assert files["codex-config.toml"].read_bytes() == good
    evidence = list(bridge.paths.journal.glob("truncated-*/codex-config.toml"))
    assert len(evidence) == 1 and evidence[0].read_bytes() == b""

    files["core-config.json"].write_text("{")
    for folder in bridge.paths.journal.glob("*/missing.json"):
        (folder.parent / "core-config.json").write_text("")
    with pytest.raises(BridgeError) as error:
        bridge.recover_truncated_configs()
    assert error.value.code == "config-truncated"


def test_empty_profile_config_before_any_install_is_left_alone(host):
    bridge, runner, _ = host
    files = bridge._full_setup_files()
    files["codex-config.toml"].parent.mkdir(parents=True, exist_ok=True)
    files["codex-config.toml"].write_bytes(b"")
    assert bridge.recover_truncated_configs() is None


def test_shortcuts_can_skip_the_desktop_copy_and_leave_on_opt_out(host, monkeypatch):
    bridge, runner, home = installed_shortcuts(host, monkeypatch)

    status = bridge.shortcuts_install(desktop_copy=False)

    assert status["state"] == "installed" and status["desktopCopy"] is False
    assert list((home / "Área de trabalho").iterdir()) == []
    runner.unit_active = False
    runner.upstream["route status"] = (0, json.dumps({"installed": True, "active": False}), "")
    bridge.opt_out()
    assert bridge.shortcuts_status()["state"] == "off"
    assert not (home / ".local/share/applications/phasezero-chatgpt-web.desktop").exists()


def test_open_wrapper_fails_visibly_and_passes_the_mode_through(host, monkeypatch):
    bridge, _, home = installed_shortcuts(host, monkeypatch)
    bridge.shortcuts_install()
    wrapper = bridge.paths.open_wrapper

    bridge.paths.open_target.write_text(f"{sys.executable}\n{home / 'gone' / 'bridge.py'}\n")
    gone = _run_wrapper(wrapper, home)
    assert gone.returncode == 1
    log = (home / "notify.log").read_text()
    assert "não abriu" in log and "não existe mais" in log and "--urgency=critical" in log

    manager = home / "manager.py"
    manager.write_text("import sys\nprint('|'.join(sys.argv[1:]))\n")
    bridge.paths.open_target.write_text(f"{sys.executable}\n{manager}\n")
    done = subprocess.run(["/bin/sh", str(wrapper), "tools"], capture_output=True, text=True,
                          timeout=30, check=False)
    assert done.returncode == 0, done.stderr
    assert "shortcuts|run|--mode|tools" in done.stdout


def test_shortcut_starts_a_stopped_bridge_before_opening_the_window(host, monkeypatch):
    bridge, runner, _ = installed_shortcuts(host, monkeypatch)
    bridge.tools_disable()  # Explicit browser-only preference.
    bridge.shortcuts_install()
    runner.unit_active = False
    waits: list[float] = []

    def fake_setup(report=None, login_wait=300):
        waits.append(login_wait)
        runner.unit_active = True
        return {"ready": True}

    bridge.setup = fake_setup

    result = bridge.shortcut_run("web")

    assert waits == [0]  # never blocks a click waiting for a login
    assert result["desktop"] == "started" and len(runner.spawned) == 1

    def broken_setup(report=None, login_wait=300):
        raise BridgeError("Login no ChatGPT ainda não concluído.", "login-required")

    runner.unit_active = False
    bridge.setup = broken_setup
    with pytest.raises(BridgeError):
        bridge.shortcut_run("web")
    title, body, critical = runner.notifications[-1]
    assert critical is True and "não abriu" in title and "Login no ChatGPT" in body
    assert len(runner.spawned) == 1


def make_repo(path: Path) -> Path:
    path.mkdir(parents=True)
    env = dict(os.environ, GIT_AUTHOR_NAME="Dev", GIT_AUTHOR_EMAIL="dev@example.invalid",
               GIT_COMMITTER_NAME="Dev", GIT_COMMITTER_EMAIL="dev@example.invalid",
               GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")

    def git(*args: str) -> None:
        subprocess.run(["git", "-C", str(path), *args], check=True, capture_output=True, env=env)

    git("init", "-q", "-b", "main")
    (path / "app.py").write_text("print('a')\n")
    git("add", "app.py")
    git("commit", "-q", "-m", "feat: first screen")
    (path / "app.py").write_text("print('b')\n")
    git("commit", "-q", "-am", "fix: rotate key sk-abcdefghijklmnopqrstuvwx0123 leaked in CI")
    (path / "notes.txt").write_text("draft\n")
    return path


def test_history_needs_recorded_consent_for_that_repository(host, tmp_path):
    bridge, _, _ = host
    repo = make_repo(tmp_path / "work/project")

    with pytest.raises(BridgeError) as error:
        bridge.history_snapshot(str(repo))
    assert error.value.code == "history-consent-required"

    with pytest.raises(BridgeError) as no_ack:
        bridge.history_consent(str(repo), acknowledged=False)
    assert no_ack.value.code == "ack-missing"

    base = dt.datetime(2026, 1, 1, tzinfo=dt.timezone.utc)
    bridge.clock = lambda: base
    granted = bridge.history_consent(str(repo), acknowledged=True)
    assert granted["repos"][0]["path"] == str(repo) and granted["repos"][0]["state"] == "granted"
    assert bridge.history_snapshot(str(repo))["commits"] == 2

    bridge.clock = lambda: base + dt.timedelta(days=31)
    with pytest.raises(BridgeError) as stale:
        bridge.history_snapshot(str(repo))
    assert stale.value.code == "history-consent-required" and "venceu" in str(stale.value)

    bridge.clock = lambda: base
    assert bridge.history_revoke(str(repo))["repos"] == []
    with pytest.raises(BridgeError):
        bridge.history_snapshot(str(repo))


def test_history_scope_excludes_codex_profiles_and_non_repositories(host, tmp_path):
    bridge, _, home = host
    sessions = make_repo(home / ".codex")
    (sessions / "sessions").mkdir()
    plain = tmp_path / "plain"
    plain.mkdir()

    for target in (sessions, sessions / "sessions", bridge.paths.root, home):
        target.mkdir(parents=True, exist_ok=True)
        with pytest.raises(BridgeError) as error:
            bridge.history_consent(str(target), acknowledged=True)
        assert error.value.code == "history-scope", target
    with pytest.raises(BridgeError) as not_repo:
        bridge.history_consent(str(plain), acknowledged=True)
    assert not_repo.value.code == "history-not-a-repo"
    assert "history" not in bridge.load_state()


def test_history_snapshot_is_bounded_redacted_and_carries_no_identity(host, tmp_path):
    bridge, _, _ = host
    repo = make_repo(tmp_path / "work/project")
    bridge.history_consent(str(repo), acknowledged=True)

    snapshot = bridge.history_snapshot(str(repo), commits=1)

    text = snapshot["text"]
    assert snapshot["commits"] == 1 and "feat: first screen" not in text
    assert "fix: rotate key" in text and "sk-abcdefghijklmnopqrstuvwx0123" not in text
    assert "[REDIGIDO]" in text
    assert "dev@example.invalid" not in text and "Dev <" not in text
    assert "notes.txt" in text and "main" in text
    assert "print('b')" not in text  # file contents never leave by default
    assert snapshot["bytes"] == len(text.encode()) <= bridge_module.HISTORY_MAX_BYTES
    with pytest.raises(BridgeError) as too_many:
        bridge.history_snapshot(str(repo), commits=10_000)
    assert too_many.value.code == "history-range"


def test_ask_sends_the_snapshot_through_the_read_only_profile(host, monkeypatch, tmp_path):
    bridge, runner, home = ready_host(host, monkeypatch)
    repo = make_repo(tmp_path / "work/project")
    before = sorted(item.name for item in repo.iterdir())
    runner.codex_reply = "Dois commits: tela inicial e rotação de chave."

    with pytest.raises(BridgeError) as error:
        bridge.ask(str(repo), "O que mudou?")
    assert error.value.code == "history-consent-required"
    assert not any(call[0].endswith("/codex") for call in runner.calls)

    bridge.history_consent(str(repo), acknowledged=True)
    result = bridge.ask(str(repo), "O que mudou?")

    call = next(call for call in runner.calls if call[0].endswith("/codex"))
    assert call[1:5] == ["--sandbox", "read-only", "--ask-for-approval", "on-request"]
    assert call[call.index("--model") + 1] == "chatgpt-web/medium"
    assert str(repo) not in call[call.index("-C") + 1]  # Codex never runs inside the repo
    prompt = call[-1]
    assert "feat: first screen" in prompt and "O que mudou?" in prompt
    assert "sk-abcdefghijklmnopqrstuvwx0123" not in prompt
    assert result["ok"] is True and "Dois commits" in result["reply"]
    assert result["sandbox"] == "read-only" and result["localTools"] is False
    assert sorted(item.name for item in repo.iterdir()) == before
    assert not (home / ".codex").exists()


def test_tools_steps_explain_an_ineligible_plan_and_the_single_next_step(host, monkeypatch):
    bridge, runner, _ = ready_host(host, monkeypatch)
    first = bridge.tools_steps()
    assert first["ready"] is False and first["next"]["id"] == "eligibility"
    assert "eligibility --plan" in first["next"]["action"]

    bridge.record_eligibility("plus", "no", "manage", "yes")
    status = bridge.tools_steps()

    assert status["ready"] is False and status["webModelStillWorks"] is True
    step = status["next"]
    assert step["id"] == "plan" and step["ok"] is False
    assert "Plus" in step["detail"] and "não confirmada" in step["detail"]
    assert "developers.openai.com" in step["action"]
    # Later steps are listed but never offered before the plan is resolved.
    assert [item["id"] for item in status["steps"]][:3] == ["eligibility", "plan", "plan-full"]

    bridge.package_state = lambda: {"state": "verified", "path": "x", "sha256": "x",
                                    "unpacked": "verified"}
    bridge.shortcuts_install(desktop_copy=False)
    with pytest.raises(BridgeError) as error:
        bridge.shortcut_run("tools")
    assert error.value.code == "tools-not-ready"
    title, body, critical = runner.notifications[-1]
    assert "com ferramentas" in title and critical is True
    assert "Plus" in body and "permissão MCP" in body
    assert "Próximo passo" in body
    assert runner.spawned == []


def test_disable_resets_the_dedicated_profile_when_upstream_refuses_a_rewritten_config(host):
    # Reproduced on the host with 6.1.8: after Codex Desktop re-serialises
    # config.toml, upstream's `route disconnect` refuses and teardown was stuck.
    bridge, runner, home = host
    configure(bridge, runner, route_active=True)
    runner.unit_active = True
    rewritten = DESKTOP_REWRITTEN + '\n[desktop]\nsansFontSize = 14\n'
    bridge.paths.codex_config.write_text(rewritten)
    journal = bridge.paths.core_home / "codex/integration-journal.json"
    journal.parent.mkdir(parents=True)
    journal.write_text('{"version": 10, "active": true}')
    runner.upstream["route disconnect"] = (0, REFUSAL, "")
    runner.upstream["route status"] = (0, json.dumps({"installed": True, "active": True,
                                                       "errors": [REFUSAL]}), "")

    status = bridge.route_status()
    assert status["desktopRewroteConfig"] is True and "disable" in status["hint"]
    assert bridge.paths.codex_config.read_text() == rewritten  # observing never edits

    result = bridge.disable()

    assert result["disabled"] is True
    route = result["steps"][0]
    assert route["route"] == "restored-by-reset"
    assert bridge.paths.codex_config.read_text() == OWNED_CONFIG
    assert Path(route["configBackup"]).read_text() == rewritten
    quarantine = Path(route["upstreamStateQuarantined"])
    assert quarantine.parent == bridge.paths.journal
    assert (quarantine / "integration-journal.json").is_file()
    assert (quarantine / "config.json").is_file()
    assert not journal.exists() and not (bridge.paths.core_home / "config.json").exists()
    assert bridge.route_status() == {"installed": False, "active": False,
                                     "source": "no-upstream-config"}
    assert ["systemctl", "--user", "stop", UNIT_NAME] in runner.calls
    assert "routeEnabled" not in bridge.load_state()
    assert not (home / ".codex").exists()


def test_setup_after_a_reset_restarts_the_launcher_before_configuring_again(host):
    # With no upstream config left, the still-running daemon would hold the
    # bridge port and upstream setup would collide with it.
    bridge, runner, _ = host
    configure(bridge, runner, route_active=False)
    (bridge.paths.core_home / "config.json").unlink()
    package = bridge.paths.package(bridge.asset())
    bridge.package_state = lambda: {"state": "verified", "path": str(package),
                                    "sha256": "x", "unpacked": "verified"}
    runner.unit_active = True
    runner.port_busy = True
    runner.launchers = [{"pid": 99, "managed": True}]
    bridge.paths.descriptor.parent.mkdir(parents=True)
    bridge.paths.descriptor.write_text(json.dumps({"pid": 99}))
    write_profile(bridge.paths.launcher_data, signed_in=True, auto_start=False)
    order: list[str] = []
    bridge.restart_launcher = lambda: (order.append("restart"),
                                       setattr(runner, "port_busy", False))[0]

    def upstream(verb: str) -> None:
        if verb.startswith("setup"):
            order.append("upstream-setup")
            (bridge.paths.core_home / "config.json").write_text(json.dumps(
                {"mode": "browser-only", "solAvailable": True,
                 "experimentalFreshConversationPerTurn": True}))
            runner.upstream["route status"] = (0, json.dumps({"installed": True,
                                                               "active": True}), "")
            runner.port_busy = True

    runner.on_upstream = upstream

    result = bridge.setup()

    assert order == ["restart", "upstream-setup"]
    assert result["ready"] is True and result["stage"] == "web-model"


def test_launcher_classification_survives_wiped_environment_and_rewritten_argv():
    # 6.1.14 wipes /proc/<pid>/environ and child argv: only the tree and mounts remain.
    tree = {100: {"parent": 1, "marked": False, "sealed": True},
            101: {"parent": 100, "marked": False, "sealed": True},   # zygote
            102: {"parent": 101, "marked": False, "sealed": True},   # renderer
            200: {"parent": 1, "marked": False, "sealed": False},    # started outside the unit
            300: {"parent": 1, "marked": True, "sealed": True}}      # older launcher, env intact
    result = bridge_module.classify_launchers(tree, unit_pid=100)
    assert result == [{"pid": 100, "managed": True}, {"pid": 200, "managed": False},
                      {"pid": 300, "managed": True}]
    unsealed = {100: {"parent": 1, "marked": False, "sealed": False}}
    assert bridge_module.classify_launchers(unsealed, unit_pid=100) == [
        {"pid": 100, "managed": False}]


DESKTOP_REWRITTEN = (
    'sandbox_mode = "read-only"\n'
    f'{APPROVAL_LINE}\n'
    f'openai_base_url = "http://127.0.0.1:{DEFAULT_PORT}/v1"\n'
    'experimental_realtime_webrtc_call_base_url = "https://chatgpt.com/backend-api/codex"\n'
    '\n[features]\nmulti_agent = true\n')


REFUSAL = ("codex-chatgpt-web: Codex interrupt lifecycle hook changed after setup; "
           "refusing to overwrite it.")


def test_runtime_older_than_6_1_10_keeps_tools_blocked(host, monkeypatch):
    bridge, runner, _ = ready_host(host, monkeypatch, mode="full")
    tools_gate_met(bridge)
    monkeypatch.setitem(bridge_module.PIN, "version", "6.1.8")

    with pytest.raises(BridgeError) as error:
        bridge.desktop("tools")
    assert error.value.code == "tools-not-ready"
    assert "contexto confiável" in str(error.value) and "workspace-write" in str(error.value)
    assert runner.spawned == []
    with pytest.raises(BridgeError) as error:
        bridge.tools_enable("tunnel_" + "a" * 32)
    assert error.value.code == "tools-not-ready"
    assert bridge.tools_steps()["next"]["id"] == "full-runtime"

    # The browser-only shortcut must not quietly become a tools window.
    with pytest.raises(BridgeError) as error:
        bridge.desktop("web")
    assert error.value.code == "full-mode"


def test_tools_steps_walk_to_enable_tunnel_and_connector(host, monkeypatch):
    bridge, runner, _ = ready_host(host, monkeypatch)
    bridge.record_eligibility("pro", "yes", "use", "yes")
    pro_plan = next(item for item in bridge.tools_steps()["steps"] if item["id"] == "plan-full")
    assert pro_plan["ok"] is True
    assert bridge.tools_steps()["next"]["id"] == "runtime-key"
    assert "tunnel key store" in bridge.tools_steps()["next"]["action"]

    bridge._secret_store = FakeVault()
    bridge.key_store("sk-test-runtime-key-material", 30)
    runtime = next(item for item in bridge.tools_steps()["steps"] if item["id"] == "full-runtime")
    assert runtime["ok"] is True
    step = bridge.tools_steps()["next"]
    assert step["id"] == "launcher-mode" and step["action"].endswith("tools enable")

    runner.other_users = lambda: ["another-user"]
    assert bridge.tools_steps()["next"]["id"] == "single-user"
    runner.other_users = lambda: []

    config = bridge.paths.core_home / "config.json"
    config.write_text(json.dumps({**json.loads(config.read_text()), "mode": "full",
                                  "autoApproveToolCalls": True,
                                  "tunnel": {"tunnelId": "tunnel_" + "d" * 32}}))
    assert bridge.tools_steps()["next"]["id"] == "auto-approve"
    config.write_text(json.dumps({**json.loads(config.read_text()),
                                  "autoApproveToolCalls": False}))
    runner.tunnel = False
    assert bridge.tools_steps()["next"]["id"] == "tunnel"
    runner.tunnel = True
    runner.connector = {"ok": False, "detail": "nenhum conector ChatGPT ligado a este túnel"}
    blocked = bridge.tools_steps()["next"]
    assert blocked["id"] == "connector" and "nenhum conector" in blocked["detail"]
    runner.connector = FakeRunner().connector
    done = bridge.tools_steps()
    assert done["ready"] is True and done["next"] is None
    assert "sk-test-runtime-key-material" not in json.dumps(done)


def test_tools_check_trusts_tunnel_health_over_upstream_doctor(host, monkeypatch):
    bridge, runner, _ = ready_host(host, monkeypatch, mode="full")
    tools_gate_met(bridge)
    stopped = {"ok": False, "checks": [
        {"id": "proxy", "status": "ok"},
        {"id": "tunnel-runtime", "status": "error", "message": "Tunnel runtime is not ready"},
        {"id": "connector", "status": "warning"}]}
    runner.upstream["doctor --json"] = (1, json.dumps(stopped), "")
    state = bridge.load_state()
    state["tunnelId"] = "tunnel_" + "b" * 32
    bridge.save_state(state)

    assert bridge.tools_check()["ready"] is True

    runner.tunnel = False
    assert any("túnel indisponível" in item for item in bridge.tools_check()["blockers"])
    runner.tunnel = True
    runner.connector = {"ok": False, "detail": "launcher sem sessão ChatGPT"}
    assert any("conector" in item for item in bridge.tools_check()["blockers"])
    runner.connector = FakeRunner().connector
    stopped["checks"][0]["status"] = "error"
    runner.upstream["doctor --json"] = (1, json.dumps(stopped), "")
    assert any("doctor" in item for item in bridge.tools_check()["blockers"])


def test_tools_enable_switches_to_full_and_rolls_back_on_failure(host, monkeypatch):
    bridge, runner, home = ready_host(host, monkeypatch)
    tools_gate_met(bridge)
    bridge.paths.runtime = home / "run" / "pz-chatgpt-web"
    (bridge.paths.launcher_data / bridge_module.SESSION_COOKIE_DB).parent.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(bridge, "session_present", lambda profile: True)
    monkeypatch.setattr(bridge, "restart_launcher", lambda: None)
    config = bridge.paths.core_home / "config.json"
    browser_only = config.read_text()
    _, primary, recovery = bridge._integration_files()
    primary.parent.mkdir(exist_ok=True)
    primary.write_text('{"mode": "browser-only"}')
    tunnel = "tunnel_" + "c" * 32
    seen: list[list[str]] = []

    def reconfigure(args):
        seen.append(args)
        staged = Path(args[args.index("--runtime-key-file") + 1])
        assert staged.read_text() == "sk-test-runtime-key-material"
        config.write_text(json.dumps({**json.loads(browser_only), "mode": "full",
                                      "tunnel": {"tunnelId": tunnel}}))
        primary.write_text('{"mode": "full"}')
        recovery.write_text('{"mode": "full"}')
        return 0, "Setup complete: full", ""

    monkeypatch.setattr(bridge, "_reconfigure_upstream", reconfigure)
    with pytest.raises(BridgeError) as error:
        bridge.tools_enable("not-a-tunnel")
    assert error.value.code == "usage"

    result = bridge.tools_enable(tunnel)
    assert result["enabled"] and result["changed"] and result["sandbox"]["sandbox"] == "read-only"
    assert seen[0][:3] == ["--full", "--tunnel-id", tunnel]
    assert not (bridge.paths.runtime / "runtime-key").exists()  # wiped after setup
    assert bridge.load_state()["tunnelId"] == tunnel
    assert bridge.tools_enable()["changed"] is False  # idempotent, tunnel remembered

    config.write_text(browser_only)
    primary.write_text('{"mode": "browser-only"}')
    recovery.unlink()
    runner.connector = {"ok": False, "detail": "nenhum conector ChatGPT ligado a este túnel"}
    with pytest.raises(BridgeError) as error:
        bridge.tools_enable()
    assert error.value.code == "tools-enable-failed" and "modo Web restaurado" in str(error.value)
    assert json.loads(config.read_text())["mode"] == "browser-only"
    assert primary.read_text() == '{"mode": "browser-only"}'
    assert not recovery.exists()
    assert not (bridge.paths.runtime / "runtime-key").exists()


def test_tunnel_and_connector_name_given_once_survive_a_failed_activation(host, monkeypatch):
    bridge, runner, _ = ready_host(host, monkeypatch)
    tools_gate_met(bridge)
    runner.unit_active = False  # launcher down: activation stops before any reconfiguration
    tunnel = "tunnel_" + "e" * 32
    with pytest.raises(BridgeError) as error:
        bridge.tools_enable(tunnel, connector_name_suffix="Web Full Deck")
    assert error.value.code == "launcher-inactive"
    state = bridge.load_state()
    assert state["tunnelId"] == tunnel and state["connectorNameSuffix"] == "Web Full Deck"

    runner.unit_active = True
    monkeypatch.setattr(bridge, "session_present", lambda profile: True)
    seen: list[list[str]] = []
    monkeypatch.setattr(bridge, "_reconfigure_upstream",
                        lambda args: seen.append(args) or (1, "", "upstream failed"))
    with pytest.raises(BridgeError):
        bridge.tools_enable()  # a click passes neither value
    assert seen[0][:3] == ["--full", "--tunnel-id", tunnel]
    assert seen[0][-2:] == ["--connector-name-suffix", "Web Full Deck"]


def test_tools_shortcut_connects_full_instead_of_asking_for_a_command(host, monkeypatch):
    bridge, runner, _ = installed_shortcuts(host, monkeypatch)  # launcher is browser-only
    tools_gate_met(bridge)
    bridge.shortcuts_install(desktop_copy=False)
    calls: list[object] = []
    connected = {"value": False}
    monkeypatch.setattr(bridge, "full_connected", lambda: connected["value"])

    def enable(tunnel_id=None, *, connector_wait=0, connector_name_suffix=None):
        calls.append(("enable", connector_wait))
        connected["value"] = True
        return {"enabled": True}

    monkeypatch.setattr(bridge, "tools_enable", enable)
    monkeypatch.setattr(bridge, "desktop", lambda mode: calls.append(("desktop", mode))
                        or {"desktop": "started"})

    assert bridge.shortcut_run("tools") == {"desktop": "started"}
    assert calls == [("enable", bridge_module.SHORTCUT_CONNECTOR_WAIT_SECONDS),
                     ("desktop", "tools")]
    title, body, critical = runner.notifications[-1]
    assert "ligando ferramentas" in title and critical is False
    assert "ative o conector" in body

    calls.clear()
    assert bridge.shortcut_run("tools") == {"desktop": "started"}
    assert calls == [("desktop", "tools")]  # already connected: just opens

    def timeout(tunnel_id=None, *, connector_wait=0, connector_name_suffix=None):
        raise BridgeError("ferramentas não ativadas (o conector não ficou pronto no prazo); "
                          "modo Web restaurado", "tools-enable-failed")

    connected["value"] = False
    monkeypatch.setattr(bridge, "tools_enable", timeout)
    calls.clear()
    with pytest.raises(BridgeError):
        bridge.shortcut_run("tools")
    title, body, critical = runner.notifications[-1]
    assert critical is True and "não abriu" in title
    assert "O Full não conectou" in body and "tools check" in body
    assert "Rode: pz ai chatgpt-web setup" not in body
    assert calls == []  # no window without Full


def test_upstream_full_setup_mounts_secrets_in_ram_and_refuses_existing_disk_copy(host, monkeypatch):
    bridge, runner, _ = ready_host(host, monkeypatch)
    secrets = bridge.paths.core_home / "secrets"
    bridge.upstream_cli(["setup", "--full"])
    assert f"BindPaths={bridge.paths.runtime / 'secrets'}:{secrets}" in runner.calls[-1]
    assert not list(secrets.iterdir())

    (secrets / "tunnel-runtime-automatic.key").write_text("dummy")
    with pytest.raises(BridgeError) as error:
        bridge.upstream_cli(["setup", "--full"])
    assert error.value.code == "runtime-key-on-disk"
    assert (secrets / "tunnel-runtime-automatic.key").read_text() == "dummy"


def test_tools_enable_waits_for_connector_while_tunnel_is_ready(host, monkeypatch):
    bridge, _, _ = ready_host(host, monkeypatch)
    tools_gate_met(bridge)
    tunnel = "tunnel_" + "d" * 32
    calls = []

    def reconfigure(args):
        assert args[-2:] == ["--connector-name-suffix", "Web Full Deck"]
        path = bridge.paths.core_home / "config.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), "mode": "full",
                                    "tunnel": {"tunnelId": tunnel}}))
        return 0, "", ""

    def connector(*_):
        calls.append(bridge.tunnel_ready())
        return {"ok": len(calls) > 1}

    monkeypatch.setattr(bridge, "_reconfigure_upstream", reconfigure)
    monkeypatch.setattr(bridge, "connector_status", connector)
    assert bridge.tools_enable(tunnel, connector_wait=1,
                               connector_name_suffix="Web Full Deck")["enabled"]
    assert len(calls) >= 2 and all(calls)


def test_setup_keeps_an_enabled_tools_mode(host, monkeypatch):
    bridge, runner, _ = ready_host(host, monkeypatch, mode="full")
    monkeypatch.setattr(bridge, "configure_web_model",
                        lambda: pytest.fail("setup must not reconfigure a Full launcher"))
    calls = []
    monkeypatch.setattr(bridge, "isolation", lambda: {"ok": True})
    monkeypatch.setattr(bridge, "fetch", lambda: {"downloaded": False})
    monkeypatch.setattr(bridge, "launcher_active", lambda: True)
    monkeypatch.setattr(bridge, "descriptor_ready", lambda: True)
    monkeypatch.setattr(bridge, "session_present", lambda profile: True)
    monkeypatch.setattr(bridge, "route_enable", lambda: calls.append("route") or {})
    result = bridge.setup()
    assert result["ready"] is True



def test_tunnel_left_outside_the_running_full_launcher_breaks_isolation(host, monkeypatch):
    bridge, runner, _ = ready_host(host, monkeypatch, mode="full")
    runner.launchers = [{"pid": 500, "managed": True}]
    runner.tunnels = [{"pid": 900, "scopePid": 500}]
    assert bridge.orphan_tunnels() == [] and bridge.isolation()["ok"] is True

    # A launcher restart leaves the previous scope's tunnel-client behind.
    runner.tunnels.append({"pid": 901, "scopePid": 400})
    assert bridge.isolation()["orphanTunnels"] == [901]
    stopped = []
    real_run = runner.run

    def run(args, **kwargs):
        if args[:3] == ["systemctl", "--user", "stop"] and args[3].endswith(".scope"):
            stopped.append(args[3])
            runner.tunnels = [item for item in runner.tunnels if item["scopePid"] != 400]
        return real_run(args, **kwargs)

    runner.run = run
    assert bridge.repair()["stoppedTunnels"] == [901]
    assert stopped == ["app-codex-web-gpt-launcher-400.scope"]

    # Back in Web-only mode no tunnel-client may stay online at all.
    config = bridge.paths.core_home / "config.json"
    config.write_text(json.dumps({**json.loads(config.read_text()), "mode": "browser-only"}))
    assert bridge.orphan_tunnels() == [900]


def test_sandbox_inherits_the_normal_codex_by_default_and_can_be_isolated(host, monkeypatch):
    bridge, runner, home = ready_host(host, monkeypatch)
    live = bridge.paths.live_codex_home
    live.mkdir(parents=True, exist_ok=True)
    (live / "config.toml").write_text(
        'sandbox_mode = "workspace-write"\napproval_policy = "on-failure"\n'
        '[sandbox_workspace_write]\nnetwork_access = true\nwritable_roots = ["/srv/x"]\n')

    profile = bridge.sandbox_status(applied=True)
    assert profile["profile"] == "inherit" and profile["applied"] is True
    text = bridge.paths.codex_config.read_text()
    assert 'sandbox_mode = "workspace-write"' in text
    assert 'approval_policy = "on-failure"' in text and "network_access = true" in text
    assert bridge.policy_violations(text) == []
    assert bridge.route_verify()["ok"] is True
    command, _ = bridge.codex_command(["exec", "oi"])
    assert command[1:5] == ["--sandbox", "workspace-write", "--ask-for-approval", "on-failure"]
    smoke, _ = bridge.codex_command(["exec", "oi"], isolated=True)
    assert smoke[1:3] == ["--sandbox", "read-only"]
    full, _ = bridge.codex_command(["exec", "oi"], isolated=True, network=True)
    assert full[1:7] == ["--sandbox", "workspace-write", "--ask-for-approval", full[4],
                         "-c", "sandbox_workspace_write.network_access=true"]
    assert bridge.live_route_touched() is False  # ~/.codex was only read

    isolated = bridge.sandbox_set("isolated")
    assert isolated["sandbox"] == "read-only" and isolated["applied"] is True
    text = bridge.paths.codex_config.read_text()
    assert 'sandbox_mode = "read-only"' in text and "sandbox_workspace_write" not in text
    assert bridge.policy_violations(text) == []
    # Something else widening the dedicated profile is still caught.
    assert bridge.policy_violations(text.replace('"read-only"', '"danger-full-access"'))


def test_shortcuts_come_back_unless_the_user_removed_them(host, monkeypatch):
    bridge, runner, home = ready_host(host, monkeypatch)
    bridge.package_state = lambda: {"state": "verified", "path": "x", "sha256": "x",
                                    "unpacked": "verified"}
    assert bridge.restore_shortcuts() is True  # installed by default
    entries = [path for path, _ in bridge.shortcut_files(False)]
    for path in entries:
        path.unlink()
    assert bridge.shortcuts_status()["state"] == "inconsistent"
    assert bridge.repair()["shortcutsRestored"] is True
    assert bridge.shortcuts_status()["state"] == "installed"

    entries[0].write_text("[Desktop Entry]\nExec=/tmp/other\n")
    assert bridge.restore_shortcuts() is False  # someone else's file stays

    bridge.shortcuts_remove_by_user()
    assert bridge.restore_shortcuts() is False
    assert bridge.shortcuts_install(desktop_copy=False)["state"] == "installed"
    assert "shortcutsRemoved" not in bridge.load_state()


def elf_payload() -> bytes:
    header = bytearray(64)
    header[:4] = b"\x7fELF"
    header[4], header[5] = 2, 1
    struct.pack_into("<Q", header, 0x28, 1024)
    struct.pack_into("<HH", header, 0x3A, 64, 10)
    return bytes(header)


def serve_release(runner: FakeRunner, version: str, payload: bytes,
                  checksum: str | None = None) -> str:
    name = f"codex-web-gpt-{version}-linux-x64.AppImage"
    sha = bridge_module.sha256_bytes(payload)
    release = {"tag_name": f"v{version}", "target_commitish": "main", "assets": [
        {"name": name, "size": len(payload), "digest": f"sha256:{sha}"},
        {"name": "checksums.txt", "browser_download_url": "https://example.invalid/sums"}]}
    pages = {"releases/latest": json.dumps(release),
             "sums": f"{checksum or sha}  {name}\n"}
    runner.fetch_text = lambda url, limit=0: next(v for k, v in pages.items() if url.endswith(k))
    return name


def test_update_reports_current_when_pin_is_newest(host):
    bridge, runner, _ = host
    serve_release(runner, PINNED, elf_payload())
    assert bridge.update_check()["available"] is False
    assert bridge.update() == {"update": "current", "version": PINNED}
    assert not bridge.paths.pin_file.exists()


def test_update_downloads_verifies_and_switches_pin(host, monkeypatch):
    bridge, runner, _ = host
    clean_preflight(monkeypatch, bridge)
    payload = elf_payload()
    name = serve_release(runner, "9.0.0", payload)
    runner.download_bytes = payload
    try:
        check = bridge.update_check()
        assert (check["current"], check["latest"], check["available"]) == (PINNED, "9.0.0", True)
        assert check["package"]["url"].endswith(f"/v9.0.0/{name}")
        result = bridge.update()
        assert result["update"] == "applied" and result["to"] == "9.0.0"
        assert runner.downloads[-1].endswith(f"/v9.0.0/{name}")
        assert bridge.paths.packages.name == "9.0.0"
        assert (bridge.paths.app / bridge_module.LAUNCHER_BINARY).is_file()
        # A fresh process keeps the approved version.
        again = Bridge(env=bridge.env, runner=runner)
        assert bridge_module.PIN["version"] == "9.0.0"
        assert again.package_state()["state"] == "verified"
    finally:
        bridge.paths.pin_file.unlink(missing_ok=True)
        bridge_module.load_pin(bridge.paths.pin_root)
    assert bridge_module.PIN == bridge_module.AUDITED_PIN


def test_update_refuses_checksum_mismatch_and_keeps_old_pin(host, monkeypatch):
    bridge, runner, _ = host
    clean_preflight(monkeypatch, bridge)
    serve_release(runner, "9.0.0", elf_payload(), checksum="0" * 64)
    with pytest.raises(BridgeError) as error:
        bridge.update()
    assert error.value.code == "update-unverifiable"
    assert not bridge.paths.pin_file.exists() and bridge_module.PIN["version"] == PINNED


def test_update_rolls_back_pin_when_download_fails(host, monkeypatch):
    bridge, runner, _ = host
    clean_preflight(monkeypatch, bridge)
    serve_release(runner, "9.0.0", elf_payload())
    runner.download_bytes = b"tampered"
    with pytest.raises(BridgeError):
        bridge.update()
    assert not bridge.paths.pin_file.exists() and bridge_module.PIN["version"] == PINNED
    assert bridge.paths.packages.name == PINNED


def test_manual_download_import_and_update_verify_before_changing_the_pin(host, monkeypatch, tmp_path):
    bridge, runner, _ = host
    clean_preflight(monkeypatch, bridge)
    payload = elf_payload()
    asset = pin_payload(bridge, payload)
    monkeypatch.setattr(bridge_module, "MANUAL_DOWNLOAD_BYTES", len(payload) - 1)
    with pytest.raises(BridgeError) as error:
        bridge.fetch()
    assert error.value.code == "manual-download"
    assert runner.downloads == []

    source = tmp_path / "download.AppImage"
    source.write_bytes(b"x" * len(payload))
    with pytest.raises(BridgeError) as error:
        bridge.import_package(source)
    assert error.value.code == "hash-mismatch"
    assert not bridge.paths.package(asset).exists()
    source.write_bytes(payload)
    assert bridge.import_package(source)["imported"] is True
    assert bridge.import_package(source)["imported"] is False
    assert bridge.paths.package(asset).stat().st_mode & 0o777 == 0o400
    assert bridge.fetch()["downloaded"] is False

    monkeypatch.undo()
    clean_preflight(monkeypatch, bridge)
    bridge.asset = Bridge.asset.__get__(bridge)
    monkeypatch.setattr(bridge_module, "MANUAL_DOWNLOAD_BYTES", len(payload) - 1)
    serve_release(runner, "9.0.0", payload)
    with pytest.raises(BridgeError) as error:
        bridge.update()
    assert error.value.code == "manual-download"
    assert "update --package" in str(error.value) and not bridge.paths.pin_file.exists()
    source.write_bytes(b"x" * len(payload))
    with pytest.raises(BridgeError) as error:
        bridge.update(package=source)
    assert error.value.code == "hash-mismatch" and not bridge.paths.pin_file.exists()
    source.write_bytes(payload)
    try:
        assert bridge.update(package=source)["update"] == "applied"
        assert bridge.package_state()["unpacked"] == "verified"
        assert runner.downloads == []
    finally:
        bridge.paths.pin_file.unlink(missing_ok=True)
        bridge_module.load_pin(bridge.paths.pin_root)


def test_preflight_checks_only_the_requested_surface(host, monkeypatch):
    bridge, _, _ = host
    clean_preflight(monkeypatch, bridge)
    monkeypatch.setattr(bridge, "executable", lambda name: "/usr/bin/codex" if name == "codex" else None)
    assert "codex-desktop" not in bridge.preflight("cli")["blocked"]
    assert "codex-desktop" in bridge.preflight("desktop")["blocked"]
    assert bridge.plan("cli")["defaultMode"] == "full"
    with pytest.raises(BridgeError) as error:
        bridge.setup(target="desktop")
    assert error.value.code == "desktop-missing"


def test_fetch_reuses_download_only_after_hash_verification(host, monkeypatch):
    bridge, runner, home = host
    clean_preflight(monkeypatch, bridge)
    asset = pin_payload(bridge, PAYLOAD)
    monkeypatch.setattr(bridge_module, "MANUAL_DOWNLOAD_BYTES", len(PAYLOAD) - 1)
    downloads = home / "Downloads"
    downloads.mkdir()
    source = downloads / asset["name"]
    source.write_bytes(b"x" * len(PAYLOAD))
    with pytest.raises(BridgeError) as error:
        bridge.fetch()
    assert error.value.code == "hash-mismatch"
    assert not bridge.paths.package(asset).exists()

    source.write_bytes(PAYLOAD)
    assert bridge.fetch()["imported"]
    assert not bridge.fetch()["downloaded"]
    assert runner.downloads == []
    assert source.read_bytes() == PAYLOAD


def test_guided_setup_reports_full_pending_instead_of_falling_back(host, monkeypatch):
    bridge, runner, _ = ready_host(host, monkeypatch)
    runner.launchers = [{"pid": 99, "managed": True}]
    bridge.paths.descriptor.parent.mkdir(parents=True)
    bridge.paths.descriptor.write_text(json.dumps({"pid": 99}))
    bridge.package_state = lambda: {"state": "verified", "path": "x", "sha256": "x",
                                    "unpacked": "verified"}
    result = bridge.setup(login_wait=0, mode="full")
    assert result["webReady"] and result["ready"] is False
    assert result["blocker"]["code"] == "tools-not-ready"
    assert bridge.default_desktop_mode() == "tools"
    assert not runner.spawned
    result = bridge.setup(login_wait=0, mode="browser-only")
    assert result["ready"]
    assert bridge.default_desktop_mode() == "web"


def test_summary_reports_a_present_package_without_hashing_it(host, monkeypatch):
    bridge, _, _ = host
    asset = pin_payload(bridge, PAYLOAD)
    package = bridge.paths.package(asset)
    package.parent.mkdir(parents=True)
    package.write_bytes(PAYLOAD)

    def unexpected_hash(_):
        pytest.fail("summary must not hash the AppImage or extracted files")

    monkeypatch.setattr(bridge_module, "sha256_file", unexpected_hash)
    result = bridge.status(summary=True)
    assert result["package"]["state"] == "present-unchecked"
    assert result["integrityChecked"] is False


def test_full_probe_requires_consent_and_an_observed_read(host, monkeypatch):
    bridge, runner, _ = ready_host(host, monkeypatch, mode="full")
    tools_gate_met(bridge)
    state = bridge.load_state()
    state["tunnelId"] = "tunnel_" + "f" * 32
    bridge.save_state(state)
    assert bridge.default_desktop_mode() == "tools"
    with pytest.raises(BridgeError) as error:
        bridge.tools_test(False)
    assert error.value.code == "turn-consent-required"
    assert not (bridge.paths.root / "smoke").exists()

    observe = False
    original_run = runner.run

    def codex_run(args, **kwargs):
        if args[0] != "/usr/bin/codex":
            return original_run(args, **kwargs)
        scratch = Path(args[args.index("-C") + 1])
        probe = scratch / "phasezero-probe.txt"
        nonce = probe.read_text().strip()
        assert nonce not in args[-1]
        assert "--json" in args and args[args.index("--ask-for-approval") + 1] == "on-request"
        Path(args[args.index("-o") + 1]).write_text(nonce)
        event = {"type": "item.completed", "item": {"type": "command_execution", "exit_code": 0,
                 "command": f"cat {probe.name}", "aggregated_output": nonce}}
        return 0, json.dumps(event) if observe else "", ""

    monkeypatch.setattr(runner, "run", codex_run)
    assert bridge.tools_test(True)["ok"] is False
    observe = True
    assert bridge.tools_test(True)["ok"] is True
    assert bridge.last_tool_test(bridge.load_state())["toolObserved"] is True
    assert not list((bridge.paths.root / "smoke").glob("tool-test-*"))


def prepare_stale_runtime(bridge, monkeypatch):
    """Small verified bundle and an inactive, coherent upstream v10 integration."""
    old = bridge.paths.core_home / "versions/6.0.0-linux-x64"
    command = [str(old / "runtime/bun"), str(old / "app/cli.js")]
    rendered = " ".join("'" + x.replace("'", "'\"'\"'") + "'" for x in
                        [*command, "--home", str(bridge.paths.core_home.resolve()), "hook", "interrupt"])
    payload = {"event_name": "interrupt", "hooks": [
        {"async": False, "command": rendered, "timeout": 3, "type": "command"}]}
    digest = "sha256:" + bridge_module.sha256_bytes(json.dumps(
        payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode())
    hook = {"command": rendered, "groupIndex": 0,
            "stateKey": str(bridge.paths.codex_config.resolve()) + ":interrupt:0:0",
            "trustedHash": digest,
            "fragment": f"command = {json.dumps(rendered, ensure_ascii=False)}\ntrusted_hash = {json.dumps(digest)}\n"}
    journal = {"version": 10, "active": False, "configPath": str(bridge.paths.codex_config.resolve()),
               "interruptHook": hook, "previous": {"model_provider": {"present": False}},
               "installed": {"openai_base_url": "http://127.0.0.1:17841"}}
    config = {"mode": "full", "runtimeCommand": command, "releaseVersion": "6.0.0",
              "autoApproveToolCalls": False, "subagentProtocol": "compatibility-v1",
              "customSetting": {"preserve": True}}
    for path, value in zip(bridge._integration_files(), (config, journal, journal)):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value))
    bridge.paths.codex_home.mkdir(parents=True, exist_ok=True)
    bridge.paths.codex_config.write_text(OWNED_CONFIG + '\n[desktop]\nfontSize = 16\n')
    files = []
    target = bridge.paths.core_home / "versions" / f"{PINNED}-linux-x64"
    for relative in ("runtime/bun", "app/cli.js", "bin/codex-chatgpt-web"):
        path = target / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(relative.encode())
        files.append({"path": relative, "size": path.stat().st_size,
                      "sha256": bridge_module.sha256_file(path)})
    bundle = bridge.paths.app / "resources/runtime"
    bundle.mkdir(parents=True, exist_ok=True)
    (bundle / "manifest.json").write_text(json.dumps(
        {"schemaVersion": 2, "appVersion": PINNED, "platform": "linux", "arch": "x64", "files": files}))
    monkeypatch.setattr(bridge, "package_state", lambda: {"state": "verified", "unpacked": "verified"})
    return target


def test_runtime_migration_preserves_full_mode_user_config_and_baseline(host, monkeypatch):
    bridge, _, _ = host
    prepare_stale_runtime(bridge, monkeypatch)
    before = bridge.paths.codex_config.read_bytes()
    old = bridge.upstream_config()
    assert bridge.runtime_migration_needed()
    assert bridge.migrate_runtime() == {"runtime": "migrated", "from": "6.0.0", "to": PINNED}
    assert bridge.paths.codex_config.read_bytes() == before
    current = bridge.upstream_config()
    for key in old.keys() - {"runtimeCommand", "releaseVersion"}:
        assert current[key] == old[key]
    primary, recovery = bridge._integration_files()[1:]
    assert primary.read_bytes() == recovery.read_bytes()
    hook = json.loads(primary.read_text())["interruptHook"]
    assert "6.0.0" not in hook["command"] and PINNED in hook["command"]
    assert hook["trustedHash"] in hook["fragment"]
    assert bridge.migrate_runtime() == {"runtime": "current"}


def test_runtime_migration_prepares_missing_runtime_from_verified_bundle(host, monkeypatch):
    bridge, _, _ = host
    target = prepare_stale_runtime(bridge, monkeypatch)
    bundle = bridge.paths.app / "resources/runtime"
    for relative in ("runtime/bun", "app/cli.js", "bin/codex-chatgpt-web"):
        source = bundle / relative
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_bytes((target / relative).read_bytes())
    bridge_module.shutil.rmtree(target)
    assert bridge.migrate_runtime()["runtime"] == "migrated"
    assert (target / "runtime/bun").read_bytes() == b"runtime/bun"
    assert not list(target.parent.glob(".prepare-runtime-*"))


def test_launch_migrates_before_new_launcher_can_upgrade_the_same_journals(host, monkeypatch):
    bridge, runner, _ = host
    target = prepare_stale_runtime(bridge, monkeypatch)
    clean_preflight(monkeypatch, bridge)
    tools_gate_met(bridge)
    config = bridge.paths.core_home / "config.json"
    runtime_key = bridge.paths.core_home / "secrets/tunnel-runtime-automatic.key"
    config.write_text(json.dumps({**bridge.upstream_config(),
                                  "tunnel": {"runtimeKeyFile": str(runtime_key)}}))
    (bridge.paths.app / bridge_module.LAUNCHER_BINARY).parent.mkdir(parents=True, exist_ok=True)
    (bridge.paths.app / bridge_module.LAUNCHER_BINARY).write_text("fixture")
    bridge.seed_codex_home()
    state = bridge.load_state()
    bridge.snapshot_baseline(state)
    bridge.save_state(state)
    runner.upstream["route status"] = (0, json.dumps({"installed": True, "active": False}), "")
    original_run = runner.run
    def run(args, **kwargs):
        if args[0] == "systemd-run" and "--wait" not in args:
            assert bridge.upstream_config()["releaseVersion"] == PINNED
            assert not bridge.runtime_migration_needed()
            assert not runtime_key.exists()
            assert (bridge.paths.runtime / "secrets" / runtime_key.name).read_text() == "sk-test-runtime-key-material"
            runner.unit_active = True
        return original_run(args, **kwargs)
    monkeypatch.setattr(runner, "run", run)
    assert bridge.launch()["launcher"] == "started"
    assert bridge.load_state()["updatePending"]["to"] == PINNED


@pytest.mark.parametrize("conflict", ["divergent", "foreign-hook", "active", "tampered", "outside-manifest"])
def test_runtime_migration_refuses_unknown_or_tampered_integration(host, monkeypatch, conflict):
    bridge, _, _ = host
    target = prepare_stale_runtime(bridge, monkeypatch)
    primary, recovery = bridge._integration_files()[1:]
    journal = json.loads(primary.read_text())
    if conflict == "divergent":
        journal["previous"] = {"different": True}
        primary.write_text(json.dumps(journal))
    elif conflict in {"foreign-hook", "active"}:
        if conflict == "foreign-hook":
            journal["interruptHook"]["command"] = "unrelated-tool"
        else:
            journal["active"] = True
        primary.write_text(json.dumps(journal))
        recovery.write_bytes(primary.read_bytes())
    elif conflict == "tampered":
        (target / "app/cli.js").write_text("unexpected")
    else:
        manifest = bridge.paths.app / "resources/runtime/manifest.json"
        data = json.loads(manifest.read_text())
        data["files"][0]["path"] = "../runtime/bun"
        manifest.write_text(json.dumps(data))
    before = [p.read_bytes() for p in bridge._integration_files()]
    with pytest.raises(BridgeError):
        bridge.migrate_runtime()
    assert [p.read_bytes() for p in bridge._integration_files()] == before


def test_runtime_migration_rolls_back_both_journals_after_write_failure(host, monkeypatch):
    bridge, _, _ = host
    prepare_stale_runtime(bridge, monkeypatch)
    files = bridge._integration_files()
    before = [p.read_bytes() for p in files]
    real_write = bridge_module.atomic_write
    failed = False
    def fail_once(path, data):
        nonlocal failed
        if path == files[2] and not failed:
            failed = True
            raise OSError("disk write interrupted")
        real_write(path, data)
    monkeypatch.setattr(bridge_module, "atomic_write", fail_once)
    with pytest.raises(BridgeError, match="integração anterior restaurada"):
        bridge.migrate_runtime()
    assert [p.read_bytes() for p in files] == before
    receipt = json.loads((bridge.paths.journal / "runtime-migration.json").read_text())
    assert receipt["status"] == "rolled-back"
    assert bridge.migrate_runtime()["runtime"] == "migrated"


def test_runtime_migration_recovers_interrupted_transaction_without_guessing(host, monkeypatch):
    bridge, _, _ = host
    prepare_stale_runtime(bridge, monkeypatch)
    files = bridge._integration_files()
    before = [p.read_bytes() for p in files]
    bridge.migrate_runtime()
    receipt = bridge.paths.journal / "runtime-migration.json"
    record = json.loads(receipt.read_text())
    record["status"] = "pending"  # simulated crash before the commit marker
    receipt.write_text(json.dumps(record))
    files[0].write_bytes(before[0])  # interrupted at an arbitrary file boundary
    assert bridge.recover_runtime_migration()
    assert [p.read_bytes() for p in files] == before


def test_update_resumes_stale_runtime_without_network_or_downloading(host, monkeypatch):
    bridge, _, _ = host
    prepare_stale_runtime(bridge, monkeypatch)
    monkeypatch.setattr(bridge, "latest_release", lambda: pytest.fail("retry must use the cached release"))
    def setup(*args, **kwargs):
        bridge.migrate_runtime()
        return {"ready": True}
    monkeypatch.setattr(bridge, "setup", setup)
    result = bridge.update()
    assert result["update"] == "recovered" and result["setup"]["ready"]
    assert not bridge.runtime_migration_needed()


def test_update_records_setup_failure_and_retry_finishes_same_release(host, monkeypatch):
    bridge, runner, _ = host
    clean_preflight(monkeypatch, bridge)
    serve_release(runner, "9.0.0", elf_payload())
    runner.download_bytes = elf_payload()
    runner.unit_active = True
    monkeypatch.setattr(bridge, "disable", lambda: setattr(runner, "unit_active", False))
    def failure(*args, **kwargs):
        raise BridgeError("temporary startup failure", "launcher-timeout")
    monkeypatch.setattr(bridge, "setup", failure)
    try:
        with pytest.raises(BridgeError, match="clique Atualizar novamente|Clique Atualizar novamente"):
            bridge.update()
        assert bridge.load_state()["updatePending"]["to"] == "9.0.0"
        downloads = len(runner.downloads)
        monkeypatch.setattr(bridge, "latest_release", lambda: pytest.fail("no network on retry"))
        monkeypatch.setattr(bridge, "setup", lambda *a, **k: {"ready": True})
        assert bridge.update()["update"] == "recovered"
        assert "updatePending" not in bridge.load_state()
        assert len(runner.downloads) == downloads
    finally:
        bridge.paths.pin_file.unlink(missing_ok=True)
        bridge_module.load_pin(bridge.paths.pin_root)


@pytest.mark.parametrize("case", ["reused", "same-process", "unknown-identity", "other-profile", "changing-pid", "locked"])
def test_tunnel_pid_recovery_preserves_other_aliases_and_never_signals(host, monkeypatch, case):
    bridge, runner, home = host
    configure(bridge, runner, route_active=False)
    binary = bridge.paths.core_home / "bin/tunnel-client"
    binary.parent.mkdir(parents=True)
    binary.write_text("fixture")
    profile_dir = bridge.paths.core_home / "tunnel/profiles"
    profile = profile_dir / "codex-chatgpt-web.yaml"
    config = bridge.upstream_config()
    config.update(mode="full", tunnel={"binaryPath": str(binary), "profileDir": str(profile_dir),
                                      "profileName": "codex-chatgpt-web", "alias": "codex-chatgpt-web"})
    bridge._integration_files()[0].write_text(json.dumps(config))
    root = home / "native-tunnel-state"
    (root / "locks").mkdir(parents=True)
    lock = root / "locks/state.lock"
    lock.touch()
    record = {"alias": "codex-chatgpt-web", "mode": "process", "pid": 1234,
              "pid_start_time": "111", "pid_executable": str(binary),
              "config_path": str(profile), "profile_path": str(profile),
              "tunnel_id": "fixture-tunnel", "custom": "preserve"}
    if case == "unknown-identity":
        record.pop("pid_start_time")
    if case == "other-profile":
        record["profile_path"] = "/another/profile.yaml"
    entries = {"codex-chatgpt-web": record, "unrelated": {"pid": 1234, "mode": "process", "owner": "other"}}
    registry = root / "processes.yaml"
    registry.write_text(json.dumps(entries))
    before = registry.read_bytes()
    original_run = runner.run
    def run(args, **kwargs):
        if args[0] == str(binary):
            return 0, json.dumps({"state_root": str(root)}), ""
        return original_run(args, **kwargs)
    monkeypatch.setattr(runner, "run", run)
    ticks = iter(["222", "333"] if case == "changing-pid" else ["111", "111"] if case == "same-process" else ["222", "222"])
    monkeypatch.setattr(runner, "process_start_ticks", lambda _: next(ticks), raising=False)
    import fcntl
    with lock.open("r+b") as stream:
        if case == "locked":
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert bridge.repair_stale_tunnel_pid() is (case == "reused")
    assert runner.terminated == []
    after = json.loads(registry.read_text())
    assert after["unrelated"] == entries["unrelated"]
    if case == "reused":
        assert after["codex-chatgpt-web"]["mode"] == "stopped"
        assert after["codex-chatgpt-web"]["pid"] == 0
        assert after["codex-chatgpt-web"]["custom"] == "preserve"
        assert next(bridge.paths.journal.glob("tunnel-processes-*.json")).read_bytes() == before
    else:
        assert registry.read_bytes() == before


def test_setup_never_reports_ready_when_route_stayed_inactive(host):
    bridge, runner, _ = host
    configure(bridge, runner, route_active=False)
    runner.unit_active = runner.port_busy = True
    runner.launchers = [{"pid": 99, "managed": True}]
    bridge.paths.descriptor.parent.mkdir(parents=True)
    bridge.paths.descriptor.write_text(json.dumps({"pid": 99}))
    write_profile(bridge.paths.launcher_data, signed_in=True, auto_start=False)
    bridge.package_state = lambda: {"state": "verified", "path": "fixture",
                                    "sha256": "fixture", "unpacked": "verified"}
    state = bridge.load_state()
    state["updatePending"] = {"to": PINNED}
    bridge.save_state(state)
    with pytest.raises(BridgeError) as error:
        bridge.setup(login_wait=0)
    assert error.value.code == "route-inactive"
    assert bridge.load_state()["updatePending"]["to"] == PINNED


def test_fresh_conversation_workaround_only_applies_to_unset_automatic_6_1_17(host):
    bridge, runner, _ = host
    configure(bridge, runner, route_active=True)
    config = bridge.paths.core_home / "config.json"
    config.write_text(json.dumps({"mode": "full", "releaseVersion": "6.1.17"}))
    original = config.read_bytes()

    assert bridge.ensure_fresh_conversation_per_turn() is True
    assert json.loads(config.read_text())["experimentalFreshConversationPerTurn"] is True
    backups = list(bridge.paths.journal.glob("core-config-pre-fresh-*.json"))
    assert [item.read_bytes() for item in backups] == [original]
    assert bridge.ensure_fresh_conversation_per_turn() is False

    for settings in (
        {"releaseVersion": "6.1.14"},
        {"releaseVersion": "6.2.0"},
        {"releaseVersion": "6.1.17", "browserInteractionMode": "manual"},
        {"releaseVersion": "6.1.17", "experimentalFreshConversationPerTurn": False},
        {"releaseVersion": "6.1.17", "browserInteractionMode": "manual",
         "experimentalFreshConversationPerTurn": False},
    ):
        config.write_text(json.dumps({"mode": "full", **settings}))
        before = config.read_bytes()
        assert not bridge.ensure_fresh_conversation_per_turn()
        assert config.read_bytes() == before
    config.write_text(json.dumps({"mode": "full", "browserInteractionMode": "manual",
                                  "experimentalFreshConversationPerTurn": True}))
    before = config.read_bytes()
    with pytest.raises(BridgeError) as error:
        bridge.ensure_fresh_conversation_per_turn()
    assert error.value.code == "fresh-conversation-conflict"
    assert config.read_bytes() == before


def test_composer_compat_unit_is_bound_to_the_launcher(host):
    bridge, runner, _ = host
    runner.unit_active = False
    assert bridge.ensure_dom_compat() == "inactive"
    assert not [call for call in runner.calls if call[0] == "systemd-run"]

    original = runner.run
    def run(args, **kwargs):
        if args[:3] == ["systemctl", "--user", "is-active"]:
            runner.calls.append(list(args))
            launcher = args[3] == bridge.paths.unit_name
            return (0, "active\n", "") if launcher else (3, "inactive\n", "")
        return original(args, **kwargs)
    runner.run = run
    assert bridge.ensure_dom_compat() == "started"
    call = next(call for call in runner.calls if call[0] == "systemd-run")
    assert f"--unit={bridge.paths.compat_unit_name}" in call
    assert f"BindsTo={bridge.paths.unit_name}" in call
    assert call[-3:-1] == ["dom-compat", "--devtools-file"]
    assert call[-1] == str(bridge.paths.launcher_data / "DevToolsActivePort")


def test_composer_compat_pass_targets_only_chatgpt_pages(tmp_path, monkeypatch):
    devtools = tmp_path / "DevToolsActivePort"
    devtools.write_text("9222\n/devtools/browser/x\n")
    pages = [{"type": "page", "url": "https://chatgpt.com/", "webSocketDebuggerUrl": "ws://127.0.0.1:9222/a"},
             {"type": "page", "url": "file:///app/index.html", "webSocketDebuggerUrl": "ws://127.0.0.1:9222/b"},
             {"type": "iframe", "url": "https://chatgpt.com/x", "webSocketDebuggerUrl": "ws://127.0.0.1:9222/c"},
             {"type": "page", "url": "https://chatgpt.com/c/1", "webSocketDebuggerUrl": "ws://127.0.0.1:9222/d"}]

    class Response:
        def __enter__(self): return self
        def __exit__(self, *exc): return False
        def read(self): return json.dumps(pages).encode()
    monkeypatch.setattr(bridge_module.urllib.request, "urlopen", lambda url, timeout: Response())
    seen = []
    def evaluate(target, script, timeout):
        seen.append(target)
        if target.endswith("/d"):
            raise ValueError("DevTools fechou a conexão")
        assert "data-chatgpt-composer" in script
        return 1
    monkeypatch.setattr(bridge_module, "cdp_evaluate", evaluate)

    assert bridge_module.dom_compat_pass(devtools) == 1
    assert seen == ["ws://127.0.0.1:9222/a", "ws://127.0.0.1:9222/d"]


def test_open_profile_waits_for_full_without_reconfiguring_or_racing(host, monkeypatch):
    bridge, runner, _ = ready_host(host, monkeypatch, mode="full")
    tools_gate_met(bridge)
    with bridge.opening_profile(), pytest.raises(BridgeError) as error:
        bridge.open_profile("web")
    assert error.value.code == "opening"
    attempts = []
    def connect():
        attempts.append(True)
        if len(attempts) < 3:
            raise BridgeError("aguarde", "tunnel-unavailable")
    monkeypatch.setattr(bridge, "require_full_connection", connect)
    monkeypatch.setattr(bridge, "tools_enable", lambda **kw: pytest.fail("reset"))
    assert bridge.open_profile("web")["mode"] == "tools"
    assert len(runner.spawned) == 1 and not bridge._opening_desktop


def test_refresh_uses_current_tunnel_and_preserves_chat_choice(host, monkeypatch):
    bridge, runner, home = ready_host(host, monkeypatch, mode="full")
    tools_gate_met(bridge)
    bridge.paths.runtime = home / "run" / "pz-chatgpt-web"
    tunnel = "tunnel_" + "a" * 32
    config = bridge.paths.core_home / "config.json"
    config.write_text(json.dumps({**bridge.upstream_config(), "tunnel": {"tunnelId": tunnel},
                                  "useTemporaryChats": False}))
    monkeypatch.setattr(bridge, "session_present", lambda profile: True)
    seen = []
    monkeypatch.setattr(bridge, "_reconfigure_upstream", lambda args: seen.append(args) or (0, "", ""))
    assert bridge.refresh_models()["changed"]
    assert seen[0][:3] == ["--full", "--tunnel-id", tunnel]
    assert "--refresh-account-capabilities" in seen[0] and "--ordinary-chats" in seen[0]
    monkeypatch.setattr(runner, "codex_processes", lambda home: [123])
    with pytest.raises(BridgeError) as error:
        bridge.refresh_models()
    assert error.value.code == "codex-running" and len(seen) == 1


def test_profile_never_silently_inherits_unrestricted_access(host, monkeypatch):
    bridge, runner, _ = ready_host(host, monkeypatch)
    live = bridge.paths.live_codex_home
    live.mkdir(exist_ok=True)
    (live / "config.toml").write_text('sandbox_mode = "danger-full-access"\napproval_policy = "never"\n')
    assert bridge.apply_sandbox()["sandbox"] == "read-only"
    assert bridge.sandbox_profile()["approval"] == "on-request"
    project = bridge.sandbox_set("workspace")
    assert project["effectiveSandbox"] == "workspace-write"
    assert project["effectiveApproval"] == "on-request"
    assert project["workspaceWrite"] == {"network_access": False, "writable_roots": [],
                                         "exclude_tmpdir_env_var": True, "exclude_slash_tmp": True}
    assert bridge.route_verify()["ok"]
    assert bridge.sandbox_set("isolated")["effectiveSandbox"] == "read-only"
    assert bridge.route_verify()["ok"]


def test_early_desktop_crash_is_not_a_success(monkeypatch):
    class Failed:
        def wait(self, timeout):
            return -5
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kwargs: Failed())
    with pytest.raises(BridgeError) as error:
        Runner().spawn(["chatgpt"], {})
    assert error.value.code == "desktop-start-failed"


def test_web_tray_mount_is_icon_only_and_never_receives_tokens(tmp_path, monkeypatch):
    installed = tmp_path / "official.png"
    installed.write_bytes(b"original")
    monkeypatch.setattr(bridge_module, "OFFICIAL_TRAY_ICON", installed)
    runner = Runner()
    env = {"CODEX_ELECTRON_USER_DATA_PATH": str(tmp_path / "electron"),
           "CODEX_HOME": str(tmp_path / "web"), "OPENAI_API_KEY": "must-not-forward"}
    command = [str(bridge_module.OFFICIAL_DESKTOP), "--class=phasezero-codex-web"]
    png = b"\x89PNG\r\n\x1a\nfixture"
    calls = []
    def run(args, **kwargs):
        calls.append(args)
        if "is-active" in args:
            return 3, "", ""
        return 0, "4321", ""
    monkeypatch.setattr(runner, "run", run)
    monkeypatch.setattr(bridge_module.time, "sleep", lambda _: None)
    monkeypatch.setattr(subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess(a, 0, png))
    assert runner._web_tray_desktop(command, env) == 4321
    unit = calls[1]
    assert unit[-2:] == command and "--setenv=CODEX_HOME" in unit
    assert not any("OPENAI" in flag or "must-not-forward" in flag for flag in unit)
    assert [a for a in unit if "Bind" in a] == [
        f"--property=BindReadOnlyPaths={tmp_path / 'tray-web.png'}:{installed}"]
    assert installed.read_bytes() == b"original"
    assert (tmp_path / "tray-web.png").read_bytes() == png


def test_web_tray_falls_back_for_other_desktops_and_missing_renderer(tmp_path, monkeypatch):
    installed = tmp_path / "official.png"
    installed.write_bytes(b"original")
    monkeypatch.setattr(bridge_module, "OFFICIAL_TRAY_ICON", installed)
    runner = Runner()
    monkeypatch.setattr(runner, "run", lambda *a, **kw: (3, "", ""))
    def missing(*a, **kw):
        raise FileNotFoundError
    monkeypatch.setattr(subprocess, "run", missing)
    env = {"CODEX_ELECTRON_USER_DATA_PATH": str(tmp_path / "electron")}
    assert runner._web_tray_desktop(["/usr/bin/codex-desktop"], env) is None
    assert runner._web_tray_desktop([str(bridge_module.OFFICIAL_DESKTOP)], env) is None
    assert installed.read_bytes() == b"original" and not (tmp_path / "tray-web.png").exists()


def test_restricted_session_still_launches_web_desktop(tmp_path, monkeypatch):
    installed = tmp_path / "official.png"
    installed.write_bytes(b"original")
    monkeypatch.setattr(bridge_module, "OFFICIAL_TRAY_ICON", installed)
    runner = Runner()
    command = [str(bridge_module.OFFICIAL_DESKTOP), "--class=phasezero-codex-web"]
    env = {"CODEX_ELECTRON_USER_DATA_PATH": str(tmp_path / "electron")}

    def denied(*args, **kwargs):
        raise PermissionError

    class Desktop:
        pid = 4321

        def __init__(self, args, **kwargs):
            assert args == command and kwargs["env"] == env

        def wait(self, timeout):
            raise subprocess.TimeoutExpired(command, timeout)

    monkeypatch.setattr(runner, "run", denied)
    monkeypatch.setattr(subprocess, "Popen", Desktop)
    assert runner.spawn(command, env) == 4321
