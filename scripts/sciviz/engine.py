"""End-to-end orchestration for a SciViz Ledger run."""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import platform
import re
import shutil
import sqlite3
import sys
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from . import numeric as nm
from . import theme as th
from .charts import SUPPORTED_KINDS, ChartError, prepare_figure
from .cleaning import CleaningError, clean_table, to_number
from .render_mpl import RenderError, render_matplotlib
from .sources import (SourceError, _coerce_table, inspect_case, load_source, raw_table_sha256,
                      read_json, resolve_path, sanitize_json, sha256_bytes, sha256_file)


class PlanError(ValueError):
    pass


RESERVED_TOP_LEVEL = {
    "schema_version", "tool", "case_id", "status", "summary", "input",
    "output_contract_snapshot", "contract_alignment", "data_dictionary",
    "data_quality", "rules_applied", "figures", "statistical_results", "captions",
    "claims", "uncertainty", "limitations", "reproducibility", "self_checks",
    "warnings", "errors", "artifacts",
}

FIG_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _json_text(obj: Any) -> str:
    return json.dumps(sanitize_json(obj), ensure_ascii=False, indent=2, allow_nan=False) + "\n"


def _write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_json_text(obj), encoding="utf-8", newline="\n")


def _write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def _cell_text(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, (dict, list, tuple)):
        return json.dumps(sanitize_json(v), ensure_ascii=False, separators=(",", ":"))
    if isinstance(v, float) and not math.isfinite(v):
        return ""
    return str(v)


def _write_csv(path: Path, rows: list[dict[str, Any]], fields: list[str] | None = None) -> list[str]:
    path.parent.mkdir(parents=True, exist_ok=True)
    cols: list[str] = list(fields or [])
    if not cols:
        for row in rows:
            for k in row:
                if str(k) not in cols:
                    cols.append(str(k))
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore", restval="")
        w.writeheader()
        for row in rows:
            w.writerow({k: _cell_text(row.get(k)) for k in cols})
    return cols


def _write_jsonl(path: Path, rows: Iterable[Any]) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        for row in rows:
            f.write(json.dumps(sanitize_json(row), ensure_ascii=False, separators=(",", ":"), allow_nan=False) + "\n")
            n += 1
    return n


def _safe_out_root(out: str | Path) -> Path:
    p = Path(out).resolve()
    if p == Path(p.anchor):
        raise PlanError("refusing to use a filesystem root as output directory")
    return p


def validate_plan(plan: Any) -> list[str]:
    warnings: list[str] = []
    if not isinstance(plan, dict):
        raise PlanError("plan must be a JSON object")
    schema = plan.get("schema")
    if schema is None:
        warnings.append("plan.schema omitted; intended value is 'sciviz-plan/1'")
    elif str(schema) not in {"sciviz-plan/1", "sciviz-plan/1.0"}:
        raise PlanError(f"unsupported plan.schema {schema!r}; expected 'sciviz-plan/1'")
    figs = plan.get("figures")
    if not isinstance(figs, list) or not figs:
        raise PlanError("plan.figures must be a nonempty list")
    seen: set[str] = set()
    for i, spec in enumerate(figs):
        if not isinstance(spec, dict):
            raise PlanError(f"plan.figures[{i}] must be an object")
        fid = str(spec.get("id") or "")
        if not FIG_ID_RE.fullmatch(fid):
            raise PlanError(f"plan.figures[{i}].id must match {FIG_ID_RE.pattern}; got {fid!r}")
        if fid in seen:
            raise PlanError(f"duplicate figure id {fid!r}")
        seen.add(fid)
        kind = str(spec.get("kind") or "").lower()
        if kind not in SUPPORTED_KINDS:
            raise PlanError(f"figure {fid!r} has unsupported kind {kind!r}; supported: {sorted(SUPPORTED_KINDS)}")
    if not isinstance(plan.get("theme", {}), dict):
        raise PlanError("plan.theme must be an object")
    if not isinstance(plan.get("cleaning", {}), dict):
        raise PlanError("plan.cleaning must be an object")
    return warnings


def _normalize_source_spec(spec: Any) -> dict[str, Any]:
    if isinstance(spec, str) and spec not in {"auto"}:
        return {"type": "file", "path": spec}
    if not isinstance(spec, dict):
        raise PlanError("plan.source must be 'auto', a file path string, or a source object")
    return dict(spec)


