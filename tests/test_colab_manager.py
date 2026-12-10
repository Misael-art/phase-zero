from __future__ import annotations

import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux Colab integration")

ROOT = Path(__file__).resolve().parents[1]
PZ = [str(ROOT / "linux/pz"), "ai", "colab"]
AUTH_URL = "https://accounts.google.com/o/oauth2/auth?state=fixture-only"

CLI = r'''#!/usr/bin/env python3
import json
import os
from pathlib import Path
import shutil
import sys
import time

state = Path(os.environ["COLAB_TEST_STATE"])
program, command, *args = sys.argv
program = Path(program).name
with (state / "events").open("a") as stream:
    stream.write(json.dumps([program, command, *args]) + "\n")

if program != "colab":
    sys.exit(1 if program == "systemd-run" and os.environ.get("COLAB_TEST_CASE") == "no-timer" else 0)

name = args[args.index("-s") + 1] if "-s" in args else ""
active = state / "active"
mode = os.environ.get("COLAB_TEST_CASE")
if command == "usage":
    if not (state / "authorized").exists():
        print("  https://accounts.google.com/o/oauth2/auth?state=fixture-only", flush=True)
        print("Enter the authorization code: ", end="", flush=True)
        if sys.stdin.readline().strip() != "one-time-oauth-fixture":
            sys.exit(1)
        (state / "authorized").touch()
    print("\nCurrent balance: 50.00 compute units\nUsage rate: 1.20/hr\nActive assignments: 1")
elif command == "new":
    assert os.environ["COLAB_CLI_ASSIGN_RETRIES"] == "0"
    if mode == "503":
        print("[colab] Backend returned HTTP 503 while allocating G4.")
        sys.exit(1)
    active.write_text(name)
    print("[colab] Session READY.")
elif command == "sessions":
    if active.exists():
        print(f"[{active.read_text()}] endpoint-private | Hardware: G4 | Shape: Standard | Variant: GPU")
    else:
        print("[colab] No active sessions found on server.")
elif command == "status":
    assert active.read_text() == name
    status = "BUSY (repl)" if mode == "busy" else "IDLE"
    print(f"[{name}] endpoint-private | Hardware: G4 | Shape: Standard | Variant: GPU | Status: {status}")
elif command == "repl":
    assert active.read_text() == name
    assert sys.stdin.isatty()
    print("Console fixture")
elif command == "exec":
    assert active.read_text() == name
    if mode == "long-run":
        (state / "executing").touch()
        time.sleep(25)
    if "-f" in args:
        print(Path(args[args.index("-f") + 1]).read_text())
    else:
        body = sys.stdin.read()
        if "remote_model_task(" in body:
            compile(body, "<fixture>", "exec")
            job = state / (state / "model-job").read_text()
            request = json.loads(job.read_text())
            if request["prompt"] == "Quanto é 2 + 2? Responda com uma frase curta em português.":
                assert request["files"] == []
                response = "2 + 2 é igual a 4."
            else:
                assert request["prompt"] == "Revise este código."
                assert request["files"] == [{"name": "note.txt", "text": "material do usuário"}]
                response = "Patch de teste"
            answer = {"answer": response, "gpu": "Tesla T4", "model": "Modelo de teste"}
            job.write_text(json.dumps(answer))
        else:
            assert body.startswith("%%bash\n"), body
            print("GPU fixture" if "nvidia-smi" in body else "Bash fixture")
    sys.exit(7 if mode == "script-error" else 0)
elif command == "upload":
    leaf = args[-1]
    assert "/" not in leaf and active.read_text() == name
    shutil.copyfile(args[-2], state / leaf)
    (state / "model-job").write_text(leaf)
elif command == "download":
    shutil.copyfile(state / args[-2], args[-1])
elif command == "rm":
    (state / args[-1]).unlink(missing_ok=True)
elif command == "stop":
    if mode == "stop-error":
        sys.exit(1)
    if not active.exists() or active.read_text() != name:
        print(f"[colab] Session '{name}' not found.")
        sys.exit(1)
    active.unlink()
    for job in state.glob("pz-model-*.json"):
        job.unlink()
    print("[colab] Session terminated.")
'''


