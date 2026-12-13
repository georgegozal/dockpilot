from __future__ import annotations

from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QTreeWidget, QTreeWidgetItem,
    QPushButton, QLabel, QFrame, QLineEdit, QMessageBox, QHeaderView,
)
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QColor, QFont

from src.docker_client import (
    ComposeGrouping, ContainerSummary, Docker, DockerClient, RuntimeUnavailable,
    format_ports, short_image,
)
from src.ui.table_area import TableArea
from src.workers.action_worker import ActionWorker, FetchWorker

BG       = "#1e1e1e"
SURFACE  = "#252526"
BORDER   = "#3e3e42"
TEXT     = "#cccccc"
TEXT_DIM = "#888888"
ACCENT   = "#0078d4"
GREEN    = "#16c60c"
RED      = "#f85149"
YELLOW   = "#ffb900"

STATUS_COLORS = {
    "running":   GREEN,
    "paused":    YELLOW,
    "exited":    RED,
    "created":   TEXT_DIM,
    "dead":      RED,
    "restarting":YELLOW,
}

EMPTY_GROUPING = ComposeGrouping(projects=(), standalone=())


class ComposePanel(QWidget):
    def __init__(self, docker: Docker, legacy_docker: DockerClient, main_window=None):
        """``legacy_docker`` only feeds the logs dialog, until it moves onto
        the Docker module too."""
        super().__init__()
        self._docker = docker
        self._legacy_docker = legacy_docker
        self._main_window = main_window
        self._grouping = EMPTY_GROUPING
        self._workers: list[ActionWorker] = []
        self._build_ui()
        self._start_auto_refresh()

    def _build_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # Toolbar
        toolbar = QFrame()
        toolbar.setFixedHeight(52)
        toolbar.setStyleSheet(f"background: {SURFACE}; border-bottom: 1px solid {BORDER};")
        tb = QHBoxLayout(toolbar)
        tb.setContentsMargins(16, 8, 16, 8)
        tb.setSpacing(8)

        title = QLabel("Compose Groups")
        title.setStyleSheet(f"color: {TEXT}; font-size: 16px; font-weight: bold;")
        tb.addWidget(title)
        tb.addStretch()

        self._search = QLineEdit()
        self._search.setPlaceholderText("Filter projects…")
        self._search.setFixedWidth(200)
        self._search.setStyleSheet(f"""
            QLineEdit {{
                background: {BG};
                color: {TEXT};
                border: 1px solid {BORDER};
                border-radius: 4px;
                padding: 4px 8px;
                font-size: 12px;
            }}
        """)
        self._search.textChanged.connect(self._apply_filter)
        tb.addWidget(self._search)

        refresh_btn = QPushButton("Refresh")
        refresh_btn.setFixedHeight(32)
        refresh_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        refresh_btn.setStyleSheet(f"""
            QPushButton {{
                background: {BG};
                color: {TEXT};
                border: 1px solid {BORDER};
                border-radius: 4px;
                padding: 0 12px;
                font-size: 12px;
            }}
            QPushButton:hover {{ background: #2a2d2e; }}
        """)
        refresh_btn.clicked.connect(self._refresh)
        tb.addWidget(refresh_btn)
        layout.addWidget(toolbar)

        # Tree
        self._tree = QTreeWidget()
        self._tree.setColumnCount(4)
        self._tree.setHeaderLabels(["Service / Project", "Status", "Image", "Ports"])
        self._tree.setStyleSheet(f"""
            QTreeWidget {{
                background: {BG};
                color: {TEXT};
                border: none;
                font-size: 12px;
            }}
            QTreeWidget::item {{
                padding: 4px 0;
                border-bottom: 1px solid {BORDER};
            }}
            QTreeWidget::item:selected {{ background: {ACCENT}44; }}
            QHeaderView::section {{
                background: {SURFACE};
                color: {TEXT_DIM};
                border: none;
                border-bottom: 1px solid {BORDER};
                padding: 6px 8px;
                font-size: 11px;
                font-weight: bold;
            }}
        """)
        self._tree.setAlternatingRowColors(False)
        hdr = self._tree.header()
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        hdr.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        hdr.setSectionResizeMode(2, QHeaderView.ResizeMode.Interactive)
        hdr.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self._tree.setColumnWidth(0, 240)
        self._tree.setColumnWidth(1, 90)
        self._tree.setColumnWidth(2, 180)

        self._tree.itemSelectionChanged.connect(self._on_selection)
        self._table_area = TableArea(self._tree)
        layout.addWidget(self._table_area, 1)

        # Action bar
        action_bar = QFrame()
        action_bar.setFixedHeight(52)
        action_bar.setStyleSheet(f"background: {SURFACE}; border-top: 1px solid {BORDER};")
        ab = QHBoxLayout(action_bar)
        ab.setContentsMargins(16, 8, 16, 8)
        ab.setSpacing(8)

        def _hex6(c):
            if c.startswith("#") and len(c) == 4:
                return f"#{c[1]*2}{c[2]*2}{c[3]*2}"
            return c

        def _btn(label, color=ACCENT):
            b = QPushButton(label)
            b.setFixedHeight(26)
            b.setFixedWidth(110)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            c = _hex6(color)
            b.setStyleSheet(f"""
                QPushButton {{
                    background: {c};
                    color: white;
                    border: none;
                    border-radius: 4px;
                    font-size: 11px;
                }}
                QPushButton:hover {{ background: {c}cc; }}
                QPushButton:disabled {{ background: #444444; color: #777777; }}
            """)
            return b

        self._btn_start_all  = _btn("Start all",   "#1e7e34")
        self._btn_stop_all   = _btn("Stop all",    "#c0392b")
        self._btn_restart_all= _btn("Restart all", "#856404")
        self._btn_logs       = _btn("Logs",        "#555")
        self._btn_terminal   = _btn("Terminal",    "#555")

        for btn in [self._btn_start_all, self._btn_stop_all,
                    self._btn_restart_all, self._btn_logs, self._btn_terminal]:
            btn.setEnabled(False)
            ab.addWidget(btn)

        self._btn_start_all.clicked.connect(lambda: self._group_action("start"))
        self._btn_stop_all.clicked.connect(lambda: self._group_action("stop"))
        self._btn_restart_all.clicked.connect(lambda: self._group_action("restart"))
        self._btn_logs.clicked.connect(self._open_logs)
        self._btn_terminal.clicked.connect(self._open_terminal)

        ab.addStretch()
        self._info_label = QLabel("")
        self._info_label.setStyleSheet(f"color: {TEXT_DIM}; font-size: 11px;")
        ab.addWidget(self._info_label)
        layout.addWidget(action_bar)

    # ── Data ────────────────────────────────────────────────────────────

    def _start_auto_refresh(self):
        self._refresh()
        timer = QTimer(self)
        timer.timeout.connect(self._refresh)
        timer.start(5000)

    def _refresh(self):
        if getattr(self, "_fetch_worker", None) and self._fetch_worker.isRunning():
            return

        def fetch():
            # None means the Runtime is down: a message, not an empty tree.
            try:
                return self._docker.compose_grouping()
            except RuntimeUnavailable:
                return None

        self._fetch_worker = FetchWorker(fetch, self)
        self._fetch_worker.result.connect(self._on_fetched)
        self._fetch_worker.error.connect(self._on_fetch_failed)
        self._fetch_worker.start()

    def _on_fetched(self, grouping: ComposeGrouping | None):
        self._grouping = grouping or EMPTY_GROUPING
        self._populate_tree()
        if grouping is None:
            self._table_area.show_runtime_not_running()
        else:
            self._table_area.show_table()

    def _on_fetch_failed(self, msg: str):
        self._grouping = EMPTY_GROUPING
        self._populate_tree()
        self._table_area.show_message(f"Couldn't list Compose projects: {msg}")

    def _populate_tree(self):
        flt = self._search.text().lower()
        self._tree.clear()

        font_bold = QFont()
        font_bold.setBold(True)

        for project in self._grouping.projects:
            containers = project.containers
            if flt and flt not in project.name.lower() \
                    and not any(flt in c.name.lower() for c in containers):
                continue

            running = sum(1 for c in containers if c.running)
            total = len(containers)
            status_color = GREEN if running == total else (YELLOW if running else RED)

            proj_item = QTreeWidgetItem(self._tree)
            proj_item.setText(0, f"  {project.name}")
            proj_item.setText(1, f"{running}/{total} running")
            proj_item.setFont(0, font_bold)
            proj_item.setForeground(0, QColor(TEXT))
            proj_item.setForeground(1, QColor(status_color))
            proj_item.setData(0, Qt.ItemDataRole.UserRole,
                              {"type": "project", "name": project.name})
            proj_item.setExpanded(True)

            for service in project.services:
                for c in service.containers:
                    self._add_container_item(proj_item, service.name, c)

        standalone = [c for c in self._grouping.standalone
                      if not flt or flt in c.name.lower()]
        if standalone:
            standalone_item = QTreeWidgetItem(self._tree)
            standalone_item.setText(0, "  Standalone containers")
            standalone_item.setFont(0, font_bold)
            standalone_item.setForeground(0, QColor(TEXT_DIM))
            standalone_item.setData(0, Qt.ItemDataRole.UserRole, {"type": "standalone"})
            standalone_item.setExpanded(True)
            for c in standalone:
                self._add_container_item(standalone_item, c.name, c)

    @staticmethod
    def _add_container_item(parent: QTreeWidgetItem, label: str, c: ContainerSummary):
        item = QTreeWidgetItem(parent)
        item.setText(0, f"    {label}")
        item.setText(1, c.state)
        item.setText(2, short_image(c.image))
        item.setText(3, format_ports(c.ports))
        item.setToolTip(2, c.image)
        item.setForeground(0, QColor(TEXT))
        item.setForeground(1, QColor(STATUS_COLORS.get(c.state, TEXT_DIM)))
        item.setData(0, Qt.ItemDataRole.UserRole, {"type": "container", "id": c.id})

    def _apply_filter(self):
        self._populate_tree()

    # ── Selection ────────────────────────────────────────────────────────

    def _selected(self) -> dict:
        item = self._tree.currentItem()
        return (item.data(0, Qt.ItemDataRole.UserRole) or {}) if item else {}

    def _project(self, name: str):
        return next((p for p in self._grouping.projects if p.name == name), None)

    def _cached_container(self, cid: str) -> ContainerSummary | None:
        every = [c for p in self._grouping.projects for c in p.containers]
        every += self._grouping.standalone
        return next((c for c in every if c.id == cid), None)

    def _on_selection(self):
        data = self._selected()
        kind = data.get("type")
        for b in [self._btn_start_all, self._btn_stop_all,
                  self._btn_restart_all, self._btn_logs, self._btn_terminal]:
            b.setEnabled(bool(kind))
        if kind == "project":
            project = self._project(data.get("name", ""))
            services = len(project.services) if project else 0
            self._info_label.setText(f"Project '{data.get('name', '')}': {services} service(s)")
        elif kind == "container":
            c = self._cached_container(data.get("id", ""))
            self._info_label.setText(f"{c.name}  [{c.state}]" if c else "")
        elif kind == "standalone":
            self._info_label.setText(
                f"{len(self._grouping.standalone)} standalone container(s)")
        else:
            self._info_label.setText("")

    def _get_selected_ids(self) -> list[str]:
        """Container IDs for the selected item: a project, the Standalone
        group, or a single container."""
        data = self._selected()
        kind = data.get("type")
        if kind == "project":
            project = self._project(data.get("name", ""))
            return [c.id for c in project.containers] if project else []
        if kind == "container":
            return [data.get("id", "")]
        if kind == "standalone":
            return [c.id for c in self._grouping.standalone]
        return []

    # ── Actions ──────────────────────────────────────────────────────────

    def _group_action(self, op: str):
        fn = {
            "start":   self._docker.start_container,
            "stop":    self._docker.stop_container,
            "restart": self._docker.restart_container,
        }.get(op)
        if not fn:
            return
        for cid in self._get_selected_ids():
            w = ActionWorker(fn, cid)
            w.success.connect(lambda _: self._refresh())
            w.error.connect(self._show_error)
            self._workers.append(w)
            w.start()

    def _first_selected_id(self) -> str | None:
        """The selected container, or a selected group's first container."""
        ids = self._get_selected_ids()
        return ids[0] if ids else None

    def _open_logs(self):
        cid = self._first_selected_id()
        if not cid:
            return
        from src.ui.logs_dialog import LogsDialog
        dlg = LogsDialog(self._legacy_docker, cid, self)
        dlg.show()

    def _open_terminal(self):
        cid = self._first_selected_id()
        if not cid:
            return
        from src.ui.terminal_widget import ContainerTerminalDialog
        dlg = ContainerTerminalDialog(cid, self)
        dlg.show()

    def _show_error(self, msg: str):
        QMessageBox.critical(self, "Error", msg)
