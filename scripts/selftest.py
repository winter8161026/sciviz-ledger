#!/usr/bin/env python3
"""Self-test for SciViz Ledger using only generated synthetic data.

Run from any directory:
    python scripts/selftest.py
    python scripts/selftest.py --report /tmp/sciviz-selftest-report.json

The always-run suite uses the standard-library SVG fallback. If Matplotlib is
importable, an additional full SVG/PDF/PNG publication-export test is run.
These are local engineering checks, not official benchmark scores.
"""
from __future__ import annotations

import sys
sys.dont_write_bytecode = True

import argparse
import importlib.util
import json
import math
import os
import random
import shutil
import tempfile
import traceback
import uuid
import xml.etree.ElementTree as ET
from datetime import date, timedelta
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from sciviz import theme as th
from sciviz import numeric as nm
from sciviz.charts import prepare_figure, ChartError
from sciviz.cleaning import clean_table
from sciviz.engine import PlanError, resolve_json_pointer, run_analysis, verify_result
from sciviz.formatting import fmt_p_phrase
from sciviz.recommend import recommend
from sciviz.sources import inspect_case, load_source, raw_table_sha256, read_json, sha256_file


class Counter:
    def __init__(self) -> None:
        self.checks: list[dict[str, object]] = []
        self.skipped: list[dict[str, str]] = []

    def check(self, cid: str, condition: object, detail: object = "") -> None:
        self.checks.append({"id": cid, "passed": bool(condition), "detail": str(detail)[:500]})

    def skip(self, cid: str, reason: str) -> None:
        self.skipped.append({"id": cid, "reason": reason})


