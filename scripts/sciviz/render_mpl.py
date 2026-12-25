"""Publication renderer for SciViz Ledger.

Matplotlib is an optional runtime dependency. It is imported lazily so the
inspection, planning, cleaning and validation commands work in a minimal
standard-library Python environment.
"""
from __future__ import annotations

import hashlib
import math
import os
import textwrap
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import theme as th
from .formatting import fmt_num, safe_label


class RenderError(RuntimeError):
    pass


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _has_cjk(*texts: Any) -> bool:
    for t in texts:
        s = str(t or "")
        if any("\u3400" <= ch <= "\u9fff" or "\uf900" <= ch <= "\ufaff" for ch in s):
            return True
    return False


def _wrap(s: Any, width: int = 26) -> str:
    s = str(s)
    if len(s) <= width:
        return s
    # textwrap handles spaces; very long unspaced identifiers are split anyway.
    return "\n".join(textwrap.wrap(s, width=width, break_long_words=True, break_on_hyphens=False))


def _title_wrap(title: str, width_mm: float) -> str:
    max_chars = max(18, int(width_mm * 0.37))
    return "\n".join(textwrap.wrap(title, width=max_chars, break_long_words=False)) if len(title) > max_chars else title


def _font_setup(theme: dict[str, Any], prepared: dict[str, Any], warnings: list[str]) -> str:
    import matplotlib.font_manager as fm

    available = {f.name for f in fm.fontManager.ttflist}
    labels = prepared.get("labels") or {}
    cjk = _has_cjk(prepared.get("title"), labels.get("x"), labels.get("y"), labels.get("hue"),
                   prepared.get("annotation"), *(prepared.get("caption_auto", ""),))
    if cjk:
        prefer = ["Noto Sans CJK SC", "Noto Sans SC", "Source Han Sans SC", "Microsoft YaHei",
                  "Microsoft YaHei UI", "SimHei", "DengXian", "Microsoft JhengHei",
                  "WenQuanYi Zen Hei", "Arial Unicode MS", "SimSun", "DejaVu Sans"]
    else:
        prefer = ["DejaVu Sans", "Arial", "Liberation Sans", "Helvetica", "Nimbus Sans"]
    wanted = str(theme.get("font") or "").strip()
    ordered = ([wanted] if wanted else []) + prefer
    chosen = next((name for name in ordered if name in available), None)
    if chosen is None:
        chosen = "DejaVu Sans"
        warnings.append("no preferred font found; falling back to DejaVu Sans")
    if wanted and chosen != wanted:
        warnings.append(f"requested font {wanted!r} unavailable; using {chosen!r}")
    fallback = [name for name in prefer if name in available and name != chosen]
    import matplotlib
    matplotlib.rcParams["font.family"] = "sans-serif"
    matplotlib.rcParams["font.sans-serif"] = [chosen] + fallback + ["DejaVu Sans"]
    if cjk and chosen == "DejaVu Sans" and not any(n in available for n in prefer if "CJK" in n or "YaHei" in n or "SimHei" in n or "SimSun" in n or "Hei" in n):
        warnings.append("CJK characters are present but no CJK font was detected; glyph coverage may be incomplete")
    return chosen


def _wrap_tick_labels(labels: list[str], width: int = 20) -> list[str]:
    return [_wrap(x, width) for x in labels]


def _default_height_mm(prepared: dict[str, Any], theme: dict[str, Any]) -> float:
    if theme.get("height_mm") is not None:
        return float(theme["height_mm"])
    if prepared["kind"] == "correlation_heatmap":
        k = len(prepared.get("variables", []))
        return float(max(115, min(190, 42 + k * 10.5)))
    base = {"group_comparison": 125.0, "scatter": 125.0, "histogram": 110.0, "line": 115.0,
            "bar": 115.0, "stacked_bar": 115.0}.get(prepared["kind"], 120.0)
    return base * (0.82 if float(theme["width_mm"]) < 120 else 1.0)


def _style_axes(ax: Any, theme: dict[str, Any], grid_axis: str = "y", base: float = 9.0) -> None:
    ink = theme["ink"]
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#4D4D4D")
        ax.spines[side].set_linewidth(0.8)
    if grid_axis == "both":
        ax.grid(True, axis="both", color=theme["grid"], linewidth=0.55, alpha=0.7, linestyle="--")
    elif grid_axis in {"y", "x"}:
        ax.grid(True, axis=grid_axis, color=theme["grid"], linewidth=0.55, alpha=0.7, linestyle="--")
    ax.set_axisbelow(True)
    tick = max(theme["font_min_pt"], base - 1.0)
    ax.tick_params(axis="both", which="major", labelsize=tick, colors=ink, length=3, width=0.7)
    ax.tick_params(axis="both", which="minor", labelsize=max(theme["font_min_pt"], base - 2.0), colors=ink)


