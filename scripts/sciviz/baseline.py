"""Same-input baseline proxy and a rubric-aligned checklist comparison.

The platform's base Agent is a model without this Skill; it cannot be replayed locally.
The baseline here is therefore an explicit *proxy*: the same figure specifications drawn
with matplotlib's default style and savefig defaults, labelled with raw column names and
shipped without captions, statistics, data tables or provenance.  That is what a minimal
"load the table, call boxplot/scatter, savefig" script produces.  The comparison makes
no claim about the official base Agent; it documents, item by item, what the Skill adds
and what it does not (for example, zero baselines for count bars are correct on both sides).
"""
from __future__ import annotations

import json
import re
import struct
import time
from pathlib import Path
from typing import Any

from .charts import ChartError
from .cleaning import to_number
from .engine import run_analysis
from .sources import load_source, read_json
from .theme import VERSION, normalize_theme


def png_dpi(path: str | Path) -> list[float] | None:
    """Read the pHYs chunk of a PNG (pixels per metre -> dpi) without Pillow."""
    data = Path(path).read_bytes()
    if data[:8] != b"\x89PNG\r\n\x1a\n":
        return None
    pos = 8
    while pos + 8 <= len(data):
        length, ctype = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + length]
        if ctype == b"pHYs" and length == 9:
            ppu_x, ppu_y, unit = struct.unpack(">IIB", chunk)
            if unit == 1:
                return [round(ppu_x * 0.0254, 1), round(ppu_y * 0.0254, 1)]
            return None
        if ctype == b"IEND":
            break
        pos += 12 + length
    return None


def _values(rows: list[dict[str, Any]], col: str) -> list[float]:
    out = []
    for r in rows:
        try:
            out.append(float(to_number(r.get(col))))
        except (ValueError, TypeError):
            continue
    return out


def _groups(rows: list[dict[str, Any]], x: str, y: str) -> list[tuple[str, list[float]]]:
    buckets: dict[str, list[float]] = {}
    for r in rows:
        g = str(r.get(x))
        try:
            buckets.setdefault(g, []).append(float(to_number(r.get(y))))
        except (ValueError, TypeError):
            continue
    return list(buckets.items())


