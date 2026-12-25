# 本地验证记录（仅工程自测，不是官方成绩）

## 0. 1.1.0 增量验证（2026-12-26，Asia/Shanghai）

环境：Python 3.12.14、Matplotlib 3.11.2（完整路径）/ 仅标准库（后备路径），Windows 11。

| 套件 | 通过/总数 | 失败 | 跳过 | 新增覆盖 |
|---|---:|---:|---:|---|
| 纯标准库后备 `selftest.py --skip-optional` | **65/65** | 0 | `mpl_full_export_branch`、`baseline_proxy_comparison` | 单位后缀、标签、题面导出提示、字段提取、否定式离群语句、自动计划（图型顺序、`y against x`+hue、Holm、主题、局限、合同字段）、`auto` 端到端、合同自动填充与未映射键报告、代码导出可编译并入清单、折线聚合与误差线定义 |
| Matplotlib 完整路径 `selftest.py` | **84/84** | 0 | 无 | 上述全部 + 基线代理对照（低分辨率、无图注/统计/来源、公平项两侧一致、PNG pHYs 解析） |
| 另一套 Python 3.12（无 Matplotlib，模拟精简容器）`selftest.py` | **65/65** | 0 | 同纯后备 | `auto` 在题面要求 PNG+PDF 时如实为 `partial`，失败项全部是 `requested_exports_present`（三图均产出 SVG，未伪造 PNG/PDF） |

`auto` 在公开 UCI 快照 + 模拟题面（**本地工作区，不随包交付；不是组织方案例**）上的实际运行，均 `complete` 且 `check valid:true`：

| 本地案例（公开快照） | 行×列 | 自动计划的图 | 自检 | 目视检查 |
|---|---:|---|---:|---|
| Iris bezdek（题面要求箱线+两两 Holm、按种着色散点、300 dpi、PDF、90 mm、字段、小提琴图） |150×5|箱线（Welch ANOVA + 3 对 Holm 括号）、散点（3 组 OLS/Pearson）|22/22|箱线括号与统计框无遮挡（修正两次布局后）；散点统计框不遮数据点|
| Wine（Pearson 热图全部数值特征、Kruskal 组比较、直方图、180 mm/600 dpi、`key_findings`） |178×14|12 变量热图、2 张组比较、直方图|33/33|12×12 热图逐格数值/星号可读|
| Concrete（散点回归、直方图、均值-龄期折线、300 dpi/90 mm、`NA` 缺失码、删除重复、`key_findings`） |1030→1005×9|散点、直方图、14 个均值点的折线|27/27|折线聚合后为 14 个标记（修正了首版坐标轴方向与未聚合问题）|
| Iris SQLite 只读库（箱线、每物种计数柱图） |150×6|箱线、柱图|21/21|柱图 y 轴标签为计数（修正了首版继承标签问题）|

同输入对照（`compare`，Iris 两图）：Skill 12 项清单通过 12 项（修正图例/图注判定后），matplotlib 默认代理通过 3 项（零基线柱、无热图时的色域项、脚本存在）；代理的 PNG 为 100 dpi、无图注/统计/来源/数据表。该代理**不是**平台基础 Agent。

官方记录：v1.0.0 以 attempt 171519 提交，平台 Harbor 评分为 **71/100**（`partial`，评语 "Solid — refine for a more complete and rigorous solution"）；该次没有 GitHub 链接。1.1.0 的官方分数以平台返回为准，本文件不预填。

---

以下为 1.0.0（2026-12-20）的历史记录。

本文件记录 **2026-12-20（Asia/Shanghai）** 在本机完成的验证。所有数据为**明确合成的测试夹具**或**公开 UCI 快照的本地压力测试副本**；均不是组织方隐藏的固定三案例、正式答案、平台白板或官方分数。本会话没有执行 `playground submit`，无 attempt ID、无官方成绩/排名/相对增益。机器可读摘要见同目录 `validation_report.json`；完整运行产物/测试临时目录在工作区 `9562cc8d-work`，**不随提交包交付**。

## 1. 环境与依赖

- Python **3.12.14**，Windows 11（`Windows-11-10.0.26300-SP0`），运行于作者本地隔离工作区（非提交路径）。
- 可选完整路径：Matplotlib **3.10.0**、SciPy **1.18.1**、NumPy **2.3.5**，来自仅放在工作区隔离目录的 wheel；**没有把 wheel/二进制依赖打入提交**。
- 纯后备路径：从 `PYTHONPATH` 移除上述隔离目录后执行；没有加载 SciPy/Matplotlib。`numeric.py`/`render_mpl.py` 的可选导入路径因此走 stdlib SVG fallback 和纯 Python 统计后备。
- 未在 Linux 容器单独跑；Windows 上用了绝对/相对路径和 UTF-8；代码只用跨平台标准库/库API，但这是迁移假设，不冒充已跑。
- 字体：本机 Matplotlib 选择 DejaVu Sans（示例/测试标签为英文），未对这些拉丁图做中文实际导出测试；CJK 字体自动回退路径已写代码，但本次真正的 PNG 目视为英文标签。无字体文件被捆绑。

