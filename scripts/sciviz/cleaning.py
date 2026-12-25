"""Minimal, explicit, fully logged tabular cleaning for SciViz Ledger.

The cleaner never imputes values and never removes outliers. By default it only
flags duplicates. Exact duplicate removal happens only when the plan explicitly
asks for ``duplicates.action = "drop_exact"`` and every removed source row is
recorded in the change log.
"""
from __future__ import annotations

import hashlib
import json
import math
from collections import Counter, defaultdict
from typing import Any, Iterable, Sequence


class CleaningError(ValueError):
    pass


def canonical_cell(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, bool):
        return {"__bool__": value}
    if isinstance(value, int):
        return {"__int__": value}
    if isinstance(value, float):
        if not math.isfinite(value):
            return {"__nonfinite__": str(value)}
        return {"__float__": repr(value)}
    if isinstance(value, (list, tuple)):
        return [canonical_cell(v) for v in value]
    if isinstance(value, dict):
        return {str(k): canonical_cell(v) for k, v in sorted(value.items(), key=lambda kv: str(kv[0]))}
    return str(value)


def to_number(value: Any) -> float:
    """Strict numeric coercion used for analysis; raises on ambiguous text."""
    if value is None or isinstance(value, bool):
        raise ValueError("missing or boolean is not a numeric observation")
    if isinstance(value, (int, float)):
        v = float(value)
    elif isinstance(value, str):
        s = value.strip()
        if not s:
            raise ValueError("empty string is missing")
        v = float(s)
    else:
        raise ValueError(f"cannot parse {type(value).__name__} as number")
    if not math.isfinite(v):
        raise ValueError("non-finite value is not allowed in a plotted coordinate")
    return v


def _missing_tokens(cleaning: dict[str, Any], column: str) -> set[str]:
    global_codes = cleaning.get("missing_codes") or []
    per_column = cleaning.get("missing_codes_by_column") or {}
    if isinstance(per_column, dict):
        codes = list(global_codes) + list(per_column.get(column) or [])
    else:
        codes = list(global_codes)
    return {str(x) for x in codes if x is not None}


def _is_missing(value: Any, tokens: set[str]) -> bool:
    if value is None:
        return True
    if isinstance(value, str):
        s = value.strip()
        return s == "" or s in tokens
    return str(value) in tokens


