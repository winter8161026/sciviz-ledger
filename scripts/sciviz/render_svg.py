"""Small standard-library SVG fallback for minimal Python environments.

It preserves data truth, labels, numeric annotations, colours, shapes and vector
output, but is intentionally simpler than the Matplotlib publication renderer.
Text remains Unicode SVG text (not embedded glyph outlines); PDF/PNG exports
are not fabricated when no raster/PDF backend is available.
"""
from __future__ import annotations

import hashlib
import math
import random
import textwrap
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from xml.sax.saxutils import escape

from . import numeric as nm
from . import theme as th
from .formatting import fmt_num, safe_label


def _n(x: float) -> str:
    return f"{x:.3f}".rstrip("0").rstrip(".")


def _t(x: Any) -> str:
    return escape(str(x), {'"': "&quot;", "'": "&apos;"})


def _wrap(s: Any, width: int = 18) -> list[str]:
    return textwrap.wrap(str(s), width=width, break_long_words=True, break_on_hyphens=False) or [""]


def _nice_ticks(lo: float, hi: float, max_ticks: int = 6) -> list[float]:
    if not math.isfinite(lo) or not math.isfinite(hi):
        return [0.0, 1.0]
    if hi - lo < 1e-12:
        pad = abs(lo) * 0.05 or 0.5
        lo, hi = lo - pad, hi + pad
    raw = (hi - lo) / max(1, max_ticks - 1)
    mag = 10 ** math.floor(math.log10(raw))
    for m in (1.0, 2.0, 2.5, 5.0, 10.0):
        step = m * mag
        if raw <= step:
            break
    start = math.floor(lo / step) * step
    end = math.ceil(hi / step) * step
    ticks: list[float] = []
    v = start
    for _ in range(200):
        ticks.append(round(v, 12))
        if v >= end - step * 1e-9:
            break
        v += step
    return ticks


def _linear(d0: float, d1: float, r0: float, r1: float):
    def f(x: float) -> float:
        return r0 if d1 == d0 else r0 + (float(x) - d0) / (d1 - d0) * (r1 - r0)
    return f


def _color_at(v: float) -> str:
    stops = th.DIVERGING_R
    z = max(-1.0, min(1.0, float(v)))
    t = (z + 1.0) / 2.0
    for i in range(len(stops) - 1):
        t0, c0 = stops[i]
        t1, c1 = stops[i + 1]
        if t0 <= t <= t1:
            r0, g0, b0 = th.hex_to_rgb(c0)
            r1, g1, b1 = th.hex_to_rgb(c1)
            u = (t - t0) / (t1 - t0) if t1 > t0 else 0
            return "#%02X%02X%02X" % (round(r0 + u * (r1 - r0)), round(g0 + u * (g1 - g0)), round(b0 + u * (b1 - b0)))
    return stops[-1][1]


def _font_mm(pt: float) -> float:
    return pt * 25.4 / 72.0


def _svg_text(x: float, y: float, text: Any, size: float = 9.0, *, anchor: str = "start",
              weight: str = "normal", fill: str = "#1A1A1A", rotate: float | None = None,
              extra: str = "") -> str:
    tr = f' transform="rotate({_n(rotate)} {_n(x)} {_n(y)})"' if rotate is not None else ""
    return (f'<text x="{_n(x)}" y="{_n(y)}" font-size="{_n(_font_mm(size))}" text-anchor="{anchor}" '
            f'font-weight="{weight}" fill="{fill}"{tr} {extra}>{_t(text)}</text>')


def _svg_multiline(x: float, y: float, lines: Iterable[str], size: float, *, anchor: str = "middle",
                   fill: str = "#1A1A1A") -> str:
    out = [f'<text x="{_n(x)}" y="{_n(y)}" font-size="{_n(_font_mm(size))}" text-anchor="{anchor}" fill="{fill}">']
    for i, line in enumerate(lines):
        if i == 0:
            out.append(f'<tspan x="{_n(x)}">{_t(line)}</tspan>')
        else:
            out.append(f'<tspan x="{_n(x)}" dy="{_n(_font_mm(size) * 1.2)}">{_t(line)}</tspan>')
    out.append("</text>")
    return "".join(out)


