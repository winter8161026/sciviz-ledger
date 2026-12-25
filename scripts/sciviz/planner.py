"""Deterministic task-text -> plan builder (sciviz-plan/1).

The planner turns ``task.md`` plus the actual case table into an explicit plan so a
budgeted agent can run one command.  It only uses columns that exist, units that are
stated in the task text / data dictionary / column names, and figure kinds the engine
supports.  Everything it could not resolve is reported instead of guessed.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .recommend import recommend

# Trailing column-name tokens that state a physical unit (only applied as a suffix).
UNIT_SUFFIX: dict[str, str] = {
    "cm": "cm", "mm": "mm", "km": "km", "kg": "kg", "g": "g", "mg": "mg", "ml": "mL", "l": "L",
    "ms": "ms", "min": "min", "h": "h", "hr": "h", "days": "days", "day": "days", "weeks": "weeks",
    "years": "years", "year": "years", "c": "°C", "k": "K", "mpa": "MPa", "kpa": "kPa", "pa": "Pa",
    "percent": "%", "pct": "%", "ph": "pH", "units": "units", "index": "index", "score": "score",
    "kg_m3": "kg/m³", "g_cm3": "g/cm³", "g_ml": "g/mL", "mg_l": "mg/L", "ug_ml": "µg/mL", "mol_l": "mol/L",
    "mm_h": "mm/h", "m_s": "m/s", "km_h": "km/h", "w_m2": "W/m²", "j_kg": "J/kg", "mj_kg": "MJ/kg", "n_mm": "N/mm",
}

# Chart keywords -> supported figure kind.  Order matters (more specific first).
CHART_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("correlation_heatmap", re.compile(r"\b(?:correlation\s+(?:heat\s*map|matrix)|heat\s*map|corr\s*matrix)\b", re.I)),
    ("stacked_bar", re.compile(r"\b(?:stacked\s+(?:bar|column)|stacked\s+percentage|composition\s+bar|100\s*%\s+stacked)\b", re.I)),
    ("group_comparison", re.compile(r"\b(?:box\s*plots?|box\s*and\s*whisker|boxplot|strip\s*plot|dot\s*plot|grouped\s+(?:by|comparison)|compare\s+\w+\s+across|compare\s+\w+\s+between)\b", re.I)),
    ("scatter", re.compile(r"\b(?:scatter\s*plots?|scatterplot|scatter|regression\s+plot|xy\s*plot)\b", re.I)),
    ("histogram", re.compile(r"\b(?:histograms?|density\s+plot|frequency\s+distribution|distribution\s+of)\b", re.I)),
    ("line", re.compile(r"\b(?:line\s*(?:plots?|charts?)|trend\s+(?:lines?|plots?)|time\s*series)\b", re.I)),
    ("bar", re.compile(r"\b(?:bar\s*(?:charts?|plots?|graphs?)|column\s+charts?|counts?\s+(?:per|by)|proportions?\s+(?:per|by))\b", re.I)),
]

UNSUPPORTED_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("violin_plot", re.compile(r"\bviolin\b", re.I)),
    ("pie_or_donut", re.compile(r"\b(?:pie|donut)\s*charts?\b", re.I)),
    ("radar_or_spider", re.compile(r"\b(?:radar|spider)\s*charts?\b", re.I)),
    ("paired_or_repeated_measures", re.compile(r"\b(?:paired|repeated[\s-]measures|within[\s-]subject|mixed[\s-]effects|wilcoxon\s+signed)\b", re.I)),
    ("survival_or_model_based", re.compile(r"\b(?:survival|cox|hierarchical|multilevel|logistic|machine\s+learning|random\s+forest)\b", re.I)),
    ("three_d_or_contour", re.compile(r"\b(?:3[\s-]*d|three[\s-]dimensional|contour|surface\s+plot)\b", re.I)),
]

TEST_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("welch_anova", re.compile(r"\bwelch\s*(?:anova|'s\s+anova)\b", re.I)),
    ("welch_t", re.compile(r"\bwelch\b", re.I)),
    ("kruskal", re.compile(r"\bkruskal\b", re.I)),
    ("mann_whitney", re.compile(r"\b(?:mann[\s\-–]*whitney|wilcoxon\s+(?:rank[\s\-]*sum|rank-sum))\b", re.I)),
    ("student_t", re.compile(r"\b(?:student'?s?\s*t(?:\s*-?\s*test)?|t[\s\-]*test|two[\s\-]sample\s+t)\b", re.I)),
    ("anova", re.compile(r"\banova\b|\bone[\s\-]way\b", re.I)),
]

CORR_PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("spearman", re.compile(r"\bspearman\b", re.I)),
    ("pearson", re.compile(r"\bpearson\b", re.I)),
]

FORMAT_PATTERNS: dict[str, re.Pattern[str]] = {
    "png": re.compile(r"\bpng\b", re.I), "pdf": re.compile(r"\bpdf\b", re.I), "svg": re.compile(r"\bsvg\b", re.I),
    "eps": re.compile(r"\bec?ps\b", re.I), "tiff": re.compile(r"\btiff?\b", re.I),
}

_ID_OK = re.compile(r"[^a-z0-9]+")


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def _human(col: str) -> str:
    return re.sub(r"[_\-\s]+", " ", str(col)).strip()


def column_unit(col: str, dictionary: dict[str, Any] | None = None) -> str | None:
    """Unit only when stated by a column suffix or an explicit dictionary entry."""
    if dictionary and isinstance(dictionary.get(col), dict):
        u = dictionary[col].get("unit")
        if isinstance(u, str) and u.strip():
            return u.strip()
    parts = str(col).split("_")
    if len(parts) >= 2:
        two = "_".join(parts[-2:]).lower()
        if two in UNIT_SUFFIX and len(two) > len(parts[-1].lower()):
            return UNIT_SUFFIX[two]
        if parts[-1].lower() in UNIT_SUFFIX:
            return UNIT_SUFFIX[parts[-1].lower()]
    return None


def split_unit(col: str, dictionary: dict[str, Any] | None = None) -> tuple[str, str | None]:
    """Return (name without unit suffix, unit or None)."""
    unit = column_unit(col, dictionary)
    if unit is None:
        return _human(col), None
    parts = str(col).split("_")
    # drop the unit tokens from the end (1 or 2 tokens)
    if len(parts) >= 3 and "_".join(parts[-2:]).lower() in UNIT_SUFFIX:
        name = _human("_".join(parts[:-2]))
    else:
        name = _human("_".join(parts[:-1])) if len(parts) >= 2 else _human(col)
    return (name or _human(col)), unit


def _title_words(name: str) -> str:
    small = {"of", "and", "the", "in", "by", "per", "vs"}
    words = name.split()
    out = []
    for i, w in enumerate(words):
        if i > 0 and w.lower() in small:
            out.append(w.lower())
        else:
            out.append(w[:1].upper() + w[1:])
    return " ".join(out)


def xy_from_phrase(line: str, columns: list[str], default_x: str, default_y: str) -> tuple[str, str]:
    """'A against/vs/versus B' names the response A first: y = A (last mention before the keyword), x = B (first after)."""
    kw = re.search(r"\b(?:against|vs\.?|versus)\b", line, re.I)
    if kw:
        mentions = sorted((m.start(), c) for c in columns for m in _column_matcher(c).finditer(line))
        before = [c for s, c in mentions if s < kw.start()]
        after = [c for s, c in mentions if s > kw.end()]
        if before and after:
            return after[0], before[-1]
    return default_x, default_y


def label_for(col: str, dictionary: dict[str, Any] | None = None) -> tuple[str, bool]:
    """Human axis label; second value tells whether a stated unit was appended."""
    name, unit = split_unit(col, dictionary)
    if dictionary and isinstance(dictionary.get(col), str) and 3 <= len(dictionary[col]) <= 60 and "(" not in dictionary[col]:
        name = dictionary[col]
    name = _title_words(name)
    if unit:
        return f"{name} ({unit})", True
    return name, False


def _column_matcher(col: str) -> re.Pattern[str]:
    """Match the column's human name in task text; a unit suffix in the column name is optional."""
    name, _unit = split_unit(col, None)
    human = re.escape(_human(name)).replace(r"\ ", r"[\s_\-]+")
    return re.compile(r"(?<![a-z0-9])" + human + r"(?![a-z0-9])", re.I)


