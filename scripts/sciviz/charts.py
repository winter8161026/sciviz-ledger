"""Prepare auditable statistical results and plot-ready data for each figure.

This module computes numbers once and derives both annotations and plot tables
from those same objects. The renderer never invents values or computes a
separate statistic for display.
"""
from __future__ import annotations

import bisect
import calendar
import math
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any, Iterable

from . import numeric as nm
from . import procedures as pr
from .cleaning import CleaningError, to_number
from .formatting import fmt_num, fmt_p, fmt_p_exact, fmt_p_phrase, safe_label


class ChartError(ValueError):
    pass


SUPPORTED_KINDS = {
    "group_comparison", "scatter", "correlation_heatmap", "histogram",
    "line", "bar", "stacked_bar",
}


def _need_column(col: Any, columns: list[str], role: str) -> str:
    if not isinstance(col, str) or not col:
        raise ChartError(f"{role} must name a column")
    if col not in columns:
        raise ChartError(f"{role} column {col!r} not found; available columns: {columns}")
    return col


def _label(spec: dict[str, Any], role: str, default: str) -> tuple[str, bool]:
    labels = spec.get("labels") or {}
    v = labels.get(role)
    if v is None or not str(v).strip():
        return default, False
    return str(v), True


def _group_label(v: Any) -> str:
    return safe_label(v)


def _ordered_levels(values: Iterable[Any], requested: Any = None) -> tuple[list[str], list[str]]:
    warnings: list[str] = []
    seen: list[str] = []
    for v in values:
        if v is None:
            continue
        k = _group_label(v)
        if k not in seen:
            seen.append(k)
    if requested is None:
        # Numeric-looking labels sort numerically; everything else sorts lexically.
        def sort_key(s: str) -> tuple[int, float, str]:
            try:
                return (0, float(s), s)
            except Exception:
                return (1, 0.0, s)
        return sorted(seen, key=sort_key), warnings
    levels: list[str] = []
    for v in requested:
        k = _group_label(v)
        if k not in levels:
            levels.append(k)
        if k not in seen:
            warnings.append(f"requested level {k!r} has no observations and is omitted")
    for k in seen:
        if k not in levels:
            levels.append(k)
            warnings.append(f"observed level {k!r} was not in requested order; appended")
    return levels, warnings


def _numeric_obs(rows: list[dict[str, Any]], col: str) -> tuple[list[tuple[int, float]], dict[str, Any]]:
    ok: list[tuple[int, float]] = []
    missing = 0
    invalid: list[dict[str, Any]] = []
    for r in rows:
        v = r.get(col)
        if v is None:
            missing += 1
            continue
        try:
            val = to_number(v)
        except (ValueError, TypeError) as exc:
            invalid.append({"row_id": int(r["__row_id__"]), "value": v, "reason": str(exc)})
            continue
        ok.append((int(r["__row_id__"]), val))
    return ok, {"n_numeric": len(ok), "n_missing": missing, "invalid_numeric": invalid}


def _finite_or_none(x: Any) -> Any:
    if isinstance(x, float) and not math.isfinite(x):
        return None
    return x


def _fmt_effect(test_name: str, test: dict[str, Any]) -> tuple[str | None, Any]:
    if test_name in {"student_t", "welch_t"}:
        ef = test.get("effect_size") or {}
        return "Hedges g", ef.get("hedges_g")
    if test_name == "mann_whitney":
        return "rank-biserial r", test.get("rank_biserial")
    if test_name == "anova":
        return "eta squared", test.get("eta_squared")
    if test_name == "welch_anova":
        return "eta squared (effect)", test.get("eta_squared_effect")
    if test_name == "kruskal":
        return "epsilon squared", test.get("epsilon_squared")
    return None, None


def _annotate_test(test_name: str, test: dict[str, Any]) -> str:
    p = fmt_p_phrase(test.get("p_value"))
    effect_name, effect = _fmt_effect(test_name, test)
    suffix = f"; {effect_name} = {fmt_num(effect)}" if effect_name and effect is not None else ""
    if test_name in {"student_t", "welch_t"}:
        prefix = "Student" if test_name == "student_t" else "Welch"
        return f"{prefix} t({fmt_num(test.get('df'))}) = {fmt_num(test.get('t'))}, {p}{suffix}"
    if test_name == "mann_whitney":
        return f"Mann-Whitney U = {fmt_num(test.get('U'))}, {p}{suffix}"
    if test_name == "anova":
        return f"One-way ANOVA F({fmt_num(test.get('df1'))}, {fmt_num(test.get('df2'))}) = {fmt_num(test.get('F'))}, {p}{suffix}"
    if test_name == "welch_anova":
        return f"Welch ANOVA F({fmt_num(test.get('df1'))}, {fmt_num(test.get('df2'))}) = {fmt_num(test.get('F'))}, {p}{suffix}"
    if test_name == "kruskal":
        return f"Kruskal-Wallis H({fmt_num(test.get('df'))}) = {fmt_num(test.get('H'))}, {p}{suffix}"
    return f"{p}{suffix}"