def _point(x: float, y: float, marker_index: int, color: str, size: float = 0.85, sw: float = 0.12) -> str:
    kind = marker_index % 4
    if kind == 0:
        return f'<circle cx="{_n(x)}" cy="{_n(y)}" r="{_n(size)}" fill="{color}" stroke="white" stroke-width="{_n(sw)}"/>'
    if kind == 1:
        return f'<rect x="{_n(x-size)}" y="{_n(y-size)}" width="{_n(2*size)}" height="{_n(2*size)}" fill="{color}" stroke="white" stroke-width="{_n(sw)}"/>'
    if kind == 2:
        pts = f"{_n(x)},{_n(y-size*1.15)} {_n(x-size)},{_n(y+size)} {_n(x+size)},{_n(y+size)}"
        return f'<polygon points="{pts}" fill="{color}" stroke="white" stroke-width="{_n(sw)}"/>'
    pts = f"{_n(x)},{_n(y-size*1.15)} {_n(x+size)},{_n(y)} {_n(x)},{_n(y+size*1.15)} {_n(x-size)},{_n(y)}"
    return f'<polygon points="{pts}" fill="{color}" stroke="white" stroke-width="{_n(sw)}"/>'


def _pattern_def(idx: int, style: dict[str, Any], ink: str) -> str:
    if not style.get("hatch"):
        return ""
    t = style["hatch"]
    # Distinguish hatch presence/type enough for the single-colour fallback.
    if t in {"\\\\", "xx", "++"}:
        lines = '<path d="M0,4 L4,0 M0,8 L8,0" stroke="%s" stroke-width=".35" opacity=".72"/>' % ink
    elif t in {".", ".."}:
        lines = '<circle cx="2" cy="2" r=".32" fill="%s"/><circle cx="6" cy="5" r=".32" fill="%s"/>' % (ink, ink)
    elif t in {"oo", "**"}:
        lines = '<circle cx="3" cy="3" r="1" fill="none" stroke="%s" stroke-width=".3"/>' % ink
    else:
        lines = '<path d="M-1,5 L5,-1 M2,8 L8,2" stroke="%s" stroke-width=".38" opacity=".75"/>' % ink
    return (f'<pattern id="hatch{idx}" patternUnits="userSpaceOnUse" width="7" height="7">'
            f'<rect width="7" height="7" fill="{style["color"]}" fill-opacity=".67"/>{lines}</pattern>')


