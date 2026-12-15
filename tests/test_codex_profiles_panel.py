from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

import pytest
import json
from PySide6.QtCore import QObject, Signal, QEvent
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QDialog, QDialogButtonBox, QLineEdit

from linux.ai.codex_profiles import DOT_HOME_URL, CodexProfiles
from linux.ui_native.codex_profiles_panel import CodexProfilesPanel, CodexProfileDialog, DotAccessPanel


class Runner(QObject):
    completed = Signal(object)


@pytest.fixture
def panel(tmp_path, monkeypatch):
    for key in ("XDG_DATA_HOME", "XDG_CONFIG_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME"):
        monkeypatch.delenv("PZ_CODEX_ACCOUNTS_" + key, raising=False)
    app = QApplication.instance() or QApplication([])
    for key, folder in (("HOME", "home"), ("XDG_DATA_HOME", "data"),
                        ("XDG_CONFIG_HOME", "config"), ("XDG_STATE_HOME", "state")):
        monkeypatch.setenv(key, str(tmp_path / folder))
    manager = CodexProfiles()
    a = manager.add("Conta pessoal A", "verde")
    b = manager.add("Conta trabalho B", "roxo")
    runner = Runner()
    panel = CodexProfilesPanel(runner, hidden=False)
    yield panel, manager, a, b, app
    panel.close()
    panel.deleteLater()
    app.sendPostedEvents(None, QEvent.DeferredDelete)


def test_dot_panel_reopens_the_saved_conversation_in_the_default_browser(panel):
    widget, manager, _a, _b, _app = panel
    manager.desktop_dir().mkdir(parents=True)
    dot = widget.findChild(DotAccessPanel)
    dot.refresh()
    url = "https://chatgpt.com/dots/11111111-2222-3333-4444-555555555555~0123456789abcdef0123456789abcdef"

    def fill_shortcut(dialog):
        field = dialog.findChild(QLineEdit, "dotConversationUrl")
        save = dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.Save)
        field.setText(url + "?control=placeholder")
        save.click()
        assert dialog.result() != QDialog.Accepted
        assert manager.dot_conversation() is None
        field.setText(url)
        save.click()
        return dialog.result()

    with patch("linux.ui_native.codex_profiles_panel.QDesktopServices.openUrl", return_value=True) as open_url:
        dot.open_button.click()
        assert open_url.call_args.args[0].toString() == DOT_HOME_URL
        assert dot.save_button.text() == "Criar atalho"
        with patch.object(QDialog, "exec", fill_shortcut):
            dot.save_button.click()
        assert dot.save_button.text() == "Atualizar atalho"
        dot.open_button.click()
        assert open_url.call_args.args[0].toString() == url
        manager.dot_shortcut_path().unlink()
        dot.open_button.click()
        assert open_url.call_count == 2
        assert dot.open_button.text() == "Abrir Dot no ChatGPT"


def test_each_button_dispatches_its_own_profile_without_switching_accounts(panel):
    widget, _manager, a, b, _app = panel
    actions = []
    widget.action_requested.connect(actions.append)
    for row in (a, b):
        button = next(button for button in widget.findChildren(QPushButton, "codexProfileDesktop")
                      if button.property("profileId") == row["id"])
        button.click()
    assert actions[0].args == ("ai", "codex-profiles", "--redacted", "open", a["id"], "--surface", "desktop")
    assert actions[1].args == ("ai", "codex-profiles", "--redacted", "open", b["id"], "--surface", "desktop")
    assert all(not action.elevated for action in actions)


def test_codex_web_card_uses_the_same_desktop_shortcut(panel):
    from linux.ui_native.pages.ai_dev import AiDevPage

    widget, manager, _a, _b, _app = panel
    manager.desktop_dir().mkdir(parents=True)
    manager.save_dot_shortcut("https://chatgpt.com/c/11111111-2222-3333-4444-555555555555")

    class WebCard:
        _bridge_buttons = {}

    with patch("linux.ui_native.pages.ai_dev._bridge_opted_in", return_value=True):
        card = AiDevPage._build_bridge_card(WebCard())
    assert card.findChild(DotAccessPanel).open_button.text() == "Abrir conversa"
    widget.findChild(DotAccessPanel).refresh()
    assert widget.findChild(DotAccessPanel).open_button.text() == "Abrir conversa"
    card.close()


def test_privacy_hides_labels_and_ids_and_archived_profile_only_offers_restore(panel):
    widget, manager, a, b, app = panel
    manager.archive(a["id"])
    widget.set_hidden(True)
    app.sendPostedEvents(None, QEvent.DeferredDelete)
    labels = " ".join(label.text() for label in widget.findChildren(QLabel))
    assert a["label"] not in labels and b["label"] not in labels
    assert a["id"] not in labels and b["id"] not in labels
    assert widget.findChild(QPushButton, "restoreCodexProfile") is not None
    assert not any(button.property("profileId") == a["id"]
                   for button in widget.findChildren(QPushButton, "codexProfileDesktop"))
    assert all(not button.isEnabled() for button in widget.findChildren(QPushButton, "codexProfileWeb"))


