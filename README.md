# Snowflake

A system tray icon for a standalone **Tor Snowflake proxy**. Start it, stop it,
set it to come back with the system, and tune every proxy flag — without
opening a terminal or hand-editing a quadlet unit.

The icon tells you, at a glance, how many censored users are reaching Tor
through your machine right now.

![States](docs/states.png)

## Install

| You want | Command |
|---|---|
| Install or update on any distro | `curl -fsSL https://raw.githubusercontent.com/Kxinha/Snowflake-Control-KDE/main/install-online.sh \| sh` |
| A package | get the `.rpm`, `.deb`, `.pkg.tar.zst` or AppImage from the [releases page](https://github.com/Kxinha/Snowflake-Control-KDE/releases/latest) |

### Updating

The tray menu has **Check for updates**. When a new version is out it becomes
**Update to X**: one click downloads it, checks its SHA256, installs it and
restarts the app. It also looks once a day, which the menu can turn off.

## Why

Running a Snowflake proxy is easy. Knowing whether it is doing anything is not.
The proxy publishes almost nothing: three Prometheus counters, an hourly
summary line, and a NAT verdict. There is no "clients connected right now"
number anywhere, and the single most important setting — the ephemeral port
range that decides whether the broker ever picks you — is buried in a
command-line flag inside a container unit.

This puts all of it in the tray.

## What it shows

| State | When |
|---|---|
| Disabled | no proxy unit installed |
| Stopped | installed, not running |
| Starting | running, no NAT verdict yet |
| Idle | running, nobody connected |
| 1 person | exactly one client |
| A few | 2 up to the "many" threshold |
| Many | past the "many" threshold, default 10 |
| A crowd | past the "crowd" threshold, default 100 |
| Warning | running, but NAT is restricted |
| Error | the service failed |

Every state gets its own colour **and** its own animation. Thresholds are
configurable, so "many" and "a crowd" mean whatever you want them to mean.

![States tab](docs/tab-states.png)

## Counting people

The proxy exposes no live client gauge, so the count has to be derived. Three
methods, picked on the Counting tab:

- **Exact** — reads the `Data Channel N open` / `close` pairs out of the
  journal. Every connection logs exactly one open and one close, and the channel
  label carries a per-client random id, so concurrent clients never collide.
  Accurate to the connection. Needs the proxy's `-verbose` flag, which is noisy.
- **Rough estimate** — counts the UDP sockets the proxy holds, via `/proc`.
  Needs no flags, but it **overcounts**: while an offer is pending the proxy
  binds one ICE socket per local IP address even with nobody connected, and that
  is indistinguishable from one connected client. Measured on a real proxy: five
  local addresses, five sockets, zero clients. Treat it as a hint.
- **Traffic only** — no count, just throughput from the metrics endpoint.

**Automatic** (the default) uses the exact method when verbose is on, and
reports *no count at all* when it is off, rather than showing a number it cannot
stand behind. The Counting tab has a one-click button to turn exact counting on.

### Is it actually right?

The exact method is validated end to end, not just in theory. `tests/` stands up
a fake broker and a fake relay, points a real proxy at them, and drives real
`aiortc` WebRTC clients through it. Two clients connected and disconnected:

```
Data Channel snowflake-1a0061bcff2f9d89-16889310397290 open    -> 1
Data Channel snowflake-afd09bbbf0d2294f-16889317177398 open    -> 2
Data Channel snowflake-1a0061bcff2f9d89-16889310397290 close   -> 1
Data Channel snowflake-afd09bbbf0d2294f-16889317177398 close   -> 0
```

Peak, final count, one open/close pair per client, and the labels themselves all
matched the ground truth recorded on the client side.

Worth knowing: the number the proxy reports to the broker is **not** a client
count. `numClients` is rounded down to a multiple of 8, so a proxy carrying
seven people reports zero.

![Counting tab](docs/tab-counting.png)

## The NAT trap

A restricted NAT is the single biggest thing holding a proxy back. The broker
can only pair a restricted proxy with clients whose own NAT is unrestricted, so
a perfectly healthy proxy can sit idle for hours. Fixing it takes three things,
and the Network tab walks you through all of them:

1. an ephemeral UDP port range, set on the Proxy tab
2. that range opened in the local firewall (there is a button)
3. that range forwarded to this machine on your router (only you can do this)

The proxy's own rule is that the range must be at least **twice** the capacity;
the dialog checks this for you and refuses to let the two drift apart quietly.

![Network tab](docs/tab-network.png)

## Every proxy flag

Capacity, ephemeral port range, Prometheus metrics and their port, verbose
logging, summary interval, broker poll interval, NAT re-test interval, STUN
servers, preferred outbound address, DTLS fingerprint mode, the stats logger,
local-time logging, LAN candidates, and the advanced broker/relay/allowed-relay
pattern overrides.

Saving rewrites the `Exec=` line of the quadlet unit, runs `daemon-reload`, and
restarts the proxy. Everything else in the unit — the image, the network mode,
the restart policy — is preserved byte for byte.

![Proxy tab](docs/tab-proxy.png)

## Looks

26 icon styles:

![Icon styles](docs/icon-styles.png)

24 animations:

![Animations](docs/animations.png)

Plus 7 colour presets, a per-state colour picker, a single-colour mode, stroke
weight, padding, an icon size control for when the flake looks small next to
your other tray icons, and a count badge you can put in any corner in four
styles. The swatches in the settings window animate exactly like the real tray
icon.

Notifications have a master switch — in the settings window and as a
**Silence notifications** toggle right in the tray menu — so the tray can be
made completely quiet without losing your per-event choices.

## Install

### From a release

```sh
curl -fsSL https://raw.githubusercontent.com/Kxinha/Snowflake-Control-KDE/main/install-online.sh | sh
```

Picks the `.rpm`, `.deb` or `.pkg.tar.zst` for your distro, and falls back to
the AppImage.

### From this clone

```sh
./install.sh
snowflake-control
```

### Requirements

- Python 3 and PySide6 (`sudo dnf install python3-pyside6`)
- systemd (user session)
- podman, to actually run the proxy container

## The proxy unit

Snowflake drives a rootless podman quadlet at
`~/.config/containers/systemd/snowflake-proxy.container`. If you do not have
one, the tray menu offers to create it.

"Start with the system" toggles the `[Install] WantedBy=` line in that file,
because quadlet-generated units cannot be enabled with `systemctl enable`.
For the proxy to run while you are logged out you also want lingering:

```sh
loginctl enable-linger "$USER"
```

## Configuration

`~/.config/snowflake-control/config.json` — appearance, behaviour and counting.
Proxy flags live in the quadlet unit, which stays the single source of truth.

## Sizing

There is no official formula for how many people a proxy can carry. Operators
report roughly **1 GB/hour** and **360-400 connections/hour** for a healthy
unrestricted proxy, which works out to about **1.5 Mbps per concurrent client**.
So:

```
capacity ≈ (upload you want to donate, in Mbps) / 1.5
```

The default capacity of 10 is about 15 Mbps at peak. There is no built-in
bandwidth limiter; `-capacity` is the only native control.

## License

MIT.