class _SVG:
    def __init__(self, prepared: dict[str, Any], theme: dict[str, Any], warnings: list[str]):
        self.prep = prepared
        self.theme = theme
        self.warnings = warnings
        self.w = float(theme["width_mm"])
        self.kind = prepared["kind"]
        self.h = self._height()
        self.parts: list[str] = []
        self.ink = theme["ink"]
        self.bg = theme["background"]
        self.defs: list[str] = []
        self.base = float(theme["font_base_pt"])
        self.minpt = float(theme["font_min_pt"])
        self.left = 17.0
        self.right = max(8.0, self.w * 0.045)
        self.bottom = 26.0 if self.kind not in {"correlation_heatmap"} else min(55.0, 30 + len(prepared.get("variables", [])) * 1.5)
        self.top = 1.0
        self.pw = self.w - self.left - self.right
        self.ph = self.h - self.top - self.bottom
        self.font = "'Noto Sans CJK SC','Microsoft YaHei','SimHei','DejaVu Sans',Arial,sans-serif"

    def _height(self) -> float:
        if self.theme.get("height_mm") is not None:
            return float(self.theme["height_mm"])
        if self.kind == "correlation_heatmap":
            return float(max(125, min(195, 55 + len(self.prep.get("variables", [])) * 10.5)))
        return {"group_comparison": 125.0, "scatter": 125.0, "histogram": 110.0, "line": 115.0,
                "bar": 115.0, "stacked_bar": 115.0}.get(self.kind, 120.0)

    def add(self, s: str) -> None:
        self.parts.append(s)

    def rect(self, x: float, y: float, w: float, h: float, fill: str = "none", stroke: str = "none",
             sw: float = 0.25, extra: str = "") -> None:
        self.add(f'<rect x="{_n(x)}" y="{_n(y)}" width="{_n(w)}" height="{_n(h)}" fill="{fill}" '
                 f'stroke="{stroke}" stroke-width="{_n(sw)}" {extra}/>')

    def line(self, x1: float, y1: float, x2: float, y2: float, stroke: str = "#1A1A1A",
             sw: float = 0.25, dash: str | None = None, extra: str = "") -> None:
        d = f' stroke-dasharray="{dash}"' if dash else ""
        self.add(f'<line x1="{_n(x1)}" y1="{_n(y1)}" x2="{_n(x2)}" y2="{_n(y2)}" stroke="{stroke}" stroke-width="{_n(sw)}"{d} {extra}/>')

    def text(self, x: float, y: float, text: Any, size: float = 9.0, **kw: Any) -> None:
        self.add(_svg_text(x, y, text, size, fill=kw.pop("fill", self.ink), **kw))

    def title_and_axes(self, x_label: str, y_label: str) -> None:
        p = self.prep
        title = str(p.get("title") or "")
        prefix = str(p.get("panel_label") or "").strip()
        if prefix:
            title = prefix + "  " + title
        lines = textwrap.wrap(title, width=70, break_long_words=False) or [""]
        for i, line in enumerate(lines[:2]):
            self.text(self.left, 5.0 + i * _font_mm(self.base + 1.2) * 1.1, line, self.base + 1.2, weight="bold")
        top_extra = max(0, len(lines[:2]) - 1) * _font_mm(self.base + 1.2) * 1.2
        self.top += top_extra
        self.ph = self.h - self.top - self.bottom
        # x label and y rotated label
        self.text(self.left + self.pw / 2, self.h - 3.0, x_label, self.base + 0.4, anchor="middle")
        self.text(5.0, self.top + self.ph / 2, y_label, self.base + 0.4, anchor="middle", rotate=-90)

    def y_axis(self, values: Iterable[float], zero: bool = False, percent: bool = False) -> tuple[float, float, Any]:
        vals = [float(v) for v in values if isinstance(v, (int, float)) and math.isfinite(float(v))]
        if not vals:
            vals = [0.0, 1.0]
        lo, hi = (0.0 if zero else min(vals)), max(vals)
        if hi == lo:
            hi = lo + (abs(lo) * 0.1 or 1.0)
        ticks = _nice_ticks(lo, hi)
        if zero:
            ticks = [t for t in ticks if t >= 0] or [0.0, 1.0]
        # Reserve a little top space for annotation/value labels.
        ymax = ticks[-1] if not zero else max(ticks[-1], hi)
        if zero and ymax <= hi:
            ymax = ticks[-1] + (ticks[-1] - ticks[-2] if len(ticks) > 1 else 1.0)
            ticks.append(ymax)
        ymin = 0.0 if zero else ticks[0]
        # For non-zero baselines include the tick bounds.
        if not zero:
            ticks = _nice_ticks(min(lo, ticks[0]), max(hi, ticks[-1]))
            ymin, ymax = ticks[0], ticks[-1]
        y = _linear(ymin, ymax, self.top + self.ph, self.top)
        for t in ticks:
            yy = y(t)
            self.line(self.left, yy, self.left + self.pw, yy, self.theme["grid"], 0.18, "1.2 1.2")
            lab = f"{t * 100:.0f}%" if percent else fmt_num(t)
            self.text(self.left - 1.3, yy + _font_mm(self.base - 1.2) * 0.3, lab, max(self.minpt, self.base - 1.2), anchor="end")
        self.line(self.left, self.top, self.left, self.top + self.ph, "#555555", 0.28)
        self.line(self.left, self.top + self.ph, self.left + self.pw, self.top + self.ph, "#555555", 0.28)
        return ymin, ymax, y

    def x_categories(self, labels: list[str], positions: list[float] | None = None) -> None:
        if positions is None:
            positions = [i + 0.5 for i in range(len(labels))]
        f = _linear(0, max(1, len(labels)) if positions and positions[-1] == len(labels) - 0.5 else len(labels), self.left, self.left + self.pw)
        if len(labels) and positions and positions[0] == 0.0:
            f = _linear(0, len(labels), self.left, self.left + self.pw)
        for pos, lab in zip(positions, labels):
            xx = self.left + (pos + (0.5 if positions and positions[0] == 0.0 else 0.0)) / max(1, len(labels)) * self.pw
            lines = _wrap(lab, max(8, min(18, int(42 / max(1, len(labels)) * (len(labels)) ** 0.5))))
            self.add(_svg_multiline(xx, self.top + self.ph + _font_mm(self.base) * 1.2, lines, max(self.minpt, self.base - 1.0), anchor="middle", fill=self.ink))

    def annotation(self) -> None:
        ann = str(self.prep.get("annotation") or "").strip()
        pos = self.prep.get("annotation_position", "upper_left")
        if not ann or pos == "outside":
            return
        lines = ann.splitlines()
        size = max(self.minpt, self.base - 1.6)
        lh = _font_mm(size) * 1.24
        width_mm = max(len(x) for x in lines) * _font_mm(size) * 0.57 + 3.0
        height_mm = lh * len(lines) + 1.8
        x0 = self.left + self.pw - width_mm - 1.0 if pos == "upper_right" else self.left + 1.0
        y0 = self.top + 1.0
        self.rect(x0, y0, width_mm, height_mm, self.bg, self.theme["grid"], 0.18, 'fill-opacity=".92" rx="1.2"')
        for j, line in enumerate(lines):
            self.text(x0 + 1.2, y0 + 1.2 + _font_mm(size) * 0.95 + j * lh, line, size)

    def legend(self, labels: list[str], kinds: list[str] | None = None, title: str | None = None) -> None:
        if not labels:
            return
        size = max(self.minpt, self.base - 1.2)
        lh = _font_mm(size) * 1.35
        width = 38.0
        x0 = self.w - self.right - width
        y0 = self.top + 1.0
        h = (len(labels) + (1 if title else 0)) * lh + 2.5
        self.rect(x0, y0, width, h, self.bg, self.theme["grid"], 0.15, 'fill-opacity=".90" rx="1"')
        yy = y0 + 2.0
        if title:
            self.text(x0 + 1.2, yy + _font_mm(size) * 0.8, title, size, weight="bold")
            yy += lh
        for i, lab in enumerate(labels):
            st = th.series_style(i, self.theme)
            if kinds and kinds[i] == "line":
                dash = {"-": None, "--": "2.0 1.1", ":": "0.6 1.0", "-.": "2.0 0.9 0.6 0.9"}.get(st["linestyle"], None)
                self.line(x0 + 1.4, yy + lh * 0.33, x0 + 7.0, yy + lh * 0.33, st["color"], 0.45, dash)
            else:
                self.add(_point(x0 + 4.0, yy + lh * 0.32, i, st["color"], 0.75))
            self.text(x0 + 8.0, yy + lh * 0.72, lab, size)
            yy += lh

    def write(self, out: Path) -> Path:
        desc = self.prep.get("alt_text") or self.prep.get("auto_alt") or ""
        title = self.prep.get("title") or self.prep.get("id")
        style = (f"text{{font-family:{self.font};}}")
        doc = (f'<?xml version="1.0" encoding="UTF-8"?>\n'
               f'<svg xmlns="http://www.w3.org/2000/svg" width="{_n(self.w)}mm" height="{_n(self.h)}mm" '
               f'viewBox="0 0 {_n(self.w)} {_n(self.h)}" role="img" aria-labelledby="figtitle figdesc">\n'
               f'<title id="figtitle">{_t(title)}</title><desc id="figdesc">{_t(desc)}</desc>\n'
               f'<defs><style>{style}</style>{"".join(self.defs)}</defs>\n'
               f'<rect x="0" y="0" width="{_n(self.w)}" height="{_n(self.h)}" fill="{self.bg}"/>\n'
               + "\n".join(self.parts) + "\n</svg>\n")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(doc, encoding="utf-8", newline="\n")
        return out