def test_add_profile_collects_only_visual_metadata(panel):
    widget, _manager, _a, _b, _app = panel
    actions = []
    widget.action_requested.connect(actions.append)
    def accept(dialog):
        dialog.label.setText("Conta C")
        dialog.color.setCurrentIndex(dialog.color.findData("laranja"))
        return QDialog.Accepted
    with patch.object(CodexProfileDialog, "exec", accept):
        widget.findChild(QPushButton, "addCodexProfile").click()
    assert actions[0].args == ("ai", "codex-profiles", "--redacted", "add", "--metadata-stdin")
    assert "Conta C" not in " ".join(actions[0].args)
    values = widget.consume_action_values(actions[0])
    assert json.loads(values["codex_metadata"]) == {"label": "Conta C", "color": "laranja"}
    assert actions[0].mutable and not actions[0].elevated


def test_panel_fits_steamdeck_width_without_hidden_controls(panel):
    widget, _manager, _a, _b, app = panel
    widget.resize(560, 1000)
    widget.show()
    app.processEvents()
    assert widget.minimumSizeHint().width() <= 560
    for button in widget.findChildren(QPushButton):
        assert button.geometry().width() > 0



def test_cleanup_buttons_exclude_primary_and_dispatch_real_dry_run(panel):
    widget, manager, a, b, app = panel
    manager.archive(a["id"])
    widget.refresh()
    app.sendPostedEvents(None, QEvent.DeferredDelete)
    actions = []
    widget.action_requested.connect(actions.append)
    buttons = widget.findChildren(QPushButton, "deleteCodexProfile")
    assert {button.property("profileId") for button in buttons} == {a["id"], b["id"]}
    buttons[0].click()
    action = actions[-1]
    assert action.args[-3:-1] == ("remove", "--id")
    assert action.preview_args == (*action.args, "--dry-run")
    assert action.mutable and not action.elevated
    widget.findChild(QPushButton, "clearCustomCodexProfiles").click()
    assert actions[-1].args[-2:] == ("remove", "--all-custom")
    assert actions[-1].preview_args == (*actions[-1].args, "--dry-run")
    with patch.object(manager, "_removal_plan", side_effect=lambda row: {"row": row, "paths": []}):
        manager.remove(all_custom=True)
    widget.refresh()
    app.sendPostedEvents(None, QEvent.DeferredDelete)
    assert not widget.findChildren(QPushButton, "deleteCodexProfile")
    assert not widget.findChild(QPushButton, "clearCustomCodexProfiles").isEnabled()



def test_primary_icon_first_and_picker_excludes_used_colors(panel):
    widget, manager, a, b, app = panel
    badges = widget.findChildren(QLabel, "codexProfileBadge")
    assert badges[0].property("profileId") == "current"
    assert all(not badge.pixmap().isNull() for badge in badges)
    dialog = CodexProfileDialog(widget, unavailable={"azul", a["color"], b["color"]})
    available = {dialog.color.itemData(i) for i in range(dialog.color.count())}
    assert not available & {"azul", a["color"], b["color"]}
    primary = CodexProfileDialog(widget, manager.get("current"))
    assert primary.color.count() == 1 and not primary.color.isEnabled()
    primary.close()
    dialog.close()


def test_web_plan_defaults_and_policy_changes_are_scoped_to_selected_account(panel, monkeypatch):
    widget, manager, a, b, app = panel
    from linux.ai import quota_meter
    monkeypatch.setattr(quota_meter, "subscription_claims", lambda path:
                        {"plan": "Pro Lite" if path.parent == manager.native_home(a) else "Plus"})
    widget.refresh()
    app.sendPostedEvents(None, QEvent.DeferredDelete)
    from PySide6.QtWidgets import QComboBox
    policies = {p.property("profileId"): p for p in widget.findChildren(QComboBox, "codexProfileWebPolicy")}
    setup = {p.property("profileId"): p for p in widget.findChildren(QPushButton, "codexProfileWebSetup")}
    assert not setup[a["id"]].isEnabled() and b["id"] not in setup
    assert all(p.currentData() == "auto" for p in policies.values())
    actions = []
    widget.action_requested.connect(actions.append)
    policies[b["id"]].setCurrentIndex(policies[b["id"]].findData("on"))
    assert actions[-1].args[-4:] == ("web-policy", b["id"], "--mode", "on")
    assert actions[-1].mutable
    assert policies[b["id"]].currentData() == "auto"  # unsaved/cancelled action does not change the UI claim
    tool = next(p for p in widget.findChildren(QPushButton, "codexProfileWebToolsStatus")
                if p.property("profileId") == a["id"])
    tool.click()
    assert actions[-1].args[-4:] == ("web-tools", a["id"], "--action", "status")
    assert not actions[-1].mutable
    import_button = next(p for p in widget.findChildren(QPushButton)
                         if p.property("webRole") == "codexProfileWebImport"
                         and p.property("profileId") == a["id"])
    import_button.click()
    assert actions[-1].args[-5:] == ("web-archive", a["id"], "import", "--file", "{input}")
    assert actions[-1].parameters[0].kind == "file"
    assert actions[-1].links[0][1].endswith(".AppImage")



