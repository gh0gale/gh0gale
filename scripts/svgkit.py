"""Tiny SVG toolkit shared by the static card builder and the stats generator.

Every SVG embeds its own font subset (only the glyphs it actually uses), so the
cards render identically on GitHub, in dark and light mode, on any machine.
"""
from __future__ import annotations

import base64
import io
from functools import lru_cache
from pathlib import Path
from xml.sax.saxutils import escape

from fontTools.subset import Options, Subsetter
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parent.parent
FONT_DIR = ROOT / "assets" / "fonts"

# key -> (css family, file, weight, style)
FONTS = {
    "display": ("YGDisplay", "big-shoulders-display-latin-900-normal.woff2", 900, "normal"),
    "display8": ("YGDisplay", "big-shoulders-display-latin-800-normal.woff2", 800, "normal"),
    "sans": ("YGSans", "archivo-latin-400-normal.woff2", 400, "normal"),
    "sans6": ("YGSans", "archivo-latin-600-normal.woff2", 600, "normal"),
    "mono": ("YGMono", "jetbrains-mono-latin-400-normal.woff2", 400, "normal"),
    "mono7": ("YGMono", "jetbrains-mono-latin-700-normal.woff2", 700, "normal"),
}
FALLBACK = {
    "YGDisplay": "'Arial Narrow', Impact, sans-serif",
    "YGSans": "-apple-system, 'Segoe UI', Helvetica, Arial, sans-serif",
    "YGMono": "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace",
}

# Market-screen palette: ink, paper, and the two colours every trader reads instantly.
THEMES = {
    "dark": {
        "surface": "#0b0e11", "panel": "#12161b", "border": "#232a32", "rule": "#1a2027",
        "grid": "#161b21", "text": "#eaecef", "muted": "#8b939e", "faint": "#5a636d",
        "up": "#2ebd85", "down": "#e5505f", "up_soft": "#12291f", "chip": "#161b21",
        "chip_border": "#262e37",
        "ramp": ["#eaecef", "#2ebd85", "#8b939e", "#5c8dd6", "#d9a441", "#5a636d"],
    },
    "light": {
        "surface": "#fafafa", "panel": "#f2f3f5", "border": "#dfe2e6", "rule": "#e6e8eb",
        "grid": "#eef0f2", "text": "#14171a", "muted": "#5b636d", "faint": "#9aa1a9",
        "up": "#0a8f5a", "down": "#c8323f", "up_soft": "#dff3ea", "chip": "#f0f1f3",
        "chip_border": "#dcdfe3",
        "ramp": ["#14171a", "#0a8f5a", "#7a828c", "#2f63b8", "#b07d16", "#b6bcc3"],
    },
}


@lru_cache(maxsize=None)
def _font(key: str) -> TTFont:
    return TTFont(str(FONT_DIR / FONTS[key][1]))


@lru_cache(maxsize=None)
def _metrics(key: str):
    f = _font(key)
    return f.getBestCmap(), f["hmtx"].metrics, f["head"].unitsPerEm


def text_width(s: str, key: str = "sans", size: float = 14, spacing: float = 0) -> float:
    cmap, hmtx, upm = _metrics(key)
    w = 0.0
    for ch in s:
        g = cmap.get(ord(ch))
        adv = hmtx[g][0] if g in hmtx else upm * 0.55
        w += adv * size / upm + spacing
    return w


def wrap(s: str, width: float, key: str = "sans", size: float = 14) -> list[str]:
    lines, cur = [], ""
    for word in s.split():
        trial = f"{cur} {word}".strip()
        if text_width(trial, key, size) <= width or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def _subset_b64(key: str, chars: set[str]) -> str:
    font = TTFont(str(FONT_DIR / FONTS[key][1]))
    opts = Options()
    opts.flavor = "woff2"
    opts.layout_features = ["kern", "liga", "tnum", "lnum"]
    sub = Subsetter(opts)
    sub.populate(text="".join(sorted(chars)) + " ")
    sub.subset(font)
    buf = io.BytesIO()
    font.flavor = "woff2"
    font.save(buf)
    return base64.b64encode(buf.getvalue()).decode()