def _draw_group(s: _SVG) -> None:
    p, t = s.prep, s.theme
    vals = [v for g in p["groups"] for v in g["values"]]
    s.title_and_axes(p["labels"].get("x", ""), p["labels"].get("y", ""))
    _ymin, _ymax, y = s.y_axis(vals, zero=(p["mark"] == "bar_mean_ci"))
    n = len(p["groups"])
    step = s.pw / max(1, n)
    for i, g in enumerate(p["groups"]):
        cx = s.left + step * (i + 0.5)
        st = th.series_style(i, t)
        s.defs.append(_pattern_def(i, st, s.ink))
        fill = f"url(#hatch{i})" if st["hatch"] else st["color"]
        vv = sorted(g["values"])
        if p["mark"] == "bar_mean_ci":
            row = p["summary_rows"][i]
            mean = float(row["mean"])
            bw = min(22.0, step * 0.58)
            s.rect(cx - bw / 2, y(mean), bw, y(0) - y(mean), fill, s.ink, 0.25, 'fill-opacity=".82"')
            lo, hi = row.get("mean_ci_low"), row.get("mean_ci_high")
            if lo is not None and hi is not None:
                s.line(cx, y(lo), cx, y(hi), s.ink, 0.4)
                for at in (lo, hi):
                    s.line(cx - 1.6, y(at), cx + 1.6, y(at), s.ink, 0.3)
        else:
            q1, q3 = nm.quantile(vv, 0.25), nm.quantile(vv, 0.75)
            med = nm.quantile(vv, 0.5)
            iqr = q3 - q1
            lowf, highf = q1 - 1.5 * iqr, q3 + 1.5 * iqr
            inside = [v for v in vv if lowf <= v <= highf]
            wl, wh = min(inside), max(inside)
            bw = min(24.0, step * 0.55)
            s.rect(cx - bw / 2, y(q3), bw, y(q1) - y(q3), fill, s.ink, 0.28, 'fill-opacity=".55"')
            s.line(cx - bw / 2, y(med), cx + bw / 2, y(med), s.ink, 0.55)
            s.line(cx, y(q3), cx, y(wh), s.ink, 0.28); s.line(cx, y(q1), cx, y(wl), s.ink, 0.28)
            s.line(cx - bw / 4, y(wh), cx + bw / 4, y(wh), s.ink, 0.28)
            s.line(cx - bw / 4, y(wl), cx + bw / 4, y(wl), s.ink, 0.28)
            if p["mark"] == "box_strip":
                rng = random.Random(f"sciviz-svg:{p['id']}:jitter")
                for v in vv:
                    px = cx + rng.uniform(-step * 0.20, step * 0.20)
                    s.add(_point(px, y(v), i, st["color"], min(0.8, max(0.45, 22.0 / max(12, n * 4)))))
    for i, g in enumerate(p["groups"]):
        cx = s.left + step * (i + 0.5)
        lines = _wrap(g["label"], 16) + [f"n = {len(g['values'])}"]
        s.add(_svg_multiline(cx, s.top + s.ph + _font_mm(s.base) * 1.2, lines, max(s.minpt, s.base - 1.1), anchor="middle"))
    s.annotation()


