"""Talking to the snowflake-proxy service.

Four independent sources feed the tray, because the proxy exposes no single
"clients connected right now" number:

  * systemctl  -- is it installed, running, set to start with the system
  * journal    -- NAT verdict, hourly summaries, and (only with -verbose)
                  the Data Channel open/close pairs that give an exact live count
  * metrics    -- cumulative traffic counters, when -metrics is on
  * /proc      -- UDP sockets held by the proxy, an estimate that needs no flags
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QTimer, Signal
from PySide6.QtNetwork import QNetworkAccessManager, QNetworkReply, QNetworkRequest
from PySide6.QtCore import QUrl

IMAGE = "docker.io/thetorproject/snowflake-proxy:latest"

# ---------------------------------------------------------------- log parsing
RE_NAT = re.compile(r"NAT type:\s*(\w+)")
RE_NAT_CHANGE = re.compile(r"NAT Type measurement:\s*(\w+)\s*->\s*(\w+)")
RE_DC = re.compile(r"Data Channel\s+(\S+)-(\d+)\s+(open|close)")
RE_SUMMARY = re.compile(
    r"In the last (?P<period>\S+), there were (?P<count>\d+) completed successful"
    r" connections\..*?↓\s*(?P<in>[\d.]+)\s*(?P<inu>\w+)\s*\((?P<inr>[\d.]+)"
    r"\s*(?P<inru>[\w/]+)\).*?↑\s*(?P<out>[\d.]+)\s*(?P<outu>\w+)"
    r"\s*\((?P<outr>[\d.]+)\s*(?P<outru>[\w/]+)\)"
)
RE_FAILED = re.compile(r"(\d+)\s+failed")
RE_STARTING = re.compile(r"\bProxy starting\b")

_UNITS = {"B": 1 / 1024.0, "KB": 1.0, "MB": 1024.0, "GB": 1024.0 * 1024.0,
          "TB": 1024.0 * 1024.0 * 1024.0}


def _to_kb(value: float, unit: str) -> float:
    return value * _UNITS.get(unit.upper(), 1.0)


# ---------------------------------------------------------------- flag model
# name, kind, default, label, help
FLAG_SPECS = [
    ("capacity", "uint", 10, "Maximum concurrent clients",
     "0 means unlimited. Each client costs roughly 1.5 Mbps of your upload."),
    ("ephemeral-ports-range", "range", "", "Ephemeral UDP port range",
     "Fixes the ports used for client connections so you can forward them. "
     "Must be at least twice the capacity."),
    ("metrics", "bool", False, "Expose Prometheus metrics",
     "Publishes cumulative traffic counters. The tray reads them for throughput."),
    ("metrics-port", "int", 9999, "Metrics port", ""),
    ("metrics-address", "str", "localhost", "Metrics bind address", ""),
    ("verbose", "bool", False, "Verbose logging",
     "Required for an exact live client count. Adds a lot of journal noise."),
    ("summary-interval", "dur", "1h", "Summary interval",
     "How often the proxy logs its traffic summary. 0s disables it."),
    ("poll-interval", "dur", "5s", "Broker poll interval",
     "How often to ask the broker for a client. Minimum 2s."),
    ("nat-retest-interval", "dur", "24h", "NAT re-test interval",
     "0s disables re-testing."),
    ("stun", "str", "", "STUN servers", "Comma-separated. Blank uses the defaults."),
    ("outbound-address", "str", "", "Preferred outbound address", ""),
    ("covertdtls-config", "enum", "randomizemimic", "DTLS fingerprint mode",
     "randomizemimic is recommended."),
    ("disable-stats-logger", "bool", False, "Disable the summary logger",
     "Turns off the periodic summary line the tray reads."),
    ("log-local-time", "bool", False, "Log in local time", ""),
    ("keep-local-addresses", "bool", False, "Keep LAN candidates",
     "Only useful when clients share your LAN."),
    ("allowed-relay-hostname-pattern", "str", "", "Allowed relay pattern",
     "Advanced. Blank uses snowflake.torproject.net$"),
    ("broker", "str", "", "Broker URL", "Advanced. Blank uses the default broker."),
    ("relay", "str", "", "Relay URL", "Advanced. Blank uses the default relay."),
]

COVERT_DTLS_CHOICES = ["randomizemimic", "randomize", "mimic", "disable"]

BOOL_FLAGS = {n for n, k, *_ in FLAG_SPECS if k == "bool"}
FLAG_ORDER = [n for n, *_ in FLAG_SPECS]
FLAG_DEFAULTS = {n: d for n, k, d, *_ in FLAG_SPECS}


DEFAULT_QUADLET = """\
[Unit]
Description=Snowflake proxy - helps censored users reach the Tor network
Documentation=https://snowflake.torproject.org/
After=network-online.target
Wants=network-online.target

