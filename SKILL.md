---
name: sciviz-ledger
description: "Evidence-bound scientific figure authoring. Use for research tables or SQLite data when the task asks for defensible chart choice, statistical annotation, publication exports, reproducible figures, captions, or a structured result with provenance. One command (auto) turns task text plus the table into SVG/PDF/PNG figures, captions, per-figure re-plot code, result.json, raw/clean snapshots, change logs and self-checks."
---

# SciViz Ledger — 从科研数据表到可复核的发表级图件

版本 **1.1.0**（`sciviz-evidence-ledger/1.0`，计划格式 `sciviz-plan/1`）。只使用文本资源；无需安装本 Skill。核心能力是可复跑的数据 → 统计 → 图件 → 证据账本流水线，而不是预先写好的案例答案。1.1.0 新增**一条命令的自动路径**（`auto`：按题面文字生成计划、出图、校验并给出答复回执）、每张图的**重绘脚本**（`code/<id>.py`）、合同字段的**自动填充**、Holm 校正两两比较的**显著性括号**、折线图的**重复 x 聚合**，以及与 matplotlib 默认出图的**同输入对照**（`compare`）。

## 何时使用

当任务要求根据真实科研表格/数据库**实际出图**，或要求图表选择、编码、标注、统计注释、期刊/报告导出、可复算结果时使用。适合连续变量分布、组间比较、相关、散点回归、时间趋势、分类计数/构成及 SQLite 查询数据。

不负责因果识别、实验设计、复杂抽样/聚类/重复测量模型、生存分析、预测外推、自动分类编码或论文润色。遇到这些要求：做当前数据能够支持的图，明确写局限，不要把相关写成因果。

## 必须遵守的硬规则

1. **先读实际输入。** 先读 `/input/task.md`、`/input/case.json` 及其指向的数据/数据字典；实际列名、单位、缺失码、样本数和 `output_contract` 以这些文件为准。不要从“这是 Iris/Wine/Concrete 数据集”推断正式答案，也不要编造未提供的列、单位或结论。
2. **真实出图。** 必须运行脚本生成并检查图件；不能只给绘图建议。交付中同时要有图、代码、图注、数值表和证据。
3. **不静默改数据。** 只把明确声明的缺失码变为 `null`；不改 0、不偷剥单位、不插补、不自动盖帽/删除离群值。重复默认只标记；只有任务明确允许时才用 `drop_exact`；所有改动逐格留在 `change_log.jsonl`。
4. **图上每个数字只能有一个来源。** 本 Skill 从同一个计算对象同时生成统计值、图内标注、CSV 数值表和 `result.json`。不要手改 `result.json` 的统计数字、图注数值或图片来“对齐”；改计划后重跑。
5. **不造结果。** 不把示例、合成数据、本地练习或上一题成绩当正式结果。没有运行的案例就不写它的数值/分数；不伪造 GitHub URL、对照增益或官方分数。
6. **不写凭据。** 不读/复述 API token；不在产物中写账号、密钥或环境变量秘密值。

## 运行路径