def _draw_scatter(s: _SVG) -> None:
    p, t = s.prep, s.theme
    allrows = [r for g in p["levels"] for r in p["series_rows"][g]]
    xs = [r["x"] for r in allrows]; ys = [r["y"] for r in allrows]
    s.title_and_axes(p["labels"].get("x", ""), p["labels"].get("y", ""))
    xt = _nice_ticks(min(xs), max(xs)); yt = _nice_ticks(min(ys), max(ys))
    # Expand slightly via nice bounds.
    for v in xt:
        xx = _linear(xt[0], xt[-1], s.left, s.left + s.pw)(v)
        s.line(xx, s.top, xx, s.top + s.ph, t["grid"], 0.18, "1.2 1.2")
        s.text(xx, s.top + s.ph + _font_mm(s.base - 1.2) * 1.2, fmt_num(v), max(s.minpt, s.base - 1.2), anchor="middle")
    y = None
    for v in yt:
        yy = _linear(min(yt), max(yt), s.top + s.ph, s.top)(v)
        s.line(s.left, yy, s.left + s.pw, yy, t["grid"], 0.18, "1.2 1.2")
        s.text(s.left - 1.2, yy + _font_mm(s.base - 1.2) * 0.3, fmt_num(v), max(s.minpt, s.base - 1.2), anchor="end")
    s.line(s.left, s.top, s.left, s.top + s.ph, "#555555", 0.28)
    s.line(s.left, s.top + s.ph, s.left + s.pw, s.top + s.ph, "#555555", 0.28)
    y = _linear(min(yt), max(yt), s.top + s.ph, s.top)
    x = _linear(min(xt), max(xt), s.left, s.left + s.pw)
    r = min(1.5, max(0.35, 1.3 * (120 / max(120, len(allrows))) ** 0.25))
    for i, g in enumerate(p["levels"]):
        st = th.series_style(i, t)
        for rec in p["series_rows"][g]:
            s.add(_point(x(rec["x"]), y(rec["y"]), i, st["color"], r, 0.08))
    for fit in p["stats"].get("regression_fits", []):
        g = fit["group"]
        color = th.series_style(p["levels"].index(g), t)["color"] if g in p["levels"] else s.ink
        s.line(x(fit["x_min"]), y(fit["y_at_x_min"]), x(fit["x_max"]), y(fit["y_at_x_max"]), color, 0.5)
    if p.get("hue_column"):
        s.legend([f"{g} (n={len(p['series_rows'][g])})" for g in p["levels"]], title=p["labels"].get("hue"))
    s.annotation()


