"""The settings window: everything the proxy can do, without touching a terminal."""

from __future__ import annotations

import re

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from . import icons
from .config import APP_NAME, COLOR_PRESETS, STATES
from .proxy import COVERT_DTLS_CHOICES, FLAG_SPECS

PREVIEW_PX = 40


class ColorButton(QPushButton):
    """A swatch that opens a colour picker."""

    changed = Signal(str)

    def __init__(self, color: str, parent=None) -> None:
        super().__init__(parent)
        self._color = color
        self.setFixedSize(46, 24)
        self.clicked.connect(self._pick)
        self._refresh()

    def color(self) -> str:
        return self._color

    def set_color(self, color: str) -> None:
        self._color = color
        self._refresh()

    def _refresh(self) -> None:
        c = QColor(self._color)
        text = "#000000" if c.lightnessF() > 0.55 else "#ffffff"
        self.setStyleSheet(
            f"background-color:{self._color}; color:{text};"
            "border:1px solid rgba(128,128,128,0.6); border-radius:4px;"
            "font-size:10px; font-family:monospace;")
        self.setText(self._color.lstrip("#").upper())

    def _pick(self) -> None:
        c = QColorDialog.getColor(QColor(self._color), self, "Pick a colour")
        if c.isValid():
            self.set_color(c.name())
            self.changed.emit(self._color)