@pytest.fixture
def provider(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    monkeypatch.setenv("COLAB_TEST_STATE", str(tmp_path))
    monkeypatch.setenv("PATH", f"{tmp_path}:{os.environ['PATH']}")
    fake = tmp_path / "colab"
    fake.write_text(CLI)
    fake.chmod(0o700)
    for binary in ("systemd-run", "systemctl"):
        (tmp_path / binary).symlink_to(fake)
    (tmp_path / "Área de trabalho").mkdir()
    (tmp_path / "config").mkdir()
    (tmp_path / "config/user-dirs.dirs").write_text('XDG_DESKTOP_DIR="$HOME/Área de trabalho"\n')
    (tmp_path / "authorized").touch()
    return tmp_path


def dispatch(*command, expected=0):
    result = subprocess.run([*PZ, *command], capture_output=True, text=True, timeout=10)
    assert result.returncode == expected, result.stdout + result.stderr
    return json.loads(result.stdout)


def events(provider):
    return [json.loads(line) for line in (provider / "events").read_text().splitlines()]


def create(gpu="G4"):
    return dispatch("start", "--gpu", gpu, "--minutes", "5", "--allow-usage")["name"]


def wait_for(predicate, app=None):
    end = time.monotonic() + 7
    while not predicate():
        if time.monotonic() >= end:
            pytest.fail("Expected state did not arrive")
        if app:
            app.processEvents()
        time.sleep(0.025)


def test_oauth_accepts_official_paths_only():
    from linux.ai.colab_manager import oauth_url

    assert oauth_url(f"  {AUTH_URL}\n") == AUTH_URL
    v2_url = AUTH_URL.replace("/oauth2/auth", "/oauth2/v2/auth")
    assert oauth_url(v2_url) == v2_url
    assert oauth_url(AUTH_URL.replace("accounts.google.com", "accounts.google.com.invalid")) is None
    assert oauth_url(AUTH_URL.replace("/oauth2/auth", "/unexpected")) is None


def test_shortcut_requires_verified_account_and_preserves_an_existing_file(provider):
    shortcut = provider / "Área de trabalho/Google Colab.desktop"
    (provider / "authorized").unlink()
    assert dispatch("shortcut", expected=1)["code"] == "login"
    assert not shortcut.exists()
    login = subprocess.run([*PZ, "login"], input="one-time-oauth-fixture\n", text=True,
                           capture_output=True, timeout=10)
    assert login.returncode == 0, login.stderr
    assert shortcut.is_file()
    assert dispatch("shortcut")["shortcut"] == str(shortcut)
    original = shortcut.stat()
    assert os.access(shortcut, os.X_OK)
    assert f'Exec=bash "{ROOT}/linux/pz" ui native --colab' in shortcut.read_text()
    assert dispatch("usage", "--create-shortcut")["shortcut"] == str(shortcut)
    assert shortcut.stat().st_ino == original.st_ino
    shortcut.write_text("Atalho do usuário")
    result = dispatch("usage", "--create-shortcut")
    assert result["balance"] == "50.00"
    assert "shortcutError" in result
    assert shortcut.read_text() == "Atalho do usuário"


def test_consent_and_timer_precede_allocation(provider, monkeypatch):
    assert dispatch("start", expected=1)["error"]
    monkeypatch.setenv("COLAB_TEST_CASE", "no-timer")
    assert "Nenhuma VM" in dispatch("start", "--allow-usage", expected=1)["error"]
    assert not any(row[:2] == ["colab", "new"] for row in events(provider))
    assert dispatch("sessions")["leases"] == []


def test_installs_official_package_and_reuses_existing_cli(provider):
    (provider / "colab").rename(provider / "colab-fixture")
    uv = provider / "uv"
    uv.write_text(
        '#!/bin/bash\n'
        '[[ "$*" == "--no-config tool install --default-index https://pypi.org/simple '
        'google-colab-cli==0.8.1" ]] || exit 1\n'
        '[[ ! -e "$COLAB_TEST_STATE/colab" ]] || exit 1\n'
        'ln -s colab-fixture "$COLAB_TEST_STATE/colab"\n'
    )
    uv.chmod(0o700)
    assert dispatch("install")["installed"]
    assert dispatch("install")["installed"]


def test_session_probe_and_stop_on_script_error(provider, monkeypatch):
    name = create()
    timeline = events(provider)
    assert timeline[-2][0] == "systemd-run"
    assert "--on-active=5min" in timeline[-2]
    assert timeline[-1] == ["colab", "new", "-s", name, "--gpu", "G4"]
    sessions = dispatch("sessions")
    assert sessions["remote"] == [{"name": name, "hardware": "G4", "shape": "Standard"}]
    assert sessions["leases"][0]["state"] == "ready"
    assert dispatch("session", name)["status"] == "IDLE"
    assert "GPU fixture" in dispatch("probe", name)["output"]

    script = provider / "test workload.sh"
    script.write_text("printf safe")
    monkeypatch.setenv("COLAB_TEST_CASE", "script-error")
    result = dispatch("exec", name, "--file", str(script), "--stop-after", expected=1)
    assert result["exit"] == 7
    assert result["stopped"]
    assert "Bash fixture" in result["output"]
    assert dispatch("sessions")["remote"] == []
    assert dispatch("stop", name)["stopped"]


def test_console_uses_selected_session_in_a_terminal(provider, monkeypatch):
    name = create("CPU")
    assert "interativo" in dispatch("console", name, expected=1)["error"]
    master, slave = os.openpty()
    try:
        result = subprocess.run([*PZ, "console", name], stdin=slave, capture_output=True, text=True, timeout=10)
        assert result.returncode == 0, result.stdout + result.stderr
        assert "Console fixture" in result.stdout
    finally:
        os.close(slave)
        os.close(master)
    assert [row for row in events(provider) if row[:2] == ["colab", "repl"]] == [["colab", "repl", "-s", name]]
    monkeypatch.setenv("COLAB_TEST_CASE", "busy")
    assert dispatch("session", name)["status"] == "BUSY"


def test_ambiguous_allocation_retains_discoverable_recovery(provider, monkeypatch):
    monkeypatch.setenv("COLAB_TEST_CASE", "503")
    error = dispatch("start", "--gpu", "G4", "--allow-usage", expected=1)
    assert error["code"] == "allocation-unavailable"
    assert "termos" in error["error"] and "capacidade" in error["error"]
    record, = dispatch("sessions")["leases"]
    assert record["state"] == "uncertain"
    assert dispatch("stop", record["name"], expected=1)["code"] == "verify-remote"
    assert dispatch("acknowledge", record["name"])["acknowledged"]


def test_model_uses_a_confirmed_session_and_checks_gpu(provider, monkeypatch):
    from linux.ai import colab_models

    attachment = provider / "note.txt"
    attachment.write_text("material do usuário")
    args = ["model", "--gpu", "T4", "--file", str(attachment)]

    def run(*options, code=0):
        result = subprocess.run([*PZ, *args, *options], input="Revise este código.",
                                capture_output=True, text=True, timeout=15)
        assert result.returncode == code, result.stdout + result.stderr
        return json.loads(result.stdout)

    assert "Compute Units" in run(code=1)["error"]
    result = run("--allow-usage")
    assert result["answer"] == "Patch de teste" and result["stopped"]
    assert not (provider / "active").exists()
    assert not any(provider.glob("pz-model-*.json"))
    name = create("T4")
    monkeypatch.setenv("COLAB_TEST_CASE", "busy")
    assert "ocupada" in run("--session", name, "--allow-usage", code=1)["error"]
    monkeypatch.delenv("COLAB_TEST_CASE")
    result = run("--session", name, "--allow-usage")
    assert result["answer"] == "Patch de teste" and not result.get("stopped")
    assert (provider / "active").read_text() == name
    assert not any(provider.glob("pz-model-*.json"))
    assert "material do usuário" not in (provider / "events").read_text()
    monkeypatch.setattr(colab_models.subprocess, "run",
                        lambda *args, **kwargs: subprocess.CompletedProcess([], 0, "0, Tesla T4, 15360\n"))
    assert colab_models.verify_gpu("T4") == ("0", "Tesla T4")
    with pytest.raises(colab_models.ModelError, match="difere do perfil G4"):
        colab_models.verify_gpu("G4")


def test_remote_model_replaces_request_with_response(tmp_path, monkeypatch):
    from linux.ai import colab_models

    leaf = "pz-model-fixture.json"
    request_file = tmp_path / leaf
    request_file.write_text(json.dumps({"prompt": "Resuma.", "files": []}))
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(colab_models, "model_response", lambda preset, request, deadline: {
        "answer": f"{preset}: {request['prompt']}", "gpu": "GPU de teste", "model": "Modelo de teste",
    })
    colab_models.remote_model_task("G4", leaf, time.time() + 60)
    assert json.loads(request_file.read_text())["answer"] == "G4: Resuma."


def test_cleanup_failure_keeps_session_recoverable(provider, monkeypatch):
    name = create()
    script = provider / "ok.py"
    script.write_text("print('fixture')")
    monkeypatch.setenv("COLAB_TEST_CASE", "stop-error")
    result = dispatch("exec", name, "--file", str(script), "--stop-after", expected=1)
    assert result["exit"] == 0
    assert not result["stopped"] and result["cleanupError"]
    assert dispatch("sessions")["leases"][0]["name"] == name
    monkeypatch.delenv("COLAB_TEST_CASE")
    assert dispatch("_reap", name)["stopped"]


def test_watchdog_and_interruption_release_owned_sessions(provider, monkeypatch):
    name = create("CPU")
    assert not any("--gpu" in row for row in events(provider) if row[:2] == ["colab", "new"])
    assert dispatch("_reap", name)["stopped"]
    name = create()
    script = provider / "long.py"
    script.write_text("print('fixture')")
    monkeypatch.setenv("COLAB_TEST_CASE", "long-run")
    with subprocess.Popen([*PZ, "exec", name, "--file", str(script)], stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True) as process:
        try:
            wait_for(lambda: (provider / "executing").exists())
            process.terminate()
            output, error = process.communicate(timeout=10)
            assert json.loads(output)["stopped"], output + error
            assert json.loads(output)["code"] == "interrupted"
        finally:
            if process.poll() is None:
                process.kill()
    assert dispatch("sessions")["leases"] == []


def test_usage_clock_counts_across_desktop_login_and_watchdog(provider):
    from linux.ai import colab_manager

    name = create("T4")
    lease = colab_manager.read_lease(name)
    now = int(time.time())
    lease["startedAt"] = now - 120
    colab_manager.write_lease(lease)
    since = now - 40
    assert colab_manager.usage_clock(since, now) == {
        "total": 120, "sinceLogin": 40,
        "running": [{"gpu": "T4", "elapsed": 120, "expired": False}],
    }
    assert dispatch("_reap", name)["stopped"]
    report = colab_manager.usage_clock(since, now + 30)
    assert not report["running"] and 120 <= report["total"] <= int(time.time()) - lease["startedAt"]
    assert report["sinceLogin"] == report["total"] - 80
    assert dispatch("_reap", name)["stopped"]
    assert colab_manager.usage_clock(since, now + 60) == report
    assert colab_manager.usage_clock(now + 60, now + 60)["sinceLogin"] == 0
    assert colab_manager.usage_clock(None, now + 60)["sinceLogin"] is None


def test_tray_keeps_panel_open_until_work_finishes(provider, monkeypatch):
    from PySide6.QtWidgets import QApplication, QSystemTrayIcon
    from linux.ui_native.colab_panel import ColabDialog

    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setattr(QSystemTrayIcon, "isSystemTrayAvailable", lambda: True)
    app = QApplication.instance() or QApplication([])
    dialog = ColabDialog(ROOT, start_in_sessions=True)
    dialog.show()
    wait_for(lambda: not dialog.command, app)
    name = create("T4")
    wait_for(dialog.tray.isVisible, app)
    assert "Em curso · T4" in dialog.tray.toolTip()
    assert "Desde o login do desktop" in dialog.tray.toolTip()
    assert "Total registrado" in dialog.tray.toolTip()
    dialog.close()
    assert not dialog.isVisible() and dialog.hidden_for_tray
    assert dialog.lease_timer.isActive() and dialog.tray.isVisible()
    assert dispatch("_reap", name)["stopped"]
    wait_for(lambda: "Nenhuma VM em execução" in dialog.tray.toolTip(), app)
    dialog._open_from_tray()
    assert dialog.isVisible() and not dialog.tray.isVisible()
    dialog.close()
    assert not dialog.lease_timer.isActive()


def test_model_cancellation_closes_reused_vm(provider, monkeypatch):
    name = create("T4")
    monkeypatch.setenv("COLAB_TEST_CASE", "long-run")
    command = [*PZ, "model", "--gpu", "T4", "--session", name, "--allow-usage"]
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          text=True) as process:
        try:
            process.stdin.write("Revise este código.")
            process.stdin.close()
            process.stdin = None
            wait_for(lambda: (provider / "executing").exists())
            process.terminate()
            output, error = process.communicate(timeout=10)
            result = json.loads(output)
            assert result["code"] == "interrupted" and result["stopped"], output + error
        finally:
            if process.poll() is None:
                process.kill()
    assert not (provider / "active").exists()
    assert not any(provider.glob("pz-model-*.json"))