def _set_labels(ax: Any, prepared: dict[str, Any], theme: dict[str, Any]) -> None:
    base = theme["font_base_pt"]
    ax.set_xlabel(prepared["labels"].get("x", ""), fontsize=max(theme["font_min_pt"], base + 0.5), color=theme["ink"], labelpad=5)
    ax.set_ylabel(prepared["labels"].get("y", ""), fontsize=max(theme["font_min_pt"], base + 0.5), color=theme["ink"], labelpad=5)


def _set_title(ax: Any, prepared: dict[str, Any], theme: dict[str, Any]) -> None:
    prefix = str(prepared.get("panel_label") or "").strip()
    title = _title_wrap(str(prepared.get("title") or ""), float(theme["width_mm"]))
    if prefix:
        title = f"{prefix}  {title}"
    ax.set_title(title, loc="left", fontsize=max(theme["font_min_pt"], theme["font_base_pt"] + 1.1),
                 fontweight="bold", color=theme["ink"], pad=10)


def _annotate(ax: Any, prepared: dict[str, Any], theme: dict[str, Any], *, y_top: float = 0.985) -> None:
    text = str(prepared.get("annotation") or "").strip()
    pos = prepared.get("annotation_position", "upper_left")
    if not text or pos == "outside":
        return
    base = theme["font_base_pt"]
    if pos == "upper_right":
        x, ha = 0.985, "right"
    else:
        x, ha = 0.012, "left"
    # Narrow single-column figures need wrapped in-axes statistics boxes.
    max_chars = max(22, int(float(theme["width_mm"]) * 0.46))
    wrapped: list[str] = []
    for line in text.splitlines():
        wrapped.extend(textwrap.wrap(line, width=max_chars, break_long_words=False, break_on_hyphens=False) or [""])
    text = "\n".join(wrapped)
    ax.text(x, y_top, text, transform=ax.transAxes, ha=ha, va="top",
            fontsize=max(theme["font_min_pt"], base - 1.5), color=theme["ink"], zorder=30,
            linespacing=1.3,
            bbox={"boxstyle": "round,pad=0.35", "facecolor": theme["background"],
                  "edgecolor": theme["grid"], "alpha": 0.90, "linewidth": 0.6})