class Doc:
    def __init__(self, w: int, h: int, theme: str, title: str):
        self.w, self.h, self.t, self.title = w, h, THEMES[theme], title
        self.parts: list[str] = []
        self.used: dict[str, set[str]] = {}
        self.css = ""

    # -- primitives -------------------------------------------------------
    def c(self, name: str) -> str:
        return self.t.get(name, name)

    def raw(self, s: str):
        self.parts.append(s)

    def rect(self, x, y, w, h, fill="none", stroke=None, rx=0, sw=1, dash=None, opacity=None):
        a = f'<rect x="{x:.2f}" y="{y:.2f}" width="{max(w,0):.2f}" height="{max(h,0):.2f}" rx="{rx}" fill="{self.c(fill)}"'
        if stroke:
            a += f' stroke="{self.c(stroke)}" stroke-width="{sw}"'
        if dash:
            a += f' stroke-dasharray="{dash}"'
        if opacity is not None:
            a += f' opacity="{opacity}"'
        self.parts.append(a + "/>")

    def line(self, x1, y1, x2, y2, stroke="rule", sw=1, dash=None):
        a = f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" stroke="{self.c(stroke)}" stroke-width="{sw}"'
        if dash:
            a += f' stroke-dasharray="{dash}"'
        self.parts.append(a + "/>")

    def path(self, d, stroke="muted", sw=1.25, fill="none"):
        self.parts.append(f'<path d="{d}" fill="{self.c(fill)}" stroke="{self.c(stroke)}" stroke-width="{sw}" stroke-linecap="round" stroke-linejoin="round"/>')

    def circle(self, cx, cy, r, fill="accent"):
        self.parts.append(f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r}" fill="{self.c(fill)}"/>')

    def text(self, x, y, s, key="sans", size=14, fill="text", anchor="start", spacing=0):
        self._use(key, s)
        fam, _, wt, st = FONTS[key]
        ls = f' letter-spacing="{spacing}"' if spacing else ""
        self.parts.append(
            f'<text x="{x:.2f}" y="{y:.2f}" font-family="{fam}, {FALLBACK[fam]}" font-weight="{wt}" '
            f'font-style="{st}" font-size="{size}" fill="{self.c(fill)}" text-anchor="{anchor}"{ls}>{escape(s)}</text>'
        )

    def spans(self, x, y, runs, size=14, anchor="start"):
        """runs: list of (text, fontkey, colour)."""
        out = [f'<text x="{x:.2f}" y="{y:.2f}" font-size="{size}" text-anchor="{anchor}">']
        for s, key, fill in runs:
            self._use(key, s)
            fam, _, wt, st = FONTS[key]
            out.append(
                f'<tspan font-family="{fam}, {FALLBACK[fam]}" font-weight="{wt}" font-style="{st}" '
                f'fill="{self.c(fill)}">{escape(s)}</tspan>'
            )
        out.append("</text>")
        self.parts.append("".join(out))

    def chips(self, x, y, items, max_x, size=13, gap=8, row_gap=10, h=28) -> float:
        """Flowing pill row. Returns the y of the next free line."""
        cx, cy = x, y
        for it in items:
            w = text_width(it, "mono", size) + 22
            if cx + w > max_x and cx > x:
                cx, cy = x, cy + h + row_gap
            self.rect(cx, cy, w, h, fill="chip", stroke="chip_border", rx=5)
            self.text(cx + 11, cy + h / 2 + size * 0.36, it, "mono", size, "text")
            cx += w + gap
        return cy + h

    def _use(self, key, s):
        self.used.setdefault(key, set()).update(s)

    # -- output -----------------------------------------------------------
    def render(self) -> str:
        faces = []
        for key, chars in sorted(self.used.items()):
            fam, _, wt, st = FONTS[key]
            faces.append(
                f"@font-face{{font-family:{fam};font-weight:{wt};font-style:{st};"
                f"src:url(data:font/woff2;base64,{_subset_b64(key, chars)}) format('woff2');}}"
            )
        style = "<style>" + "".join(faces) + "text{font-variant-numeric:tabular-nums lining-nums;}" + self.css + "</style>"
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" '
            f'viewBox="0 0 {self.w} {self.h}" role="img" aria-label="{escape(self.title)}">'
            f"<title>{escape(self.title)}</title>{style}" + "".join(self.parts) + "</svg>"
        )

    def save(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(self.render(), encoding="utf-8")