def make_fixture(root: Path) -> tuple[Path, Path, dict]:
    root.mkdir(parents=True, exist_ok=True)
    rng = random.Random(9562)
    rows = []
    start = date(2025, 1, 1)
    groups = ["Control", "DrugA", "DrugB"]
    cats = ["Low", "Mid", "High"]
    for i in range(36):
        g = groups[i % 3]
        x1 = 2 + rng.gauss(0, 1)
        x2 = 0.55 * x1 + rng.gauss(0, 0.75) + i * 0.012
        x3 = -0.25 * x1 + rng.gauss(0, 0.4)
        y = 5 + (0.6 if g == "DrugA" else -0.9 if g == "DrugB" else 0) + 1.6 * x1 + 0.3 * x2 + rng.gauss(0, 1)
        rows.append({
            "__synthetic__": "SELFTEST ONLY; not scientific data",
            "sample_id": f"S{i+1:03d}", "group": g,
            "category": cats[((i // 3) + (i % 3)) % 3],
            "status": "Yes" if ((i // 3) + (i % 3)) % 2 == 0 else "No",
            "x1": round(x1, 4), "x2": None if i == 4 else ("NA" if i == 7 else round(x2, 4)),
            "x3": round(x3, 4), "y": round(y, 4),
            "date": (start + timedelta(days=i)).isoformat(),
        })
    rows[5]["y"] = 21.75
    rows[10]["x3"] = None
    rows.append(dict(rows[0]))
    case = {"case_id": "SELFTEST-SYNTHETIC-ONLY", "disclaimer": "Synthetic generated fixture. Not an official case.",
            "records": rows, "output_contract": {"local_selftest": True, "case_id": "SELFTEST-SYNTHETIC-ONLY"}}
    common_theme = {"width_mm": 180, "dpi": 300, "formats": ["svg"], "palette": "okabe_ito", "font_min_pt": 7}
    plan = {
        "schema": "sciviz-plan/1", "case_id": "SELFTEST-SYNTHETIC-ONLY", "source": "auto",
        "headline": "Synthetic selftest only.", "theme": common_theme,
        "cleaning": {"missing_codes": ["NA"], "duplicates": {"action": "flag"},
                     "outliers": {"columns": "auto", "method": "iqr"}, "numeric": ["x1", "x2", "x3", "y"]},
        "figures": [
            {"id": "t_group", "kind": "group_comparison", "title": "Synthetic group comparison",
             "labels": {"x": "Synthetic group", "y": "Synthetic outcome (a.u.)"},
             "data": {"x": "group", "y": "y"}, "aesthetics": {"mark": "box_strip"},
             "statistics": {"test": "auto", "posthoc": "holm"}},
            {"id": "t_scatter", "kind": "scatter", "title": "Synthetic scatter",
             "labels": {"x": "Synthetic x1 (a.u.)", "y": "Synthetic outcome (a.u.)", "hue": "Synthetic group"},
             "data": {"x": "x1", "y": "y", "hue": "group"},
             "statistics": {"regression": True, "by_group": True, "bootstrap_B": 39}},
            {"id": "t_heat", "kind": "correlation_heatmap", "title": "Synthetic correlations",
             "labels": {"x": "Variable", "y": "Variable"},
             "data": {"columns": ["x1", "x2", "x3", "y"], "method": "pearson"},
             "aesthetics": {"triangle": "lower"}, "statistics": {"alpha": 0.05}},
            {"id": "t_hist", "kind": "histogram", "title": "Synthetic histogram",
             "labels": {"x": "Synthetic outcome (a.u.)", "y": "Count", "hue": "Synthetic group"},
             "data": {"x": "y", "hue": "group"}, "aesthetics": {"normalize": "count"}},
            {"id": "t_line", "kind": "line", "title": "Synthetic date sequence",
             "labels": {"x": "Synthetic date", "y": "Synthetic outcome (a.u.)", "hue": "Synthetic group"},
             "data": {"x": "date", "y": "y", "hue": "group"}, "statistics": {"trend": True}},
            {"id": "t_bar", "kind": "bar", "title": "Synthetic grouped counts",
             "labels": {"x": "Synthetic group", "y": "Count", "hue": "Synthetic category"},
             "data": {"x": "group", "hue": "category"}, "statistics": {"aggregate": "count"}},
            {"id": "t_stack", "kind": "stacked_bar", "title": "Synthetic composition",
             "labels": {"x": "Synthetic group", "y": "Within-group proportion", "hue": "Synthetic status"},
             "data": {"x": "group", "hue": "status"}, "aesthetics": {"normalize": "proportion"}},
        ],
        "extra_result": {"selftest_example_marker": "not official"},
    }
    cp = root / "case.json"; pp = root / "plan.json"
    cp.write_text(json.dumps(case, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    pp.write_text(json.dumps(plan, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    (root / "task.md").write_text("synthetic selftest: examine correlations, group differences and distributions; 相关 比较 分布", encoding="utf-8")
    return cp, pp, plan


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run SciViz Ledger synthetic self-tests")
    ap.add_argument("--tmp", default=None, help="parent directory for the temporary test workspace")
    ap.add_argument("--report", default=None, help="write a JSON result report")
    ap.add_argument("--skip-optional", action="store_true", help="skip the Matplotlib branch even if importable")
    args = ap.parse_args(argv)
    # Avoid tempfile.mkdtemp on Windows: some Python 3.12 builds create a
    # mode-restricted directory whose child creation is denied in constrained
    # runners. A uniquely named normal directory inherits the accessible ACL.
    parent = Path(args.tmp).resolve() if args.tmp else Path(tempfile.gettempdir()).resolve()
    parent.mkdir(parents=True, exist_ok=True)
    tmp = parent / ("sciviz-selftest-" + uuid.uuid4().hex[:10])
    tmp.mkdir(parents=True, exist_ok=False)
    c = Counter()
    old_disable = os.environ.get("SCIVIZ_DISABLE_MPL")
    try:
        # --- low-level deterministic checks ---------------------------------
        xs = [1.0, 2.0, 3.0, 4.0, 10.0]
        c.check("numeric_mean", abs(nm.mean(xs) - 4.0) < 1e-12, nm.mean(xs))
        c.check("numeric_type7_median", nm.quantile(xs, 0.5) == 3.0, nm.quantile(xs, 0.5))
        c.check("numeric_pearson_perfect", abs(nm.pearson([1, 2, 3], [2, 4, 6]) - 1.0) < 1e-12)
        c.check("numeric_t_p_known_range", 0.0 < nm.t_two_sided_p(2.0, 10) < 0.1, nm.t_two_sided_p(2.0, 10))
        c.check("p_phrase_lt", fmt_p_phrase(0.0001) == "p < 0.001", fmt_p_phrase(0.0001))
        c.check("p_phrase_eq", fmt_p_phrase(0.25) == "p = 0.250", fmt_p_phrase(0.25))
        c.check("theme_okabe_names", len(th.OKABE_ITO) == 7 and th.hex_to_rgb(th.OKABE_ITO[0]) == (0, 114, 178))
        try:
            th.normalize_theme({"dpi": 72}); bad_dpi = False
        except th.ThemeError:
            bad_dpi = True
        c.check("theme_rejects_low_dpi", bad_dpi)
        try:
            th.normalize_theme({"formats": ["bmp"]}); bad_fmt = False
        except th.ThemeError:
            bad_fmt = True
        c.check("theme_rejects_nonpublication_format", bad_fmt)
        try:
            th.normalize_theme({"font_min_pt": 3}); bad_pt = False
        except th.ThemeError:
            bad_pt = True
        c.check("theme_rejects_unreadable_font", bad_pt)

        # --- cleaning: only declared changes, flag-only default -------------
        raw = {"columns": ["g", "v"], "rows": [{"g": "A", "v": "1"}, {"g": "A", "v": "NA"},
                                                  {"g": "B", "v": "2"}, {"g": "B", "v": "2"},
                                                  {"g": "B", "v": "100"}, {"g": "C", "v": None}]}
        cr = clean_table(raw, {"cleaning": {"missing_codes": ["NA"], "outliers": {"columns": ["v"], "method": "iqr"}}}, ["v"])
        q = cr["data_quality"]
        c.check("clean_flag_only_keeps_rows", q["n_rows_raw"] == 6 and q["n_rows_clean"] == 6, q["n_rows_clean"])
        c.check("clean_declared_missing_count", q["missing_by_column_raw"]["v"] == 2 and q["missing_by_column_clean"]["v"] == 2,
                q["missing_by_column_clean"]["v"])
        c.check("clean_change_log_declared_na", len(cr["changes"]) == 1 and cr["changes"][0]["row_id"] == 2 and cr["changes"][0]["after"] is None,
                cr["changes"])
        c.check("clean_duplicates_flag_not_deleted", q["duplicates_flagged_count"] == 1 and q["duplicate_rows_dropped"] == [],
                q["duplicates_flagged_count"])
        c.check("clean_outliers_flagged_not_deleted", q["outlier_flags_count"] >= 1 and q["outlier_action"].startswith("flag_only"),
                q["outlier_flags_count"])
        crd = clean_table(raw, {"cleaning": {"missing_codes": ["NA"], "duplicates": {"action": "drop_exact"}, "outliers": {"columns": []}}}, ["v"])
        c.check("drop_exact_only_by_plan", crd["data_quality"]["n_rows_clean"] == 5 and crd["data_quality"]["duplicate_rows_dropped"] == [4],
                crd["data_quality"]["duplicate_rows_dropped"])
        c.check("drop_exact_logged", any(x["action"] == "drop_exact_duplicate" and x["row_id"] == 4 for x in crd["changes"]))
        c.check("drop_exact_does_not_index_removed_rows", crd["data_quality"]["duplicate_rows_flagged"] == [3, 4],
                crd["data_quality"]["duplicate_rows_flagged"])

        # --- inspect, recommend, load CSV and SQLite ------------------------
        c0, p0, plan0 = make_fixture(tmp / "fixture")
        info = inspect_case(c0)
        c.check("inspect_finds_inline_table", any(t.get("path") == "records" and t.get("n_rows") == 37 for t in info.get("candidate_tables", [])),
                [t.get("path") for t in info.get("candidate_tables", [])])
        rec = recommend(c0, tmp / "fixture" / "task.md")
        c.check("recommend_detects_association", "association" in rec.get("task_intents_detected", []), rec.get("task_intents_detected"))
        c.check("recommend_marks_categories", "group" in rec.get("categorical_columns", []) and "date" in rec.get("date_columns", []),
                {"cat": rec.get("categorical_columns"), "date": rec.get("date_columns")})
        c.check("recommend_suggests_multiple_shapes", len({x["kind"] for x in rec.get("suggested_figures", [])}) >= 3,
                sorted({x["kind"] for x in rec.get("suggested_figures", [])}))
        # External CSV and read-only SQLite go through the same loader.
        csvp = tmp / "fixture" / "external.csv"; csvp.write_text("x,y,label\n1,2,A\n2,4,B\n3,6,A\n", encoding="utf-8")
        got_csv = load_source({"records": []}, c0, {"type": "file", "path": "external.csv"})
        c.check("csv_loader_roundtrip", got_csv["columns"] == ["x", "y", "label"] and len(got_csv["rows"]) == 3,
                got_csv["columns"])
        import sqlite3
        dbp = tmp / "fixture" / "test.sqlite"
        con = sqlite3.connect(dbp); con.execute("CREATE TABLE t (a REAL, b TEXT)"); con.executemany("INSERT INTO t VALUES (?,?)", [(1.0, "x"), (2.0, "y")]); con.commit(); con.close()
        got_db = load_source({"records": []}, c0, {"type": "sqlite", "path": "test.sqlite", "table": "t"})
        c.check("sqlite_loader_readonly_provenance", got_db["provenance"].get("read_only") is True and got_db["provenance"].get("sha256") and len(got_db["rows"]) == 2,
                got_db["provenance"].get("query"))
        raw_sqlite = {**got_db, "table_sha256": raw_table_sha256(got_db["columns"], got_db["rows"])}
        c.check("sqlite_content_hash", len(raw_sqlite["table_sha256"]) == 64)

        # --- fallback-only end-to-end, all seven figure kinds ---------------
        os.environ["SCIVIZ_DISABLE_MPL"] = "1"
        out_svg = tmp / "fallback_out"
        res_svg = run_analysis(c0, p0, out_svg, work_path=tmp / "scratch_svg")
        c.check("fallback_status_complete_for_svg_only", res_svg.get("status") == "complete", res_svg.get("status"))
        c.check("fallback_all_seven_rendered", res_svg["summary"]["figures_rendered"] == 7, res_svg["summary"]["figures_rendered"])
        c.check("fallback_self_checks_all_pass", res_svg["self_checks"]["all_passed"], f"{res_svg['self_checks']['passed_count']}/{res_svg['self_checks']['total']}")
        c.check("fallback_uses_svg_backend", all((f.get("export") or {}).get("backend") == "stdlib-svg-fallback" for f in res_svg["figures"]))
        svg_ok = True
        for f in res_svg["figures"]:
            for rec in f["files"]:
                try:
                    ET.parse(out_svg / rec["path"])
                except Exception:
                    svg_ok = False
        c.check("fallback_all_svg_xml_parse", svg_ok)
        vr = verify_result(out_svg / "result.json")
        c.check("fallback_manifest_and_pointer_verify", vr.get("valid") is True, vr.get("errors"))
        c.check("case_id_preserved", res_svg.get("case_id") == "SELFTEST-SYNTHETIC-ONLY", res_svg.get("case_id"))
        c.check("contract_echo_preserved", res_svg.get("output_contract_snapshot") == {"local_selftest": True, "case_id": "SELFTEST-SYNTHETIC-ONLY"},
                res_svg.get("contract_alignment", {}).get("status"))
        c.check("extra_result_merged", res_svg.get("selftest_example_marker") == "not official")
        c.check("claims_pointers_resolve", all(resolve_json_pointer(res_svg, p)[0] for claim in res_svg["claims"] for p in claim["evidence_pointers"]))
        c.check("caption_and_alt_text_nonempty", all(f.get("caption") and f.get("alt_text") for f in res_svg["figures"]))
        c.check("raw_snapshot_preserved", (out_svg / "raw" / "raw_snapshot.json").is_file() and sha256_file(out_svg / "raw" / "raw_snapshot.json") == res_svg["reproducibility"]["raw_snapshot_sha256"])
        c.check("change_log_counts_match", sum(1 for line in (out_svg / "logs" / "change_log.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()) == res_svg["data_quality"]["n_changes"])
        c.check("outlier_flags_jsonl_exists", (out_svg / "logs" / "outlier_flags.jsonl").is_file())
        c.check("figure_data_tables_exist", all((out_svg / t["path"]).is_file() for f in res_svg["figures"] for t in f["data_tables"]))
        # A fallback requested for PDF/PNG must be partial and never fabricate exports.
        pdict = json.loads(p0.read_text(encoding="utf-8"))
        pdict["figures"] = pdict["figures"][:1]
        pdict["theme"]["formats"] = ["svg", "pdf", "png"]
        p_partial = tmp / "fixture" / "plan_partial.json"; p_partial.write_text(json.dumps(pdict), encoding="utf-8")
        rp = run_analysis(c0, p_partial, tmp / "fallback_partial", work_path=tmp / "scratch_partial")
        c.check("fallback_missing_formats_is_partial", rp.get("status") == "partial" and not rp["self_checks"]["all_passed"], rp.get("status"))
        got_formats = [x["format"] for x in rp["figures"][0].get("files", [])]
        c.check("fallback_never_fabricates_png_pdf", got_formats == ["svg"], got_formats)

        # --- optional real Matplotlib SVG/PDF/PNG branch --------------------
        os.environ.pop("SCIVIZ_DISABLE_MPL", None)
        have_mpl = importlib.util.find_spec("matplotlib") is not None
        if have_mpl and not args.skip_optional:
            pdict2 = json.loads(p0.read_text(encoding="utf-8"))
            pdict2["theme"]["formats"] = ["svg", "pdf", "png"]
            p_mpl = tmp / "fixture" / "plan_mpl.json"; p_mpl.write_text(json.dumps(pdict2), encoding="utf-8")
            rm = run_analysis(c0, p_mpl, tmp / "mpl_out", work_path=tmp / "scratch_mpl")
            c.check("mpl_status_complete", rm.get("status") == "complete", rm.get("status"))
            c.check("mpl_all_seven_rendered", rm["summary"]["figures_rendered"] == 7, rm["summary"]["figures_rendered"])
            c.check("mpl_all_self_checks_pass", rm["self_checks"]["all_passed"], f"{rm['self_checks']['passed_count']}/{rm['self_checks']['total']}")
            c.check("mpl_exports_svg_pdf_png", all({x["format"] for x in f["files"]} == {"svg", "pdf", "png"} for f in rm["figures"]))
            c.check("mpl_png_min_300dpi", all(min(((f.get("export") or {}).get("png_info") or {}).get("dpi_metadata") or [0]) >= 299 for f in rm["figures"]))
            c.check("mpl_svg_text_as_paths_configured", all((f.get("export") or {}).get("svg_text_as_paths") is True for f in rm["figures"]))
            c.check("mpl_manifest_verify", verify_result(tmp / "mpl_out" / "result.json").get("valid") is True)
            c.check("mpl_claims_pointers_resolve", all(resolve_json_pointer(rm, p)[0] for claim in rm["claims"] for p in claim["evidence_pointers"]))
            c.check("mpl_group_test_computed", rm["figures"][0]["statistics"]["primary"].get("test") in {"anova", "welch_anova", "kruskal", "student_t", "welch_t", "mann_whitney"},
                    rm["figures"][0]["statistics"]["primary"].get("test"))
            c.check("mpl_scatter_has_correlation_and_fit", "overall_correlation" in rm["figures"][1]["statistics"] and bool(rm["figures"][1]["statistics"].get("regression_fits")))
            c.check("mpl_heatmap_has_symmetric_diagonal", all(rm["figures"][2]["statistics"]["r_matrix"][i][i] == 1.0 for i in range(4)))
            c.check("mpl_bar_zero_baseline", all(isinstance(b.get("value"), (int, float)) or b.get("value") is None for b in rm["figures"][5]["statistics"]["bars"]))
            c.check("mpl_stacked_sums_one", all(abs(sum(s["value"] for s in rm["figures"][6]["statistics"]["segments"] if s["x"] == x) - 1.0) < 1e-9 for x in ["Control", "DrugA", "DrugB"]))
        else:
            c.skip("mpl_full_export_branch", "matplotlib not importable or --skip-optional")

        # --- 1.1.0: task-text planner, one-command path, code export, baseline proxy ---
        from sciviz.baseline import png_dpi, run_comparison
        from sciviz.charts import prepare_figure as _prepare
        from sciviz.planner import build_plan, column_unit, label_for, parse_task
        c.check("planner_unit_from_column_suffix", column_unit("cement_kg_m3") == "kg/m³" and column_unit("compressive_strength_mpa") == "MPa" and column_unit("species") is None,
                (column_unit("cement_kg_m3"), column_unit("compressive_strength_mpa")))
        c.check("planner_label_with_unit", label_for("petal_length_cm") == ("Petal Length (cm)", True), label_for("petal_length_cm"))
        c.check("planner_label_without_unit_invents_none", label_for("flavanoids") == ("Flavanoids", False), label_for("flavanoids"))
        pt = parse_task("Plot compressive strength against cement with a scatter plot.\nCompare y by group with box plots and pairwise comparisons (Holm).\nExport PNG at 300 dpi and PDF at single column width (90 mm). `result.json` must contain `key_findings` and `statistics`. Do not remove outliers. Also provide a violin plot.",
                        ["cement_kg_m3", "compressive_strength_mpa", "group", "y"])
        c.check("planner_export_hints", pt["dpi"] == 300 and pt["formats"] == ["png", "pdf"] and pt["width_mm"] == 90.0, (pt["dpi"], pt["formats"], pt["width_mm"]))
        c.check("planner_fields_only_on_json_lines", pt["fields"] == ["key_findings", "statistics"], pt["fields"])
        c.check("planner_negated_outlier_removal_not_requested", pt["outlier_removal_requested"] is False)
        c.check("planner_unsupported_violin_detected", any(u["feature"] == "violin_plot" for u in pt["unsupported"]), pt["unsupported"])
        task_11 = (tmp / "fixture" / "task_v11.md")
        task_11.write_text("1. Plot y against x1 with a scatter plot coloured by group, with a regression line.\n"
                           "2. Compare y across groups with box plots and pairwise comparisons (Holm adjustment).\n"
                           "3. Draw a histogram of x2.\n"
                           "4. Export PNG at 300 dpi and PDF at single column width (90 mm).\n"
                           "5. `result.json` must contain `key_findings` and `statistics`.\n"
                           "6. Do not remove outliers. 7. Provide a violin plot.", encoding="utf-8")
        plan_11 = build_plan(c0, task_11, max_figures=4)
        kinds_11 = [f["kind"] for f in plan_11["figures"]]
        c.check("planner_follows_requested_kinds", kinds_11 == ["scatter", "group_comparison", "histogram"], kinds_11)
        sc_11 = plan_11["figures"][0]
        c.check("planner_scatter_y_against_x_with_hue", sc_11["data"] == {"x": "x1", "y": "y", "hue": "group"} and sc_11["statistics"].get("regression") is True, sc_11["data"])
        gc_11 = plan_11["figures"][1]
        c.check("planner_group_posthoc_holm_from_later_sentence", gc_11["data"] == {"x": "group", "y": "y"} and gc_11["statistics"].get("posthoc") == "holm", gc_11)
        c.check("planner_theme_from_task", plan_11["theme"] == {"width_mm": 90.0, "formats": ["png", "pdf"], "dpi": 300}, plan_11["theme"])
        lim_11 = " ".join(plan_11["limitations"])
        c.check("planner_limitations_honest", "violin_plot" in lim_11 and "asks to remove outliers" not in lim_11, lim_11[:200])
        c.check("planner_contract_fields_from_task", plan_11["contract_fields"] == ["key_findings", "statistics"], plan_11["contract_fields"])
        p_11 = tmp / "fixture" / "plan_v11.json"
        p_11.write_text(json.dumps(plan_11, ensure_ascii=False, indent=2), encoding="utf-8")
        out_11 = tmp / "auto_out"
        have_mpl_early = importlib.util.find_spec("matplotlib") is not None  # run_analysis ignores --skip-optional
        r_11 = run_analysis(c0, p_11, out_11, work_path=tmp / "scratch_auto")
        expected_status = "complete" if have_mpl_early else "partial"  # task asks PNG+PDF: stdlib fallback cannot provide them
        c.check("auto_run_status_matches_backend", r_11.get("status") == expected_status and (r_11["self_checks"]["all_passed"] if have_mpl_early else all(str(x.get("id", "")).endswith("requested_exports_present") for x in r_11["self_checks"]["failed"])),
                (r_11.get("status"), r_11["self_checks"].get("failed")))
        c.check("auto_contract_autofill_from_real_results", r_11.get("key_findings", {}).get("claims") and r_11["contract_alignment"]["autofill"]["filled"].get("key_findings") == "/summary"
                and r_11["contract_alignment"]["autofill"]["filled"].get("statistics") == "/statistical_results" and r_11.get("statistics") == r_11.get("statistical_results"),
                r_11["contract_alignment"]["autofill"])
        c.check("auto_unmappable_contract_key_reported", [u["key"] for u in r_11["contract_alignment"]["autofill"]["unfilled"]] == ["local_selftest"], r_11["contract_alignment"]["autofill"]["unfilled"])
        from sciviz.engine import RESERVED_TOP_LEVEL
        c.check("auto_reserved_fields_not_overwritten", not (set(r_11["contract_alignment"]["autofill"]["filled"]) & RESERVED_TOP_LEVEL) and isinstance(r_11.get("figures"), list))
        code_files_11 = r_11["reproducibility"]["code_files"]
        c.check("code_export_one_script_per_figure", sorted(Path(x).name for x in code_files_11 if x.endswith(".py") and "reproduce" not in x) == sorted(f"{f['id']}.py" for f in r_11["figures"]))
        compile_ok = True
        for x in code_files_11:
            if x.endswith(".py"):
                try:
                    compile((out_11 / x).read_text(encoding="utf-8"), x, "exec")
                except SyntaxError:
                    compile_ok = False
        c.check("code_export_scripts_compile", compile_ok)
        c.check("code_export_in_manifest", all(any(a["path"] == x for a in r_11["artifacts"]) for x in code_files_11))
        # Aggregated line marks (mean per x with SD error bars) come from the same prepared object.
        rows_fixture = json.loads((out_11 / "cleaned" / "cleaned.json").read_text(encoding="utf-8"))
        prep_line = _prepare({"id": "agg", "kind": "line", "data": {"x": "x3", "y": "y"}, "statistics": {"aggregate": "mean", "error_bar": "sd"}}, rows_fixture["rows"], rows_fixture["columns"])
        c.check("line_aggregation_reduces_points_with_defined_error_bars", 0 < len(prep_line["plot_rows"]) < prep_line["stats"]["n_plotted"] and all(r["err"] is not None or r["n_source_rows"] == 1 for r in prep_line["plot_rows"]) and "standard deviation" in prep_line["caption_auto"],
                (len(prep_line["plot_rows"]), prep_line["stats"]["n_plotted"]))
        have_mpl_cmp = importlib.util.find_spec("matplotlib") is not None and not args.skip_optional
        if have_mpl_cmp:
            cmp_dir = tmp / "compare_out"
            cmp = run_comparison(c0, p_11, cmp_dir, work_dir=tmp / "scratch_cmp", skill_out=out_11)
            items = {i["id"]: i for i in cmp["items"]}
            c.check("baseline_proxy_raster_is_low_res", not items["publication_export"]["baseline"]["pass"] and items["publication_export"]["skill"]["pass"], items["publication_export"])
            c.check("baseline_proxy_no_caption_stats_provenance", not any(items[k]["baseline"]["pass"] for k in ("caption_with_n_and_interval_definition", "statistics_reported", "provenance_hashes_and_cleaning_log")))
            c.check("skill_passes_legend_and_caption_items", items["legend_for_multiple_series"]["skill"]["pass"] and items["caption_with_n_and_interval_definition"]["skill"]["pass"], (items["legend_for_multiple_series"], items["caption_with_n_and_interval_definition"]))
            c.check("fair_items_equal_on_both_sides", items["zero_baseline_for_count_bars"]["skill"]["pass"] and items["zero_baseline_for_count_bars"]["baseline"]["pass"])
            c.check("comparison_reports_not_claimed", len(cmp["not_claimed"]) >= 2 and cmp["skill"]["items_passed"] > cmp["baseline"]["items_passed"], (cmp["skill"]["items_passed"], cmp["baseline"]["items_passed"]))
            base_pngs = [cmp_dir / "baseline" / w["file"] for w in cmp["baseline"]["files"] if w.get("file")]
            c.check("png_phys_chunk_parser", bool(base_pngs) and all((png_dpi(p) or [0])[0] < 300 for p in base_pngs), [png_dpi(p) for p in base_pngs[:1]])
        else:
            c.skip("baseline_proxy_comparison", "matplotlib not importable or --skip-optional")

        # --- explicit failure paths -----------------------------------------
        try:
            bad = {"schema": "sciviz-plan/1", "figures": [{"id": "x", "kind": "pie"}]}
            from sciviz.engine import validate_plan
            validate_plan(bad); raised = False
        except PlanError:
            raised = True
        c.check("error_unsupported_kind_rejected", raised)
        try:
            prepare_figure({"id": "x", "kind": "histogram", "data": {"x": "absent"}}, [{"__row_id__": 1}], ["__row_id__", "a"])
            raised2 = False
        except ChartError:
            raised2 = True
        c.check("error_missing_column_rejected", raised2)
    except Exception:
        c.check("selftest_harness_completed_without_exception", False, traceback.format_exc())
    finally:
        if old_disable is None:
            os.environ.pop("SCIVIZ_DISABLE_MPL", None)
        else:
            os.environ["SCIVIZ_DISABLE_MPL"] = old_disable
    passed = sum(1 for x in c.checks if x["passed"])
    summary = {"suite": "SciViz Ledger local synthetic selftest", "official": False,
               "passed": passed, "total": len(c.checks), "failed": len(c.checks) - passed,
               "skipped": c.skipped, "checks": c.checks,
               "note": "Counts are local engineering self-tests, not official benchmark scores."}
    if args.report:
        rp = Path(args.report); rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    for item in c.checks:
        print(("PASS " if item["passed"] else "FAIL ") + str(item["id"]) + ("" if item["passed"] else " :: " + str(item["detail"])))
    for item in c.skipped:
        print("SKIP " + item["id"] + " :: " + item["reason"])
    print(json.dumps({"passed": passed, "failed": len(c.checks) - passed, "total": len(c.checks),
                      "skipped": [s["id"] for s in c.skipped], "report": args.report,
                      "note": "local synthetic engineering checks only; no official score"}, ensure_ascii=False))
    try:
        shutil.rmtree(tmp)
    except Exception:
        pass
    return 0 if passed == len(c.checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