def _draw_group_comparison(ax: Any, prepared: dict[str, Any], theme: dict[str, Any]) -> None:
    import random
    base = theme["font_base_pt"]
    ink = theme["ink"]
    groups = prepared["groups"]
    k = len(groups)
    mark = prepared.get("mark", "box_strip")
    rng = random.Random(f"sciviz:{prepared['id']}:jitter")
    for i, g in enumerate(groups):
        style = th.series_style(i, theme)
        color = style["color"]
        vals = [float(v) for v in g["values"]]
        pos = i
        if mark in {"box", "box_strip"}:
            bp = ax.boxplot([vals], positions=[pos], widths=0.54, patch_artist=True,
                            showfliers=(mark == "box"), whis=1.5, manage_ticks=False,
                            medianprops={"color": ink, "linewidth": 1.5},
                            whiskerprops={"color": ink, "linewidth": 1.0},
                            capprops={"color": ink, "linewidth": 1.0},
                            flierprops={"marker": style["marker"], "markersize": 4.5,
                                        "markerfacecolor": color, "markeredgecolor": ink,
                                        "markeredgewidth": 0.5},
                            boxprops={"facecolor": color, "edgecolor": ink,
                                      "linewidth": 0.9, "alpha": 0.45, "hatch": style["hatch"]})
            if mark == "box_strip":
                xs = [pos + rng.uniform(-0.14, 0.14) for _ in vals]
                ax.scatter(xs, vals, s=17 if len(vals) <= 300 else 11, marker=style["marker"],
                           facecolors=color, edgecolors=theme["background"], linewidths=0.25,
                           alpha=theme["alpha_points"] if len(vals) <= 300 else 0.42, zorder=5)
        else:
            s = prepared["summary_rows"][i]
            mean = s.get("mean")
            if mean is not None:
                ax.bar(pos, mean, width=0.60, color=color, edgecolor=ink, linewidth=0.8,
                       alpha=0.80, hatch=style["hatch"], zorder=3)
                lo, hi = s.get("mean_ci_low"), s.get("mean_ci_high")
                if lo is not None and hi is not None and mean is not None:
                    ax.errorbar(pos, mean, yerr=[[max(0.0, mean - lo)], [max(0.0, hi - mean)]],
                                fmt="none", ecolor=ink, elinewidth=1.15, capsize=3.2, capthick=1.1, zorder=6)
    ax.set_xticks(range(k))
    ax.set_xticklabels([f"{_wrap(g['label'], 18)}\nn = {len(g['values'])}" for g in groups],
                       rotation=(20 if max(len(str(g["label"])) for g in groups) > 10 else 0),
                       ha="right" if max(len(str(g["label"])) for g in groups) > 10 else "center")
    _style_axes(ax, theme, "y", base)
    _set_labels(ax, prepared, theme)
    _set_title(ax, prepared, theme)
    ymin, ymax = ax.get_ylim()
    pairs = (prepared.get("stats") or {}).get("pairwise") or []
    draw_brackets = bool(pairs) and k <= 5 and mark != "bar_mean_ci"
    if mark == "bar_mean_ci":
        ax.set_ylim(0, ymax * 1.18 if ymax > 0 else 1)
    else:
        span = ymax - ymin
        if span <= 0:
            span = abs(ymax) * 0.2 or 1.0
        if not draw_brackets:
            head = 0.23
        else:
            # Reserve room for the wrapped statistics box (estimated in axes fraction)
            # plus one bracket row per pairwise comparison, so brackets never sit under it.
            fs = max(theme["font_min_pt"], base - 1.5)
            max_chars = max(22, int(float(theme["width_mm"]) * 0.46))
            n_lines = sum(max(1, len(textwrap.wrap(line, width=max_chars, break_long_words=False, break_on_hyphens=False) or [""]))
                          for line in str(prepared.get("annotation") or "").splitlines())
            axes_h_in = ax.get_position().height * ax.figure.get_figheight()
            box_frac = min(0.6, ((n_lines * fs * 1.3 + 0.7 * fs) / 72) / max(1e-6, axes_h_in))
            head = (box_frac + 0.05 + 0.035 + 0.075 * len(pairs) + 0.03) / (1 - box_frac)
        ax.set_ylim(ymin, ymax + head * span)
        if draw_brackets:
            # Significance brackets for the Holm-adjusted pairwise follow-up tests.
            labels = [g["label"] for g in groups]
            ordered = sorted(pairs, key=lambda pr: (abs(labels.index(pr["group_2"]) - labels.index(pr["group_1"])), labels.index(pr["group_1"])))
            tick = 0.022 * span
            for n, pr in enumerate(ordered):
                i, j = labels.index(pr["group_1"]), labels.index(pr["group_2"])
                h = ymax + 0.035 * span + n * 0.075 * span
                p = pr.get("p_value_holm")
                star = "***" if p is not None and p < 0.001 else "**" if p is not None and p < 0.01 else "*" if p is not None and p < 0.05 else "ns"
                ax.plot([i, i, j, j], [h, h + tick, h + tick, h], color=ink, linewidth=0.8, clip_on=False, zorder=7)
                ax.text((i + j) / 2, h + tick * 1.1, star, ha="center", va="bottom", fontsize=max(theme["font_min_pt"], base - 0.5), color=ink, zorder=7)
    _annotate(ax, prepared, theme)


def _draw_scatter(ax: Any, prepared: dict[str, Any], theme: dict[str, Any]) -> None:
    base = theme["font_base_pt"]
    hue = prepared.get("hue_column")
    total = prepared["stats"]["n_complete_pairs"]
    for i, g in enumerate(prepared["levels"]):
        rows = prepared["series_rows"][g]
        style = th.series_style(i, theme)
        xs = [r["x"] for r in rows]
        ys = [r["y"] for r in rows]
        ax.scatter(xs, ys, s=31 if total <= 80 else (22 if total <= 500 else 15),
                   marker=style["marker"], color=style["color"],
                   alpha=theme["alpha_points"] if total <= 500 else min(0.5, theme["alpha_points"]),
                   edgecolors=theme["background"], linewidths=0.35, label=g if hue else None,
                   rasterized=(total > theme["rasterize_threshold"]), zorder=3)
    # OLS lines are drawn from stored slope/intercept endpoints, not refitted here.
    if prepared["stats"].get("regression_fits"):
        for fit in prepared["stats"]["regression_fits"]:
            g = fit["group"]
            if hue and g in prepared["levels"]:
                idx = prepared["levels"].index(g)
                style = th.series_style(idx, theme)
                color, ls = style["color"], "-"
            else:
                color, ls = theme["ink"], "--"
            ax.plot([fit["x_min"], fit["x_max"]], [fit["y_at_x_min"], fit["y_at_x_max"]],
                    color=color, linewidth=1.8 if hue else 1.5, linestyle=ls, alpha=0.95, zorder=4)
    _style_axes(ax, theme, "both", base)
    _set_labels(ax, prepared, theme)
    _set_title(ax, prepared, theme)
    if hue:
        ax.legend(title=prepared["labels"].get("hue"), loc="best", frameon=False,
                  fontsize=max(theme["font_min_pt"], base - 1.2),
                  title_fontsize=max(theme["font_min_pt"], base - 0.8),
                  markerscale=1.15, handletextpad=0.35, borderaxespad=0.8)
    # Add headroom so the statistics box does not obscure the densest top area.
    lo, hi = ax.get_ylim()
    span = hi - lo if hi > lo else (abs(hi) or 1.0)
    ax.set_ylim(lo, hi + 0.17 * span)
    _annotate(ax, prepared, theme)


