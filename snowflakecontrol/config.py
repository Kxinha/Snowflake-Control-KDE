"""Persistent configuration for Snowflake."""

from __future__ import annotations

import copy
import json
import os
from pathlib import Path

APP_NAME = "Snowflake"
APP_ID = "snowflake-control"

CONFIG_DIR = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / APP_ID
CONFIG_FILE = CONFIG_DIR / "config.json"

# The project was called snowflake-tray before it was called snowflake-control;
# carry an existing config across instead of silently resetting someone's setup.
_LEGACY_FILE = CONFIG_DIR.parent / "snowflake-tray" / "config.json"


def _migrate_legacy() -> None:
    if CONFIG_FILE.exists() or not _LEGACY_FILE.is_file():
        return
    try:
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        CONFIG_FILE.write_text(_LEGACY_FILE.read_text(encoding="utf-8"),
                               encoding="utf-8")
    except OSError:
        pass

# The states an icon can be painted in.  Everything that is configurable
# per-state (colour, animation) uses exactly these keys.
STATES = [
    ("disabled", "Disabled"),          # unit not installed / masked
    ("stopped", "Stopped"),            # installed, not running
    ("starting", "Starting"),          # started, no NAT verdict yet
    ("idle", "Idle (nobody connected)"),
    ("one", "1 person connected"),
    ("few", "A few connected"),
    ("many", "Many connected"),
    ("crowd", "A crowd connected"),
    ("warning", "Warning (restricted NAT)"),
    ("error", "Error / failed"),
]

STATE_KEYS = [k for k, _ in STATES]

# Colour presets, offered in the settings dialog.
COLOR_PRESETS: dict[str, dict[str, str]] = {
    "Ice (default)": {
        "disabled": "#6e7681", "stopped": "#8b949e", "starting": "#e3b341",
        "idle": "#58a6ff", "one": "#2dd4bf", "few": "#3fb950",
        "many": "#7ee787", "crowd": "#d2a8ff",
        "warning": "#e3b341", "error": "#f85149",
    },
    "Tor purple": {
        "disabled": "#5b5266", "stopped": "#7a6f88", "starting": "#c9a227",
        "idle": "#9a6fbf", "one": "#b07fd8", "few": "#c48fe8",
        "many": "#d7a9f5", "crowd": "#f0c8ff",
        "warning": "#e0b341", "error": "#e05252",
    },
    "Arctic mono": {
        "disabled": "#4d5566", "stopped": "#6b7688", "starting": "#9fb3c8",
        "idle": "#bcd0e5", "one": "#d6e6f5", "few": "#e4f0fa",
        "many": "#f0f7ff", "crowd": "#ffffff",
        "warning": "#c8b88a", "error": "#d98a8a",
    },
    "Aurora": {
        "disabled": "#4a5568", "stopped": "#718096", "starting": "#f6ad55",
        "idle": "#4fd1c5", "one": "#38b2ac", "few": "#48bb78",
        "many": "#9ae6b4", "crowd": "#b794f4",
        "warning": "#ecc94b", "error": "#fc8181",
    },
    "Neon": {
        "disabled": "#3a3a4a", "stopped": "#5a5a7a", "starting": "#ffcc00",
        "idle": "#00e5ff", "one": "#00ffa3", "few": "#39ff14",
        "many": "#aaff00", "crowd": "#ff00e5",
        "warning": "#ff9500", "error": "#ff1744",
    },
    "Warm": {
        "disabled": "#6b5d52", "stopped": "#8a7968", "starting": "#e8a33d",
        "idle": "#d98e04", "one": "#e9b949", "few": "#f0c674",
        "many": "#f7dba7", "crowd": "#ffe9c4",
        "warning": "#e07b39", "error": "#c94f4f",
    },
    "High contrast": {
        "disabled": "#808080", "stopped": "#a0a0a0", "starting": "#ffff00",
        "idle": "#00ffff", "one": "#00ff00", "few": "#00ff00",
        "many": "#ffffff", "crowd": "#ff00ff",
        "warning": "#ff8800", "error": "#ff0000",
    },
}

DEFAULT_COLORS = dict(COLOR_PRESETS["Ice (default)"])

DEFAULT_ANIMATIONS = {
    "disabled": "none",
    "stopped": "none",
    "starting": "spin",
    "idle": "breathe",
    "one": "pulse",
    "few": "ripple",
    "many": "sparkle",
    "crowd": "aurora",
    "warning": "blink",
    "error": "flash",
}