def _median(xs: list[float]) -> float:
    a = sorted(xs)
    n = len(a)
    if n == 0:
        raise ValueError("median of empty sequence")
    return a[n // 2] if n % 2 else (a[n // 2 - 1] + a[n // 2]) / 2.0


def _quartiles(xs: list[float]) -> tuple[float, float]:
    """R type-7 quartiles, matching the numeric module."""
    a = sorted(xs)
    if not a:
        return (float("nan"), float("nan"))

    def q(p: float) -> float:
        h = (len(a) - 1) * p
        lo, hi = int(math.floor(h)), int(math.ceil(h))
        return a[lo] + (h - lo) * (a[hi] - a[lo])

    return q(0.25), q(0.75)


def _numeric_screen(
    rows: list[dict[str, Any]],
    column: str,
    *,
    method: str,
    group_by: str | None = None,
) -> dict[str, Any]:
    """Flag extreme numeric values; never alter or drop a row."""
    groups: dict[str, list[tuple[int, float]]] = defaultdict(list)
    skipped: Counter[str] = Counter()
    for row in rows:
        try:
            v = to_number(row.get(column))
        except (ValueError, TypeError):
            skipped["missing_or_non_numeric"] += 1
            continue
        key = str(row.get(group_by)) if group_by else "__all__"
        groups[key].append((int(row["__row_id__"]), v))
    flags: list[dict[str, Any]] = []
    group_info: list[dict[str, Any]] = []
    for key in sorted(groups):
        obs = groups[key]
        vals = [v for _, v in obs]
        info: dict[str, Any] = {"group": None if group_by is None else key, "n_numeric": len(vals)}
        if method == "iqr":
            q1, q3 = _quartiles(vals)
            iqr = q3 - q1
            low, high = q1 - 1.5 * iqr, q3 + 1.5 * iqr
            info.update({"q1": q1, "q3": q3, "iqr": iqr, "lower_fence": low, "upper_fence": high})
            if iqr == 0:
                info["note"] = "zero IQR; IQR fences collapse to the middle 50% and flag nothing beyond it unless values differ"
            flagged = [(rid, v) for rid, v in obs if v < low or v > high]
        elif method == "mad":
            med = _median(vals)
            mad = _median([abs(v - med) for v in vals])
            scaled = 1.4826 * mad
            low, high = med - 3.5 * scaled, med + 3.5 * scaled
            info.update({"median": med, "mad": mad, "scaled_mad": scaled, "lower_fence": low, "upper_fence": high})
            if scaled == 0:
                info["note"] = "zero scaled MAD; no MAD outliers flagged"
                flagged = []
            else:
                flagged = [(rid, v) for rid, v in obs if v < low or v > high]
        else:
            raise CleaningError(f"unknown outlier method {method!r}; use 'iqr' or 'mad'")
        info["n_flagged"] = len(flagged)
        info["flagged_row_ids"] = [rid for rid, _ in flagged]
        group_info.append(info)
        for rid, v in flagged:
            flags.append({"row_id": rid, "column": column, "value": v, "method": method,
                          "group_by": group_by, "group": None if group_by is None else key})
    return {"column": column, "method": method, "group_by": group_by,
            "groups": group_info, "n_flagged": len(flags), "skipped": dict(skipped), "flags": flags}


def clean_table(
    raw: dict[str, Any],
    plan: dict[str, Any],
    numeric_candidates: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Return cleaned rows, a per-change log, and an auditable quality record."""
    columns = list(raw["columns"])
    raw_rows = raw["rows"]
    cleaning = plan.get("cleaning") or {}
    if not isinstance(cleaning, dict):
        raise CleaningError("plan.cleaning must be an object")

    rows: list[dict[str, Any]] = []
    changes: list[dict[str, Any]] = []
    missing_before: dict[str, int] = {}
    missing_after: dict[str, int] = {}
    changed_cells = 0
    for i, raw_row in enumerate(raw_rows, start=1):
        new: dict[str, Any] = {"__row_id__": i}
        for col in columns:
            v = raw_row.get(col)
            token_set = _missing_tokens(cleaning, col)
            if _is_missing(v, token_set):
                if v is not None and not (isinstance(v, str) and v.strip() == ""):
                    changes.append({"row_id": i, "column": col, "action": "missing_code_to_null",
                                    "before": v, "after": None, "rule": "declared missing code"})
                    changed_cells += 1
                new[col] = None
            else:
                new[col] = v
        rows.append(new)

    for col in columns:
        tokens = _missing_tokens(cleaning, col)
        missing_before[col] = sum(1 for r in raw_rows if _is_missing(r.get(col), tokens))
        missing_after[col] = sum(1 for r in rows if r.get(col) is None)

    # Exact duplicates are evaluated after declared missing-code normalization.
    fingerprints: dict[str, list[int]] = {}
    seen: dict[str, list[int]] = defaultdict(list)
    for local_i, row in enumerate(rows):
        payload = [canonical_cell(row.get(c)) for c in columns]
        fp = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True,
                                       separators=(",", ":")).encode("utf-8")).hexdigest()
        fingerprints[str(row["__row_id__"])] = [local_i]
        seen[fp].append(local_i)
    duplicate_groups = [indexes for indexes in seen.values() if len(indexes) > 1]
    duplicate_groups.sort(key=lambda g: g[0])
    duplicate_records = [
        {"rows": [int(rows[i]["__row_id__"]) for i in g], "count": len(g)} for g in duplicate_groups
    ]
    flagged_duplicate_ids = sorted({rid for rec in duplicate_records for rid in rec["rows"]})
    dup_cfg = cleaning.get("duplicates") or {}
    if isinstance(dup_cfg, str):
        dup_cfg = {"action": dup_cfg}
    dup_action = str(dup_cfg.get("action", "flag")).lower()
    if dup_action not in {"flag", "drop_exact"}:
        raise CleaningError("duplicates.action must be 'flag' (default) or 'drop_exact'")
    removed_duplicate_ids: list[int] = []
    if dup_action == "drop_exact" and duplicate_groups:
        drop_local: set[int] = set()
        for g in duplicate_groups:
            keep = g[0]
            for i in g[1:]:
                drop_local.add(i)
                rid = int(rows[i]["__row_id__"])
                removed_duplicate_ids.append(rid)
                changes.append({"row_id": rid, "column": "*", "action": "drop_exact_duplicate",
                                "before": "whole row", "after": None,
                                "rule": f"explicit drop_exact; identical to kept source row {rows[keep]['__row_id__']}"})
        rows = [row for i, row in enumerate(rows) if i not in drop_local]

    # Outlier screening. It flags only; values and membership remain unchanged.
    out_cfg = cleaning.get("outliers") or []
    if isinstance(out_cfg, str):
        out_cfg = {"columns": [out_cfg]}
    if isinstance(out_cfg, list):
        out_cfg = {"columns": out_cfg}
    if not isinstance(out_cfg, dict):
        raise CleaningError("cleaning.outliers must be a list of columns or an object")
    if out_cfg.get("columns") in (None, "numeric", "auto"):
        out_cols = list(dict.fromkeys(numeric_candidates or []))
    else:
        out_cols = [str(x) for x in out_cfg.get("columns") or []]
    method = str(out_cfg.get("method", "iqr")).lower()
    group_by = out_cfg.get("group_by")
    if group_by is not None and group_by not in columns:
        raise CleaningError(f"outlier group_by column {group_by!r} is not in the table")
    outlier_screens: list[dict[str, Any]] = []
    outlier_flags: list[dict[str, Any]] = []
    for col in out_cols:
        if col not in columns:
            raise CleaningError(f"outlier column {col!r} is not in the table")
        screen = _numeric_screen(rows, col, method=method, group_by=group_by)
        outlier_screens.append({k: v for k, v in screen.items() if k != "flags"})
        outlier_flags.extend(screen["flags"])

    quality = {
        "n_rows_raw": len(raw_rows),
        "n_rows_clean": len(rows),
        "n_columns": len(columns),
        "columns": columns,
        "missing_by_column_raw": missing_before,
        "missing_by_column_clean": missing_after,
        "declared_missing_codes": cleaning.get("missing_codes") or [],
        "missing_codes_by_column": cleaning.get("missing_codes_by_column") or {},
        "changed_cells_to_null": changed_cells,
        "duplicate_groups": duplicate_records,
        "duplicates_flagged_count": sum(len(g) - 1 for g in duplicate_groups),
        "duplicate_rows_flagged": flagged_duplicate_ids,
        "duplicates_action": dup_action,
        "duplicate_rows_dropped": removed_duplicate_ids,
        "outlier_screening": outlier_screens,
        "outlier_flags_count": len(outlier_flags),
        "outlier_action": "flag_only_never_dropped_or_winsorized",
        "n_changes": len(changes),
        "rules_applied": [
            {"rule": "missing-code normalization", "parameters": {"global_codes": cleaning.get("missing_codes") or [],
                                                                     "per_column": cleaning.get("missing_codes_by_column") or {}},
             "effect": "declared codes and empty cells become null; all other values retained verbatim"},
            {"rule": "exact duplicate screening", "parameters": {"action": dup_action},
             "effect": "flag only by default; drop_exact removes later copies with a change record"},
            {"rule": "outlier screening", "parameters": {"method": method, "columns": out_cols, "group_by": group_by},
             "effect": "flag only; no truncation, winsorization, replacement or deletion"},
        ],
        "warnings": [],
    }
    if removed_duplicate_ids:
        quality["warnings"].append(
            f"{len(removed_duplicate_ids)} exact duplicate rows were removed by explicit plan action; retained-row analyses exclude them"
        )
    quality["missingness_note"] = (
        "Missing numeric observations are removed pair-wise or list-wise only within the affected figure and are counted there."
    )
    return {"columns": columns, "rows": rows, "changes": changes, "outlier_flags": outlier_flags,
            "data_quality": quality, "raw_table_sha256": raw.get("table_sha256")}