def _draw_heatmap(ax: Any, fig: Any, prepared: dict[str, Any], theme: dict[str, Any]) -> None:
    import numpy as np
    from matplotlib.colors import LinearSegmentedColormap
    k = len(prepared["variables"])
    inks = theme["ink"]
    base = theme["font_base_pt"]
    arr = np.array([[np.nan if v is None else float(v) for v in row] for row in prepared["r_matrix"]], dtype=float)
    if prepared.get("triangle", "lower") == "lower":
        arr = np.ma.masked_where(np.triu(np.ones_like(arr, dtype=bool), k=1), arr)
    cmap = LinearSegmentedColormap.from_list("sciviz_pu_or", th.DIVERGING_R)
    ax.set_facecolor(theme["background"])
    # QuadMesh keeps every coloured cell as vector geometry in SVG/PDF.
    # (imshow would embed a raster image even though the source is numeric.)
    im = ax.pcolormesh(np.arange(k + 1), np.arange(k + 1), arr,
                       cmap=cmap, vmin=-1.0, vmax=1.0, shading="flat", zorder=1)
    ax.set_xlim(0, k)
    ax.set_ylim(k, 0)
    # White grid lines along the integer cell boundaries separate cells.
    ax.set_xticks(np.arange(0, k + 1, 1), minor=True)
    ax.set_yticks(np.arange(0, k + 1, 1), minor=True)
    ax.grid(which="minor", color=theme["background"], linestyle="-", linewidth=1.2)
    ax.tick_params(which="minor", bottom=False, left=False)
    for spine in ax.spines.values():
        spine.set_visible(False)
    ax.set_xticks(np.arange(k) + 0.5)
    ax.set_yticks(np.arange(k) + 0.5)
    # Keep identifier tokens intact; wrapping inside a long variable name at an
    # arbitrary character makes scientific labels harder to decode. Constrained
    # layout accounts for the wider unbroken tick labels.
    ax.set_xticklabels([str(v) for v in prepared["variables"]], rotation=42, ha="right", rotation_mode="anchor")
    ax.set_yticklabels([str(v) for v in prepared["variables"]])
    ax.tick_params(axis="both", which="major", labelsize=max(theme["font_min_pt"], base - 1.2),
                   colors=inks, length=0)
    fs = max(theme["font_min_pt"], min(9.4, 12.4 - 0.38 * k))
    for i in range(k):
        for j in range(k):
            if prepared.get("triangle", "lower") == "lower" and j > i:
                continue
            r = prepared["r_matrix"][i][j]
            if r is None:
                txt = "NA"
                color = inks
            else:
                txt = f"{float(r):.2f}"
                q = prepared["q_bh_matrix"][i][j]
                if i != j and q is not None and q < float(prepared["stats"].get("alpha", 0.05)):
                    txt += "*"
                color = "#FFFFFF" if abs(float(r)) >= 0.78 else inks
            ax.text(j + 0.5, i + 0.5, txt, ha="center", va="center", fontsize=fs, color=color, zorder=5)
    _set_title(ax, prepared, theme)
    _set_labels(ax, prepared, theme)
    # Place exact n-range as a figure-level suffix below tick labels and x-label,
    # so constrained layout reserves space and there is no overlap.
    ann_chars = max(22, int(float(theme["width_mm"]) * 0.55))
    ann_lines: list[str] = []
    for line in str(prepared.get("annotation", "")).splitlines():
        ann_lines.extend(textwrap.wrap(line, width=ann_chars, break_long_words=False, break_on_hyphens=False) or [""])
    fig.supxlabel("\n".join(ann_lines), x=0.01, ha="left", va="bottom",
                  fontsize=max(theme["font_min_pt"], base - 1.5), color=inks)
    cb = fig.colorbar(im, ax=ax, fraction=0.042, pad=0.025, shrink=0.86, aspect=22)
    # Matplotlib rasterizes colorbar solids by default (a base64 PNG inside
    # SVG/PDF), even when the matrix itself is a vector QuadMesh. Explicitly
    # disable both rasterization and auto-antialias so the whole figure
    # stays vector, as required for a publication-grade SVG/PDF export.
    cb.solids.set_rasterized(False)
    cb.solids.set_antialiased(False)
    cb.set_label(f"{prepared['method'].capitalize()} r (fixed -1 to +1)",
                 fontsize=max(theme["font_min_pt"], base - 0.5), color=inks)
    cb.ax.tick_params(labelsize=max(theme["font_min_pt"], base - 1.2), colors=inks)
    cb.outline.set_visible(False)