def _prepare_group_comparison(spec: dict[str, Any], rows: list[dict[str, Any]], columns: list[str]) -> dict[str, Any]:
    data = spec.get("data") or {}
    aes = spec.get("aesthetics") or {}
    stats_cfg = spec.get("statistics") or {}
    xcol = _need_column(data.get("x"), columns, "group_comparison.data.x")
    ycol = _need_column(data.get("y"), columns, "group_comparison.data.y")
    mark = str(aes.get("mark", "box_strip")).lower()
    if mark not in {"box_strip", "box", "bar_mean_ci"}:
        raise ChartError("group_comparison.aesthetics.mark must be box_strip, box or bar_mean_ci")
    groups_raw: dict[str, list[tuple[int, float]]] = defaultdict(list)
    missing_group = missing_y = invalid_group = invalid_y = 0
    invalid_examples: list[dict[str, Any]] = []
    for r in rows:
        gv = r.get(xcol)
        if gv is None:
            missing_group += 1
            continue
        g = _group_label(gv)
        yv = r.get(ycol)
        if yv is None:
            missing_y += 1
            continue
        try:
            y = to_number(yv)
        except (ValueError, TypeError):
            invalid_y += 1
            if len(invalid_examples) < 12:
                invalid_examples.append({"row_id": int(r["__row_id__"]), "value": yv})
            continue
        groups_raw[g].append((int(r["__row_id__"]), y))
    levels, warnings = _ordered_levels([r.get(xcol) for r in rows], data.get("order"))
    levels = [g for g in levels if groups_raw.get(g)]
    if not levels:
        raise ChartError(f"no numeric observations of {ycol!r} in any {xcol!r} group")
    warnings += (
        [f"{missing_group} row(s) with missing {xcol} excluded"] if missing_group else []
    ) + (
        [f"{missing_y} row(s) with missing {ycol} excluded from this figure"] if missing_y else []
    ) + (
        [f"{invalid_y} non-numeric value(s) in {ycol} were not coerced and were excluded: {invalid_examples}"] if invalid_y else []
    )
    alpha = float(stats_cfg.get("alpha", 0.05))
    confidence = float(stats_cfg.get("confidence", 0.95))
    groups: list[dict[str, Any]] = []
    summary_rows: list[dict[str, Any]] = []
    plot_rows: list[dict[str, Any]] = []
    for g in levels:
        obs = groups_raw[g]
        vals = [v for _, v in obs]
        desc = nm.numeric_descriptives(vals, confidence=confidence)
        groups.append({"label": g, "values": vals, "row_ids": [rid for rid, _ in obs],
                       "descriptives": desc})
        summary = {"group": g, "n": desc.get("n"), "mean": desc.get("mean"), "sd": desc.get("sd"),
                   "median": desc.get("median"), "q1": desc.get("q1"), "q3": desc.get("q3"),
                   "min": desc.get("min"), "max": desc.get("max")}
        ci_key = f"mean_ci_{int(round(confidence * 100))}"
        summary["mean_ci_low"] = (desc.get(ci_key) or [None, None])[0] if desc.get(ci_key) else None
        summary["mean_ci_high"] = (desc.get(ci_key) or [None, None])[1] if desc.get(ci_key) else None
        summary_rows.append(summary)
        plot_rows.extend({"__row_id__": rid, xcol: g, ycol: v} for rid, v in obs)

    primary: dict[str, Any] = {}
    assumptions: dict[str, Any] = {"alpha": alpha}
    pairwise: list[dict[str, Any]] | None = None
    test_requested = str(stats_cfg.get("test", "auto")).lower()
    if len(groups) >= 2 and test_requested not in {"none", "off", "false"}:
        normals = []
        for g in groups:
            nt = nm.normality_test(g["values"], alpha)
            normals.append(nt)
        try:
            lev = nm.levene_test([g["values"] for g in groups], alpha)
        except Exception as exc:
            lev = {"error": f"{type(exc).__name__}: {exc}"}
        assumptions["normality_by_group"] = {g["label"]: nt for g, nt in zip(groups, normals)}
        assumptions["variance_homogeneity_brown_forsythe"] = lev
        all_normal = all(nt.get("normal_at_alpha") is True for nt in normals)
        any_non_normal = any(nt.get("normal_at_alpha") is False for nt in normals)
        equal_var = lev.get("equal_variance_at_alpha") is True
        unequal_var = lev.get("equal_variance_at_alpha") is False
        if test_requested == "auto":
            if len(groups) == 2:
                if all_normal and equal_var:
                    selected = "student_t"
                    reason = "both groups pass the normality screen and Brown-Forsythe does not reject equal variance"
                elif all_normal and unequal_var:
                    selected = "welch_t"
                    reason = "both groups pass the normality screen; Brown-Forsythe rejects equal variance"
                else:
                    selected = "mann_whitney"
                    reason = "auto policy routes to rank-based Mann-Whitney when at least one group fails normality or normality cannot be established"
            else:
                if all_normal and equal_var:
                    selected = "anova"
                    reason = "all groups pass normality and Brown-Forsythe does not reject equal variance"
                elif all_normal and unequal_var:
                    selected = "welch_anova"
                    reason = "all groups pass normality; Brown-Forsythe rejects equal variance"
                else:
                    selected = "kruskal"
                    reason = "auto policy routes to Kruskal-Wallis when at least one group fails normality or normality cannot be established"
            assumptions["selection_rule"] = reason
        else:
            selected = test_requested
        allowed = {"student_t", "welch_t", "mann_whitney"} if len(groups) == 2 else {"anova", "welch_anova", "kruskal"}
        if selected not in allowed:
            raise ChartError(f"statistics.test={selected!r} is not valid for {len(groups)} groups; choose auto or one of {sorted(allowed)}")
        if selected == "student_t":
            test = pr.student_t_two_sample(groups[0]["values"], groups[1]["values"], confidence=confidence, alpha=alpha)
        elif selected == "welch_t":
            test = pr.welch_t_two_sample(groups[0]["values"], groups[1]["values"], confidence=confidence, alpha=alpha)
        elif selected == "mann_whitney":
            test = nm.mann_whitney_test(groups[0]["values"], groups[1]["values"], alpha=alpha)
        elif selected == "anova":
            test = nm.one_way_anova([g["values"] for g in groups], alpha=alpha)
        elif selected == "welch_anova":
            test = nm.welch_anova([g["values"] for g in groups], alpha=alpha)
        else:
            test = nm.kruskal_wallis([g["values"] for g in groups], alpha=alpha)
        primary = {"test": selected, "result": test, "annotation": _annotate_test(selected, test)}
        # Optional pairwise follow-up, always Holm-adjusted.
        posthoc = stats_cfg.get("posthoc")
        if len(groups) > 2 and posthoc not in (None, False, "none"):
            pair_rows: list[dict[str, Any]] = []
            for i in range(len(groups)):
                for j in range(i + 1, len(groups)):
                    a, b = groups[i], groups[j]
                    if selected in {"anova", "welch_anova"}:
                        one = pr.welch_t_two_sample(a["values"], b["values"], confidence=confidence, alpha=alpha)
                        tname = "welch_t"
                    else:
                        one = nm.mann_whitney_test(a["values"], b["values"], alpha=alpha)
                        tname = "mann_whitney"
                    pair_rows.append({"group_1": a["label"], "group_2": b["label"], "test": tname,
                                      "p_value_raw": one.get("p_value"), "annotation": _annotate_test(tname, one),
                                      "result": one})
            adj = pr.adjust_family([x["p_value_raw"] for x in pair_rows])
            for x, h, b in zip(pair_rows, adj["holm"], adj["bh"]):
                x["p_value_holm"] = h
                x["p_value_bh"] = b
            pairwise = pair_rows
            assumptions["pairwise_adjustment"] = "Holm step-down across all group pairs"
    elif len(groups) >= 2:
        warnings.append("statistics.test is 'none': only descriptive summaries are reported; no p-value was invented")
    else:
        warnings.append("only one group: no group-comparison test is defined")
        if test_requested not in {"auto", "none"}:
            warnings.append(f"requested test {test_requested!r} ignored because only one group is present")
    error_bar_def = None
    if mark == "bar_mean_ci":
        error_bar_def = f"{int(round(confidence * 100))}% t confidence interval of the arithmetic mean"
        for srow in summary_rows:
            if srow["mean_ci_low"] is None:
                warnings.append(f"group {srow['group']!r} has n<2 or zero variance: mean CI unavailable")

    title = str(spec.get("title") or f"{ycol} by {xcol}")
    x_label, x_explicit = _label(spec, "x", xcol)
    y_label, y_explicit = _label(spec, "y", ycol)
    if not x_explicit:
        warnings.append("x-axis label inherited from column name; add labels.x with descriptive wording and units if available")
    if not y_explicit:
        warnings.append("y-axis label inherited from column name; add labels.y with descriptive wording and units if available")
    annotation = primary.get("annotation", "")
    pairwise_text = ""
    if pairwise:
        def _stars(p: float | None) -> str:
            if p is None:
                return "n/a"
            return "***" if p < 0.001 else "**" if p < 0.01 else "*" if p < 0.05 else "ns"
        pairwise_text = "; ".join(f"{x['group_1']} vs {x['group_2']} {_stars(x.get('p_value_holm'))}" for x in pairwise)
        annotation += "\nBrackets: Holm-adjusted pairwise p"
    if mark == "box_strip":
        mark_desc = "Boxes show the median (centre line) and interquartile range (box); whiskers extend to the most extreme observations within 1.5 times the IQR. Jittered points are individual observations."
    elif mark == "box":
        mark_desc = "Boxes show the median (centre line) and interquartile range (box); whiskers extend to the most extreme observations within 1.5 times the IQR. Individual points are not drawn."
    else:
        mark_desc = f"Bars show the arithmetic mean and error bars show the {error_bar_def}."
    caption_auto = (
        f"{title}. {mark_desc} Group counts: " + ", ".join(f"{g['label']} n={g['descriptives'].get('n')}" for g in groups) + "."
    )
    if primary:
        caption_auto += f" Two-sided {primary['annotation']}; alpha={alpha:g}."
    if pairwise:
        caption_auto += (f" Follow-up pairwise tests used Holm adjustment across all pairs; brackets mark the adjusted p values "
                         f"(* < 0.05, ** < 0.01, *** < 0.001, ns = not significant): {pairwise_text}.")
    caption_auto += " Declared outliers were retained; missing values were excluded only for this figure."
    return {
        "id": str(spec["id"]), "kind": "group_comparison", "title": title,
        "labels": {"x": x_label, "y": y_label}, "groups": groups, "summary_rows": summary_rows,
        "stats": {"alpha": alpha, "confidence": confidence, "primary": primary, "assumptions": assumptions, "pairwise": pairwise,
                  "effect_bar": error_bar_def},
        "annotation": annotation.strip(), "annotation_position": "upper_left",
        "warning_list": warnings, "plot_rows": plot_rows, "mark": mark, "n_series": len(groups),
        "caption_auto": caption_auto,
        "auto_alt": f"Grouped {mark.replace('_', ' ')} chart of {y_label} across {x_label} with {len(groups)} groups.",
    }