DEFAULTS: dict = {
    # ---------------- appearance ----------------
    "icon_style": "snowflake",
    "colors": DEFAULT_COLORS,
    "animations": DEFAULT_ANIMATIONS,
    "animation_speed": 1.0,          # 0.25 .. 3.0
    "animation_fps": 20,             # 5 .. 60
    "animate_when_idle": True,       # keep animating with nobody connected
    "icon_thickness": 1.15,          # 0.5 .. 2.5, stroke weight multiplier
    "icon_padding": 0.02,            # 0.0 .. 0.30, margin inside the icon
    "icon_scale": 1.18,              # 0.6 .. 1.6, how much of the tray cell to fill
    "monochrome": False,             # ignore per-state colour, paint one colour
    "monochrome_color": "#c9d1d9",

    # ---------------- count badge ----------------
    "show_count_badge": True,
    "badge_style": "circle",         # circle | pill | plain | dot
    "badge_position": "br",          # tl | tr | bl | br
    "badge_when_zero": False,
    "badge_color": "#0d1117",
    "badge_text_color": "#ffffff",
    "badge_use_state_color": True,   # badge background follows the state colour

    # ---------------- how many people ----------------
    "count_mode": "auto",            # auto | verbose | sockets | activity
    "tier_few_min": 2,
    "tier_many_min": 10,
    "tier_crowd_min": 100,
    "metrics_poll_ms": 3000,
    "socket_poll_ms": 2000,
    "socket_baseline": 0,
    "sockets_per_client": 0,         # 0 = auto (one per local IP address)            # UDP sockets held with nobody connected

    # ---------------- behaviour ----------------
    "start_proxy_with_tray": False,
    "stop_proxy_with_tray": False,
    "hide_when_stopped": False,
    "confirm_stop": True,
    "tooltip_details": True,
    "click_action": "menu",          # menu | toggle | settings | nothing

    # ---------------- notifications ----------------
    "notifications_enabled": True,   # master switch; off silences every one below
    "notify_on_connect": False,
    "notify_on_disconnect": False,
    "notify_on_milestone": True,     # crossing a tier boundary
    "notify_on_nat_change": True,
    "notify_on_failure": True,
    "notify_on_summary": False,      # the hourly "in the last 1h" line

    # ---------------- service plumbing ----------------
    "service_name": "snowflake-proxy.service",
    "quadlet_path": "~/.config/containers/systemd/snowflake-proxy.container",
    "metrics_host": "127.0.0.1",
}


def _merge(base: dict, incoming: dict) -> dict:
    """Shallow merge, but recurse one level into the nested dicts."""
    out = copy.deepcopy(base)
    for key, value in incoming.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = {**out[key], **value}
        else:
            out[key] = value
    return out


class Config:
    def __init__(self) -> None:
        self._data = copy.deepcopy(DEFAULTS)
        self.load()

    # -- dict-ish access -------------------------------------------------
    def __getitem__(self, key: str):
        return self._data.get(key, DEFAULTS.get(key))

    def __setitem__(self, key: str, value) -> None:
        self._data[key] = value

    def get(self, key: str, default=None):
        return self._data.get(key, DEFAULTS.get(key, default))

    def update(self, values: dict) -> None:
        self._data = _merge(self._data, values)

    def as_dict(self) -> dict:
        return copy.deepcopy(self._data)

    def reset(self) -> None:
        self._data = copy.deepcopy(DEFAULTS)

    # -- per-state helpers -----------------------------------------------
    def color_for(self, state: str) -> str:
        if self._data.get("monochrome"):
            return self._data.get("monochrome_color", "#c9d1d9")
        colors = self._data.get("colors") or {}
        return colors.get(state) or DEFAULT_COLORS.get(state, "#58a6ff")

    def animation_for(self, state: str) -> str:
        anims = self._data.get("animations") or {}
        return anims.get(state) or DEFAULT_ANIMATIONS.get(state, "none")

    def tier_for(self, clients: int | None) -> str:
        """Map a live client count onto a tier state name."""
        if clients is None or clients <= 0:
            return "idle"
        if clients == 1:
            return "one"
        if clients < int(self.get("tier_many_min", 10)):
            return "few"
        if clients < int(self.get("tier_crowd_min", 100)):
            return "many"
        return "crowd"

    # -- paths ------------------------------------------------------------
    def quadlet_file(self) -> Path:
        return Path(os.path.expanduser(str(self.get("quadlet_path")))).resolve()

    # -- persistence -------------------------------------------------------
    def load(self) -> None:
        _migrate_legacy()
        try:
            raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        if isinstance(raw, dict):
            self._data = _merge(DEFAULTS, raw)

    def save(self) -> None:
        try:
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            tmp = CONFIG_FILE.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(self._data, indent=2, ensure_ascii=False) + "\n",
                           encoding="utf-8")
            tmp.replace(CONFIG_FILE)
        except OSError:
            pass
