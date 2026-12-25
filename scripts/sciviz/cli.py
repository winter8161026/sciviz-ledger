"""Command-line interface for SciViz Ledger."""
from __future__ import annotations

import argparse
import json
import os
import sys
import traceback
from pathlib import Path
from typing import Any

from . import VERSION
from .charts import ChartError
from .cleaning import CleaningError
from .engine import PlanError, _sqlite_tables, run_analysis, verify_result
from .render_mpl import RenderError
from .sources import SourceError, inspect_case, read_json, sanitize_json, sha256_file
from .theme import ThemeError


def _json_print(obj: Any) -> None:
    print(json.dumps(sanitize_json(obj), ensure_ascii=False, indent=2))


def _write_json_file(path: str | Path, obj: Any) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(sanitize_json(obj), ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def cmd_inspect(args: argparse.Namespace) -> int:
    info = inspect_case(args.case)
    base = Path(args.case).resolve().parent
    adjacent = []
    for p in sorted(base.iterdir()):
        if p.is_file():
            rec: dict[str, Any] = {"name": p.name, "bytes": p.stat().st_size, "suffix": p.suffix.lower()}
            if p.suffix.lower() in {".sqlite", ".sqlite3", ".db"}:
                rec["sqlite_tables"] = _sqlite_tables(p)
            adjacent.append(rec)
    info["adjacent_files"] = adjacent
    if args.out:
        _write_json_file(args.out, info)
        compact = {
            "status": "ok", "inspection": str(Path(args.out).resolve()),
            "top_level_keys": info.get("top_level_keys"),
            "candidate_tables": [
                {"path": t.get("path"), "shape": t.get("shape") or [t.get("n_rows"), t.get("n_cols")],
                 "columns": [x.get("name") for x in t.get("columns_profile", [])] or t.get("columns"),
                 "sample_rows": t.get("sample_rows", [])[:1]}
                for t in info.get("candidate_tables", [])
            ],
            "candidate_files": info.get("candidate_files", []),
            "adjacent_files": adjacent,
            "instruction_like_fields": [{"path": x.get("path"), "chars": x.get("chars")} for x in info.get("instruction_like_fields", [])],
            "notes": info.get("notes", []),
        }
        _json_print(compact)
    else:
        _json_print(info)
    return 0


def cmd_run(args: argparse.Namespace) -> int:
    try:
        result = run_analysis(args.case, args.plan, args.out, overwrite=args.overwrite, work_path=args.work)
    except (PlanError, SourceError, CleaningError, ThemeError, ChartError, RenderError, KeyError, ValueError) as exc:
        if os.environ.get("SCIVIZ_DEBUG"):
            traceback.print_exc()
        print(json.dumps({"status": "error", "error_type": type(exc).__name__, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    out = Path(args.out).resolve()
    receipt = {
        "status": result.get("status"), "case_id": result.get("case_id"),
        "result": str(out / "result.json"), "report": str(out / "report.md"),
        "figures_rendered": result.get("summary", {}).get("figures_rendered"),
        "figures_requested": result.get("summary", {}).get("figures_requested"),
        "claims": len(result.get("claims") or []),
        "self_checks_passed": result.get("self_checks", {}).get("passed_count"),
        "self_checks_total": result.get("self_checks", {}).get("total"),
        "warnings": result.get("warnings") or [],
        "errors": result.get("errors") or [],
    }
    _json_print(receipt)
    if result.get("status") == "complete":
        return 0
    if result.get("status") == "partial":
        return 3
    return 4


def cmd_check(args: argparse.Namespace) -> int:
    try:
        report = verify_result(args.result, args.manifest)
    except Exception as exc:
        if os.environ.get("SCIVIZ_DEBUG"):
            traceback.print_exc()
        _json_print({"valid": False, "errors": [f"{type(exc).__name__}: {exc}"]})
        return 2
    _json_print(report)
    return 0 if report.get("valid") else 1


def _plan_receipt(plan: dict[str, Any]) -> dict[str, Any]:
    planner = plan.get("planner") or {}
    return {
        "status": "ok", "case_id": plan.get("case_id"), "figures": [
            {"id": f.get("id"), "kind": f.get("kind"), "data": f.get("data"), "title": f.get("title"),
             "origin": "task request" if f.get("source_line") else "data-shape suggestion"} for f in plan.get("figures", [])],
        "theme": plan.get("theme"), "cleaning": plan.get("cleaning"),
        "requests_unresolved": planner.get("requests_unresolved", []),
        "unsupported_requests": planner.get("unsupported_requests", []),
        "export_hints": planner.get("export_hints"), "limitations": plan.get("limitations", []),
        "planner_notes": planner.get("notes", []),
    }


def cmd_plan(args: argparse.Namespace) -> int:
    from .planner import build_plan
    try:
        plan = build_plan(args.case, args.task, max_figures=args.max_figures, min_figures=args.min_figures)
    except (PlanError, SourceError, CleaningError, ValueError, KeyError, OSError) as exc:
        print(json.dumps({"status": "error", "error_type": type(exc).__name__, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    _write_json_file(args.out, plan)
    receipt = _plan_receipt(plan)
    receipt["plan"] = str(Path(args.out).resolve())
    _json_print(receipt)
    return 0


def cmd_auto(args: argparse.Namespace) -> int:
    """One command for budgeted agents: plan from task text -> run -> verify -> answer receipt."""
    from .planner import build_plan
    out = Path(args.out).resolve()
    work = Path(args.work).resolve() if args.work else (out.parent / (out.name + "_work")).resolve()
    work.mkdir(parents=True, exist_ok=True)
    plan_path = Path(args.plan) if getattr(args, "plan", None) else work / "plan.auto.json"
    try:
        if not getattr(args, "plan", None):
            plan = build_plan(args.case, args.task, max_figures=args.max_figures, min_figures=args.min_figures)
            _write_json_file(plan_path, plan)
        result = run_analysis(args.case, plan_path, out, overwrite=args.overwrite, work_path=work / "run")
        verify = verify_result(out / "result.json")
    except (PlanError, SourceError, CleaningError, ThemeError, ChartError, RenderError, KeyError, ValueError, OSError) as exc:
        if os.environ.get("SCIVIZ_DEBUG"):
            traceback.print_exc()
        print(json.dumps({"status": "error", "error_type": type(exc).__name__, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    alignment = result.get("contract_alignment") or {}
    receipt = {
        "status": result.get("status"), "case_id": result.get("case_id"),
        "result": str(out / "result.json"), "report": str(out / "report.md"),
        "plan_used": str(plan_path),
        "headline": (result.get("summary") or {}).get("headline"),
        "figures": [{"id": f.get("id"), "kind": f.get("kind"), "title": f.get("title"), "status": f.get("status"),
                     "primary_file": f"/".join(Path(out / f["primary_file"]).parts[-2:]) if f.get("primary_file") else None,
                     "caption": f.get("caption")} for f in result.get("figures", [])],
        "self_checks": f"{result.get('self_checks', {}).get('passed_count')}/{result.get('self_checks', {}).get('total')}",
        "verify_valid": verify.get("valid"),
        "contract_autofill": alignment.get("autofill"),
        "code_files": result.get("reproducibility", {}).get("code_files"),
        "warnings": result.get("warnings") or [], "errors": result.get("errors") or [],
        "limitations": result.get("limitations") or [],
        "next_step": "Open each figures/*.png with your image viewer and check labels, units, legend, overlap and readability; then report the figures and statistics to the user.",
    }
    _json_print(receipt)
    if result.get("status") == "complete" and verify.get("valid"):
        return 0
    if result.get("status") in {"complete", "partial"}:
        return 3
    return 4


def cmd_compare(args: argparse.Namespace) -> int:
    from .baseline import run_comparison
    try:
        report = run_comparison(args.case, args.plan, args.out, work_dir=args.work, skill_out=args.skill_out)
    except (PlanError, SourceError, CleaningError, ThemeError, ChartError, RenderError, KeyError, ValueError, OSError) as exc:
        if os.environ.get("SCIVIZ_DEBUG"):
            traceback.print_exc()
        print(json.dumps({"status": "error", "error_type": type(exc).__name__, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    _json_print({"status": "ok", "report": str(Path(args.out).resolve() / "baseline_comparison.json"),
                 "figures_compared": report.get("figures_compared"),
                 "skill_items_passed": f"{report['skill']['items_passed']}/{report['skill']['items_total']}",
                 "baseline_items_passed": f"{report['baseline']['items_passed']}/{report['baseline']['items_total']}",
                 "skill_seconds": report["skill"].get("seconds"), "baseline_seconds": report["baseline"].get("seconds")})
    return 0


def cmd_recommend(args: argparse.Namespace) -> int:
    from .recommend import recommend
    rec = recommend(args.case, args.task)
    if args.out:
        _write_json_file(args.out, rec)
        _json_print({
            "status": "ok", "recommendation": str(Path(args.out).resolve()),
            "source_spec_suggested": rec.get("source_spec_suggested"),
            "table_shape": rec.get("table_shape"),
            "numeric_columns": rec.get("numeric_columns"),
            "categorical_columns": rec.get("categorical_columns"),
            "date_columns": rec.get("date_columns"),
            "task_intents_detected": rec.get("task_intents_detected"),
            "suggested_kinds": [x.get("kind") for x in rec.get("suggested_figures", [])],
        })
    else:
        _json_print(rec)
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="sciviz", description="SciViz Ledger: evidence-bound publication figures with a reproducible ledger")
    p.add_argument("--version", action="version", version=f"SciViz Ledger {VERSION}")
    sub = p.add_subparsers(dest="command", required=True)

    q = sub.add_parser("inspect", help="Find candidate tables/files without executing an analysis")
    q.add_argument("case")
    q.add_argument("--out", help="write the full inspection JSON here and print only a compact receipt")
    q.set_defaults(func=cmd_inspect)

    q = sub.add_parser("run", help="clean data, compute statistics, render figures, and write the full evidence ledger")
    q.add_argument("case")
    q.add_argument("--plan", required=True)
    q.add_argument("--out", required=True)
    q.add_argument("--work", default=None, help="scratch/cache directory (outside deliverables recommended; default OUT/work)")
    q.add_argument("--overwrite", action="store_true", help="replace an existing nonempty output directory")
    q.set_defaults(func=cmd_run)

    q = sub.add_parser("check", help="re-verify a finished result, pointers, figures, tables and manifest hashes")
    q.add_argument("result")
    q.add_argument("--manifest", default=None)
    q.set_defaults(func=cmd_check)

    q = sub.add_parser("recommend", help="suggest defensible chart types from the actual case, data shapes and task keywords")
    q.add_argument("case")
    q.add_argument("--task", default=None, help="task.md path (otherwise sibling task.md is used if present)")
    q.add_argument("--out", default=None)
    q.set_defaults(func=cmd_recommend)

    q = sub.add_parser("plan", help="build an explicit plan from the task text and the actual table (deterministic, no model call)")
    q.add_argument("case")
    q.add_argument("--task", default=None, help="task.md path (otherwise sibling task.md is used if present)")
    q.add_argument("--out", required=True)
    q.add_argument("--max-figures", type=int, default=4)
    q.add_argument("--min-figures", type=int, default=2)
    q.set_defaults(func=cmd_plan)

    q = sub.add_parser("auto", help="one command: plan from task text, run the pipeline, verify, print an answer receipt")
    q.add_argument("case")
    q.add_argument("--task", default=None, help="task.md path (otherwise sibling task.md is used if present)")
    q.add_argument("--plan", default=None, help="use an existing plan instead of the automatic one")
    q.add_argument("--out", required=True)
    q.add_argument("--work", default=None)
    q.add_argument("--max-figures", type=int, default=4)
    q.add_argument("--min-figures", type=int, default=2)
    q.add_argument("--overwrite", action="store_true")
    q.set_defaults(func=cmd_auto)

    q = sub.add_parser("compare", help="same-input baseline proxy (matplotlib defaults) and a rubric-aligned checklist")
    q.add_argument("case")
    q.add_argument("--plan", required=True)
    q.add_argument("--out", required=True)
    q.add_argument("--work", default=None)
    q.add_argument("--skill-out", default=None, help="reuse an existing Skill output directory instead of re-running")
    q.set_defaults(func=cmd_compare)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except BrokenPipeError:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
