"""Per-conversation Codex counters, scoped to one open account dialog."""
from __future__ import annotations

from datetime import datetime

from PySide6.QtCore import (
    QAbstractTableModel, QModelIndex, QObject, QRunnable, QThreadPool, QTimer, Qt, Signal, Slot,
)
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QPushButton, QTableView, QVBoxLayout,
)

from linux.ai.codex_profiles import CodexProfiles


def _number(value):
    return f"{value:,}".replace(",", ".")


def _text(value):
    return " ".join(value.split())[:120] if isinstance(value, str) else ""


def _timestamp(value):
    try:
        return datetime.fromtimestamp(value).strftime("%d/%m %H:%M") if isinstance(value, int) else "—"
    except (ValueError, OSError, OverflowError):
        return "—"


class _Signals(QObject):
    finished = Signal(object)


class _ReadActivity(QRunnable):
    def __init__(self, env, profile, hidden, include_web):
        super().__init__()
        self.env, self.profile, self.hidden = env, profile, hidden
        self.include_web = include_web
        self.signals = _Signals()

    @Slot()
    def run(self):
        try:
            # rows() updates profile metadata. Keep this instance off the main panel.
            data = CodexProfiles(env=self.env).local_activity(
                self.profile, hidden=self.hidden, include_web=self.include_web)
        except Exception:
            data = {}  # Do not surface paths or identifiers in errors.
        self.signals.finished.emit(data)


class _Conversations(QAbstractTableModel):
    """Compute positive increments without charging a counter reset or a history import."""

    def __init__(self, parent, hidden):
        super().__init__(parent)
        self.headers = ["Agente / conversa", "No intervalo", "Total local", "Último modelo", "Atualização"]
        if not hidden:
            self.headers.append("Pasta")
        self.rows = []
        self.counters = {}
        self.start = None

    def observe(self, records, now):
        if self.start is None:
            self.start = now
            self.counters = {key: (item["tokens"], 0) for key, item in records.items()}
        for key, item in records.items():
            total = item["tokens"]
            created = item.get("created_at")
            historical = isinstance(created, int) and created < int(self.start.timestamp())
            previous, delta = self.counters.get(key, (total if historical else 0, 0))
            self.counters[key] = total, delta + max(0, total - previous)

    def display(self, records, only_active):
        self.beginResetModel()
        self.rows = []
        for key, item in records.items():
            delta = self.counters[key][1]
            if only_active and not delta:
                continue
            updated = item.get("updated_at")
            self.rows.append((delta, updated if isinstance(updated, int) else 0, key, item))
        self.rows.sort(key=lambda row: row[:3], reverse=True)
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.headers)

    def headerData(self, section, orientation, role=Qt.DisplayRole):
        if orientation == Qt.Horizontal and role == Qt.DisplayRole:
            return self.headers[section]

    def data(self, index, role=Qt.DisplayRole):
        if not index.isValid():
            return None
        column = index.column()
        if role == Qt.TextAlignmentRole:
            return Qt.AlignVCenter | (Qt.AlignRight if column in (1, 2) else Qt.AlignLeft)
        if role not in (Qt.DisplayRole, Qt.ToolTipRole):
            return None
        delta, _, key, item = self.rows[index.row()]
        if column == 0:
            names = [_text(item.get(field)) for field in ("agent_nickname", "name")]
            name = " · ".join(dict.fromkeys(filter(None, names))) or "Conversa"
            value = f"{name} · {key[:6]}"
        elif column == 1:
            value = _number(delta)
        elif column == 2:
            value = _number(item["tokens"])
        elif column == 3:
            value = _text(item.get("model")).removeprefix("chatgpt-web/") or "—"
        elif column == 4:
            value = _timestamp(item.get("updated_at"))
        else:
            value = _text(item.get("project")) or "—"
        if role == Qt.ToolTipRole:
            from html import escape
            if column == 0:
                extra = [self.data(self.index(index.row(), c)) for c in range(3, self.columnCount())]
                value = " · ".join([value, *extra])
            return "<qt>" + escape(value) + "</qt>"
        return value