def _safe_rank_correlation(xs: list[float], ys: list[float], confidence: float, bootstrap_B: int) -> dict[str, Any]:
    return pr.correlation(xs, ys, method="spearman", confidence=confidence,
                          bootstrap_B=max(0, int(bootstrap_B)))


def _prepare_scatter(spec: dict[str, Any], rows: list[dict[str, Any]], columns: list[str]) -> dict[str, Any]:
    data = spec.get("data") or {}
    stats_cfg = spec.get("statistics") or {}
    xcol = _need_column(data.get("x"), columns, "scatter.data.x")
    ycol = _need_column(data.get("y"), columns, "scatter.data.y")
    hue = data.get("hue")
    if hue is not None:
        hue = _need_column(hue, columns, "scatter.data.hue")
    alpha = float(stats_cfg.get("alpha", 0.05))
    confidence = float(stats_cfg.get("confidence", 0.95))
    warnings: list[str] = []
    records: list[dict[str, Any]] = []
    missing_x = missing_y = missing_hue = invalid_x = invalid_y = 0
    invalid_examples: list[dict[str, Any]] = []
    for r in rows:
        xv, yv, hv = r.get(xcol), r.get(ycol), (r.get(hue) if hue else "__all__")
        if xv is None:
            missing_x += 1
            continue
        try:
            x = to_number(xv)
        except (ValueError, TypeError):
            invalid_x += 1
            if len(invalid_examples) < 10:
                invalid_examples.append({"row_id": int(r["__row_id__"]), "column": xcol, "value": xv})
            continue
        if yv is None:
            missing_y += 1
            continue
        try:
            y = to_number(yv)
        except (ValueError, TypeError):
            invalid_y += 1
            if len(invalid_examples) < 10:
                invalid_examples.append({"row_id": int(r["__row_id__"]), "column": ycol, "value": yv})
            continue
        if hue and hv is None:
            missing_hue += 1
            continue
        records.append({"__row_id__": int(r["__row_id__"]), "x": x, "y": y,
                        "group": _group_label(hv) if hue else "All observations"})
    if len(records) < 3:
        raise ChartError(f"scatter needs at least 3 complete numeric pairs; got {len(records)}")
    for label, n in [("x", missing_x), ("y", missing_y), ("hue", missing_hue)]:
        if n:
            warnings.append(f"{n} row(s) with missing {label} excluded from this figure")
    if invalid_x or invalid_y:
        warnings.append(f"{invalid_x + invalid_y} non-numeric value(s) were not coerced and were excluded: {invalid_examples}")
    requested = data.get("hue_order") if hue else None
    levels, level_warnings = _ordered_levels([r["group"] for r in records], requested)
    warnings.extend(level_warnings)
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in records:
        grouped[r["group"]].append(r)
    levels = [g for g in levels if grouped[g]]
    if hue is None:
        levels = ["All observations"]
    xs_all = [r["x"] for r in records]
    ys_all = [r["y"] for r in records]
    n_all = len(records)
    bootstrap_B = int(stats_cfg.get("bootstrap_B", 199))
    method_requested = str(stats_cfg.get("correlation", "auto")).lower()
    if method_requested not in {"auto", "pearson", "spearman"}:
        raise ChartError("scatter.statistics.correlation must be auto, pearson or spearman")

    def corr_bundle(xs: list[float], ys: list[float], include_both: bool = True) -> dict[str, Any]:
        out: dict[str, Any] = {}
        pear = pr.correlation(xs, ys, method="pearson", confidence=confidence, alpha=alpha)
        if include_both:
            spear = _safe_rank_correlation(xs, ys, confidence, bootstrap_B)
            out["pearson"] = pear
            out["spearman"] = spear
            out["primary_method"] = "pearson" if method_requested in {"auto", "pearson"} else "spearman"
            out["primary"] = pear if out["primary_method"] == "pearson" else spear
        else:
            out["pearson"] = pear
            out["primary_method"] = "pearson"
            out["primary"] = pear
        return out

    overall_corr = corr_bundle(xs_all, ys_all)
    by_group: list[dict[str, Any]] = []
    if hue is not None and stats_cfg.get("by_group", True):
        for g in levels:
            recs = grouped[g]
            if len(recs) >= 3:
                c = corr_bundle([r["x"] for r in recs], [r["y"] for r in recs], include_both=(len(levels) <= 4))
                by_group.append({"group": g, "n": len(recs), "correlation": c})
    else:
        by_group = [{"group": "All observations", "n": n_all, "correlation": overall_corr}]

    reg_requested = stats_cfg.get("regression", True)
    use_per_group = hue is not None and bool(stats_cfg.get("by_group", True))
    fits: list[dict[str, Any]] = []
    fit_targets: list[tuple[str, list[dict[str, Any]]]] = [(g, grouped[g]) for g in levels] if use_per_group else [("All observations", records)]
    if reg_requested:
        for g, recs in fit_targets:
            if len(recs) < 3:
                warnings.append(f"regression skipped for {g!r}: n<3")
                continue
            reg = pr.linear_regression([r["y"] for r in recs], {xcol: [r["x"] for r in recs]},
                                       confidence=confidence, alpha=alpha)
            if not reg.get("testable"):
                warnings.append(f"regression not testable for {g!r}: {reg.get('note')}")
                continue
            coefs = reg.get("coefficients") or []
            if len(coefs) < 2:
                continue
            b0, b1 = coefs[0]["coefficient"], coefs[1]["coefficient"]
            xmin, xmax = min(r["x"] for r in recs), max(r["x"] for r in recs)
            fits.append({
                "group": g, "n": len(recs), "intercept": b0, "slope": b1,
                "slope_ci": coefs[1].get("ci"), "r_squared": reg.get("r_squared"),
                "adjusted_r_squared": reg.get("adjusted_r_squared"), "p_value_slope": coefs[1].get("p_value"),
                "f_p_value": reg.get("f_p_value"), "rmse": reg.get("rmse"),
                "x_min": xmin, "x_max": xmax, "y_at_x_min": b0 + b1 * xmin, "y_at_x_max": b0 + b1 * xmax,
                "result": reg,
            })
    # Compact annotation from the same stats objects used in result.json.
    ann_lines: list[str] = []
    if hue is None or not stats_cfg.get("by_group", True):
        prim = overall_corr["primary"]
        method_name = "Pearson r" if overall_corr["primary_method"] == "pearson" else "Spearman rho"
        ann_lines.append(f"{method_name} = {fmt_num(prim.get('statistic'))}, {fmt_p_phrase(prim.get('p_value'))}, n = {n_all}")
        if fits:
            f0 = fits[0]
            ann_lines.append(f"OLS R² = {fmt_num(f0.get('r_squared'))}; slope = {fmt_num(f0.get('slope'))}")
    else:
        for bg in by_group[:4]:
            prim = bg["correlation"]["primary"]
            nmeth = "r" if bg["correlation"]["primary_method"] == "pearson" else "rho"
            ann_lines.append(f"{bg['group']}: {nmeth} = {fmt_num(prim.get('statistic'))}, {fmt_p_phrase(prim.get('p_value'))}, n = {bg['n']}")
        if len(by_group) > 4:
            ann_lines.append("Group-level statistics for all groups are in result.json.")
    if hue is not None and stats_cfg.get("by_group", True):
        pooled = overall_corr["primary"]
        pooled_nm = "Pearson r" if overall_corr["primary_method"] == "pearson" else "Spearman rho"
        ann_lines.append(f"Pooled {pooled_nm} = {fmt_num(pooled.get('statistic'))} (descriptive)")
    title = str(spec.get("title") or f"{ycol} versus {xcol}")
    x_label, x_explicit = _label(spec, "x", xcol)
    y_label, y_explicit = _label(spec, "y", ycol)
    if not x_explicit:
        warnings.append("x-axis label inherited from column name; add labels.x with descriptive wording and units if available")
    if not y_explicit:
        warnings.append("y-axis label inherited from column name; add labels.y with descriptive wording and units if available")
    if hue:
        hue_label, hue_explicit = _label(spec, "hue", hue)
        if not hue_explicit:
            warnings.append("legend label inherited from hue column name")
        title_hue = f"; points are coloured and shaped by {hue_label}"
    else:
        hue_label = None
        title_hue = ""
    caption_auto = (
        f"{title}. Each point is one source row ({n_all} complete pairs){title_hue}. "
        + ("Lines are ordinary least-squares fits over the observed x range only; they do not imply causation. "
           if fits else "")
    )
    if hue is None or not stats_cfg.get("by_group", True):
        cP = overall_corr["primary"]
        caption_auto += (
            f"{'Pearson r' if overall_corr['primary_method'] == 'pearson' else 'Spearman rho'} = "
            f"{fmt_num(cP.get('statistic'))}, {fmt_p_phrase(cP.get('p_value'))}, n = {n_all}."
        )
    else:
        caption_auto += f"Group-specific correlations and fits use {len(by_group)} group(s); pooled correlation is descriptive only."
    caption_auto += " Missing pairs and non-numeric values were excluded only for this figure and counted in result.json."
    return {
        "id": str(spec["id"]), "kind": "scatter", "title": title,
        "labels": {"x": x_label, "y": y_label, "hue": hue_label},
        "hue_column": hue, "levels": levels, "series_rows": {g: grouped[g] for g in levels},
        "stats": {"n_total_table_rows": len(rows), "n_complete_pairs": n_all,
                  "excluded": {"missing_x": missing_x, "missing_y": missing_y, "missing_hue": missing_hue,
                               "invalid_x": invalid_x, "invalid_y": invalid_y, "invalid_examples": invalid_examples},
                  "overall_correlation": overall_corr, "by_group_correlation": by_group,
                  "regression_fits": fits, "alpha": alpha, "confidence": confidence},
        "annotation": "\n".join(ann_lines), "annotation_position": "upper_left",
        "warning_list": warnings, "plot_rows": records, "n_series": len(levels),
        "caption_auto": caption_auto,
        "auto_alt": f"Scatter plot of {y_label} against {x_label} with {n_all} points" + (" and least-squares lines." if fits else "."),
    }