def _draw_histogram(ax: Any, prepared: dict[str, Any], theme: dict[str, Any]) -> None:
    from matplotlib.lines import Line2D
    edges = prepared["bin_edges"]
    base = theme["font_base_pt"]
    for i, s in enumerate(prepared["series"]):
        style = th.series_style(i, theme)
        vals = s["density"] if prepared["normalize"] == "density" else s["counts"]
        # Light area fills plus distinct step line styles remain legible in
        # grayscale without the visual mud caused by overlapping hatch fills.
        ax.stairs(vals, edges, fill=True, facecolor=style["color"], alpha=0.16,
                  edgecolor="none", zorder=2 + i * 2)
        step_y = list(vals) + ([vals[-1]] if vals else [0])
        ax.step(edges, step_y, where="post", color=style["color"], linewidth=1.55,
                linestyle=style["linestyle"], zorder=3 + i * 2)
    _style_axes(ax, theme, "y", base)
    _set_labels(ax, prepared, theme)
    _set_title(ax, prepared, theme)
    ax.set_xlim(edges[0], edges[-1])
    lo, hi = ax.get_ylim()
    ax.set_ylim(0, hi * 1.16 if hi > 0 else 1)
    if prepared["labels"].get("hue"):
        handles = [Line2D([0], [0], color=th.series_style(i, theme)["color"], lw=1.7,
                          linestyle=th.series_style(i, theme)["linestyle"],
                          label=f"{s['label']} (n={s['n']})") for i, s in enumerate(prepared["series"])]
        ax.legend(handles=handles, title=prepared["labels"].get("hue"), loc="best", frameon=False,
                  fontsize=max(theme["font_min_pt"], base - 1.2),
                  title_fontsize=max(theme["font_min_pt"], base - 0.8))
    _annotate(ax, prepared, theme)


def _draw_line(ax: Any, prepared: dict[str, Any], theme: dict[str, Any]) -> None:
    from matplotlib.ticker import FuncFormatter, MaxNLocator
    base = theme["font_base_pt"]
    grouped: dict[str, list[dict[str, Any]]] = {}
    for r in prepared["plot_rows"]:
        grouped.setdefault(r["group"], []).append(r)
    for i, s in enumerate(prepared["series"]):
        g = s["label"]
        obs = sorted(grouped.get(g, []), key=lambda r: (r["x_numeric"], r["__row_id__"]))
        style = th.series_style(i, theme)
        ax.plot([r["x_numeric"] for r in obs], [r["y"] for r in obs], color=style["color"],
                linestyle=style["linestyle"], marker=style["marker"], linewidth=1.45,
                markersize=4.2 if len(obs) <= 300 else 2.5, markeredgewidth=0.5,
                markeredgecolor=theme["background"], alpha=0.92,
                label=f"{g} (n={s['n']})" if prepared["labels"].get("hue") else None, zorder=3 + i)
        errs = [r.get("err") for r in obs]
        if errs and all(e is not None for e in errs):
            ax.errorbar([r["x_numeric"] for r in obs], [r["y"] for r in obs], yerr=errs, fmt="none",
                        ecolor=theme["ink"], elinewidth=0.9, capsize=2.6, capthick=0.9, alpha=0.85, zorder=2)
    if prepared.get("x_is_date"):
        fmt = "%Y-%m-%d\n%H:%M" if prepared.get("x_time_of_day") else "%Y-%m-%d"
        ax.xaxis.set_major_locator(MaxNLocator(nbins=5, prune=None))
        ax.xaxis.set_major_formatter(FuncFormatter(lambda x, pos: datetime.fromtimestamp(float(x), tz=timezone.utc).strftime(fmt)))
        ax.tick_params(axis="x", labelrotation=22)
        for lab in ax.get_xticklabels():
            lab.set_ha("right")
    _style_axes(ax, theme, "y", base)
    _set_labels(ax, prepared, theme)
    _set_title(ax, prepared, theme)
    lo, hi = ax.get_ylim()
    span = hi - lo if hi > lo else (abs(hi) or 1.0)
    ax.set_ylim(lo, hi + 0.21 * span)
    if prepared["labels"].get("hue"):
        ax.legend(title=prepared["labels"].get("hue"), loc="best", frameon=False,
                  fontsize=max(theme["font_min_pt"], base - 1.3),
                  title_fontsize=max(theme["font_min_pt"], base - 0.8), ncol=(2 if len(prepared["series"]) > 5 else 1))
    _annotate(ax, prepared, theme)


