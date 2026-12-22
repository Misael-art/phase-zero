from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QPlainTextEdit

from linux.ui_native.catalog import build_catalog
from linux.ui_native.command_runner import CommandRunner
from linux.ui_native.models import OperationResult
from linux.ui_native.pages.ai_dev import AiDevPage
from linux.ui_native.pages.memory import STATUS_ID
from linux.ui_native.status_loader import StatusLoader
from linux.ui_native.widgets import ParameterDialog, PreviewDialog

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def page(monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(StatusLoader, "fetch", lambda *_a: None)
    catalog = build_catalog(ROOT)
    page = AiDevPage(ROOT, CommandRunner(ROOT), [a for a in catalog if a.category == "IA & Dev"],
                     by_id={a.id: a for a in catalog})
    page.build()
    yield page
    page.close()
    page.deleteLater()
    app.processEvents()


def test_unknown_state_cannot_mutate(page):
    assert page.memory_card.buttons["portability-status"].isEnabled()
    assert not page.memory_card.buttons["install"].isEnabled()
    assert not page.memory_card.buttons["sync"].isEnabled()


def test_installed_memory_uses_manual_sync_and_reflects_verified_backup(page):
    page._on_status_ready(STATUS_ID, "", {"installed": True, "service": "active", "keyConfigured": True,
        "automatic": True, "scopes": [{"project": "PhaseZero"}], "github": {"repository": "owner/private"},
        "sync": {"targets": [{"id": "github", "state": "current", "lastBackup": {"verifiedAt": "2026-11-01"}}]}})
    card = page.memory_card
    assert card.buttons["sync"].isEnabled()
    assert card.buttons["install"].isHidden()
    assert "2026-11-01" in card.targets.text()
    assert "PhaseZero" in card.details.text()
    requested = []
    page.action_requested.connect(requested.append)
    card.buttons["sync"].click()
    assert requested[0].id == "ai.memory-sync"
    page.block_while_running(True)
    card.update_status({"installed": True, "service": "active", "keyConfigured": True, "github": {}})
    assert not any(button.isEnabled() for button in card.buttons.values())


def test_failed_status_clears_readiness_and_backup_success_is_not_invented(page):
    page._on_status_failed(STATUS_ID, "timeout")
    assert not page.memory_card.buttons["repair"].isEnabled()
    page._on_status_ready(STATUS_ID, "", {"installed": True, "service": "active", "github": {"repository": "o/r"}})
    assert "ainda não" in page.memory_card.targets.text()
    assert not page.memory_card.buttons["sync"].isEnabled()


def test_locked_vault_status_never_claims_sync_current(page):
    page._on_status_ready(STATUS_ID, "", {"installed": True, "service": "active", "keyConfigured": True,
        "automatic": True, "github": {"repository": "owner/private"},
        "sync": {"state": "waiting-unlock", "synchronized": False,
                 "targets": [{"id": "github", "state": "waiting-unlock",
                              "lastBackup": {"verifiedAt": "2026-11-01"}}]}})
    assert "aguardando desbloqueio" in page.memory_card.state.text()
    assert "desbloqueie cofre" in page.memory_card.targets.text()
    assert "2026-11-01" in page.memory_card.targets.text()


def test_secret_parameters_never_reach_argv_and_restore_requires_plan(page):
    for name in ("key-export", "key-import"):
        action = page.by_id["ai.memory-" + name]
        assert action.stdin_parameter == "passphrase"
        assert "secret-value" not in action.resolved_args(values={"path": "/fixture/key.gpg", "passphrase": "secret-value"})
    restore = page.by_id["ai.memory-restore"]
    assert "restore-plan" in restore.preview_args
    assert restore.risk == "high"


def test_recovery_uses_save_dialog_for_new_file(page, monkeypatch, tmp_path):
    target = tmp_path / "recovery.gpg"
    monkeypatch.setattr("linux.ui_native.widgets.QFileDialog.getSaveFileName", lambda *_a: (str(target), "OpenPGP"))
    dialog = ParameterDialog(page.by_id["ai.memory-key-export"])
    assert page.by_id["ai.memory-key-export"].parameters[0].kind == "save-file"
    dialog._browse("save-file", dialog._fields["path"])
    assert dialog.values()["path"] == str(target)
    assert not target.exists()
    dialog.close()


def test_curation_selects_file_then_reviews_saved_proposal(page, monkeypatch):
    card = page.memory_card
    payload = {"installed": True, "service": "active"}
    card.update_status(payload)
    assert card.buttons["curate"].isEnabled()
    assert not card.buttons["curate-apply"].isEnabled()
    requested = []
    page.action_requested.connect(requested.append)
    monkeypatch.setattr("linux.ui_native.pages.memory.QFileDialog.getOpenFileName", lambda *_: ("", ""))
    card.buttons["curate"].click()
    assert requested == []
    path = "/fixture/with spaces/memorial.md"
    monkeypatch.setattr("linux.ui_native.pages.memory.QFileDialog.getOpenFileName", lambda *_: (path, ""))
    card.buttons["curate"].click()
    assert requested[-1].preview_args[-2:] == ("--path", path)
    assert requested[-1].preview_bindings == (("expectedSha256", "sha256"),)
    report = {"id": "f" * 32, "findings": 1, "provider": "Codex", "model": "gpt-6-astra"}
    card.update_status({**payload, "curation": report})
    card.buttons["curate-apply"].click()
    assert requested[-1].preview_args[-2:] == ("--id", report["id"])
    preview = OperationResult(requested[-1].id, [], True, 0, "", "", "", "", parsed={
        "ok": True, "state": "curation-reviewed", "path": path, **report,
        "achados": [{"tipo": "ambiguidade", "motivo": "Falta prazo.", "evidencia": "Revisar depois."}],
        "diff": "-Revisar depois.\n+Revisar antes de publicar."})
    dialog = PreviewDialog(preview, requested[-1])
    comparison = next(field for field in dialog.findChildren(QPlainTextEdit)
                      if field.accessibleName() == "Evidências e comparação do memorial")
    assert "Falta prazo." in comparison.toPlainText()
    assert "+Revisar antes de publicar." in comparison.toPlainText()
    assert dialog.confirm.text() == "Aplicar ao memorial local" and not dialog.confirm.isDefault()
    dialog.reject()
    card.update_status({**payload, "curation": {**report, "applied": True}})
    assert not card.buttons["curate-apply"].isEnabled()


def test_curation_status_keeps_sync_and_curation_independent(page):
    card = page.memory_card
    payload = {"installed": True, "service": "active", "keyConfigured": True, "github": {"repository": "o/r"}}
    card.update_status({**payload, "curationRunning": True})
    assert "andamento" in card.curation_status.text()
    assert card.buttons["sync"].isEnabled()
    assert not card.buttons["curate"].isEnabled()
    card.update_status({**payload, "operationRunning": True})
    assert not card.buttons["sync"].isEnabled()
    assert card.buttons["curate"].isEnabled()


def test_readiness_checklist_drives_the_next_step_button(page):
    readiness = {"state": "needs-user", "next": "practices", "nextAction": "practices-setup", "steps": [
        {"id": "runtime", "title": "Programa da memória", "state": "done", "detail": "ai-memory 3.3.1", "optional": False},
        {"id": "practices", "title": "Práticas aprovadas", "state": "needs-user", "detail": "Configurar cria a chave.",
         "action": "practices-setup", "optional": False},
        {"id": "destination", "title": "Destino privado", "state": "needs-user", "detail": "Crie o repositório.",
         "action": "github-create", "optional": True}]}
    page._on_status_ready(STATUS_ID, "", {"installed": True, "service": "active", "keyConfigured": True,
                                          "readiness": readiness})
    card = page.memory_card
    assert "✓ Programa da memória" in card.checklist.text()
    assert "Destino privado (opcional)" in card.checklist.text()
    assert card.next_step.isVisible() or not card.isVisible()
    assert card.next_step.text() == "Próximo passo: Práticas aprovadas"
    requested = []
    page.action_requested.connect(requested.append)
    card.next_step.click()
    assert requested and requested[0].id == "ai.memory-practices-setup"
    page._on_status_failed(STATUS_ID, "timeout")
    assert card.checklist.text() == "" and card.next_step.isHidden()


def test_practices_dialog_explains_itself_and_checks_the_passphrase(page):
    app = QApplication.instance()
    action = page.by_id["ai.memory-practices-setup"]
    assert action.stdin_parameter == "passphrase" and "Não precisa buscar nada" in action.guide
    dialog = ParameterDialog(action, page)
    assert any("Não é a senha do GitHub" in label.text() for label in dialog.findChildren(type(page.memory_card.state)))
    field = dialog._fields["passphrase"]
    again = dialog._confirm_fields["passphrase"]
    field.setText("curta")
    again.setText("curta")
    dialog._validate()
    assert "12 caracteres" in dialog.error.text() and dialog.result() != ParameterDialog.Accepted
    field.setText("tres palavras 2026")
    again.setText("tres palavras 2027")
    dialog._validate()
    assert "não conferem" in dialog.error.text()
    again.setText("tres palavras 2026")
    dialog._validate()
    assert dialog.result() == ParameterDialog.Accepted
    dialog.deleteLater()
    app.processEvents()


def test_github_steps_offer_browser_links_and_a_prefilled_repository(page):
    login = page.by_id["ai.memory-github-login"]
    assert ("Criar conta no GitHub", "https://github.com/signup") in login.links
    page._on_status_ready(STATUS_ID, "", {"installed": True, "service": "active", "readiness": {
        "state": "needs-user", "next": "destination", "nextAction": "github-create", "steps": [
            {"id": "destination", "title": "Destino privado", "state": "needs-user", "detail": "x",
             "action": "github-create", "optional": True, "suggestion": "me/phasezero-memoria"}]}})
    create = page.by_id["ai.memory-github-create"]
    defaults = page.parameter_defaults(create)
    dialog = ParameterDialog(create, page, defaults=defaults)
    assert dialog._fields["repository"].text() == "me/phasezero-memoria"
    buttons = [b.property("linkUrl") for b in dialog.findChildren(type(page.memory_card.next_step))]
    assert "https://github.com/settings/repositories" in buttons
    dialog.deleteLater()