[Container]
Image={image}
AutoUpdate=registry
Network=host
Exec={exec}

[Service]
Restart=always
RestartSec=30

[Install]
WantedBy=default.target
"""


# ---------------------------------------------------------------- quadlet I/O
@dataclass
class Quadlet:
    path: Path
    text: str = ""
    flags: dict = field(default_factory=dict)
    exists: bool = False

    @classmethod
    def load(cls, path: Path) -> "Quadlet":
        try:
            text = path.read_text(encoding="utf-8")
            exists = True
        except OSError:
            text, exists = "", False
        q = cls(path=path, text=text, exists=exists)
        q.flags = q._parse_exec()
        return q

    # -- Exec= -----------------------------------------------------------
    def _exec_line(self) -> str:
        """Return the Exec= value, joining backslash continuations."""
        out, collecting = [], False
        for raw in self.text.splitlines():
            line = raw.rstrip()
            if not collecting:
                if re.match(r"^\s*Exec\s*=", line):
                    collecting = True
                    line = line.split("=", 1)[1]
                else:
                    continue
            if line.endswith("\\"):
                out.append(line[:-1])
            else:
                out.append(line)
                break
        return " ".join(out).strip()

    def _parse_exec(self) -> dict:
        try:
            argv = shlex.split(self._exec_line())
        except ValueError:
            argv = self._exec_line().split()
        flags: dict = {}
        i = 0
        while i < len(argv):
            tok = argv[i]
            if not tok.startswith("-"):
                i += 1
                continue
            name = tok.lstrip("-")
            if "=" in name:
                name, value = name.split("=", 1)
                flags[name] = True if name in BOOL_FLAGS else value
                i += 1
                continue
            if name in BOOL_FLAGS:
                flags[name] = True
                i += 1
                continue
            if i + 1 < len(argv) and not argv[i + 1].startswith("-"):
                flags[name] = argv[i + 1]
                i += 2
            else:
                flags[name] = True
                i += 1
        return flags

    def build_exec(self, flags: dict) -> str:
        parts = []
        for name in FLAG_ORDER:
            if name not in flags:
                continue
            value = flags[name]
            if name in BOOL_FLAGS:
                if value:
                    parts.append(f"-{name}")
                continue
            if value in (None, "", []):
                continue
            text = str(value)
            parts.append(f"-{name} {shlex.quote(text) if ' ' in text else text}")
        for name, value in flags.items():          # anything we do not model
            if name in FLAG_ORDER:
                continue
            if name in BOOL_FLAGS or value is True:
                parts.append(f"-{name}")
            elif value not in (None, "", []):
                parts.append(f"-{name} {value}")
        return " ".join(parts)

    # -- autostart -------------------------------------------------------
    @property
    def autostart(self) -> bool:
        return bool(re.search(r"^\s*WantedBy\s*=\s*\S+", self.text, re.M))

    def with_autostart(self, enabled: bool) -> str:
        text = self.text
        has_install = re.search(r"^\s*\[Install\]\s*$", text, re.M) is not None
        if enabled:
            if self.autostart:
                return text
            if has_install:
                return re.sub(r"(^\s*\[Install\]\s*$)",
                              r"\1\nWantedBy=default.target", text, count=1, flags=re.M)
            return text.rstrip() + "\n\n[Install]\nWantedBy=default.target\n"
        return re.sub(r"^\s*WantedBy\s*=.*$\n?", "", text, flags=re.M)

    def with_flags(self, flags: dict) -> str:
        new_exec = "Exec=" + self.build_exec(flags)
        if re.search(r"^\s*Exec\s*=", self.text, re.M):
            # replace the whole Exec=, continuations included
            lines, out, skipping = self.text.splitlines(True), [], False
            for raw in lines:
                if skipping:
                    if not raw.rstrip().endswith("\\"):
                        skipping = False
                    continue
                if re.match(r"^\s*Exec\s*=", raw):
                    out.append(new_exec + "\n")
                    if raw.rstrip().endswith("\\"):
                        skipping = True
                    continue
                out.append(raw)
            return "".join(out)
        return re.sub(r"(^\s*\[Container\]\s*$)", r"\1\n" + new_exec,
                      self.text, count=1, flags=re.M)

    def write(self, text: str) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(self.path)
        self.text = text
        self.flags = self._parse_exec()
        self.exists = True


# ---------------------------------------------------------------- systemd
def _run(argv: list[str], timeout: float = 6.0) -> tuple[int, str]:
    try:
        cp = subprocess.run(argv, capture_output=True, text=True, timeout=timeout)
        return cp.returncode, (cp.stdout or "") + (cp.stderr or "")
    except (OSError, subprocess.SubprocessError):
        return 1, ""


def systemctl(*args: str, timeout: float = 6.0) -> tuple[int, str]:
    return _run(["systemctl", "--user", *args], timeout)


def unit_properties(unit: str, *props: str) -> dict:
    rc, out = systemctl("show", unit, *[f"--property={p}" for p in props])
    data: dict = {}
    if rc != 0 and not out:
        return data
    for line in out.splitlines():
        if "=" in line:
            key, _, value = line.partition("=")
            data[key.strip()] = value.strip()
    return data


def find_proxy_pid(control_group: str = "") -> int | None:
    """The /bin/proxy inside the container, not conmon."""
    if control_group:
        cg = Path("/sys/fs/cgroup") / control_group.lstrip("/")
        for procs in list(cg.rglob("cgroup.procs")) + [cg / "cgroup.procs"]:
            try:
                for pid in procs.read_text().split():
                    try:
                        comm = Path(f"/proc/{pid}/comm").read_text().strip()
                    except OSError:
                        continue
                    if comm == "proxy":
                        return int(pid)
            except OSError:
                continue
    rc, out = _run(["pgrep", "-x", "proxy"], timeout=3.0)
    if rc == 0:
        for pid in out.split():
            try:
                argv = Path(f"/proc/{pid}/cmdline").read_bytes().decode(errors="ignore")
            except OSError:
                continue
            if argv.split("\0")[0].endswith("/proxy"):
                return int(pid)
    return None


def local_address_count() -> int:
    """How many local IP addresses ICE will bind a socket to.

    Measured on a live proxy: one connection attempt opened exactly one UDP
    socket per global-scope address (IPv4 and IPv6 alike, virtual interfaces
    included). That ratio is what turns a socket count into a client count.
    """
    rc, out = _run(["ip", "-o", "addr", "show", "up", "scope", "global"], timeout=3.0)
    if rc != 0:
        return 1
    return max(1, len([ln for ln in out.splitlines() if ln.strip()]))


def udp_socket_count(pid: int, port_range: tuple[int, int] | None = None) -> int | None:
    """UDP sockets held by the proxy, optionally restricted to a port range."""
    fdd = Path(f"/proc/{pid}/fd")
    try:
        inodes = set()
        for fd in fdd.iterdir():
            try:
                target = os.readlink(fd)
            except OSError:
                continue
            m = re.fullmatch(r"socket:\[(\d+)\]", target)
            if m:
                inodes.add(m.group(1))
    except OSError:
        return None
    if not inodes:
        return 0
    count = 0
    for fam in ("udp", "udp6"):
        try:
            lines = Path(f"/proc/net/{fam}").read_text().splitlines()[1:]
        except OSError:
            continue
        for line in lines:
            fields = line.split()
            if len(fields) < 10 or fields[9] not in inodes:
                continue
            if port_range:
                try:
                    port = int(fields[1].rsplit(":", 1)[1], 16)
                except (IndexError, ValueError):
                    continue
                if not (port_range[0] <= port <= port_range[1]):
                    continue
            count += 1
    return count


# ---------------------------------------------------------------- monitor
class ProxyMonitor(QObject):
    changed = Signal()                 # any part of the snapshot moved
    logLine = Signal(str)
    natChanged = Signal(str)
    clientsChanged = Signal(int, int)  # old, new
    summary = Signal(dict)
    failed = Signal(str)

    def __init__(self, cfg, parent=None) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.unit = str(cfg.get("service_name"))
        self.quadlet = Quadlet.load(cfg.quadlet_file())

        self.active = False
        self.sub_state = ""
        self.load_state = ""
        self.result = ""
        self.pid: int | None = None
        self.control_group = ""
        self.since_ts = 0.0
        self.nat = "unknown"
        self.clients: int | None = None
        self.count_source = "none"
        self.traffic_in_kb = 0.0
        self.traffic_out_kb = 0.0
        self.timeouts = 0
        self.rate_in = 0.0
        self.rate_out = 0.0
        self.last_summary: dict = {}
        self.metrics_ok = False
        self.last_error = ""

        self._open_channels: set[str] = set()
        self._pending_estimate: int | None = None
        self._addr_count: int | None = None
        self._prev_metrics: tuple[float, float, float] | None = None
        self._journal: QProcess | None = None
        self._net = QNetworkAccessManager(self)

        self._status_timer = QTimer(self)
        self._status_timer.timeout.connect(self.poll_status)
        self._metrics_timer = QTimer(self)
        self._metrics_timer.timeout.connect(self.poll_metrics)
        self._socket_timer = QTimer(self)
        self._socket_timer.timeout.connect(self.poll_sockets)

    # -- lifecycle -------------------------------------------------------
    def start(self) -> None:
        self.poll_status()
        self.bootstrap_journal()
        self.start_journal()
        self._status_timer.start(3000)
        self._metrics_timer.start(max(1000, int(self.cfg.get("metrics_poll_ms", 3000))))
        self._socket_timer.start(max(1000, int(self.cfg.get("socket_poll_ms", 2000))))

    def shutdown(self) -> None:
        for t in (self._status_timer, self._metrics_timer, self._socket_timer):
            t.stop()
        self.stop_journal()

    def reload_intervals(self) -> None:
        self._metrics_timer.setInterval(max(1000, int(self.cfg.get("metrics_poll_ms", 3000))))
        self._socket_timer.setInterval(max(1000, int(self.cfg.get("socket_poll_ms", 2000))))

    # -- flags -----------------------------------------------------------
    def reload_quadlet(self) -> None:
        self.quadlet = Quadlet.load(self.cfg.quadlet_file())

    @property
    def flags(self) -> dict:
        return dict(self.quadlet.flags)

    def flag(self, name, default=None):
        return self.quadlet.flags.get(name, default)

    @property
    def capacity(self) -> int:
        try:
            return int(self.flag("capacity", 0) or 0)
        except (TypeError, ValueError):
            return 0

    @property
    def verbose(self) -> bool:
        return bool(self.flag("verbose", False))

    @property
    def metrics_enabled(self) -> bool:
        return bool(self.flag("metrics", False))

    @property
    def metrics_port(self) -> int:
        try:
            return int(self.flag("metrics-port", 9999) or 9999)
        except (TypeError, ValueError):
            return 9999

    @property
    def port_range(self) -> tuple[int, int] | None:
        raw = self.flag("ephemeral-ports-range", "")
        if not raw or raw is True:
            return None
        m = re.fullmatch(r"\s*(\d+)\s*:\s*(\d+)\s*", str(raw))
        if not m:
            return None
        return int(m.group(1)), int(m.group(2))

    # -- systemd ---------------------------------------------------------
    def poll_status(self) -> None:
        props = unit_properties(
            self.unit, "ActiveState", "SubState", "LoadState", "Result",
            "MainPID", "ControlGroup", "ActiveEnterTimestampMonotonic")
        was_active = self.active
        self.load_state = props.get("LoadState", "")
        self.active = props.get("ActiveState", "") == "active"
        self.sub_state = props.get("SubState", "")
        self.result = props.get("Result", "")
        self.control_group = props.get("ControlGroup", "")
        if self.active:
            self.pid = find_proxy_pid(self.control_group)
        else:
            self.pid = None
            self.clients = None
            self._open_channels.clear()
            self._pending_estimate = None
            self._addr_count = None
        if was_active and not self.active and self.result not in ("success", ""):
            self.failed.emit(self.result)
        self.changed.emit()

    @property
    def installed(self) -> bool:
        return self.quadlet.exists and self.load_state not in ("not-found", "masked")

    @property
    def autostart(self) -> bool:
        return self.quadlet.autostart

    def _systemctl_async(self, *args: str) -> None:
        proc = QProcess(self)
        proc.finished.connect(lambda *_: (self.poll_status(), proc.deleteLater()))
        proc.start("systemctl", ["--user", *args])

    def start_service(self) -> None:
        self._systemctl_async("start", self.unit)

    def stop_service(self) -> None:
        self._systemctl_async("stop", self.unit)

    def restart_service(self) -> None:
        self._open_channels.clear()
        self._systemctl_async("restart", self.unit)

    def daemon_reload(self) -> None:
        systemctl("daemon-reload", timeout=15.0)

    def apply_flags(self, flags: dict, restart: bool = True) -> tuple[bool, str]:
        try:
            self.quadlet.write(self.quadlet.with_flags(flags))
        except OSError as exc:
            return False, str(exc)
        self.daemon_reload()
        if restart and self.active:
            self.restart_service()
        self.reload_quadlet()
        self.changed.emit()
        return True, ""

    def set_autostart(self, enabled: bool) -> tuple[bool, str]:
        try:
            self.quadlet.write(self.quadlet.with_autostart(enabled))
        except OSError as exc:
            return False, str(exc)
        self.daemon_reload()
        self.reload_quadlet()
        self.changed.emit()
        return True, ""

    def create_quadlet(self) -> tuple[bool, str]:
        flags = dict(FLAG_DEFAULTS)
        flags = {k: v for k, v in flags.items() if v not in ("", False)}
        text = DEFAULT_QUADLET.format(image=IMAGE,
                                      exec=self.quadlet.build_exec(flags))
        try:
            self.quadlet.write(text)
        except OSError as exc:
            return False, str(exc)
        self.daemon_reload()
        self.reload_quadlet()
        self.changed.emit()
        return True, ""

    # -- journal ---------------------------------------------------------
    def bootstrap_journal(self) -> None:
        """Replay only the current run.

        Replaying further back would resurrect "Data Channel ... open" lines
        whose matching "close" already scrolled out of the window, and every
        one of those would be counted as a client that is not there.
        """
        argv = ["journalctl", "--user", "-u", self.unit, "-o", "cat", "--no-pager"]
        since = unit_properties(self.unit, "ActiveEnterTimestamp").get(
            "ActiveEnterTimestamp", "")
        if since and since not in ("n/a", "0"):
            argv += ["--since", since]
        else:
            argv += ["-n", "400"]
        rc, out = _run(argv, timeout=10.0)
        if rc != 0:
            return
        self._open_channels.clear()
        for line in out.splitlines():
            self._consume(line, live=False)

    def start_journal(self) -> None:
        self.stop_journal()
        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.MergedChannels)
        proc.readyReadStandardOutput.connect(self._drain_journal)
        proc.start("journalctl", ["--user", "-u", self.unit, "-f",
                                  "-n", "0", "-o", "cat", "--no-pager"])
        self._journal = proc

    def stop_journal(self) -> None:
        if self._journal is not None:
            self._journal.readyReadStandardOutput.disconnect()
            self._journal.kill()
            self._journal.waitForFinished(1500)
            self._journal.deleteLater()
            self._journal = None

    def _drain_journal(self) -> None:
        if self._journal is None:
            return
        raw = bytes(self._journal.readAllStandardOutput()).decode("utf-8", "replace")
        for line in raw.splitlines():
            if line.strip():
                self._consume(line, live=True)

    def _consume(self, line: str, live: bool) -> None:
        if live:
            self.logLine.emit(line)

        # A fresh "Proxy starting" means every channel we were tracking is gone.
        if RE_STARTING.search(line):
            if self._open_channels:
                before = len(self._open_channels)
                self._open_channels.clear()
                self.clients = 0
                if live:
                    self.clientsChanged.emit(before, 0)
            else:
                self.clients = 0
            self.changed.emit()
            return

        m = RE_NAT_CHANGE.search(line) or RE_NAT.search(line)
        if m:
            new = m.group(m.lastindex or 1).lower()
            if new != self.nat:
                self.nat = new
                if live:
                    self.natChanged.emit(new)
                self.changed.emit()

        m = RE_DC.search(line)
        if m:
            key, action = f"{m.group(1)}-{m.group(2)}", m.group(3)
            before = len(self._open_channels)
            if action == "open":
                self._open_channels.add(key)
            else:
                self._open_channels.discard(key)
            after = len(self._open_channels)
            self.clients = after
            self.count_source = "verbose"
            if after != before:
                self.clientsChanged.emit(before, after)
                self.changed.emit()

        m = RE_SUMMARY.search(line)
        if m:
            g = m.groupdict()
            failed = RE_FAILED.search(line)
            self.last_summary = {
                "period": g["period"],
                "connections": int(g["count"]),
                "failed": int(failed.group(1)) if failed else 0,
                "in_kb": _to_kb(float(g["in"]), g["inu"]),
                "out_kb": _to_kb(float(g["out"]), g["outu"]),
                "in_rate": float(g["inr"]),
                "in_rate_unit": g["inru"],
                "out_rate": float(g["outr"]),
                "out_rate_unit": g["outru"],
                "at": time.time(),
            }
            if live:
                self.summary.emit(dict(self.last_summary))
            self.changed.emit()

    # -- metrics ---------------------------------------------------------
    def poll_metrics(self) -> None:
        if not (self.active and self.metrics_enabled):
            self.metrics_ok = False
            return
        host = str(self.cfg.get("metrics_host", "127.0.0.1"))
        url = QUrl(f"http://{host}:{self.metrics_port}/internal/metrics")
        reply = self._net.get(QNetworkRequest(url))
        reply.finished.connect(lambda: self._metrics_done(reply))

    def _metrics_done(self, reply: QNetworkReply) -> None:
        try:
            if reply.error() != QNetworkReply.NoError:
                self.metrics_ok = False
                return
            body = bytes(reply.readAll()).decode("utf-8", "replace")
        finally:
            reply.deleteLater()

        vin = vout = None
        timeouts = 0
        for line in body.splitlines():
            if line.startswith("#"):
                continue
            parts = line.split()
            if len(parts) != 2:
                continue
            name, raw = parts
            try:
                value = float(raw)
            except ValueError:
                continue
            if name == "tor_snowflake_proxy_traffic_inbound_bytes_total":
                vin = value
            elif name == "tor_snowflake_proxy_traffic_outbound_bytes_total":
                vout = value
            elif name == "tor_snowflake_proxy_connection_timeouts_total":
                timeouts = int(value)

        if vin is None or vout is None:
            self.metrics_ok = False
            return

        self.metrics_ok = True
        now = time.monotonic()
        if self._prev_metrics is not None:
            p_in, p_out, p_t = self._prev_metrics
            dt = max(0.001, now - p_t)
            self.rate_in = max(0.0, (vin - p_in) / dt)
            self.rate_out = max(0.0, (vout - p_out) / dt)
        self._prev_metrics = (vin, vout, now)
        self.traffic_in_kb, self.traffic_out_kb, self.timeouts = vin, vout, timeouts
        self.changed.emit()

    # -- socket estimate --------------------------------------------------
    def poll_sockets(self) -> None:
        mode = str(self.cfg.get("count_mode", "auto"))
        if mode == "verbose" or (mode == "auto" and self.verbose):
            return                       # the journal already gives an exact count
        if mode == "activity":
            self.count_source = "activity"
            return
        if mode == "auto":
            # Measured on this proxy: with nobody connected it still holds one
            # ICE socket per local address while an offer is pending, which is
            # indistinguishable from one connected client. Rather than report a
            # phantom, auto admits it does not know and points at -verbose.
            if self.clients is not None:
                self.clients = None
                self.changed.emit()
            self.count_source = "unavailable"
            return
        if not (self.active and self.pid):
            return
        count = udp_socket_count(self.pid, self.port_range)
        if count is None:
            return

        count = max(0, count - int(self.cfg.get("socket_baseline", 0)))
        per_client = int(self.cfg.get("sockets_per_client", 0) or 0)
        if per_client <= 0:
            if self._addr_count is None:
                self._addr_count = local_address_count()
            per_client = self._addr_count
        estimate = int(round(count / float(max(1, per_client))))
        if self.capacity:
            estimate = min(estimate, self.capacity)

        # A connection attempt that never completes opens the same sockets as a
        # real one and then drops them, so only trust a reading we see twice.
        if estimate != self._pending_estimate:
            self._pending_estimate = estimate
            return

        before = self.clients or 0
        self.clients = estimate
        self.count_source = "sockets"
        if estimate != before:
            self.clientsChanged.emit(before, estimate)
        self.changed.emit()

    # -- derived state ----------------------------------------------------
    def state(self) -> str:
        if not self.installed:
            return "disabled"
        if not self.active:
            if self.result not in ("success", "", "exit-code") and self.sub_state == "failed":
                return "error"
            if self.sub_state == "failed":
                return "error"
            return "stopped"
        if self.sub_state in ("start", "start-pre", "auto-restart"):
            return "starting"
        if self.clients:
            return self.cfg.tier_for(self.clients)
        if self.nat == "unknown":
            return "starting"
        if self.clients is None and self.count_source == "unavailable":
            return "warning" if self.nat == "restricted" else "idle"
        if self.nat == "restricted":
            return "warning"
        return "idle"

    def snapshot(self) -> dict:
        return {
            "state": self.state(),
            "installed": self.installed,
            "active": self.active,
            "sub_state": self.sub_state,
            "autostart": self.autostart,
            "nat": self.nat,
            "clients": self.clients,
            "count_source": self.count_source,
            "capacity": self.capacity,
            "verbose": self.verbose,
            "metrics": self.metrics_enabled,
            "metrics_ok": self.metrics_ok,
            "port_range": self.port_range,
            "traffic_in_kb": self.traffic_in_kb,
            "traffic_out_kb": self.traffic_out_kb,
            "rate_in": self.rate_in,
            "rate_out": self.rate_out,
            "timeouts": self.timeouts,
            "summary": dict(self.last_summary),
            "pid": self.pid,
        }
