"""Account-scoped Codex actions inside Contas e conexões."""
from __future__ import annotations

import sys
import json
import re
from xml.etree import ElementTree

from PySide6.QtCore import Signal, Qt, QTimer, QSignalBlocker, QUrl
from PySide6.QtGui import QPixmap, QPainter, QColor, QIcon, QPainterPath, QLinearGradient, QPalette, QDesktopServices
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout,
    QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget, QScrollArea,
)

from linux.ai.codex_profiles import COLORS, DOT_HOME_URL, DOT_SHORTCUT_NAME, WEB_COLORS, CodexProfiles, ProfileError
from linux.ai.chatgpt_web_bridge import PLAN_MCP_CAPABILITY, PLAN_SOURCE
from .models import ActionParameter, ActionSpec


def _icon_pixmap(svg: str, size: int = 44) -> QPixmap:
    """Render our polygon/gradient asset with QtGui, also on minimal Arch.

    QtSvg is optional in distro PySide6 packages. This deliberately supports
    the fixed account asset's M/Z contours, not arbitrary downloaded SVG.
    """
    document = ElementTree.fromstring(svg)
    namespace = '{http://www.w3.org/2000/svg}'
    shape = document.find(namespace + 'path')
    path = QPainterPath()
    path.setFillRule(Qt.OddEvenFill)
    for contour in re.findall(r'M([^Z]+)Z', shape.attrib['d']):
        points = [tuple(float(value) for value in point.split(',')) for point in contour.split()]
        path.moveTo(*points[0])
        for point in points[1:]:
            path.lineTo(*point)
        path.closeSubpath()
    bounds = path.boundingRect()
    gradient = QLinearGradient(bounds.topLeft(), bounds.bottomLeft())
    stops = document.findall('.//' + namespace + 'stop')
    gradient.setColorAt(0, QColor(stops[0].attrib['stop-color']))
    gradient.setColorAt(1, QColor(stops[-1].attrib['stop-color']))
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    _, _, width, height = (float(value) for value in document.attrib['viewBox'].split())
    painter.scale(size / width, size / height)
    painter.fillPath(path, gradient)
    painter.end()
    return pixmap


class CodexProfileDialog(QDialog):
    def __init__(self, parent=None, row: dict | None = None, *, unavailable=()):
        super().__init__(parent)
        self.setObjectName("codexProfileDialog")
        self.setWindowTitle("Identificar conta Codex" if row else "Adicionar conta Codex")
        layout = QVBoxLayout(self)
        note = QLabel("Escolha um apelido e uma cor. Depois abra Desktop e entre na conta desejada. "
                      "Login fica salvo neste perfil; cada conta tem seu próprio ID. "
                      "Web recebe cor exclusiva, diferente da janela nativa e das outras contas.")
        note.setWordWrap(True)
        layout.addWidget(note)
        form = QFormLayout()
        self.label = QLineEdit((row or {}).get("label", ""))
        self.label.setMaxLength(60)
        self.label.setObjectName("codexProfileLabel")
        self.color = QComboBox()
        self.color.setObjectName("codexProfileColor")
        for color in COLORS:
            if row and row['id'] == 'current' and color != 'azul':
                continue
            if color in unavailable and color != (row or {}).get('color'):
                continue
            swatch = QPixmap(20, 20)
            swatch.fill(QColor(COLORS[color]))
            self.color.addItem(QIcon(swatch), color.title(), color)
        self.color.setCurrentIndex(max(0, self.color.findData((row or {}).get("color"))))
        if row and row['id'] == 'current':
            self.color.setEnabled(False)
        form.addRow("Apelido da conta", self.label)
        form.addRow("Cor", self.color)
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)