class _Source:
    def __init__(self, layout, title, color, hidden):
        self.title = title
        self.records = None
        line = QHBoxLayout()
        marker = QLabel()
        marker.setFixedSize(5, 20)
        marker.setStyleSheet(f"background: {color}; border-radius: 2px")
        line.addWidget(marker)
        heading = QLabel(title)
        heading.setObjectName("cardTitle")
        line.addWidget(heading)
        self.status = QLabel("Lendo contadores…")
        self.status.setWordWrap(True)
        line.addWidget(self.status, 1)
        self.total = QLabel()
        self.total.setObjectName("cardTitle")
        line.addWidget(self.total)
        layout.addLayout(line)
        self.table = QTableView()
        self.table.setAccessibleName(title)
        self.table.setObjectName("historyTable")
        self.model = _Conversations(self.table, hidden)
        self.table.setModel(self.model)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableView.SelectRows)
        self.table.setSelectionMode(QTableView.SingleSelection)
        self.table.setShowGrid(False)
        self.table.verticalHeader().hide()
        metrics = self.table.fontMetrics()
        self.table.verticalHeader().setDefaultSectionSize(max(34, metrics.height() + 14))
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        header.setMinimumSectionSize(90)
        header.setSectionResizeMode(0, QHeaderView.Stretch)
        for col, example in enumerate(("No intervalo", "999.999.999", "gpt-6.3-astra", "00/00 00:00", "RetroDevStudio"), 1):
            if col < self.model.columnCount():
                header.resizeSection(col, max(metrics.horizontalAdvance(example),
                                               metrics.horizontalAdvance(self.model.headers[col])) + 32)
        layout.addWidget(self.table, 1)

    def adapt_width(self, width):
        # Keep names and both counters readable. Other metadata remains in the tooltip.
        remaining = width - 70 - self.table.fontMetrics().horizontalAdvance("Conversa ou agente em execução")
        for col in range(1, self.model.columnCount()):
            self.table.setColumnHidden(col, False)
            remaining -= self.table.columnWidth(col)
            if col > 2 and remaining < 0:
                self.table.setColumnHidden(col, True)

    def render(self, only_active):
        current = self.records
        view = self.table
        idx = view.currentIndex()
        key = self.model.rows[idx.row()][2] if idx.isValid() else None
        scroll = view.verticalScrollBar().value()
        self.model.display(current or {}, only_active)
        if key:
            for row, item in enumerate(self.model.rows):
                if item[2] == key:
                    view.selectRow(row)
                    break
        view.verticalScrollBar().setValue(scroll)
        if current is None:
            self.total.clear()
            self.status.setText("Contadores indisponíveis. Tente atualizar.")
            return
        active = sum(row[0] > 0 for row in self.model.rows)
        total = sum(row[0] for row in self.model.rows)
        self.total.setText(f"{_number(total)} tokens")
        if not current:
            status = "Nenhuma conversa registrada"
        elif not active:
            status = "Sem novos tokens"
        else:
            status = "1 conversa com atividade" if active == 1 else f"{active} conversas com atividade"
        self.status.setText(f"{status} · desde {self.model.start:%H:%M:%S}")


class CodexActivityDialog(QDialog):
    def __init__(self, parent, env, profile, *, hidden, include_web=True):
        super().__init__(parent)
        self.setWindowTitle("Consumo por agente")
        self.env, self.profile, self.hidden_names = env, profile, hidden
        self.include_web = include_web
        self.worker = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(10)
        self.summary = QLabel("Lendo atividade local…")
        self.summary.setObjectName("codexActivitySummary")
        self.summary.setWordWrap(True)
        layout.addWidget(self.summary)
        self.sources = [_Source(layout, "Codex instalado", "#3b82f6", hidden)]
        if include_web:
            self.sources.append(_Source(layout, "Codex Web", "#f97316", hidden))
        note = QLabel("O intervalo mede novos tokens desde a abertura ou o reinício da medição. "
                      "O total local inclui o histórico da conversa. Esses valores podem incluir cache. "
                      "Confira o saldo compartilhado em Configurações → Uso do ChatGPT."
                      + (" Nomes ocultos pelo modo de privacidade." if hidden else ""))
        note.setWordWrap(True)
        layout.addWidget(note)
        actions = QHBoxLayout()
        self.active = QCheckBox("Só com novos tokens")
        self.active.toggled.connect(self.render)
        actions.addWidget(self.active)
        actions.addStretch()
        self.reset = QPushButton("Reiniciar medição")
        self.reset.setToolTip("Inicia outro intervalo sem alterar o histórico do Codex.")
        self.reset.clicked.connect(self.restart)
        actions.addWidget(self.reset)
        self.update_button = QPushButton("Atualizar")
        self.update_button.setObjectName("codexActivityUpdate")
        self.update_button.clicked.connect(self.refresh)
        actions.addWidget(self.update_button)
        close = QPushButton("Fechar")
        close.clicked.connect(self.reject)
        actions.addWidget(close)
        layout.addLayout(actions)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.refresh)
        area = self.screen().availableGeometry()
        self.resize(min(1060, area.width() - 40), min(760 if include_web else 520, area.height() - 72))
        self.refresh()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        for source in self.sources:
            source.adapt_width(event.size().width())

    def restart(self):
        for source in self.sources:
            source.model.start = None
            source.records = None
        self.refresh()

    def refresh(self):
        if self.worker:
            return
        self.timer.stop()
        self.update_button.setEnabled(False)
        self.reset.setEnabled(False)
        self.worker = _ReadActivity(self.env, self.profile, self.hidden_names, self.include_web)
        self.worker.signals.finished.connect(self.received)
        QThreadPool.globalInstance().start(self.worker)

    @Slot(object)
    def received(self, readings):
        self.worker = None
        now = datetime.now()
        for source in self.sources:
            source.records = readings.get(source.title)
            if source.records is not None:
                source.model.observe(source.records, now)
        self.summary.setText(f"Tokens por conversa · leitura às {now:%H:%M:%S} · atualização a cada 10 s")
        self.render()
        self.update_button.setEnabled(True)
        self.reset.setEnabled(True)
        if self.isVisible():
            self.timer.start(10000)

    def render(self):
        for source in self.sources:
            source.render(self.active.isChecked())
        any_rows = any(source.model.rows for source in self.sources)
        for source in self.sources:
            source.table.setVisible(bool(source.model.rows) or not any_rows)

    def done(self, result):
        self.timer.stop()
        super().done(result)
