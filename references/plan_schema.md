# `sciviz-plan/1` 计划字段与默认值

计划是 UTF-8 JSON 对象。CLI `run` 的输入除了 case 文件就是此计划。**变量名必须来自 `inspect` 的实际数据表**，`case_id` 来自实际 `case.json`（不是写死的题目/数据集名）。未写出的字段采用下列默认；未知的关键枚举值会被拒绝并给出允许值，避免静默改变口径。

## 顶层

| 字段 | 必填 | 含义 |
|---|---:|---|
| `schema` | 推荐 | `"sciviz-plan/1"`；缺省会给 warning；未知版本报错。 |
| `case_id` | 推荐 | 写入 `result.json.case_id`；若省略依次取 `case.case_id`、`case.id`、`case.challenge_id`、case 文件名（无扩展名）。正式运行请显式填实际 ID。 |
| `source` | 否 | `"auto"`（默认）或来源对象/相对/绝对路径字符串。显式最稳，见下节。 |
| `theme` | 否 | 全局发表主题；任意图可在 `figures[].export` 或 `figures[]` 顶层覆盖 `formats,width_mm,height_mm,dpi,palette`。 |
| `cleaning` | 否 | 清洗/筛查口径；见下节。 |
| `figures` | **是** | 非空图列表；每项至少 `id`,`kind`；`id` 为 `[A-Za-z0-9][A-Za-z0-9_.-]{0,63}` 且不可重复。 |
| `data_dictionary` | 否 | 可审计的列语义/单位映射；原样写入 `result.json.data_dictionary`。标签和单位仍应体现在 `labels` 与图注里。 |
| `headline` | 否 | 结果摘要 headline（不要写无证据结论）。 |
| `contract_fields` | 否 | 1.1.0：题面点名、需出现在 `result.json` 顶层的字段名列表（由 `plan`/`auto` 从 `task.md` 提取）；引擎在结果生成后按名称规则用真实结果填充，并记录到 `contract_alignment.autofill`。保留字段不可覆盖。 |
| `planner` | 否 | 1.1.0：自动计划的来源记录（识别到的请求、未解析/不支持的请求、导出提示、单位来源、备注），由 `plan`/`auto` 写入；人工计划可省略。 |
| `limitations` | 否 | 字符串或字符串列表，追加到报告限制中。 |
| `claims` | 否 | 额外数值主张列表。每项可为字符串，或 `{"claim_id","text","evidence_pointers":[...]}`；指针须能解析到实际 `result.json`。字符串会指向 `/figures`（较弱证据，建议给精确指针）。自动 claims 始终包含实际数据清单和每图结果。 |
| `extra_result` | 否 | 合同要求的额外**顶层字段**键值对象（别名 `result_extensions`）。不能占用账本保留字段，不能覆盖 `case_id/status/figures/self_checks/...`；值必须是实际结果。 |

保留顶层字段：`schema_version,tool,case_id,status,summary,input,output_contract_snapshot,contract_alignment,data_dictionary,data_quality,rules_applied,figures,statistical_results,captions,claims,uncertainty,limitations,reproducibility,self_checks,warnings,errors,artifacts`。

## `source` 来源对象

- 内嵌 JSON 表：`{"type":"case_json","path":"records"}`，`path` 是 `inspect` 候选表的 JSON 路径（支持点分或 JSON Pointer `/records`）。支持 records 列表、`columns`+`rows`、列式等长数组等。
- CSV/TSV/文本表/JSON 表文件：`{"type":"file","path":"input/foo.csv"}`。相对路径相对 `case.json` 所在目录；支持绝对路径。文本编码按 UTF-8/BOM/GB18030 等探测，分隔符自动嗅探或传 `delimiter`。`.sqlite/.db` 自动转 SQLite 路径。
- SQLite：`{"type":"sqlite","path":"input/foo.sqlite","table":"measurements"}`，或 `{"type":"sqlite","path":"...","sql":"SELECT ..."}`。只读 URI 打开，拒绝非 `SELECT/WITH/PRAGMA`；多条语句由 sqlite3 拒绝；不写库。结果会记 SQL、schema、`storage_class_audit`、库 SHA-256。
- 内嵌 CSV 文本可显式 `{"type":"csv_text","text":"..."}`（不建议用于很大的数据）。
- `auto`：优先选最大、无歧义的内嵌表（忽略名称含 contract/schema/rubric 的元数据对象）；若无内嵌表，选 case 引用或同目录中最大的支持文件；SQLite 多表时报告并选择行数最大的表（`data_quality.source_notes` 写明，可显式覆盖）。正式案例若 `inspect` 表明多表/歧义，**请显式选择**，别依赖 auto。

