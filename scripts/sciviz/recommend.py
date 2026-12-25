"""Data-shape and task-text aware figure recommendations (non-binding advice)."""
from __future__ import annotations

import math
from collections import Counter
from pathlib import Path
from typing import Any

from . import numeric as nm
from .charts import _parse_when
from .cleaning import to_number
from .engine import _auto_source_spec, _sqlite_tables
from .sources import inspect_case, load_source, read_json


INTENT_WORDS = {
    "association": ["correlation", "correlate", "relationship", "associate", "regression", "相关", "关联", "关系", "回归"],
    "comparison": ["compare", "comparison", "difference", "between", "group", "比较", "差异", "组间", "对比"],
    "distribution": ["distribution", "histogram", "density", "skew", "离群", "分布", "直方图", "频数", "频率"],
    "trend": ["trend", "over time", "time series", "longitudinal", "trajectory", "趋势", "随时间", "时间序列", "变化"],
    "composition": ["composition", "proportion", "percentage", "share", "构成", "占比", "比例", "组成"],
    "ranking": ["rank", "ranking", "highest", "lowest", "排名", "最高", "最低", "排序"],
}


def _numeric_ratio(values: list[Any]) -> tuple[float, int]:
    ok = 0
    for v in values:
        try:
            to_number(v)
            ok += 1
        except (ValueError, TypeError):
            pass
    return (ok / len(values) if values else 0.0, ok)


def _is_date(v: Any) -> bool:
    if isinstance(v, str) and any(ch in v for ch in "-/:") and any(ch.isdigit() for ch in v):
        try:
            _parse_when(v)
            return True
        except Exception:
            return False
    return False


