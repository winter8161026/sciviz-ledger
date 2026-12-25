# SciViz Ledger

**从科研数据表到可复核的发表级图件。** 一个文本型、可安装的科研可视化 Skill：读取真实数据，给出有依据的图型选择与实际可读图件，同时保留原值、清洗规则、统计口径、图注、数值表与 SHA-256 证据。

版本：`1.1.0`（`sciviz-evidence-ledger/1.0`）  
入口：`SKILL.md`（Agent 首先读它）  
本地验证：全部为合成夹具或公开 UCI 快照压力测试，**不是组织方隐藏案例、官方分数或对照白板**。

## 解决什么问题

“给张图”通常漏掉四件事：图上的数值究竟从哪来、缺失/离群/重复怎样处理、统计标注是否符合假设、换一台机器按什么重画。SciViz Ledger 把这条链固定为一条可重复运行的流水线：

1. `auto`（1.1.0，默认推荐）把 `task.md` 的明确要求与实际表变成计划、出图、校验并打印答复回执——一条命令、2–3 个模型步骤；
2. `plan` 只生成可审阅的 `sciviz-plan/1` 计划（无模型调用），`recommend` 给出非约束的数据形状建议；
3. `run` 读取源数据 → 保存原值快照 → 逐格留痕清洗 → 计算统计 → 从同一对象生成图上标注/数值表 → 导出 SVG/PDF/PNG 与每图重绘脚本 → 写 `result.json`、报告、图注、自检、哈希清单；
4. `check` 独立重验指针、文件哈希与自检；合同/题面点名的 `result.json` 字段由真实结果自动填充并记录来源；
5. 分析 Agent 必须目视检查图件；`compare` 可生成与 matplotlib 默认出图的同输入对照清单。

它**不**做因果识别、实验设计、复杂抽样、聚类/重复测量模型、生存分析、加权回归、预测外推或分类特征自动编码。这些场景应明确写局限，不能靠漂亮图形掩盖。

## 快速开始

在本包根目录（安装后通常是 `/skills/weekly-skill`）：

```bash
SKILL_DIR="$(pwd)"
PY="${PYTHON:-python3}"

# 默认路径：题面 + 实际表 → 图件、图注、代码、证据、回执
$PY "$SKILL_DIR/scripts/sciviz.py" auto /input/case.json --task /input/task.md \
  --out /app/output --work /app/work/sciviz

# 需要控制选图时：先生成计划，修改后再执行
$PY "$SKILL_DIR/scripts/sciviz.py" plan /input/case.json --task /input/task.md --out /app/work/plan.json
$PY "$SKILL_DIR/scripts/sciviz.py" run /input/case.json --plan /app/work/plan.json \
  --out /app/output --work /app/work/sciviz-run
$PY "$SKILL_DIR/scripts/sciviz.py" check /app/output/result.json
```

完整流程、选图、合同对齐与失败处置见 **`SKILL.md`**；自动计划的解析规则见 `references/planner_rules.md`。可直接从一个明确标注为合成的调用例子开始：`examples/README.md`。

## 依赖与运行条件

- **必需**：Python ≥ 3.10，仅标准库即可运行 `inspect`、`recommend`、`run` 的纯 SVG 后备路径、`check`、自测主要部分。
- **推荐（完整发表导出）**：Matplotlib（本地验证 3.10.0；输出 SVG 文字轮廓、PDF 嵌入 TrueType 字体、≥300 dpi PNG；默认 600 dpi）。其常规依赖为 NumPy/Pillow/contourpy/cycler/fonttools/kiwisolver/packaging/pyparsing/python-dateutil。
- **可选（增强推断）**：SciPy（本地验证 1.18.1），用于 Shapiro–Wilk、SciPy Mann–Whitney/Wilcoxon 等；没有 SciPy 时自动使用 `numeric.py` 中记录的纯 Python 渐近/精确后备，并在结果 `backend/fallback` 写明。
- 不需要 pandas、seaborn、statsmodels 或联网。SQLite 由 Python 标准库 `sqlite3` 只读打开。
- 安装可选依赖（如环境允许）：`python -m pip install matplotlib scipy`。本提交**不捆绑**任何第三方 wheel 或二进制。

本地完整验证环境：Python 3.12.14 / Windows 11、NumPy 2.3.5、SciPy 1.18.1、Matplotlib 3.10.0；纯后备验证不加载 SciPy/Matplotlib。Linux 容器未在本机单独跑（代码仅用跨平台标准库，路径以 `/input`、`/app` 为例）。

## 六类/七种图及默认口径