平台通常把本文件安装在 `/skills/weekly-skill`。若在别处，令 `SKILL_DIR` 为本 `SKILL.md` 所在目录：

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
PY="${PYTHON:-python3}"
```

若 `python3` 不存在改用 `python`。运行需要 Python ≥3.10；标准库即可走 SVG 后备路径。完整发表导出由 **Matplotlib** 完成（推荐 ≥3.5、已本地验证 3.10.0）；**SciPy**（可选，已验证 1.18.1）增强 Shapiro-Wilk/精确检验等，缺失时自动用文档化后备并记录。无需 pandas/seaborn。

## 工作流程

### 最短路径（默认推荐：一条命令）

当模型请求预算有限（例如 64 次请求 / 900 s）时，先走这条路径；它只需要 2–3 个模型步骤：

```bash
SKILL_DIR="${SKILL_DIR:-/skills/weekly-skill}"
PY="${PYTHON:-python3}"   # 无 python3 时用 python
$PY "$SKILL_DIR/scripts/sciviz.py" auto /input/case.json --task /input/task.md --out /app/output --work /app/work/sciviz
```

`auto` 做四件事，全部基于实际文件：

1. **读题生成计划**（`planner`，无模型调用）：解析 `task.md` 中明确要求的图型（箱线/散点/热图/直方图/折线/柱状/堆叠柱）、提到的列、分组与着色、检验（ANOVA/Welch/t/Mann–Whitney/Kruskal、Pearson/Spearman、回归、两两比较）、误差线含义、导出要求（dpi、PNG/PDF/SVG、单栏/双栏/毫米宽度）、缺失码声明、是否允许删除重复、题面点名的 `result.json` 字段；再按实际列类型与单位后缀生成 `sciviz-plan/1`。题面没有明确要求时才用数据形状建议补足图数。解析不到或不支持的请求（如 violin、饼图、配对检验）写入 `limitations`，不伪造。
2. **运行流水线**：与显式计划路径完全相同的清洗、统计、渲染与证据账本；每张图同时导出 `code/<id>.py`。
3. **独立校验**：`check` 重新验证指针、图表与清单哈希。
4. **打印答复回执**：状态、每张图的标题/文件/图注、自检数、合同字段填充情况、警告、限制，以及"下一步请目视检查 PNG"的提示。退出码 `0`=complete 且校验通过，`3`=partial 或校验未过，`4`=failed，`2`=输入/计划错误。

计划文件保存在 `--work/plan.auto.json`（哈希记入 `result.json`）。需要人工干预时，用 `plan` 子命令只生成计划供审阅修改，再用 `auto --plan` 或 `run` 执行：

```bash
$PY "$SKILL_DIR/scripts/sciviz.py" plan /input/case.json --task /input/task.md --out /app/work/plan.json
# 修改 plan.json 后：
$PY "$SKILL_DIR/scripts/sciviz.py" auto /input/case.json --plan /app/work/plan.json --out /app/output --work /app/work/sciviz
```

`result.json` 的 `contract_alignment.autofill` 记录题面/合同字段是如何由真实结果填充的（`filled` 指向来源 JSON Pointer，`unfilled` 列出无法自动满足的键，需用 `plan.extra_result` 补充）。

### 显式计划路径（需要完全控制选图时）

### 0. 读题并锁定要回答的问题（约 1–2 个模型步骤）

- 读 `/input/task.md` 和 `/input/case.json`。记下：`case_id`、要求交付字段、指定图型/变量/单位、样本口径、导出规格、必须说明的限制。
- 任务可能只要求一个明确问题；**选能直接回答该问题的最小图集**，不要把所有可画的图都画出来。可给每张图 `panel_label`（如 `(a)`、`(b)`）；它们是各自导出的独立图文件，本版不自动拼接多轴组合画布。
- 若有 `output_contract`：逐条读。把所有原始合同字段保留在结果中；合同要求的额外顶层字段用计划的 `extra_result` 提供（见第 5 步），不要覆盖账本保留字段。

### 1. 用 CLI 查清数据形状

```bash
$PY "$SKILL_DIR/scripts/sciviz.py" inspect /input/case.json --out /app/work/sciviz_inspection.json
$PY "$SKILL_DIR/scripts/sciviz.py" recommend /input/case.json --task /input/task.md --out /app/work/sciviz_recommendation.json
```

`inspect` 找内嵌表（`candidate_tables[].path`）和外部文件；对 SQLite 还会列 `sqlite_tables` 及行数。看完再选，不要猜路径。
`recommend` 是**非约束建议**：它按实际列与题型关键词建议图型；最终选图仍要看题目、数据字典和统计假设。它不能替你发明单位或因果结论。
`inspect` 输出表明有多个表时，在计划 `source` 明确 `{"type":"sqlite","path":"...","table":"..."}` 或 `{"type":"case_json","path":"..."}`；不要用元数据表冒充研究表。

### 2. 写一个显式、可重跑的 `plan.json`

把计划保存到 `/app/work/plan.json`。最小结构：

```json
{
  "schema": "sciviz-plan/1",
  "case_id": "<从 /input/case.json 读取，不要编>",
  "source": "auto",
  "theme": {"width_mm": 180, "dpi": 600, "formats": ["svg", "pdf", "png"]},
  "cleaning": {
    "missing_codes": ["<只填题面/数据字典明确声明的缺失码>"],
    "duplicates": {"action": "flag"},
    "outliers": {"columns": "auto", "method": "iqr"}
  },
  "figures": [
    {
      "id": "fig1",
      "kind": "group_comparison",
      "title": "实际变量问题的短标题",
      "caption": "可选补充图注；自动图注会先写出数据驱动的均值/中位数、n、区间/检验定义。",
      "labels": {"x": "分组变量名（单位若适用）", "y": "结果变量名（实际单位）"},
      "data": {"x": "实际分组列", "y": "实际数值列"},
      "aesthetics": {"mark": "box_strip"},
      "statistics": {"test": "auto", "alpha": 0.05}
    }
  ]
}
```

`source:"auto"` 选最大且无歧义的内嵌表，否则选最大支持的外部表格/SQLite 表；实际选择及注意事项会写入 `result.json.input` 与 `data_quality.source_notes`。不确定时按 `inspect` 的输出显式写：

- 内嵌 JSON 表：`"source":{"type":"case_json","path":"records"}`（把 `records` 换成实际候选路径）
- CSV/TSV/JSON 表文件：`"source":{"type":"file","path":"/input/xxx.csv"}`（相对案例目录或绝对路径）
- SQLite：`"source":{"type":"sqlite","path":"/input/xxx.sqlite","table":"实际表名"}`；也可 `sql` 放只读 `SELECT`/`WITH`。

**图型与 `data` 字段（完整选项见 `references/plan_schema.md`）**

| `kind` | 数据结构 | 键选项（默认值见参考） |
|---|---|---|
| `group_comparison` | `x` 分类、`y` 连续；可加 `order` | `aesthetics.mark`: `box_strip`（默认，箱线+全部个体点）、`box`、`bar_mean_ci`；`statistics.test`: `auto`/`welch_t`/`student_t`/`mann_whitney`/`anova`/`welch_anova`/`kruskal`/`none`；`posthoc:"holm"` 仅对三组以上 pairwise 表；`alpha` |
| `scatter` | `x`,`y` 连续；可选 `hue`、`hue_order` | `statistics.correlation`: `auto`/`pearson`/`spearman`；`regression`: 默认 `true`；`by_group`: 有 hue 时默认 `true`；`bootstrap_B`（Spearman CI 重抽样数，默认199）；`alpha` |
| `correlation_heatmap` | `data.columns`: 2–18 个数值列；`method`: `pearson`/`spearman` | `aesthetics.triangle`: `lower`（默认）或 `full`；`statistics.alpha` 控制 BH 星号；相关是成对完整观测，n 可不同 |
| `histogram` | `x` 连续；可选 `hue` | `aesthetics.bins`: `auto`（Freedman–Diaconis）或整数（1–200）；`normalize`: `count`（默认）或 `density`；同图共用 bin 边界 |
| `line` | `x` 数值或 ISO 日期、`y` 连续；可选 `hue` | `data.x_type`: `auto`/`numeric`/`date`；`statistics.trend`: `true` 才输出 OLS 斜率；线只是按 x 升序连接，不是置信带；重复 x 的均值聚合不自动做 |
| `bar` | `x` 分类，`hue` 可选；`y` 可选（有 y 可做均值等，无 y 计数） | `statistics.aggregate`: 无 y 为 `count`（或 `proportion`），有 y 为 `mean`（默认）/`median`/`sum`；计数可 `normalize:"proportion"`（组内占比+Wilson 95% CI）；有 y 的均值自带 95% t 均值 CI，中位数带 IQR |
| `stacked_bar` | `x`,`hue` 分类；每 x 内 hue 构成 | `aesthetics.normalize`: `proportion`（默认）/`count`；没有 y 权重（计数） |

**选图要点：** 分布/组间比较优先箱线+点或直方图；连续关系用散点+OLS（探索性），多个相关用热图概览后再聚焦；时间/顺序用线图；类别计数/比例用零基线柱图；组间绝对比较不用堆叠面积/饼图。不要把无序类别连成线，不要用双 y 轴制造相关，不要截断计数柱的零基线，不要为了显著性删点/改组。
完整规则见 `references/chart_selection.md`。

**清洗字段（只使用有依据的规则）：**

- `missing_codes`: 仅填数据字典明确列出的缺失码（如 `"NA"`、`"?"`）；空串/null 自动视为缺失。不要自己做单位提取或把 0 改缺失。
- `duplicates.action`: `flag`（默认，保留全部行）或 `drop_exact`（只在题面允许时；同组重复只保留首行并逐行留痕）。
- `outliers`: `columns:"auto"` 默认只对图涉及数值列做 IQR 筛选；也可 `{"columns":["..."],"method":"mad","group_by":"..."}`。它只标记、永不删除/缩尾；被标记值保留在主图，`result.json` 有列表与阈值。
- `numeric`: 可选，显式指定数值列（仅辅助审计/离群筛选；实际解析结果按图记录无效值计数）。

**主题：** `width_mm` 默认 180（双栏/报告），单栏通常设 90；`height_mm` 默认按图型及宽度自适应；`dpi` 必须为 300–1200（默认600）；`formats` 从 `svg`,`pdf`,`png` 选；`palette` 默认 Okabe–Ito 色盲友好色（可传 `#RRGGBB` 列表）；`font` 可填系统实际存在的字体名；`font_min_pt` 默认7，最低5；`font_base_pt` 默认9。
窄图（≤90 mm）会自动换行标题/统计框，避免标签互相遮挡。中文标签会优先选系统 CJK 字体（如已知字体名直接传 `font`）；字体缺失会写 warning，不静默忽略。

