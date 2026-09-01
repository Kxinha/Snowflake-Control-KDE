#!/usr/bin/env python3
"""Regenerate the application icons from the painter in snowflakecontrol.icons."""

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from PySide6.QtGui import QGuiApplication  # noqa: E402

from snowflakecontrol import icons  # noqa: E402

SIZES = (48, 64, 128, 256, 512)
COLOR = "#58a6ff"

SVG = """\
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" width="128" height="128">
  <g fill="none" stroke="{color}" stroke-width="9"
     stroke-linecap="round" stroke-linejoin="round">
{arms}
  </g>
</svg>
"""


def svg_arms(cx=64.0, cy=64.0, r=52.0):
    import math
    out = []
    for i in range(6):
        ang = math.radians(i * 60 - 90)
        ex, ey = cx + r * math.cos(ang), cy + r * math.sin(ang)
        out.append(f'    <line x1="{cx:.1f}" y1="{cy:.1f}" x2="{ex:.1f}" y2="{ey:.1f}"/>')
        for frac, blen in ((0.50, 0.30), (0.78, 0.20)):
            bx, by = cx + r * frac * math.cos(ang), cy + r * frac * math.sin(ang)
            for side in (-50.0, 50.0):
                a2 = ang + math.radians(side)
                out.append(
                    f'    <line x1="{bx:.1f}" y1="{by:.1f}" '
                    f'x2="{bx + r * blen * math.cos(a2):.1f}" '
                    f'y2="{by + r * blen * math.sin(a2):.1f}"/>')
    return "\n".join(out)


def main() -> int:
    QGuiApplication([])
    for size in SIZES:
        pm = icons.render_pixmap(size, "snowflake", COLOR, "none", 0.0,
                                 icons.RenderCtx(padding=0.08))
        out = HERE / f"snowflake-control-{size}.png"
        pm.save(str(out), "PNG")
        print(f"wrote {out.name}")
    svg = HERE / "snowflake-control.svg"
    svg.write_text(SVG.format(color=COLOR, arms=svg_arms()), encoding="utf-8")
    print(f"wrote {svg.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
