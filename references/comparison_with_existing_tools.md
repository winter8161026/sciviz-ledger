# 与现有绘图方案的边界与同输入对照

## 1. 各方案负责什么

| 方案 | 负责的部分 | 不负责的部分 | 对本题的意义 |
|---|---|---|---|
| matplotlib 默认调用（`boxplot`/`scatter`/`hist` + `savefig`） | 画出图形；`savefig` 未指定 dpi 时使用 `rcParams["savefig.dpi"]`（默认 `'figure'`，即图形自身的 100 dpi） | 轴标目单位、图注、统计检验与假设、误差线定义、色盲冗余编码、数据表/来源/清单、字段填充 | 基础 Agent 最可能的产出形态；本包 `compare` 用它作为**代理** |
| SciencePlots 等样式库 | 期刊风格的样式表（字体、线宽、网格、LaTeX 排版） | 数据清洗留痕、统计口径、图注生成、证据账本 | 与本包正交：样式解决"像不像论文图"，不解决"数值从哪来、能否复算" |
| seaborn / pandas 绘图 | 声明式统计图（分箱、聚合、分组） | 清洗规则记录、假设检验门控、导出规格审计、合同字段 | 方便出图，但口径与证据需另行记录；本包不依赖它们，避免运行时依赖不确定 |
| SciViz Ledger（本包） | 数据 → 清洗留痕 → 统计（含假设门控与多重校正）→ 发表导出 → 图注/数值表/重绘代码/证据账本 → 合同字段 | 因果推断、实验设计、复杂模型、图像后期美化 | 把"图上每个数字可回查、换机器可重跑、合同字段齐备"做成默认输出 |

来源：matplotlib `savefig` 文档说明 `dpi` 默认取 `rcParams["savefig.dpi"]`（默认 `'figure'`）[matplotlib.pyplot.savefig](https://matplotlib.org/stable/api/_as_gen/matplotlib.pyplot.savefig.html)；SciencePlots 自述为"Matplotlib styles for scientific plotting"的样式库 [garrettj403/SciencePlots](https://github.com/garrettj403/SciencePlots)。以上对照是功能边界分析，不是性能基准。

## 2. 同输入对照怎么做（`compare`）

```bash
python scripts/sciviz.py compare /input/case.json --plan /app/work/plan.json --out /app/work/compare --skill-out /app/output
```

- 双方使用**同一份清洗表**与**同一组图型规格**（相同变量、分组、图型），差异只来自可视化流水线：代理侧用 matplotlib 默认样式与 `savefig` 默认值、原始列名作标签、不写图注/统计/数据表/来源。
- 12 项清单全部是机器可核验的：PNG pHYs 元数据中的 dpi、轴标目是否含单位、多系列图是否有图例/色条、图注是否含 n 与区间定义、是否报告统计量、色盲安全色板与冗余编码、计数柱零基线、相关色域固定 [-1, 1]、逐图数据表与源行号、来源哈希与清洗日志、独立校验、重绘代码。
- 输出 `baseline_comparison.json/.md`，逐项给出双方证据；两项（零基线柱、无热图时的色域项）对双方都成立，说明对照没有偏置。
- **不声称**：代理不是平台基础 Agent（模型会写更完整的脚本，也会犯错）；质量与效率增益以平台固定案例的双条件重复运行为准。墙钟时间只覆盖本地渲染。

## 3. 本地结果（公开 UCI Iris 快照，两图）

Skill 12/12，代理 3/12（零基线柱、无热图时的色域项、脚本存在）；代理 PNG 为 100 dpi。完整记录见 `references/validation.md`。
