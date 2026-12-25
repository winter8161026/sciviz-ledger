# CHANGELOG

## 1.1.0 — 2026-12-26

针对 1.0.0 官方评分（attempt 171519，71/100，"refine for a more complete and rigorous solution"）的改进，面向预算受限的 Agent 运行（64 次请求 / 900 s）：

- **一条命令的自动路径**：新增 `plan`（题面文字 + 实际表 → `sciviz-plan/1`，无模型调用）与 `auto`（计划 → 运行 → 校验 → 答复回执）。解析明确要求的图型、列、分组/着色、检验、两两比较、误差线含义、导出规格（dpi/格式/宽度）、缺失码、重复处理许可和 `result.json` 字段；不支持的请求（violin、饼图、配对检验等）写入 `limitations`。显式计划路径保持不变。
- **合同字段自动填充**：`case.output_contract` 的字段名与题面点名的字段由真实结果填充（`figures`/`captions`/`statistics`/`key_findings`/`data_quality`/`provenance` 等按名称规则映射），`contract_alignment.autofill` 记录来源指针与无法映射的键；保留字段不被覆盖。
- **每图重绘代码**：`code/<id>.py` 内嵌该图完整规格，从 `cleaned/cleaned.json` 重绘；`code/reproduce_case.py` 重跑整案并比对数值表与统计量。
- **显著性标记**：三组以上且 `posthoc: holm` 的组比较在图上画 Holm 校正两两 p 的括号（`*`/`**`/`***`/`ns`），图注列出每对的校正结果；布局为括号预留空间，避免与统计框重叠。
- **折线聚合**：`line.statistics.aggregate = mean|median`，可配 `error_bar = sd|se|ci95`；每个标记的源行数与行号随表导出，图注写明聚合与误差线定义。
- **同输入基线对照**：`compare` 用相同图型规格生成 matplotlib 默认样式的代理图，并按 12 项机器可核验清单（导出分辨率、单位、图例、图注、统计、色盲/冗余编码、零基线、色域、数据表、来源、校验、代码）对比双方；明确声明代理不是平台基础 Agent。
- 单位识别：列名单位后缀（`_cm`、`_kg_m3`、`_mpa`、`_days` 等）和数据字典/题面括号单位用于轴标目；没有依据时不编造单位。
- 自测：纯标准库 **65/65**（跳过 2 个 Matplotlib 分支）、Matplotlib **84/84**；公开 UCI 快照上 `auto` 全部 `complete`（见 `references/validation.md`）。
- 文档：`SKILL.md` 以 `auto` 为默认路径；新增 `references/planner_rules.md`、`references/comparison_with_existing_tools.md`；`SUBMISSION.md` 按"好任务/好作品/好效果"重写并引用官方历史分数。

## 1.0.0 — 2026-12-20

首个可交付的文本型技能包（`sciviz-plan/1` / `sciviz-evidence-ledger/1.0`）：

- 新增 `SKILL.md`、完整方法/计划/选图/排障参考与合成调用示例。
- 从实际 case 发现候选内嵌表/CSV/JSON/SQLite；只读 SQLite，记录 schema/存储类/查询。
- 实现显式、逐格可追踪清洗：声明缺失码、完全重复 flag/可选显式删除、IQR/MAD 只标记离群（可分组）；不插补或静默改值。
- 实现七种图：`group_comparison`、`scatter`、`correlation_heatmap`、`histogram`、`line`、`bar`、`stacked_bar`；各自有数据表、图注/alt、统计/编码映射/无障碍审计。
- 实现假设筛查/自动检验路径、效应量/CI、组间Holm follow-up、Pearson/Spearman、一元OLS/诊断、热图成对完整相关+Holm/BH q。
- Matplotlib发表渲染：SVG文字路径、PDF Type42字体嵌入、≥300dpi PNG（默认600）、宽/高/单栏窄图自适应、自动CJK字体回退、固定高对比色板、直接标签/多通道编码。无 Matplotlib 时纯标准库真实SVG后备，绝不伪造PDF/PNG。
- 每次运行输出 `result.json/report.md/captions/claims/data/raw/cleaned/logs/qa/manifest`；验证JSON Pointer、文件SHA-256、清点计数/行数守恒、p/q范围、导出集合等自检。
- 本地验证修复：无合同case不再触发合同误报；`drop_exact`删除后的重复行索引不再越界；90mm单栏图自动换行标题/统计框；热图长变量名/样本量脚注不再重叠；`p < 0.001`措辞；日期OLS斜率以天报告；柱图count/proportion文案与CI说明；直方图多组线型+浅填充取代过密重叠hatch；散点by_group=false不再重复pooled标注。
- 本地验证：纯标准库 selftest 44/44；Matplotlib+SciPy selftest 57/57；额外公开UCI压力运行与合成全分支回归全部自检通过（具体计数/版本见 `references/validation.md`）。发布审计发现 Matplotlib `imshow` 与 colorbar 默认 rasterization 会在SVG中嵌入位图；已改用矢量 `pcolormesh`/QuadMesh、关闭 solids 的 rasterized/antialias，并重新目视与XML审计（最终示例SVG无 `<image>`/`data:image`）。

### 未包含/未声称

无正式案例预置答案、无平台提交/attempt/官方得分、无官方白板对照、无公开GitHub URL、无第三方二进制依赖/嵌入字体/数据文件。未在Linux单独跑；仅在Windows本地+标准库跨平台代码路径验证。未知的正式 `output_contract` 需运行时按 `SKILL.md` 第5步对齐。