## `theme`

| 字段 | 默认 | 说明/边界 |
|---|---|---|
| `width_mm` | `180` | 60–400；报告/双栏常用180，单栏约90。输出画布/PNG宽按该物理宽度计算。 |
| `height_mm` | `null`（按图型自动） | 若给则45–400；`null`下 group/scatter/line/bar/stacked 约125/125/115/115/115 mm，histogram 110，heatmap 随变量数增大；<120 mm 宽时非热图默认高度×0.82。 |
| `dpi` | `600` | 必须300–1200；仅 PNG 使用；矢量不降采样。 |
| `formats` | `["svg","pdf","png"]` | 可子集/单栏图用 `["svg","png"]`。未知格式拒绝。 |
| `palette` | `"okabe_ito"` | `"okabe_ito"/"colorblind"/"high_contrast"` 或 `#RRGGBB` 列表；默认色：蓝、朱红、蓝绿、紫红、橙、天蓝、黑。 |
| `font` | `null`（自动） | 可选实际存在字体名；Matplotlib 路径中若缺失会记 warning 并换可达字体；中文文本优先系统 CJK 字体。 |
| `font_base_pt` | `9.0` | 基准字号；轴标目更大、ticks 更小。 |
| `font_min_pt` | `7.0` | 下限5；自检/主题拒绝更低；若要塞图请减变量/类别，不要破可读性底线。 |
| `alpha_points` | `0.62` | 散点/抖动点透明度；大样本会更低以保证重叠可读。 |

每个图可写 `"export":{"formats":[...],"width_mm":90,"height_mm":...,"dpi":600,"palette":[...]}`（也接受同键直接写在图对象顶层）。整次运行的全局基础主题还会写入 `result.json.theme_used`。

## `cleaning`

| 字段 | 默认 | 说明 |
|---|---|---|
| `missing_codes` | `[]` | 全局缺失码字符串列表，仅把实际声明为缺失的码/空串变成 `null`；**不要**把合法 `0` 或缺省值随意列入。 |
| `missing_codes_by_column` | `{}` | `{列名:[码,...]}` 逐列追加缺失码。 |
| `duplicates.action` | `"flag"` | `"flag"` 保留所有行；`"drop_exact"` 对清洗后完全相同的行保留首个源行，后续每行在 `change_log.jsonl` 记 `drop_exact_duplicate`。无其他重复动作。 |
| `outliers` | 未写时自动 `{"columns":"auto","method":"iqr"}` | 对象或列名列表/字符串。`columns:"auto"` 用计划涉及的数值角色列（`cleaning.numeric` + 图数值列）；`[]` 关闭。`method:"iqr"`（Q1−1.5·IQR,Q3+1.5·IQR）或 `"mad"`（|x−median| > 3.5×1.4826×MAD；MAD=0不标）。可选 `group_by:"列名"` 分组计算阈值。**只标记，永不删除/截尾/缩尾。** |
| `numeric` | `[]` | 显式额外数值列名（用于审计/`auto` 离群筛查）。实际图内数值解析逐列/逐图记录，不要求全表先强转。 |

非数值/无法解析的数值单元格不猜成数字：按图计数、列 examples（行号/值）于 `figures[].statistics.excluded` 或 `parse_audit`、`data_quality.numeric_coercion_audit`；只在当前图排除该行（不会改原值）。

## 每张图的共同字段

| 字段 | 含义 |
|---|---|
| `id` | 文件名/引用 ID；唯一、安全字符。 |
| `kind` | `group_comparison, scatter, correlation_heatmap, histogram, line, bar, stacked_bar` 之一。 |
| `title` | 图标题（句首式简洁）。 |
| `panel_label` | 可选，如 `(a)`；绘制在标题前，并作为图注前缀；每张图仍是独立文件（无自动拼接的多 axes 组合画布）。 |
| `caption` | 可选补充图注，接在数据驱动自动图注之后；用于研究背景、实际临床/实验含义等，但不得改数或写因果。 |
| `alt_text` | 可选；默认由图型/标签/组数生成。 |
| `labels` | 至少 `x`,`y` 描述性轴标目（有单位则写实际单位）；hue 图加 `hue` 图例标题。**不写时会从列名继承并产生 warning**；不要留虚构单位。 |
| `data` | 各图具体字段见下。 |
| `aesthetics` | 标/误差线/箱数/方向等，见下。 |
| `statistics` | 统计方法/汇总/阈值，见下。 |
| `export` | 可选局部主题覆盖（见 theme）。 |