def _split_lines(text: str) -> list[str]:
    """One request unit per line/list item: statistics and export hints may sit in a
    later sentence of the same item, so sentences are not split apart."""
    lines = []
    for raw in re.split(r"[\n\r]+", text):
        s = raw.strip(" \t-*•–")
        if s:
            lines.append(s)
    return lines


def parse_task(text: str, columns: list[str], dictionary: dict[str, Any] | None = None) -> dict[str, Any]:
    """Extract explicit figure requests, statistics, export and output-field hints."""
    matchers = {c: _column_matcher(c) for c in columns}
    col_alias: dict[str, str] = {}
    norm_cols = {_norm(c): c for c in columns}
    for alias, target in (dictionary or {}).items():
        if isinstance(target, str) and target in columns:
            col_alias[_norm(alias)] = target
    low = text.lower()

    def find_cols(line: str) -> list[str]:
        found = find_cols_pos(line)
        return [c for _, c in found]

    def find_cols_pos(line: str) -> list[tuple[int, str]]:
        """All mentions (position, column) of any column in the line, earliest first."""
        found: list[tuple[int, str]] = []
        for c in columns:
            for m in matchers[c].finditer(line):
                found.append((m.start(), c))
        # aliases from the data dictionary ("Sepal length" -> sepal_length_cm)
        for alias, target in col_alias.items():
            pat = re.compile(r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])", re.I)
            for m in pat.finditer(line):
                if not any(abs(m.start() - s) < 3 and c == target for s, c in found):
                    found.append((m.start(), target))
        found.sort()
        return found

    requests: list[dict[str, Any]] = []
    unsupported: list[str] = []
    for line in _split_lines(text):
        kinds = [k for k, pat in CHART_PATTERNS if pat.search(line)]
        cols_in_line = find_cols(line)
        tests = [t for t, pat in TEST_PATTERNS if pat.search(line)]
        corr = [m for m, pat in CORR_PATTERNS if pat.search(line)]
        if kinds:
            k = kinds[0]
            req: dict[str, Any] = {"kind": k, "line": line[:200], "columns": cols_in_line}
            if tests:
                req["tests"] = tests
            if corr:
                req["correlation"] = corr[0]
            if re.search(r"\bregression|least\s*squares|r²|r2\b|trend\s*line|line\s*of\s*best\s*fit", line, re.I):
                req["regression"] = True
            if re.search(r"post[\s\-]?hoc|pairwise|tukey|multiple\s+compar", line, re.I):
                req["posthoc"] = True
                if re.search(r"tukey", line, re.I):
                    req["posthoc_note"] = "Tukey HSD is not implemented; pairwise comparisons use Holm-adjusted tests."
            if re.search(r"error\s*bars?|standard\s+(?:deviation|error)|\bsd\b|\bse\b|confidence\s+interval|\bci\b", line, re.I):
                req["interval_text"] = re.search(r"standard\s+deviation|\bsd\b|standard\s+error|\bse\b|confidence\s+interval|\bci\b", line, re.I).group(0).lower()
            if re.search(r"\bhue\b|colou?red\s+by|color(?:ed)?\s+by|grouped\s+by|by\s+species|by\s+class|by\s+group|by\s+treatment|split\s+by|stratif", line, re.I):
                req["hue_hint"] = True
            requests.append(req)
        for name, pat in UNSUPPORTED_PATTERNS:
            if pat.search(line):
                unsupported.append({"feature": name, "line": line[:200]})
    # Export hints (whole text)
    dpi = None
    m = re.search(r"(\d{2,4})\s*dpi", low)
    if m:
        dpi = int(m.group(1))
    elif re.search(r"high[\s\-]?resolution|publication[\s\-]?quality|print[\s\-]?quality", low):
        dpi = 600
    formats = [f for f, pat in FORMAT_PATTERNS.items() if pat.search(text)]
    unsupported_formats = [f for f in formats if f in {"eps", "tiff"}]
    formats = [f for f in formats if f in {"png", "pdf", "svg"}]
    width_mm = None
    wm = re.search(r"(\d+(?:\.\d+)?)\s*mm\b", low)
    if wm:
        width_mm = float(wm.group(1))
    else:
        wi = re.search(r"(\d+(?:\.\d+)?)\s*(?:in\b|inch(?:es)?\b)", low)
        if wi:
            width_mm = round(float(wi.group(1)) * 25.4, 1)
        elif re.search(r"single[\s\-]?column|one[\s\-]?column|单栏", low):
            width_mm = 90.0
        elif re.search(r"double[\s\-]?column|two[\s\-]?column|1\.5[\s\-]?column|双栏|full[\s\-]?width", low):
            width_mm = 180.0
    # Requested output fields: quoted identifiers on lines that talk about result.json / fields,
    # or explicit "include/contain a, b, c" lists.
    fields: list[str] = []
    for raw_line in re.split(r"[\n\r]+", text):
        if not re.search(r"result\.json|\.json\b|\bfields?\b|\bkeys?\b", raw_line, re.I):
            continue
        for m in re.finditer(r"[`\"“]([A-Za-z_][A-Za-z0-9_]{1,40})[`\"”]", raw_line):
            if m.group(1) not in fields:
                fields.append(m.group(1))
    for m in re.finditer(r"\b(?:fields?|keys?|include|contains?|must\s+have)\s+(?:the\s+following\s+)?:?\s*([a-z_][a-z0-9_]*(?:\s*,\s*[a-z_][a-z0-9_]*)+)", text, re.I):
        for tok in re.split(r"\s*,\s*", m.group(1)):
            tok = tok.strip()
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{1,40}", tok) and tok not in fields:
                fields.append(tok)
    # Declared missing codes
    missing_codes: list[str] = []
    mm = re.search(r"missing\s+(?:values?\s+)?(?:are\s+)?(?:coded|encoded|marked|represented|recorded|denoted)\s+as\s+[\"'“]?([^\s\"'”,.;)]+)", text, re.I)
    if mm:
        missing_codes.append(mm.group(1))
    allow_drop = bool(re.search(r"\b(?:remove|delete|drop)\s+(?:the\s+)?(?:duplicate|duplicated)\b|\bdeduplicat", text, re.I))
    outlier_removal = False
    for m in re.finditer(r"\b(?:remove|exclude|delete|drop|filter\s+out)\b[^.]{0,40}\boutliers?\b|\boutliers?\b[^.]{0,40}\b(?:removed|excluded|dropped)\b", text, re.I):
        before = text[max(0, m.start() - 24):m.start()].lower()
        if re.search(r"(?:do\s+not|don'?t|never|without|no\s+need\s+to|not\s+)\s*$", before):
            continue  # the task forbids removing outliers
        outlier_removal = True
    units_in_text: dict[str, str] = {}
    for c in columns:
        um = re.search(re.escape(_human(c)) + r"[\s_\-]*\(([^()]{1,12})\)", text, re.I)
        if um:
            units_in_text[c] = um.group(1).strip()
    return {
        "requests": requests, "unsupported": unsupported, "dpi": dpi, "formats": formats,
        "unsupported_formats": unsupported_formats, "width_mm": width_mm, "fields": fields,
        "missing_codes": missing_codes, "allow_drop_duplicates": allow_drop,
        "outlier_removal_requested": outlier_removal, "units_in_text": units_in_text,
    }