def _draw_heatmap(s: _SVG) -> None:
    p, t = s.prep, s.theme
    k = len(p["variables"])
    s.right = 25.0
    s.pw = s.w - s.left - s.right
    s.bottom = min(58.0, 34.0 + k * 1.8)
    s.top = 20.0
    s.ph = s.h - s.top - s.bottom
    s.text(s.left, 6.0, p["title"], s.base + 1.2, weight="bold")
    s.text(s.left, 12.0, f"{p['method'].capitalize()} r | fixed -1 to +1 | pairwise-complete n varies", max(s.minpt, s.base - 1.4), fill="#555555")
    cellw, cellh = s.pw / k, s.ph / k
    for i in range(k):
        for j in range(k):
            if p.get("triangle", "lower") == "lower" and j > i:
                continue
            r = p["r_matrix"][i][j]
            fill = "#EEEEEE" if r is None else _color_at(float(r))
            s.rect(s.left + j * cellw, s.top + i * cellh, cellw, cellh, fill, t["background"], 0.35)
            txt = "NA" if r is None else f"{float(r):.2f}"
            q = p["q_bh_matrix"][i][j]
            if r is not None and i != j and q is not None and q < float(p["stats"].get("alpha", 0.05)):
                txt += "*"
            ink = "#FFFFFF" if r is not None and abs(float(r)) >= 0.78 else s.ink
            fs = max(s.minpt, min(9.0, 12.0 - 0.38 * k))
            s.text(s.left + (j + 0.5) * cellw, s.top + (i + 0.5) * cellh + _font_mm(fs) * 0.32, txt, fs, anchor="middle", fill=ink)
    for i in range(k):
        yy = s.top + (i + 0.5) * cellh + _font_mm(s.base - 1.2) * 0.3
        lines = _wrap(p["variables"][i], 22)
        if len(lines) == 1:
            s.text(s.left - 1.4, yy, lines[0], max(s.minpt, s.base - 1.2), anchor="end")
        else:
            s.add(_svg_multiline(s.left - 1.4, yy - _font_mm(s.base - 1.2) * (len(lines) - 1) * 0.55, lines, max(s.minpt, s.base - 1.8), anchor="end"))
        xx = s.left + (i + 0.5) * cellw
        s.text(xx, s.top + s.ph + 4.0, _wrap(p["variables"][i], 18)[0], max(s.minpt, s.base - 1.3), anchor="end", rotate=-40)
    # Colorbar gradient and ticks
    bx = s.left + s.pw + 4.0
    bh = s.ph * 0.84
    by = s.top + (s.ph - bh) / 2
    s.defs.append('<linearGradient id="rgrad" x1="0" y1="1" x2="0" y2="0">' +
                  "".join(f'<stop offset="{_n(pos * 100)}%" stop-color="{col}"/>' for pos, col in th.DIVERGING_R) +
                  "</linearGradient>")
    s.rect(bx, by, 3.6, bh, "url(#rgrad)")
    for v in [-1.0, -0.5, 0.0, 0.5, 1.0]:
        tt = (v + 1) / 2
        yy = by + bh * (1 - tt)
        s.line(bx + 3.6, yy, bx + 4.5, yy, s.ink, 0.2)
        s.text(bx + 5.2, yy + _font_mm(s.base - 1.4) * 0.3, f"{v:.1f}", max(s.minpt, s.base - 1.4))
    s.text(bx + 10.5, by + bh / 2, f"{p['method'].capitalize()} r (fixed -1 to +1)", max(s.minpt, s.base - 1.0), anchor="middle", rotate=-90)
    s.text(s.left, s.h - 5.0, p.get("annotation", ""), max(s.minpt, s.base - 1.4), fill="#555555")
    s.text(s.left + s.pw / 2, s.h - 1.8, p["labels"].get("x", ""), s.base + 0.3, anchor="middle")
    s.text(5.0, s.top + s.ph / 2, p["labels"].get("y", ""), s.base + 0.3, anchor="middle", rotate=-90)


def _draw_hist(s: _SVG) -> None:
    p, t = s.prep, s.theme
    edges = p["bin_edges"]
    s.title_and_axes(p["labels"].get("x", ""), p["labels"].get("y", ""))
    vals = [v for ser in p["series"] for v in (ser["density"] if p["normalize"] == "density" else ser["counts"])]
    _ymin, _ymax, y = s.y_axis(vals + [0], zero=True)
    x = _linear(edges[0], edges[-1], s.left, s.left + s.pw)
    for tv in _nice_ticks(edges[0], edges[-1]):
        xx = x(tv)
        s.line(xx, s.top + s.ph, xx, s.top + s.ph + 0.8, s.ink, 0.22)
        s.text(xx, s.top + s.ph + _font_mm(s.base - 1.2) * 1.2, fmt_num(tv), max(s.minpt, s.base - 1.2), anchor="middle")
    for i, ser in enumerate(p["series"]):
        st = th.series_style(i, t)
        s.defs.append(_pattern_def(i, st, s.ink))
        fill = f"url(#hatch{i})" if st["hatch"] else st["color"]
        cs = ser["density"] if p["normalize"] == "density" else ser["counts"]
        for j, c in enumerate(cs):
            if c <= 0:
                continue
            s.rect(x(edges[j]), y(c), x(edges[j + 1]) - x(edges[j]), y(0) - y(c), fill, st["color"], 0.25, 'fill-opacity=".38"')
    if p.get("labels", {}).get("hue"):
        s.legend([f"{ser['label']} (n={ser['n']})" for ser in p["series"]], title=p["labels"].get("hue"))
    s.annotation()