### 3. 运行流水线

```bash
$PY "$SKILL_DIR/scripts/sciviz.py" run /input/case.json \
  --plan /app/work/plan.json --out /app/output --work /app/work/sciviz-run
```

- `--work` 放缓存/Matplotlib 配置，**不要**放交付目录内；若省略会建在输出目录旁的 `<out>_work`。
- 仅对你自己本轮尚未完成/要重跑的 `/app/output` 加 `--overwrite`；不确定时先看输出目录是否为空或换一个工作输出再复制。
- 退出码：`0` = complete；`3` = partial（有图但某些请求导出/自检未满足）；`4` = failed（无图渲染成功）；`2` = 输入/计划错误。**不能把 partial/failed 当完整成功。**
- 跑完先读回执。若 `status != "complete"`：读 `/app/output/result.json` 的 `errors`、`warnings`、`self_checks.failed`、`figures[].error`，按 `references/troubleshooting.md` 修计划重跑，不要手改结果。

### 4. 目视质检（必须做，不可只信自检）

对每张渲染成功的图，用你的图像查看工具打开 `figures[].primary_file`（PNG；若只有 SVG 则打开/预览该 SVG）并检查：

- 标题/轴标目/单位是否与题面和数据字典一致，有没有被截断或重叠；
- 数值刻度、分组顺序、图例、色标范围（热图固定 −1 到 +1）、样本量、误差线/检验标注是否清楚；
- 颜色以外是否有形状/线型/花纹/数字冗余编码；灰度打印是否还能分辨（默认 Okabe–Ito + markers/hatches/数值）；
- 散点/箱线是否错误外推、是否把异常值藏掉、是否把计数柱基线截断；
- 图注是否独立可读（定义箱线/须、误差线、区间、星号多重校正）；统计显著不等于因果。

