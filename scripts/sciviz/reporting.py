"""Render the same structured result into reviewer-friendly text companions."""
from __future__ import annotations

from typing import Any


def _md_escape(value: Any) -> str:
    return str(value).replace("|", "\\|").replace("\n", " ")


def _num(v: Any) -> str:
    if v is None:
        return "NA"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, float):
        if v.is_integer():
            return str(int(v))
        return f"{v:.4g}"
    return str(v)


def build_captions_md(result: dict[str, Any]) -> str:
    lines = [f"# Figure captions — {result.get('case_id', 'unknown case')}", "",
             "Each caption below is self-contained and is bound to the structured result and exported files.", ""]
    for cap in result.get("captions") or []:
        fid = cap.get("figure_id")
        fig = next((f for f in result.get("figures", []) if f.get("id") == fid), {})
        lines += [f"## Figure {cap.get('figure_number')} — {_md_escape(fig.get('title', fid))}", "",
                  str(cap.get("caption") or ""), "",
                  f"**Alt text:** {cap.get('alt_text') or ''}", "",
                  "**Files:** " + ", ".join(f"`{x.get('path')}`" for x in cap.get("files") or []), ""]
    return "\n".join(lines).rstrip() + "\n"


def build_report_md(result: dict[str, Any]) -> str:
    s = result.get("summary") or {}
    dq = result.get("data_quality") or {}
    lines: list[str] = [
        f"# SciViz Ledger 可复核图表报告 — {result.get('case_id')}", "",
        f"- **运行状态：** `{result.get('status')}`",
        f"- **生成时间（UTC）：** {result.get('generated_at_utc')}",
        f"- **工具：** {result.get('tool', {}).get('name')} {result.get('tool', {}).get('version')}",
        f"- **摘要：** {s.get('headline', '')}", "",
        "> 本报告是数据与成图过程的机器生成账本；它不包含官方隐藏评测得分，也不把相关性解释为因果关系。", "",
        "## 1. 数据口径与质量", "",
        "| 项目 | 数值 |", "|---|---:|",
        f"| 原始行数 | {dq.get('n_rows_raw')} |",
        f"| 清洗后行数 | {dq.get('n_rows_clean')} |",
        f"| 列数 | {dq.get('n_columns')} |",
        f"| 被规则改为 null 的单元格 | {dq.get('changed_cells_to_null')} |",
        f"| 重复记录组数 | {len(dq.get('duplicate_groups') or [])} |",
        f"| 重复筛选中标记的额外行数 | {dq.get('duplicates_flagged_count')} |",
        f"| 重复处理动作 | {dq.get('duplicates_action')} |",
        f"| 按计划实际删除的重复行数 | {len(dq.get('duplicate_rows_dropped') or [])} |",
        f"| IQR/MAD 筛查标记的离群值数 | {dq.get('outlier_flags_count')} |",
        "", "**缺失统计（原始单元格中的 null/空字符串 → 清洗后）：**", "",
        "| 列 | raw 缺失 | clean 缺失 |", "|---|---:|---:|",
    ]
    for c in dq.get("columns") or []:
        lines.append(f"| {_md_escape(c)} | {dq.get('missing_by_column_raw', {}).get(c)} | {dq.get('missing_by_column_clean', {}).get(c)} |")
    lines += ["", "**已声明规则：**", ""]
    for r in result.get("rules_applied") or []:
        lines.append(f"- **{_md_escape(r.get('rule'))}**：`{_md_escape(r.get('parameters'))}` → {_md_escape(r.get('effect'))}")
    lines += ["", "原始值保留在 `raw/raw_snapshot.json`；每个实际改动逐条记录于 `logs/change_log.jsonl`，离群值仅筛标记并记录于 `logs/outlier_flags.jsonl`。", ""]
    if dq.get("outlier_screening"):
        lines += ["**离群值筛查摘要：**", ""]
        for o in dq["outlier_screening"]:
            lines.append(f"- `{_md_escape(o.get('column'))}`，方法 `{o.get('method')}`，标记 {o.get('n_flagged')} 个，分组变量 `{o.get('group_by')}`。")
        lines.append("")
    if result.get("warnings"):
        lines += ["**警告（未静默忽略）：**", ""]
        lines += [f"- {x}" for x in result["warnings"]]
        lines.append("")
    lines += ["## 2. 图表、图注与证据", ""]
    figs = result.get("figures") or []
    if not figs:
        lines += ["本次运行没有生成图件，状态为失败或部分完成；见 `errors`。", ""]
    for i, f in enumerate(figs):
        lines += [f"### Figure {f.get('figure_number', i + 1)} — {_md_escape(f.get('title', f.get('id')))}", ""]
        if f.get("status") != "rendered":
            lines += [f"**未完成。** `{f.get('error')}`", ""]
            continue
        lines += [str(f.get("caption", "")), ""]
        ann = str(f.get("annotation") or "").strip()
        if ann:
            lines += ["**图内统计标注（与 `result.json` 中同一对象）：**", "", "```text", ann, "```", ""]
        lines += [f"**Alt text:** {f.get('alt_text')}", "",
                  f"**统计证据 JSON Pointer：** `/figures/{i}/statistics`；**编码映射：** `/figures/{i}/encoding_map`。", ""]
        pf = f.get("primary_file")
        if pf:
            lines += [f"![Figure {f.get('figure_number', i + 1)} preview]({pf})", ""]
        lines += ["**导出文件：** " + ", ".join(f"`{x.get('path')}` ({x.get('bytes')} bytes)" for x in f.get("files") or []), "",
                  "**绘图数值表：** " + ", ".join(f"`{x.get('path')}` ({x.get('rows')} 行)" for x in f.get("data_tables") or []), ""]
        if f.get("warnings"):
            lines += ["**该图警告：**", ""] + [f"- {w}" for w in f["warnings"]] + [""]
    lines += ["## 3. 数值主张与证据指针", ""]
    for c in result.get("claims") or []:
        lines.append(f"- **{c.get('claim_id')}**：{c.get('text')}  ↳ `{', '.join(c.get('evidence_pointers') or [])}`")
    lines += ["", "## 4. 不确定性、适用范围与限制", ""]
    lines += [f"- {x}" for x in result.get("limitations") or []]
    u = result.get("uncertainty") or {}
    lines += ["", f"- 因果状态：`{u.get('causal_status')}`。",
              f"- 多重比较：{u.get('multiple_comparisons')}", ""]
    rep = result.get("reproducibility") or {}
    lines += ["## 5. 复现与文件完整性", "",
              f"- **重跑入口：** `{rep.get('command')}`",
              f"- **case SHA-256：** `{rep.get('case_sha256')}`",
              f"- **plan SHA-256：** `{rep.get('plan_sha256')}`",
              f"- **raw snapshot SHA-256：** `{rep.get('raw_snapshot_sha256')}`",
              f"- **原始表内容 SHA-256：** `{rep.get('raw_table_sha256')}`",
              f"- **清洗表内容 SHA-256：** `{rep.get('cleaned_table_sha256')}`",
              f"- **运行环境：** `{rep.get('runtime')}`",
              f"- **随机性说明：** {rep.get('randomness')}",
              "- **文件校验：** 所有输出文件的内容 SHA-256 在 `manifest.json`；`result.json` 内 `artifacts` 列出除自身和清单外的文件。", ""]
    ch = result.get("self_checks") or {}
    lines += ["## 6. 自检", "",
              f"**{ch.get('passed_count', 0)}/{ch.get('total', 0)} 项通过；`all_passed = {ch.get('all_passed')}`。**", ""]
    if ch.get("failed"):
        for f in ch["failed"]:
            lines.append(f"- FAIL `{f.get('id')}`：{f.get('detail')}")
    else:
        lines.append("所有机器自检通过；人工可读性审阅仍应由运行 Agent 查看导出的 PNG/SVG 后记录。")
    lines += ["", "## 7. 输出合同对齐", "",
              f"- 状态：`{result.get('contract_alignment', {}).get('status')}`",
              f"- 合同位置：`{result.get('contract_alignment', {}).get('contract_location')}`",
              f"- 说明：{result.get('contract_alignment', {}).get('note')}", ""]
    return "\n".join(lines).rstrip() + "\n"