## 2. 最终自测（合成夹具，唯一可重复计数）

命令（在包根目录；纯后备用系统 Python 且不设 `PYTHONPATH`）：

```bash
python scripts/selftest.py --tmp <workdir>/tmp_pure --report <workdir>/selftest_pure.json
PYTHONPATH=<isolated optional deps> python scripts/selftest.py --tmp <workdir>/tmp_full --report <workdir>/selftest_full.json
```

| 套件 | 通过/总数 | 失败 | 跳过 | 覆盖 |
|---|---:|---:|---:|---|
| 纯标准库后备 | **44/44** | 0 | `mpl_full_export_branch`（未安装/不加载 Matplotlib，正常跳过） | 数值/主题边界、清洗逐格/去重/离群、inspect、recommend、CSV+SQLite载入、七种图纯 SVG 端到端、XML 合法、声明/合同/extra_result/claims指针、manifest 校验、请求PDF/PNG时如实 partial且不伪造 |
| Matplotlib+SciPy+NumPy | **57/57** | 0 | 无 | 前述全部（Matplotlib分支替换SVG完整路径）+ 七种图 SVG/PDF/PNG、回读PNG DPI、SVG文字路径设置、统计计算、清单/指针验证 |

`scripts/selftest.py` 的实际检查数不是官方分数；通过只证明本工具在合成夹具上按实现口径运行/自检。自测失败/异常路径也被测试（不支持图型拒绝、缺列拒绝、后备缺请求格式为partial等）。

## 3. 最终运行回归（最终代码版本）

以下都是实际跑完的 `sciviz.py run`，并在跑后逐项调用 `sciviz.py check result.json`，全部列出的 `complete` 运行 `valid:true, errors:[]`。计数为 `self_checks.passed_count/total`；`warnings`即使非空也真实写进结果。

| 运行/数据来源（仅本地） | 行×列 | 图数 | 状态 | 自检 | manifest 文件数 | 备注（非官方） |
|---|---:|---:|---|---:|---:|---|
| 合成主夹具 `VALIDATION-SYNTHETIC-001` (300dpi, 全部格式) |37×10|7|complete|**52/52**|50|七种图全渲染；1条缺失→null、1组重复仅标记、5个IQR标记保留；唯一warning是热图成对n变（34–37）|
| 合成非默认分支 (包含90mm/600dpi窄图、Spearman、density、numeric line、bar mean/proportion、MAD分组离群) |37×10|7|complete|**52/52**|49|显式Welch ANOVA、full热图、density、按组MAD、均值CI/比例CI/直接标签；预期warning：1行缺x、相关n变 |
| 合成显式 `drop_exact` |37→36×10|1|complete|**16/16**|23|删除1条重复；`change_log.jsonl` 含删除原行号；ANOVA显式分支 |
| 公开 UCI Iris **bezdekIris.data** 归一化本地CSV |150×5|3|complete|**28/28**|32|箱线/散点/热图；组n=50 each；无warnings；**仅本地压力**|
| 公开 UCI **Wine** 本地CSV |178×14|3|complete|**27/27**|32|13变量相关热图+散点+3类proline组比较；**仅本地压力**|
| 公开 UCI **Concrete** 从xls转本地CSV |1030×9|3|complete|**27/27**|31|n=1030散点+9变量热图+直方图；**仅本地压力**|
| 公开 Iris 的本地只读 **SQLite**（measurements 150行 + lookup_note 2行） |150×6|3|complete|**27/27**|32|显式`table:"measurements"`；SQLite provenance/storage classes/只读查询；**仅本地压力**|
| 正式请求PDF/PNG但强制禁用Matplotlib (`SCIVIZ_DISABLE_MPL=1`，纯后端) |37×10|7|**partial**|**38/45**|36|7张真实SVG已出；7项`requested_exports_present`失败（缺PDF/PNG）；`run`退出3，`check valid:false`并指出原因；**没有伪造PNG/PDF** |

公开 UCI 数据来源 URL/快照文件哈希在 `validation_report.json`（`public_uci_input_checksums_local_only`/`public_uci_source_urls`）；原始文件/归一化 CSV/SQLite 均在作者工作区，不随包分发。它们是公开压力数据，不是组织方正式新案例。标准化仅改列名/数值表示/存成测试用 CSV/SQLite；没改变数值；未将其结果用于任何官方声称。

## 4. 目视检查与修复记录（已实际打开 PNG 逐张看）

实际检查了：

- 合成主运行7张 PNG（300dpi，180mm），以及窄幅90mm/600dpi均值柱图、密度重叠直方图、均值柱图等非默认分支；
- 公开 Iris 3张、Wine 3张（13×13热图长名）、Concrete 3张（1030散点/直方图）的PNG；工作示例600dpi的箱线图/热图PNG也查看；示例SVG随后从同一次运行复制，未手改。

