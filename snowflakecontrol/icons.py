"""Every icon is painted at runtime, so any style/colour/animation combo works.

Nothing here touches the proxy: it takes a state, a colour, an animation phase
and a client count, and gives back a QIcon.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)

ICON_STYLES = [
    ("snowflake", "Snowflake"),
    ("snowflake_simple", "Snowflake (simple)"),
    ("snowflake_solid", "Snowflake (solid)"),
    ("snowflake_round", "Snowflake in a circle"),
    ("snowflake_thin", "Snowflake (thin)"),
    ("crystal", "Ice crystal"),
    ("hexagon", "Hexagon"),
    ("hexagon_solid", "Hexagon (solid)"),
    ("hex_grid", "Honeycomb"),
    ("star6", "Six-point star"),
    ("flurry", "Falling flakes"),
    ("orbit", "Orbit"),
    ("nodes", "Network nodes"),
    ("bridge", "Bridge"),
    ("shield", "Shield"),
    ("globe", "Globe"),
    ("signal", "Signal waves"),
    ("ring", "Ring meter"),
    ("ring_dual", "Double ring"),
    ("gauge", "Capacity gauge"),
    ("bars", "Connection bars"),
    ("dot", "Dot"),
    ("dot_ring", "Dot with ring"),
    ("led", "LED tile"),
    ("count", "Number only"),
    ("onion_flake", "Onion + flake"),
]

ANIMATIONS = [
    ("none", "None"),
    ("spin", "Spin"),
    ("spin_slow", "Spin (slow)"),
    ("spin_reverse", "Spin (reverse)"),
    ("pulse", "Pulse (scale)"),
    ("breathe", "Breathe (fade)"),
    ("blink", "Blink"),
    ("flash", "Fast strobe"),
    ("glow", "Glow halo"),
    ("ripple", "Ripple rings"),
    ("snowfall", "Snowfall drift"),
    ("sparkle", "Sparkle"),
    ("bounce", "Bounce"),
    ("wobble", "Wobble"),
    ("shimmer", "Shimmer sweep"),
    ("orbit", "Orbiting dots"),
    ("heartbeat", "Heartbeat"),
    ("scale_clients", "Grow with the crowd"),
    ("glow_clients", "Glow with the crowd"),
    ("traffic", "React to traffic"),
    ("rainbow", "Rainbow"),
    ("aurora", "Aurora (cool hues)"),
    ("melt", "Melt"),
    ("freeze", "Freeze in"),
]

BADGE_STYLES = [
    ("circle", "Circle"),
    ("pill", "Pill"),
    ("plain", "Plain number"),
    ("dot", "Dot only"),
]

BADGE_POSITIONS = [
    ("br", "Bottom right"),
    ("bl", "Bottom left"),
    ("tr", "Top right"),
    ("tl", "Top left"),
]


# --------------------------------------------------------------------------
# render context
# --------------------------------------------------------------------------
@dataclass
class RenderCtx:
    """Everything a style may want to know beyond colour and geometry."""
    clients: int = 0
    capacity: int = 0
    load: float = 0.0          # 0..1, live throughput vs. a soft ceiling
    thickness: float = 1.0
    padding: float = 0.10
    scale: float = 1.0         # fills more or less of the tray cell
    badge: bool = False
    badge_style: str = "circle"
    badge_position: str = "br"
    badge_color: str = "#0d1117"
    badge_text_color: str = "#ffffff"


@dataclass
class AnimState:
    scale: float = 1.0
    alpha: float = 1.0
    glow: float = 0.0
    rotation: float = 0.0
    dy: float = 0.0
    ripple: float = -1.0       # 0..1 while a ring expands, <0 when unused
    sparkle: float = 0.0       # 0..1 twinkle intensity
    shimmer: float = -1.0      # 0..1 sweep position, <0 when unused
    hue_shift: float = 0.0     # degrees
    squash: float = 1.0        # vertical squash for melt
    orbit: float = -1.0        # 0..1 orbit angle, <0 when unused
    extra: dict = field(default_factory=dict)


def anim_state(animation: str, phase: float, clients: int = 0,
               load: float = 0.0) -> AnimState:
    """Turn (animation, phase 0..1, clients, load 0..1) into drawing params."""
    t = phase % 1.0
    wave = 0.5 + 0.5 * math.sin(t * 2 * math.pi)
    crowd = min(1.0, clients / 20.0)
    st = AnimState()

    if animation == "spin":
        st.rotation = t * 360.0
    elif animation == "spin_slow":
        st.rotation = t * 180.0
    elif animation == "spin_reverse":
        st.rotation = -t * 360.0
    elif animation == "pulse":
        st.scale = 0.88 + 0.22 * wave
    elif animation == "breathe":
        st.alpha = 0.45 + 0.55 * wave
        st.scale = 0.95 + 0.07 * wave
    elif animation == "blink":
        st.alpha = 1.0 if t < 0.5 else 0.18
    elif animation == "flash":
        st.alpha = 1.0 if (t * 4.0) % 1.0 < 0.5 else 0.15
    elif animation == "glow":
        st.glow = 0.25 + 0.75 * wave
    elif animation == "ripple":
        st.ripple = t
        st.scale = 0.94
    elif animation == "snowfall":
        st.dy = (t - 0.5) * 0.30
        st.alpha = min(1.0, 2.2 * min(t, 1.0 - t) + 0.25)
        st.rotation = t * 90.0
    elif animation == "sparkle":
        st.sparkle = wave
        st.glow = 0.30 * wave
    elif animation == "bounce":
        st.dy = -abs(math.sin(t * math.pi)) * 0.16
    elif animation == "wobble":
        st.rotation = 16.0 * math.sin(t * 2 * math.pi)
    elif animation == "shimmer":
        st.shimmer = t
    elif animation == "orbit":
        st.orbit = t
    elif animation == "heartbeat":
        # two quick beats, then a rest
        if t < 0.14:
            st.scale = 1.0 + 0.26 * math.sin(t / 0.14 * math.pi)
        elif t < 0.30:
            st.scale = 1.0 + 0.16 * math.sin((t - 0.14) / 0.16 * math.pi)
        else:
            st.scale = 1.0
    elif animation == "scale_clients":
        st.scale = 0.80 + 0.35 * crowd
        st.glow = 0.20 * crowd
    elif animation == "glow_clients":
        st.glow = 0.15 + 0.85 * crowd
        st.alpha = 0.75 + 0.25 * crowd
    elif animation == "traffic":
        hot = min(1.0, load)
        st.glow = 0.20 + 0.80 * hot * wave
        st.scale = 0.94 + 0.12 * hot
    elif animation == "rainbow":
        st.hue_shift = t * 360.0
    elif animation == "aurora":
        # sweep only through the cool half of the wheel
        st.hue_shift = 150.0 + 110.0 * math.sin(t * 2 * math.pi)
        st.glow = 0.20 + 0.30 * wave
    elif animation == "melt":
        st.squash = 1.0 - 0.20 * wave
        st.dy = 0.06 * wave
    elif animation == "freeze":
        st.scale = 0.55 + 0.45 * t
        st.alpha = min(1.0, t * 1.8)
        st.rotation = (1.0 - t) * 120.0

    return st


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------
def _pen(color: QColor, width: float, cap=Qt.RoundCap) -> QPen:
    pen = QPen(color)
    pen.setWidthF(max(0.8, width))
    pen.setCapStyle(cap)
    pen.setJoinStyle(Qt.RoundJoin)
    return pen


def _shift_hue(color: QColor, degrees: float) -> QColor:
    if not degrees:
        return color
    h, s, v, a = color.getHsv()
    if h < 0:            # achromatic; give it something to shift
        h, s = 200, max(s, 140)
    return QColor.fromHsv(int((h + degrees) % 360), s, v, a)


def _poly(cx: float, cy: float, r: float, n: int, rot: float = 0.0) -> list[QPointF]:
    return [
        QPointF(cx + r * math.cos(math.radians(rot + i * 360.0 / n)),
                cy + r * math.sin(math.radians(rot + i * 360.0 / n)))
        for i in range(n)
    ]


def _draw_flake(p: QPainter, cx: float, cy: float, r: float, w: float,
                arms: int = 6, branches: bool = True) -> None:
    """The workhorse: an n-armed snowflake with two pairs of side branches."""
    for i in range(arms):
        ang = math.radians(i * 360.0 / arms - 90.0)
        ex, ey = cx + r * math.cos(ang), cy + r * math.sin(ang)
        p.drawLine(QPointF(cx, cy), QPointF(ex, ey))
        if not branches:
            continue
        for frac, blen in ((0.50, 0.30), (0.78, 0.20)):
            bx, by = cx + r * frac * math.cos(ang), cy + r * frac * math.sin(ang)
            for side in (-50.0, 50.0):
                a2 = ang + math.radians(side)
                p.drawLine(QPointF(bx, by),
                           QPointF(bx + r * blen * math.cos(a2),
                                   by + r * blen * math.sin(a2)))


def _flake_path(cx: float, cy: float, r: float, arms: int = 6) -> QPainterPath:
    """A filled flake: a hexagon core plus tapered arms."""
    path = QPainterPath()
    core = _poly(cx, cy, r * 0.26, 6, rot=-90)
    path.moveTo(core[0])
    for pt in core[1:]:
        path.lineTo(pt)
    path.closeSubpath()
    def bar(x0, y0, x1, y1, halfw):
        """A thick line as a closed quad, so it survives united()."""
        dx, dy = x1 - x0, y1 - y0
        length = math.hypot(dx, dy) or 1.0
        px, py = -dy / length * halfw, dx / length * halfw
        q = QPainterPath()
        q.moveTo(x0 + px, y0 + py)
        q.lineTo(x1 + px, y1 + py)
        q.lineTo(x1 - px, y1 - py)
        q.lineTo(x0 - px, y0 - py)
        q.closeSubpath()
        return q

    for i in range(arms):
        ang = math.radians(i * 360.0 / arms - 90.0)
        ex, ey = cx + r * math.cos(ang), cy + r * math.sin(ang)
        path = path.united(bar(cx, cy, ex, ey, r * 0.085))
        for frac, blen in ((0.50, 0.30), (0.78, 0.20)):
            bx, by = cx + r * frac * math.cos(ang), cy + r * frac * math.sin(ang)
            for side in (-50.0, 50.0):
                a2 = ang + math.radians(side)
                path = path.united(bar(bx, by,
                                       bx + r * blen * math.cos(a2),
                                       by + r * blen * math.sin(a2), r * 0.062))
    return path


def _fmt_count(n: int) -> str:
    if n >= 1000:
        return f"{n // 1000}k"
    return str(n)


# --------------------------------------------------------------------------
# styles
# --------------------------------------------------------------------------
def _paint_style(p: QPainter, style: str, rect: QRectF, color: QColor,
                 ctx: RenderCtx, st: AnimState) -> None:
    cx, cy = rect.center().x(), rect.center().y()
    r = rect.width() / 2.0
    w = max(1.0, rect.width() * 0.085 * ctx.thickness)
    p.setPen(_pen(color, w))
    p.setBrush(Qt.NoBrush)

    if style == "snowflake":
        _draw_flake(p, cx, cy, r, w)
    elif style == "snowflake_simple":
        _draw_flake(p, cx, cy, r, w, branches=False)
    elif style == "snowflake_thin":
        p.setPen(_pen(color, w * 0.55))
        _draw_flake(p, cx, cy, r, w * 0.55, arms=8)
    elif style == "snowflake_solid":
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawPath(_flake_path(cx, cy, r))
    elif style == "snowflake_round":
        p.drawEllipse(rect)
        p.setPen(_pen(color, w * 0.8))
        _draw_flake(p, cx, cy, r * 0.62, w * 0.8)
    elif style == "crystal":
        pts = _poly(cx, cy, r, 6, rot=-90)
        p.drawPolygon(pts)
        p.setPen(_pen(color, w * 0.6))
        for i in (0, 2, 4):
            p.drawLine(QPointF(cx, cy), pts[i])
    elif style == "hexagon":
        p.drawPolygon(_poly(cx, cy, r, 6, rot=-90))
    elif style == "hexagon_solid":
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawPolygon(_poly(cx, cy, r, 6, rot=-90))
    elif style == "hex_grid":
        # a centre cell plus six neighbours: the swarm you are part of
        cell = r * 0.36
        p.setPen(_pen(color, w * 0.55))
        p.drawPolygon(_poly(cx, cy, cell, 6, rot=-90))
        for i in range(6):
            a = math.radians(i * 60.0 - 90.0)
            p.drawPolygon(_poly(cx + cell * 1.75 * math.cos(a),
                                cy + cell * 1.75 * math.sin(a), cell, 6, rot=-90))
    elif style == "star6":
        path = QPainterPath()
        outer, inner = _poly(cx, cy, r, 6, -90), _poly(cx, cy, r * 0.45, 6, -60)
        path.moveTo(outer[0])
        for i in range(6):
            path.lineTo(inner[i])
            path.lineTo(outer[(i + 1) % 6])
        path.closeSubpath()
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawPath(path)
    elif style == "flurry":
        big = r * 0.52
        _draw_flake(p, cx - r * 0.30, cy - r * 0.34, big, w * 0.8)
        p.setPen(_pen(color, w * 0.6))
        _draw_flake(p, cx + r * 0.42, cy + r * 0.10, r * 0.34, w * 0.6)
        p.setPen(_pen(color, w * 0.5))
        _draw_flake(p, cx - r * 0.10, cy + r * 0.52, r * 0.24, w * 0.5)
    elif style == "orbit":
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(cx, cy), r * 0.26, r * 0.26)
        p.setPen(_pen(color, w * 0.5))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QRectF(cx - r * 0.82, cy - r * 0.82, r * 1.64, r * 1.64))
        dots = max(1, min(8, ctx.clients or 1))
        base = (st.orbit if st.orbit >= 0 else 0.0) * 360.0
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        for i in range(dots):
            a = math.radians(base + i * 360.0 / dots)
            p.drawEllipse(QPointF(cx + r * 0.82 * math.cos(a),
                                  cy + r * 0.82 * math.sin(a)), r * 0.13, r * 0.13)
    elif style == "nodes":
        hub = QPointF(cx, cy)
        ring = _poly(cx, cy, r * 0.78, 5, rot=-90)
        p.setPen(_pen(color, w * 0.5))
        for pt in ring:
            p.drawLine(hub, pt)
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawEllipse(hub, r * 0.22, r * 0.22)
        for pt in ring:
            p.drawEllipse(pt, r * 0.14, r * 0.14)
    elif style == "bridge":
        p.setPen(_pen(color, w))
        arc = QRectF(cx - r * 0.92, cy - r * 0.55, r * 1.84, r * 1.5)
        p.drawArc(arc, 0, 180 * 16)
        p.drawLine(QPointF(cx - r * 0.92, cy + r * 0.2), QPointF(cx + r * 0.92, cy + r * 0.2))
        p.setPen(_pen(color, w * 0.55))
        for f in (-0.5, 0.0, 0.5):
            x = cx + r * 0.92 * f
            top = cy + r * 0.2 - math.sqrt(max(0.0, 1 - f * f)) * r * 0.72
            p.drawLine(QPointF(x, cy + r * 0.2), QPointF(x, top))
    elif style == "shield":
        path = QPainterPath()
        path.moveTo(cx, cy - r)
        path.lineTo(cx + r * 0.82, cy - r * 0.55)
        path.lineTo(cx + r * 0.82, cy + r * 0.20)
        path.quadTo(cx + r * 0.72, cy + r * 0.82, cx, cy + r)
        path.quadTo(cx - r * 0.72, cy + r * 0.82, cx - r * 0.82, cy + r * 0.20)
        path.lineTo(cx - r * 0.82, cy - r * 0.55)
        path.closeSubpath()
        p.drawPath(path)
        p.setPen(_pen(color, w * 0.7))
        _draw_flake(p, cx, cy - r * 0.05, r * 0.44, w * 0.7, branches=False)
    elif style == "globe":
        p.drawEllipse(rect)
        p.setPen(_pen(color, w * 0.55))
        p.drawLine(QPointF(cx - r, cy), QPointF(cx + r, cy))
        for f in (0.45, -0.45):
            p.drawArc(QRectF(cx - r * abs(f), cy - r, r * 2 * abs(f), r * 2), 0, 360 * 16)
        p.drawArc(QRectF(cx - r, cy - r * 0.5, r * 2, r), 0, 360 * 16)
    elif style == "signal":
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(cx, cy), r * 0.20, r * 0.20)
        p.setBrush(Qt.NoBrush)
        for i, f in enumerate((0.48, 0.74, 1.0)):
            c = QColor(color)
            c.setAlphaF(color.alphaF() * (1.0 - i * 0.26))
            p.setPen(_pen(c, w * 0.62))
            p.drawArc(QRectF(cx - r * f, cy - r * f, r * 2 * f, r * 2 * f), -60 * 16, 120 * 16)
            p.drawArc(QRectF(cx - r * f, cy - r * f, r * 2 * f, r * 2 * f), 120 * 16, 120 * 16)
    elif style in ("ring", "ring_dual"):
        frac = 0.0
        if ctx.capacity > 0:
            frac = min(1.0, ctx.clients / float(ctx.capacity))
        elif ctx.clients:
            frac = min(1.0, ctx.clients / 20.0)
        track = QColor(color)
        track.setAlphaF(color.alphaF() * 0.25)
        band = QRectF(cx - r * 0.86, cy - r * 0.86, r * 1.72, r * 1.72)
        p.setPen(_pen(track, w))
        p.drawEllipse(band)
        p.setPen(_pen(color, w))
        p.drawArc(band, 90 * 16, -int(360 * 16 * frac))
        if style == "ring_dual":
            inner = QRectF(cx - r * 0.52, cy - r * 0.52, r * 1.04, r * 1.04)
            p.setPen(_pen(track, w * 0.7))
            p.drawEllipse(inner)
            p.setPen(_pen(color, w * 0.7))
            p.drawArc(inner, 90 * 16, int(360 * 16 * min(1.0, ctx.load)))
    elif style == "gauge":
        band = QRectF(cx - r * 0.86, cy - r * 0.70, r * 1.72, r * 1.72)
        track = QColor(color)
        track.setAlphaF(color.alphaF() * 0.25)
        frac = 0.0
        if ctx.capacity > 0:
            frac = min(1.0, ctx.clients / float(ctx.capacity))
        elif ctx.clients:
            frac = min(1.0, ctx.clients / 20.0)
        p.setPen(_pen(track, w))
        p.drawArc(band, 180 * 16, -180 * 16)
        p.setPen(_pen(color, w))
        p.drawArc(band, 180 * 16, -int(180 * 16 * frac))
        ang = math.radians(180.0 - 180.0 * frac)
        p.drawLine(QPointF(cx, cy + r * 0.16),
                   QPointF(cx + r * 0.62 * math.cos(ang), cy + r * 0.16 - r * 0.62 * math.sin(ang)))
    elif style == "bars":
        n = 5
        lit = 0
        if ctx.clients > 0:
            lit = max(1, min(n, int(math.log10(max(1, ctx.clients)) * 2.2) + 1))
        bw = rect.width() / (n * 1.7)
        for i in range(n):
            h = rect.height() * (0.26 + 0.155 * i)
            x = rect.left() + i * bw * 1.7
            y = rect.bottom() - h
            c = QColor(color)
            if i >= lit:
                c.setAlphaF(color.alphaF() * 0.22)
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(QRectF(x, y, bw, h), bw * 0.3, bw * 0.3)
    elif style == "dot":
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(cx, cy), r * 0.62, r * 0.62)
    elif style == "dot_ring":
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawEllipse(QPointF(cx, cy), r * 0.40, r * 0.40)
        p.setBrush(Qt.NoBrush)
        p.setPen(_pen(color, w * 0.7))
        p.drawEllipse(QPointF(cx, cy), r * 0.84, r * 0.84)
    elif style == "led":
        p.setPen(Qt.NoPen)
        p.setBrush(color)
        p.drawRoundedRect(rect.adjusted(r * 0.1, r * 0.1, -r * 0.1, -r * 0.1),
                          r * 0.32, r * 0.32)
    elif style == "count":
        f = QFont()
        f.setBold(True)
        f.setPixelSize(max(8, int(rect.height() * (0.92 if ctx.clients < 10 else 0.70))))
        p.setFont(f)
        p.setPen(color)
        p.drawText(rect, Qt.AlignCenter, _fmt_count(ctx.clients))
    elif style == "onion_flake":
        p.setPen(_pen(color, w * 0.7))
        for f in (1.0, 0.68, 0.36):
            p.drawEllipse(QRectF(cx - r * f, cy - r * f, r * 2 * f, r * 2 * f))
        p.setPen(_pen(color, w * 0.55))
        _draw_flake(p, cx, cy, r * 0.30, w * 0.55, branches=False)
    else:
        _draw_flake(p, cx, cy, r, w)


# --------------------------------------------------------------------------
# badge
# --------------------------------------------------------------------------
def _paint_badge(p: QPainter, size: int, ctx: RenderCtx, state_color: QColor) -> None:
    if not ctx.badge:
        return
    text = _fmt_count(ctx.clients)
    bs = ctx.badge_style
    d = size * (0.46 if bs != "dot" else 0.30)
    wide = bs == "pill" and len(text) > 1
    bw = d * (1.55 if wide else 1.0)

    pos = ctx.badge_position
    x = size - bw if pos in ("br", "tr") else 0.0
    y = size - d if pos in ("br", "bl") else 0.0
    box = QRectF(x, y, bw, d)

    bg = QColor(ctx.badge_color)
    fg = QColor(ctx.badge_text_color)

    if bs == "dot":
        p.setPen(Qt.NoPen)
        p.setBrush(state_color)
        p.drawEllipse(box)
        return

    if bs != "plain":
        p.setPen(Qt.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(box, d / 2, d / 2)
        ring = QPen(state_color)
        ring.setWidthF(max(1.0, size * 0.035))
        p.setPen(ring)
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(box, d / 2, d / 2)

    f = QFont()
    f.setBold(True)
    f.setPixelSize(max(7, int(d * (0.68 if len(text) < 3 else 0.52))))
    p.setFont(f)
    p.setPen(fg if bs != "plain" else state_color)
    p.drawText(box, Qt.AlignCenter, text)


# --------------------------------------------------------------------------
# public entry points
# --------------------------------------------------------------------------
def render_pixmap(size: int, style: str, color: str | QColor, animation: str,
                  phase: float, ctx: RenderCtx | None = None) -> QPixmap:
    ctx = ctx or RenderCtx()
    st = anim_state(animation, phase, ctx.clients, ctx.load)

    base = QColor(color) if not isinstance(color, QColor) else QColor(color)
    base = _shift_hue(base, st.hue_shift)
    base.setAlphaF(max(0.0, min(1.0, base.alphaF() * st.alpha)))

    pm = QPixmap(size, size)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setRenderHint(QPainter.TextAntialiasing, True)

    pad = size * max(0.0, min(0.30, ctx.padding))
    inner = QRectF(pad, pad, size - 2 * pad, size - 2 * pad)
    cx, cy = size / 2.0, size / 2.0

    # glow halo, painted underneath everything
    if st.glow > 0.01:
        halo = QRadialGradient(QPointF(cx, cy), size / 2.0)
        g = QColor(base)
        g.setAlphaF(0.55 * st.glow)
        halo.setColorAt(0.0, g)
        g2 = QColor(base)
        g2.setAlphaF(0.0)
        halo.setColorAt(1.0, g2)
        p.setPen(Qt.NoPen)
        p.setBrush(halo)
        p.drawEllipse(QRectF(0, 0, size, size))

    # expanding ripple ring
    if st.ripple >= 0.0:
        rc = QColor(base)
        rc.setAlphaF(base.alphaF() * max(0.0, 1.0 - st.ripple))
        pen = QPen(rc)
        pen.setWidthF(max(1.0, size * 0.05))
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        rr = (size / 2.0) * (0.35 + 0.65 * st.ripple)
        p.drawEllipse(QPointF(cx, cy), rr, rr)

    p.save()
    p.translate(cx, cy + st.dy * size)
    if st.rotation:
        p.rotate(st.rotation)
    base_scale = st.scale * max(0.3, min(2.0, ctx.scale))
    p.scale(base_scale, base_scale * st.squash)
    p.translate(-cx, -cy)
    _paint_style(p, style, inner, base, ctx, st)
    p.restore()

    # sparkle: a few twinkling points on the arms
    if st.sparkle > 0.02:
        sc = QColor(255, 255, 255)
        sc.setAlphaF(0.85 * st.sparkle)
        p.setPen(Qt.NoPen)
        p.setBrush(sc)
        for i in range(3):
            a = math.radians(i * 120.0 - 60.0)
            rr = size * 0.34
            p.drawEllipse(QPointF(cx + rr * math.cos(a), cy + rr * math.sin(a)),
                          size * 0.045 * st.sparkle, size * 0.045 * st.sparkle)

    # shimmer: a bright diagonal sweep
    if st.shimmer >= 0.0:
        p.save()
        p.setClipRect(QRectF(0, 0, size, size))
        sc = QColor(255, 255, 255)
        sc.setAlphaF(0.30)
        p.setPen(Qt.NoPen)
        p.setBrush(sc)
        x = -size * 0.4 + st.shimmer * size * 1.8
        p.translate(x, 0)
        p.rotate(20)
        p.drawRect(QRectF(0, -size * 0.3, size * 0.16, size * 1.6))
        p.restore()

    if style != "count":
        _paint_badge(p, size, ctx, base)
    p.end()
    return pm


# Hand the tray a pixmap at each size it may ask for, so it never has to
# downscale a 64px one into a 22px cell and blur it.
TRAY_SIZES = (22, 24, 32, 48, 64, 128)


def render_icon(style: str, color: str | QColor, animation: str, phase: float,
                ctx: RenderCtx | None = None, sizes=TRAY_SIZES) -> QIcon:
    icon = QIcon()
    for s in sizes:
        icon.addPixmap(render_pixmap(s, style, color, animation, phase, ctx))
    return icon


def app_icon(size: int = 128, color: str = "#58a6ff") -> QIcon:
    """The window/desktop icon: a plain flake, no animation, no badge."""
    return QIcon(render_pixmap(size, "snowflake", color, "none", 0.0,
                               RenderCtx(padding=0.08)))