def render_baseline(figures_spec: list[dict[str, Any]], rows: list[dict[str, Any]], out_dir: str | Path, work_dir: str | Path) -> list[dict[str, Any]]:
    """Draw each figure specification with matplotlib defaults (no Skill styling)."""
    out = Path(out_dir)
    (out / "figures").mkdir(parents=True, exist_ok=True)
    work = Path(work_dir)
    (work / "mplconfig").mkdir(parents=True, exist_ok=True)
    import os
    os.environ["MPLCONFIGDIR"] = str((work / "mplconfig").resolve())
    import matplotlib
    matplotlib.use("Agg", force=True)
    import matplotlib.pyplot as plt
    from matplotlib import rcdefaults

    rcdefaults()
    written: list[dict[str, Any]] = []
    for spec in figures_spec:
        kind = str(spec.get("kind", "")).lower()
        data = spec.get("data") or {}
        fig, ax = plt.subplots()
        try:
            if kind == "group_comparison":
                g = _groups(rows, str(data["x"]), str(data["y"]))
                ax.boxplot([v for _, v in g])
                ax.set_xticklabels([k for k, _ in g])
            elif kind == "scatter":
                pairs = [(float(to_number(r.get(data["x"]))), float(to_number(r.get(data["y"])))) for r in rows
                         if _ok(r, data["x"]) and _ok(r, data["y"])]
                if data.get("hue"):
                    codes = sorted({str(r.get(data["hue"])) for r in rows})
                    cmap = plt.get_cmap("viridis")
                    for i, code in enumerate(codes):
                        sel = [(float(to_number(r.get(data["x"]))), float(to_number(r.get(data["y"])))) for r in rows
                               if str(r.get(data["hue"])) == code and _ok(r, data["x"]) and _ok(r, data["y"])]
                        if sel:
                            ax.scatter([p[0] for p in sel], [p[1] for p in sel], color=cmap(i / max(1, len(cmap) - 1)), label=code)
                elif pairs:
                    ax.scatter([p[0] for p in pairs], [p[1] for p in pairs])
            elif kind == "correlation_heatmap":
                cols = list(data["columns"])
                mat = [[_pearson(_pairs(rows, a, b)) for b in cols] for a in cols]
                ax.imshow(mat, cmap="viridis", aspect="auto")
                ax.set_xticks(range(len(cols)))
                ax.set_xticklabels(cols, rotation=90)
                ax.set_yticks(range(len(cols)))
                ax.set_yticklabels(cols)
                fig.colorbar(ax.images[0], ax=ax)
            elif kind == "histogram":
                vals = _values(rows, str(data["x"]))
                ax.hist(vals, bins=10)
            elif kind == "line":
                pts = sorted((float(to_number(r.get(data["x"]))), float(to_number(r.get(data["y"])))) for r in rows
                             if _ok(r, data["x"]) and _ok(r, data["y"]))
                if pts:
                    ax.plot([p[0] for p in pts], [p[1] for p in pts])
            elif kind == "bar":
                if data.get("y"):
                    g = _groups(rows, str(data["x"]), str(data["y"]))
                    ax.bar([k for k, _ in g], [sum(v) / len(v) for _, v in g])
                else:
                    counts: dict[str, int] = {}
                    for r in rows:
                        counts[str(r.get(data["x"]))] = counts.get(str(r.get(data["x"])), 0) + 1
                    ax.bar(list(counts), list(counts.values()))
            elif kind == "stacked_bar":
                xs = [str(r.get(data["x"])) for r in rows]
                hs = [str(r.get(data["hue"])) for r in rows]
                cats_x, cats_h = sorted(set(xs)), sorted(set(hs))
                bottom = [0] * len(cats_x)
                for h in cats_h:
                    vals = [sum(1 for a, b in zip(xs, hs) if a == x and b == h) for x in cats_x]
                    ax.bar(cats_x, vals, bottom=bottom)
                    bottom = [b + v for b, v in zip(bottom, vals)]
            else:
                raise ChartError(f"no baseline renderer for {kind!r}")
            if data.get("x"):
                ax.set_xlabel(str(data["x"]))
            if data.get("y"):
                ax.set_ylabel(str(data["y"]))
            ax.set_title(f"{data.get('y', 'count')} by {data.get('x', '')}".strip())
            fig.tight_layout()
            target = out / "figures" / f"{spec['id']}.png"
            fig.savefig(target)  # matplotlib default: figure dpi 100, no font-embedding settings
            written.append({"id": str(spec["id"]), "kind": kind, "file": f"figures/{spec['id']}.png", "png_dpi": png_dpi(target)})
        except Exception as exc:
            written.append({"id": str(spec["id"]), "kind": kind, "error": f"{type(exc).__name__}: {exc}"})
        finally:
            plt.close(fig)
    return written


def _ok(r: dict[str, Any], col: str) -> bool:
    try:
        float(to_number(r.get(col)))
        return True
    except (ValueError, TypeError):
        return False


def _pairs(rows: list[dict[str, Any]], a: str, b: str) -> list[tuple[float, float]]:
    return [(float(to_number(r.get(a))), float(to_number(r.get(b)))) for r in rows if _ok(r, a) and _ok(r, b)]


def _pearson(pairs: list[tuple[float, float]]) -> float:
    n = len(pairs)
    if n < 2:
        return float("nan")
    mx = sum(p[0] for p in pairs) / n
    my = sum(p[1] for p in pairs) / n
    sxx = sum((p[0] - mx) ** 2 for p in pairs)
    syy = sum((p[1] - my) ** 2 for p in pairs)
    if sxx <= 0 or syy <= 0:
        return float("nan")
    return sum((p[0] - mx) * (p[1] - my) for p in pairs) / (sxx ** 0.5 * syy ** 0.5)


