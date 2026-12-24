#!/usr/bin/env python3
"""Linfo GUI — HWiNFO-style sensor tree.

Tree of components -> metrics, columns Current / Min / Max / Average,
updated in place (items are cached by metric key, never rebuilt per
tick, so expansion, selection and scroll survive refreshes).
Sensor polling runs on a worker thread; the GUI only renders.
"""

import sys

from PyQt6.QtCore import QSettings, Qt, QThread, pyqtSignal
from PyQt6.QtGui import QAction, QBrush, QColor, QFont, QIcon, QPixmap, QPainter
from PyQt6.QtWidgets import (
    QApplication, QHeaderView, QMainWindow, QMessageBox, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from install import resource_path
from sensors import Sensor
from settings_window import SettingsWindow
from theme import get_stylesheet
from tray_icon import create_tray

# Column order matches HWiNFO: Current first, then Min/Max/Average.
COL_SENSOR, COL_CURRENT, COL_MIN, COL_MAX, COL_AVG = range(5)

# Category dot colors (icon per metric type, HWiNFO-style).
_CATEGORY_COLORS = {
    "temp": "#e67e22",
    "usage": "#2d89ef",
    "clock": "#9b59b6",
    "power": "#e74c3c",
    "fan": "#1abc9c",
    "memory": "#27ae60",
    "other": "#95a5a6",
}


def _category(key):
    k = key.lower()
    if "temperature" in k:
        return "temp"
    if "usage" in k:
        return "usage"
    if "frequency" in k:
        return "clock"
    if "power" in k:
        return "power"
    if "fan" in k:
        return "fan"
    if "memory" in k or "ram" in k or "swap" in k:
        return "memory"
    return "other"


def _dot_icon(color):
    pixmap = QPixmap(12, 12)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setBrush(QColor(color))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.drawEllipse(2, 2, 8, 8)
    painter.end()
    return QIcon(pixmap)


class Poller(QThread):
    polled = pyqtSignal()

    def __init__(self, stats, interval_ms):
        super().__init__()
        self.stats = stats
        self.interval_ms = interval_ms
        self.running = True

    def run(self):
        while self.running:
            self.stats.update_all()
            self.polled.emit()
            self.msleep(self.interval_ms)


class LinfoApp(QMainWindow):
    def __init__(self):
        super().__init__()
        self.settings = QSettings("Linfo", "LinfoApp")
        self.setWindowTitle("Linfo")
        self.setWindowIcon(QIcon(resource_path("icon.svg")))
        self.resize(860, 640)
        self.setStyleSheet(get_stylesheet(self.settings.value("theme", "dark")))

        self.system_stats = Sensor()
        self._items = {}        # metric key -> QTreeWidgetItem
        self._components = {}   # component name -> QTreeWidgetItem
        self._icons = {c: _dot_icon(col) for c, col in _CATEGORY_COLORS.items()}
        self.per_core_expanded = self.settings.value("cpu_expanded", False, type=bool)

        self._build_menus()
        self._build_tree()

        interval = self.settings.value("polling_interval", 1000, type=int)
        self.poller = Poller(self.system_stats, interval)
        self.poller.polled.connect(self.refresh)
        self.poller.start()

        self.tray = create_tray(self, resource_path("icon.svg"))
        if self.settings.value("start_minimized", False, type=bool):
            self.hide()
        else:
            self.show()

    # -- construction -------------------------------------------------
    def _build_menus(self):
        file_menu = self.menuBar().addMenu("File")
        exit_action = QAction("Exit", self)
        exit_action.triggered.connect(self.quit_app)
        file_menu.addAction(exit_action)

        settings_menu = self.menuBar().addMenu("Settings")
        prefs = QAction("Preferences", self)
        prefs.triggered.connect(self.open_settings)
        settings_menu.addAction(prefs)

        view_menu = self.menuBar().addMenu("View")
        self.per_core_action = QAction("Per-Core Frequencies", self, checkable=True)
        self.per_core_action.setChecked(self.per_core_expanded)
        self.per_core_action.toggled.connect(self._toggle_per_core)
        view_menu.addAction(self.per_core_action)
        expand = QAction("Expand All", self)
        expand.triggered.connect(lambda: self.tree.expandAll())
        view_menu.addAction(expand)
        collapse = QAction("Collapse All", self)
        collapse.triggered.connect(lambda: self.tree.collapseAll())
        view_menu.addAction(collapse)

        help_menu = self.menuBar().addMenu("Help")
        about = QAction("About", self)
        about.triggered.connect(lambda: QMessageBox.information(
            self, "About Linfo", "Linfo 1.1\nLinux hardware monitor (PyQt6)."))
        help_menu.addAction(about)

    def _build_tree(self):
        self.tree = QTreeWidget()
        self.tree.setColumnCount(5)
        self.tree.setHeaderLabels(["Sensor", "Current", "Minimum", "Maximum", "Average"])
        self.tree.setAlternatingRowColors(True)
        self.tree.setRootIsDecorated(True)
        self.tree.setUniformRowHeights(True)
        self.tree.setIndentation(18)
        header = self.tree.header()
        header.setSectionResizeMode(COL_SENSOR, QHeaderView.ResizeMode.Stretch)
        for col in (COL_CURRENT, COL_MIN, COL_MAX, COL_AVG):
            header.setSectionResizeMode(col, QHeaderView.ResizeMode.Fixed)
            self.tree.setColumnWidth(col, 110)
            self.tree.headerItem().setTextAlignment(
                col, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

        layout = QVBoxLayout()
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.tree)
        container = QWidget()
        container.setLayout(layout)
        self.setCentralWidget(container)

    # -- structure ----------------------------------------------------
    def _component_map(self):
        stats = self.system_stats.stats
        return {
            "CPU": [
                "CPU Usage", "CPU Frequency", "CPU Temperature",
                *[k for k in sorted(stats) if "Tccd" in k],
            ],
            "GPU": [
                "GPU Usage", "GPU Temperature", "GPU Core Frequency",
                "GPU Power", "GPU Memory", "GPU Memory Frequency",
                "GPU Memory Usage", "GPU Memory Controller Usage",
                "GPU Fan Speed",
                *sorted((k for k in stats if k.startswith("GPU Fan Speed RPM ")),
                        key=lambda x: int(x.split()[-1])),
                "GPU Throttle Temperature", "iGPU Temperature",
            ],
            "RAM": [
                "RAM Usage", "RAM Used", "RAM Frequency",
                *[k for k in sorted(stats) if "DIMM" in k],
                "Swap Usage",
            ],
            "Storage": [k for k in sorted(stats) if k.startswith("NVMe")],
        }

    def _ensure_item(self, parent, key, label=None):
        item = self._items.get(key)
        if item is None:
            item = QTreeWidgetItem(parent)
            item.setText(COL_SENSOR, label or key)
            item.setIcon(COL_SENSOR, self._icons[_category(key)])
            for col in (COL_CURRENT, COL_MIN, COL_MAX, COL_AVG):
                item.setTextAlignment(
                    col, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self._items[key] = item
        return item

    # -- rendering ----------------------------------------------------
    @staticmethod
    def fmt(value, unit):
        if unit in ("MHz", "MiB", "RPM"):
            return f"{value:,.0f} {unit}"
        if unit in ("°C", "%", "W", "GiB"):
            return f"{value:.1f} {unit}"
        return f"{value} {unit}"

    def _unit(self, key):
        if key.startswith("Core "):
            return "MHz"
        if "RPM" in key:
            return "RPM"
        return self.system_stats.units.get(key, "")

    def _current_brush(self, key, value):
        """Plain current values; red only when a threshold is crossed."""
        hot = (
            (key == "CPU Temperature" and value > 85)
            or (key == "GPU Temperature" and value > 85)
            or ("DIMM" in key and value > 65)
            or (key.startswith("NVMe") and value > 75)
        )
        return QBrush(QColor("#e74c3c")) if hot else QBrush()

    def _update_item(self, key):
        values = self.system_stats.stats.get(key)
        if not values:
            return
        item = self._items[key]
        unit = self._unit(key)
        current = values[-1]
        item.setText(COL_CURRENT, self.fmt(current, unit))
        item.setText(COL_MIN, self.fmt(min(values), unit))
        item.setText(COL_MAX, self.fmt(max(values), unit))
        item.setText(COL_AVG, self.fmt(sum(values) / len(values), unit))
        bold = QFont()
        bold.setBold(True)
        item.setFont(COL_CURRENT, bold)
        item.setForeground(COL_CURRENT, self._current_brush(key, current))

    def refresh(self):
        stats = self.system_stats.stats
        for component, keys in self._component_map().items():
            present = [k for k in keys if stats.get(k)]
            if not present:
                continue
            parent = self._components.get(component)
            if parent is None:
                name = self.system_stats.component_names.get(component, component)
                label = name if name == component else f"{name} ({component})"
                parent = QTreeWidgetItem(self.tree)
                parent.setText(COL_SENSOR, label)
                bold = QFont()
                bold.setBold(True)
                parent.setFont(COL_SENSOR, bold)
                parent.setExpanded(True)
                self._components[component] = parent
            for key in present:
                self._ensure_item(parent, key)
                self._update_item(key)
                if key == "CPU Frequency":
                    self._refresh_cores(parent)

    def _refresh_cores(self, cpu_parent):
        freq_item = self._items.get("CPU Frequency")
        if freq_item is None:
            return
        core_keys = sorted(
            (k for k in self.system_stats.stats if k.startswith("Core ")),
            key=lambda x: int(x.split()[1]))
        for key in core_keys:
            self._ensure_item(freq_item, key)
            self._update_item(key)
        if not self._components.get("_cores_init"):
            freq_item.setExpanded(self.per_core_expanded)
            self._components["_cores_init"] = True

    # -- actions ------------------------------------------------------
    def _toggle_per_core(self, checked):
        self.per_core_expanded = checked
        self.settings.setValue("cpu_expanded", checked)
        freq_item = self._items.get("CPU Frequency")
        if freq_item is not None:
            freq_item.setExpanded(checked)

    def restore_from_tray(self):
        self.showNormal()
        self.activateWindow()

    def open_settings(self):
        self.settings_window = SettingsWindow()
        self.settings_window.show()
        self.settings_window.destroyed.connect(self.apply_settings)

    def apply_settings(self):
        self.poller.interval_ms = self.settings.value(
            "polling_interval", 1000, type=int)
        self.setStyleSheet(get_stylesheet(self.settings.value("theme", "dark")))
        self.per_core_action.setChecked(
            self.settings.value("cpu_expanded", False, type=bool))

    def quit_app(self):
        self.poller.running = False
        self.poller.wait(2000)
        QApplication.instance().quit()

    def closeEvent(self, event):
        event.ignore()
        self.hide()


if __name__ == "__main__":
    if "--cli" in sys.argv:
        sys.argv.remove("--cli")
        from cli import main as cli_main
        sys.exit(cli_main(sys.argv[1:]))
    app = QApplication(sys.argv)
    window = LinfoApp()
    sys.exit(app.exec())