def test_native_ai_entry_login_and_expiring_session(provider, monkeypatch):
    from PySide6.QtCore import QProcess
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton

    from linux.ui_native.catalog import build_catalog
    from linux.ui_native.colab_panel import ColabCard
    from linux.ui_native.command_runner import CommandRunner
    from linux.ui_native.pages.ai_dev import AiDevPage

    (provider / "authorized").unlink()
    app = QApplication.instance() or QApplication([])
    actions = build_catalog(ROOT, "linux")
    page = AiDevPage(ROOT, CommandRunner(ROOT), [a for a in actions if a.category == "IA & Dev"],
                     {a.id: a for a in actions})
    page.resize(800, 600)
    page.build()
    page.show()
    card = page.findChild(ColabCard)
    assert card is not None
    card.findChild(QPushButton).click()
    dialog = card.dialog
    wait_for(lambda: dialog.installed and not dialog.command, app)
    assert not dialog.connected
    shortcut = provider / "Área de trabalho/Google Colab.desktop"
    assert not shortcut.exists()
    dialog.login_button.click()
    wait_for(dialog.oauth.isVisible, app)
    assert dialog.authorization_url == AUTH_URL
    dialog.code.setText("one-time-oauth-fixture")
    dialog.send.click()
    wait_for(lambda: dialog.connected and not dialog.command, app)
    assert "50.00 CU" in dialog.usage.text()
    assert not dialog.code.text() and not dialog.authorization_url
    assert "one-time-oauth-fixture" not in (provider / "events").read_text()
    assert shortcut.is_file() and os.access(shortcut, os.X_OK)
    assert not dialog.start_button.isEnabled()
    dialog.tabs.setCurrentIndex(1)
    assert not dialog.console_button.isEnabled()
    dialog.gpu.setCurrentText("G4")
    dialog.consent.setChecked(True)
    dialog.start_button.click()
    wait_for(lambda: dialog._name() and not dialog.command, app)
    assert re.fullmatch(r"pz-sessao-[0-9a-f]{12}", dialog._name())
    assert "Encerramento automático" in dialog.session_info.text()
    assert not dialog.consent.isChecked()
    assert dialog.size().width() <= 800 and dialog.size().height() <= 600
    launches = []

    def start_terminal(executable, args):
        launches.append((executable, args))
        return True, 1

    monkeypatch.setattr(QProcess, "startDetached", start_terminal)
    dialog.console_button.click()
    assert launches[0][1][-5:] == [*PZ, "console", dialog._name()]
    dialog.tabs.setCurrentIndex(2)
    dialog.probe_button.click()
    wait_for(lambda: not dialog.command, app)
    assert "GPU fixture" in dialog.result.toPlainText()
    note = provider / "note.txt"
    note.write_text("material do usuário")
    dialog.tabs.setCurrentIndex(3)
    dialog.model_choice.setCurrentIndex(dialog.model_choice.findData("G4"))
    dialog.model_files = [str(note)]
    dialog.model_prompt.setPlainText("Revise este código.")
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.Yes)
    dialog.model_run.click()
    wait_for(lambda: not dialog.command, app)
    assert dialog.model_answer.toPlainText() == "Patch de teste"
    assert (provider / "active").read_text() == dialog._name()
    dialog.close()
    assert dispatch("_reap", dialog._name())["stopped"]
    dialog.open()
    wait_for(lambda: not dialog.command, app)
    assert not dialog._name()
    dialog.tabs.setCurrentIndex(3)
    dialog.model_keep.setChecked(True)
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.No)
    before = events(provider)
    dialog.model_test.click()
    assert events(provider) == before
    monkeypatch.setattr(QMessageBox, "question", lambda *args, **kwargs: QMessageBox.Yes)
    for gpu in ("T4", "G4"):
        dialog.model_choice.setCurrentIndex(dialog.model_choice.findData(gpu))
        assert dialog.model_test.isEnabled()
        dialog.model_test.click()
        wait_for(lambda: not dialog.command, app)
        assert dialog.model_answer.toPlainText() == "2 + 2 é igual a 4."
        assert "VM encerrada" in dialog.feedback.text()
        assert not (provider / "active").exists()
        request = [row for row in events(provider) if row[:2] == ["colab", "new"]][-1]
        assert request[-2:] == ["--gpu", gpu]
    assert dialog.model_prompt.toPlainText() == "Revise este código."
    assert dialog.model_files == [str(note)] and dialog.model_keep.isChecked()
    dialog.close()
    page.close()