def recommend(case_path: str | Path, task_path: str | Path | None = None) -> dict[str, Any]:
    cf = Path(case_path).resolve()
    case = read_json(cf)
    info = inspect_case(cf)
    src, _info, notes = _auto_source_spec(case, cf)
    raw = load_source(case, cf, src)
    cols = list(raw["columns"])
    rows = list(raw["rows"])
    if task_path is None:
        candidate = cf.parent / "task.md"
        if candidate.is_file():
            task_path = candidate
    task_text = ""
    if task_path is not None:
        try:
            task_text = Path(task_path).read_text(encoding="utf-8", errors="replace")
        except Exception:
            task_text = ""
    low = task_text.lower()
    intent_counts = {}
    for intent, words in INTENT_WORDS.items():
        count = sum(low.count(w.lower()) for w in words)
        if count:
            intent_counts[intent] = count
    intents = sorted(intent_counts, key=lambda k: (-intent_counts[k], k))
    if not intents:
        intents = ["association", "comparison", "distribution"]
    id_tokens = {"id", "index", "row", "rowid", "编号", "序号", "uuid"}
    numeric: list[str] = []
    categorical: list[str] = []
    dates: list[str] = []
    identifiers: list[str] = []
    profiles: dict[str, Any] = {}
    for c in cols:
        vals = [r.get(c) for r in rows if r.get(c) is not None and not (isinstance(r.get(c), str) and not r.get(c).strip())]
        ratio, nnum = _numeric_ratio(vals)
        distinct = Counter(str(v) for v in vals)
        name_low = c.lower()
        is_id_name = name_low in id_tokens or name_low.endswith("_id") or name_low.startswith("id_")
        date_like = bool(vals) and sum(1 for v in vals if _is_date(v)) >= max(2, int(len(vals) * 0.8))
        # A numeric-coded class with only a handful of unique integers is a category.
        all_integer_like = False
        if vals and ratio >= 0.99 and 2 <= len(distinct) <= 12:
            try:
                all_integer_like = all(float(to_number(v)).is_integer() for v in vals if str(v).strip())
            except (ValueError, TypeError):
                all_integer_like = False
        low_level_int = all_integer_like and any(
            tok in name_low for tok in ("class", "species", "group", "type", "label", "category", "variety", "treatment", "target")
        )
        if is_id_name or (len(distinct) == len(vals) and len(vals) > 20 and ratio >= 0.99 and "id" in name_low):
            kind = "identifier"
            identifiers.append(c)
        elif date_like:
            kind = "date"
            dates.append(c)
        elif low_level_int:
            kind = "categorical"
            categorical.append(c)
        elif ratio >= 0.95 and nnum >= 3:
            kind = "numeric"
            numeric.append(c)
        else:
            kind = "categorical"
            if 2 <= len(distinct) <= 40:
                categorical.append(c)
        profiles[c] = {"inferred_kind": kind, "n_non_missing": len(vals), "n_distinct": len(distinct),
                       "numeric_parse_ratio": round(ratio, 4), "examples": list(distinct)[:4]}
    hue = next((c for c in categorical if 2 <= profiles[c]["n_distinct"] <= 10), None)
    suggestions: list[dict[str, Any]] = []

    def add(kind: str, data: dict[str, Any], why: str) -> None:
        suggestions.append({"suggested_id": f"suggestion-{len(suggestions)+1}", "kind": kind,
                            "data": data, "why": why,
                            "required_edits": ["add descriptive labels.x/y with units from the task or data dictionary", "set title/caption for the actual research question"]})

    if "association" in intents:
        if len(numeric) >= 3:
            vars_for_heat = numeric[: min(12, len(numeric))]
            add("correlation_heatmap", {"columns": vars_for_heat, "method": "pearson"},
                "Multiple continuous variables are present and the task signals relationship/correlation; a signed heatmap gives a compact overview before focused plots.")
        if len(numeric) >= 2:
            pairs: list[tuple[float, str, str, int]] = []
            usable = numeric[: min(12, len(numeric))]
            for i in range(len(usable)):
                for j in range(i + 1, len(usable)):
                    xx: list[float] = []
                    yy: list[float] = []
                    for r in rows:
                        try:
                            xx.append(to_number(r.get(usable[i])))
                            yy.append(to_number(r.get(usable[j])))
                        except (ValueError, TypeError):
                            continue
                    if len(xx) >= 3 and nm.sd(xx) > 0 and nm.sd(yy) > 0:
                        pairs.append((abs(nm.pearson(xx, yy)), usable[i], usable[j], len(xx)))
            pairs.sort(reverse=True)
            for _, x, y, n in pairs[:2]:
                d = {"x": x, "y": y}
                if hue and profiles[hue]["n_distinct"] <= 6:
                    d["hue"] = hue
                add("scatter", d,
                    f"Continuous pair {x} vs {y} has the largest |Pearson r| among the screened pairs (n={n}); use a focused scatter with OLS diagnostics. Treat as exploratory because pairs were screened.")
    if "comparison" in intents and categorical and numeric:
        for g in [c for c in categorical if 2 <= profiles[c]["n_distinct"] <= 12][:1]:
            for y in numeric[:3]:
                add("group_comparison", {"x": g, "y": y},
                    f"{g} defines a small categorical comparison and {y} is continuous; box/strip shows distributions while the built-in auto gate selects a test based on normality/variance screens.")
    if "distribution" in intents or not suggestions:
        for x in numeric[:2]:
            add("histogram", {"x": x}, f"{x} is continuous; inspect its distribution with shared-bin histogram counts before choosing parametric summaries.")
    if "trend" in intents:
        if dates and numeric:
            for x in dates[:1]:
                for y in numeric[:2]:
                    add("line", {"x": x, "y": y, "x_type": "date"}, f"{x} is parseable as dates and {y} is continuous; a connected marker series shows temporal order without pretending points are independent replications.")
        elif len(numeric) >= 2:
            add("line", {"x": numeric[0], "y": numeric[1], "x_type": "numeric"},
                "No date column was confidently detected. A line is only appropriate if the first numeric variable is an ordered covariate/time index; otherwise prefer scatter.")
    if "composition" in intents:
        if len(categorical) >= 2:
            x = categorical[0]
            h = next((c for c in categorical[1:] if profiles[c]["n_distinct"] <= 10), categorical[1])
            add("stacked_bar", {"x": x, "hue": h}, f"Stacked proportions of {h} within {x} show composition; do not use them to compare absolute group sizes.")
        elif categorical:
            add("bar", {"x": categorical[0]}, f"Counting rows by {categorical[0]} gives group sizes with a zero baseline.")
    return {
        "schema": "sciviz-recommendation/1",
        "case_path": str(cf), "task_path": str(task_path) if task_path else None,
        "source_spec_suggested": src,
        "source_selection_notes": notes,
        "table_shape": [len(rows), len(cols)],
        "columns": cols,
        "column_profiles": profiles,
        "numeric_columns": numeric, "categorical_columns": categorical,
        "date_columns": dates, "identifier_like_columns": identifiers,
        "task_intents_detected": intents,
        "intent_keyword_counts": intent_counts,
        "suggested_figures": suggestions,
        "advice": [
            "Recommendations are starting points, not a substitute for reading task.md and the actual data dictionary.",
            "Choose the smallest set of figures that answers the asked question; do not include every suggestion.",
            "Use labels and units that exist in the source. Do not invent units for arbitrary column names.",
            "A correlation/trend is not causal. Record unsupported or untestable requested comparisons as limitations.",
        ],
    }
