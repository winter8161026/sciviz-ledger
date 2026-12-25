# SUBMISSION — SciViz Ledger 1.1.0（科研数据可视化）

本提交是 **Skill 作者题**的文本型作品：`SKILL.md` + 可运行脚本 + 规则/方法说明 + 明确标注为合成的示例。不包含正式案例的预制答案或正式运行结果；所有分数只引用平台返回的官方记录。

## 好任务：把"画了一张图"变成"能复核的科研证据"

科研图件的常见问题不是软件不会画线，而是：图型与数据结构不匹配（无序类别硬画饼图、计数柱截断零基线）；缺失、重复或离群值被悄悄改掉；图上的 p 值、误差线、样本量与图注对不上数据；颜色在灰度或色觉障碍读者眼中不可分；换一台机器重跑得到另一张图，原始行已无法回查。平台的三类固定案例（UCI Concrete 1030 行、Iris 150 行、Wine 178 行，含 SQLite 库）正是这类表格：组间比较、相关、分布、趋势，要求发表级导出与结构化结果。

本题值得做，是因为基础 Agent 通常只交付"一段 matplotlib 脚本 + 一张图"；评审要看的却是**图上每个数值与源数据一一对应、交付物能直接进入投稿、过程可按记录重跑**。这需要一个把选图、统计口径、编码、标注、导出与证据串起来的 Skill，而不是更多的绘图建议。

## 好作品：一条命令生成可审计的图件、图注、代码与证据

### 怎么用（默认路径，2–3 个模型步骤）

```bash
python3 /skills/weekly-skill/scripts/sciviz.py auto /input/case.json --task /input/task.md --out /app/output --work /app/work/sciviz
```

1. **读题生成计划**（`planner`，无模型调用）：解析 `task.md` 明确要求的图型、列、分组/着色、检验（ANOVA/Welch/t/Mann–Whitney/Kruskal、Pearson/Spearman、回归、两两比较）、误差线含义、导出规格（dpi、格式、单栏/双栏宽度）、缺失码声明、重复处理许可与 `result.json` 字段；按实际列类型与单位生成 `sciviz-plan/1`。不支持的请求（小提琴图、饼图、配对检验等）写入 `limitations`。
2. **运行流水线**：原值快照 → 逐格留痕清洗（只把声明的缺失码转 null；重复默认只标记；离群只标记）→ 假设门控的统计（正态性/方差筛查选择检验，Holm/BH 校正）→ 从同一计算对象生成图内标注、数值表、图注与 `result.json` → 导出 SVG/PDF/≥300 dpi PNG，并为每张图写出重绘脚本 `code/<id>.py` 与整案复现脚本 `code/reproduce_case.py`。
3. **独立校验与回执**：`check` 重验 JSON 指针、图表与清单 SHA-256；回执列出每张图的标题/文件/图注、自检数、合同字段填充情况、警告与限制，并提示目视检查 PNG。
4. 需要控制选图时：`plan` 生成可审阅的计划，修改后 `auto --plan` 或 `run`；`inspect`/`recommend` 仍可用于探查数据。

### 关键机制与边界

- **图型与编码**：七种图（箱线+个体点、散点+OLS、相关热图、直方图、折线、零基线柱/均值 CI、堆叠构成）；Okabe–Ito 色盲安全色 + marker/线型/花纹/直接数值标签的冗余编码；热图固定 [-1, 1] 色域并逐格打印 r；三组以上 Holm 两两比较以括号标注；折线可按 x 聚合均值/中位数并画 SD/SE/95% CI 误差线，定义写入图注。
- **标注与图注**：轴标目带单位（单位只来自列名后缀、数据字典或题面，没有依据时不编造）；图注独立可读，写明 n、检验、效应量、箱线/误差线/区间的定义与"相关不等于因果"。
- **发表级导出**：双栏 180 mm 或单栏 90 mm，PNG 300–1200 dpi（默认 600）、PDF 嵌入 TrueType、SVG 文字转路径；回读 PNG 的 dpi 元数据写入结果。缺 Matplotlib 时走标准库 SVG 后备，并把缺失的 PDF/PNG 如实标为 `partial`。
- **可核验证据**：`result.json` 含输入/计划/清洗表/源码哈希、每图 `encoding_map`、`statistics`、`data_tables`、`accessibility`、`self_checks`；`manifest.json` 列出全部文件哈希；`raw/`、`cleaned/`、`logs/change_log.jsonl`、`logs/outlier_flags.jsonl` 使每次改动可重放。
- **合同字段**：`case.output_contract` 的字段名与题面点名的字段（如 `key_findings`、`statistics`）在结果生成后由真实结果自动填充，`contract_alignment.autofill` 记录来源指针与无法映射的键；保留字段不被覆盖。
- **异常与边界**：缺列、类型混杂、缺失、重复、离群、类别过多、导出失败、字体缺失都落到 `warnings/errors/self_checks/limitations`；不做因果识别、实验设计、复杂抽样/重复测量模型、生存分析与预测外推。

## 好效果：官方历史、本地证据与诚实的边界

**官方记录**：1.0.0 版本以 attempt 171519 提交，平台 Harbor 评分 **71/100**（`partial`，评语 "Solid — refine for a more complete and rigorous solution"）；该次没有 GitHub 链接，附加分未申请。1.1.0 针对该结果的改进是：一条命令的自动路径（降低弱模型在 64 次请求/900 s 预算内完成全流程的难度）、每图重绘代码、合同字段自动填充、显著性括号、折线聚合、同输入对照与更完整的文档。1.1.0 的官方分数以平台返回为准，本文不预填。

**本地可复算证据（不是官方分数）**

- 自测：纯标准库 **65/65**（跳过 2 个 Matplotlib 分支）；Matplotlib **84/84**。覆盖自动计划（图型/坐标/着色/Holm/导出/字段/否定式离群语句）、合同自动填充与未映射键报告、代码导出可编译并入清单、折线聚合与误差线、基线对照。
- 公开 UCI 快照 + 模拟题面用 `auto` 运行：Iris 150×5（箱线 + Holm 括号、按种着色散点，300 dpi/90 mm，22/22 自检）、Wine 178×14（12 变量热图、Kruskal 组比较、直方图，33/33）、Concrete 1030 行（回归散点、直方图、14 点均值-龄期折线，`NA` 缺失码与删除重复，27/27）、Iris SQLite 只读库（21/21）；全部 `complete` 且 `check valid:true`，PNG 逐张目视检查。
- 同输入对照（`compare`）：相同图型规格下，Skill 通过 12/12 项机器可核验清单，matplotlib 默认出图的代理通过 3/12（代理 PNG 为 100 dpi，无图注、统计、数据表与来源）。代理不是平台基础 Agent；质量与效率增益以平台固定案例的双条件重复运行为准。

**未声称**：官方对照增益、白板结果、1.1.0 的官方分数；PDF 字体嵌入未经独立解析器逐字体核验；未在 Linux 容器单独实跑（代码仅用跨平台标准库与 matplotlib API）。

GitHub 公开链接：见提交包根目录 `GITHUB_URL.txt`（若存在）。