### 1. `group_comparison`

- `data`: `x`（分类列名，必填）、`y`（连续数值列，必填）、`order`（分类展示顺序，可选；缺失再追加实际出现但未列出的类别并 warning）。
- `aesthetics.mark`: `"box_strip"`（默认；中位线/四分位箱/Q1−1.5IQR..Q3+1.5IQR内最远观测的须+全部个体抖动点；抖动确定性种子由图 id 决定）、`"box"`（箱线+fliers，不画全部点）或 `"bar_mean_ci"`（算术均值柱+95% t 均值 CI；n<2/零方差无 CI，绝不画假误差线）。
- `statistics`:
  - `alpha`（默认0.05）、`confidence`（默认0.95，用于均值 CI）。
  - `test`：`"auto"` 默认；可 `"student_t"`/`"welch_t"`/`"mann_whitney"`（仅2组），`"anova"`/`"welch_anova"`/`"kruskal"`（≥3组），或 `"none"/"off"/"false"`（只描述，不算/不标 p）。显式选错组数允许集会报错。
  - `posthoc:"holm"`（≥3组时）：所有两两对用 Welch t（ANOVA/Welch ANOVA 家族）或 Mann–Whitney（秩检验家族），Holm 校正并写 `pairwise` 表；只给 p 原始/Holm/BH。2组无 pairwise。
- 图内统计框：自动选中的检验名、统计量/df、p、效应量（Hedges g / rank-biserial / η² / ε²）；≥3组 pairwise 行指向结果表。只描述时不放 p。
- 这是**非配对**比较框架；重复测量/配对/聚类数据不应套用，改描述图并写限制。`auto` 的假设筛查与后备不证明研究设计可因果。

### 2. `scatter`

- `data`: `x`,`y` 连续数值列；可 `hue` 分类列、`hue_order`。同图只画完整 x/y（以及 hue）对；每点有 `__row_id__`。
- `statistics.correlation`: `"auto"`/`"pearson"`/`"spearman"`。`auto` 主相关为 Pearson；同时计算 Spearman（若 n≥3）供敏感性；显式 `spearman` 时主相关为 Spearman，`overall_correlation` 仍含两种。双侧检验；Spearman CI 为成对 percentile bootstrap（`bootstrap_B`，默认199，固定 seed）。Pearson CI 为 Fisher z。
- `statistics.regression`: 默认 `true`。OLS 含截距，输出 `intercept/slope/slope_ci/r_squared/adjusted_r_squared/f_p_value/rmse` 与诊断；**线只画观测到的 [x_min,x_max] 端点，不外推/不画置信带**。
- `statistics.by_group`: 有 `hue` 时默认 `true`：对每个 hue 组分别算相关/OLS，并另报 pooled 相关（标注 descriptive，不画 pooled 拟合线）；设为 `false` 时只算整体相关/OLS（`hue` 仍用于点形/颜色）。图内统计框最多列前4组，其余完整在 `statistics.by_group_correlation`/表；组数太多应拆分或改用热图。
- `alpha` 默认0.05，`confidence` 默认0.95。

### 3. `correlation_heatmap`

- `data.columns`: ≥2 个数值列名（建议≤12；13 变量在 180 mm 下可读但字体较小；更多请分主题/拆图）。`data.hue` 不适用。
- `data.method` 或 `statistics.method`: `"pearson"`（默认）/`"spearman"`。
- `aesthetics.triangle`: `"lower"`（默认，只画下三角+对角）或 `"full"`。
- `statistics.alpha` 默认0.05：仅用于星号。每对为成对完整观测；若 n<3 或某列零方差 → r/p 为 null/NA。r、双侧 p、Holm、BH q 都写入 `statistics.r_matrix,p_two_sided_matrix,p_holm_matrix,q_bh_matrix,n_pairwise_matrix,pairs`；星号为 BH q<alpha。固定颜色 −1..+1（紫=负、白=0、橙棕=正），逐格打印 r。

### 4. `histogram`

