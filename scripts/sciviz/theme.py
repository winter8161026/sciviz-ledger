"""Publication theme and colour-vision / grayscale safeguards."""
from __future__ import annotations

import math
from typing import Any

VERSION = "1.1.0"
SCHEMA_PLAN = "sciviz-plan/1"
SCHEMA_RESULT = "sciviz-evidence-ledger/1.0"

# Okabe & Ito (2008) colour-universal design palette. Yellow is intentionally
# omitted as a default series colour because it has poor contrast on white.
OKABE_ITO = ["#0072B2", "#D55E00", "#009E73", "#CC79A7", "#E69F00", "#56B4E9", "#000000"]
MARKERS = ["o", "s", "^", "D", "v", "P", "X", "*"]
LINESTYLES = ["-", "--", ":", "-.", (0, (5, 2, 1, 2)), (0, (1, 1)), "-", "--"]
HATCHES = ["", "//", "\\\\", "..", "xx", "++", "oo", "**"]

# A colour-blind-friendly, perceptually ordered diverging palette for signed r.
DIVERGING_STOPS = [
    (0.00, "#7F3B08"), (0.25, "#E08214"), (0.44, "#F7E6C4"),
    (0.50, "#FFFFFF"), (0.56, "#D8E8DA"), (0.75, "#5AAE61"), (1.00, "#1B7837"),
]
# The green/brown scale is not used for r: signed correlation uses purple/orange,
# which is safer for red-green colour-vision deficiencies.
DIVERGING_R = [
    (0.00, "#3F007D"), (0.25, "#9E9AC8"), (0.50, "#FFFFFF"),
    (0.75, "#FDAE6B"), (1.00, "#7F2704"),
]


class ThemeError(ValueError):
    pass


def hex_to_rgb(color: str) -> tuple[int, int, int]:
    c = color.strip()
    if not c.startswith("#") or len(c) != 7:
        raise ThemeError(f"palette colours must be #RRGGBB, got {color!r}")
    return int(c[1:3], 16), int(c[3:5], 16), int(c[5:7], 16)


def relative_luminance(color: str) -> float:
    def lin(v: int) -> float:
        s = v / 255.0
        return s / 12.92 if s <= 0.04045 else ((s + 0.055) / 1.055) ** 2.4

    r, g, b = hex_to_rgb(color)
    return 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)


def contrast_ratio(a: str, b: str = "#FFFFFF") -> float:
    la, lb = relative_luminance(a), relative_luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def normalize_theme(theme: dict[str, Any] | None) -> dict[str, Any]:
    theme = dict(theme or {})
    if not isinstance(theme, dict):
        raise ThemeError("theme must be an object")
    out: dict[str, Any] = {
        "name": str(theme.get("name", "ledger-report")),
        "width_mm": float(theme.get("width_mm", 180)),
        "height_mm": theme.get("height_mm"),
        "dpi": int(theme.get("dpi", 600)),
        "formats": [str(x).lower() for x in theme.get("formats", ["svg", "pdf", "png"])],
        "palette_name": "okabe_ito",
        "palette": list(OKABE_ITO),
        "font": theme.get("font"),
        "background": str(theme.get("background", "#FFFFFF")),
        "ink": str(theme.get("ink", "#1A1A1A")),
        "grid": str(theme.get("grid", "#D9D9D9")),
        "alpha_points": float(theme.get("alpha_points", 0.62)),
        "font_base_pt": float(theme.get("font_base_pt", 9.0)),
        "font_min_pt": float(theme.get("font_min_pt", 7.0)),
        "line_width": float(theme.get("line_width", 1.35)),
        "rasterize_threshold": int(theme.get("rasterize_threshold", 25000)),
    }
    palette = theme.get("palette")
    if isinstance(palette, list) and palette:
        for c in palette:
            hex_to_rgb(str(c))
        out["palette"] = [str(c) for c in palette]
        out["palette_name"] = "custom"
    elif isinstance(palette, str) and palette not in {"okabe_ito", "colorblind", "high_contrast"}:
        raise ThemeError("unknown palette name; use a list of #RRGGBB colours or 'okabe_ito'")
    if out["width_mm"] < 60 or out["width_mm"] > 400:
        raise ThemeError("theme.width_mm must be between 60 and 400")
    if out["height_mm"] is not None and not (45 <= float(out["height_mm"]) <= 400):
        raise ThemeError("theme.height_mm must be between 45 and 400")
    if out["dpi"] < 300 or out["dpi"] > 1200:
        raise ThemeError("theme.dpi must be between 300 and 1200 for publication output")
    allowed = {"svg", "pdf", "png"}
    unknown = set(out["formats"]) - allowed
    if unknown:
        raise ThemeError(f"unknown export format(s): {sorted(unknown)}; allowed: svg, pdf, png")
    if not out["formats"]:
        raise ThemeError("theme.formats cannot be empty")
    if out["font_min_pt"] < 5:
        raise ThemeError("theme.font_min_pt below 5 pt is not accepted for publication readability")
    for k in ("background", "ink", "grid"):
        hex_to_rgb(out[k])
    return out


def series_style(index: int, theme: dict[str, Any]) -> dict[str, Any]:
    pal = theme["palette"]
    color = pal[index % len(pal)]
    return {
        "color": color,
        "marker": MARKERS[index % len(MARKERS)],
        "linestyle": LINESTYLES[index % len(LINESTYLES)],
        "hatch": HATCHES[index % len(HATCHES)],
    }


def accessibility_audit(theme: dict[str, Any], n_series: int, kind: str) -> dict[str, Any]:
    """Document redundant encodings and surface low-contrast risk on white."""
    styles = [series_style(i, theme) for i in range(max(0, n_series))]
    colors = [x["color"] for x in styles]
    lum = [round(relative_luminance(c), 5) for c in colors]
    contrast = [round(contrast_ratio(c, theme["background"]), 3) for c in colors]
    warnings: list[str] = []
    for s, cr, c in zip(styles, contrast, colors):
        if cr < 3.0:
            warnings.append(f"colour {c} has contrast {cr:.2f}:1 against background; do not rely on it alone")
    # Adjacent palette colours may be close in grayscale; every multi-series
    # mark carries a redundant marker, line-style, hatch or direct label.
    gray_close = []
    for i in range(len(colors)):
        for j in range(i + 1, len(colors)):
            if abs(lum[i] - lum[j]) < 0.06:
                gray_close.append([i, j])
    secondary = {
        "scatter": "distinct marker shape per hue group",
        "line": "distinct dash pattern and marker per series",
        "group_comparison": "distinct box hatch and strip marker per group",
        "correlation_heatmap": "signed text in every cell and fixed endpoints on colour bar",
        "distribution": "direct legend and distinct legend entries",
        "bar": "direct category labels and hatch (for groups)",
    }.get(kind, "direct labels and labelled axes")
    return {
        "palette_name": theme["palette_name"],
        "palette": colors,
        "serialized_gray_luminance_0_to_1": lum,
        "contrast_against_background": contrast,
        "low_contrast_warnings": warnings,
        "close_grayscale_pairs_secondary_encoding_required": gray_close,
        "redundant_encoding": secondary,
        "cvd_note": ("Okabe-Ito base colours plus labelled positions and redundant marker/line/hatch shapes; "
                     "this is a design audit, not a certified colour-vision simulation."),
    }