def _prepare_correlation_heatmap(spec: dict[str, Any], rows: list[dict[str, Any]], columns: list[str]) -> dict[str, Any]:
    data = spec.get("data") or {}
    stats_cfg = spec.get("statistics") or {}
    cols_in = data.get("columns") or data.get("variables")
    if not isinstance(cols_in, list) or not cols_in:
        raise ChartError("correlation_heatmap.data.columns must be a nonempty list of numeric columns")
    cols = [_need_column(c, columns, "correlation_heatmap.data.columns item") for c in cols_in]
    if len(set(cols)) < 2:
        raise ChartError("correlation_heatmap needs at least two distinct numeric variables")
    method = str(stats_cfg.get("method", data.get("method", "pearson"))).lower()
    if method not in {"pearson", "spearman"}:
        raise ChartError("correlation_heatmap method must be pearson or spearman")
    alpha = float(stats_cfg.get("alpha", 0.05))
    confidence = float(stats_cfg.get("confidence", 0.95))
    triangle = str((spec.get("aesthetics") or {}).get("triangle", "lower")).lower()
    if triangle not in {"lower", "full"}:
        raise ChartError("correlation_heatmap.aesthetics.triangle must be lower or full")
    # Parse each column once; pair-specific complete cases are then formed by row id.
    numeric_by_col: dict[str, dict[int, float]] = {}
    parse_audit: dict[str, dict[str, Any]] = {}
    for c in cols:
        ok, audit = _numeric_obs(rows, c)
        numeric_by_col[c] = {rid: v for rid, v in ok}
        parse_audit[c] = {"n_numeric": audit["n_numeric"], "n_missing": audit["n_missing"],
                          "n_invalid_numeric": len(audit["invalid_numeric"]),
                          "invalid_examples": audit["invalid_numeric"][:5]}
    k = len(cols)
    rmat: list[list[float | None]] = [[None] * k for _ in range(k)]
    pmat: list[list[float | None]] = [[None] * k for _ in range(k)]
    qmat: list[list[float | None]] = [[None] * k for _ in range(k)]
    holmmat: list[list[float | None]] = [[None] * k for _ in range(k)]
    nmat: list[list[int]] = [[0] * k for _ in range(k)]
    pair_rows: list[dict[str, Any]] = []
    for i in range(k):
        rmat[i][i] = 1.0
        pmat[i][i] = 0.0
        qmat[i][i] = 0.0
        holmmat[i][i] = 0.0
        nmat[i][i] = len(numeric_by_col[cols[i]])
    for i in range(k):
        for j in range(i + 1, k):
            common = sorted(set(numeric_by_col[cols[i]]) & set(numeric_by_col[cols[j]]))
            xs = [numeric_by_col[cols[i]][rid] for rid in common]
            ys = [numeric_by_col[cols[j]][rid] for rid in common]
            n = len(common)
            nmat[i][j] = nmat[j][i] = n
            if n >= 3 and nm.sd(xs) > 0 and nm.sd(ys) > 0:
                res = pr.correlation(xs, ys, method=method, confidence=confidence, alpha=alpha,
                                     bootstrap_B=0)
                r = res.get("statistic")
                p = res.get("p_value")
                ci = res.get("ci")
            else:
                res = {"method": method, "n": n, "p_value": None, "statistic": None,
                       "note": "pair needs n>=3 and positive variance in both variables"}
                r, p, ci = None, None, None
            rmat[i][j] = rmat[j][i] = r
            pmat[i][j] = pmat[j][i] = p
            pair_rows.append({"var1": cols[i], "var2": cols[j], "n_pairwise_complete": n,
                              "r": r, "ci_low": ci[0] if ci else None, "ci_high": ci[1] if ci else None,
                              "p_value_two_sided": p, "result": res})
    adj = pr.adjust_family([x.get("p_value_two_sided") for x in pair_rows])
    for row, hval, bh in zip(pair_rows, adj["holm"], adj["bh"]):
        row["p_value_holm"] = hval
        row["q_value_bh"] = bh
        for i in range(k):
            for j in range(k):
                if {cols[i], cols[j]} == {row["var1"], row["var2"]}:
                    qmat[i][j] = qmat[j][i] = bh
                    holmmat[i][j] = holmmat[j][i] = hval
    tests = sum(1 for x in pair_rows if x.get("p_value_two_sided") is not None)
    strongest = None
    valid_pairs = [x for x in pair_rows if x.get("r") is not None]
    if valid_pairs:
        strongest = max(valid_pairs, key=lambda x: abs(x["r"]))
    complete_ns = [x["n_pairwise_complete"] for x in pair_rows]
    warnings: list[str] = []
    if any(x["n_missing"] or x["n_invalid_numeric"] for x in parse_audit.values()):
        warnings.append("Missing or non-numeric entries reduce pairwise-complete n; see statistics.parse_audit and n_matrix")
    if tests == 0:
        warnings.append("no pair passed the minimum n=3 / non-zero variance screen for correlation")
    title = str(spec.get("title") or f"{'Pearson' if method == 'pearson' else 'Spearman'} correlation heatmap")
    x_label, x_explicit = _label(spec, "x", "Variable")
    y_label, y_explicit = _label(spec, "y", "Variable")
    caption_auto = (
        f"{title}. Pairwise-complete {method.capitalize()} correlations among {k} variables; each cell gives r, "
        f"with n ranging from {min(complete_ns) if complete_ns else 0} to {max(complete_ns) if complete_ns else 0}. "
        "The colour scale is fixed at -1 to +1 and every numeric r is printed. "
        f"An asterisk marks Benjamini-Hochberg q < {alpha:g} across {tests} testable pairs. "
        "Correlations are descriptive associations and do not establish causation."
    )
    if strongest:
        caption_auto += f" Largest absolute coefficient: {strongest['var1']} vs {strongest['var2']}, r = {fmt_num(strongest['r'])}."
    annotation = f"n pairs testable = {tests}; range of pairwise n = {min(complete_ns) if complete_ns else 0}-{max(complete_ns) if complete_ns else 0}"
    return {
        "id": str(spec["id"]), "kind": "correlation_heatmap", "title": title,
        "labels": {"x": x_label, "y": y_label}, "variables": cols, "method": method,
        "r_matrix": rmat, "p_matrix": pmat, "q_bh_matrix": qmat, "n_matrix": nmat,
        "triangle": triangle,
        "stats": {"method": method, "alpha": alpha, "confidence": confidence, "variables": cols,
                  "r_matrix": rmat, "p_two_sided_matrix": pmat, "p_holm_matrix": holmmat,
                  "q_bh_matrix": qmat, "n_pairwise_matrix": nmat, "pairs": pair_rows,
                  "n_testable_pairs": tests, "parse_audit": parse_audit,
                  "multiple_testing": "Benjamini-Hochberg over unique off-diagonal testable pairs",
                  "strongest_pair": strongest},
        "annotation": annotation, "annotation_position": "outside", "warning_list": warnings,
        "plot_rows": pair_rows, "n_series": 2, "caption_auto": caption_auto,
        "auto_alt": f"Heatmap of {method} correlations among {k} variables with numeric values and a fixed -1 to +1 colour scale.",
    }


