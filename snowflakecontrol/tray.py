"""The tray icon itself: menu, tooltip, animation loop and notifications."""

from __future__ import annotations

from PySide6.QtCore import QObject, QTimer, Qt
from PySide6.QtGui import QAction, QActionGroup, QIcon
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from . import __version__, icons, updater
from .config import APP_NAME, CONFIG_FILE, STATES

STATE_LABELS = dict(STATES)

NAT_LABELS = {
    "unrestricted": "unrestricted",
    "restricted": "restricted",
    "unknown": "not measured yet",
}


def fmt_kb(kb: float) -> str:
    if kb < 1024:
        return f"{kb:.0f} KB"
    if kb < 1024 * 1024:
        return f"{kb / 1024:.1f} MB"
    return f"{kb / 1024 / 1024:.2f} GB"


def fmt_rate(kbs: float) -> str:
    if kbs < 1024:
        return f"{kbs:.1f} KB/s"
    return f"{kbs / 1024:.2f} MB/s"


def people(n: int | None) -> str:
    if n is None:
        return "unknown"
    if n == 0:
        return "nobody"
    if n == 1:
        return "1 person"
    return f"{n} people"


class SnowflakeTray(QObject):
    def __init__(self, cfg, monitor, parent=None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.monitor = monitor
        self.settings_dialog = None

        self.phase = 0.0
        self._last_state = ""
        self._last_tier_rank = 0

        self.tray = QSystemTrayIcon(parent)
        self.tray.setIcon(icons.app_icon())
        self.tray.activated.connect(self._on_activated)

        self.updater = updater.Updater(
            self, name=APP_NAME, package="snowflake-control-kde",
            launcher="/usr/bin/snowflake-control", version=__version__,
            github="Kxinha/Snowflake-Control-KDE",
            gitlab="kxinha/Snowflake-Control-KDE", tray=self.tray)

        self.menu = QMenu()
        self.tray.setContextMenu(self.menu)
        self.menu.aboutToShow.connect(self.rebuild_menu)

        self.anim = QTimer(self)
        self.anim.timeout.connect(self._tick)

        monitor.changed.connect(self.refresh)
        monitor.natChanged.connect(self._on_nat)
        monitor.clientsChanged.connect(self._on_clients)
        monitor.summary.connect(self._on_summary)
        monitor.failed.connect(self._on_failed)

        self.apply_settings()
        self.rebuild_menu()
        self.refresh()

    # ------------------------------------------------------------------ setup
    def show(self) -> None:
        self.tray.show()

    def apply_settings(self) -> None:
        fps = max(1, min(60, int(self.cfg.get("animation_fps", 20))))
        self.anim.setInterval(int(1000 / fps))
        self.monitor.reload_intervals()
        self._restart_anim_if_needed()
        self.refresh()

    def _current_animation(self) -> str:
        state = self.monitor.state()
        anim = self.cfg.animation_for(state)
        if anim == "none":
            return "none"
        if state in ("idle", "stopped", "disabled") and not self.cfg.get("animate_when_idle", True):
            return "none"
        return anim

    def _restart_anim_if_needed(self) -> None:
        if self._current_animation() == "none":
            self.anim.stop()
            self.phase = 0.0
        elif not self.anim.isActive():
            self.anim.start()

    def _tick(self) -> None:
        fps = max(1, min(60, int(self.cfg.get("animation_fps", 20))))
        speed = max(0.1, min(4.0, float(self.cfg.get("animation_speed", 1.0))))
        self.phase = (self.phase + speed / (fps * 2.0)) % 1.0
        self._paint()

    # ------------------------------------------------------------------ paint
    def _ctx(self) -> icons.RenderCtx:
        snap = self.monitor.snapshot()
        clients = snap["clients"] or 0
        badge = bool(self.cfg.get("show_count_badge", True))
        if clients == 0 and not self.cfg.get("badge_when_zero", False):
            badge = False
        if not snap["active"]:
            badge = False
        rate = max(snap["rate_in"], snap["rate_out"])
        return icons.RenderCtx(
            clients=clients,
            capacity=snap["capacity"],
            load=min(1.0, rate / 512.0),
            thickness=float(self.cfg.get("icon_thickness", 1.15)),
            padding=float(self.cfg.get("icon_padding", 0.02)),
            scale=float(self.cfg.get("icon_scale", 1.18)),
            badge=badge,
            badge_style=str(self.cfg.get("badge_style", "circle")),
            badge_position=str(self.cfg.get("badge_position", "br")),
            badge_color=str(self.cfg.get("badge_color", "#0d1117")),
            badge_text_color=str(self.cfg.get("badge_text_color", "#ffffff")),
        )

    def _paint(self) -> None:
        state = self.monitor.state()
        color = self.cfg.color_for(state)
        if self.cfg.get("badge_use_state_color", True):
            pass
        icon = icons.render_icon(
            str(self.cfg.get("icon_style", "snowflake")),
            color,
            self._current_animation(),
            self.phase,
            self._ctx(),
        )
        self.tray.setIcon(icon)

    def refresh(self) -> None:
        snap = self.monitor.snapshot()
        state = snap["state"]

        if state != self._last_state:
            self._last_state = state
            self._restart_anim_if_needed()

        if self.cfg.get("hide_when_stopped", False) and state in ("stopped", "disabled"):
            self.tray.hide()
        elif not self.tray.isVisible():
            self.tray.show()

        self._paint()
        self.tray.setToolTip(self._tooltip(snap))

    def _tooltip(self, snap: dict) -> str:
        lines = [f"{APP_NAME} - {STATE_LABELS.get(snap['state'], snap['state'])}"]
        if not self.cfg.get("tooltip_details", True):
            return lines[0]

        if snap["active"]:
            src = {"verbose": "exact", "sockets": "rough estimate",
                   "activity": "not counted", "unavailable": "not counted",
                   "none": "unknown"}.get(snap["count_source"], "")
            cap = f" of {snap['capacity']}" if snap["capacity"] else ""
            if snap["clients"] is None:
                lines.append("Helping: not counted "
                             "(turn on verbose logging for an exact count)")
            else:
                lines.append(f"Helping: {people(snap['clients'])}{cap} ({src})")
            lines.append(f"NAT: {NAT_LABELS.get(snap['nat'], snap['nat'])}")
            if snap["metrics_ok"]:
                lines.append(f"Relayed: {fmt_kb(snap['traffic_in_kb'])} in / "
                             f"{fmt_kb(snap['traffic_out_kb'])} out")
                if snap["rate_in"] or snap["rate_out"]:
                    lines.append(f"Now: {fmt_rate(snap['rate_in'])} in / "
                                 f"{fmt_rate(snap['rate_out'])} out")
            s = snap["summary"]
            if s:
                lines.append(f"Last {s['period']}: {s['connections']} connections")
        elif snap["installed"]:
            lines.append("The proxy is not running.")
        else:
            lines.append("No snowflake-proxy unit found.")

        if snap["nat"] == "restricted" and snap["active"]:
            lines.append("Restricted NAT limits how often the broker picks you.")
        return "\n".join(lines)

    # ------------------------------------------------------------------ menu
    def rebuild_menu(self) -> None:
        snap = self.monitor.snapshot()
        m = self.menu
        m.clear()

        header = m.addAction(f"{APP_NAME} - {STATE_LABELS.get(snap['state'], snap['state'])}")
        header.setEnabled(False)

        if snap["active"]:
            cap = f" of {snap['capacity']}" if snap["capacity"] else ""
            a = m.addAction("Clients not counted"
                            if snap["clients"] is None
                            else f"Helping {people(snap['clients'])}{cap}")
            a.setEnabled(False)
            a = m.addAction(f"NAT: {NAT_LABELS.get(snap['nat'], snap['nat'])}")
            a.setEnabled(False)
            if snap["metrics_ok"]:
                a = m.addAction(f"Relayed {fmt_kb(snap['traffic_in_kb'])} in / "
                                f"{fmt_kb(snap['traffic_out_kb'])} out")
                a.setEnabled(False)
            s = snap["summary"]
            if s:
                a = m.addAction(f"Last {s['period']}: {s['connections']} connections")
                a.setEnabled(False)

        m.addSeparator()

        if not snap["installed"]:
            m.addAction("Create the proxy unit...", self._create_unit)
        elif snap["active"]:
            m.addAction("Stop", self._stop)
            m.addAction("Restart", self.monitor.restart_service)
        else:
            m.addAction("Start", self.monitor.start_service)

        if snap["installed"]:
            act = QAction("Start with the system", m)
            act.setCheckable(True)
            act.setChecked(snap["autostart"])
            act.toggled.connect(self._set_autostart)
            m.addAction(act)

        m.addSeparator()

        style_menu = m.addMenu("Icon")
        group = QActionGroup(style_menu)
        group.setExclusive(True)
        current = str(self.cfg.get("icon_style", "snowflake"))
        for key, label in icons.ICON_STYLES:
            act = QAction(label, style_menu)
            act.setCheckable(True)
            act.setChecked(key == current)
            act.triggered.connect(lambda _c=False, k=key: self._set_style(k))
            group.addAction(act)
            style_menu.addAction(act)

        quiet = QAction("Silence notifications", m)
        quiet.setCheckable(True)
        quiet.setChecked(not self.cfg.get("notifications_enabled", True))
        quiet.toggled.connect(self._set_quiet)
        m.addAction(quiet)

        m.addAction("Settings...", self.open_settings)
        m.addSeparator()
        m.addAction("Copy status", self._copy_status)
        m.addAction("Open log", self._open_log)
        m.addAction("Open config folder", self._open_config)
        m.addSeparator()
        self.updater.add_to(m)
        m.addAction("About", self._about)
        m.addAction("Quit", self._quit)

    # ------------------------------------------------------------------ acts
    def _set_quiet(self, quiet: bool) -> None:
        self.cfg["notifications_enabled"] = not quiet
        self.cfg.save()

    def _set_style(self, key: str) -> None:
        self.cfg["icon_style"] = key
        self.cfg.save()
        self._paint()

    def _set_autostart(self, enabled: bool) -> None:
        ok, err = self.monitor.set_autostart(enabled)
        if not ok:
            self._warn("Could not change autostart", err)

    def _create_unit(self) -> None:
        ok, err = self.monitor.create_quadlet()
        if ok:
            self._notify(APP_NAME, "Proxy unit created. Start it from the menu.")
        else:
            self._warn("Could not create the unit", err)

    def _stop(self) -> None:
        if self.cfg.get("confirm_stop", True):
            box = QMessageBox(QMessageBox.Question, APP_NAME,
                              "Stop the Snowflake proxy?\n\n"
                              "People currently using you to reach Tor will be cut off.",
                              QMessageBox.Yes | QMessageBox.No)
            box.setWindowIcon(icons.app_icon())
            if box.exec() != QMessageBox.Yes:
                return
        self.monitor.stop_service()

    def _copy_status(self) -> None:
        snap = self.monitor.snapshot()
        text = "\n".join([
            f"{APP_NAME} status",
            f"  state     : {STATE_LABELS.get(snap['state'], snap['state'])}",
            f"  helping   : {people(snap['clients'])} ({snap['count_source']})",
            f"  capacity  : {snap['capacity'] or 'unlimited'}",
            f"  NAT       : {NAT_LABELS.get(snap['nat'], snap['nat'])}",
            f"  ports     : {snap['port_range'] or 'automatic'}",
            f"  relayed   : {fmt_kb(snap['traffic_in_kb'])} in / {fmt_kb(snap['traffic_out_kb'])} out",
        ])
        QApplication.clipboard().setText(text)
        self._notify(APP_NAME, "Status copied to the clipboard.")

    def _open_log(self) -> None:
        from PySide6.QtCore import QProcess
        QProcess.startDetached("x-terminal-emulator", ["-e", "journalctl", "--user", "-u",
                                                       self.monitor.unit, "-f"]) or \
            QProcess.startDetached("konsole", ["-e", "journalctl", "--user", "-u",
                                               self.monitor.unit, "-f"])

    def _open_config(self) -> None:
        from PySide6.QtGui import QDesktopServices
        from PySide6.QtCore import QUrl
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(CONFIG_FILE.parent)))

    def open_settings(self) -> None:
        from .settings import SettingsDialog
        if self.settings_dialog is None:
            self.settings_dialog = SettingsDialog(self.cfg, self.monitor)
            self.settings_dialog.applied.connect(self._on_settings_applied)
        self.settings_dialog.load_from_config()
        self.settings_dialog.show()
        self.settings_dialog.raise_()
        self.settings_dialog.activateWindow()

    def _on_settings_applied(self) -> None:
        self.cfg.save()
        self.apply_settings()

    def _about(self) -> None:
        box = QMessageBox(QMessageBox.NoIcon, f"About {APP_NAME}", "")
        box.setWindowIcon(icons.app_icon())
        box.setTextFormat(Qt.RichText)
        box.setText(
            f"<b>{APP_NAME} {__version__}</b><br><br>"
            "A tray icon for a standalone Tor Snowflake proxy.<br>"
            "Start it, stop it, tune every proxy flag, and watch how many<br>"
            "censored users you are carrying right now.<br><br>"
            "<a href='https://snowflake.torproject.org/'>snowflake.torproject.org</a>"
        )
        box.exec()

    def _quit(self) -> None:
        if self.cfg.get("stop_proxy_with_tray", False):
            self.monitor.stop_service()
        self.monitor.shutdown()
        QApplication.quit()

    def _on_activated(self, reason) -> None:
        action = str(self.cfg.get("click_action", "menu"))
        if reason != QSystemTrayIcon.Trigger:
            return
        if action == "toggle":
            if self.monitor.active:
                self._stop()
            else:
                self.monitor.start_service()
        elif action == "settings":
            self.open_settings()
        elif action == "menu":
            self.menu.popup(self.tray.geometry().center())

    # ------------------------------------------------------------------ notes
    def _notify(self, title: str, body: str) -> None:
        if not self.cfg.get("notifications_enabled", True):
            return
        self.tray.showMessage(title, body, QSystemTrayIcon.Information, 5000)

    def _tier_rank(self, n: int) -> int:
        return ["idle", "one", "few", "many", "crowd"].index(self.cfg.tier_for(n))

    def _on_clients(self, before: int, after: int) -> None:
        if after > before and self.cfg.get("notify_on_connect", False):
            self._notify(APP_NAME, f"Someone connected. Now helping {people(after)}.")
        elif after < before and self.cfg.get("notify_on_disconnect", False):
            self._notify(APP_NAME, f"Someone disconnected. Now helping {people(after)}.")

        if self.cfg.get("notify_on_milestone", True):
            rank = self._tier_rank(after)
            if rank > self._last_tier_rank:
                labels = {1: "Someone is using your proxy.",
                          2: "A few people are using your proxy.",
                          3: f"{after} people are using your proxy.",
                          4: f"Over {self.cfg.get('tier_crowd_min', 100)} people are using your proxy."}
                if rank in labels:
                    self._notify(APP_NAME, labels[rank])
            self._last_tier_rank = rank
        self.refresh()

    def _on_nat(self, nat: str) -> None:
        if not self.cfg.get("notify_on_nat_change", True):
            return
        if nat == "restricted":
            self._notify(APP_NAME,
                         "NAT is restricted. The broker will rarely pick you.\n"
                         "Set an ephemeral port range and forward it on your router.")
        elif nat == "unrestricted":
            self._notify(APP_NAME, "NAT is unrestricted. You are fully reachable.")

    def _on_summary(self, s: dict) -> None:
        if not self.cfg.get("notify_on_summary", False):
            return
        self._notify(APP_NAME,
                     f"Last {s['period']}: {s['connections']} connections, "
                     f"{fmt_kb(s['in_kb'])} in / {fmt_kb(s['out_kb'])} out.")

    def _on_failed(self, result: str) -> None:
        if self.cfg.get("notify_on_failure", True):
            self._notify(APP_NAME, f"The proxy service stopped ({result}).")

    def _warn(self, title: str, text: str) -> None:
        box = QMessageBox(QMessageBox.Warning, title, text or "Unknown error.")
        box.setWindowIcon(icons.app_icon())
        box.exec()