class DotAccessPanel(QWidget):
    def __init__(self, parent=None, *, manager=None):
        super().__init__(parent)
        self.setObjectName("dotAccessPanel")
        self.manager = manager if manager is not None else CodexProfiles()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        heading = QLabel("Dot · Computador na nuvem")
        heading.setObjectName("cardTitle")
        layout.addWidget(heading)
        details = QLabel("No ChatGPT, abra o perfil do Dot e vá a Computadores para visualizar a máquina.")
        details.setWordWrap(True)
        layout.addWidget(details)
        self.status = QLabel()
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        self.status.setObjectName("dotAccessStatus")
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        self.open_button = QPushButton()
        self.open_button.setObjectName("openDot")
        self.open_button.clicked.connect(self.open_dot)
        actions.addWidget(self.open_button)
        self.save_button = QPushButton()
        self.save_button.setObjectName("saveDotShortcut")
        self.save_button.clicked.connect(self.edit_shortcut)
        actions.addWidget(self.save_button)
        actions.addStretch()
        layout.addLayout(actions)
        self.refresh()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def refresh(self):
        self.has_shortcut = False
        try:
            self.has_shortcut = self.manager.dot_conversation() is not None
            self.status.setText("Atalho disponível na Área de trabalho." if self.has_shortcut
                                else "Adicione o endereço privado do Mem para criar o atalho.")
            self.save_button.setEnabled(True)
        except (ProfileError, OSError) as error:
            self.status.setText(str(error))
            self.save_button.setEnabled(False)
        self.open_button.setText("Abrir conversa" if self.has_shortcut else "Abrir Dot no ChatGPT")
        self.save_button.setText("Atualizar atalho" if self.has_shortcut else "Criar atalho")

    def open_dot(self):
        url = DOT_HOME_URL
        if self.has_shortcut:
            try:
                url = self.manager.dot_conversation()
            except (ProfileError, OSError) as error:
                self.status.setText(str(error))
                return
        if not url:
            self.refresh()
        elif not QDesktopServices.openUrl(QUrl(url)):
            self.status.setText("Não foi possível abrir o navegador padrão.")

    def edit_shortcut(self):
        dialog = QDialog(self)
        dialog.setWindowTitle(DOT_SHORTCUT_NAME)
        layout = QVBoxLayout(dialog)
        hint = QLabel("Cole o endereço da conversa privada que você abriu no ChatGPT. "
                      "O atalho usa a sessão do navegador padrão.")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        field = QLineEdit()
        field.setObjectName("dotConversationUrl")
        field.setMaxLength(1024)
        field.setAccessibleName("Endereço privado da conversa")
        field.setPlaceholderText("https://chatgpt.com/dots/…")
        layout.addWidget(field)
        error_label = QLabel()
        error_label.setTextFormat(Qt.PlainText)
        error_label.setWordWrap(True)
        layout.addWidget(error_label)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        layout.addWidget(buttons)

        def save():
            try:
                self.manager.save_dot_shortcut(field.text())
            except (ProfileError, OSError) as error:
                error_label.setText(str(error))
                field.setFocus()
                return
            dialog.accept()

        buttons.accepted.connect(save)
        buttons.rejected.connect(dialog.reject)
        field.setFocus()
        if dialog.exec() == QDialog.Accepted:
            self.refresh()
        dialog.deleteLater()