class StatePreview(QLabel):
    """One animated swatch showing exactly what the tray will look like."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedSize(PREVIEW_PX + 6, PREVIEW_PX + 6)
        self.setAlignment(Qt.AlignCenter)
        self.style_key = "snowflake"
        self.color = "#58a6ff"
        self.animation = "none"
        self.ctx = icons.RenderCtx()

    def paint(self, phase: float) -> None:
        self.setPixmap(icons.render_pixmap(PREVIEW_PX, self.style_key, self.color,
                                           self.animation, phase, self.ctx))


class SettingsDialog(QDialog):
    applied = Signal()

    def __init__(self, cfg, monitor, parent=None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.monitor = monitor
        self.setWindowTitle(f"{APP_NAME} settings")
        self.setWindowIcon(icons.app_icon())
        self.resize(760, 620)

        self._phase = 0.0
        self._previews: dict[str, StatePreview] = {}
        self._color_buttons: dict[str, ColorButton] = {}
        self._anim_combos: dict[str, QComboBox] = {}
        self._flag_widgets: dict[str, QWidget] = {}

        tabs = QTabWidget(self)
        tabs.addTab(self._build_appearance(), "Appearance")
        tabs.addTab(self._build_states(), "States")
        tabs.addTab(self._build_proxy(), "Proxy")
        tabs.addTab(self._build_counting(), "Counting")
        tabs.addTab(self._build_behaviour(), "Behaviour")
        tabs.addTab(self._build_network(), "Network")

        buttons = QDialogButtonBox(
            QDialogButtonBox.Ok | QDialogButtonBox.Apply |
            QDialogButtonBox.Cancel | QDialogButtonBox.RestoreDefaults)
        buttons.accepted.connect(self._ok)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.Apply).clicked.connect(self._apply)
        buttons.button(QDialogButtonBox.RestoreDefaults).clicked.connect(self._restore)

        root = QVBoxLayout(self)
        root.addWidget(tabs)
        root.addWidget(buttons)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._animate)
        self._timer.start(50)

        self.load_from_config()

    # ------------------------------------------------------------ appearance
    def _build_appearance(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)

        shape = QGroupBox("Shape")
        form = QFormLayout(shape)
        self.style_combo = QComboBox()
        for key, label in icons.ICON_STYLES:
            self.style_combo.addItem(label, key)
        self.style_combo.currentIndexChanged.connect(self._sync_previews)
        form.addRow("Icon style", self.style_combo)

        self.thickness = QDoubleSpinBox()
        self.thickness.setRange(0.4, 2.5)
        self.thickness.setSingleStep(0.1)
        self.thickness.valueChanged.connect(self._sync_previews)
        form.addRow("Stroke weight", self.thickness)

        self.padding = QDoubleSpinBox()
        self.padding.setRange(0.0, 0.30)
        self.padding.setSingleStep(0.02)
        self.padding.valueChanged.connect(self._sync_previews)
        form.addRow("Padding", self.padding)

        self.icon_scale = QDoubleSpinBox()
        self.icon_scale.setRange(0.60, 1.60)
        self.icon_scale.setSingleStep(0.05)
        self.icon_scale.setToolTip(
            "How much of the tray cell the icon fills. Raise it if the icon "
            "looks small next to your other tray icons.")
        self.icon_scale.valueChanged.connect(self._sync_previews)
        form.addRow("Icon size", self.icon_scale)
        lay.addWidget(shape)

        motion = QGroupBox("Motion")
        form = QFormLayout(motion)
        self.speed = QDoubleSpinBox()
        self.speed.setRange(0.25, 3.0)
        self.speed.setSingleStep(0.25)
        form.addRow("Animation speed", self.speed)
        self.fps = QSpinBox()
        self.fps.setRange(5, 60)
        self.fps.setSuffix(" fps")
        form.addRow("Frame rate", self.fps)
        self.animate_idle = QCheckBox("Keep animating while nobody is connected")
        form.addRow("", self.animate_idle)
        lay.addWidget(motion)

        colour = QGroupBox("Colour")
        form = QFormLayout(colour)
        self.preset_combo = QComboBox()
        self.preset_combo.addItem("Custom", "")
        for name in COLOR_PRESETS:
            self.preset_combo.addItem(name, name)
        self.preset_combo.activated.connect(self._apply_preset)
        form.addRow("Preset", self.preset_combo)
        self.monochrome = QCheckBox("Use one colour for every state")
        self.monochrome.toggled.connect(self._sync_previews)
        form.addRow("", self.monochrome)
        self.mono_color = ColorButton("#c9d1d9")
        self.mono_color.changed.connect(lambda *_: self._sync_previews())
        form.addRow("Single colour", self.mono_color)
        lay.addWidget(colour)

        badge = QGroupBox("Count badge")
        form = QFormLayout(badge)
        self.badge_on = QCheckBox("Show the number of connected people on the icon")
        self.badge_on.toggled.connect(self._sync_previews)
        form.addRow("", self.badge_on)
        self.badge_style = QComboBox()
        for key, label in icons.BADGE_STYLES:
            self.badge_style.addItem(label, key)
        self.badge_style.currentIndexChanged.connect(self._sync_previews)
        form.addRow("Badge style", self.badge_style)
        self.badge_pos = QComboBox()
        for key, label in icons.BADGE_POSITIONS:
            self.badge_pos.addItem(label, key)
        self.badge_pos.currentIndexChanged.connect(self._sync_previews)
        form.addRow("Badge corner", self.badge_pos)
        self.badge_zero = QCheckBox("Show the badge even when it is zero")
        self.badge_zero.toggled.connect(self._sync_previews)
        form.addRow("", self.badge_zero)
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        self.badge_bg = ColorButton("#0d1117")
        self.badge_bg.changed.connect(lambda *_: self._sync_previews())
        self.badge_fg = ColorButton("#ffffff")
        self.badge_fg.changed.connect(lambda *_: self._sync_previews())
        rl.addWidget(QLabel("background"))
        rl.addWidget(self.badge_bg)
        rl.addWidget(QLabel("text"))
        rl.addWidget(self.badge_fg)
        rl.addStretch(1)
        form.addRow("Badge colours", row)
        lay.addWidget(badge)

        lay.addStretch(1)
        return page

    # ---------------------------------------------------------------- states
    def _build_states(self) -> QWidget:
        outer = QWidget()
        ol = QVBoxLayout(outer)
        hint = QLabel("Every state gets its own colour and its own animation. "
                      "The swatches animate exactly like the tray will.")
        hint.setWordWrap(True)
        ol.addWidget(hint)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        grid = QGridLayout(inner)
        grid.setColumnStretch(1, 1)

        for col, title in enumerate(("Preview", "State", "Colour", "Animation")):
            lbl = QLabel(f"<b>{title}</b>")
            grid.addWidget(lbl, 0, col)

        for row, (key, label) in enumerate(STATES, start=1):
            prev = StatePreview()
            self._previews[key] = prev
            grid.addWidget(prev, row, 0)
            grid.addWidget(QLabel(label), row, 1)

            btn = ColorButton(self.cfg.color_for(key))
            btn.changed.connect(lambda *_: self._sync_previews())
            self._color_buttons[key] = btn
            grid.addWidget(btn, row, 2)

            combo = QComboBox()
            for akey, alabel in icons.ANIMATIONS:
                combo.addItem(alabel, akey)
            combo.currentIndexChanged.connect(self._sync_previews)
            self._anim_combos[key] = combo
            grid.addWidget(combo, row, 3)

        scroll.setWidget(inner)
        ol.addWidget(scroll)

        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        b = QPushButton("Same animation for every state...")
        b.clicked.connect(self._bulk_animation)
        rl.addWidget(b)
        rl.addStretch(1)
        ol.addWidget(row)
        return outer

    def _bulk_animation(self) -> None:
        dlg = QDialog(self)
        dlg.setWindowTitle("Animation for every state")
        lay = QVBoxLayout(dlg)
        combo = QComboBox()
        for akey, alabel in icons.ANIMATIONS:
            combo.addItem(alabel, akey)
        lay.addWidget(combo)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        if dlg.exec() == QDialog.Accepted:
            key = combo.currentData()
            for combo_w in self._anim_combos.values():
                idx = combo_w.findData(key)
                if idx >= 0:
                    combo_w.setCurrentIndex(idx)
            self._sync_previews()

    # ----------------------------------------------------------------- proxy
    def _build_proxy(self) -> QWidget:
        outer = QWidget()
        ol = QVBoxLayout(outer)
        note = QLabel("These are the proxy's own command-line flags. Saving rewrites "
                      "the quadlet unit and restarts the proxy.")
        note.setWordWrap(True)
        ol.addWidget(note)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        inner = QWidget()
        form = QFormLayout(inner)

        for name, kind, default, label, helptext in FLAG_SPECS:
            widget: QWidget
            if kind == "bool":
                widget = QCheckBox()
            elif kind in ("uint", "int"):
                widget = QSpinBox()
                widget.setRange(0, 65535)
            elif kind == "enum":
                widget = QComboBox()
                for choice in COVERT_DTLS_CHOICES:
                    widget.addItem(choice, choice)
            elif kind == "range":
                widget = QWidget()
                rl = QHBoxLayout(widget)
                rl.setContentsMargins(0, 0, 0, 0)
                lo, hi = QSpinBox(), QSpinBox()
                for sb in (lo, hi):
                    sb.setRange(0, 65535)
                suggest = QPushButton("Suggest")
                suggest.setToolTip("Pick a range wide enough for the capacity.")
                suggest.clicked.connect(self._suggest_ports)
                rl.addWidget(lo)
                rl.addWidget(QLabel(":"))
                rl.addWidget(hi)
                rl.addWidget(suggest)
                rl.addStretch(1)
                widget.lo, widget.hi = lo, hi
                lo.valueChanged.connect(self._check_ports)
                hi.valueChanged.connect(self._check_ports)
            else:
                widget = QLineEdit()
            if helptext:
                widget.setToolTip(helptext)
            self._flag_widgets[name] = widget

            caption = QLabel(label)
            if helptext:
                caption.setToolTip(helptext)
            form.addRow(caption, widget)

        self.port_warning = QLabel()
        self.port_warning.setWordWrap(True)
        self.port_warning.setStyleSheet("color:#d29922;")
        form.addRow("", self.port_warning)

        scroll.setWidget(inner)
        ol.addWidget(scroll)
        return outer

    def _suggest_ports(self) -> None:
        cap = self._flag_widgets["capacity"].value() or 10
        width = max(200, cap * 100)
        lo = 40000
        hi = min(60000, lo + width)
        w = self._flag_widgets["ephemeral-ports-range"]
        w.lo.setValue(lo)
        w.hi.setValue(hi)

    def _check_ports(self) -> None:
        w = self._flag_widgets["ephemeral-ports-range"]
        lo, hi = w.lo.value(), w.hi.value()
        cap = self._flag_widgets["capacity"].value()
        if lo == 0 and hi == 0:
            self.port_warning.setText(
                "No range set: the proxy uses the kernel's whole ephemeral range, "
                "which you cannot realistically forward. NAT will stay restricted.")
            return
        if hi <= lo:
            self.port_warning.setText("The high port must be above the low port.")
            return
        want = max(2, (cap or 10) * 2)
        if (hi - lo) < want:
            self.port_warning.setText(
                f"Range is {hi - lo} ports wide but the capacity is {cap}. "
                f"The proxy wants at least {want}. Widen it or lower the capacity.")
            return
        self.port_warning.setText(
            f"{hi - lo} ports for {cap or 'unlimited'} clients. "
            f"Forward UDP {lo}-{hi} on your router and open it in the firewall.")

    # -------------------------------------------------------------- counting
    def _build_counting(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)

        box = QGroupBox("How the live count is measured")
        form = QFormLayout(box)
        self.count_mode = QComboBox()
        self.count_mode.addItem("Automatic (exact when available)", "auto")
        self.count_mode.addItem("Exact - needs verbose logging", "verbose")
        self.count_mode.addItem("Rough estimate - UDP sockets", "sockets")
        self.count_mode.addItem("Do not count, traffic only", "activity")
        form.addRow("Method", self.count_mode)

        explain = QLabel(
            "The proxy publishes no live client counter, so this has to be derived.\n\n"
            "Exact reads the Data Channel open/close pairs out of the journal. Every "
            "connection logs exactly one open and one close, so the count is right to "
            "the connection. It needs the proxy's verbose flag, which is noisy.\n\n"
            "Rough estimate counts the UDP sockets the proxy holds. It needs no flags, "
            "but it overcounts: while an offer is pending the proxy binds one ICE "
            "socket per local IP address even with nobody connected, and that looks "
            "exactly like one connected client. Treat it as a hint, not a number.\n\n"
            "Automatic uses the exact method when verbose is on, and reports nothing "
            "rather than guessing when it is off.")
        explain.setWordWrap(True)
        form.addRow("", explain)

        self.exact_button = QPushButton("Turn on exact counting now")
        self.exact_button.setToolTip(
            "Adds -verbose to the proxy and restarts it. Costs journal noise; "
            "gives a live client count you can trust.")
        self.exact_button.clicked.connect(self._enable_exact)
        self.exact_hint = QLabel()
        self.exact_hint.setWordWrap(True)
        form.addRow("", self.exact_button)
        form.addRow("", self.exact_hint)
        lay.addWidget(box)

        tiers = QGroupBox("When does a crowd become a crowd")
        form = QFormLayout(tiers)
        self.tier_many = QSpinBox()
        self.tier_many.setRange(2, 1000)
        form.addRow("'Many' starts at", self.tier_many)
        self.tier_crowd = QSpinBox()
        self.tier_crowd.setRange(3, 100000)
        form.addRow("'A crowd' starts at", self.tier_crowd)
        lay.addWidget(tiers)

        polls = QGroupBox("Polling")
        form = QFormLayout(polls)
        self.metrics_poll = QSpinBox()
        self.metrics_poll.setRange(1000, 60000)
        self.metrics_poll.setSingleStep(500)
        self.metrics_poll.setSuffix(" ms")
        form.addRow("Metrics", self.metrics_poll)
        self.socket_poll = QSpinBox()
        self.socket_poll.setRange(1000, 60000)
        self.socket_poll.setSingleStep(500)
        self.socket_poll.setSuffix(" ms")
        form.addRow("Sockets", self.socket_poll)
        self.socket_baseline = QSpinBox()
        self.socket_baseline.setRange(0, 50)
        self.socket_baseline.setToolTip(
            "Sockets the proxy holds with nobody connected. Only used when no "
            "ephemeral port range is set.")
        form.addRow("Socket baseline", self.socket_baseline)
        self.sockets_per_client = QSpinBox()
        self.sockets_per_client.setRange(0, 32)
        self.sockets_per_client.setSpecialValueText("auto")
        self.sockets_per_client.setToolTip(
            "How many UDP sockets one client costs. ICE binds one per local IP "
            "address, so auto counts your addresses. Raise it if the estimate "
            "reads high, lower it if it reads low.")
        form.addRow("Sockets per client", self.sockets_per_client)
        lay.addWidget(polls)

        lay.addStretch(1)
        return page

    def _enable_exact(self) -> None:
        w = self._flag_widgets["verbose"]
        if w.isChecked():
            QMessageBox.information(self, APP_NAME,
                                    "Verbose logging is already on.")
            return
        if QMessageBox.question(
                self, APP_NAME,
                "Turn on the proxy's verbose logging and restart it?\n\n"
                "This is what makes the live client count exact. It also writes a "
                "lot more to the journal, including the SDP of every connection "
                "(with IP addresses scrubbed).") != QMessageBox.Yes:
            return
        w.setChecked(True)
        self._set_data(self.count_mode, "auto")
        if self._apply():
            QMessageBox.information(
                self, APP_NAME,
                "Verbose logging is on and the proxy restarted. The count is now "
                "exact from the next connection onwards.")

    def _refresh_exact_hint(self) -> None:
        verbose = bool(self._flag_widgets["verbose"].isChecked())
        mode = self.count_mode.currentData()
        self.exact_button.setEnabled(not verbose)
        if verbose:
            self.exact_hint.setText("Verbose logging is on: the count is exact.")
        elif mode == "sockets":
            self.exact_hint.setText(
                "Using the rough estimate. It can report a client that is not there.")
        elif mode == "auto":
            self.exact_hint.setText(
                "Verbose is off, so Automatic reports no count at all rather than "
                "an unreliable one.")
        else:
            self.exact_hint.setText("")

    # ------------------------------------------------------------- behaviour
    def _build_behaviour(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)

        start = QGroupBox("Starting and stopping")
        form = QFormLayout(start)
        self.autostart_tray = QCheckBox("Start this tray icon when I log in")
        form.addRow("", self.autostart_tray)
        self.start_proxy = QCheckBox("Start the proxy when the tray starts")
        form.addRow("", self.start_proxy)
        self.stop_proxy = QCheckBox("Stop the proxy when I quit the tray")
        form.addRow("", self.stop_proxy)
        self.confirm_stop = QCheckBox("Ask before stopping the proxy")
        form.addRow("", self.confirm_stop)
        lay.addWidget(start)

        ui = QGroupBox("Interface")
        form = QFormLayout(ui)
        self.click_action = QComboBox()
        for key, label in (("menu", "Open the menu"), ("toggle", "Start or stop the proxy"),
                           ("settings", "Open settings"), ("nothing", "Do nothing")):
            self.click_action.addItem(label, key)
        form.addRow("Left click", self.click_action)
        self.hide_stopped = QCheckBox("Hide the icon while the proxy is stopped")
        form.addRow("", self.hide_stopped)
        self.tooltip_details = QCheckBox("Show the full status in the tooltip")
        form.addRow("", self.tooltip_details)
        lay.addWidget(ui)

        notif = QGroupBox("Notifications")
        form = QFormLayout(notif)
        self.n_enabled = QCheckBox("Show notifications at all")
        self.n_enabled.setToolTip(
            "Turn this off to keep the tray completely quiet. Everything below "
            "stays as you set it, and comes back when you turn it on again.")
        self.n_enabled.toggled.connect(self._sync_notif_enabled)
        form.addRow("", self.n_enabled)
        self.n_connect = QCheckBox("Someone connects")
        self.n_disconnect = QCheckBox("Someone disconnects")
        self.n_milestone = QCheckBox("The crowd grows past a tier")
        self.n_nat = QCheckBox("The NAT verdict changes")
        self.n_fail = QCheckBox("The proxy stops unexpectedly")
        self.n_summary = QCheckBox("The periodic traffic summary")
        for w in (self.n_connect, self.n_disconnect, self.n_milestone,
                  self.n_nat, self.n_fail, self.n_summary):
            form.addRow("", w)
        lay.addWidget(notif)
        self._notif_children = (self.n_connect, self.n_disconnect, self.n_milestone,
                                self.n_nat, self.n_fail, self.n_summary)

        lay.addStretch(1)
        return page

    # --------------------------------------------------------------- network
    def _build_network(self) -> QWidget:
        page = QWidget()
        lay = QVBoxLayout(page)

        self.nat_box = QGroupBox("Reachability")
        form = QFormLayout(self.nat_box)
        self.nat_label = QLabel()
        self.nat_label.setWordWrap(True)
        form.addRow("", self.nat_label)
        lay.addWidget(self.nat_box)

        fw = QGroupBox("Firewall and router")
        fl = QVBoxLayout(fw)
        self.fw_text = QLabel()
        self.fw_text.setWordWrap(True)
        self.fw_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.fw_text.setStyleSheet("font-family:monospace;")
        fl.addWidget(self.fw_text)
        row = QWidget()
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        copy = QPushButton("Copy the firewall command")
        copy.clicked.connect(self._copy_fw)
        apply_fw = QPushButton("Open the port now (asks for a password)")
        apply_fw.clicked.connect(self._apply_fw)
        rl.addWidget(copy)
        rl.addWidget(apply_fw)
        rl.addStretch(1)
        fl.addWidget(row)
        lay.addWidget(fw)

        info = QLabel(
            "A restricted NAT is the single biggest thing holding a proxy back: the "
            "broker can only pair you with clients whose own NAT is unrestricted, so "
            "you sit almost idle. Fixing it takes three things:\n\n"
            "  1. an ephemeral port range set on the Proxy tab\n"
            "  2. that range opened in the local firewall\n"
            "  3. that range forwarded to this machine on your router\n\n"
            "The proxy re-tests its NAT on the interval set on the Proxy tab, so the "
            "verdict may take a while to flip after you forward the ports.")
        info.setWordWrap(True)
        lay.addWidget(info)
        lay.addStretch(1)
        return page

    def _fw_command(self) -> str:
        w = self._flag_widgets["ephemeral-ports-range"]
        lo, hi = w.lo.value(), w.hi.value()
        if hi <= lo:
            return "# Set an ephemeral port range on the Proxy tab first."
        return (f"sudo firewall-cmd --zone=public --add-port={lo}-{hi}/udp --permanent\n"
                f"sudo firewall-cmd --reload")

    def _copy_fw(self) -> None:
        from PySide6.QtWidgets import QApplication
        QApplication.clipboard().setText(self._fw_command())

    def _apply_fw(self) -> None:
        from PySide6.QtCore import QProcess
        w = self._flag_widgets["ephemeral-ports-range"]
        lo, hi = w.lo.value(), w.hi.value()
        if hi <= lo:
            QMessageBox.information(self, APP_NAME,
                                    "Set an ephemeral port range on the Proxy tab first.")
            return
        script = (f"firewall-cmd --zone=public --add-port={lo}-{hi}/udp --permanent && "
                  f"firewall-cmd --reload")
        proc = QProcess(self)
        proc.finished.connect(lambda code, _s: QMessageBox.information(
            self, APP_NAME,
            f"UDP {lo}-{hi} opened in the public zone."
            if code == 0 else
            "The firewall command did not complete. Run it yourself from the "
            "Copy button if this keeps failing."))
        proc.start("pkexec", ["sh", "-c", script])

    # ------------------------------------------------------------ load/save
    def load_from_config(self) -> None:
        cfg = self.cfg
        self._set_data(self.style_combo, cfg.get("icon_style"))
        self.thickness.setValue(float(cfg.get("icon_thickness", 1.0)))
        self.padding.setValue(float(cfg.get("icon_padding", 0.02)))
        self.icon_scale.setValue(float(cfg.get("icon_scale", 1.18)))
        self.speed.setValue(float(cfg.get("animation_speed", 1.0)))
        self.fps.setValue(int(cfg.get("animation_fps", 20)))
        self.animate_idle.setChecked(bool(cfg.get("animate_when_idle", True)))
        self.monochrome.setChecked(bool(cfg.get("monochrome", False)))
        self.mono_color.set_color(str(cfg.get("monochrome_color", "#c9d1d9")))

        self.badge_on.setChecked(bool(cfg.get("show_count_badge", True)))
        self._set_data(self.badge_style, cfg.get("badge_style"))
        self._set_data(self.badge_pos, cfg.get("badge_position"))
        self.badge_zero.setChecked(bool(cfg.get("badge_when_zero", False)))
        self.badge_bg.set_color(str(cfg.get("badge_color", "#0d1117")))
        self.badge_fg.set_color(str(cfg.get("badge_text_color", "#ffffff")))

        for key, _ in STATES:
            self._color_buttons[key].set_color(cfg.color_for(key))
            self._set_data(self._anim_combos[key], cfg.animation_for(key))

        self._set_data(self.count_mode, cfg.get("count_mode"))
        self.tier_many.setValue(int(cfg.get("tier_many_min", 10)))
        self.tier_crowd.setValue(int(cfg.get("tier_crowd_min", 100)))
        self.metrics_poll.setValue(int(cfg.get("metrics_poll_ms", 3000)))
        self.socket_poll.setValue(int(cfg.get("socket_poll_ms", 2000)))
        self.socket_baseline.setValue(int(cfg.get("socket_baseline", 0)))
        self.sockets_per_client.setValue(int(cfg.get("sockets_per_client", 0)))

        from .autostart import is_enabled
        self.autostart_tray.setChecked(is_enabled())
        self.start_proxy.setChecked(bool(cfg.get("start_proxy_with_tray", False)))
        self.stop_proxy.setChecked(bool(cfg.get("stop_proxy_with_tray", False)))
        self.confirm_stop.setChecked(bool(cfg.get("confirm_stop", True)))
        self._set_data(self.click_action, cfg.get("click_action"))
        self.hide_stopped.setChecked(bool(cfg.get("hide_when_stopped", False)))
        self.tooltip_details.setChecked(bool(cfg.get("tooltip_details", True)))
        self.n_enabled.setChecked(bool(cfg.get("notifications_enabled", True)))
        self.n_connect.setChecked(bool(cfg.get("notify_on_connect", False)))
        self.n_disconnect.setChecked(bool(cfg.get("notify_on_disconnect", False)))
        self.n_milestone.setChecked(bool(cfg.get("notify_on_milestone", True)))
        self.n_nat.setChecked(bool(cfg.get("notify_on_nat_change", True)))
        self.n_fail.setChecked(bool(cfg.get("notify_on_failure", True)))
        self.n_summary.setChecked(bool(cfg.get("notify_on_summary", False)))
        self._sync_notif_enabled()
        self.count_mode.currentIndexChanged.connect(self._refresh_exact_hint)

        self._load_flags()
        self._refresh_network()
        self._sync_previews()

    def _load_flags(self) -> None:
        self.monitor.reload_quadlet()
        flags = self.monitor.flags
        for name, kind, default, *_ in FLAG_SPECS:
            w = self._flag_widgets[name]
            value = flags.get(name, default)
            if kind == "bool":
                w.setChecked(bool(value))
            elif kind in ("uint", "int"):
                try:
                    w.setValue(int(value))
                except (TypeError, ValueError):
                    w.setValue(int(default or 0))
            elif kind == "enum":
                self._set_data(w, str(value or default))
            elif kind == "range":
                lo = hi = 0
                m = re.fullmatch(r"\s*(\d+)\s*:\s*(\d+)\s*", str(value or ""))
                if m:
                    lo, hi = int(m.group(1)), int(m.group(2))
                w.lo.setValue(lo)
                w.hi.setValue(hi)
            else:
                w.setText("" if value in (None, True, False) else str(value))
        self._check_ports()
        self._refresh_exact_hint()

    def _collect_flags(self) -> dict:
        """Only the flags actually worth writing.

        A flag left at the proxy's own default is dropped unless it was already
        spelled out in the unit. Writing defaults back would grow Exec= with
        redundant text and, worse, make every Apply look like a change and
        restart the proxy - which cuts off whoever is connected.
        """
        existing = self.monitor.flags
        defaults = {n: d for n, k, d, *_ in FLAG_SPECS}
        flags: dict = {}
        for name, kind, default, *_ in FLAG_SPECS:
            w = self._flag_widgets[name]
            if kind == "bool":
                if w.isChecked():
                    flags[name] = True
                continue
            if kind in ("uint", "int"):
                value = w.value()
            elif kind == "enum":
                value = w.currentData()
            elif kind == "range":
                lo, hi = w.lo.value(), w.hi.value()
                value = f"{lo}:{hi}" if hi > lo > 0 else ""
            else:
                value = w.text().strip()

            if value in ("", None):
                continue
            # keep it if the user changed it, or if the unit already carried it
            if str(value) == str(defaults.get(name, "")) and name not in existing:
                continue
            flags[name] = value

        if not flags.get("metrics"):
            flags.pop("metrics-port", None)
            flags.pop("metrics-address", None)
        return flags

    def _collect(self) -> dict:
        colors = {k: self._color_buttons[k].color() for k, _ in STATES}
        anims = {k: self._anim_combos[k].currentData() for k, _ in STATES}
        return {
            "icon_style": self.style_combo.currentData(),
            "icon_thickness": self.thickness.value(),
            "icon_padding": self.padding.value(),
            "icon_scale": self.icon_scale.value(),
            "animation_speed": self.speed.value(),
            "animation_fps": self.fps.value(),
            "animate_when_idle": self.animate_idle.isChecked(),
            "monochrome": self.monochrome.isChecked(),
            "monochrome_color": self.mono_color.color(),
            "colors": colors,
            "animations": anims,
            "show_count_badge": self.badge_on.isChecked(),
            "badge_style": self.badge_style.currentData(),
            "badge_position": self.badge_pos.currentData(),
            "badge_when_zero": self.badge_zero.isChecked(),
            "badge_color": self.badge_bg.color(),
            "badge_text_color": self.badge_fg.color(),
            "count_mode": self.count_mode.currentData(),
            "tier_many_min": self.tier_many.value(),
            "tier_crowd_min": self.tier_crowd.value(),
            "metrics_poll_ms": self.metrics_poll.value(),
            "socket_poll_ms": self.socket_poll.value(),
            "socket_baseline": self.socket_baseline.value(),
            "sockets_per_client": self.sockets_per_client.value(),
            "start_proxy_with_tray": self.start_proxy.isChecked(),
            "stop_proxy_with_tray": self.stop_proxy.isChecked(),
            "confirm_stop": self.confirm_stop.isChecked(),
            "click_action": self.click_action.currentData(),
            "hide_when_stopped": self.hide_stopped.isChecked(),
            "tooltip_details": self.tooltip_details.isChecked(),
            "notifications_enabled": self.n_enabled.isChecked(),
            "notify_on_connect": self.n_connect.isChecked(),
            "notify_on_disconnect": self.n_disconnect.isChecked(),
            "notify_on_milestone": self.n_milestone.isChecked(),
            "notify_on_nat_change": self.n_nat.isChecked(),
            "notify_on_failure": self.n_fail.isChecked(),
            "notify_on_summary": self.n_summary.isChecked(),
        }

    def _apply(self) -> bool:
        self.cfg.update(self._collect())
        self.cfg.save()

        from .autostart import set_enabled
        set_enabled(self.autostart_tray.isChecked())

        new_flags = self._collect_flags()
        if new_flags != self.monitor.flags:
            ok, err = self.monitor.apply_flags(new_flags)
            if not ok:
                QMessageBox.warning(self, APP_NAME,
                                    f"Could not write the proxy unit:\n{err}")
                return False
        self.applied.emit()
        self._refresh_network()
        return True

    def _ok(self) -> None:
        if self._apply():
            self.accept()

    def _restore(self) -> None:
        if QMessageBox.question(
                self, APP_NAME,
                "Reset every appearance and behaviour setting to its default?\n"
                "Proxy flags are left alone.") != QMessageBox.Yes:
            return
        self.cfg.reset()
        self.cfg.save()
        self.load_from_config()

    # ---------------------------------------------------------------- helpers
    def _sync_notif_enabled(self) -> None:
        on = self.n_enabled.isChecked()
        for w in getattr(self, "_notif_children", ()):
            w.setEnabled(on)

    @staticmethod
    def _set_data(combo: QComboBox, value) -> None:
        idx = combo.findData(value)
        combo.setCurrentIndex(idx if idx >= 0 else 0)

    def _refresh_network(self) -> None:
        snap = self.monitor.snapshot()
        nat = snap["nat"]
        if nat == "unrestricted":
            msg = ("NAT is unrestricted. The broker can pair you with anybody, "
                   "which is exactly where you want to be.")
        elif nat == "restricted":
            msg = ("NAT is restricted. You will be handed very few clients, because "
                   "the broker can only match you with unrestricted ones. Set a port "
                   "range below and forward it.")
        else:
            msg = "The proxy has not reported a NAT verdict yet."
        self.nat_label.setText(msg)
        self.fw_text.setText(self._fw_command())

    def _sync_previews(self) -> None:
        style = self.style_combo.currentData() or "snowflake"
        mono = self.monochrome.isChecked()
        sample = {"idle": 0, "one": 1, "few": 4, "many": 12, "crowd": 128}
        for key, _ in STATES:
            prev = self._previews[key]
            prev.style_key = style
            prev.color = self.mono_color.color() if mono else self._color_buttons[key].color()
            prev.animation = self._anim_combos[key].currentData() or "none"
            clients = sample.get(key, 0)
            badge = self.badge_on.isChecked() and (clients > 0 or self.badge_zero.isChecked())
            prev.ctx = icons.RenderCtx(
                clients=clients,
                capacity=self._flag_widgets["capacity"].value(),
                load=0.35,
                thickness=self.thickness.value(),
                padding=self.padding.value(),
                scale=self.icon_scale.value(),
                badge=badge,
                badge_style=self.badge_style.currentData() or "circle",
                badge_position=self.badge_pos.currentData() or "br",
                badge_color=self.badge_bg.color(),
                badge_text_color=self.badge_fg.color(),
            )

    def _apply_preset(self, index: int) -> None:
        name = self.preset_combo.itemData(index)
        if not name:
            return
        for key, value in COLOR_PRESETS[name].items():
            if key in self._color_buttons:
                self._color_buttons[key].set_color(value)
        self._sync_previews()

    def _animate(self) -> None:
        self._phase = (self._phase + 0.02 * float(self.speed.value())) % 1.0
        for prev in self._previews.values():
            prev.paint(self._phase)