def _auto_bins(xs: list[float]) -> int:
    n = len(xs)
    if n < 2:
        return 1
    q1, q3 = nm.quantile(xs, 0.25), nm.quantile(xs, 0.75)
    iqr = q3 - q1
    span = max(xs) - min(xs)
    if iqr > 0 and span > 0:
        width = 2.0 * iqr / (n ** (1.0 / 3.0))
        k = int(math.ceil(span / width)) if width > 0 else 1
    else:
        k = int(math.ceil(math.log2(n) + 1))
    return max(5, min(60, k))


def _prepare_histogram(spec: dict[str, Any], rows: list[dict[str, Any]], columns: list[str]) -> dict[str, Any]:
    data = spec.get("data") or {}
    aes = spec.get("aesthetics") or {}
    stats_cfg = spec.get("statistics") or {}
    xcol = _need_column(data.get("x"), columns, "histogram.data.x")
    hue = data.get("hue")
    if hue is not None:
        hue = _need_column(hue, columns, "histogram.data.hue")
    normalize = str(aes.get("normalize", "count")).lower()
    if normalize not in {"count", "density"}:
        raise ChartError("histogram.aesthetics.normalize must be count or density")
    records: list[dict[str, Any]] = []
    missing_x = missing_hue = invalid = 0
    for r in rows:
        xv = r.get(xcol)
        hv = r.get(hue) if hue else "__all__"
        if xv is None:
            missing_x += 1
            continue
        if hue and hv is None:
            missing_hue += 1
            continue
        try:
            x = to_number(xv)
        except (ValueError, TypeError):
            invalid += 1
            continue
        records.append({"__row_id__": int(r["__row_id__"]), "x": x,
                        "group": _group_label(hv) if hue else "All observations"})
    if not records:
        raise ChartError(f"histogram of {xcol!r} has no numeric observations")
    warnings: list[str] = []
    if missing_x:
        warnings.append(f"{missing_x} row(s) with missing {xcol} excluded from this figure")
    if missing_hue:
        warnings.append(f"{missing_hue} row(s) with missing {hue} excluded from this figure")
    if invalid:
        warnings.append(f"{invalid} non-numeric value(s) of {xcol} excluded and recorded")
    levels, level_warnings = _ordered_levels([r["group"] for r in records], data.get("hue_order") if hue else None)
    warnings.extend(level_warnings)
    if hue is None:
        levels = ["All observations"]
    pooled = [r["x"] for r in records]
    lo, hi = min(pooled), max(pooled)
    if lo == hi:
        pad = abs(lo) * 0.05 or 0.5
        lo, hi = lo - pad, hi + pad
    bins_req = aes.get("bins", "auto")
    if bins_req in (None, "auto"):
        nbins = _auto_bins(pooled)
    else:
        try:
            nbins = int(bins_req)
        except Exception as exc:
            raise ChartError("histogram.aesthetics.bins must be a positive integer or 'auto'") from exc
        if nbins < 1 or nbins > 200:
            raise ChartError("histogram bins must be between 1 and 200")
    edges = [lo + (hi - lo) * i / nbins for i in range(nbins + 1)]
    width = edges[1] - edges[0]
    grouped_vals: dict[str, list[float]] = defaultdict(list)
    per_group_counts: dict[str, list[int]] = {g: [0] * nbins for g in levels}
    for r in records:
        g = r["group"]
        if g not in per_group_counts:
            continue
        grouped_vals[g].append(r["x"])
        idx = bisect.bisect_right(edges, r["x"]) - 1
        idx = max(0, min(nbins - 1, idx))
        per_group_counts[g][idx] += 1
        r["bin_index"] = idx
        r["bin_lower"] = edges[idx]
        r["bin_upper"] = edges[idx + 1]
    bin_rows: list[dict[str, Any]] = []
    series: list[dict[str, Any]] = []
    for g in levels:
        n = len(grouped_vals[g])
        counts = per_group_counts[g]
        dens = [c / (n * width) if n and width > 0 else 0.0 for c in counts]
        series.append({"label": g, "n": n, "counts": counts, "density": dens,
                       "descriptives": nm.numeric_descriptives(grouped_vals[g]) if n else {}})
        for i, c in enumerate(counts):
            bin_rows.append({"group": g, "bin_index": i, "bin_lower": edges[i], "bin_upper": edges[i + 1],
                             "width": width, "count": c, "proportion": c / n if n else None,
                             "density": dens[i]})
    summary = {g["label"]: g["descriptives"] for g in series}
    title = str(spec.get("title") or f"Distribution of {xcol}")
    x_label, x_explicit = _label(spec, "x", xcol)
    y_label, y_explicit = _label(spec, "y", "Density" if normalize == "density" else "Count (n)")
    if not x_explicit:
        warnings.append("x-axis label inherited from column name; add labels.x with descriptive wording and units if available")
    if hue:
        hue_label, hue_explicit = _label(spec, "hue", hue)
        if not hue_explicit:
            warnings.append("legend label inherited from hue column name")
    else:
        hue_label = None
    total_n = len(records)
    caption_auto = (
        f"{title}. {'Overlaid' if hue else 'Single-series'} histogram with common bin edges ({nbins} bins, width {fmt_num(width)}); "
        f"height shows {'probability density per group' if normalize == 'density' else 'counts'}; total complete n={total_n}. "
        "Bins are half-open [lower, upper) except the last includes the upper endpoint. "
        + (f"Groups: " + ", ".join(f"{g['label']} n={g['n']}" for g in series) + ". " if hue else "")
        + "Missing and non-numeric values were excluded only for this figure and counted in result.json."
    )
    annotation = f"n = {total_n}; bins = {nbins}"
    return {
        "id": str(spec["id"]), "kind": "histogram", "title": title,
        "labels": {"x": x_label, "y": y_label, "hue": hue_label},
        "bin_edges": edges, "bin_width": width, "bins": nbins, "normalize": normalize,
        "series": series, "summary_by_group": summary,
        "stats": {"n_plotted": total_n, "n_table_rows": len(rows), "missing_x": missing_x,
                  "missing_hue": missing_hue, "invalid_numeric": invalid, "bin_edges": edges,
                  "bin_width": width, "n_bins": nbins, "normalize": normalize,
                  "descriptives_by_group": summary},
        "annotation": annotation, "annotation_position": "upper_right", "warning_list": warnings,
        "plot_rows": records, "bin_rows": bin_rows, "n_series": len(series),
        "caption_auto": caption_auto,
        "auto_alt": f"Histogram of {x_label} with {nbins} bins and {len(series)} series.",
    }


