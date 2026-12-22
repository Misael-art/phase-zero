from __future__ import annotations

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QBoxLayout, QFrame, QLabel, QPushButton, QVBoxLayout

from ..widgets import SectionHeader


APP_ID = "app.antigravity"
STATUS_ID = "ai.desktop.antigravity.status"
INSTALL_ID = "ai.desktop.antigravity.install"
CONFIGURE_ID = "ai.desktop.antigravity.configure"


class AntigravityJourney(QFrame):
    action_requested = Signal(str)
    refresh_requested = Signal()
    launch_requested = Signal()
    memory_requested = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("settingsCard")
        self.setProperty("cardRole", "antigravityJourney")
        self._route = ""
        self._url = QUrl()
        self.archive = ""
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(16, 14, 16, 14)
        self._layout.setSpacing(8)
        self._layout.addWidget(SectionHeader(
            "Usar o Antigravity",
            "Instale o aplicativo oficial do Google e conecte a memória deste computador.",
        ))
        self.state = self._add_label("serviceState")
        self.memory = self._add_label("settingValue")
        self.detail = self._add_label("cardDescription")
        self._actions = QBoxLayout(QBoxLayout.TopToBottom)
        self._actions.setSpacing(8)
        self._layout.addLayout(self._actions)
        self.primary = self._add_button("", "primaryButton", self._activate)
        self.choose = self._add_button("Já tenho o pacote…", "secondaryButton",
                                       lambda: self.action_requested.emit(INSTALL_ID))
        self.memory_link = self._add_button("Ver ai-memory", "secondaryButton", self.memory_requested.emit)
        self.refresh = self._add_button("Atualizar estado", "secondaryButton", self.refresh_requested.emit)
        self._actions.addStretch()
        self.guide = self._add_label("cardDescription")
        self.guide.setText(
            "Entre com a conta Google no aplicativo. Para registrar a memória no projeto certo, "
            "inicie a conversa a partir do projeto em modo Local."
        )
        self.render()

    def _add_label(self, name: str) -> QLabel:
        label = QLabel()
        label.setObjectName(name)
        label.setTextFormat(Qt.PlainText)
        label.setWordWrap(True)
        self._layout.addWidget(label)
        return label

    def _add_button(self, title: str, style: str, callback) -> QPushButton:
        button = QPushButton(title)
        button.setObjectName(style)
        button.clicked.connect(callback)
        self._actions.addWidget(button, 0, Qt.AlignLeft)
        return button

    def resizeEvent(self, event) -> None:  # noqa: N802 (Qt override)
        super().resizeEvent(event)
        self._arrange_actions()

    def _arrange_actions(self) -> None:
        buttons = (self.primary, self.choose, self.memory_link, self.refresh)
        widths = [button.sizeHint().width() for button in buttons if not button.isHidden()]
        margins = self._layout.contentsMargins()
        available = self.contentsRect().width() - margins.left() - margins.right()
        horizontal = sum(widths) + self._actions.spacing() * max(0, len(widths) - 1) <= available
        self._actions.setDirection(QBoxLayout.LeftToRight if horizontal else QBoxLayout.TopToBottom)

    def _set_detail(self, text: str) -> None:
        self.detail.setText(text)
        self.detail.setVisible(bool(text))

    def _set_state(self, text: str, tone: str) -> None:
        self.state.setText(text)
        self.state.setProperty("state", tone)
        self.state.style().unpolish(self.state)
        self.state.style().polish(self.state)

    def _set_primary(self, title: str, route: str) -> None:
        self._route = route
        self.primary.setText(title)
        self.primary.setEnabled(bool(route))

    def _activate(self) -> None:
        if self._route == "download":
            if QDesktopServices.openUrl(self._url):
                self._set_detail("Ao terminar o download, selecione o pacote ou clique em Atualizar estado.")
            else:
                self._set_detail("O navegador não abriu. Tente novamente ou selecione o pacote já baixado.")
        elif self._route == "launch":
            self.launch_requested.emit()
        elif self._route == "memory":
            self.memory_requested.emit()
        elif self._route == "refresh":
            self.refresh_requested.emit()
        elif self._route:
            self.action_requested.emit(self._route)

    def render(self, payload: object = None, *, failed: bool = False, can_open: bool = False) -> None:
        self.archive = ""
        self._url = QUrl()
        self.choose.hide()
        self.memory_link.hide()
        self.memory_link.setText("Ver ai-memory")
        self.refresh.hide()
        self.guide.hide()
        self.memory.clear()
        self.memory.hide()
        self._set_detail("")
        if not isinstance(payload, dict) or payload.get("hasStatus") is not True:
            self._set_state("Estado indisponível" if failed else "Verificando aplicativo e memória…",
                            "warning" if failed else "info")
            self._set_primary("Tentar novamente" if failed else "Verificando…", "refresh" if failed else "")
            self._arrange_actions()
            return

        installation = payload.get("installationState")
        memory = payload.get("memory") if isinstance(payload.get("memory"), dict) else {}
        memory_missing = memory.get("available") is False
        if installation == "absent":
            package = payload.get("package")
            if not isinstance(package, dict):
                self._set_state("Pacote oficial indisponível para este computador", "warning")
                self._set_primary("Atualizar estado", "refresh")
                return
            version = package.get("version") or ""
            self.archive = str(package.get("archive") or "")
            size = package.get("sizeBytes")
            size_label = f" · {size / 1_000_000:.0f} MB" if isinstance(size, int) else ""
            self._set_state(f"Instalação pendente · versão {version}{size_label}", "info")
            if package.get("archiveState") == "available":
                self._set_detail("Pacote encontrado na pasta de downloads. A integridade será conferida na importação.")
                if memory_missing:
                    self._set_primary("Preparar ai-memory", "memory")
                else:
                    self._set_primary("Importar e instalar", INSTALL_ID)
            else:
                self._url = QUrl(str(package.get("url") or ""))
                official = (
                    self._url.isValid() and self._url.scheme() == "https"
                    and self._url.host() == "storage.googleapis.com"
                    and self._url.path().startswith("/antigravity-public/antigravity-hub/")
                )
                self._set_detail(
                    "O pacote na pasta de downloads está incompleto. Termine o download ou selecione o arquivo completo."
                    if package.get("archiveState") == "incomplete" else
                    "Baixe pelo navegador. Depois, volte aqui para importar o arquivo compactado."
                )
                self._set_primary("Baixar pacote oficial" if official else "Selecionar pacote…",
                                  "download" if official else INSTALL_ID)
                self.choose.setVisible(official and not memory_missing)
                if memory_missing:
                    self.memory_link.setText("Preparar ai-memory")
                    self.memory_link.show()
            if memory_missing:
                self.memory.setText("ai-memory · prepare a memória para conectar durante a instalação")
                self.memory.show()
            self.refresh.show()
            self._arrange_actions()
            return

        if installation != "present":
            self.render(failed=True)
            return
        version = f" · versão {payload['version']}" if payload.get("version") else ""
        external = payload.get("origin") == "external"
        self._set_state(("Instalado fora do PhaseZero" if external else "Instalado neste computador") + version, "success")
        self.memory.show()
        self.refresh.show()
        self.guide.show()
        configured = memory.get("mcpConfigured") is True and memory.get("hooksConfigured") is True
        if memory_missing:
            self.memory.setText("ai-memory · instalação pendente")
            self._set_primary("Preparar ai-memory", "memory")
        elif not configured:
            self.memory.setText("ai-memory · conexão e hooks pendentes")
            self._set_primary("Configurar ai-memory", CONFIGURE_ID)
        elif not external and payload.get("launcher") is False:
            self.memory.setText("ai-memory · integração configurada")
            self._set_primary("Reparar atalho", INSTALL_ID)
        else:
            self.memory.setText(
                "ai-memory · MCP e hooks configurados · serviço acessível"
                if memory.get("serverReachable") else "ai-memory · MCP e hooks configurados · serviço indisponível"
            )
            self._set_primary("Abrir Antigravity" if can_open else "Atualizar estado",
                              "launch" if can_open else "refresh")
            self.refresh.setVisible(can_open)
            if memory.get("serverReachable") is False:
                self.memory_link.show()
            if not can_open:
                self._set_detail("Abra o Antigravity pelo menu do sistema.")
        self._arrange_actions()

    def show_launch_error(self) -> None:
        self._set_detail("O atalho do aplicativo deixou de estar disponível. Atualize o estado e tente novamente.")