如有问题：调整 `width_mm/height_mm/font_min_pt`、缩短实际 `labels`、把过密热图拆成聚焦的小图、减少图数、或把 >10 类且有多重组的比较拆开；然后重跑（可加 `--overwrite`）。**不要**用后期改图掩盖数据问题。

最后做独立哈希/指针校验：

```bash
$PY "$SKILL_DIR/scripts/sciviz.py" check /app/output/result.json
```

`valid:true` 才表示 JSON/证据指针/图与数据表/清单 SHA-256 都验证通过；还需确认你的目视检查无问题。

### 5. 对照实际 `output_contract` 补齐

`result.json` 已包含 `case_id`、`status`、`captions`、`claims`、`data_quality`、`figures`、`statistical_results`、`uncertainty`、`limitations`、`reproducibility`、`self_checks`、`artifacts` 等通用字段，并在 `output_contract_snapshot` **原样回显** `case.json` 中发现的合同（`contract_alignment` 记录位置与哈希）。

- 合同/题面点名的额外顶层字段（如 `key_findings`、`statistics`、`plot_files`、`provenance`）在结果生成后**自动由真实结果填充**：`contract_alignment.autofill.filled` 给出来源 JSON Pointer，`unfilled` 列出没有规则可满足的键。自动计划（`plan`/`auto`）会把 `task.md` 中点名的字段写入 `plan.contract_fields`；显式计划可在该键或 `extra_result` 中提供。