def _parse_when(value: Any) -> datetime:
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        return datetime.fromtimestamp(float(value), tz=timezone.utc)
    else:
        s = str(value).strip()
        if not s:
            raise ValueError("empty date")
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _prepare_line(spec: dict[str, Any], rows: list[dict[str, Any]], columns: list[str]) -> dict[str, Any]:
    data = spec.get("data") or {}
    stats_cfg = spec.get("statistics") or {}
    xcol = _need_column(data.get("x"), columns, "line.data.x")
    ycol = _need_column(data.get("y"), columns, "line.data.y")
    hue = data.get("hue")
    if hue is not None:
        hue = _need_column(hue, columns, "line.data.hue")
    x_type = str(data.get("x_type", "auto")).lower()
    if x_type not in {"auto", "numeric", "date"}:
        raise ChartError("line.data.x_type must be auto, numeric or date")
    # Decide a single x mode for the whole axis.
    nonnull_x = [r.get(xcol) for r in rows if r.get(xcol) is not None]
    numeric_mode = False
    if x_type != "date":
        try:
            for v in nonnull_x:
                to_number(v)
            numeric_mode = True
        except (ValueError, TypeError):
            numeric_mode = False
    is_date = (not numeric_mode)
    if x_type == "numeric" and not numeric_mode:
        raise ChartError("line.data.x_type='numeric' but not every non-missing x can be parsed as a finite number")
    records: list[dict[str, Any]] = []
    missing_x = missing_y = missing_hue = invalid_x = invalid_y = 0
    invalid_examples: list[dict[str, Any]] = []
    date_has_time = False
    for r in rows:
        xv, yv, hv = r.get(xcol), r.get(ycol), (r.get(hue) if hue else "__all__")
        if xv is None:
            missing_x += 1
            continue
        if yv is None:
            missing_y += 1
            continue
        if hue and hv is None:
            missing_hue += 1
            continue
        try:
            y = to_number(yv)
        except (ValueError, TypeError):
            invalid_y += 1
            if len(invalid_examples) < 10:
                invalid_examples.append({"row_id": int(r["__row_id__"]), "column": ycol, "value": yv})
            continue
        if numeric_mode:
            try:
                xnum = to_number(xv)
            except (ValueError, TypeError):
                invalid_x += 1
                if len(invalid_examples) < 10:
                    invalid_examples.append({"row_id": int(r["__row_id__"]), "column": xcol, "value": xv})
                continue
            xnorm = xnum
        else:
            try:
                dt = _parse_when(xv)
                xnum = dt.timestamp()
                xnorm = dt.isoformat()
                s = str(xv)
                if "T" in s and ":" in s.split("T", 1)[-1]:
                    date_has_time = True
                if any(v is not None and not isinstance(v, str) for v in nonnull_x):
                    date_has_time = True
            except Exception:
                invalid_x += 1
                if len(invalid_examples) < 10:
                    invalid_examples.append({"row_id": int(r["__row_id__"]), "column": xcol, "value": xv})
                continue
        records.append({"__row_id__": int(r["__row_id__"]), "x_raw": xv, "x_numeric": xnum,
                        "x_normalized": xnorm, "y": y,
                        "group": _group_label(hv) if hue else "All observations"})
    if not records:
        raise ChartError("line has no complete numeric y observations with parseable x")
    levels, level_warnings = _ordered_levels([r["group"] for r in records], data.get("hue_order") if hue else None)
    warnings: list[str] = list(level_warnings)
    for name, n in [("x", missing_x), ("y", missing_y), ("hue", missing_hue), ("x", invalid_x), ("y", invalid_y)]:
        if n:
            warnings.append(f"{n} row(s) with missing or invalid {name} excluded from this figure")
    if invalid_examples:
        warnings.append(f"invalid-value examples: {invalid_examples}")
    if hue is None:
        levels = ["All observations"]
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in records:
        grouped[r["group"]].append(r)
    series: list[dict[str, Any]] = []
    trend_rows: list[dict[str, Any]] = []
    ann_lines: list[str] = []
    for g in levels:
        obs = sorted(grouped[g], key=lambda r: (r["x_numeric"], r["__row_id__"]))
        if not obs:
            continue
        rec = {"label": g, "n": len(obs), "x_min": min(r["x_numeric"] for r in obs),
               "x_max": max(r["x_numeric"] for r in obs), "y_min": min(r["y"] for r in obs),
               "y_max": max(r["y"] for r in obs)}
        if stats_cfg.get("trend", False) and len(obs) >= 3:
            reg = pr.linear_regression([r["y"] for r in obs], {xcol: [r["x_numeric"] for r in obs]})
            if reg.get("testable"):
                slope = reg["coefficients"][1]["coefficient"]
                rec["trend"] = {"result": reg, "slope_per_x_unit": slope,
                                "slope_per_day": slope * 86400 if is_date else None}
                trend_rows.append({"series": g, "n": len(obs), "slope_per_x_unit": slope,
                                   "slope_per_day": rec["trend"]["slope_per_day"],
                                   "r_squared": reg.get("r_squared"), "p_value_slope": reg["coefficients"][1].get("p_value")})
                slope_show = slope * 86400 if is_date else slope
                slope_unit = "per day" if is_date else "per x unit"
                ann_lines.append(f"{g}: OLS slope = {fmt_num(slope_show)} {slope_unit}, {fmt_p_phrase(reg['coefficients'][1].get('p_value'))}, R² = {fmt_num(reg.get('r_squared'))}")
        series.append(rec)
    title = str(spec.get("title") or f"{ycol} over {xcol}")
    # Optional aggregation of repeated x values (e.g. mean response per time point).
    aggregate = str(stats_cfg.get("aggregate", "none")).lower()
    if aggregate not in {"none", "mean", "median"}:
        raise ChartError("line.statistics.aggregate must be none, mean or median")
    error_bar = str(stats_cfg.get("error_bar", "none")).lower()
    if error_bar not in {"none", "sd", "se", "ci95"}:
        raise ChartError("line.statistics.error_bar must be none, sd, se or ci95")
    plot_rows: list[dict[str, Any]] = records
    aggregation: dict[str, Any] | None = None
    if aggregate != "none":
        plot_rows = []
        points: list[dict[str, Any]] = []
        for g in levels:
            buckets: dict[Any, list[dict[str, Any]]] = defaultdict(list)
            for r in grouped.get(g, []):
                buckets[r["x_normalized"]].append(r)
            for key in sorted(buckets, key=lambda k: buckets[k][0]["x_numeric"]):
                bucket = buckets[key]
                ys = [float(r["y"]) for r in bucket]
                value = nm.mean(ys) if aggregate == "mean" else nm.median(ys)
                sdv = nm.sd(ys) if len(ys) > 1 else None
                err = None
                if error_bar != "none" and sdv is not None:
                    if error_bar == "sd":
                        err = sdv
                    elif error_bar == "se":
                        err = sdv / math.sqrt(len(ys))
                    elif error_bar == "ci95" and len(ys) > 1:
                        err = nm.t_ppf(0.975, len(ys) - 1) * sdv / math.sqrt(len(ys))
                plot_rows.append({"__row_id__": bucket[0]["__row_id__"], "x_raw": bucket[0]["x_raw"],
                                  "x_numeric": bucket[0]["x_numeric"], "x_normalized": key, "y": value, "group": g,
                                  "n_source_rows": len(ys), "sd": sdv, "err": err,
                                  "source_row_ids": [r["__row_id__"] for r in bucket]})
                points.append({"series": g, "x": bucket[0]["x_raw"], "value": value, "n": len(ys), "sd": sdv, "err": err})
        aggregation = {"method": aggregate, "error_bar": error_bar if error_bar != "none" else None, "points": points,
                       "n_points": len(points), "n_per_point_min": min((p["n"] for p in points), default=0),
                       "n_per_point_max": max((p["n"] for p in points), default=0)}
        warnings.append(f"line marks are {aggregate} values of repeated x (aggregation requested); {len(points)} markers from {len(records)} source rows")
    x_label, x_explicit = _label(spec, "x", xcol)
    y_label, y_explicit = _label(spec, "y", ycol)
    if not x_explicit:
        warnings.append("x-axis label inherited from column name; add labels.x with descriptive wording and units if available")
    if not y_explicit:
        warnings.append("y-axis label inherited from column name; add labels.y with descriptive wording and units if available")
    if hue:
        hue_label, hue_explicit = _label(spec, "hue", hue)
    else:
        hue_label = None
    caption_auto = (
        f"{title}. " + (
            f"Each marker is the {aggregation['method']} of the observations sharing that x value (n per marker ranges {aggregation['n_per_point_min']}-{aggregation['n_per_point_max']}); "
            + ("error bars show the " + {"sd": "sample standard deviation", "se": "standard error of the mean", "ci95": "95% t confidence interval of the mean"}[aggregation["error_bar"]] + ". "
               if aggregation.get("error_bar") else "no error bars are drawn. ")
            if aggregation else
            f"Lines connect {len(series)} series in ascending x order; markers are individual observations and are not error bars or confidence intervals. ")
        + f"Series sizes: " + ", ".join(f"{s['label']} n={s['n']}" for s in series) + ". "
    )
    if trend_rows:
        caption_auto += ("Ordinary least-squares slopes are reported per UTC day on timestamps; they summarise association and do not imply causation. "
                         if is_date else
                         "Ordinary least-squares slopes are calculated on the displayed numeric x scale; they summarise association and do not imply causation. ")
    caption_auto += "Missing and invalid coordinate rows were excluded only for this figure and counted in result.json."
    return {
        "id": str(spec["id"]), "kind": "line", "title": title,
        "labels": {"x": x_label, "y": y_label, "hue": hue_label},
        "x_is_date": is_date, "x_time_of_day": date_has_time, "x_type_requested": x_type,
        "series": series, "stats": {"n_plotted": len(records), "n_table_rows": len(rows),
                                     "excluded": {"missing_x": missing_x, "missing_y": missing_y,
                                                  "missing_hue": missing_hue, "invalid_x": invalid_x,
                                                  "invalid_y": invalid_y, "invalid_examples": invalid_examples},
                                     "series_summary": series, "trend": trend_rows, "aggregation": aggregation},
        "annotation": "\n".join(ann_lines), "annotation_position": "upper_left", "warning_list": warnings,
        "plot_rows": plot_rows, "trend_rows": trend_rows, "n_series": len(series),
        "caption_auto": caption_auto,
        "auto_alt": f"Line chart of {y_label} over {x_label} for {len(series)} series with markers at observed points.",
    }


