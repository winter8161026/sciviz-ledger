# 自动计划规则（`plan` / `auto`）：题面文字如何变成 `sciviz-plan/1`

`sciviz plan` / `sciviz auto` 中的计划生成是**确定性的文本与数据解析**，不调用模型。它只使用存在的列、有依据的单位与引擎支持的图型；所有判断都写进 `plan.planner`，无法解析的请求进入 `limitations`。显式计划（`references/plan_schema.md`）始终可用，并且优先级更高。

## 1. 输入

- `case.json`：通过与 `recommend` 相同的来源选择（内嵌表 / 文件 / 只读 SQLite）加载实际表，推断数值列、分类列（含数值编码的类别，如 `class`）、日期列、标识列。
- `task.md`：按行（列表项）切分，**不按句号切分**——同一列表项中后续句子的统计与导出要求（如"Holm 校正""300 dpi"）仍归属于该项的图。
- 数据字典：`case.data_dictionary`（列 → 描述或 `{unit}`）与列名单位后缀。

## 2. 列匹配

- 列名转为人读形式（`sepal_length_cm` → `sepal length`，单位后缀可选），用词边界正则在题面中匹配；同一名多次出现时取全部位置。
- 数据字典的别名（如 "Sepal length"）也参与匹配。
- 单位只来自三处：列名后缀表（`cm, mm, kg, kg_m3, mpa, days, percent, …`）、字典 `unit`、题面中紧随列名的括号（`petal length (cm)`）。没有依据时轴标目只写变量名，并在 `planner.notes` 说明"未编造单位"。

## 3. 图型与坐标

| 题面关键词 | 图型 | 坐标规则 |
|---|---|---|
| box plot / box-and-whisker / compare … across | `group_comparison` | x = 提到的分类列（否则主分组列），y = 提到的数值列（最多 2 个）；`posthoc`/`pairwise` → Holm 两两比较；"error bars/CI" → `bar_mean_ci` |
| scatter / regression plot | `scatter` | "A against/vs/versus B"：y = 关键词前最后一次提到的列，x = 关键词后第一列；否则 x = 先提到者；"coloured by / grouped by / hue" → 加分组着色；回归默认开启 |
| correlation heatmap / correlation matrix | `correlation_heatmap` | 提到的数值列（≥3）或全部数值列（≤12）；Pearson/Spearman 按题面 |
| histogram / density plot / distribution of | `histogram` | x = 提到的数值列（最多 2 个） |
| line plot / trend / time series | `line` | 日期列优先；"A versus B" 同散点规则；"mean/median of" → `aggregate`；误差线关键词 → `error_bar` |
| bar chart / counts by / proportions by | `bar` | x = 分类列；有数值列则均值，否则计数 |
| stacked bar / composition | `stacked_bar` | 需要两个分类列 |

题面没有明确图型或图数不足 `--min-figures` 时，用 `recommend` 的数据形状建议补足（标注 `suggested_by`），上限 `--max-figures`。

## 4. 统计与清洗提示

- 检验关键词映射：`anova`、`welch`、`t-test`、`mann-whitney`/`wilcoxon rank-sum`、`kruskal`；Tukey 不支持时记录"Holm 替代"的说明。配对/重复测量、Wilcoxon 符号秩、生存/混合模型等归入不支持请求。
- `missing values coded as X` → `cleaning.missing_codes`；"remove/drop duplicates" → `drop_exact`，否则只标记。
- "remove/exclude outliers" → 记录局限（本流水线只标记不删除）；"do not remove outliers" 不会触发。
- 导出：`(\d+) dpi`、`png/pdf/svg`（eps/tiff 记录为不支持并说明替代）、`single column` → 90 mm、`double column` → 180 mm、`NN mm`、`NN in`。

## 5. 结果字段

- `case.output_contract` 的键（对象或字段名列表）与题面中 `.json`/`fields` 行里的引号标识符共同构成待填字段；引擎在结果生成后按名称规则用真实结果填充（见 `SKILL.md`"合同字段自动填充"），无法映射的键列入 `contract_alignment.autofill.unfilled`。

## 6. 边界

- 自动计划不读图、不判断科学合理性、不替分析师决定因果解释；选图理由仍需对照 `references/chart_selection.md`。
- 关键词歧义（多个分类列、同名列片段）可能选错变量：`auto` 回执列出每张图的 `data`，模型应对照题面核对；需要时改用 `plan` + 修改 + `auto --plan`。
- 单位后缀表有限；新领域单位需数据字典或显式 `labels`。