- 若题面明确要求额外的顶层字段（如 `answers`、`plot_files`、`query_results`、`recommended_story` 等）：在 `plan.json` 顶层加 `"extra_result": { ... }`，值只能来自真实结果/实际文件，不能占用账本保留字段；重跑后再 `check`。
- 若合同要求某个不存在/无法计算的项：在 `limitations`/`uncertainty` 和你的最终答复里说明缺什么、为什么，不要伪造。`extra_result` 不能覆盖 `figures`, `status`, `self_checks` 等保留字段。
- 若合同文本不在 `case.json` 而在 `task.md`：人工读并同样通过 `extra_result` 提供，同时在最终答复中说明。

### 6. 最后答复

向用户简洁汇报：实际使用的数据与口径；交付的图和主要可核对结果（带单位/样本量/不确定性）；`status`、自检通过数、关键限制/失败/缺失；输出路径。不要把 `result.json` 的所有大数组复述给用户；不要宣称官方分数、隐藏对照或 GitHub 加分。

## 输出目录（每次 `run` 自动生成，全部可复核）

| 路径 | 用途 |
|---|---|
| `result.json` | 主账本：`case_id`、状态、输入/哈希、原合同、数据质量、每图统计与编码映射、图注、claims/证据指针、不确定性、限制、环境版本、自检、artifact 哈希 |
| `report.md` / `captions.md` / `captions.json` | 同源渲染的中文可读报告、独立图注、alt text |
| `claims.json` | 数值主张与 JSON Pointer 证据 |
| `manifest.json` | 全部文件（含 result.json）的 SHA-256；不能包含自己的哈希 |
| `figures/<id>.svg/.pdf/.png` | 矢量 SVG（文字转路径若为 Matplotlib 路径）、嵌入 TrueType 的矢量 PDF、≥300 dpi PNG（实际 DPI/像素记于 `figures[].export`） |
| `code/<id>.py`, `code/reproduce_case.py`, `code/README.md` | 每张图的重绘脚本（内嵌该图的完整规格，从 `cleaned/cleaned.json` 重绘）与整案复现脚本（重跑计划并比对数值表与统计量） |
| `data/<id>_*.csv` | 实际被绘制的数据行/统计表/成对相关表/分箱计数/拟合端点等，每张图至少一个 |
| `raw/raw_snapshot.json` | 清洗前原值快照 + 来源哈希；SQLite 还含只读查询/模式 |
| `cleaned/cleaned.csv`, `cleaned.json` | 清洗表；带原行号 `__row_id__` |
| `logs/change_log.jsonl`, `outlier_flags.jsonl`, `plan.used.json`, `run_events.jsonl`, `source_provenance.json` | 逐格改动、离群标记、实际计划、事件与来源 |
| `qa/data_quality.json`, `qa/environment.json`, `qa/self_checks.json` | 缺失/重复/类型审计、运行环境、自检明细 |

`figures[].statistics` 是统计证据；`figures[].encoding_map` 记录位置/颜色/形状/花纹/线型到变量或分组的映射；`figures[].accessibility` 记录色板灰度亮度/对比度/冗余编码。默认色板 Okabe–Ito（黄未用于系列），并叠加 marker、hatch/线型/直接标签；这是设计审计，不是宣称通过某认证色觉模拟。

## 统计口径速查（详见 `references/methods_and_audit.md`）