class CodexProfilesPanel(QWidget):
    action_requested = Signal(object)

    def __init__(self, runner, *, hidden: bool, parent=None):
        super().__init__(parent)
        self.setObjectName("codexProfilesPanel")
        self.hidden = hidden
        self._pending_metadata = {}
        self.manager = CodexProfiles()
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        title = QLabel("Contas Codex · Desktop, CLI e Web")
        title.setObjectName("codexProfilesHeading")
        self._layout.addWidget(title)
        note = QLabel("Adicione uma conta, abra Desktop e faça login uma vez. Perfis podem funcionar "
                      "ao mesmo tempo. Web Desktop usa ChatGPT Web experimental, com login próprio na mesma conta. "
                      "Navegador abre Codex no site. Não há alternância automática de contas.")
        note.setWordWrap(True)
        self._layout.addWidget(note)
        if sys.platform == "linux":
            self._layout.addWidget(DotAccessPanel(self, manager=self.manager))
        actions = QHBoxLayout()
        add = QPushButton("＋ Adicionar conta Codex")
        add.setObjectName("addCodexProfile")
        add.clicked.connect(self.add_profile)
        actions.addWidget(add)
        refresh = QPushButton("Atualizar perfis")
        refresh.setObjectName("refreshCodexProfiles")
        refresh.clicked.connect(self.refresh)
        actions.addWidget(refresh)
        actions.addStretch()
        self._layout.addLayout(actions)
        organize = QPushButton('Organizar ícones e menu Codex')
        organize.setObjectName('organizeCodexMenu')
        organize.clicked.connect(lambda: self._request('Organizar menu Codex', ('organize',), mutable=True,
                                  impact='Padroniza nomes/ícones, sincroniza Aparência por cor e oculta entradas Codex antigas; preserva instalação padrão e sessões.'))
        self._layout.addWidget(organize)
        cleanup = QPushButton("Limpar instalações personalizadas")
        cleanup.setObjectName("clearCustomCodexProfiles")
        cleanup.setToolTip("Exclui todos os perfis personalizados. Codex padrão e seu Web são preservados.")
        cleanup.clicked.connect(lambda: self.remove_profiles())
        self._layout.addWidget(cleanup)
        self.cleanup = cleanup
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setObjectName("codexProfilesStatus")
        self._layout.addWidget(self.status)
        self.cards = QVBoxLayout()
        self._layout.addLayout(self.cards)
        self._runner = runner
        runner.completed.connect(self._completed)
        self.refresh()

    def set_hidden(self, hidden: bool):
        self.hidden = hidden
        self.refresh()

    def _request(self, title: str, args: tuple[str, ...], *, mutable=False, metadata=None,
                 impact=None, parameters=(), preview=None, guide="", links=(), timeout=0):
        if metadata is not None:
            self._pending_metadata = {"codex_metadata": json.dumps(metadata)}
        action = ActionSpec(
            id=f"ai.codex-profiles.{args[0]}", category="Contas e conexões", title=title,
            description=("Limpa instalações personalizadas; instalação padrão e seu Web são protegidos."
                         if args[0] == "remove" else
                         "Opera somente no ID de perfil selecionado; credenciais permanecem no Codex."),
            args=("ai", "codex-profiles", "--redacted", *args), icon="system-users", mutable=mutable,
            preview_args=(("ai", "codex-profiles", "--redacted", *preview) if preview else
                          ("ai", "codex-profiles", "--redacted", *args, "--dry-run")
                          if args[0] in {"remove", "organize"} else
                          ("ai", "codex-profiles", "--redacted", "list")) if mutable else None,
            stdin_parameter="codex_metadata" if metadata is not None else "",
            impact=impact or "Cria ou atualiza perfil local. Não copia sessões nem autentica outra conta.",
            parameters=parameters, guide=guide, links=links, timeout_s=timeout,
        )
        self.action_requested.emit(action)

    def _compare_activity(self, profile):
        from datetime import datetime

        dialog = QDialog(self)
        dialog.setWindowTitle("Atividade local deste perfil")
        layout = QVBoxLayout(dialog)
        note = QLabel("Deixe esta janela aberta. Depois de usar o Codex, atualize para ver quantas "
                      "conversas registraram novos tokens neste computador. A cota da conta é agregada "
                      "e pode incluir outros dispositivos.")
        note.setWordWrap(True)
        layout.addWidget(note)
        summary = QLabel()
        summary.setObjectName("codexActivitySummary")
        summary.setTextFormat(Qt.PlainText)
        summary.setWordWrap(True)
        layout.addWidget(summary)
        result = {}
        for name in ("Codex instalado", "Codex Web"):
            label = QLabel()
            label.setTextFormat(Qt.PlainText)
            label.setWordWrap(True)
            layout.addWidget(label)
            result[name] = label
        buttons = QDialogButtonBox()
        update = buttons.addButton("Atualizar", QDialogButtonBox.ActionRole)
        update.setObjectName("codexActivityUpdate")
        buttons.addButton("Fechar", QDialogButtonBox.RejectRole)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        baseline = {}
        start = datetime.now().strftime("%H:%M:%S")

        def measure():
            try:
                current = self.manager.local_activity(profile)
            except (ProfileError, OSError):
                current = {}
            end = datetime.now().strftime("%H:%M:%S")
            summary.setText(f"Desde {start} · leitura às {end}")
            for name, label in result.items():
                counts = current.get(name)
                if counts is None:
                    text = "contadores indisponíveis"
                elif name not in baseline:
                    baseline[name] = counts
                    text = f"medição iniciada às {end}"
                else:
                    previous = baseline[name]
                    active = sum(n > previous.get(key, 0) for key, n in counts.items())
                    text = "1 conversa com atividade" if active == 1 else f"{active} conversas com atividade"
                label.setText(f"{name} · {text}")

        update.clicked.connect(measure)
        measure()
        dialog.resize(450, dialog.sizeHint().height())
        dialog.exec()
        dialog.deleteLater()

    def _web_actions(self, layout, row, desktop_installed):
        web = row["web"]
        if web.get("stateUnreadable"):
            label = QLabel("Estado Web ilegível. Restaure o backup desta conta para continuar.")
            label.setWordWrap(True)
            layout.addWidget(label)
            return
        if not web["supported"] or not row["webAccess"]["enabled"]:
            return
        profile = row["id"]
        plan = web["package"]
        archive = ("web-archive", profile)
        tools = ("web-tools", profile)
        connection = (*tools, "--action", "status")
        checked = web["lastToolTest"] or {}
        mode = "Full" if web["desiredMode"] == "full" else "Somente Web"
        available = web["packageAvailable"] or web["downloadAvailable"]
        if web["configured"]:
            models = web.get("visibleModels") or []
            catalog = (f"{len(models)} modelos Web no catálogo local" if models else
                       "Catálogo local ainda vazio")
            if models and all("luna" in model.lower() for model in models):
                catalog = "Só Luna no catálogo local. Confira o login e atualize os modelos"
            detail = f"{mode} · {catalog}."
            if mode == "Full":
                detail += (" Leitura confirmada no último teste." if checked.get("ok") else
                           " Último teste de leitura falhou." if checked else " Leitura ainda sem teste.")
                if web.get("temporaryChats") is True:
                    detail += " Conversas temporárias podem ocultar o conector."
            if web.get("lastWebDelivery"):
                detail += "\n" + web["lastWebDelivery"]
        else:
            detail = f"{mode} · AppImage {plan['version']}. " + (
                "Pacote local disponível para conferência." if web["packageAvailable"] else
                "AppImage em Downloads. A preparação confere e importa o arquivo."
                if web["downloadAvailable"] else
                "Baixe o AppImage em Downloads ou selecione o arquivo em outra pasta.")
        if not desktop_installed:
            detail += " Launcher isolado indisponível para abrir o Desktop Web."
        if web["mode"] == "browser-only" and mode == "Full":
            detail += " Abra Configuração e conecte o Full."
        label = QLabel(detail)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        layout.addWidget(label)
        permissions = QGridLayout()
        grid = QGridLayout()
        settings = QWidget()
        settings_grid = QGridLayout(settings)
        settings_grid.setContentsMargins(0, 0, 0, 0)
        everyday = {"codexProfileWeb", "codexProfileWebToolsStatus",
                    "codexProfileWebRefresh", "codexProfileWebToolsTest"}

        def action(label, name, args, *, enabled=True, primary=False, **options):
            button = QPushButton(label)
            button.setObjectName("primaryButton" if primary else name)
            button.setProperty("webRole", name)
            button.setProperty("profileId", profile)
            button.setEnabled(enabled)
            button.clicked.connect(lambda: self._request(label, args, **options))
            if name in {"codexProfileWebWrite", "codexProfileWebRead"}:
                permissions.addWidget(button, 0, 1)
                return
            target = settings_grid if web["configured"] and name not in everyday else grid
            position = target.count()
            target.addWidget(button, position // 2, position % 2)

        if not web["optIn"]:
            action("Ativar integração Web", "codexProfileWebOptIn",
                   ("web-opt-in", profile, "--acknowledge-web-risks"),
                   primary=True, mutable=True, preview=(*archive, "plan"),
                   guide="Integração experimental e não oficial. O AppImage não tem assinatura de plataforma. "
                         "Processos do mesmo usuário têm acesso à porta local. Limites da conta continuam valendo.",
                   impact="Registra o aceite da integração para esta conta.")
        action("Baixar / importar AppImage", "codexProfileWebImport", (*archive, "import", "--file", "{input}"),
               primary=web["optIn"] and not available, mutable=True,
               preview=(*archive, "plan", "--file", "{input}"),
               parameters=(ActionParameter("input", "AppImage baixado", "file"),),
               guide=f"Baixe a versão {plan['version']} pelo navegador. "
                     f"São {plan['size']:,} bytes, SHA-256 {plan['sha256']}. "
                     f"Destino gerenciado: {plan['destination']}.",
               links=(("Baixar AppImage", plan["url"]),),
               impact="Copia somente o AppImage validado para a área privada do PhaseZero.", timeout=600)
        task = "web-setup-browser" if web["desiredMode"] == "browser-only" else "web-setup"
        action("Preparar / login Web", "codexProfileWebSetup", ("terminal", profile, "--task", task),
               enabled=web["optIn"], primary=web["optIn"] and available and not web["configured"])
        if web["configured"]:
            action("Abrir Codex Web", "codexProfileWeb", ("open", profile, "--surface", "web"),
                   enabled=desktop_installed and web["mode"] == web["desiredMode"],
                   primary=desktop_installed and web["mode"] == web["desiredMode"])
        action("Verificar conexão", "codexProfileWebToolsStatus", connection)
        if web["configured"]:
            if web["mode"] == "full":
                action("Atualizar modelos Web", "codexProfileWebRefresh",
                       (*tools, "--action", "refresh-models"), mutable=True, preview=connection,
                       guide="Feche o Codex Web desta conta. Depois da atualização, reabra pelo atalho.",
                       impact="Reinicia a conexão deste perfil e consulta os modelos disponíveis na conta.")
            permission = {"read-only": "Somente leitura", "workspace-write": "Edição no projeto",
                          "danger-full-access": "Acesso irrestrito"}.get(web.get("sandboxMode"), "A verificar")
            access = QLabel(f"Acesso a arquivos<br><b>{permission}</b>")
            access.setObjectName("codexProfileFileAccess")
            access.setProperty("profileId", profile)
            access.setWordWrap(True)
            permissions.addWidget(access, 0, 0)
            permissions.setColumnStretch(0, 1)
            permissions.setColumnStretch(1, 1)
            layout.addLayout(permissions)
            if web.get("sandboxMode") == "read-only":
                action("Permitir edição no projeto", "codexProfileWebWrite",
                       (*tools, "--action", "workspace"), mutable=True, preview=connection,
                       impact="Feche o Codex Web desta conta. Permite gravar no projeto aberto, "
                              "com aprovação sob demanda e rede restrita.")
            else:
                action("Usar somente leitura", "codexProfileWebRead",
                       (*tools, "--action", "isolated"), mutable=True, preview=connection,
                       impact="Feche o Codex Web desta conta. Alterações passam a exigir autorização.")
            action("Registrar permissões", "codexProfileWebEligibility",
                   ("web-eligibility", profile, "--plan", "{plan}", "--developer-mode", "{developer}",
                    "--tunnel-permission", "{permission}", "--single-user-trusted", "{user}"),
                   mutable=True, preview=connection,
                   parameters=(
                       ActionParameter("plan", "Plano ChatGPT", "choice", choices=tuple(PLAN_MCP_CAPABILITY),
                                       default=row["webAccess"]["plan"]),
                       ActionParameter("developer", "Modo desenvolvedor ativo?", "choice",
                                       choices=("unknown", "yes", "no")),
                       ActionParameter("permission", "Permissão de túnel", "choice",
                                       choices=("none", "use", "manage")),
                       ActionParameter("user", "Só esta conta local usa o host?", "choice", choices=("no", "yes")),
                   ), guide="Confirme as permissões vistas na conta e no workspace do ChatGPT.",
                   links=(("Permissões MCP", PLAN_SOURCE),), impact="Registra as permissões informadas nesta conta.")
            action("Guardar chave do túnel", "codexProfileWebKey", ("terminal", profile, "--task", "web-key"))
            action("Conectar Full", "codexProfileWebToolsEnable",
                   (*tools, "--action", "enable", "--tunnel-id", "{input}",
                    "--connector-name-suffix", "{suffix}", "--connector-wait", "300"),
                   mutable=True, preview=connection,
                   parameters=(ActionParameter("input", "ID do túnel OpenAI", required=False, placeholder="tunnel_…"),
                               ActionParameter("suffix", "Nome do conector depois de Codex", required=False,
                                               default="Web Full" if profile == "current" else f"Web {profile}")),
                   guide="Crie o túnel e guarde a chave Read + Use no cofre. Informe o ID na primeira conexão. "
                         "Quando aparecer Túnel pronto, cadastre o conector no ChatGPT com o nome indicado. "
                         "O PhaseZero aguarda a conexão por até cinco minutos.",
                   links=(("Criar túnel na OpenAI", "https://platform.openai.com/settings/organization/tunnels"),
                          ("Configurar conector no ChatGPT", "https://chatgpt.com/#settings/Plugins")),
                   impact="Conecta ferramentas desta conta com o sandbox e as aprovações do perfil.", timeout=960)
            action("Testar ferramenta", "codexProfileWebToolsTest", (*tools, "--action", "test", "--acknowledge-turn"),
                   mutable=True, enabled=web["mode"] == "full", preview=connection,
                   impact="Usa um turno da conta para ler um arquivo descartável e comprovar a chamada de ferramenta.",
                   timeout=600)
            action("Usar somente Web", "codexProfileWebToolsDisable", (*tools, "--action", "disable"),
                   mutable=True, preview=connection, enabled=web["desiredMode"] == "full",
                   impact="Seleciona somente Web nesta conta e encerra o túnel ativo.")
            if profile == "current":
                action("Ver atualização", "codexProfileWebUpdateCheck", (*archive, "check-update"))
                action("Aplicar / retomar atualização", "codexProfileWebUpdate", (*archive, "update", "--file", "{input}"),
                       mutable=True, preview=(*archive, "check-update"),
                       parameters=(ActionParameter("input", "AppImage da atualização", "file", required=False,
                                                   help="Deixe vazio para retomar com o AppImage já conferido."),),
                       guide="Conferir a atualização mostra a versão e o SHA-256 da release. "
                             "Baixe o AppImage pelo navegador antes de selecionar o arquivo.",
                       links=(("Releases do Codex Web GPT", "https://github.com/miuuyy/codex-chatgpt-web/releases/latest"),),
                       impact="Atualiza o runtime compartilhado. Feche o Codex do perfil Web antes de continuar.",
                       timeout=600)
        layout.addLayout(grid)
        if web["configured"]:
            compare = QPushButton("Comparar atividade")
            compare.setObjectName("codexCompareActivity")
            compare.setProperty("profileId", profile)
            compare.clicked.connect(lambda: self._compare_activity(profile))
            layout.addWidget(compare)
        if settings_grid.count():
            toggle = QPushButton("Configuração e manutenção ▾")
            toggle.setObjectName("codexProfileWebSettings")
            toggle.setCheckable(True)
            settings.setVisible(False)
            toggle.toggled.connect(settings.setVisible)
            toggle.toggled.connect(lambda active: toggle.setText(
                "Ocultar configuração ▴" if active else "Configuração e manutenção ▾"))
            layout.addWidget(toggle)
            layout.addWidget(settings)
            toggle.setChecked(web["mode"] != web["desiredMode"])
        else:
            settings.deleteLater()

    def remove_profiles(self, row=None):
        args = ("remove", "--id", row["id"]) if row else ("remove", "--all-custom")
        self._request("Excluir perfil Codex" if row else "Limpar instalações personalizadas",
                      args, mutable=True,
                      impact="Remove perfis personalizados, login local, atalhos e início automático do ambiente ativo. "
                             "Codex padrão e seu Web são protegidos. Feche aplicativos dos perfis antes de limpar. "
                             "Dados permanecem em recuperação privada; conectores/túneis remotos não são revogados.")

    def _delete_button(self, row):
        button = QPushButton("Excluir perfil")
        button.setObjectName("deleteCodexProfile")
        button.setProperty("profileId", row["id"])
        button.clicked.connect(lambda _checked=False, row=row: self.remove_profiles(row))
        return button

    def consume_action_values(self, action):
        if action.stdin_parameter != "codex_metadata":
            return {}
        values, self._pending_metadata = self._pending_metadata, {}
        return values

    def add_profile(self):
        dialog = CodexProfileDialog(self, unavailable={'azul', *(r['color'] for r in self.manager.rows())})
        if dialog.exec() != QDialog.Accepted or not dialog.label.text().strip():
            return
        self._request("Adicionar perfil Codex", ("add", "--metadata-stdin"), mutable=True,
                      metadata={"label": dialog.label.text(), "color": dialog.color.currentData()})

    def edit_profile(self, row):
        dialog = CodexProfileDialog(self, row, unavailable={'azul', *(r['color'] for r in self.manager.rows()
                                                                if r['id'] != row['id'])})
        if dialog.exec() == QDialog.Accepted and dialog.label.text().strip():
            self._request("Identificar perfil Codex", ("rename", row["id"], "--metadata-stdin"), mutable=True,
                          metadata={"label": dialog.label.text(), "color": dialog.color.currentData()})

    def _request_web_policy(self, row, combo):
        mode = combo.currentData()
        # The action dialog may be cancelled. Show the saved preference until
        # the existing runner completes and refreshes the account cards.
        with QSignalBlocker(combo):
            combo.setCurrentIndex(combo.findData(row["webAccess"]["preference"]))
        self._request("Preferência Codex Web", ("web-policy", row["id"], "--mode", mode),
                      mutable=True, impact="Salva preferência somente desta conta. Não inicia, encerra ou autentica aplicativos.")

    def _completed(self, result):
        if str(getattr(result, "action_id", "")).startswith("ai.codex-profiles."):
            self.refresh()
            if result.action_id == "ai.codex-profiles.add" and not result.preview:
                QTimer.singleShot(0, self._focus_first_profile)

    def focus_web_access(self):
        """Jump to the first configured account, without opening a permissions prompt."""
        access = self.findChild(QLabel, "codexProfileFileAccess")
        target = access if access is not None else self.findChild(QLabel, "codexProfilesHeading")
        if target is None:
            return
        parent = self.parentWidget()
        while parent is not None:
            if isinstance(parent, QScrollArea):
                y = target.mapTo(parent.widget(), target.rect().topLeft()).y()
                top = y
                if access is not None:
                    card = access.parentWidget()
                    top = card.mapTo(parent.widget(), card.rect().topLeft()).y()
                    # Retain the account identity whenever it fits above the controls.
                    if y + access.height() + 60 > top + parent.viewport().height():
                        top = y - min(110, parent.viewport().height() // 3)
                parent.verticalScrollBar().setValue(max(0, top))
                return
            parent = parent.parentWidget()

    def _focus_first_profile(self):
        button = next((b for b in self.findChildren(QPushButton, 'codexProfileDesktop')
                       if b.property('profileId') != 'current'), None)
        if button is None:
            return
        button.setFocus(Qt.TabFocusReason)
        parent = button.parentWidget()
        while parent is not None:
            if isinstance(parent, QScrollArea):
                parent.ensureWidgetVisible(button)
                break
            parent = parent.parentWidget()

    def refresh(self):
        while self.cards.count():
            item = self.cards.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        if sys.platform != "linux":
            self.status.setText("Gestão isolada de contas Codex disponível neste fluxo para Linux. Windows ainda não homologado.")
            self.setEnabled(False)
            return
        try:
            snapshot = self.manager.status()
        except (ProfileError, OSError):
            self.status.setText("Registro Codex indisponível. Contas preservadas; restaure backup antes de editar.")
            return
        install = QFrame()
        install_row = QHBoxLayout(install)
        install_row.setContentsMargins(0, 0, 0, 0)
        missing = []
        if not snapshot["cliInstalled"]:
            missing.append(("Instalar Codex CLI", ("ai", "setup", "codex"),
                            ("ai", "codex-profiles", "list")))
        if not snapshot["desktopInstalled"] and not snapshot["webDesktopAvailable"]:
            missing.append(("Diagnosticar Codex Desktop", ("ai", "desktop", "status"),
                            ("ai", "desktop", "status")))
        for text, args, preview in missing:
            button = QPushButton(text)
            button.setObjectName("installCodexProfileRuntime")
            spec = ActionSpec(
                id="ai.codex-profiles.install", category="Contas e conexões", title=text,
                description="Confere o gerenciador Desktop ou instala o CLI no perfil de usuário.",
                args=args, icon="system-software-install", mutable=args[-1] != "status", preview_args=preview,
                impact="Instala ferramenta compartilhada. Login continua separado por perfil.",
            )
            button.clicked.connect(lambda _checked=False, spec=spec: self.action_requested.emit(spec))
            install_row.addWidget(button)
        if missing:
            self.cards.addWidget(install)
        else:
            install.deleteLater()
        self.status.setText("Status local: sessão e cota ainda não verificadas. Instalação padrão permanece primeira e protegida.")
        self.cleanup.setEnabled(any(row["id"] != "current" for row in snapshot["profiles"]))
        for index, row in enumerate(snapshot["profiles"]):
            card = QFrame()
            card.setObjectName("codexProfileCard")
            layout = QVBoxLayout(card)
            identity = QHBoxLayout()
            badge = QLabel()
            badge.setObjectName("codexProfileBadge")
            badge.setProperty('profileId', row['id'])
            badge.setPixmap(_icon_pixmap(self.manager.icon_svg(row)))
            identity.addWidget(badge)
            name = QLabel(f"Conta Codex {index + 1}" if self.hidden else row["label"])
            name.setObjectName("codexProfileName")
            name.setTextFormat(Qt.PlainText)
            name.setWordWrap(True)
            identity.addWidget(name, 1)
            if not self.hidden:
                identity.addWidget(QLabel(row["id"]))
            layout.addLayout(identity)
            if row.get("pathBlocked"):
                warning = QLabel("Perfil bloqueado por redirecionamento de pasta. "
                                 "Confira os links simbólicos antes de reabrir esta conta.")
                warning.setWordWrap(True)
                layout.addWidget(warning)
                self.cards.addWidget(card)
                continue
            if row.get("archived"):
                archived = QLabel("Arquivada. Sessões e dados preservados; aplicativos abertos continuam ativos.")
                archived.setWordWrap(True)
                layout.addWidget(archived)
                restore = QPushButton("Restaurar perfil")
                restore.setObjectName("restoreCodexProfile")
                restore.clicked.connect(lambda _checked=False, row=row:
                                        self._request("Restaurar perfil Codex", ("restore", row["id"]), mutable=True))
                layout.addWidget(restore)
                layout.addWidget(self._delete_button(row))
                self.cards.addWidget(card)
                continue
            state = QLabel("Login salvo localmente; validade não verificada." if row["nativeCredential"] == "present"
                           else "Abra Desktop para entrar ou retomar a sessão. Cofre do sistema não consultado.")
            state.setWordWrap(True)
            layout.addWidget(state)
            if row["id"] == "current":
                legacy = QLabel("Instalação padrão protegida contra exclusão, incluindo seu Web. "
                                "Confirme a conta em cada janela; vínculo entre elas não verificado.")
                legacy.setWordWrap(True)
                layout.addWidget(legacy)
            line = QHBoxLayout()
            buttons = [
                ("Abrir Desktop", "codexProfileDesktop", ("open", row["id"], "--surface", "desktop")),
                ("Abrir CLI", "codexProfileCli", ("terminal", row["id"], "--task", "cli")),
                ("Navegador", "codexProfileBrowser", ("open", row["id"], "--surface", "browser")),
            ]
            for text, object_name, args in buttons:
                button = QPushButton(text)
                button.setObjectName(object_name)
                button.setProperty("profileId", row["id"])
                button.clicked.connect(lambda _checked=False, args=args, text=text: self._request(text, args))
                line.addWidget(button)
            line.addStretch()
            layout.addLayout(line)
            access = row["webAccess"]
            preference_line = QHBoxLayout()
            web_swatch = QLabel()
            web_swatch.setFixedSize(14, 14)
            border = self.palette().color(QPalette.WindowText).name()
            web_swatch.setStyleSheet(f"background: {WEB_COLORS[row['webColor']]}; border: 1px solid {border}; border-radius: 4px;")
            preference_line.addWidget(web_swatch)
            web_badge = QLabel("Codex Web")
            preference_line.addWidget(web_badge)
            policy = QComboBox()
            policy.setObjectName("codexProfileWebPolicy")
            policy.setProperty("profileId", row["id"])
            for label, value in (("Automático · Pro e Pro Lite", "auto"),
                                 ("Habilitado nesta conta", "on"), ("Desabilitado nesta conta", "off")):
                policy.addItem(label, value)
            policy.setCurrentIndex(policy.findData(access["preference"]))
            policy.setToolTip("Automático: Pro e Pro Lite habilitados; demais planos e plano desconhecido desabilitados. "
                              "Mudar preferência preserva sessões abertas e não concede permissões de ferramentas.")
            policy.currentIndexChanged.connect(lambda _index, policy=policy, row=row:
                                               self._request_web_policy(row, policy))
            preference_line.addWidget(policy, 1)
            layout.addLayout(preference_line)
            web_state = QLabel(("Habilitado" if access["enabled"] else "Desabilitado")
                               + " · plano " + (access["plan"] if access["plan"] != "unknown" else "a identificar no Desktop")
                               + (" · assinatura observada vencida" if access["expired"] else "")
                               + ". Login Web e ferramentas são verificados separadamente.")
            web_state.setObjectName("codexProfileWebState")
            web_state.setWordWrap(True)
            layout.addWidget(web_state)
            self._web_actions(layout, row, snapshot["webDesktopAvailable"])
            manage_line = QHBoxLayout()
            login = QPushButton("Login CLI")
            login.setObjectName("codexProfileLogin")
            login.clicked.connect(lambda _checked=False, row=row: self._request(
                "Login CLI", ("terminal", row["id"], "--task", "login")))
            manage_line.addWidget(login)
            edit = QPushButton("Nome / cor")
            edit.setObjectName("editCodexProfile")
            edit.clicked.connect(lambda _checked=False, row=row: self.edit_profile(row))
            manage_line.addWidget(edit)
            shortcuts = QPushButton("Criar atalhos")
            shortcuts.setObjectName("codexProfileShortcuts")
            shortcuts.setProperty("profileId", row["id"])
            shortcuts.clicked.connect(lambda _checked=False, row=row: self._request(
                "Criar atalhos", ("shortcuts", row["id"]), mutable=True))
            manage_line.addWidget(shortcuts)
            if row["id"] != "current":
                archive = QPushButton("Arquivar")
                archive.setObjectName("archiveCodexProfile")
                archive.setToolTip("Oculta ações e remove atalhos deste perfil; preserva login e aplicativos abertos.")
                archive.clicked.connect(lambda _checked=False, row=row:
                                        self._request("Arquivar perfil Codex", ("archive", row["id"]), mutable=True))
                manage_line.addWidget(archive)
            manage_line.addStretch()
            layout.addLayout(manage_line)
            if row["id"] != "current":
                layout.addWidget(self._delete_button(row))
            self.cards.addWidget(card)