def _draw_bar(ax: Any, prepared: dict[str, Any], theme: dict[str, Any]) -> None:
    from matplotlib.patches import Patch
    from matplotlib.ticker import PercentFormatter
    base = theme["font_base_pt"]
    xlevels, hlevels = prepared["x_levels"], prepared["hue_levels"]
    bars = {(b["x"], b["hue"]): b for b in prepared["bars"]}
    m = len(hlevels)
    width = 0.62 if m <= 1 else min(0.32, 0.78 / m)
    xpos = list(range(len(xlevels)))
    max_top = 0.0
    for j, h in enumerate(hlevels):
        style = th.series_style(j, theme)
        offs = (j - (m - 1) / 2.0) * width
        for i, x in enumerate(xlevels):
            b = bars.get((x, h)) or {}
            v = b.get("value")
            if v is None:
                continue
            v = float(v)
            pos = i + offs
            ax.bar(pos, v, width=width * 0.94, color=style["color"], edgecolor=theme["ink"],
                   linewidth=0.65, alpha=0.86, hatch=style["hatch"], zorder=3,
                   label=(h if (i == 0 and prepared["labels"].get("hue")) else None))
            lo, hi = b.get("error_low"), b.get("error_high")
            if lo is not None and hi is not None:
                lo, hi = float(lo), float(hi)
                if lo <= v <= hi and (hi - lo) > 0:
                    ax.errorbar(pos, v, yerr=[[v - lo], [hi - v]], fmt="none", ecolor=theme["ink"],
                                elinewidth=1.05, capsize=2.8, capthick=0.9, zorder=6)
                    max_top = max(max_top, hi)
                else:
                    max_top = max(max_top, v)
            else:
                max_top = max(max_top, v)
    # Direct value labels for modest charts; exact values remain in CSV for all.
    if len(prepared["bars"]) <= 24:
        for j, h in enumerate(hlevels):
            offs = (j - (m - 1) / 2.0) * width
            for i, x in enumerate(xlevels):
                b = bars.get((x, h)) or {}
                v = b.get("value")
                if v is None:
                    continue
                top = b.get("error_high")
                if top is None or top < v:
                    top = v
                txt = f"{float(v) * 100:.0f}%" if prepared.get("y_is_percent") else (
                    f"{int(round(float(v)))}" if prepared["aggregate"] == "count" and b.get("error_low") is None
                    and float(v).is_integer() else fmt_num(v))
                ax.text(i + offs, float(top) + max(max_top, 1.0) * 0.015, txt, ha="center", va="bottom",
                        fontsize=max(theme["font_min_pt"], base - 1.8), color=theme["ink"], zorder=8)
    ax.set_xticks(xpos)
    ax.set_xticklabels([_wrap(x, 18) for x in xlevels],
                       rotation=(18 if max(len(x) for x in xlevels) > 10 else 0),
                       ha="right" if max(len(x) for x in xlevels) > 10 else "center")
    _style_axes(ax, theme, "y", base)
    _set_labels(ax, prepared, theme)
    _set_title(ax, prepared, theme)
    ax.set_ylim(0, (max(max_top, 1e-9) * 1.25) if not prepared.get("y_is_percent") else min(1.08, max(1.0, max_top * 1.12)))
    if prepared.get("y_is_percent"):
        ax.yaxis.set_major_formatter(PercentFormatter(xmax=1.0, decimals=0))
    if prepared["labels"].get("hue"):
        handles = [Patch(facecolor=th.series_style(j, theme)["color"], edgecolor=theme["ink"], alpha=0.85,
                         hatch=th.series_style(j, theme)["hatch"], label=h or "NA") for j, h in enumerate(hlevels)]
        ax.legend(handles=handles, title=prepared["labels"].get("hue"), loc="best", frameon=False,
                  fontsize=max(theme["font_min_pt"], base - 1.2),
                  title_fontsize=max(theme["font_min_pt"], base - 0.8), ncol=(2 if len(hlevels) > 5 else 1))
    _annotate(ax, prepared, theme)


