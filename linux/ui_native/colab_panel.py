"""Google Colab controls for the native IA & Dev page."""
from __future__ import annotations

from datetime import datetime
import json
from pathlib import Path
import re
import sqlite3
import time

from PySide6.QtCore import QIODevice, QProcess, QSaveFile, QStandardPaths, Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QIcon, QShowEvent
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox, QPlainTextEdit, QPushButton,
    QMenu, QScrollArea, QSpinBox, QStyle, QSystemTrayIcon, QTabWidget, QVBoxLayout, QWidget,
)

from linux.ai.colab_manager import (
    ACCELERATORS, COLAB_URL, PACKAGE, UV_URL, desktop_login_at, oauth_url, usage_clock,
)
from linux.ai.colab_models import ENGINE_BYTES, MODELS
from .widgets import SectionHeader


MODEL_TEST_PROMPT = "Quanto é 2 + 2? Responda com uma frase curta em português."
TIMED_COMMANDS = {"start", "model", "exec", "probe", "stop"}


def elapsed_text(seconds: int) -> str:
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"


def text_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.PlainText)
    label.setWordWrap(True)
    return label


def button(label: str, callback, *, primary: bool = False) -> QPushButton:
    control = QPushButton(label)
    control.setObjectName("primaryButton" if primary else "secondaryButton")
    control.clicked.connect(callback)
    return control