- 描述：n、缺失、均值、样本 SD、中位数、Q1/Q3、最小/最大；均值 CI 用 t 临界值（n<2/零方差则 `null`，图不画伪误差线）。异常值保留。
- `group_comparison.statistics.test:"auto"`：先 Shapiro–Wilk（不可用时按 n 用 D'Agostino/JB 或保守转秩检验）和 Brown–Forsythe 方差检验；2组正态且等方差→Student t，正态方差不齐→Welch t，否则 Mann–Whitney；≥3组→对应 one-way ANOVA/Welch ANOVA/Kruskal–Wallis。不是盲选。可显式覆盖或 `none`（只描述）。三组以上加 `posthoc:"holm"` 才做所有两两比较并 Holm 校正。
- 相关：Pearson r 的 Fisher z CI；Spearman rho 可给 seeded bootstrap CI；p 为双侧渐近近似（scipy 可用时 Mann–Whitney 等优先 scipy）。散点有 hue 且 `by_group` 默认 true 时，对所有组计算相关与 OLS；图内仅展示前4组的统计行，其余完整结果仍在 `statistics.by_group_correlation` 与拟合表中，并附 pooled 描述；不能把 pooled 当每组结论。
- OLS：含截距，给出斜率/截距、斜率 CI、R²、调整 R²、F 检验与残差诊断；线只在观测 x 范围画，不外推。`R²`/p 是关联证据，不是因果效应。
- 热图：每对变量成对完整 n；Pearson/Spearman r、双侧 p、Holm 与 BH q；图内星号为 BH q<alpha，相关性文本逐格打印；`r_matrix` 对称、对角=1。固定色域 [−1,1]。强相关不等于多重共线性/因果。
- `bar` 均值误差线是 95% t 均值 CI；中位数误差线是 IQR；计数占比误差线是 Wilson 95% 区间；零基线强制。`stacked_bar` 组内比例和为1。所有 p/q/CIs 来自实际样本，不对缺失做插补。
- 三组以上且 `posthoc:"holm"` 时，图上括号标出 Holm 校正后的两两 p（`*` <0.05，`**` <0.01，`***` <0.001，`ns` 不显著），完整数值在 `statistics.pairwise` 与 `data/<id>_pairwise.csv`。
- `line.statistics.aggregate` 为 `mean`/`median` 时，每个标记是同一 x 值观测的聚合（可配 `error_bar: sd/se/ci95`），`n_source_rows` 与源行号随表导出；默认不聚合，标记即单个观测。
- 多重比较只在声明处做：pairwise 组间 Holm；热图星号 BH q。其他 p 明确为未校正探索性（看每图 `statistics`/图注）。

## 依赖/出错时的最短处置

- 先看 `result.json` 的 `warnings`：轴标签继承列名（请补单位）、缺失/非数值排除数、显著性/CI 不可计算、字体替换等，都**不能静默忽略**；在最终答复/报告体现或修计划。
- 列名错/缺列：回第1步 `inspect` 用实际列名；不存在的变量应说明，不凭空补列。
- 图太挤：优先减少一张图的变量/类别（拆成多张聚焦小图）而不是把字号压到7pt以下；单栏宽 90mm 已支持；必要时把 `height_mm` 调大。
- 缺 Matplotlib：仍会用纯标准库写合格 SVG（`backend:"stdlib-svg-fallback"`，文字为 Unicode system font stack，不嵌入），此时请求 PDF/PNG 的图集状态会是 `partial` 且自检列出缺失导出；**不要谎称有 PNG/PDF/嵌入字体**。可先交付 SVG/partial 结果，并在答复说明；若环境允许安装，再装 Matplotlib（如 `python -m pip install matplotlib`）重跑即可 full。`SCIVIZ_DISABLE_MPL=1` 可强制测试后备路径。
- 缺 SciPy：纯 Python 替代会把 `backend/fallback` 写入统计结果，仍可跑全流程；n<20 的 Shapiro 不可用时 `auto` 会保守转秩检验而非声称正态成立。
- 具体错误与定位见 `references/troubleshooting.md`。样例见 `examples/README.md`（明确合成，不是正式案例）。

## 版本与验证边界

- 文本包版本、依赖、来源：`README.md`, `NOTICE.md`, `CHANGELOG.md`, `references/plan_schema.md`；自动计划的解析规则与边界：`references/planner_rules.md`。
- 本地验证记录：`references/validation.md` + `references/validation_report.json`。验证全部使用**合成夹具/公开 UCI 数据作压力测试**，不是组织方隐藏三案例，也不是官方分数或白板对照结果。运行后以实际 `/app/output/result.json` 为准。
- 与 matplotlib 默认出图的同输入对照：`scripts/sciviz.py compare <case.json> --plan <plan.json> --out <dir> [--skill-out <已有输出>]` 生成 `baseline_comparison.json/.md`；对照是"相同图型规格 + matplotlib 默认样式与 savefig 默认值"的代理，不是平台基础 Agent，结论只覆盖清单中机器可核验的项目。