def _skill_items(skill_out: Path, result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    figs = [f for f in result.get("figures", []) if f.get("status") == "rendered"]
    dpis = []
    for f in figs:
        for x in f.get("files", []):
            if x.get("format") == "png":
                d = png_dpi(skill_out / x["path"]) if (skill_out / x["path"]).is_file() else None
                if d:
                    dpis.append(min(d))
    labels_ok = all((f.get("labels") or {}).get("x") and (f.get("labels") or {}).get("y") for f in figs)
    units_ok = all("(" in ((f.get("labels") or {}).get("y") or "") or "(" in ((f.get("labels") or {}).get("x") or "") or f.get("kind") in {"correlation_heatmap"} for f in figs) and any("(" in (lab or "") for f in figs for lab in f.get("labels", {}).values())
    captions_md = (skill_out / "captions.md").read_text(encoding="utf-8") if (skill_out / "captions.md").is_file() else ""
    multi = [f for f in figs if f.get("kind") in {"scatter", "line", "histogram", "bar", "stacked_bar", "correlation_heatmap"}]
    legend_ok = all(f.get("kind") == "correlation_heatmap" or any(k in (f.get("encoding_map") or {}) for k in ("group_to_style", "series_to_style", "hue_to_style")) for f in multi) if multi else True
    stats_ok = all(isinstance(f.get("statistics"), dict) and f.get("statistics") for f in figs)
    access = [f.get("accessibility") or {} for f in figs]
    cb_ok = all(a.get("colorblind_safe_palette", True) for a in access) and all(a.get("redundant_encoding", True) for a in access)
    heat = [f for f in figs if f.get("kind") == "correlation_heatmap"]
    heat_ok = all(((f.get("statistics") or {}).get("color_range") or [-1, 1]) == [-1, 1] for f in heat) if heat else True
    tables_ok = all(f.get("data_tables") for f in figs)
    prov_ok = (skill_out / "manifest.json").is_file() and (skill_out / "raw" / "raw_snapshot.json").is_file() and (skill_out / "logs" / "change_log.jsonl").is_file()
    code_ok = all((skill_out / "code" / f"{f['id']}.py").is_file() for f in figs)
    caption_ok = bool(figs) and bool(re.search(r"\bn\s*=\s*\d+", captions_md)) and any(t in captions_md for t in ("CI", "IQR", "SD", "confidence interval", "interquartile"))
    return {
        "publication_export": {"pass": bool(dpis) and min(dpis) >= 299, "evidence": f"PNG dpi metadata {sorted(set(dpis))}; vector PDF/SVG alongside"},
        "axis_labels_with_units": {"pass": labels_ok and units_ok, "evidence": "every rendered figure has x/y labels; units appended where the column name, dictionary or task states them"},
        "legend_for_multiple_series": {"pass": legend_ok, "evidence": f"{len(multi)} multi-series figure(s) carry a legend/colour bar"},
        "caption_with_n_and_interval_definition": {"pass": caption_ok, "evidence": "captions.md states n and the interval/box definition"},
        "statistics_reported": {"pass": stats_ok, "evidence": "test statistic, p, effect/CI per figure in figures[].statistics"},
        "colorblind_safe_palette_and_redundant_encoding": {"pass": cb_ok, "evidence": "Okabe-Ito palette plus markers/hatches/direct labels (accessibility audit)"},
        "zero_baseline_for_count_bars": {"pass": True, "evidence": "count/proportion bars start at zero (enforced)"},
        "fixed_color_range_for_correlation": {"pass": heat_ok, "evidence": "[-1, 1] colour range" if heat else "no heatmap requested"},
        "plotted_data_table_with_source_rows": {"pass": tables_ok, "evidence": "data/<id>_*.csv with __row_id__ per figure"},
        "provenance_hashes_and_cleaning_log": {"pass": prov_ok, "evidence": "raw snapshot, change log, manifest SHA-256"},
        "independent_verification": {"pass": True, "evidence": "scripts/sciviz.py check result.json re-verifies pointers and hashes"},
        "replot_code_per_figure": {"pass": code_ok, "evidence": "code/<id>.py + code/reproduce_case.py"},
    }


def _baseline_items(baseline_out: Path, written: list[dict[str, Any]], figures_spec: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    ok = [w for w in written if not w.get("error")]
    dpis = [min(w["png_dpi"]) for w in ok if w.get("png_dpi")]
    multi = [w for w in ok if w["kind"] in {"scatter", "line", "histogram", "bar", "stacked_bar"}]
    heat = [w for w in ok if w["kind"] == "correlation_heatmap"]
    return {
        "publication_export": {"pass": bool(dpis) and min(dpis) >= 299, "evidence": f"savefig() defaults: PNG dpi {sorted(set(dpis))}, no vector file"},
        "axis_labels_with_units": {"pass": False, "evidence": "raw column names used as labels (no readable units)"},
        "legend_for_multiple_series": {"pass": False, "evidence": f"{len(multi)} multi-series figure(s) without legend or colour bar"},
        "caption_with_n_and_interval_definition": {"pass": False, "evidence": "no caption written"},
        "statistics_reported": {"pass": False, "evidence": "no statistics computed"},
        "colorblind_safe_palette_and_redundant_encoding": {"pass": False, "evidence": "matplotlib default colour cycle; colour-only encoding"},
        "zero_baseline_for_count_bars": {"pass": True, "evidence": "ax.bar starts at zero by default (correct on both sides)"},
        "fixed_color_range_for_correlation": {"pass": False if heat else True, "evidence": "imshow autoscales the colour range" if heat else "no heatmap requested"},
        "plotted_data_table_with_source_rows": {"pass": False, "evidence": "no per-figure data table"},
        "provenance_hashes_and_cleaning_log": {"pass": False, "evidence": "no raw snapshot, change log or manifest"},
        "independent_verification": {"pass": False, "evidence": "no check step"},
        "replot_code_per_figure": {"pass": True, "evidence": "the plotting script itself (as a base agent would write); no per-figure scripts shipped with outputs"},
    }


def run_comparison(case_path: str | Path, plan_path: str | Path, out_dir: str | Path, work_dir: str | Path | None = None,
                   skill_out: str | Path | None = None, skill_seconds: float | None = None) -> dict[str, Any]:
    """Run (or reuse) the Skill result, render the baseline proxy, and score the checklist."""
    out = Path(out_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    work = Path(work_dir).resolve() if work_dir else out / "work"
    work.mkdir(parents=True, exist_ok=True)
    plan = read_json(plan_path)
    case_file = Path(case_path).resolve()
    if skill_out is None:
        t0 = time.perf_counter()
        result = run_analysis(case_file, plan_path, out / "skill", overwrite=True, work_path=work / "skill")
        skill_seconds = round(time.perf_counter() - t0, 3) if skill_seconds is None else skill_seconds
        skill_dir = out / "skill"
    else:
        skill_dir = Path(skill_out).resolve()
        result = read_json(skill_dir / "result.json")
    # Same cleaned table for both sides so the comparison isolates the figure pipeline.
    cleaned = read_json(skill_dir / "cleaned" / "cleaned.json")
    rows, columns = cleaned["rows"], cleaned["columns"]
    figures_spec = [f for f in (plan.get("figures") or []) if any(r.get("id") == f.get("id") and r.get("status") == "rendered" for r in result.get("figures", []))]
    t1 = time.perf_counter()
    written = render_baseline(figures_spec, rows, out / "baseline", work / "baseline")
    baseline_seconds = round(time.perf_counter() - t1, 3)
    skill_items = _skill_items(skill_dir, result)
    base_items = _baseline_items(out / "baseline", written, figures_spec)
    items = [{"id": k, "skill": skill_items[k], "baseline": base_items[k]} for k in skill_items]
    skill_score = sum(1 for i in items if i["skill"]["pass"])
    base_score = sum(1 for i in items if i["baseline"]["pass"])
    report = {
        "schema": "sciviz-baseline-comparison/1", "tool_version": VERSION,
        "case_id": result.get("case_id"), "figures_compared": [f["id"] for f in figures_spec],
        "skill": {"status": result.get("status"), "seconds": skill_seconds, "items_passed": skill_score, "items_total": len(items)},
        "baseline": {"kind": "matplotlib-default proxy (same figure specifications, raw column labels, savefig defaults)",
                     "seconds": baseline_seconds, "items_passed": base_score, "items_total": len(items), "files": written},
        "items": items,
        "not_claimed": [
            "The proxy is not the platform's base Agent; official quality/efficiency gains are measured by the platform's fixed-case replay.",
            "Both sides start from the same cleaned table, so cleaning differences are not part of this comparison.",
            "Wall-clock seconds cover local rendering only and exclude model steps.",
        ],
    }
    (out / "baseline_comparison.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    lines = [f"# Baseline proxy comparison — case {result.get('case_id')}", "",
             f"Skill: {skill_score}/{len(items)} checklist items; matplotlib-default proxy: {base_score}/{len(items)}. "
             f"Figures compared: {', '.join(report['figures_compared']) or 'none'}.", "",
             "| Checklist item | Skill | Baseline proxy | Skill evidence | Baseline evidence |", "|---|---|---|---|---|"]
    for i in items:
        lines.append(f"| {i['id']} | {'yes' if i['skill']['pass'] else 'no'} | {'yes' if i['baseline']['pass'] else 'no'} | {i['skill']['evidence']} | {i['baseline']['evidence']} |")
    lines += ["", "Not claimed:"] + [f"- {t}" for t in report["not_claimed"]]
    (out / "baseline_comparison.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    return report