- `data.x` 数值列；可选 `data.hue`、`hue_order`。同图共享 bin 边界。
- `aesthetics.bins`: `"auto"` 默认（Freedman–Diaconis：宽 `2*IQR/n^(1/3)`；IQR≤0时Sturges `ceil(log2 n+1)`；夹到5–60）；或整数1–200。`aesthetics.normalize`: `"count"`（默认）或 `"density"`（每组曲线下面积=1）。
- bins 为 `[lower,upper)`，最后一箱含右端；`data/…_bins.csv` 有每组的 count/proportion/density 与边界，`…_plotted.csv` 有每源行的箱号。至少可算 group summary（n/mean/sd/median/q1/q3/min/max）。

### 5. `line`

- `data.x`,`y`；`x_type`: `"auto"`（默认，全部非空 x 可解析为有限数→数值；否则按 ISO日期）、`"numeric"` 或 `"date"`；`hue`/`hue_order` 可选。
- 日期：解析 `datetime.fromisoformat`（`Z` 支持；naive 按 UTC），x轴 UTC；日期含时间则显示时刻。按 x 升序、同 x 用源行号稳定排序；每点一个 marker，线连接相邻观测，**不是 CI/平滑**。重复 x 默认不聚合；需要"每个 x 的均值/中位数"时用下面的 `aggregate`（1.1.0）。
- `statistics.aggregate`（1.1.0）：`"none"`（默认，标记即单个观测）、`"mean"` 或 `"median"`：同一系列内相同 x 值的观测聚合为一个标记；`data/<id>_plotted.csv` 每行给出 `n_source_rows`、`sd`、`source_row_ids`，`statistics.aggregation` 汇总点数与每点 n 范围。
- `statistics.error_bar`（1.1.0，仅聚合时）：`"none"`（默认）、`"sd"`（样本标准差）、`"se"`（均值标准误）、`"ci95"`（均值的 95% t 区间）；图注写明定义，`encoding_map.line.aggregation.error_bar` 同步记录。
- `statistics.trend`: 默认 `false`；`true` 对每组 OLS `y~x`；日期组斜率以 `/day` 写图内标注，`trend` 表含 `slope_per_x_unit` 与 `slope_per_day`、R²、斜率p。n<3/不可测不画/不编。

### 6. `bar`

- `data.x` 分类列（必填）；`y` 可选连续数值列；`hue` 可选分组；`order`,`hue_order` 可选。
- `statistics.aggregate`: 无 y 时允许 `"count"`（默认）或 `"proportion"`（同义于 count+normalize proportion）；有 y 时允许 `"mean"`（默认）、`"median"`、`"sum"`。另设 `normalize:"count"`（默认）或 `"proportion"`（仅计数/占比）。空组合显示无柱，绝不为空单元补 0 均值。
- 计数：柱高为源行数；`normalize:"proportion"` 时为该 x 内各 hue 的比例（0–1，x轴绘图为百分比），误差线为 Wilson 95%分比例 CI（仅比例模式；`normalize:"count"`无误差线）。`proportion` aggregate 等价于此。无 hue 时组内占比恒1，没信息，不建议。
- 有 y 的 `mean`: 柱高均值，误差线始终为95% t均值 CI；n<2/零方差无 CI并写warning，不画假线。`median`: 柱高Q2，误差线 Q1/Q3。`sum`: 仅总和。所有 y 为零基线；`data/<id>_bars.csv` 有 `x,hue,n,value,error_low,error_high,row_ids`。
- 计数合计的 `n` 是所有有效行（剔除 missing/invalid 后），不把空单元当观测。

### 7. `stacked_bar`

- `data.x` 与 `data.hue` 两个分类列（必填）；`order`,`hue_order`；没有连续权重/比例输入列（请先准备计数数据为 case 表中的行）。
- `aesthetics.normalize`: `"proportion"`（默认：每个 x 内 hue 行计数比例，合计1）或 `"count"`（原始行计数）。空单元为0高度；缺失 x/hue 行排除计数；无 CI。比例≥6%画直接百分数，较小的仍在 `segments` 表；适合看构成，不适合比较绝对总量，颜色以外有花纹/标签。

## 无图形库时的行为

`run` 总会尝试 Matplotlib。若 import 或导出失败，捕获为图级问题并尝试标准库 SVG 后备：只生成 `.svg`（真实数据、轴标/统计/图注/形状），`backend:"stdlib-svg-fallback"`，Unicode系统字体不嵌入；**不会伪造 PDF/PNG**。主题若只请求 `["svg"]`，后备可 `complete`；若还请求 pdf/png，状态应为 `partial`，自检 `requested_exports_present` 失败，并在 `warnings` 解释。`SCIVIZ_DISABLE_MPL=1` 强制此路径用于测试。恢复完整导出需可用的 Matplotlib 后重跑。