def _sqlite_tables(path: Path) -> list[dict[str, Any]]:
    try:
        con = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
        con.execute("PRAGMA query_only = ON")
        names = [r[0] for r in con.execute(
            "SELECT name FROM sqlite_master WHERE type IN ('table','view') AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        out = []
        for name in names:
            q = '"' + name.replace('"', '""') + '"'
            try:
                n = int(con.execute(f"SELECT COUNT(*) FROM {q}").fetchone()[0])
            except Exception:
                n = None
            out.append({"name": name, "rows": n})
        con.close()
        return out
    except Exception as exc:
        return [{"error": f"{type(exc).__name__}: {exc}"}]


def _auto_source_spec(case: dict[str, Any], case_path: Path) -> tuple[dict[str, Any], dict[str, Any], list[str]]:
    info = inspect_case(case_path)
    notes: list[str] = []
    candidates = sorted(info.get("candidate_tables", []), key=lambda x: (x.get("n_rows", 0) * x.get("n_cols", 0), x.get("n_rows", 0)), reverse=True)
    if candidates:
        best = candidates[0]
        if str(best.get("path", "")).split(".")[-1].lower() in {"question", "instruction", "schema"}:
            pass
        notes.append(f"auto source: largest unambiguous inline table at JSON path {best.get('path')!r} ({best.get('n_rows')} rows x {best.get('n_cols')} cols)")
        if best.get("kind") == "csv_text":
            text = resolve_path(case, best["path"])
            return {"type": "csv_text", "text": text}, info, notes
        return {"type": "case_json", "path": best["path"]}, info, notes
    # Existing files mentioned in the case first, then direct children of the input directory.
    files: list[Path] = []
    base = case_path.parent.resolve()
    for f in info.get("candidate_files", []):
        p = Path(str(f.get("path", "")))
        if not p.is_absolute():
            p = base / p
        if p.is_file():
            files.append(p.resolve())
    if not files:
        for p in sorted(base.iterdir()):
            if p.is_file() and p.resolve() != case_path.resolve():
                files.append(p.resolve())
    supported = {".csv", ".tsv", ".tab", ".txt", ".data", ".json", ".sqlite", ".sqlite3", ".db"}
    files = [p for p in files if p.suffix.lower() in supported]
    # Prefer a SQLite DB or a substantial delimited table; ignore a sibling plan by name.
    files = [p for p in files if "plan" not in p.name.lower() and p.name.lower() != "task.md"]
    if not files:
        raise PlanError("no inline table or supported tabular input file was auto-detected; inspect the case and set plan.source explicitly")
    files.sort(key=lambda p: p.stat().st_size, reverse=True)
    p = files[0]
    rel = os.path.relpath(p, base)
    ext = p.suffix.lower()
    if ext in {".sqlite", ".sqlite3", ".db"}:
        tabs = _sqlite_tables(p)
        valid = [t for t in tabs if t.get("rows") is not None]
        if len(valid) == 1:
            notes.append(f"auto source: only SQLite table {valid[0]['name']!r} in {p.name}")
            return {"type": "sqlite", "path": rel, "table": valid[0]["name"]}, info, notes
        if len(valid) > 1:
            largest = max(valid, key=lambda t: t.get("rows") or 0)
            notes.append(f"auto source: selected largest of {len(valid)} SQLite tables: {largest['name']!r} ({largest['rows']} rows); set plan.source.table to override")
            return {"type": "sqlite", "path": rel, "table": largest["name"]}, info, notes
        raise PlanError(f"SQLite file {p.name} has no usable table; inspect with sqlite3 and set plan.source explicitly")
    if ext == ".json":
        try:
            value = read_json(p)
            got = _coerce_table(value)
        except Exception as exc:
            raise PlanError(f"cannot auto-load JSON file {p.name}: {exc}") from exc
        if got is None:
            raise PlanError(f"JSON file {p.name} does not have an unambiguous root table; explicit file/JSON handling is required")
        notes.append(f"auto source: JSON table file {p.name}")
        return {"type": "file", "path": rel}, info, notes
    notes.append(f"auto source: largest supported text table {p.name}; delimiter will be sniffed")
    return {"type": "file", "path": rel}, info, notes


def _numeric_role_columns(figures: list[dict[str, Any]]) -> list[str]:
    cols: list[str] = []

    def add(x: Any) -> None:
        if isinstance(x, str) and x and x not in cols:
            cols.append(x)

    for spec in figures:
        kind = str(spec.get("kind", "")).lower()
        d = spec.get("data") or {}
        if kind == "group_comparison":
            add(d.get("y"))
        elif kind == "scatter":
            add(d.get("x")); add(d.get("y"))
        elif kind == "correlation_heatmap":
            for c in d.get("columns") or d.get("variables") or []:
                add(c)
        elif kind == "histogram":
            add(d.get("x"))
        elif kind == "line":
            add(d.get("y"))
            if str(d.get("x_type", "auto")).lower() == "numeric":
                add(d.get("x"))
        elif kind == "bar":
            add(d.get("y"))
    return cols


def _coerce_audit(rows: list[dict[str, Any]], columns: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for c in columns:
        n = 0
        missing = 0
        bad: list[dict[str, Any]] = []
        for r in rows:
            v = r.get(c)
            if v is None:
                missing += 1
                continue
            try:
                to_number(v)
                n += 1
            except (ValueError, TypeError) as exc:
                bad.append({"row_id": r.get("__row_id__"), "value": v, "reason": str(exc)})
        out[c] = {"n_numeric_ok": n, "n_null": missing, "n_non_numeric": len(bad),
                  "non_numeric_examples": bad[:20],
                  "policy": "No invalid/non-numeric value is silently imputed; affected figure rows are excluded and counted."}
    return out


def _write_figure_tables(out: Path, prep: dict[str, Any], spec: dict[str, Any]) -> list[dict[str, Any]]:
    fid = str(prep["id"])
    kind = prep["kind"]
    tables: list[dict[str, Any]] = []

    def add(name: str, rows: list[dict[str, Any]], fields: list[str] | None = None) -> None:
        path = out / "data" / f"{fid}_{name}.csv"
        cols = _write_csv(path, rows, fields)
        tables.append({"name": name, "path": f"data/{fid}_{name}.csv", "rows": len(rows),
                       "columns": cols, "bytes": path.stat().st_size, "sha256": sha256_file(path)})

    if kind == "group_comparison":
        add("plotted", prep["plot_rows"])
        add("summary", prep["summary_rows"])
        if prep["stats"].get("pairwise"):
            prs = [{k: v for k, v in x.items() if k not in {"result", "annotation"}} for x in prep["stats"]["pairwise"]]
            add("pairwise", prs)
    elif kind == "scatter":
        add("plotted", prep["plot_rows"], ["__row_id__", "x", "y", "group"])
        fits = [{k: v for k, v in f.items() if k != "result"} for f in prep["stats"]["regression_fits"]]
        add("regression_fits", fits)
    elif kind == "correlation_heatmap":
        pairs = [{k: v for k, v in p.items() if k != "result"} for p in prep["stats"]["pairs"]]
        add("pairs", pairs)
    elif kind == "histogram":
        add("plotted", prep["plot_rows"])
        add("bins", prep["bin_rows"])
    elif kind == "line":
        add("plotted", prep["plot_rows"])
        add("trend", prep["trend_rows"])
    elif kind == "bar":
        add("bars", prep["plot_rows"])
    elif kind == "stacked_bar":
        add("segments", prep["plot_rows"])
    return tables


def _encoding_map(prep: dict[str, Any], local_theme: dict[str, Any]) -> dict[str, Any]:
    kind = prep["kind"]
    styles = [th.series_style(i, local_theme) for i in range(max(1, int(prep.get("n_series", 1))))]
    if kind == "group_comparison":
        return {"x_position": "categorical group label on x axis", "y_position": prep["labels"].get("y"),
                "mark": prep.get("mark"), "groups_in_order": [g["label"] for g in prep["groups"]],
                "group_to_style": {g["label"]: styles[i] for i, g in enumerate(prep["groups"])},
                "error_bar": prep["stats"].get("effect_bar")}
    if kind == "scatter":
        return {"x_position": prep["labels"].get("x"), "y_position": prep["labels"].get("y"),
                "each_mark": "exactly one complete source row (__row_id__ in plotted table)",
                "group_to_style": {g: styles[i] for i, g in enumerate(prep["levels"])},
                "regression_lines": [{"group": f["group"], "from_x": f["x_min"], "to_x": f["x_max"],
                                       "origin": "OLS coefficients in statistics.regression_fits"} for f in prep["stats"].get("regression_fits", [])]}
    if kind == "correlation_heatmap":
        return {"row": "variable i", "column": "variable j", "colour_and_text": "pairwise same r_matrix entry",
                "colour_domain": [-1, 1], "masked_upper_triangle_if": prep.get("triangle"),
                "asterisk": "BH q_value_bh < alpha; exact q in q_value_bh matrix"}
    if kind == "histogram":
        return {"x_position": prep["labels"].get("x"), "bin_edges": prep["bin_edges"],
                "bar_height": "counts" if prep["normalize"] == "count" else "probability density",
                "groups_in_order": [s["label"] for s in prep["series"]],
                "group_to_style": {s["label"]: styles[i] for i, s in enumerate(prep["series"])}}
    if kind == "line":
        agg = (prep.get("stats") or {}).get("aggregation")
        return {"x_position": prep["labels"].get("x"), "y_position": prep["labels"].get("y"),
                "x_scale": "UTC date" if prep.get("x_is_date") else "numeric",
                "series_in_order": [s["label"] for s in prep["series"]],
                "series_to_style": {s["label"]: styles[i] for i, s in enumerate(prep["series"])},
                "line_order": "ascending x, ties by source row id",
                "aggregation": ({"method": agg["method"], "n_points": agg["n_points"], "error_bar": agg.get("error_bar"),
                                 "each_mark": f"{agg['method']} of n_source_rows source rows (ids in the plotted table)"}
                                if agg else {"method": "none", "each_mark": "exactly one complete source row (__row_id__ in plotted table)"})}
    if kind == "bar":
        return {"x_position": "category", "y_position": prep["labels"].get("y"),
                "bar_height": prep["aggregate"], "grouped_by": prep["labels"].get("hue"),
                "hue_levels": prep["hue_levels"], "error_bar": prep["stats"].get("error_bar_definition"),
                "hue_to_style": {str(h): styles[i] for i, h in enumerate(prep["hue_levels"])}}
    return {"stacking_order": prep["hue_levels"], "bottom_to_top": "segments sorted in hue_levels order",
            "height": prep["stats"].get("normalize"), "x": prep["labels"].get("x"),
            "hue_to_style": {h: styles[i] for i, h in enumerate(prep["hue_levels"])}}


def _stat_p_values(obj: Any, path: str = "") -> list[tuple[str, Any]]:
    out: list[tuple[str, Any]] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, (dict, list)):
                out.extend(_stat_p_values(v, path + "/" + str(k)))
            elif str(k).lower() in {"p_value", "p_value_two_sided", "p_value_slope", "p_value_raw",
                                    "p_value_holm", "q_value_bh", "f_p_value", "p_value_holm"} and v is not None:
                if isinstance(v, (int, float)):
                    out.append((path + "/" + str(k), v))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            out.extend(_stat_p_values(v, path + "/" + str(i)))
    return out


def _all_artifacts(out: Path, exclude: set[str]) -> list[dict[str, Any]]:
    arts: list[dict[str, Any]] = []
    for p in sorted(out.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(out).as_posix()
        if rel in exclude:
            continue
        arts.append({"path": rel, "bytes": p.stat().st_size, "sha256": sha256_file(p)})
    return arts


def _claim_pointer_for(kind: str, index: int) -> str:
    return {
        "group_comparison": f"/figures/{index}/statistics/primary",
        "scatter": f"/figures/{index}/statistics/overall_correlation",
        "correlation_heatmap": f"/figures/{index}/statistics/pairs",
        "histogram": f"/figures/{index}/statistics/descriptives_by_group",
        "line": f"/figures/{index}/statistics/series_summary",
        "bar": f"/figures/{index}/statistics/bars",
        "stacked_bar": f"/figures/{index}/statistics/segments",
    }.get(kind, f"/figures/{index}/statistics")


def _normalize_message_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [str(x) for x in value if str(x).strip()]
    return [str(value)]


def _runtime_versions(renderers: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "numeric_module": "pure-Python fallback" if nm.SCIPY_VERSION is None else f"stdlib + scipy {nm.SCIPY_VERSION} optional paths",
        "scipy": nm.SCIPY_VERSION,
        "numpy": None,
        "matplotlib": None,
    }
    try:
        import numpy
        out["numpy"] = getattr(numpy, "__version__", None)
    except Exception:
        pass
    for r in renderers:
        m = re.match(r"matplotlib\s+([^\s]+)", str(r))
        if m:
            out["matplotlib"] = m.group(1)
    return out


def _package_hashes() -> dict[str, str]:
    pkg = Path(__file__).resolve().parent
    out: dict[str, str] = {}
    for p in sorted(pkg.glob("*.py")):
        out[p.name] = sha256_file(p)
    entry = pkg.parent / "sciviz.py"
    if entry.exists():
        out["sciviz.py(entry)"] = sha256_file(entry)
    return out


def _self_checks(result: dict[str, Any], out: Path, raw_hash: str, figures_spec: list[dict[str, Any]],
                 failures: int, raw_snapshot: dict[str, Any]) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    def add(cid: str, passed: bool, detail: Any) -> None:
        checks.append({"id": cid, "passed": bool(passed), "detail": detail})

    dq = result.get("data_quality", {})
    add("case_id_present", bool(str(result.get("case_id", "")).strip()), result.get("case_id"))
    raw_path = out / "raw" / "raw_snapshot.json"
    add("raw_snapshot_sha256_matches", raw_path.exists() and sha256_file(raw_path) == raw_snapshot.get("snapshot_sha256"),
        {"path": "raw/raw_snapshot.json"})
    # Recompute the source-table content hash from the saved snapshot.
    try:
        saved_raw = read_json(raw_path)
        recomputed = raw_table_sha256(saved_raw["columns"], saved_raw["rows"])
        add("raw_table_hash_recomputed", recomputed == raw_hash, recomputed)
    except Exception as exc:
        add("raw_table_hash_recomputed", False, f"{type(exc).__name__}: {exc}")
    add("cleaning_row_count_consistent",
        dq.get("n_rows_raw", -1) - len(dq.get("duplicate_rows_dropped", [])) == dq.get("n_rows_clean"),
        {"raw": dq.get("n_rows_raw"), "dropped": len(dq.get("duplicate_rows_dropped", [])), "clean": dq.get("n_rows_clean")})
    try:
        nlog = sum(1 for line in (out / "logs" / "change_log.jsonl").read_text(encoding="utf-8").splitlines() if line.strip())
    except Exception:
        nlog = -1
    add("change_log_consistent", nlog == dq.get("n_changes"), {"jsonl_lines": nlog, "data_quality.n_changes": dq.get("n_changes")})
    figs = result.get("figures", [])
    add("all_figures_rendered", failures == 0 and len(figs) == len(figures_spec) and all(f.get("status") == "rendered" for f in figs),
        {"requested": len(figures_spec), "records": len(figs), "failed": failures})
    for idx, f in enumerate(figs):
        fid = str(f.get("id", f"figure_{idx}"))
        if f.get("status") != "rendered":
            add(f"{fid}:render_status", False, f.get("error", "not rendered"))
            continue
        spec = figures_spec[idx] if idx < len(figures_spec) else {}
        requested = [str(x).lower() for x in (spec.get("export", {}).get("formats") or spec.get("formats") or result.get("theme_used", {}).get("formats") or ["svg", "pdf", "png"])]
        got = [x.get("format") for x in f.get("files", [])]
        add(f"{fid}:requested_exports_present", set(requested) == set(got), {"requested": requested, "produced": got})
        add(f"{fid}:export_hashes_valid", all((out / x["path"]).is_file() and sha256_file(out / x["path"]) == x["sha256"] for x in f.get("files", [])),
            len(f.get("files", [])))
        png_info = (f.get("export") or {}).get("png_info") or {}
        if "png" in got:
            dpi_meta = png_info.get("dpi_metadata") or [0]
            add(f"{fid}:png_300dpi_or_more", min(dpi_meta or [0]) >= 299.0, png_info)
        add(f"{fid}:caption_and_axes_present", bool(f.get("caption")) and bool(f.get("labels", {}).get("x")) and bool(f.get("labels", {}).get("y")),
            {"caption_chars": len(str(f.get("caption", ""))), "labels": f.get("labels")})
        tables = f.get("data_tables") or []
        valid_tables = bool(tables) and all((out / t["path"]).is_file() and sha256_file(out / t["path"]) == t["sha256"] for t in tables)
        add(f"{fid}:plotted_data_tables_exist_and_hash", valid_tables, [t["path"] for t in tables])
        pvals = _stat_p_values(f.get("statistics"))
        add(f"{fid}:reported_p_and_q_in_range", all(isinstance(v, (int, float)) and 0.0 <= float(v) <= 1.0 + 1e-12 for _, v in pvals),
            {"checked": len(pvals), "path": f"/figures/{idx}/statistics"})
    # Claims evidence pointers must be real JSON Pointers into this result.
    unresolved: list[str] = []
    for c in result.get("claims", []):
        for ptr in c.get("evidence_pointers", []) or []:
            ok, _ = resolve_json_pointer(result, ptr)
            if not ok:
                unresolved.append(f"{c.get('claim_id')}:{ptr}")
    add("claim_evidence_pointers_resolve", not unresolved, unresolved[:20])
    # Secret-like strings must not leak into a run result. Only patterns, never echo values.
    result_text = _json_text(result)
    secret_hits = bool(re.search(r"\basp_[A-Za-z0-9]{16,}\b", result_text)) or bool(re.search(r"\bsk-[A-Za-z0-9_-]{16,}\b", result_text))
    add("result_contains_no_obvious_api_token", not secret_hits, "pattern scan only")
    # JSON-serializable finite numbers only.
    try:
        parsed = json.loads(result_text)
        add("result_json_serializable_finite", True, "strict JSON parsed with allow_nan=False producer")
    except Exception as exc:
        add("result_json_serializable_finite", False, f"{type(exc).__name__}: {exc}")
    # Contract echo, when present, must be byte-for-value identical after sanitisation.
    if result.get("output_contract_snapshot") is not None:
        add("original_output_contract_echoed", result.get("contract_alignment", {}).get("contract_echoed") is True,
            result.get("contract_alignment", {}).get("contract_location"))
    passed = sum(1 for c in checks if c["passed"])
    return {"total": len(checks), "passed_count": passed, "all_passed": passed == len(checks),
            "failed": [c for c in checks if not c["passed"]], "checks": checks}


def resolve_json_pointer(doc: Any, pointer: str) -> tuple[bool, Any]:
    if pointer == "":
        return True, doc
    if not pointer.startswith("/"):
        return False, None
    cur = doc
    for raw in pointer.split("/")[1:]:
        part = raw.replace("~1", "/").replace("~0", "~")
        try:
            if isinstance(cur, list):
                cur = cur[int(part)]
            elif isinstance(cur, dict):
                cur = cur[part]
            else:
                return False, None
        except (KeyError, IndexError, ValueError, TypeError):
            return False, None
    return True, cur


def run_analysis(case_path: str | Path, plan_path: str | Path, out_path: str | Path,
                 overwrite: bool = False, work_path: str | Path | None = None) -> dict[str, Any]:
    case_file = Path(case_path).resolve()
    plan_file = Path(plan_path).resolve()
    out = _safe_out_root(out_path)
    if not case_file.is_file():
        raise SourceError(f"case file not found: {case_file}")
    if not plan_file.is_file():
        raise PlanError(f"plan file not found: {plan_file}")
    if out.exists() and any(out.iterdir()) and not overwrite:
        raise PlanError(f"output directory is not empty: {out}; use a fresh directory or pass --overwrite explicitly")
    if out.exists() and overwrite:
        shutil.rmtree(out)
    out.mkdir(parents=True, exist_ok=True)
    # Keep cache files outside the deliverable directory when --work is omitted.
    work = Path(work_path).resolve() if work_path else (out.parent / (out.name + "_work")).resolve()
    work.mkdir(parents=True, exist_ok=True)
    for d in ("figures", "data", "raw", "cleaned", "logs", "qa"):
        (out / d).mkdir(parents=True, exist_ok=True)
    events: list[dict[str, Any]] = []

    def event(stage: str, **kw: Any) -> None:
        events.append({"time_utc": utc_now(), "stage": stage, **kw})

    event("run_started", case=str(case_file), plan=str(plan_file), output=str(out))
    case = read_json(case_file)
    plan_raw = read_json(plan_file)
    plan = deepcopy(plan_raw)
    if not isinstance(case, dict):
        raise PlanError("the case file must be a JSON object")
    plan_warnings = validate_plan(plan)
    theme_global = th.normalize_theme(plan.get("theme"))
    # Work on a copy so recorded plan.show explicit defaults that were actually used.
    figures_spec: list[dict[str, Any]] = plan["figures"]
    if not isinstance(plan.get("cleaning"), dict):
        plan["cleaning"] = {}
    numeric_roles = _numeric_role_columns(figures_spec)
    explicit_numeric = plan["cleaning"].get("numeric") or []
    numeric_candidates = list(dict.fromkeys([str(x) for x in explicit_numeric] + numeric_roles))
    plan["cleaning"].setdefault("outliers", {"columns": "auto", "method": "iqr"})
    _write_json(out / "logs" / "plan.used.json", plan)
    _write_json(out / "logs" / "case.metadata.json", {k: (v if k not in {"content", "records", "rows", "data"} else {"omitted_from_metadata_copy": True, "type": type(v).__name__}) for k, v in case.items()})
    event("plan_validated", plan_warnings=plan_warnings)

    source_spec = plan.get("source", plan.get("data_source", "auto"))
    notes: list[str] = []
    if (isinstance(source_spec, str) and source_spec == "auto") or source_spec is None:
        source_spec, _info, notes = _auto_source_spec(case, case_file)
    else:
        source_spec = _normalize_source_spec(source_spec)
    event("source_selected", source=source_spec, notes=notes)
    raw = load_source(case, case_file, source_spec)
    columns = list(raw["columns"])
    raw_rows = list(raw["rows"])
    raw_hash = raw_table_sha256(columns, raw_rows)
    raw_snapshot_path = out / "raw" / "raw_snapshot.json"
    raw_snapshot = {"schema": "sciviz-raw-snapshot/1", "columns": columns, "rows": raw_rows,
                    "provenance": raw.get("provenance", {}), "table_sha256": raw_hash,
                    "row_number_base": 1}
    _write_json(raw_snapshot_path, raw_snapshot)
    raw_snapshot["snapshot_sha256"] = sha256_file(raw_snapshot_path)
    _write_json(out / "logs" / "source_provenance.json", raw.get("provenance", {}))
    event("raw_loaded", columns=columns, n_rows=len(raw_rows), table_sha256=raw_hash)

    clean_result = clean_table({"columns": columns, "rows": raw_rows, "table_sha256": raw_hash}, plan, numeric_candidates)
    clean_cols = clean_result["columns"]
    clean_rows = clean_result["rows"]
    dq = clean_result["data_quality"]
    dq["numeric_coercion_audit"] = _coerce_audit(clean_rows, numeric_candidates)
    dq["numeric_candidates_for_screening"] = numeric_candidates
    dq["source_notes"] = notes
    cleaned_columns_with_id = ["__row_id__"] + clean_cols
    cleaned_hash = raw_table_sha256(cleaned_columns_with_id, clean_rows)
    cleaned_csv = out / "cleaned" / "cleaned.csv"
    _write_csv(cleaned_csv, clean_rows, cleaned_columns_with_id)
    cleaned_json = out / "cleaned" / "cleaned.json"
    _write_json(cleaned_json, {"columns": cleaned_columns_with_id, "rows": clean_rows,
                               "table_sha256": cleaned_hash, "raw_table_sha256": raw_hash})
    n_change_lines = _write_jsonl(out / "logs" / "change_log.jsonl", clean_result["changes"])
    _write_jsonl(out / "logs" / "outlier_flags.jsonl", clean_result["outlier_flags"])
    _write_json(out / "qa" / "data_quality.json", dq)
    event("cleaned", raw_rows=len(raw_rows), clean_rows=len(clean_rows), changes=n_change_lines,
          outliers_flagged=dq["outlier_flags_count"])

    case_native_id = case.get("case_id") or case.get("id") or case.get("challenge_id")
    if plan.get("case_id") and case_native_id and str(plan.get("case_id")) != str(case_native_id):
        raise PlanError(f"plan.case_id {plan.get('case_id')!r} does not match the input case identifier {case_native_id!r}")
    case_id = plan.get("case_id") or case_native_id or case_file.stem
    case_id = str(case_id)
    warnings_all: list[str] = list(plan_warnings) + list(dq.get("warnings", []))
    errors: list[dict[str, Any]] = []
    fig_records: list[dict[str, Any]] = []
    captions: list[dict[str, Any]] = []
    failures = 0
    renderers: list[str] = []
    for idx, spec in enumerate(figures_spec):
        fid = str(spec["id"])
        kind = str(spec.get("kind", "")).lower()
        try:
            local_theme = th.normalize_theme(theme_global)
            export = spec.get("export") or {}
            if not isinstance(export, dict):
                raise PlanError("figure.export must be an object")
            for key in ("formats", "width_mm", "height_mm", "dpi", "palette"):
                if key in export:
                    local_theme[key] = export[key]
                if key in spec:
                    local_theme[key] = spec[key]
            # normalize again so per-figure export values are validated too
            local_theme = th.normalize_theme(local_theme)
            prep = prepare_figure(spec, clean_rows, cleaned_columns_with_id)
            prep["panel_label"] = spec.get("panel_label")
            prep["alt_text"] = str(spec.get("alt_text") or prep.get("auto_alt", ""))
            tables = _write_figure_tables(out, prep, spec)
            try:
                render = render_matplotlib(prep, local_theme, out / "figures", list(local_theme["formats"]), work)
            except RenderError as mpl_exc:
                # Salvage the deliverable as an honest, clearly labelled SVG-only vector.
                # Remove any partial exports from the failed backend before fallback.
                for _fmt in local_theme["formats"]:
                    _partial = out / "figures" / f"{fid}.{_fmt}"
                    if _partial.exists():
                        _partial.unlink()
                from .render_svg import render_svg
                render = render_svg(prep, local_theme, out / "figures", list(local_theme["formats"]), work)
                render["warnings"] = [f"Matplotlib publication backend unavailable or failed ({mpl_exc}); used clearly labelled stdlib SVG fallback."] + list(render.get("warnings") or [])
            renderers.append(render["backend"])
            auto_caption = prep["caption_auto"]
            user_caption = str(spec.get("caption") or "").strip()
            caption_prefix = str(spec.get("panel_label") or "").strip()
            caption = f"Figure {idx + 1}." + (f" {caption_prefix}" if caption_prefix else "") + f" {auto_caption}" + (f" {user_caption}" if user_caption else "")
            files = render["files"]
            primary_file = next((x["path"] for x in files if x["format"] == "png"), files[0]["path"] if files else None)
            fig_warnings = list(prep.get("warning_list") or []) + list(render.get("warnings") or [])
            access = th.accessibility_audit(local_theme, max(1, int(prep.get("n_series", 1))), kind)
            record: dict[str, Any] = {
                "id": fid, "figure_number": idx + 1, "kind": kind, "status": "rendered",
                "panel_label": spec.get("panel_label"), "title": prep["title"],
                "caption": caption, "caption_auto": auto_caption, "caption_user": user_caption,
                "alt_text": prep["alt_text"], "labels": prep["labels"],
                "annotation": prep.get("annotation", ""), "files": files, "primary_file": primary_file,
                "data_tables": tables,
                "statistics": sanitize_json(prep.get("stats") or {}),
                "encoding_map": sanitize_json(_encoding_map(prep, local_theme)),
                "accessibility": access,
                "export": {k: v for k, v in render.items() if k != "files"},
                "warnings": fig_warnings,
                "evidence": {"marks_and_annotations_from_same_prepared_data": True,
                             "plotted_source_row_ids_in": [t["path"] for t in tables if t["name"] in {"plotted", "bars", "segments"}]},
            }
            fig_records.append(record)
            captions.append({"figure_id": fid, "figure_number": idx + 1, "caption": caption,
                             "alt_text": prep["alt_text"], "files": files})
            warnings_all.extend(fig_warnings)
            event("figure_rendered", figure_id=fid, kind=kind, files=[x["path"] for x in files],
                  backend=render["backend"])
        except Exception as exc:
            failures += 1
            message = f"{type(exc).__name__}: {exc}"
            errors.append({"figure_id": fid, "kind": kind, "error_type": type(exc).__name__, "message": str(exc)})
            fig_records.append({"id": fid, "figure_number": idx + 1, "kind": kind, "status": "failed",
                                "title": spec.get("title"), "error": message, "warnings": []})
            event("figure_failed", figure_id=fid, kind=kind, error=message)

    # Per-figure re-plot scripts (code/<id>.py) and a whole-case reproduction script.
    theme_used = {k: v for k, v in theme_global.items() if k != "palette"} | {"palette_name": theme_global.get("palette_name")}
    from .codeexport import write_code_exports
    code_files = write_code_exports(out, plan, fig_records, theme_used)
    event("code_exported", files=code_files)

    contract = None
    contract_location = None
    for key in ("output_contract", "outputContract", "submission_contract"):
        if key in case:
            contract, contract_location = case[key], f"case.{key}"
            break
    if contract is None and isinstance(case.get("contract"), dict):
        for key in ("output_contract", "output", "requirements"):
            if key in case["contract"]:
                contract, contract_location = case["contract"][key], f"case.contract.{key}"
                break
    contract_echo = sanitize_json(contract) if contract is not None else None
    contract_hash = None
    if contract is not None:
        contract_hash = sha256_bytes(json.dumps(contract_echo, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8"))
    limitations = _normalize_message_list(plan.get("limitations"))
    auto_limits = [
        "All statistical results are associations in the observed data; the pipeline performs no causal identification.",
        "Cleaning is limited to explicitly declared missing-value codes, optional exact-duplicate dropping, and flag-only outlier screening; it does not impute or winsorize.",
        "Figures and inferences apply only to the supplied table snapshot and declared variable definitions; generalisation is not assumed.",
    ]
    if contract is None:
        auto_limits.append("No machine-readable output_contract was present in the case object; the skill's documented structured schema was used and must be reconciled with the actual task by the analyst if a contract exists elsewhere.")
    if failures:
        auto_limits.append(f"{failures} requested figure(s) failed to render; see errors and partial artifacts.")
    limitations.extend(auto_limits)
    # De-duplicate in stable order.
    limitations = list(dict.fromkeys(limitations))
    env_versions = _runtime_versions(renderers)
    _write_json(out / "qa" / "environment.json", env_versions)
    summary = {
        "headline": plan.get("headline") or f"Rendered {sum(1 for f in fig_records if f.get('status') == 'rendered')} of {len(figures_spec)} requested figures from {len(clean_rows)} cleaned rows.",
        "figures_requested": len(figures_spec), "figures_rendered": sum(1 for f in fig_records if f.get("status") == "rendered"),
        "figure_ids": [f["id"] for f in fig_records], "rows_raw": len(raw_rows), "rows_clean": len(clean_rows),
        "columns": clean_cols, "warnings_count": len(list(dict.fromkeys(warnings_all))),
    }
    structural = {
        "schema_version": th.SCHEMA_RESULT,
        "tool": {"name": "SciViz Ledger", "version": th.VERSION, "schema_plan": th.SCHEMA_PLAN},
        "case_id": case_id,
        "status": "partial",
        "generated_at_utc": utc_now(),
        "summary": summary,
        "input": {"case_file": str(case_file), "case_sha256": sha256_file(case_file),
                  "plan_file": str(plan_file), "plan_sha256": sha256_file(plan_file),
                  "source_spec_used": source_spec, "provenance": raw.get("provenance", {}),
                  "source_table_sha256": raw_hash},
        "output_contract_snapshot": contract_echo,
        "contract_alignment": {
            "contract_location": contract_location, "contract_echoed": contract is not None,
            "contract_sha256": contract_hash, "output_contract_fields_preserved_verbatim": contract is not None,
            "status": "echoed_pending_analyst_reconciliation" if contract is not None else "not_provided_in_case_object",
            "note": "The raw contract is echoed here. Use plan.extra_result for any additional top-level fields required by the actual task, then rerun and verify.",
        },
        "data_dictionary": sanitize_json(plan.get("data_dictionary") or {}),
        "data_quality": sanitize_json(dq),
        "rules_applied": sanitize_json(dq.get("rules_applied") or []),
        "figures": fig_records,
        "statistical_results": {f["id"]: f.get("statistics") for f in fig_records if f.get("status") == "rendered"},
        "captions": captions,
        "claims": [],
        "uncertainty": {
            "default_confidence": 0.95,
            "interpretation": "Statistical uncertainty is reported numerically in each figure's statistics; visual intervals are defined in the caption and are never undefined error bars.",
            "causal_status": "observational_association_only",
            "multiple_comparisons": "Only where stated (pairwise group follow-ups use Holm; correlation heatmap stars use BH q).",
        },
        "limitations": limitations,
        "reproducibility": {
            "command": f"python scripts/sciviz.py run {json.dumps(str(case_file))} --plan {json.dumps(str(plan_file))} --out {json.dumps(str(out))}",
            "working_directory": str(Path.cwd()),
            "case_sha256": sha256_file(case_file), "plan_sha256": sha256_file(plan_file),
            "raw_snapshot_sha256": raw_snapshot["snapshot_sha256"], "raw_table_sha256": raw_hash,
            "cleaned_table_sha256": cleaned_hash, "cleaned_csv_sha256": sha256_file(cleaned_csv),
            "source_code_sha256": _package_hashes(),
            "runtime": env_versions, "randomness": "No Monte Carlo is used for the main plot marks. Jitter is deterministic from figure id; any optional bootstrap is seeded by the statistics procedure.",
        },
        "warnings": list(dict.fromkeys(warnings_all)),
        "errors": errors,
        "theme_used": sanitize_json(theme_used),
    }
    # Contract-specific top-level fields can be supplied by the analyst without overwriting ledger fields.
    extra = plan.get("extra_result") or plan.get("result_extensions") or {}
    if extra:
        if not isinstance(extra, dict):
            raise PlanError("plan.extra_result must be an object")
        conflicts = sorted(set(extra) & RESERVED_TOP_LEVEL)
        if conflicts:
            raise PlanError(f"plan.extra_result cannot overwrite reserved ledger fields: {conflicts}")
        structural.update(sanitize_json(extra))
        structural["contract_alignment"]["extra_result_keys_applied"] = sorted(extra)
    structural["reproducibility"]["code_files"] = code_files
    # Automatic factual claims, each pointing to the JSON object that produced its annotation.
    claims: list[dict[str, Any]] = [{
        "claim_id": "data-001", "kind": "data_inventory",
        "text": f"The source snapshot has {len(raw_rows)} rows and {len(clean_cols)} columns; {len(clean_rows)} rows remain after declared cleaning.",
        "evidence_pointers": ["/data_quality/n_rows_raw", "/data_quality/n_rows_clean"],
    }]
    for ci, f in enumerate(fig_records):
        if f.get("status") != "rendered":
            continue
        ann = str(f.get("annotation") or "").strip()
        text = ann.splitlines()[0] if ann else str(f.get("caption_auto") or f.get("title") or "").split(".")[0]
        claims.append({"claim_id": f"figure-{ci + 1:03d}", "kind": "figure_bound_result",
                       "text": text, "figure_id": f["id"],
                       "evidence_pointers": [_claim_pointer_for(f["kind"], ci), f"/figures/{ci}/caption"]})
    user_claims = plan.get("claims") or []
    if isinstance(user_claims, list):
        for j, c in enumerate(user_claims):
            if isinstance(c, str):
                claims.append({"claim_id": f"analyst-{j + 1:03d}", "kind": "analyst_statement", "text": c,
                               "evidence_pointers": ["/figures"]})
            elif isinstance(c, dict) and c.get("text"):
                claims.append({"claim_id": str(c.get("claim_id") or f"analyst-{j + 1:03d}"),
                               "kind": "analyst_statement", "text": str(c["text"]),
                               "evidence_pointers": list(c.get("evidence_pointers") or c.get("evidence") or ["/figures"])})
    structural["claims"] = claims
    # Automatic fill of contract-named fields from real results (never from guesses);
    # runs after claims exist so summary-like fields carry the final claim texts.
    structural["contract_alignment"]["autofill"] = _contract_autofill(contract, structural, code_files, plan.get("contract_fields"))
    # Add files generated so far except result/manifest. Then self-check before publication.
    pre_artifacts = _all_artifacts(out, {"result.json", "manifest.json"})
    structural["artifacts"] = pre_artifacts
    checks = _self_checks(structural, out, raw_hash, figures_spec, failures, raw_snapshot)
    structural["self_checks"] = checks
    rendered_count = sum(1 for f in fig_records if f.get("status") == "rendered")
    if rendered_count == 0:
        structural["status"] = "failed"
    elif checks["all_passed"] and failures == 0:
        structural["status"] = "complete"
    else:
        structural["status"] = "partial"
    # Write companions (text) before scanning final artifact list.
    # Lazy import avoids circular module import at load.
    from .reporting import build_captions_md, build_report_md
    captions_md = build_captions_md(structural)
    report_md = build_report_md(structural)
    _write_text(out / "captions.md", captions_md)
    _write_json(out / "captions.json", captions)
    _write_json(out / "claims.json", structural["claims"])
    _write_text(out / "report.md", report_md)
    _write_json(out / "qa" / "self_checks.json", checks)
    event("report_written")
    # Artifact list now includes reports and QA files. Do not include result/manifest (manifest includes result).
    structural["artifacts"] = _all_artifacts(out, {"result.json", "manifest.json"})
    # Report text is deterministic from a version without manifest hashes; no cycle.
    result_path = out / "result.json"
    _write_json(result_path, structural)
    # The run log is itself an artifact; write it before freezing the artifact list.
    events.append({"time_utc": utc_now(), "stage": "run_finished", "status": structural["status"]})
    _write_jsonl(out / "logs" / "run_events.jsonl", events)
    structural["artifacts"] = _all_artifacts(out, {"result.json", "manifest.json"})
    _write_json(result_path, structural)
    manifest = {"schema": "sciviz-manifest/1", "generated_at_utc": utc_now(),
                "hash_algorithm": "sha256", "excludes": ["manifest.json (cannot contain its own hash)"],
                "files": _all_artifacts(out, {"manifest.json"})}
    _write_json(out / "manifest.json", manifest)
    return structural


def _norm_key(key: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(key).lower())


def _contract_autofill(contract: Any, structural: dict[str, Any], code_files: list[str], extra_keys: list[str] | None = None) -> dict[str, Any]:
    """Fill contract-named top-level fields with real results; report what stayed unfilled."""
    report: dict[str, Any] = {"filled": {}, "unfilled": [], "note": "Values come only from computed results; a key that no rule can satisfy is listed as unfilled for plan.extra_result."}
    if isinstance(contract, dict):
        keys = [k for k in contract.keys() if isinstance(k, str)]
    elif isinstance(contract, list):
        keys = [k for k in contract if isinstance(k, str)]
    else:
        keys = []
        if not extra_keys:
            report["note"] = "No machine-readable output contract (object or list of field names) was found in the case; nothing to autofill."
            return report
    for k in extra_keys or []:
        if isinstance(k, str) and k not in keys:
            keys.append(k)
    report["keys_considered"] = list(keys)
    figures_compact = [{"id": f["id"], "kind": f.get("kind"), "title": f.get("title"), "caption": f.get("caption"),
                        "primary_file": f.get("primary_file"), "files": [x["path"] for x in f.get("files", [])],
                        "statistics": f.get("statistics")} for f in structural.get("figures", []) if f.get("status") == "rendered"]
    tables = [t["path"] for f in structural.get("figures", []) for t in f.get("data_tables", [])]
    for key in keys:
        nk = _norm_key(key)
        if key in structural or key in RESERVED_TOP_LEVEL or nk in {_norm_key(r) for r in RESERVED_TOP_LEVEL}:
            continue  # already a real top-level field of the ledger
        value: Any = None
        source = None
        if "figure" in nk or "plot" in nk or "chart" in nk or "image" in nk or "panel" in nk or "graph" in nk:
            value, source = figures_compact, "/figures"
        elif "caption" in nk or "legend" in nk or "description" in nk or "alttext" in nk or "alt" in nk:
            value, source = structural.get("captions"), "/captions"
        elif "statistic" in nk or "stats" in nk or nk in {"test", "tests", "testresults", "pvalue", "pvalues", "effectsize", "anova", "regression", "correlation", "correlations"}:
            value, source = structural.get("statistical_results"), "/statistical_results"
        elif "reproduc" in nk or "provenance" in nk or "code" in nk or "script" in nk or nk in {"hashes", "hash", "source", "sources", "version", "versions", "environment"}:
            value, source = {"command": structural["reproducibility"]["command"], "case_sha256": structural["reproducibility"]["case_sha256"],
                             "plan_sha256": structural["reproducibility"]["plan_sha256"], "cleaned_table_sha256": structural["reproducibility"]["cleaned_table_sha256"],
                             "code_files": code_files, "manifest": "manifest.json", "runtime": structural["reproducibility"].get("runtime")}, "/reproducibility"
        elif "quality" in nk or "clean" in nk or "missing" in nk or "outlier" in nk or "duplicate" in nk or "dataquality" in nk:
            value, source = structural.get("data_quality"), "/data_quality"
        elif "limit" in nk or "caveat" in nk or "uncertain" in nk or "assumption" in nk:
            value, source = {"limitations": structural.get("limitations"), "uncertainty": structural.get("uncertainty")}, "/limitations"
        elif "finding" in nk or "answer" in nk or "conclusion" in nk or "summary" in nk or "result" in nk or "headline" in nk or "claim" in nk:
            value, source = {"headline": structural["summary"]["headline"], "claims": [c["text"] for c in structural.get("claims", [])],
                             "figures": [f["id"] for f in figures_compact], "status": structural.get("status")}, "/summary"
        elif "warning" in nk or "error" in nk or "issue" in nk or "exception" in nk:
            value, source = {"warnings": structural.get("warnings"), "errors": structural.get("errors")}, "/warnings"
        elif "datatable" in nk or "tables" in nk or "csv" in nk or nk == "data":
            value, source = tables, "/figures"
        elif "row" in nk or "sample" in nk or nk in {"n", "count", "countrows", "nrows", "samplesize"}:
            value, source = {"rows_raw": structural["summary"]["rows_raw"], "rows_clean": structural["summary"]["rows_clean"], "columns": structural["summary"]["columns"]}, "/summary"
        elif "status" in nk or "state" in nk or "complete" in nk or "success" in nk:
            value, source = structural.get("status"), "/status"
        elif "case" in nk or "identifier" in nk or "id" == nk:
            value, source = structural.get("case_id"), "/case_id"
        if value is None:
            report["unfilled"].append({"key": key, "hint": "no automatic rule maps this contract field to a computed result; provide it via plan.extra_result if the task requires it"})
            continue
        structural[key] = sanitize_json(value)
        report["filled"][key] = source
    return report


def verify_result(result_path: str | Path, manifest_path: str | Path | None = None) -> dict[str, Any]:
    """Check JSON validity, self-check ledger, referenced artifacts and manifest hashes."""
    rp = Path(result_path).resolve()
    mp = Path(manifest_path).resolve() if manifest_path else rp.parent / "manifest.json"
    errors: list[str] = []
    try:
        res = read_json(rp)
    except Exception as exc:
        return {"valid": False, "errors": [f"cannot read result.json: {type(exc).__name__}: {exc}"], "warnings": []}
    if res.get("case_id") is None or str(res.get("case_id", "")).strip() == "":
        errors.append("case_id missing")
    if not isinstance(res.get("figures"), list) or not res.get("figures"):
        errors.append("figures list missing or empty")
    checks = res.get("self_checks") or {}
    if not checks.get("all_passed"):
        errors.append("self_checks.all_passed is not true: " + ", ".join(x.get("id", "?") for x in checks.get("failed", [])))
    for i, f in enumerate(res.get("figures") or []):
        if f.get("status") != "rendered":
            errors.append(f"figure {f.get('id', i)!r} is not rendered")
        for rec in f.get("files", []):
            p = rp.parent / rec.get("path", "")
            if not p.is_file():
                errors.append(f"missing figure file {rec.get('path')}")
            elif sha256_file(p) != rec.get("sha256"):
                errors.append(f"sha256 mismatch for {rec.get('path')}")
        for rec in f.get("data_tables", []):
            p = rp.parent / rec.get("path", "")
            if not p.is_file():
                errors.append(f"missing data table {rec.get('path')}")
            elif sha256_file(p) != rec.get("sha256"):
                errors.append(f"sha256 mismatch for {rec.get('path')}")
    for c in res.get("claims") or []:
        for ptr in c.get("evidence_pointers") or []:
            ok, _ = resolve_json_pointer(res, ptr)
            if not ok:
                errors.append(f"unresolved evidence pointer {c.get('claim_id')}: {ptr}")
    manifest_checked = 0
    if not mp.is_file():
        errors.append("manifest.json missing")
    else:
        try:
            man = read_json(mp)
            listed = {}
            for rec in man.get("files", []):
                rel = rec.get("path", "")
                listed[rel] = rec
                p = rp.parent / rel
                manifest_checked += 1
                if not p.is_file():
                    errors.append(f"manifest missing file {rel}")
                elif sha256_file(p) != rec.get("sha256"):
                    errors.append(f"manifest sha256 mismatch {rel}")
            actual = {p.relative_to(rp.parent).as_posix() for p in rp.parent.rglob("*") if p.is_file() and p.name != "manifest.json"}
            missing_from_manifest = sorted(actual - set(listed))
            if missing_from_manifest:
                errors.append("files not listed in manifest: " + ", ".join(missing_from_manifest[:12]))
        except Exception as exc:
            errors.append(f"manifest unreadable: {type(exc).__name__}: {exc}")
    status = res.get("status")
    if status not in {"complete", "partial", "failed"}:
        errors.append(f"unexpected status {status!r}")
    return {"valid": not errors, "status": status, "case_id": res.get("case_id"),
            "figures": len(res.get("figures") or []), "claims": len(res.get("claims") or []),
            "manifest_files_checked": manifest_checked, "errors": errors,
            "warnings": res.get("warnings") or []}