def test_panel_and_logo_work_when_optional_qtsvg_module_is_unavailable(panel):
    import subprocess
    import sys
    code = """
import sys
sys.modules['PySide6.QtSvg'] = None
from PySide6.QtWidgets import QApplication
from linux.ui_native.codex_profiles_panel import _icon_pixmap
from linux.ai.codex_profiles import CodexProfiles
app = QApplication([])
m = CodexProfiles()
image = _icon_pixmap(m.icon_svg(m.get('current')), 128).toImage()
assert image.pixelColor(64, 30).alpha() > 0
assert image.pixelColor(0, 0).alpha() == 0
assert image.pixelColor(52, 64).alpha() == 0
"""
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=15)
    assert result.returncode == 0, result.stderr


def test_web_model_recovery_targets_only_selected_profile(panel):
    widget, manager, a, b, app = panel
    manager.set_web_policy(a["id"], "on")
    bridge = manager.bridge(a)
    bridge.opt_in({"experimental", "unofficial", "unsigned", "same-user-boundary", "no-quota-promise"})
    bridge.paths.core_home.mkdir(exist_ok=True)
    (bridge.paths.core_home / "config.json").write_text('{"mode":"full","useTemporaryChats":true}')
    bridge.paths.codex_home.mkdir(exist_ok=True)
    (bridge.paths.codex_home / "models_cache.json").write_text(json.dumps({"models": [
        {"slug": "chatgpt-web/luna", "display_name": "Luna (Web)", "visibility": "list"}]}))
    widget.refresh()
    app.sendPostedEvents(None, QEvent.DeferredDelete)
    labels = " ".join(label.text() for label in widget.findChildren(QLabel))
    assert "Só Luna" in labels and "temporárias" in labels
    actions = []
    widget.action_requested.connect(actions.append)
    widget.findChild(QPushButton, "codexProfileWebRefresh").click()
    assert actions[-1].args[-4:] == ("web-tools", a["id"], "--action", "refresh-models")
    assert actions[-1].mutable
    toggle = widget.findChild(QPushButton, "codexProfileWebSettings")
    assert not toggle.isChecked()
    toggle.click()
    assert toggle.isChecked()
    widget.findChild(QPushButton, "codexProfileWebRead").click()
    assert actions[-1].args[-4:] == ("web-tools", a["id"], "--action", "isolated")


def test_web_activity_comparison_reads_only_selected_profile_on_demand(panel):
    import sqlite3
    from contextlib import closing

    widget, manager, a, b, app = panel
    manager.set_web_policy(a["id"], "on")
    bridge = manager.bridge(a)
    bridge.opt_in({"experimental", "unofficial", "unsigned", "same-user-boundary", "no-quota-promise"})
    bridge.paths.core_home.mkdir(exist_ok=True)
    (bridge.paths.core_home / "config.json").write_text('{"mode":"full"}')
    native = manager.native_home(a) / "state_5.sqlite"
    web = bridge.paths.codex_home / "state_5.sqlite"
    assert manager.local_activity(a["id"])["Codex Web"] is None
    assert not web.exists()
    for path in (native, web):
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path, isolation_level=None)) as conn:
            conn.execute("CREATE TABLE threads(id TEXT PRIMARY KEY, tokens_used INTEGER)")
            conn.execute("INSERT INTO threads VALUES ('private-id', 5)")
    assert manager.local_activity(b["id"])["Codex instalado"] is None
    widget.refresh()
    app.sendPostedEvents(None, QEvent.DeferredDelete)
    observed = []

    def compare(dialog):
        dialog.show()
        _finish_activity_read(dialog)
        with closing(sqlite3.connect(native, isolation_level=None)) as conn:
            conn.execute("UPDATE threads SET tokens_used = 9")
            conn.execute("INSERT INTO threads VALUES ('another-id', 4)")
        dialog.findChild(QPushButton, "codexActivityUpdate").click()
        _finish_activity_read(dialog)
        for source in dialog.sources:
            observed.append((source.title, source.status.text(), source.total.text(), source.model.rowCount()))
        dialog.reject()
        return 0

    with patch.object(QDialog, "exec", compare):
        next(button for button in widget.findChildren(QPushButton, "codexCompareActivity")
             if button.property("profileId") == a["id"]).click()
    assert observed[0][0] == "Codex instalado" and "2 conversas com atividade" in observed[0][1]
    assert observed[0][2:] == ("8 tokens", 2)
    assert observed[1][0] == "Codex Web" and "Sem novos tokens" in observed[1][1]
    assert observed[1][2:] == ("0 tokens", 1)
    web.unlink()
    web.symlink_to(native)
    assert manager.local_activity(a["id"])["Codex Web"] is None