发现并修复：

1. `p = < 0.001` → 统一改为 `p < 0.001`；图注/claims/图内一致。
2. 日期 OLS 的每秒斜率小数太小 → 标注/趋势表以 `/day` 报告（结果同时保留 per-x-unit 与 per-day）。
3. 相关热图的长变量名换行与位于下方的 n 范围脚注重叠 → 变量名不任意拆词，用图级 `supxlabel` 让布局引擎为脚注留空间；Wine 13变量图重新目视为可读。
4. 90mm单栏宽图初版出现 constrained-layout 崩溃/标注溢出 → 标题/统计框按宽换行、窄图默认高度略降；600dpi重跑通过；不再有 UserWarning/裁切。
5. 多组直方图的密集 hatch 叠加在重叠区像交叉阴影 → 改浅填充+不同实/虚/点线型+图例n，保留多个系列可辨性。
6. 显式 `drop_exact` 后重复行索引越界 → 在删除前保存原始flagged ids；`drop_out` 16/16。
7. 无 `output_contract` 的案例被误判合同回显失败 → 只在合同非空时检查；Wine/Concrete/SQLite重跑 complete。
8. `by_group:false` 的散点同时显示两遍整体 Pearson → 去掉重复的 pooled 描述行。
9. 纵轴/色标/图例等经目视确认默认英文标签、单位、色条、n=、星号、图内统计框与实际数据同源；最终PNG 600dpi像素尺寸/DPI自检通过。
10. 发布审计发现相关热图初版 `imshow` 会在 SVG 中嵌入 base64 位图，换成 `pcolormesh` 后 colorbar solids 仍默认 rasterized（同样嵌 PNG）→ 热图改 QuadMesh，并对 colorbar `solids.set_rasterized(False)` + `set_antialiased(False)`；重新生成示例/主夹具/Wine热图并目视通过，最终三份示例 SVG XML 审计不含 `<image>`/`data:image`/外链/脚本，热图单元、对齐、颜色条、文字均正常（Matplotlib SVG文字为路径）。

目视是定性人工/本Agent审阅，非眼动/读者研究；没有声称正式期刊录用或认证。PDF仅设置Type42与生成成功；**未用独立PDF解析器逐字体检查嵌入**（Pillow用于PNG DPI回读；PyMuPDF未安装）。SVG文字在Matplotlib路径由配置转路径；未逐字形验证轮廓覆盖。

## 5. 未验证、不可声称

- **组织方固定三个正式案例**未下载（CLI `task download --challenge-id challenge-9562cc8d ...` 返回 `datasets: []`；只有 `task.md/challenge.json/config.json`；`resources`仅有名称无附件URL/合同正文）；正式 `/input/case.json` 实际字段/合同未知。没有正式案例的实际输出、分数或排名。
- **没有官方对照**：未运行基础 Agent vs 加载 Skill 的固定白板比较，不能写“+X分/优于基线X%”；`SUBMISSION.md`只列本地工程证据与机制性增量，并明确未验证。
- 1.0.0 当时没有提交（遵守用户"不要提交"）；该版本随后于 2026-12-19 以 attempt 171519 提交并取得官方 71/100（见第 0 节）。任何本地计数均非官方分数。
- 未做Linux/Docker容器实跑；未做网络依赖安装时离线环境验证（离线应走stdlib SVG partial，不应用下载依赖）；未测试极大（百万行）数据集性能、二进制BLOB原始数据、多表JOIN SQL复杂查询、时区含夏令时本地时间语义（naive当UTC）、配对/聚类/加权/生存模型。
- 1.0.0 未创建/验证 GitHub 公开链接，未填写 GITHUB_URL.txt，不申请额外 5 分；1.1.0 的 GitHub 状态以 `GITHUB_URL.txt` 是否存在及其内容为准。
- 不证明原始公开/真实数据的科学有效性或代表性；不从公开UCI快照的结果推导隐藏案例结果。

## 6. 复验建议（对收到本包的评审/下一位Agent）

1. 查看 `SKILL.md` 的 frontmatter/流程、本目录 `validation_report.json`。
2. 在包根运行 `python scripts/selftest.py --skip-optional`（无需第三方）；若环境有 Matplotlib/SciPy可运行完整 `selftest.py` 并核对版本/计数；注意不同系统/依赖尾数可能不同，报告自己的环境。
3. 用 `examples/example_case.json`+`example_plan.json` 在包根运行 `run`/`check`，打开导出的PNG目视；它是合成示例，不能写正式结果。
4. 若正式平台运行后得到真实 `/app/output/result.json`，以该次实际 `status/self_checks/warnings/limitations`与平台官方分数为准，更新维护记录而不是沿用本文件的本地数字。