def _draw_line(s: _SVG) -> None:
    p, t = s.prep, s.theme
    rows = p["plot_rows"]
    xs = [r["x_numeric"] for r in rows]; ys = [r["y"] for r in rows]
    s.title_and_axes(p["labels"].get("x", ""), p["labels"].get("y", ""))
    xt = _nice_ticks(min(xs), max(xs)); yt = _nice_ticks(min(ys), max(ys))
    x = _linear(xt[0], xt[-1], s.left, s.left + s.pw)
    y = _linear(yt[0], yt[-1], s.top + s.ph, s.top)
    for v in xt:
        xx = x(v)
        s.line(xx, s.top, xx, s.top + s.ph, t["grid"], 0.18, "1.2 1.2")
        if p.get("x_is_date"):
            lab = datetime.fromtimestamp(v, tz=timezone.utc).strftime("%Y-%m-%d" if not p.get("x_time_of_day") else "%Y-%m-%d %H:%M")
        else:
            lab = fmt_num(v)
        s.add(_svg_text(xx, s.top + s.ph + _font_mm(s.base - 1.2) * 1.2, lab, max(s.minpt, s.base - 1.2), anchor="middle", rotate=-25))
    for v in yt:
        yy = y(v)
        s.line(s.left, yy, s.left + s.pw, yy, t["grid"], 0.18, "1.2 1.2")
        s.text(s.left - 1.2, yy + _font_mm(s.base - 1.2) * 0.3, fmt_num(v), max(s.minpt, s.base - 1.2), anchor="end")
    s.line(s.left, s.top, s.left, s.top + s.ph, "#555555", 0.28)
    s.line(s.left, s.top + s.ph, s.left + s.pw, s.top + s.ph, "#555555", 0.28)
    grouped: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        grouped.setdefault(r["group"], []).append(r)
    for i, ser in enumerate(p["series"]):
        st = th.series_style(i, t)
        obs = sorted(grouped.get(ser["label"], []), key=lambda r: (r["x_numeric"], r["__row_id__"]))
        pts = " ".join(f"{_n(x(r['x_numeric']))},{_n(y(r['y']))}" for r in obs)
        dash = {"-": None, "--": "2.0 1.1", ":": "0.6 1.0", "-.": "2.0 0.9 0.6 0.9"}.get(st["linestyle"], None)
        d = f' stroke-dasharray="{dash}"' if dash else ""
        s.add(f'<polyline points="{pts}" fill="none" stroke="{st["color"]}" stroke-width=".48" stroke-linejoin="round"{d}/>')
        for r in obs:
            s.add(_point(x(r["x_numeric"]), y(r["y"]), i, st["color"], 0.7))
    if p.get("labels", {}).get("hue"):
        s.legend([f"{ser['label']} (n={ser['n']})" for ser in p["series"]], ["line"] * len(p["series"]), title=p["labels"].get("hue"))
    s.annotation()


def _draw_bar(s: _SVG) -> None:
    p, t = s.prep, s.theme
    xlev = p["x_levels"]; hlev = p["hue_levels"]
    bars = {(b["x"], b["hue"]): b for b in p["bars"]}
    s.title_and_axes(p["labels"].get("x", ""), p["labels"].get("y", ""))
    vals = []
    for b in p["bars"]:
        if b.get("value") is not None:
            vals.append(float(b["value"]))
            for k in ("error_low", "error_high"):
                if b.get(k) is not None:
                    vals.append(float(b[k]))
    ymin, ymax, y = s.y_axis(vals + [0], zero=True, percent=p.get("y_is_percent", False))
    m = len(hlev); slotw = s.pw / max(1, len(xlev)); bw = slotw * (0.68 / m if m > 1 else 0.62)
    for j, h in enumerate(hlev):
        st = th.series_style(j, t)
        s.defs.append(_pattern_def(j, st, s.ink))
        fill = f"url(#hatch{j})" if st["hatch"] else st["color"]
        for i, xl in enumerate(xlev):
            b = bars.get((xl, h)) or {}
            v = b.get("value")
            if v is None:
                continue
            xx = s.left + slotw * (i + 0.5) + (j - (m - 1) / 2) * bw
            s.rect(xx - bw * 0.47, y(v), bw * 0.94, y(0) - y(v), fill, s.ink, 0.25, 'fill-opacity=".86"')
            lo, hi = b.get("error_low"), b.get("error_high")
            if lo is not None and hi is not None and lo <= v <= hi:
                s.line(xx, y(lo), xx, y(hi), s.ink, 0.32)
                s.line(xx - 1.0, y(lo), xx + 1.0, y(lo), s.ink, 0.25)
                s.line(xx - 1.0, y(hi), xx + 1.0, y(hi), s.ink, 0.25)
            if len(p["bars"]) <= 24:
                label = f"{v*100:.0f}%" if p.get("y_is_percent") else (str(int(round(v))) if p["aggregate"] == "count" else fmt_num(v))
                s.text(xx, y(hi if hi is not None and hi >= v else v) - 1.1, label, max(s.minpt, s.base - 1.8), anchor="middle")
    for i, xl in enumerate(xlev):
        xx = s.left + slotw * (i + 0.5)
        s.add(_svg_multiline(xx, s.top + s.ph + _font_mm(s.base) * 1.2, _wrap(xl, 16), max(s.minpt, s.base - 1.1), anchor="middle"))
    if p.get("labels", {}).get("hue"):
        s.legend([str(h) for h in hlev], title=p["labels"].get("hue"))
    s.annotation()