def _finish_activity_read(dialog):
    from PySide6.QtCore import QEventLoop, QTimer
    if dialog.worker:
        loop = QEventLoop()
        dialog.worker.signals.finished.connect(loop.quit)
        QTimer.singleShot(2500, loop.quit)
        loop.exec()
    assert dialog.worker is None
    QApplication.processEvents()


def test_agent_activity_keeps_messages_and_private_paths_out_of_results(panel):
    import sqlite3
    from contextlib import closing

    _, manager, a, _, _ = panel
    native = manager.native_home(a) / "state_5.sqlite"
    native.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(native, isolation_level=None)) as conn:
        conn.execute("CREATE TABLE threads(id TEXT, tokens_used INTEGER, name TEXT, title TEXT, "
                     "agent_nickname TEXT, cwd TEXT, model TEXT, updated_at INTEGER)")
        conn.execute("INSERT INTO threads VALUES ('private-id', 92, 'Correções', 'private-message', "
                     "'Agente A', '/private-path/Projeto', 'gpt-6', 80)")
    private = manager.local_activity(a["id"], include_web=False)
    assert set(private) == {"Codex instalado"}
    assert not any(secret in str(private) for secret in ('private-', 'Correções', 'Agente A', 'Projeto'))
    public = manager.local_activity(a["id"], hidden=False)
    record = next(iter(public["Codex instalado"].values()))
    assert (record["name"], record["agent_nickname"], record["project"]) == ("Correções", "Agente A", "Projeto")
    assert "private-" not in str(public)
    assert "Correções" not in str(manager.status())


def test_agent_activity_live_totals_recovery_filter_and_restart(panel):
    from linux.ui_native.codex_activity import CodexActivityDialog
    from PySide6.QtCore import Qt

    widget, manager, a, _, _ = panel
    initial = {"alpha": {"tokens": 100, "name": "Build", "updated_at": 10},
               "beta": {"tokens": 5, "agent_nickname": "Beta", "updated_at": 6}}
    web = {"alpha": {"tokens": 30, "model": "chatgpt-web/gpt-6.2-sol"}}
    current = {"Codex instalado": initial, "Codex Web": web}

    def tick(dialog):
        dialog.refresh()
        _finish_activity_read(dialog)

    with patch.object(CodexProfiles, "local_activity", side_effect=lambda *a, **k: current.copy()):
        dialog = CodexActivityDialog(widget, manager.env, a["id"], hidden=False)
        dialog.show()
        _finish_activity_read(dialog)
        native, online = dialog.sources
        assert dialog.timer.isActive()
        assert native.total.text() == online.total.text() == "0 tokens"
        dialog.active.click()
        assert native.model.rowCount() == online.model.rowCount() == 0
        current["Codex instalado"] = {"alpha": {"tokens": 101, "name": "Build"},
                                      "beta": {"tokens": 5005, "agent_nickname": "Beta"},
                                      "old": {"tokens": 999999, "created_at": 30}}
        current["Codex Web"] = None
        tick(dialog)
        assert "indisponíveis" in online.status.text() and not online.total.text()
        assert native.total.text() == "5.001 tokens"
        assert native.model.rowCount() == 2
        assert native.model.index(0, 0).data().startswith("Beta")
        assert native.model.index(0, 1).data() == "5.000"
        assert native.model.index(0, 2).data() == "5.005"
        current["Codex Web"] = {"alpha": {**web["alpha"], "tokens": 39}}
        current["Codex instalado"]["alpha"]["tokens"] = 1
        tick(dialog)
        assert native.total.text() == "5.001 tokens"
        assert online.total.text() == "9 tokens"
        assert online.model.index(0, 3).data() == "gpt-6.2-sol"
        dialog.resize(610, 480)
        QApplication.processEvents()
        assert online.table.isColumnHidden(4)
        assert "gpt-6.2-sol" in online.model.index(0, 0).data(Qt.ToolTipRole)
        dialog.reset.click()
        _finish_activity_read(dialog)
        assert native.total.text() == online.total.text() == "0 tokens"
        dialog.close()
        assert not dialog.timer.isActive()
        dialog.deleteLater()