class ColabCard(QFrame):
    def __init__(self, root: Path, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("settingsCard")
        self.dialog = ColabDialog(root, self)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.addWidget(SectionHeader("Google Colab", "Execute scripts em CPU ou GPU na sua conta Google."))
        control = button("Gerenciar sessões do Colab", self.dialog.open, primary=True)
        control.setAccessibleName("Gerenciar sessões do Google Colab")
        layout.addWidget(control, alignment=Qt.AlignLeft)


class ColabDialog(QDialog):
    def __init__(self, root: Path, parent: QWidget | None = None, *, start_in_sessions: bool = False):
        super().__init__(parent)
        self.setObjectName("colabDialog")
        self.setWindowTitle("Google Colab")
        self.resize(650, 510)
        self.entrypoint = str(root / "linux/pz")
        self.command = ""
        self.output = bytearray()
        self.authorization_url = ""
        self.interrupting = False
        self.model_files: list[str] = []
        self.model_session_to_select = ""
        self.installed = self.uv = self.watchdog = self.connected = False
        self.leases: dict[str, dict] = {}
        self.remote: list[dict] | None = None
        self.hidden_for_tray = False
        self.clock_active = False
        self.login_at: int | None = None

        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.MergedChannels)
        self.process.readyReadStandardOutput.connect(self._read)
        self.process.finished.connect(self._finished)
        self.process.errorOccurred.connect(self._process_error)
        self.auth_timer = QTimer(self, singleShot=True, interval=300000)
        self.auth_timer.timeout.connect(self._cancel_login)
        self.lease_timer = QTimer(self, interval=1000)
        self.lease_timer.timeout.connect(self._sync_controls)
        self.lease_timer.timeout.connect(self._update_clock)

        layout = QVBoxLayout(self)
        self.feedback = text_label("Verificando ferramentas locais…")
        self.feedback.setAccessibleName("Resultado da operação no Colab")
        layout.addWidget(self.feedback)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        self._account_tab()
        self._sessions_tab()
        self._execution_tab()
        self._models_tab()
        if start_in_sessions:
            self.tabs.setCurrentIndex(1)
        bottom = QHBoxLayout()
        bottom.addWidget(button("Abrir Google Colab", lambda: QDesktopServices.openUrl(QUrl(COLAB_URL))))
        bottom.addStretch()
        bottom.addWidget(button("Fechar", self.reject))
        layout.addLayout(bottom)

        fallback = self.style().standardIcon(QStyle.SP_ComputerIcon)
        self.tray = QSystemTrayIcon(QIcon.fromTheme("chronometer", fallback), self)
        self.tray_menu = QMenu(self)
        self.tray_menu.addAction("Abrir Google Colab", self._open_from_tray)
        self.tray_menu.addSeparator()
        self.tray_clock_rows = [self.tray_menu.addAction("") for _ in range(3)]
        for row in self.tray_clock_rows:
            row.setEnabled(False)
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(self._tray_clicked)
        self._sync_controls()

    def _account_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        self.setup = text_label("")
        self.usage = text_label("Saldo e consumo ainda não consultados.")
        self.usage.setAccessibleName("Saldo e consumo da conta Google")
        layout.addWidget(self.setup)
        layout.addWidget(self.usage)
        self.install_button = button("Instalar Colab CLI", self._install, primary=True)
        self.uv_help = button("Guia de instalação do uv", lambda: QDesktopServices.openUrl(QUrl(UV_URL)))
        self.login_button = button("Conectar conta Google", lambda: self._run("login"), primary=True)
        self.refresh_button = button("Atualizar conta", lambda: self._run("status"))
        actions = QGridLayout()
        for index, control in enumerate((self.install_button, self.uv_help, self.login_button, self.refresh_button)):
            actions.addWidget(control, index // 2, index % 2)
        layout.addLayout(actions)

        self.oauth = QWidget()
        auth = QVBoxLayout(self.oauth)
        auth.setContentsMargins(0, 0, 0, 0)
        auth.addWidget(text_label("Autorize no navegador com a conta que tem acesso ao Colab. "
                                  "Cole aqui o código exibido pelo Google."))
        auth.addWidget(button("Abrir autorização do Google", self._open_auth))
        form = QFormLayout()
        self.code = QLineEdit()
        self.code.setEchoMode(QLineEdit.Password)
        self.code.setMaxLength(4096)
        self.code.returnPressed.connect(self._send_code)
        form.addRow("Código Google", self.code)
        auth.addLayout(form)
        self.send = button("Enviar código", self._send_code, primary=True)
        self.cancel = button("Cancelar conexão", self._cancel_login)
        controls = QHBoxLayout()
        controls.addWidget(self.send)
        controls.addWidget(self.cancel)
        auth.addLayout(controls)
        layout.addWidget(self.oauth)
        self.oauth.hide()
        layout.addStretch()
        self._add_tab(page, "Conta")

    def _sessions_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        form = QFormLayout()
        self.label = QLineEdit("sessao")
        self.label.setMaxLength(24)
        form.addRow("Nome da sessão", self.label)
        self.gpu = QComboBox()
        self.gpu.addItems(ACCELERATORS)
        form.addRow("Acelerador", self.gpu)
        self.minutes = QSpinBox()
        self.minutes.setRange(5, 120)
        self.minutes.setValue(30)
        self.minutes.setSuffix(" min")
        form.addRow("Encerrar após", self.minutes)
        layout.addLayout(form)
        self.consent = QCheckBox("Autorizo o consumo de Compute Units para esta sessão")
        self.consent.toggled.connect(self._sync_controls)
        layout.addWidget(self.consent)
        self.start_button = button("Criar sessão", self._start, primary=True)
        self.list_button = button("Atualizar sessões", lambda: self._run("sessions"))
        actions = QHBoxLayout()
        actions.addWidget(self.start_button)
        actions.addWidget(self.list_button)
        layout.addLayout(actions)
        self.sessions = QComboBox()
        self.sessions.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.sessions.setAccessibleName("Sessões gerenciadas pelo PhaseZero")
        self.sessions.currentIndexChanged.connect(self._sync_controls)
        layout.addWidget(self.sessions)
        self.session_info = text_label("")
        self.session_info.setAccessibleName("Estado e prazo da sessão selecionada")
        layout.addWidget(self.session_info)
        self.clock_summary = text_label("")
        self.clock_summary.setAccessibleName("Tempo de uso das VMs gerenciadas do Colab")
        layout.addWidget(self.clock_summary)
        self.console_button = button("Abrir console", self._open_console, primary=True)
        self.console_button.setToolTip("Digite Python ou use ! antes de um comando Bash na sessão selecionada.")
        self.status_button = button("Ver status", lambda: self._run("session", self._name()))
        self.stop_button = button("Encerrar sessão", self._stop)
        self.acknowledge = button("Conferi no Colab", self._acknowledge)
        actions = QGridLayout()
        actions.addWidget(self.console_button, 0, 0)
        actions.addWidget(self.stop_button, 0, 1)
        actions.addWidget(self.status_button, 1, 0)
        actions.addWidget(self.acknowledge, 1, 1)
        layout.addLayout(actions)
        self.remote_info = text_label("Sessões da conta ainda não consultadas.")
        self.remote_info.setAccessibleName("Resumo de sessões da conta Google")
        layout.addWidget(self.remote_info)
        self.remote_list = QListWidget()
        self.remote_list.setAccessibleName("Sessões retornadas pelo Google Colab")
        self.remote_list.setMaximumHeight(85)
        self.remote_list.hide()
        layout.addWidget(self.remote_list)
        self.web_sessions = button("Gerenciar sessões no Colab", lambda: QDesktopServices.openUrl(
            QUrl(COLAB_URL + "notebooks/intro.ipynb")))
        self.web_sessions.setToolTip("No notebook, abra Ambiente de execução → Gerenciar sessões.")
        self.web_sessions.hide()
        layout.addWidget(self.web_sessions, alignment=Qt.AlignLeft)
        layout.addStretch()
        self._add_tab(page, "Sessões")

    def _execution_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        self.target = text_label("")
        layout.addWidget(self.target)
        self.file = QLineEdit()
        self.file.setAccessibleName("Arquivo local enviado ao Colab")
        self.file.setPlaceholderText("Arquivo .py, .ipynb ou .sh")
        self.file.textChanged.connect(self._sync_controls)
        row = QHBoxLayout()
        row.addWidget(self.file, 1)
        row.addWidget(button("Escolher arquivo", self._pick_file))
        layout.addLayout(row)
        layout.addWidget(text_label("O arquivo e a saída de execução podem aparecer no histórico do Colab CLI. "
                                    "Use arquivos sem credenciais."))
        self.stop_after = QCheckBox("Encerrar a sessão ao terminar a execução")
        self.stop_after.setChecked(True)
        layout.addWidget(self.stop_after)
        self.exec_button = button("Enviar e executar", self._execute, primary=True)
        self.probe_button = button("Verificar hardware NVIDIA", lambda: self._run("probe", self._name()))
        row = QHBoxLayout()
        row.addWidget(self.exec_button)
        row.addWidget(self.probe_button)
        layout.addLayout(row)
        self.abort = button("Interromper e encerrar sessão", self._interrupt)
        layout.addWidget(self.abort, alignment=Qt.AlignLeft)
        self.result = QPlainTextEdit()
        self.result.setReadOnly(True)
        self.result.setAccessibleName("Saída da execução no Colab")
        self.result.setPlaceholderText("A saída remota aparece aqui.")
        layout.addWidget(self.result, 1)
        self._add_tab(page, "Execução")

    def _add_tab(self, page: QWidget, title: str) -> None:
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setWidget(page)
        self.tabs.addTab(scroll, title)

    def _models_tab(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        form = QFormLayout()
        self.model_choice = QComboBox()
        for gpu, details in MODELS.items():
            self.model_choice.addItem(f"{gpu} · {details['label']}", gpu)
        self.model_choice.currentIndexChanged.connect(self._sync_controls)
        form.addRow("Perfil de modelo", self.model_choice)
        self.model_details = text_label("")
        form.addRow(self.model_details)
        self.model_test = button("Testar perfil", lambda: self._run_model(test=True))
        self.model_test.setToolTip("Cria uma VM, executa um pedido de exemplo e encerra a sessão.")
        form.addRow(self.model_test)
        layout.addLayout(form)
        self.model_prompt = QPlainTextEdit()
        self.model_prompt.setAccessibleName("Pedido para o modelo no Colab")
        self.model_prompt.setPlaceholderText("Exemplo: revise os arquivos e proponha um patch com testes.")
        self.model_prompt.setMaximumHeight(120)
        self.model_prompt.textChanged.connect(self._sync_controls)
        layout.addWidget(self.model_prompt)
        files = QHBoxLayout()
        self.model_pick = button("Escolher arquivos", self._pick_model_files)
        self.model_clear = button("Remover anexos", self._clear_model_files)
        files.addWidget(self.model_pick)
        files.addWidget(self.model_clear)
        layout.addLayout(files)
        self.model_attachments = text_label("Anexos opcionais em UTF-8.")
        layout.addWidget(self.model_attachments)
        self.model_keep = QCheckBox("Manter a nova VM ativa após receber a resposta")
        layout.addWidget(self.model_keep)
        row = QHBoxLayout()
        self.model_run = button("Executar modelo", self._run_model, primary=True)
        self.model_cancel = button("Cancelar e encerrar VM", self._cancel_model)
        self.model_save = button("Salvar resposta", self._save_model_answer)
        for control in (self.model_run, self.model_cancel, self.model_save):
            row.addWidget(control)
        layout.addLayout(row)
        self.model_answer = QPlainTextEdit()
        self.model_answer.setReadOnly(True)
        self.model_answer.setAccessibleName("Resposta do modelo no Colab")
        self.model_answer.setPlaceholderText("A resposta do modelo aparece aqui.")
        layout.addWidget(self.model_answer, 1)
        self._add_tab(page, "Modelos")

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        returning = self.hidden_for_tray
        self.hidden_for_tray = False
        self.lease_timer.start()
        if not returning:
            self.login_at = desktop_login_at()
            self._run("status")
        self._update_clock()

    def done(self, result: int) -> None:
        if self.command in {"login", "cancel-login"}:
            self._cancel_login()
        self._update_clock()
        if self.tray.isVisible() and (self.clock_active or self.command in TIMED_COMMANDS):
            self.hidden_for_tray = True
            self.hide()
            return
        self.lease_timer.stop()
        self.tray.hide()
        super().done(result)

    def _open_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _tray_clicked(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason == QSystemTrayIcon.Trigger:
            self._open_from_tray()

    def _update_clock(self) -> None:
        try:
            clock = usage_clock(self.login_at, int(time.time()))
        except (OSError, ValueError, sqlite3.Error):
            return  # Keep the last sample while a local state change is in progress.
        self.clock_active = bool(clock["running"])
        live = " · ".join(
            f"{vm['gpu']} {elapsed_text(vm['elapsed'])}" + (" (encerramento a confirmar)" if vm["expired"] else "")
            for vm in clock["running"]
        )
        since = clock["sinceLogin"]
        working = self.command in TIMED_COMMANDS
        if not live:
            live = "Preparando sessão" if working else "Nenhuma VM em execução"
        lines = (f"Em curso · {live}",
                 f"Desde o login do desktop · {elapsed_text(since) if since is not None else 'indisponível'}",
                 f"Total registrado · {elapsed_text(clock['total'])}")
        self.clock_summary.setText("\n".join(lines))
        self.tray.setToolTip("Google Colab\n" + "\n".join(lines))
        for action, label in zip(self.tray_clock_rows, lines):
            action.setText(label)
        self.tray.setVisible(QSystemTrayIcon.isSystemTrayAvailable()
                             and (self.clock_active or working or self.hidden_for_tray))

    def _name(self) -> str:
        return self.sessions.currentData() or ""

    def _run(self, command: str, *args: str, input_text: str | None = None) -> None:
        if self.command:
            return
        self.command = command
        self.output.clear()
        if command == "model":
            self.feedback.setText("Preparando o modelo na VM e executando o pedido. O primeiro download pode levar alguns minutos.")
        elif command not in {"sessions", "usage"}:
            self.feedback.setText("Trabalhando no Colab…")
        if command == "login":
            self.auth_timer.start()
            args = ("--interactive-only",)
        self._sync_controls()
        self.process.start(self.entrypoint, ["ai", "colab", command, *args])
        if input_text is not None:
            self.process.write(input_text.encode("utf-8"))
        if command != "login":
            self.process.closeWriteChannel()

    def _read(self) -> None:
        self.output.extend(self.process.readAllStandardOutput().data())
        if self.command != "login":
            return
        output = self.output.decode(errors="replace")
        if not self.authorization_url and "Enter the authorization code:" in output:
            self.authorization_url = oauth_url(output) or ""
            if self.authorization_url:
                self.usage.setText("Aguardando autorização da conta Google.")
                self.oauth.show()
                self._sync_controls()

    def _open_auth(self) -> None:
        if self.authorization_url:
            QDesktopServices.openUrl(QUrl(self.authorization_url))

    def _send_code(self) -> None:
        code = self.code.text().strip()
        if self.command != "login" or not self.authorization_url or not re.fullmatch(r"[!-~]{1,4096}", code):
            return
        self.code.clear()
        self.authorization_url = ""
        self.oauth.hide()
        self.feedback.setText("Confirmando conexão com o Google…")
        self.process.write((code + "\n").encode())
        self.process.closeWriteChannel()

    def _cancel_login(self) -> None:
        if self.command == "login":
            self.command = "cancel-login"
            self.process.kill()

    def _process_error(self, error: QProcess.ProcessError) -> None:
        if error == QProcess.FailedToStart:
            self._finished(127, QProcess.CrashExit)

    def _finished(self, exit_code: int, _status: QProcess.ExitStatus) -> None:
        self._read()
        command, self.command = self.command, ""
        self.interrupting = False
        output = self.output.decode(errors="replace")
        self.output.clear()
        if command in {"login", "cancel-login"}:
            self.auth_timer.stop()
            self.authorization_url = ""
            self.code.clear()
            self.oauth.hide()
            if command == "cancel-login":
                self.feedback.setText("Conexão cancelada.")
            elif exit_code:
                self.connected = False
                self.usage.setText("Conexão sem verificação. Tente novamente e confira o chaveiro do sistema.")
                self.feedback.setText("O Colab não confirmou o login da conta Google.")
            else:
                self.feedback.setText("Autorização recebida. Verificando acesso e saldo…")
                self._run("usage", "--create-shortcut")
            self._sync_controls()
            return
        try:
            data = json.loads(output)
            if not isinstance(data, dict):
                raise ValueError
        except ValueError:
            data = {"error": "O gerenciador do Colab não respondeu. Atualize para recuperar a sessão."}
        self._apply(command, data)
        self._sync_controls()

    def _apply(self, command: str, data: dict) -> None:
        error = data.get("error")
        if command in {"status", "install"} and not error:
            self.installed = data["installed"]
            self.uv = data["uv"]
            self.watchdog = data["watchdog"]
            self.feedback.setText("Colab CLI disponível." if self.installed else "Prepare o Colab CLI na aba Conta.")
            if self.installed:
                self._run("usage", "--create-shortcut")
            else:
                self.tabs.setCurrentIndex(0)
        elif command == "usage":
            self.connected = not error
            self.usage.setText(error or f"Saldo {data.get('balance')} CU · "
                               f"Consumo da conta {data.get('rate')} CU/h · {data.get('active')} sessões")
            if data.get("code") == "login":
                self.tabs.setCurrentIndex(0)
            self.feedback.setText(error or data.get("shortcutError") or (
                "Atalho Google Colab disponível na Área de trabalho." if data.get("shortcut") else
                "Saldo e consumo consultados no Google Colab."
            ))
            self._run("sessions")
        elif command == "sessions":
            if "leases" in data:
                self._update_sessions(data, select=self.model_session_to_select or None)
            self.model_session_to_select = ""
            if error:
                self.remote_info.setText(error)
        elif command == "model":
            answer = data.get("answer", "")
            self.model_answer.setPlainText(answer)
            message = error or f"Resposta recebida · {data.get('model')} · {data.get('gpu')}."
            if data.get("stopped"):
                message += " VM encerrada."
            else:
                self.model_session_to_select = data.get("name", "")
            if data.get("cleanupError"):
                message += f" {data['cleanupError']}"
            self.feedback.setText(message)
            if data.get("code") == "login":
                self.connected = False
                self.tabs.setCurrentIndex(0)
            self._run("sessions")
        elif command in {"exec", "probe"}:
            self.result.setPlainText(data.get("output", ""))
            self.feedback.setText(" ".join(filter(None, (error, data.get("cleanupError")))) or (
                "O Colab retornou erro na execução." if data.get("exit") else
                "Execução concluída. Sessão encerrada." if data.get("stopped") else "Execução concluída."
            ))
            if error and data.get("stopped"):
                self.feedback.setText(f"{self.feedback.text()} Sessão encerrada.")
            if data.get("code") == "login":
                self.connected = False
            self._run("sessions")
        elif error:
            self.feedback.setText(error)
            if data.get("code") == "login":
                self.connected = False
                self.tabs.setCurrentIndex(0)
            if command in {"start", "stop"}:
                self._run("sessions")
        elif command in {"start", "stop", "acknowledge"}:
            self.feedback.setText({"start": "VM criada. Abra o console para digitar comandos ou envie um arquivo pela aba Execução.",
                                   "stop": "Sessão encerrada.", "acknowledge": "Registro local descartado."}[command])
            self._update_sessions({"leases": self.leases.values(), "remote": self.remote},
                                  select=data.get("name") if command == "start" else None,
                                  added=data if command == "start" else None)
            self._run("sessions")
        elif command == "session":
            state = {"IDLE": "ociosa", "BUSY": "em execução", "READY": "pronta"}.get(data.get("status"),
                                                                                      "sem estado informado")
            self.feedback.setText(f"{data['hardware']} · {data['shape']} · {state}")

    def _update_sessions(self, data: dict, *, select: str | None = None, added: dict | None = None) -> None:
        selected = select or self._name()
        self.leases = {lease["name"]: lease for lease in data["leases"]}
        if added:
            self.leases[added["name"]] = added
        self.remote = data["remote"]
        self.sessions.blockSignals(True)
        self.sessions.clear()
        if not self.leases:
            self.sessions.addItem("Nenhuma sessão PhaseZero")
        for name, lease in self.leases.items():
            self.sessions.addItem(f"{name} · {lease['gpu']}", name)
        self.sessions.setCurrentIndex(max(0, self.sessions.findData(selected)))
        self.sessions.blockSignals(False)
        self.remote_list.clear()
        self.remote_list.setVisible(bool(self.remote))
        self.web_sessions.hide()
        if self.remote is not None:
            outside = sum(row["name"] not in self.leases for row in self.remote)
            total = len(self.remote)
            summary = {0: "Nenhuma sessão ativa na conta.", 1: "1 sessão ativa na conta."}.get(
                total, f"{total} sessões ativas na conta.")
            if outside:
                summary += " Para sessões sem controle local, use Ambiente de execução → Gerenciar sessões no Colab."
                self.web_sessions.show()
            self.remote_info.setText(summary)
            for row in self.remote:
                name = row["name"] if row["name"] != "?" else "Sessão sem nome local"
                self.remote_list.addItem(f"{name} · {row['hardware']} · {row['shape']}")

    def _sync_controls(self) -> None:
        busy = bool(self.command)
        lease = self.leases.get(self._name())
        ready = bool(lease and lease["state"] == "ready")
        within_deadline = bool(ready and lease["deadline"] > time.time())
        unseen = self.remote is not None and all(row["name"] != self._name() for row in self.remote)
        live = within_deadline and not unseen
        self.setup.setText(
            "Colab CLI instalado. O login usa a autorização do Google e o chaveiro do sistema."
            if self.installed else
            "Instale o Colab CLI em seu usuário com uv." if self.uv else
            "Instale o gerenciador uv pelo guia oficial. Depois, clique em Atualizar conta.")
        self.install_button.setVisible(not self.installed)
        self.install_button.setEnabled(not busy and self.uv)
        self.uv_help.setVisible(not self.uv and not self.installed)
        self.login_button.setEnabled(self.installed and not busy)
        self.refresh_button.setEnabled(not busy)
        self.list_button.setEnabled(self.installed and not busy)
        self.start_button.setEnabled(not busy and self.watchdog and self.connected and self.consent.isChecked())
        self.console_button.setEnabled(not busy and live)
        self.status_button.setEnabled(not busy and ready)
        self.stop_button.setEnabled(not busy and bool(lease))
        self.acknowledge.setVisible(bool(lease and lease["state"] != "ready"))
        self.acknowledge.setEnabled(not busy)
        self.exec_button.setEnabled(not busy and live and bool(self.file.text().strip()))
        self.probe_button.setEnabled(not busy and live and lease["gpu"] != "CPU")
        model_gpu = self.model_choice.currentData()
        model = MODELS[model_gpu]
        reuse = live and lease["gpu"] == model_gpu
        size = f'{(model["bytes"] + ENGINE_BYTES) / 10**9:.1f}'.replace(".", ",")
        source = "Usará a sessão selecionada." if reuse else f"Nova VM · prazo de {self.minutes.value()} min."
        self.model_details.setText(f"Primeiro download na VM · cerca de {size} GB. {source}")
        self.model_run.setEnabled(not busy and self.connected and bool(self.model_prompt.toPlainText().strip())
                                  and (reuse or self.watchdog))
        self.model_test.setEnabled(not busy and self.connected and self.watchdog)
        self.model_keep.setEnabled(not busy and not reuse)
        self.model_choice.setEnabled(not busy)
        self.model_pick.setEnabled(not busy)
        self.model_clear.setEnabled(not busy and bool(self.model_files))
        self.model_save.setEnabled(not busy and bool(self.model_answer.toPlainText()))
        self.model_cancel.setVisible(self.command == "model")
        self.model_cancel.setEnabled(not self.interrupting)
        self.abort.setVisible(self.command in {"exec", "probe"})
        self.abort.setEnabled(not self.interrupting)
        self.target.setText(f"Sessão selecionada  {self._name()}" if lease else "Escolha uma sessão na aba Sessões.")
        if lease:
            end = datetime.fromtimestamp(lease["deadline"]).strftime("%H:%M")
            if not ready:
                state = "Alocação sem confirmação. Confira Gerenciar sessões no Colab."
            elif not within_deadline:
                state = "Prazo atingido. Atualize para verificar ou tente encerrar."
            elif unseen:
                state = "O Colab não listou esta sessão. Verifique o estado."
            else:
                state = f"Encerramento automático previsto para {end}."
        elif not self.watchdog:
            state = "Para criar sessões, use uma sessão Linux com systemd de usuário ativo."
        elif not self.connected:
            state = "Conecte a conta Google na aba Conta para criar uma sessão."
        else:
            state = "Escolha CPU ou GPU. A disponibilidade depende da conta e da capacidade do Colab."
        self.session_info.setText(state)

    def _start(self) -> None:
        if not self.start_button.isEnabled():
            return
        self.consent.setChecked(False)
        self._run("start", "--name", self.label.text().strip(), "--gpu", self.gpu.currentText(),
                  "--minutes", str(self.minutes.value()), "--allow-usage")

    def _install(self) -> None:
        if QMessageBox.question(self, "Instalar Colab CLI",
                                f"Instalar {PACKAGE} do PyPI no seu usuário, com uv?"
                                ) == QMessageBox.Yes:
            self._run("install")

    def _open_console(self) -> None:
        if not self.console_button.isEnabled():
            return
        name = self._name()
        command = [self.entrypoint, "ai", "colab", "console", name]
        title = f"Google Colab · {name}"
        terminals = (("konsole", ["--separate", "--hold", "-p", f"tabtitle={title}", "-e"]),
                     ("gnome-terminal", ["--title", title, "--"]),
                     ("xterm", ["-hold", "-T", title, "-e"]))
        for program, arguments in terminals:
            started, _pid = QProcess.startDetached(program, [*arguments, *command])
            if started:
                self.feedback.setText("Console aberto. Use Python ou prefixe um comando Bash com !.")
                return
        self.feedback.setText("Terminal gráfico indisponível. Use o comando pz ai colab console com o nome da sessão.")

    def _stop(self) -> None:
        name = self._name()
        if name and QMessageBox.question(self, "Encerrar sessão", "A VM e os dados temporários nela serão removidos. "
                                         "Encerrar a sessão selecionada?") == QMessageBox.Yes:
            self._run("stop", name)

    def _acknowledge(self) -> None:
        if QMessageBox.question(self, "Conferir no Colab",
                                "Você confirmou em Gerenciar sessões que a solicitação não deixou uma VM ativa?"
                                ) == QMessageBox.Yes:
            self._run("acknowledge", self._name())

    def _pick_file(self) -> None:
        initial = self.file.text() or QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
        path, _ = QFileDialog.getOpenFileName(self, "Escolher arquivo para o Colab", initial,
                                             "Arquivos executáveis (*.py *.ipynb *.sh)")
        if path:
            self.file.setText(path)

    def _execute(self) -> None:
        args = ["--stop-after"] if self.stop_after.isChecked() else []
        self.result.clear()
        self._run("exec", self._name(), "--file", str(Path(self.file.text().strip()).absolute()), *args)

    def _pick_model_files(self) -> None:
        initial = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
        files, _ = QFileDialog.getOpenFileNames(self, "Escolher arquivos de texto para o modelo", initial)
        if files:
            self.model_files = files
            self.model_attachments.setText(", ".join(Path(file).name for file in files))
            self._sync_controls()

    def _clear_model_files(self) -> None:
        self.model_files.clear()
        self.model_attachments.setText("Anexos opcionais em UTF-8.")
        self._sync_controls()

    def _run_model(self, *, test: bool = False) -> None:
        if not (self.model_test if test else self.model_run).isEnabled():
            return
        gpu = self.model_choice.currentData()
        name = self._name()
        lease = self.leases.get(name)
        visible = self.remote is None or any(row["name"] == name for row in self.remote)
        reuse = (not test and lease and lease["gpu"] == gpu and lease["state"] == "ready"
                 and lease["deadline"] > time.time() and visible)
        create = f"Criar uma VM {gpu} por até {self.minutes.value()} min"
        description = "Usar a VM selecionada" if reuse else create
        details = ("A VM vai baixar o modelo, responder a um pedido de exemplo e encerrar."
                   if test else "O pedido e os anexos escolhidos serão enviados ao Colab.")
        action = f"{description}. O uso pode consumir Compute Units. {details}"
        if QMessageBox.question(self, "Executar modelo no Google Colab", action,
                                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
            return
        args = ["--gpu", gpu, "--allow-usage", "--minutes", str(self.minutes.value())]
        if reuse:
            args += ["--session", name]
        elif not test and self.model_keep.isChecked():
            args += ["--keep"]
        if not test:
            for filename in self.model_files:
                args += ["--file", filename]
        prompt = MODEL_TEST_PROMPT if test else self.model_prompt.toPlainText()
        self.model_answer.clear()
        self._run("model", *args, input_text=prompt)

    def _cancel_model(self) -> None:
        if self.command == "model" and not self.interrupting:
            self.interrupting = True
            self.feedback.setText("Cancelando o trabalho e encerrando a VM…")
            self._sync_controls()
            self.process.terminate()

    def _save_model_answer(self) -> None:
        filename, _ = QFileDialog.getSaveFileName(self, "Salvar resposta no Deck", "resposta-colab.md",
                                                  "Markdown (*.md);;Texto (*.txt)")
        if filename:
            content = self.model_answer.toPlainText().encode("utf-8")
            target = QSaveFile(filename)
            if not target.open(QIODevice.WriteOnly) or target.write(content) != len(content) or not target.commit():
                self.feedback.setText("Não foi possível salvar a resposta no arquivo escolhido.")
            else:
                self.feedback.setText("Resposta salva no arquivo escolhido.")

    def _interrupt(self) -> None:
        if self.command in {"exec", "probe"} and not self.interrupting:
            self.interrupting = True
            self.feedback.setText("Interrompendo a execução e encerrando a sessão…")
            self._sync_controls()
            self.process.terminate()