def _draw_stack(s: _SVG) -> None:
    p, t = s.prep, s.theme
    xlev, hlev = p["x_levels"], p["hue_levels"]
    segs = {(v["x"], v["hue"]): v for v in p["segments"]}
    s.title_and_axes(p["labels"].get("x", ""), p["labels"].get("y", ""))
    vals = [float(v["top"]) for v in p["segments"]]
    percent = p.get("y_is_percent", False)
    ymin, ymax, y = s.y_axis(vals + ([0] if not percent else [1]), zero=True, percent=percent)
    slotw = s.pw / len(xlev); bw = slotw * 0.62
    for j, h in enumerate(hlev):
        st = th.series_style(j, t)
        s.defs.append(_pattern_def(j, st, s.ink))
        fill = f"url(#hatch{j})" if st["hatch"] else st["color"]
        for i, xl in enumerate(xlev):
            seg = segs.get((xl, h))
            if not seg:
                continue
            v = float(seg["value"]); bottom = float(seg["bottom"]); top = float(seg["top"])
            if v <= 0:
                continue
            xx = s.left + slotw * (i + 0.5)
            s.rect(xx - bw / 2, y(top), bw, y(bottom) - y(top), fill, s.ink, 0.25)
            if (not percent) or v >= 0.06:
                lab = f"{v*100:.0f}%" if percent else f"{int(round(v))}"
                s.text(xx, y((top + bottom) / 2) + _font_mm(s.base - 1.5) * 0.3, lab, max(s.minpt, s.base - 1.5), anchor="middle",
                       fill="#FFFFFF" if th.relative_luminance(st["color"]) < 0.30 else s.ink)
    for i, xl in enumerate(xlev):
        s.add(_svg_multiline(s.left + slotw * (i + 0.5), s.top + s.ph + _font_mm(s.base) * 1.2, _wrap(xl, 16), max(s.minpt, s.base - 1.1), anchor="middle"))
    s.legend(list(hlev), title=p["labels"].get("hue"))


def render_svg(prepared: dict[str, Any], theme: dict[str, Any], out_dir: str | Path,
               formats: list[str], work_dir: str | Path) -> dict[str, Any]:
    """Write only an SVG (text vector); never pretend to write PDF/PNG."""
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    warnings: list[str] = []
    s = _SVG(prepared, theme, warnings)
    kind = prepared["kind"]
    if kind == "group_comparison":
        _draw_group(s)
    elif kind == "scatter":
        _draw_scatter(s)
    elif kind == "correlation_heatmap":
        _draw_heatmap(s)
    elif kind == "histogram":
        _draw_hist(s)
    elif kind == "line":
        _draw_line(s)
    elif kind == "bar":
        _draw_bar(s)
    elif kind == "stacked_bar":
        _draw_stack(s)
    else:
        raise ValueError(f"no SVG fallback renderer for {kind}")
    path = s.write(out / f"{prepared['id']}.svg")
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return {
        "backend": "stdlib-svg-fallback",
        "matplotlib_version": None,
        "files": [{"format": "svg", "path": f"figures/{path.name}", "bytes": path.stat().st_size, "sha256": digest}],
        "width_mm": s.w, "height_mm": s.h,
        "font_used": "Unicode sans-serif stack (system fallback; not embedded)",
        "svg_text_as_paths": False,
        "pdf_fonttype": None,
        "png_info": {},
        "warnings": ["stdlib SVG fallback used: Matplotlib publication exports were unavailable; only SVG was produced",
                     "fallback SVG text uses a system sans-serif stack and is not embedded; verify fonts with a full-SVG renderer or install Matplotlib for outlined/embedded publication exports"],
    }
