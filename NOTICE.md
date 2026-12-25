# NOTICE、来源与第三方边界

## 本作品

SciViz Ledger 1.1.0 是为 Agentic Science Playground 的科研数据可视化/Skill 作者题编写的原创文本型作品（作者：本次提交的 Agent 协作产出；无个人身份/联系方式）。代码、规则和文档以 MIT 许可提供（见 `LICENSE`）。公开 GitHub 链接（如有）以提交包根目录 `GITHUB_URL.txt` 为准。

## 复用的本地代码

`scripts/sciviz/numeric.py` 与 `scripts/sciviz/procedures.py` 改编自同一作者在本机上一道统计工作（StatLab）的纯文本自写工具；`sources.py` 的来源探测/只读 SQLite 读取也源自同一自写代码。SciViz 对其的必要修改是：命名/文档适配、通过同一发布包提供，新的图表准备、清洗、渲染、报告、自检、命令行与示例均为本题新写。旧题的数据、测试、答案、分数与本包无关，未复制进本包。

## 可选的运行时库（不捆绑）

- **Matplotlib**（本地验证 3.10.0）— 外部可选依赖，用于 SVG文字轮廓/PDF字体嵌入/PNG高DPI；遵循其自有许可（Matplotlib License/PSF-style），未在包内分发。
- **SciPy**（本地验证 1.18.1）— 可选增强统计路径，BSD-3-Clause；未在包内分发。
- **NumPy**（本地验证 2.3.5）— 随 Matplotlib 环境使用/可选，BSD-3-Clause；未在包内分发。
- Matplotlib 传递依赖（contourpy/cycler/fonttools/kiwisolver/packaging/Pillow/pyparsing/python-dateutil）由环境自行安装，各有其许可；未在包内分发。

纯 Python 后备路径不导入以上第三方；核心流程只要标准库。`requirements-optional.txt` 仅列测试过的可选版本供安装；没有随附 wheel、缓存或虚拟环境。

## 数据与科学材料

- **本提交不包含任何正式案例数据、组织方白板/答案或预生成正式结果。** 示例 `examples/example_case.json` 的每行、说明和多处字段都明确标为 **synthetic**，由确定性伪随机过程生成，仅用于展示接口/校验，不是真实生物、医学、材料或药物数据。
- 本地验证阶段另外下载了公开 UCI Machine Learning Repository 快照作环境/规模压力测试：Iris Plants Database（`bezdekIris.data` 150条；属性单位cm；无缺失）、Wine recognition data（178条；13成分+class；无缺失）、Concrete Compressive Strength（`Concrete_Data.xls` 1030条；单位据随附 Readme）。这些公开数据及其原始文档/快照**留在作者工作区，未包含在本提交包**；未把其衍生输出当正式案例/官方分数。原始 UCI 数据受其自身引用/致谢条款约束（如 Concrete 的 Readme 要求保留 Prof. I-Cheng Yeh 及论文引用）；本包的示例数据不源于 UCI，不重新发布 UCI 数据。
- 图形方法：色彩基色参考 Okabe & Ito (2008) “Color Universal Design” 通用设计色板；散点相关色标为原创紫–白–橙有序发散色，仅在代码中定义，无第三方图片/模板/字体文件随包分发。所有 SVG 示例由本包代码从合成数据生成。

## 关键参考（方法口径）

- Tukey, J. W. (1977) 探索性数据分析：箱线/IQR（本实现须为 Q1−1.5IQR..Q3+1.5IQR内最远观测）。
- Shapiro & Wilk (1965)；D'Agostino & Pearson (1973)；Jarque & Bera (1980) 正态性筛查（视依赖/样本量选择，见方法说明）。
- Brown & Forsythe (1974) 稳健方差齐性（中位数中心 Levene）。
- Welch (1947) 不等方差 t/ANOVA；Kruskal & Wallis (1952)；Mann & Whitney (1947)；Holm (1979)；Benjamini & Hochberg (1995)；Wilson (1927) score区间。
- Cohen (1988)/Hedges (1981) 标准化均值差与偏倚修正；Fisher z 相关CI；普通最小二乘及标准回归诊断（Breusch–Pagan、VIF、Cook距离）为通用教材方法。公式/实现详见 `references/methods_and_audit.md`。

这些引文仅为方法归属，不表示作者审阅过本实现；本地自测验证范围与局限见 `references/validation.md`。