def _prepare_bar(spec: dict[str, Any], rows: list[dict[str, Any]], columns: list[str]) -> dict[str, Any]:
    data = spec.get("data") or {}
    stats_cfg = spec.get("statistics") or {}
    xcol = _need_column(data.get("x"), columns, "bar.data.x")
    ycol = data.get("y")
    if ycol is not None:
        ycol = _need_column(ycol, columns, "bar.data.y")
    hue = data.get("hue")
    if hue is not None:
        hue = _need_column(hue, columns, "bar.data.hue")
    aggregate = str(stats_cfg.get("aggregate", "mean" if ycol else "count")).lower()
    allowed = {"count", "mean", "median", "sum"} if ycol else {"count", "proportion"}
    if aggregate not in allowed:
        raise ChartError(f"bar aggregation {aggregate!r} not allowed here; choose from {sorted(allowed)}")
    normalize = str(stats_cfg.get("normalize", "count")).lower() if aggregate in {"count", "proportion"} else None
    if normalize not in {None, "count", "proportion"}:
        raise ChartError("bar.statistics.normalize must be count or proportion")
    xvals = [r.get(xcol) for r in rows if r.get(xcol) is not None]
    xlevels, w1 = _ordered_levels(xvals, data.get("order"))
    if not xlevels:
        raise ChartError(f"bar x column {xcol!r} has no non-missing categories")
    if hue:
        hlevels, w2 = _ordered_levels([r.get(hue) for r in rows if r.get(hue) is not None], data.get("hue_order"))
    else:
        hlevels, w2 = [None], []
    warnings = w1 + w2
    # Cell -> observations (source row ids and numeric y if needed)
    cells: dict[tuple[str, str | None], list[tuple[int, Any]]] = defaultdict(list)
    missing_x = 0
    invalid_y = 0
    missing_y = 0
    missing_hue = 0
    for r in rows:
        if r.get(xcol) is None:
            missing_x += 1
            continue
        xk = _group_label(r.get(xcol))
        if xk not in xlevels:
            continue
        hk: str | None = None
        if hue:
            if r.get(hue) is None:
                missing_hue += 1
                continue
            hk = _group_label(r.get(hue))
            if hk not in hlevels:
                continue
        if ycol is not None:
            if r.get(ycol) is None:
                missing_y += 1
                continue
            try:
                to_number(r.get(ycol))
            except (ValueError, TypeError):
                invalid_y += 1
                continue
        cells[(xk, hk)].append((int(r["__row_id__"]), r.get(ycol)))
    for msg_n, name in [(missing_x, "x"), (missing_y, "y"), (missing_hue, "hue"), (invalid_y, "non-numeric y")]:
        if msg_n:
            warnings.append(f"{msg_n} row(s) with missing {name} excluded from this figure")
    bars: list[dict[str, Any]] = []
    x_totals = {x: sum(len(cells.get((x, h), [])) for h in hlevels) for x in xlevels}
    for h in hlevels:
        for x in xlevels:
            obs = cells.get((x, h), [])
            n = len(obs)
            val = None
            err_low = err_high = None
            if aggregate == "count":
                val = float(n)
                if normalize == "proportion":
                    den = x_totals.get(x, 0)
                    val = n / den if den else None
                    ci = nm.wilson_interval(n, den) if den else None
                    err_low, err_high = ci if ci else (None, None)
            elif aggregate == "proportion":
                den = x_totals.get(x, 0)
                val = n / den if den else None
                ci = nm.wilson_interval(n, den) if den else None
                err_low, err_high = ci if ci else (None, None)
            elif n:
                ys = [to_number(v) for _, v in obs]
                if aggregate == "mean":
                    desc = nm.numeric_descriptives(ys)
                    ci_key = "mean_ci_95"
                    val = desc.get("mean")
                    err_low, err_high = desc.get(ci_key) if desc.get(ci_key) else (None, None)
                elif aggregate == "median":
                    val = nm.quantile(ys, 0.5)
                    err_low, err_high = nm.quantile(ys, 0.25), nm.quantile(ys, 0.75)
                elif aggregate == "sum":
                    val = math.fsum(ys)
            bars.append({"x": x, "hue": h, "n": n, "value": val,
                         "error_low": err_low, "error_high": err_high, "row_ids": [rid for rid, _ in obs]})
    error_def = None
    if ycol and aggregate == "mean":
        error_def = "95% t confidence interval of the arithmetic mean"
        missing_ci = [(b["x"], b["hue"]) for b in bars if b["value"] is not None and
                      (b["error_low"] is None or b["error_high"] is None)]
        if missing_ci:
            warnings.append(
                "Mean CI unavailable (n<2 or zero variance) for cell(s) "
                + ", ".join(f"{x}/{h}" for x, h in missing_ci[:8])
                + "; no error bar was invented for those bars."
            )
    elif ycol and aggregate == "median":
        error_def = "interquartile range (Q1-Q3)"
    elif aggregate == "proportion" or (aggregate == "count" and normalize == "proportion"):
        error_def = "95% Wilson score interval for the within-category proportion"
    ylabel_default = {"count": "Proportion (within x category)" if normalize == "proportion" else "Count (n)",
                      "proportion": "Proportion (within x category)", "mean": f"Mean {ycol}",
                      "median": f"Median {ycol}", "sum": f"Sum {ycol}"}[aggregate]
    y_label, y_explicit = _label(spec, "y", ylabel_default)
    if not y_explicit and ycol is None:
        warnings.append("y-axis label inherited from aggregate wording; add labels.y with units if available")
    x_label, x_explicit = _label(spec, "x", xcol)
    if not x_explicit:
        warnings.append("x-axis label inherited from column name; add labels.x with descriptive wording and units if available")
    if hue:
        hue_label, hue_explicit = _label(spec, "hue", hue)
    else:
        hue_label = None
    title = str(spec.get("title") or f"{ylabel_default} by {xcol}")
    if aggregate == "count":
        what_bars = ("within-category proportions of source rows" if normalize == "proportion" else "raw source-row counts (n)")
    elif aggregate == "proportion":
        what_bars = "within-category proportions of source rows"
    else:
        what_bars = f"the {aggregate} of {ycol}"
    caption_auto = f"{title}. Bars represent {what_bars} by {x_label}" + (f", grouped by {hue_label}" if hue else "") + ". "
    if error_def:
        caption_auto += f"Error bars, where shown and finite, are {error_def}. "
    if aggregate in {"count", "proportion"}:
        caption_auto += "The y axis starts at zero. "
    caption_auto += "Empty cells are shown as no bar; missing or invalid values were excluded only for this figure and counted in result.json."
    stats_out: dict[str, Any] = {
        "aggregate": aggregate, "hue": hue, "bar_normalize": normalize,
        "error_bar_definition": error_def, "bars": bars,
        "n_rows_table": len(rows), "excluded": {"missing_x": missing_x, "missing_y": missing_y,
                                               "missing_hue": missing_hue, "invalid_y": invalid_y},
        "x_totals_for_normalization": x_totals if aggregate in {"count", "proportion"} else None,
    }
    return {
        "id": str(spec["id"]), "kind": "bar", "title": title,
        "labels": {"x": x_label, "y": y_label, "hue": hue_label},
        "x_levels": xlevels, "hue_levels": hlevels, "bars": bars, "aggregate": aggregate,
        "y_is_percent": aggregate == "proportion" or (aggregate == "count" and normalize == "proportion"),
        "stats": stats_out,
        "annotation": f"N = {sum(b['n'] for b in bars)}; nonempty bars = {sum(1 for b in bars if b['n'] > 0)} of {len(bars)}",
        "annotation_position": "outside", "warning_list": warnings,
        "plot_rows": bars, "n_series": len([h for h in hlevels if h is not None]) or 1,
        "caption_auto": caption_auto,
        "auto_alt": f"Bar chart of {ylabel_default} across {len(xlevels)} categories" + (f" in {len(hlevels)} groups." if hue else "."),
    }


