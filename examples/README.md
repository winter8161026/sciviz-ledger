# 最小调用示例（全部合成，非正式案例）

**重要：** `SCIVIZ-EXAMPLE-001` 的 37 行全部由确定性伪随机数生成。它不是真实科研数据，不是组织方固定案例，不是预制答案或官方得分。`example_result_excerpt.json` 首行 `_notice` 明确写明这一点；示例的 `output_contract` 也标了 `example_only:true`。

本目录用于让读者/Agent 直接看懂输入、调用、实际图注与输出结构。它是**可执行的最小工作示例**，不是正式测试输入。

## 文件

| 文件 | 说明 |
|---|---|
| `example_case.json` | 合成 37 行表格，含声明缺失码 `NA`、null、完全重复行、保留的极端值，内嵌在 `records`；`output_contract` 仅示例。 |
| `example_plan.json` | `sciviz-plan/1`：三张聚焦图（分组箱线+点、分组散点+OLS/相关、Pearson 相关热图）；600 dpi，SVG/PDF/PNG 主题；显式清洗规则。 |
| `figures/fig1_group_box.svg` | 实际示例输出：箱线+点，显示组 n、自动门控的 Kruskal–Wallis/效应（只按合成数据）。 |
| `figures/fig2_scatter.svg` | 实际示例输出：点按 hue 着色+形状，组内 OLS/相关与 pooled 描述。 |
| `figures/fig3_corr.svg` | 实际示例输出：下三角相关热图，固定色域 −1..1，每格 r，BH 星号，成对 n 范围脚注。 |
| `example_captions.md` | 上述示例运行的同源自动图注。 |
| `example_report_excerpt.md` | 从示例 `report.md` 摘的文本节选（状态、n、图注、图内标注）；不是完整报告。 |
| `example_result_excerpt.json` | 从实际 `result.json` 截取的**示意输出**（关键字段/部分统计）；不是正式结果或分数。 |

本提交只收文本，故示例只附 SVG（XML 文本）、Markdown、JSON；完整运行生成的二进制 PNG/PDF、所有审计 JSON/CSV 与 manifest 保留在作者工作区、不随提交打包。示例 SVG 的 `viewBox` 物理大小为180mm×125mm（fig1/2）或180×115mm（fig3，按变量数自动）；与模板主题一致。

## 重跑示例（在包根目录）

```bash
PY="${PYTHON:-python3}"
SKILL_DIR="$(pwd)"
$PY "$SKILL_DIR/scripts/sciviz.py" inspect "$SKILL_DIR/examples/example_case.json" --out /tmp/example_inspection.json
$PY "$SKILL_DIR/scripts/sciviz.py" recommend "$SKILL_DIR/examples/example_case.json" --out /tmp/example_recommendation.json
$PY "$SKILL_DIR/scripts/sciviz.py" run "$SKILL_DIR/examples/example_case.json" \
  --plan "$SKILL_DIR/examples/example_plan.json" --out /tmp/sciviz-example-out --work /tmp/sciviz-example-work
$PY "$SKILL_DIR/scripts/sciviz.py" check /tmp/sciviz-example-out/result.json
```

在有 Matplotlib 的本地验证中应得 `status:"complete"`、3/3 图、**28/28** 自检；若环境只有标准库，后备会写三张真实 SVG，但请求的 PDF/PNG 缺失会如实为 `partial`（不要伪称完整全格式）。默认建议安装可选依赖（见根 `requirements-optional.txt` / `README.md`）。

## 自动计划示例（1.1.0，同样是合成数据）

`example_task.md` 是一段**合成**题面；`example_auto_plan.json` 是 `plan` 对它生成的计划（`planner` 块记录了识别到的请求、导出提示、字段与不支持的小提琴图）。复现：

```bash
$PY "$SKILL_DIR/scripts/sciviz.py" plan "$SKILL_DIR/examples/example_case.json" --task "$SKILL_DIR/examples/example_task.md" --out /tmp/example_auto_plan.json
$PY "$SKILL_DIR/scripts/sciviz.py" auto "$SKILL_DIR/examples/example_case.json" --task "$SKILL_DIR/examples/example_task.md" --out /tmp/sciviz-auto-out --work /tmp/sciviz-auto-work
```

`auto` 输出的 `result.json` 会多出题面点名的 `key_findings`、`statistics` 顶层字段（由真实结果填充），并在 `code/` 下给出每图重绘脚本。

## 如何照此写自己的正式计划

1. 在真正运行环境先 `inspect /input/case.json --out /app/work/sciviz_inspection.json`，不要照抄这里的合成列名 `group/x1/...`。 
2. 把 `example_plan.json.case_id` 换成实际 case ID，把 `data.x/y/columns/hue` 换成实际列名，`labels`/`caption` 用实际数据字典中的单位/语义；题目要求否则删掉不必要的图。 
3. 只把实际声明的缺失码放入 `cleaning.missing_codes`。`outliers` 只标记、默认不去除；重复若不能删保持 `flag`。 
4. 按合同/最终答复要求核对 `result.json.contract_alignment`（1.1.0 起合同/题面点名字段会自动由真实结果填充，`unfilled` 中的键用 `extra_result` 补）；最后目视看导出的每张 PNG，再 `check`。 

完整字段/默认见 `../references/plan_schema.md`；选择理由见 `../references/chart_selection.md`。