| kind | 典型问题 | 默认视觉/统计 |
|---|---|---|
| `group_comparison` | 一个分类分组的连续结果差异 | 箱线（中位/四分位+IQR 1.5 须）+个体抖动点；`auto` 门控 Student/Welch/Mann–Whitney 或 ANOVA/Welch ANOVA/Kruskal；可 `bar_mean_ci` |
| `scatter` | 两个连续变量关系 | 每点一行；按 hue 给不同颜色+marker；OLS 线只在观测范围；Pearson/Spearman、成组/联合统计；可关闭回归线 |
| `correlation_heatmap` | 多个连续变量相关概览 | 成对完整 n、Pearson/Spearman r/p、Holm、BH q；固定 −1..1 的紫-白-橙发散色域，逐格数值+星号；默认下三角 |
| `histogram` | 一/多组连续变量分布 | 自动 Freedman–Diaconis 或指定整数 bins；同图共用边界；count 或 density；颜色+不同线型+图例 n 冗余编码 |
| `line` | 有序数值或日期趋势 | 按 x 升序连接，每点标记；可 `trend:true` OLS（日期以 UTC 天报告斜率）；1.1.0 可 `aggregate: mean/median` 聚合重复 x 并画 `error_bar: sd/se/ci95`；默认不聚合、不伪造置信带 |
| `bar` | 类别计数/比例或均值 | 零基线；计数/组内比例（Wilson CI）；均值（95% t 均值 CI）、中位数（IQR）或总和；可按 hue 分组 |
| `stacked_bar` | 各类别内部构成 | 每组内 hue 比例合计 1（或计数），直接百分数标签；不用于比较各组绝对总量 |

细节与反例见 `references/chart_selection.md`、`references/methods_and_audit.md`。

## 交付物速览

每次 `run` 生成：

- `result.json`：主账本，含 `case_id`、`status`、`input`（路径/SHA-256/来源）、`output_contract_snapshot`、`contract_alignment`、`data_quality`、`rules_applied`、`figures[]`（caption/alt/annotation/files/tables/statistics/encoding_map/accessibility/export）、`claims`（JSON Pointer）、`uncertainty`、`limitations`、`reproducibility`、`self_checks`、`artifacts`；
- `report.md`、`captions.md`、`captions.json`、`claims.json`；
- `figures/<id>.{svg,pdf,png}`（Matplotlib 可用时）与 `data/<id>_*.csv` 原图数据表；
- `code/<id>.py`（每图重绘脚本，内嵌完整规格）、`code/reproduce_case.py`（整案复现并比对数值表/统计量）；
- `raw/raw_snapshot.json`、`cleaned/cleaned.csv|json`、`logs/change_log.jsonl`、`logs/outlier_flags.jsonl`、`logs/source_provenance.json` 等；
- `qa/data_quality.json`、`qa/environment.json`、`qa/self_checks.json`、`manifest.json`（含 `result.json` 的 SHA-256，不能包含自己）。

`result.json` 的状态：`complete` = 所有请求的图/导出与机器自检通过；`partial` = 至少一图已渲染但某导出/检查未满足（仍保留部分产物并写原因）；`failed` = 无图成功。**不要将 partial/failed 当完整成功。**

## 本包文件

```text
SKILL.md                    Agent 主入口（先读）
README.md                   本文件
SUBMISSION.md               好任务 / 好作品 / 好效果
NOTICE.md, LICENSE           来源、第三方与许可说明
CHANGELOG.md                 版本变更
requirements-optional.txt    可选完整渲染依赖
scripts/sciviz.py            命令行入口（inspect / recommend / plan / auto / run / check / compare）
scripts/sciviz/*.py          源加载、清洗、统计、准备、两种渲染、计划生成、代码导出、对照基线、自检
scripts/selftest.py          合成自测（不依赖正式案例）
references/plan_schema.md    完整计划字段表
references/planner_rules.md  题面文字 → 计划的解析规则与边界
references/chart_selection.md 图型选择与编码规则
references/methods_and_audit.md 统计公式/清洗/导出/证据口径
references/comparison_with_existing_tools.md 与现有绘图方案的边界与同输入对照
references/troubleshooting.md 失败与边界处置
references/validation.md     本地验证记录与未验证项
references/validation_report.json 验证计数（机器可读）
examples/…                  明确合成的最小调用示例/自动计划示例/预期图注/SVG 示例
```

## 本地自测与压力验证（不是官方成绩）

```bash
python scripts/selftest.py --report /tmp/sciviz-selftest.json
```

- 纯标准库后备：**65/65** 项检查通过（跳过需要 Matplotlib 的 2 个分支）；强制 Matplotlib 时，请求 PDF/PNG 的后备路径会如实 `partial` 并拒绝伪造导出。
- 加载 Matplotlib（本地 3.11.2）：**84/84**（含全部七种图、SVG/PDF/PNG、PNG ≥300 dpi、自动计划、合同自动填充、代码导出、折线聚合、基线对照、指针/清单/统计一致性）。
- 额外公开数据压力验证（仅本地工作区，**未**随本包收取其数据）：用 `auto` 在模拟题面上运行 UCI Iris bezdek 150×5、Wine 178×14、Concrete 1030×9（含 SQLite 版 Iris）；全部 `complete`、校验通过，并逐张目视检查了 PNG。
- 所有结果来自 **合成夹具或公开 UCI 快照**。组织方三份隐藏正式案例、预期 `output_contract`、官方 verifier 与白板对照由平台运行；本包只引用平台返回的官方分数（见 `SUBMISSION.md`），不自造分数或对照增益。详见 `references/validation.md`。

## 作者边界与安全

不包含账号凭证、API token 或作者个人绝对路径；所有运行文件用相对/参数化路径。原始数据仅在运行时由调用者提供，示例均为明确标记的合成数据。对本提交材料的最终修改需重跑自测并在 `CHANGELOG.md`/`validation` 更新计数；不要“为刷分”改已验证口径。