def _figure_id(kind: str, data: dict[str, Any]) -> str:
    parts = [kind] + [str(data.get(k)) for k in ("x", "y", "hue") if data.get(k)]
    if data.get("columns"):
        parts.append(f"{len(data['columns'])}vars")
    return _ID_OK.sub("_", "_".join(parts)).strip("_")[:60]


def build_plan(case_path: str | Path, task_path: str | Path | None = None, max_figures: int = 4,
               min_figures: int = 2, theme_overrides: dict[str, Any] | None = None) -> dict[str, Any]:
    """Create an explicit sciviz-plan/1 from the task text and the actual table."""
    cf = Path(case_path).resolve()
    case_json = __import__("json").loads(cf.read_text(encoding="utf-8"))
    rec = recommend(cf, task_path)
    tp = task_path or rec.get("task_path")
    task_text = Path(tp).read_text(encoding="utf-8", errors="replace") if tp and Path(tp).is_file() else ""
    columns = list(rec["columns"])
    numeric = list(rec["numeric_columns"])
    categorical = list(rec["categorical_columns"])
    dates = list(rec["date_columns"])
    profiles = rec.get("column_profiles") or {}
    case_dict = case_json.get("data_dictionary") if isinstance(case_json, dict) else None
    dictionary = case_dict if isinstance(case_dict, dict) else None
    parsed = parse_task(task_text, columns, dictionary)
    notes: list[str] = []
    limitations: list[str] = []
    unresolved: list[dict[str, Any]] = []
    for u in parsed["unsupported"]:
        limitations.append(f"Task requests {u['feature']} (\"{u['line'][:120]}\"); this pipeline does not implement it, so the delivered figure set answers the supported part only.")
    if parsed["outlier_removal_requested"]:
        limitations.append("Task asks to remove outliers; the pipeline only flags outliers (IQR/MAD) and keeps every observation in the main figure. Flagged rows are listed in logs/outlier_flags.jsonl.")
    for f in parsed["unsupported_formats"]:
        limitations.append(f"{f.upper()} export requested but not produced; PDF (vector) and PNG (>= requested dpi) are provided instead.")
    if parsed["missing_codes"]:
        notes.append(f"Declared missing code(s) from the task text: {parsed['missing_codes']}")
    hue_candidates = [c for c in categorical if 2 <= int(profiles.get(c, {}).get("n_distinct", 0)) <= 8]
    main_group = hue_candidates[0] if hue_candidates else (categorical[0] if categorical else None)

    def unit_for(col: str) -> tuple[str, bool]:
        if col in parsed["units_in_text"]:
            name, _ = split_unit(col, dictionary)
            return f"{_title_words(name)} ({parsed['units_in_text'][col]})", True
        return label_for(col, dictionary)

    def labels_for(x: str | None, y: str | None, hue: str | None = None, count_y: str | None = None) -> dict[str, str]:
        lab: dict[str, str] = {}
        if x:
            lab["x"], okx = unit_for(x)
            if not okx:
                notes.append(f"No unit stated for '{x}'; axis label uses the variable name only (no unit invented).")
        if y:
            lab["y"] = count_y or unit_for(y)[0]
            if not count_y and not unit_for(y)[1]:
                notes.append(f"No unit stated for '{y}'; axis label uses the variable name only (no unit invented).")
        elif count_y:
            lab["y"] = count_y
        if hue:
            lab["hue"] = _title_words(_human(hue))
        return lab

    figures: list[dict[str, Any]] = []
    seen: set[tuple[Any, ...]] = set()

    def push(fig: dict[str, Any]) -> None:
        key = (fig["kind"], tuple(sorted((k, str(v)) for k, v in fig["data"].items())))
        if key in seen or len(figures) >= max_figures:
            return
        seen.add(key)
        fig.setdefault("id", _figure_id(fig["kind"], fig["data"]))
        figures.append(fig)

    # 1) explicit requests in the order they appear in the task
    for req in parsed["requests"]:
        kind = req["kind"]
        cols_in = req["columns"]
        nums = [c for c in cols_in if c in numeric]
        cats = [c for c in cols_in if c in categorical]
        stats: dict[str, Any] = {}
        fig: dict[str, Any] = {"kind": kind}
        if kind == "group_comparison":
            x = cats[0] if cats else main_group
            ys = nums[:2] if nums else numeric[:1]
            if x is None or not ys:
                unresolved.append({"kind": kind, "line": req["line"], "reason": "no categorical grouping column or no numeric outcome column could be matched"})
                continue
            for y in ys:
                stats = {"test": (req.get("tests") or ["auto"])[0], "alpha": 0.05}
                if req.get("posthoc"):
                    stats["posthoc"] = "holm"
                mark = "box_strip"
                if req.get("interval_text") in {"ci", "confidence interval"}:
                    mark = "bar_mean_ci"
                push({"kind": kind, "data": {"x": x, "y": y}, "labels": labels_for(x, y),
                      "title": f"{label_for(y, dictionary)[0]} by {label_for(x, dictionary)[0]}",
                      "aesthetics": {"mark": mark}, "statistics": stats, "source_line": req["line"]})
        elif kind == "scatter":
            if len(nums) >= 2:
                x, y = xy_from_phrase(req["line"], columns, nums[0], nums[1])
            elif len(numeric) >= 2:
                x, y = numeric[0], numeric[1]
            else:
                unresolved.append({"kind": kind, "line": req["line"], "reason": "fewer than two numeric columns"})
                continue
            data = {"x": x, "y": y}
            if req.get("hue_hint") and main_group and main_group not in {x, y}:
                data["hue"] = main_group
            stats = {"correlation": req.get("correlation") or "pearson", "regression": bool(req.get("regression", True)),
                     "by_group": "hue" in data, "alpha": 0.05}
            push({"kind": kind, "data": data, "labels": labels_for(x, y, data.get("hue")),
                  "title": f"{label_for(y, dictionary)[0]} against {label_for(x, dictionary)[0]}" + (f" by {label_for(data['hue'], dictionary)[0]}" if data.get('hue') else ""),
                  "statistics": stats, "source_line": req["line"]})
        elif kind == "correlation_heatmap":
            cols = nums if len(nums) >= 3 else [c for c in numeric if c not in cats][:12]
            if len(cols) < 3:
                unresolved.append({"kind": kind, "line": req["line"], "reason": "fewer than three numeric columns"})
                continue
            method = req.get("correlation") or "pearson"
            push({"kind": kind, "data": {"columns": cols, "method": method},
                  "labels": {"x": "Variable", "y": "Variable"},
                  "title": f"{_title_words(method)} correlations among {len(cols)} variables",
                  "aesthetics": {"triangle": "lower"}, "statistics": {"method": method, "alpha": 0.05},
                  "source_line": req["line"]})
        elif kind == "histogram":
            xs = nums[:2] or numeric[:1]
            for x in xs:
                data = {"x": x}
                if req.get("hue_hint") and main_group:
                    data["hue"] = main_group
                push({"kind": kind, "data": data, "labels": labels_for(x, None, data.get("hue"), count_y="Count (observations)"),
                      "title": f"Distribution of {label_for(x, dictionary)[0]}",
                      "aesthetics": {"bins": "auto", "normalize": "count"}, "source_line": req["line"]})
        elif kind == "line":
            if dates:
                x = dates[0]
            elif len(nums) >= 2:
                x, _ = xy_from_phrase(req["line"], columns, nums[0], nums[1])
            elif nums:
                x = nums[0]
            else:
                x = numeric[0] if numeric else None
            ys = [c for c in nums if c != x][:1] or [c for c in numeric if c != x][:1]
            if x is None or not ys:
                unresolved.append({"kind": kind, "line": req["line"], "reason": "no ordered x or numeric y column"})
                continue
            data = {"x": x, "y": ys[0], "x_type": "date" if x in dates else "numeric"}
            if req.get("hue_hint") and main_group:
                data["hue"] = main_group
            stats: dict[str, Any] = {"trend": bool(req.get("regression"))}
            y_label_override = None
            m_agg = re.search(r"\b(mean|average|median)\s+(?:of\s+)?(?:the\s+)?", req["line"], re.I)
            if m_agg:
                stats["aggregate"] = "median" if m_agg.group(1).lower() == "median" else "mean"
                y_label_override = f"{'Median' if stats['aggregate'] == 'median' else 'Mean'} {label_for(ys[0], dictionary)[0]}"
            if req.get("interval_text"):
                stats["error_bar"] = {"sd": "sd", "standard deviation": "sd", "standard error": "se", "se": "se", "confidence interval": "ci95", "ci": "ci95"}.get(req["interval_text"], "ci95")
            labels = labels_for(x, ys[0], data.get("hue"))
            if y_label_override:
                labels["y"] = y_label_override
            push({"kind": kind, "data": data, "labels": labels,
                  "title": f"{y_label_override or label_for(ys[0], dictionary)[0]} over {label_for(x, dictionary)[0]}",
                  "statistics": stats, "source_line": req["line"]})
        elif kind == "bar":
            x = cats[0] if cats else main_group
            if x is None:
                unresolved.append({"kind": kind, "line": req["line"], "reason": "no categorical column"})
                continue
            y = nums[0] if nums else None
            data = {"x": x}
            if y:
                data["y"] = y
            stats = {"aggregate": "mean" if y else "count"}
            if not y:
                stats["normalize"] = "count"
            push({"kind": kind, "data": data, "labels": labels_for(x, y, None, count_y=None if y else "Count (observations)"),
                  "title": (f"Mean {label_for(y, dictionary)[0]} by {label_for(x, dictionary)[0]}" if y else f"Number of observations by {label_for(x, dictionary)[0]}"),
                  "statistics": stats, "source_line": req["line"]})
        elif kind == "stacked_bar":
            if len(categorical) >= 2:
                x, h = categorical[0], next((c for c in categorical[1:] if 2 <= int(profiles.get(c, {}).get("n_distinct", 9)) <= 10), categorical[1])
                push({"kind": kind, "data": {"x": x, "hue": h}, "labels": labels_for(x, None, h, count_y="Within-group proportion"),
                      "title": f"{label_for(h, dictionary)[0]} composition within {label_for(x, dictionary)[0]}",
                      "aesthetics": {"normalize": "proportion"}, "source_line": req["line"]})
            else:
                unresolved.append({"kind": kind, "line": req["line"], "reason": "two categorical columns are required"})
    # 2) fill up from data-shape recommendations when the task is not explicit enough
    if len(figures) < min_figures:
        for sug in rec.get("suggested_figures", []):
            if len(figures) >= max(min_figures, min(3, max_figures)):
                break
            kind = sug["kind"]
            data = dict(sug["data"])
            if kind == "group_comparison":
                x, y = data["x"], data["y"]
                fig = {"kind": kind, "data": data, "labels": labels_for(x, y), "title": f"{label_for(y, dictionary)[0]} by {label_for(x, dictionary)[0]}",
                       "aesthetics": {"mark": "box_strip"}, "statistics": {"test": "auto", "alpha": 0.05, "posthoc": "holm"}}
            elif kind == "scatter":
                x, y = data["x"], data["y"]
                fig = {"kind": kind, "data": data, "labels": labels_for(x, y, data.get("hue")),
                       "title": f"{label_for(y, dictionary)[0]} against {label_for(x, dictionary)[0]}",
                       "statistics": {"correlation": "pearson", "regression": True, "by_group": "hue" in data, "alpha": 0.05}}
            elif kind == "correlation_heatmap":
                fig = {"kind": kind, "data": data, "labels": {"x": "Variable", "y": "Variable"},
                       "title": f"Pearson correlations among {len(data['columns'])} variables", "aesthetics": {"triangle": "lower"},
                       "statistics": {"method": "pearson", "alpha": 0.05}}
            elif kind == "histogram":
                x = data["x"]
                fig = {"kind": kind, "data": data, "labels": labels_for(x, None, data.get("hue"), count_y="Count (observations)"),
                       "title": f"Distribution of {label_for(x, dictionary)[0]}", "aesthetics": {"bins": "auto", "normalize": "count"}}
            elif kind == "line":
                x, y = data["x"], data["y"]
                fig = {"kind": kind, "data": data, "labels": labels_for(x, y, data.get("hue")),
                       "title": f"{label_for(y, dictionary)[0]} over {label_for(x, dictionary)[0]}", "statistics": {"trend": False}}
            elif kind == "bar":
                x = data["x"]
                y = data.get("y")
                fig = {"kind": kind, "data": data, "labels": labels_for(x, y, None, count_y=None if y else "Count (observations)"),
                       "title": f"Number of observations by {label_for(x, dictionary)[0]}" if not y else f"Mean {label_for(y, dictionary)[0]} by {label_for(x, dictionary)[0]}",
                       "statistics": {"aggregate": "mean" if y else "count"}}
            else:
                x, h = data["x"], data["hue"]
                fig = {"kind": kind, "data": data, "labels": labels_for(x, None, h, count_y="Within-group proportion"),
                       "title": f"{label_for(h, dictionary)[0]} composition within {label_for(x, dictionary)[0]}", "aesthetics": {"normalize": "proportion"}}
            fig["suggested_by"] = "data-shape recommendation (task text did not request this figure explicitly)"
            push(fig)
    if not figures:
        raise ValueError("the planner could not derive any figure from the task text and the table; write an explicit plan (references/plan_schema.md)")
    theme: dict[str, Any] = {"width_mm": parsed["width_mm"] or 180.0, "formats": parsed["formats"] or ["svg", "pdf", "png"]}
    if parsed["dpi"]:
        theme["dpi"] = max(300, min(1200, parsed["dpi"]))
    if theme_overrides:
        theme.update(theme_overrides)
    contract = case_json.get("output_contract") if isinstance(case_json, dict) else None
    contract_keys: list[str] = list(contract.keys()) if isinstance(contract, dict) else ([str(k) for k in contract] if isinstance(contract, list) else [])
    if isinstance(case_json, dict) and (case_json.get("case_id") or case_json.get("id") or case_json.get("challenge_id")):
        plan_case_id = case_json.get("case_id") or case_json.get("id") or case_json.get("challenge_id")
    else:
        plan_case_id = cf.stem
    plan = {
        "schema": "sciviz-plan/1",
        "case_id": plan_case_id,
        "source": rec.get("source_spec_suggested") or "auto",
        "headline": f"Auto-planned from the task text: {sum(1 for f in figures if f.get('source_line'))} explicitly requested figure(s) and {sum(1 for f in figures if not f.get('source_line'))} data-shape figure(s), at most {max_figures} figures.",
        "theme": theme,
        "cleaning": {
            "missing_codes": parsed["missing_codes"],
            "duplicates": {"action": "drop_exact" if parsed["allow_drop_duplicates"] else "flag"},
            "outliers": {"columns": "auto", "method": "iqr"},
        },
        "figures": figures,
        "limitations": limitations,
        "planner": {
            "mode": "task-text-auto", "task_path": str(tp) if tp else None,
            "requests_detected": parsed["requests"], "requests_unresolved": unresolved,
            "unsupported_requests": parsed["unsupported"], "export_hints": {k: parsed[k] for k in ("dpi", "formats", "unsupported_formats", "width_mm")},
            "output_fields_requested": parsed["fields"], "contract_keys": contract_keys,
            "units_from_column_names_or_dictionary": {c: column_unit(c, dictionary) for c in columns if column_unit(c, dictionary)},
            "units_from_task_text": parsed["units_in_text"], "notes": list(dict.fromkeys(notes)),
        },
    }
    if dictionary:
        plan["data_dictionary"] = dictionary
    # Field names the task text asks for in result.json are treated like a text contract.
    from .engine import RESERVED_TOP_LEVEL
    plan["contract_fields"] = [f for f in parsed["fields"] if f not in RESERVED_TOP_LEVEL]
    return plan