def _draw_stacked_bar(ax: Any, prepared: dict[str, Any], theme: dict[str, Any]) -> None:
    from matplotlib.patches import Patch
    from matplotlib.ticker import PercentFormatter
    base = theme["font_base_pt"]
    xlevels, hlevels = prepared["x_levels"], prepared["hue_levels"]
    segmap = {(s["x"], s["hue"]): s for s in prepared["segments"]}
    heights = {h: [] for h in hlevels}
    bottoms = {h: [] for h in hlevels}
    for h in hlevels:
        for x in xlevels:
            s = segmap.get((x, h)) or {"bottom": 0.0, "value": 0.0}
            bottoms[h].append(float(s["bottom"]))
            heights[h].append(float(s["value"]))
    for j, h in enumerate(hlevels):
        style = th.series_style(j, theme)
        ax.bar(range(len(xlevels)), heights[h], bottom=bottoms[h], width=0.62, color=style["color"],
               edgecolor=theme["ink"], linewidth=0.6, hatch=style["hatch"], label=h, zorder=3)
        for i, x in enumerate(xlevels):
            s = segmap.get((x, h)) or {}
            v = float(s.get("value") or 0.0)
            if v <= 0:
                continue
            if prepared.get("y_is_percent") and v < 0.06:
                continue
            txt = f"{v * 100:.0f}%" if prepared.get("y_is_percent") or prepared["stats"].get("normalize") == "proportion" else f"{int(round(v))}"
            ax.text(i, float(s.get("bottom") or 0.0) + v / 2.0, txt, ha="center", va="center",
                    fontsize=max(theme["font_min_pt"], base - 1.6),
                    color="#FFFFFF" if th.relative_luminance(style["color"]) < 0.30 else theme["ink"],
                    zorder=6)
    ax.set_xticks(range(len(xlevels)))
    ax.set_xticklabels([_wrap(x, 18) for x in xlevels],
                       rotation=(18 if max(len(x) for x in xlevels) > 10 else 0),
                       ha="right" if max(len(x) for x in xlevels) > 10 else "center")
    _style_axes(ax, theme, "y", base)
    _set_labels(ax, prepared, theme)
    _set_title(ax, prepared, theme)
    if prepared.get("y_is_percent"):
        ax.set_ylim(0, 1.06)
        ax.yaxis.set_major_formatter(PercentFormatter(xmax=1.0, decimals=0))
    handles = [Patch(facecolor=th.series_style(j, theme)["color"], edgecolor=theme["ink"],
                     hatch=th.series_style(j, theme)["hatch"], label=h) for j, h in enumerate(hlevels)]
    ax.legend(handles=handles, title=prepared["labels"].get("hue"), loc="upper left",
              bbox_to_anchor=(1.01, 1.0), frameon=False,
              fontsize=max(theme["font_min_pt"], base - 1.3),
              title_fontsize=max(theme["font_min_pt"], base - 0.8),
              ncol=(2 if len(hlevels) > 8 else 1))