def _prepare_stacked_bar(spec: dict[str, Any], rows: list[dict[str, Any]], columns: list[str]) -> dict[str, Any]:
    data = spec.get("data") or {}
    stats_cfg = spec.get("statistics") or {}
    xcol = _need_column(data.get("x"), columns, "stacked_bar.data.x")
    hue = _need_column(data.get("hue"), columns, "stacked_bar.data.hue")
    normalize = str((spec.get("aesthetics") or {}).get("normalize", "proportion")).lower()
    if normalize not in {"proportion", "count"}:
        raise ChartError("stacked_bar.aesthetics.normalize must be proportion or count")
    xlevels, w1 = _ordered_levels([r.get(xcol) for r in rows if r.get(xcol) is not None], data.get("order"))
    hlevels, w2 = _ordered_levels([r.get(hue) for r in rows if r.get(hue) is not None], data.get("hue_order"))
    if not xlevels or not hlevels:
        raise ChartError("stacked_bar needs nonempty x and hue categorical levels")
    warnings = w1 + w2
    counts: dict[tuple[str, str], int] = Counter()
    missing = 0
    for r in rows:
        if r.get(xcol) is None or r.get(hue) is None:
            missing += 1
            continue
        xk, hk = _group_label(r.get(xcol)), _group_label(r.get(hue))
        if xk in xlevels and hk in hlevels:
            counts[(xk, hk)] += 1
    if missing:
        warnings.append(f"{missing} row(s) with missing x or hue excluded from this figure")
    totals = {x: sum(counts.get((x, h), 0) for h in hlevels) for x in xlevels}
    segments: list[dict[str, Any]] = []
    for x in xlevels:
        bottom = 0.0
        den = totals[x]
        for h in hlevels:
            n = counts.get((x, h), 0)
            value = (n / den if den else 0.0) if normalize == "proportion" else float(n)
            ci = nm.wilson_interval(n, den) if normalize == "proportion" and den else None
            seg = {"x": x, "hue": h, "n": n, "value": value, "bottom": bottom,
                   "top": bottom + value, "ci_low": ci[0] if ci else None, "ci_high": ci[1] if ci else None}
            bottom += value
            segments.append(seg)
    y_label, y_explicit = _label(spec, "y", "Proportion of rows (0-1)" if normalize == "proportion" else "Count (n)")
    x_label, x_explicit = _label(spec, "x", xcol)
    hue_label, hue_explicit = _label(spec, "hue", hue)
    if not x_explicit:
        warnings.append("x-axis label inherited from column name; add labels.x with descriptive wording and units if available")
    title = str(spec.get("title") or f"Composition of {xcol} by {hue}")
    caption_auto = (
        f"{title}. Stacked bars show {'within-category proportions (each bar sums to 1)' if normalize == 'proportion' else 'row counts'} "
        f"for {len(xlevels)} categories and {len(hlevels)} hue levels. "
        "Segments are ordered as listed; missing x/hue rows were excluded only for this figure and counted in result.json. "
        "Colour is redundant with direct labels and hatched fills."
    )
    return {
        "id": str(spec["id"]), "kind": "stacked_bar", "title": title,
        "labels": {"x": x_label, "y": y_label, "hue": hue_label},
        "x_levels": xlevels, "hue_levels": hlevels, "segments": segments,
        "y_is_percent": normalize == "proportion", "totals": totals,
        "stats": {"normalize": normalize, "segments": segments, "x_totals": totals,
                  "n_rows_table": len(rows), "excluded_missing_x_or_hue": missing, "counts": {"|".join(k): v for k, v in counts.items()}},
        "annotation": "", "annotation_position": "outside", "warning_list": warnings,
        "plot_rows": segments, "n_series": len(hlevels),
        "caption_auto": caption_auto,
        "auto_alt": f"Stacked bars showing composition across {len(xlevels)} categories and {len(hlevels)} groups.",
    }


def prepare_figure(spec: dict[str, Any], rows: list[dict[str, Any]], columns: list[str]) -> dict[str, Any]:
    """Dispatch to a chart preparer without mutating source rows."""
    if not isinstance(spec, dict):
        raise ChartError("each figure must be an object")
    if not spec.get("id"):
        raise ChartError("each figure needs a nonempty id")
    kind = str(spec.get("kind", "")).lower()
    if kind not in SUPPORTED_KINDS:
        raise ChartError(f"unsupported figure kind {kind!r}; supported: {sorted(SUPPORTED_KINDS)}")
    if kind == "group_comparison":
        out = _prepare_group_comparison(spec, rows, columns)
    elif kind == "scatter":
        out = _prepare_scatter(spec, rows, columns)
    elif kind == "correlation_heatmap":
        out = _prepare_correlation_heatmap(spec, rows, columns)
    elif kind == "histogram":
        out = _prepare_histogram(spec, rows, columns)
    elif kind == "line":
        out = _prepare_line(spec, rows, columns)
    elif kind == "bar":
        out = _prepare_bar(spec, rows, columns)
    else:
        out = _prepare_stacked_bar(spec, rows, columns)
    out["suggested_caption"] = out.get("caption_auto", "")
    out["alt_text"] = str(spec.get("alt_text") or out.get("auto_alt", ""))
    return out