def render_matplotlib(
    prepared: dict[str, Any],
    theme: dict[str, Any],
    out_dir: str | Path,
    formats: list[str],
    work_dir: str | Path,
) -> dict[str, Any]:
    """Render one prepared figure and return file metadata plus runtime notes."""
    if os.environ.get("SCIVIZ_DISABLE_MPL", "").strip().lower() in {"1", "true", "yes"}:
        raise RenderError("matplotlib disabled by SCIVIZ_DISABLE_MPL")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    work = Path(work_dir)
    work.mkdir(parents=True, exist_ok=True)
    os.environ["MPLCONFIGDIR"] = str((work / "mplconfig").resolve())
    (work / "mplconfig").mkdir(parents=True, exist_ok=True)
    try:
        import matplotlib
        matplotlib.use("Agg", force=True)
        import matplotlib.pyplot as plt
        from matplotlib import rc_context
    except Exception as exc:
        raise RenderError(f"matplotlib unavailable: {type(exc).__name__}: {exc}") from exc
    warnings: list[str] = []
    font_used = _font_setup(theme, prepared, warnings)
    wmm = float(theme["width_mm"])
    hmm = _default_height_mm(prepared, theme)
    fig = None
    files: list[dict[str, Any]] = []
    rc = {
        "axes.unicode_minus": False,
        "font.family": matplotlib.rcParams["font.family"],
        "font.sans-serif": list(matplotlib.rcParams["font.sans-serif"]),
        "svg.fonttype": "path",
        "svg.hashsalt": "sciviz-ledger-v1",
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "path.simplify": True,
        "axes.facecolor": theme["background"],
        "figure.facecolor": theme["background"],
        "savefig.facecolor": theme["background"],
        "axes.edgecolor": "#4D4D4D",
        "text.color": theme["ink"],
    }
    with rc_context(rc):
        try:
            fig, ax = plt.subplots(figsize=(wmm / 25.4, hmm / 25.4), dpi=96, layout="constrained")
            if prepared["kind"] == "group_comparison":
                _draw_group_comparison(ax, prepared, theme)
            elif prepared["kind"] == "scatter":
                _draw_scatter(ax, prepared, theme)
            elif prepared["kind"] == "correlation_heatmap":
                _draw_heatmap(ax, fig, prepared, theme)
            elif prepared["kind"] == "histogram":
                _draw_histogram(ax, prepared, theme)
            elif prepared["kind"] == "line":
                _draw_line(ax, prepared, theme)
            elif prepared["kind"] == "bar":
                _draw_bar(ax, prepared, theme)
            elif prepared["kind"] == "stacked_bar":
                _draw_stacked_bar(ax, prepared, theme)
            else:
                raise RenderError(f"no renderer for kind {prepared['kind']!r}")
            fid = str(prepared["id"])
            for fmt in formats:
                path = out / f"{fid}.{fmt}"
                save_kwargs: dict[str, Any] = {"format": fmt, "facecolor": theme["background"]}
                if fmt == "png":
                    save_kwargs.update({"dpi": theme["dpi"],
                                        "metadata": {"Software": f"SciViz Ledger {th.VERSION}",
                                                     "Title": str(prepared.get("title") or fid)}})
                elif fmt == "svg":
                    save_kwargs.update({"metadata": {"Date": None, "Creator": f"SciViz Ledger {th.VERSION}",
                                                      "Title": str(prepared.get("title") or fid),
                                                      "Description": str(prepared.get("alt_text") or "")}})
                elif fmt == "pdf":
                    save_kwargs.update({"metadata": {"Title": str(prepared.get("title") or fid),
                                                      "Author": "SciViz Ledger",
                                                      "Subject": str(prepared.get("alt_text") or ""),
                                                      "Creator": f"SciViz Ledger {th.VERSION}",
                                                      "Producer": "Matplotlib",
                                                      "CreationDate": None}})
                try:
                    fig.savefig(path, **save_kwargs)
                except Exception as exc:
                    raise RenderError(f"failed to export {fmt.upper()} for {fid}: {type(exc).__name__}: {exc}") from exc
                if not path.exists() or path.stat().st_size < 50:
                    raise RenderError(f"export produced an empty/missing file: {path.name}")
                files.append({"format": fmt, "path": f"figures/{path.name}", "bytes": path.stat().st_size,
                              "sha256": _sha256(path)})
        finally:
            if fig is not None:
                plt.close(fig)
    # Verify PNG pixel geometry from actual emitted metadata where possible.
    png_info: dict[str, Any] = {}
    for rec in files:
        if rec["format"] != "png":
            continue
        try:
            from PIL import Image
            with Image.open(out / f"{prepared['id']}.png") as im:
                png_info = {"width_px": int(im.width), "height_px": int(im.height),
                            "dpi_metadata": [float(x) for x in (im.info.get("dpi") or (0, 0))]}
            expected_w = round(wmm / 25.4 * float(theme["dpi"]))
            if abs(png_info["width_px"] - expected_w) > 2:
                warnings.append(f"PNG width {png_info['width_px']} differs from expected {expected_w}px")
            if min(png_info.get("dpi_metadata") or [0]) < 299:
                warnings.append("PNG DPI metadata is below 300; inspect export backend")
        except Exception as exc:
            warnings.append(f"PNG geometry inspection unavailable: {type(exc).__name__}: {exc}")
    return {
        "backend": f"matplotlib {matplotlib.__version__}",
        "matplotlib_version": str(matplotlib.__version__),
        "files": files,
        "width_mm": wmm, "height_mm": hmm,
        "font_used": font_used,
        "svg_text_as_paths": True if "svg" in formats else None,
        "pdf_fonttype": 42 if "pdf" in formats else None,
        "png_info": png_info, "warnings": warnings,
    }
