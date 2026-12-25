# 方法、统计口径与证据账本

本文件对应本提交的实际代码（`scripts/sciviz/`），不是泛泛的方法综述。完整数字保留在 `result.json`；图内/`report.md`只做显示舍入。若代码与本说明不一致以运行后的 `statistics` 字段与源码为准；本地验证见 `validation.md`。

## 1. 输入、原始快照与哈希

- **来源**：`sources.inspect_case` 枚举内嵌 JSON 候选表/文件引用；`load_source` 读取 `case_json`（records / columns+rows / 列式等长数组）、文本表（分隔符嗅探；UTF-8/BOM/GB18030/cp1252 探测）、JSON 根表、SQLite。`auto` 的选择规则/说明写入 `result.json.data_quality.source_notes` 与 `input.source_spec_used`。
- **SQLite**：只读 URI `mode=ro` + `PRAGMA query_only=ON`；仅接受 `SELECT/WITH/PRAGMA` 开头，否则拒绝。记录 sqlite 版本、文件 SHA-256、实际 SQL、表/视图 schema、各列 `storage_class_audit`（TEXT/INTEGER/REAL/BLOB/NULL 的 COUNT）。不会把声明是 TEXT 的数值静默当 REAL：类型审计和实际按图解析一起保留。
- **原始快照** `raw/raw_snapshot.json`：`columns`,`rows`,`provenance`,`table_sha256`,`row_number_base:1`；不改源格式里的原始值。写文件后计算快照文件 SHA-256（`reproducibility.raw_snapshot_sha256`）。
- **表内容哈希**：`raw_table_sha256(columns,rows)` = SHA-256(UTF-8, `ensure_ascii=False, sort_keys=True, separators=(",",":")` 的 `{"columns":[...],"rows":[[...按columns顺序...]]}` JSON)。清洗后哈希使用 `["__row_id__"]+原列` 与清洗行；两者均在 `reproducibility`。
- **行号** `__row_id__` 从 1 计，对应来源表的逻辑顺序（SQLite SELECT 返回顺序/SQL 无 ORDER BY 时不保证业务唯一顺序；因此结果同时记录 query）。每张图的绘图数据/相关对/分箱表都带源行号或可回推定义。

## 2. 清洗与数据质量

1. **缺失码**：对每列取全局 `missing_codes` + `missing_codes_by_column[col]`，仅当值为 `null`、空串或去空白的字符串等于声明码时设为 `null`；其他文本/数值原样保留。每个由声明码改变的单元格写 `change_log.jsonl`（`row_id,column,action:"missing_code_to_null",before,after,rule`）。`missing_by_column_raw` 计原始 null/空串/声明码，`missing_by_column_clean` 计清洗后 null；`changed_cells_to_null` 计声明码改动，`n_changes`=改动日志行数（含删除重复）。
2. **数值解析**：`to_number` 只接受有限 int/float 或可本身解析为有限 float 的非空文本（拒绝 bool、空、inf/nan、带单位文本如 `"12 mg"` 不会被偷剥单位）。解析失败只在依赖该列数值的当前图排除并在 `figures[].statistics.excluded.invalid_*_examples`/`parse_audit` 记录；`data_quality.numeric_coercion_audit` 汇总 `n_numeric_ok/n_null/n_non_numeric`、前20例与政策。不插补。原值/清洗表不改数字。合法 0 保留。
3. **完全重复**：按清洗后的整行（所有列，经上述缺失规范化）做 canonical SHA-256；分组记录在 `data_quality.duplicate_groups`。默认 `flag`：保留所有行，`duplicates_flagged_count=Σ(group_size−1)`、`duplicate_rows_flagged`列原始行号。`drop_exact`：每组保留首行（原行号最小/旧顺序），每个后续副本记录 `drop_exact_duplicate` 变更、原行号与保留行；`duplicate_rows_dropped` 列出；“n_rows_raw − dropped = n_rows_clean”为自检项。不做近似/主键去重，不自动判定“看起来像重复”。
4. **离群筛查（只标记）**：IQR 的 Q1/Q3 用 R type-7 分位数（与 NumPy/pandas线性插值一致）；fence=Q1−1.5IQR/Q3+1.5IQR，严格 `<下限或>上限` 标记；IQR=0 时记录说明并按退化阈值（超出中位区间的值会标；不当作错误）。MAD：|x−median|>3.5×1.4826×MAD；若缩放 MAD=0 不标。可选 `group_by` 在各组内算阈值。`outlier_flags.jsonl` 逐条含 row_id,column,value,method,group；`outlier_screening` 摘要/阈值/标记行；**永不删除、缩尾或替换**，主分析/图均保留。异常数量为0不是“证明无异常”。
5. **`n_changes`**：只统计实际值改动（缺失码转 null + 显式重复删除），不把仅标记的离群/重复算成修改。`rules_applied` 记方法/参数/效果。

## 3. 描述统计与区间

- `numeric_descriptives(xs)`：n；mean=算术均值；sd=样本标准差（ddof=1）；quantile 用 R type-7（h=(n−1)q 线性插值）；Q1/Q3/median/IQR/range/min/max/偏度(无偏估计，SciPy可用时优先)/峰度。均值 `confidence`（默认0.95）CI：`mean ± t_{1−α/2,n−1}·s/√n`，n<2 或 s=0/不可计算返回 `null`。`result` 中保留全浮点值（有限）；显示格式化四有效位左右/p<0.001特判。
- 分位数/CI 是边际统计，不解决选择偏倚、测量误差、混杂、配对/聚类；本 Skill 的核心推断框架假定独立观测（未做复杂设计调整）。
- `alpha` 默认0.05；图上写“significant/not”仅在结果统计字段有 `significant_at_alpha`，最终解释仍需效应量与不确定性，不以 p 二值化下结论。

## 4. `group_comparison` 的检验路径与效应

### 4.1 假设筛查

- 正态性 `nm.normality_test(xs,alpha)`：SciPy 可用且 3≤n≤5000 → Shapiro–Wilk；n>5000 → D'Agostino K²；无 SciPy 且 n≥20 → Jarque–Bera 渐近（标 `stdlib`）；n<20 无 SciPy → `normal_at_alpha:null` 并说明。全常数/零方差不做正态检验。
- 方差齐性：Brown–Forsythe（对 |x−group median| 做单因素方差分析），`nm.levene_test`；输出 F(df1,df2),p,equal_at_alpha；组需每≥2且非全常数。
- 这些筛查只帮助选择方法；n 大时微小偏离可能显著，n 小时可能检验力低；显式选方法/仅描述始终允许。不能把“未拒绝”叫“证明相等”。

### 4.2 `auto` 规则（按实际组数）

| 组数 | 条件 | 默认检验 | 效应/说明 |
|---:|---|---|---|
| 2 | 两组 `normal_at_alpha is True` 且 Brown–Forsythe 不拒等方差（`True`） | Student 两样本 t | `procedures.student_t_two_sample`；合并方差，df=n1+n2−2；均值差 CI；Cohen d / Hedges g（g的CI用非中心t，SciPy不可用时正态近似并标 fallback） |
| 2 | 两组正态且 Brown–Forsythe `False` | Welch t | Welch–Satterthwaite df；Welch均值差CI；同上标准化效应 |
| 2 | 任一组非正态或正态性无法确立, or 方差检验不可用 | Mann–Whitney U | 秩和/中位数比较；`rank_biserial`=(2U1/(n1n2)−1)，概率优势=(rrb+1)/2；SciPy可用时其 M-W，精确/渐近说明在 `test_variant` |
| ≥3 | 所有组正态且等方差不拒 | one-way ANOVA | F(df1,df2),p；η²,ω²（截断）+ε² |
| ≥3 | 所有组正态且方差不等 | Welch ANOVA | 加权力矩；η² effect（效应） |
| ≥3 | 否则 | Kruskal–Wallis H | df=k−1；ε²=(H−k+1)/(n−k)，截断≥0；ties校正；SciPy结果另存 |

显式 `test`：`student_t`/`welch_t`/`mann_whitney`（仅2组）、`anova`/`welch_anova`/`kruskal`（≥3组）直接按对应过程，但仍会在 `assumptions` 记正态/方差诊断（“显式选择不表示假设检验通过”）；`none/off/false` 只报告描述/图，不给 p。
`procedures` 与 `numeric` 中 p/CI 全部双侧（除特别注明）；不可计算（样本不足/零方差/奇异）返回 `null` 及 `note`，不会变成 p=0。

### 4.3 效应量与 CI

- Student/Welch：`effect_size.cohens_d = (mean1−mean2)/pooled_sd`，`hedges_g = d·J(df)`，`J≈Γ(df/2)/(√(df/2)Γ((df−1)/2))`（用lgamma）；非中心 t CI 若 SciPy `nct` 可用，否则正态近似并明确标记。均值差CI用各自df/t界。
- Mann–Whitney：`rank_biserial`、`probability_superiority`；不编 Cohen d。Kruskal：ε²；ANOVA：η²/ω²；Welch ANOVA：加权η²。都以 `effect`/具体键为准。
- `posthoc:"holm"`（仅≥3组，且计划给非 none 值）：对全部组对做双侧 follow-up：ANOVA系列用 Welch t（pairwise，不依赖等方差，避免选两组后重新做方差门控）；秩系列用 Mann–Whitney；`procedures.adjust_family`给出 raw p、Holm step-down、BH q（BH也存作参考但不是主校正）；写入 `statistics.pairwise` 及 `data/<id>_pairwise.csv`。它只作探索性 follow-up；未 plans posthoc 则不做、不画全部显著性括号。
- 自动组比较不自动做配对/重复测量/协变量调整/等效性，不产生因果效应。

## 5. 相关、热图与回归

### 5.1 Pearson / Spearman

- Pearson r：均值中心化/平方和，夹到[−1,1]；Fisher z CI：`tanh(atanh(r) ± z_{1−α/2}/√(n−3))`（n>3）；p 用 t=r√((n−2)/(1−r²))，df=n−2，双侧；完美|r|=1 时按方向给p 0/1，不产生无限大CI。零方差 r=null。
- Spearman ρ：对 x,y 分别平均秩（ties）后 Pearson；p 用同一 t 近似/df=n−2；CI 用 pairs percentile bootstrap：`bootstrap_B`（默认散点199，可设0）次有放回抽行，每次重算秩相关，取 `(1−α)/2` 与 `1−(1−α)/2` 分位（type7），seed=`bootstrap_seed` 默认20261219固定。报告 `bootstrap_resamples,seed,ci_method`。B小时CI不稳定，需说明；B=0则CI null但点估计/p仍在。
- 散点 `correlation:"auto"` 主=Pearson；也保存 Spearman 作为敏感性；显式 Spearman 时主=Spearman。相关只度量线性/单调关联；不排除混杂/离群/组混合；组内 vs pooled 分开（`by_group`）。
- 热图：对每对列取共同非空数值行；n<3或任一零方差→null/NA。Pearson 或 Spearman 的点估计/双侧p同上述公式（热图 Spearman B=0 不报CI）；保存对称r/p矩阵、n矩阵；每个可检验唯一对做 `procedures.adjust_family`，写 `p_value_holm,q_value_bh` 及矩阵 `p_holm_matrix,q_bh_matrix`；星号只以BH q<alpha为准，alpha来自 `statistics.alpha`。热图是探索工具，不用于宣称“独立预测因子/因果”。

### 5.2 简单/多元 OLS（散点仅简单一元）

`procedures.linear_regression(y, predictors, confidence, alpha)`：

- 设计矩阵含截距，普通最小二乘（纯Python矩阵求逆；不提供加权/稳健Huber/聚类）。系数β、标准误SE、t=β/SE、双侧p（df=n−p参数数）、每系数CI=β±t_{crit}·SE。`predictors` 名保留；散点用一元，输出 `intercept`、`slope`、`slope_ci`、`r_squared`、`adjusted_r_squared`、F检验、RMSE、斜率p、完整回归结果（含诊断）。
- R²=SSR/SST；调整R²=`1−(1−R²)(n−1)/df_res`，其中 `df_res=n−p`、p为含截距的参数个数（一元时 n−2）；F=(SSR/k)/(SSE/df_res), df_model=k, df_res=n−k−1；若 SSE=0 或不足，相应F/p为null；不可测时返回 `testable:false` 与 note，不画线。
- 诊断（完整 `result` 保存）：残差 Shapiro/D'Agostino/JB according availability；Breusch–Pagan LM=n·R²(残差平方对X辅助回归)，df=k，p；VIF（每个预测子对其它预测子回归；k>1；k=1=1.0）；Cook 距离阈值4/n 与 leverage>2p/n 的筛查行号（只是标记，**不自动删点**）；残差正态/同方差等假设是近似的，需要看图/设计。
- 回归线仅连接模型在观测到的 x_min/x_max 的预测（`y_at_x_min/ max`），不外推、不画预测/置信带；`slope` 的单位是每1单位x的y变化，不能作因果效应。高杠杆/强影响点由诊断列出供讨论，不能偷偷删。

## 6. 其余图的数值/视觉口径

- **直方图**： pooled x（或各组）共同等宽边界。FD宽 `2·IQR/n^(1/3)`，bins=ceil(range/width)，夹到5–60；IQR=0 时 Sturges=ceil(log2 n+1)同样 clamp；可传整数1–200。每观测 `bisect_right(edges,x)−1`，最后一箱包含右端。`counts`是绝对频数；`density=count/(group_n·bin_width)`（组内积分为1）；`proportion=count/group_n`。`..._bins.csv`给每组的每箱 count/proportion/density/edges。count 与 density 高度含义不同，caption写明。
- **线**：x日期转为UTC epoch秒，ISO输出规范；数值x直接。每组按 `(x_numeric,__row_id__)` 升序；markers每个观测；不生成平滑/置信带。可选趋势与OLS同上，日期斜率显示 `slope_per_x_unit×86400` 即 `/day`；`trend`表两列都有。自相关/重复x需自行注意，不自动推断。
- **柱**：计数只计有效完整x（有hue则也需hue非空），无效/缺失仅在 current fig排除并记 excluded 计数；空组合 `value:null` 不补0。`normalize:"proportion"`分母是该 x 的全部有效hue行总数（跨hue）；Wilson区间95%：p̂=n_ij/N，`den=1+z²/N`，中心/半径标准公式（`numeric.wilson_interval`），n=0为null。均值柱 y=算术均值，CI来自 `numeric_descriptives` 的 `mean_ci_95`（每格n<2/零方差→null且warning）；中位数柱=Q2，误差线=Q1,Q3（IQR，不是CI）；总和柱=Σy无误差线。y轴所有情况强制从0起并留标签/注释空间；`..._bars.csv`含x,hue,n,value,error_low,error_high,row_ids（可回原行）。比例柱显示为百分比刻度；count仍整数刻度的计数。
- **堆叠柱**：计数 c(x,hue)（缺x/hue排除）；`proportion=c/Σ_hue c`，每x合计1（浮点误差<1e-9，经自检测试）；`bottom`为 hue顺序累计；空为0；不计算/画误差带；图内百分数四舍五入可能看起来合计不是100（如54+46=100；四舍五入在少数类别可99/101，真值在表）。`normalize:"count"`则原始计数堆叠。颜色+hatch+直接标签冗余。
- **离群/缺失在图中**：不替换；箱线须是到1.5IQR内最远*实际观测*，散点包含被flag的点；缺失/无效排除数来自每图统计/excluded，不进入汇总；`data_quality`全表统计依然保留全行（除非明确drop_exact）。

## 7. 图—数据—结果绑定与自检

- **单次计算复用**：`charts.prepare_figure` 对每个图只算一次统计/汇总，返回 `stats`、`plot_rows`、`series`, `annotation`, `caption_auto` 等；`render_mpl`/`render_svg` 只消费该对象画 mark/annotation；`reporting` 的 caption/report来自同一对象；`data/*.csv`从同 `plot_rows` 写成。不存在渲染器为显示另算一个数的情况。`figures[].evidence.marks_and_annotations_from_same_prepared_data=true` 是设计事实而非声称独立验证视觉像素。
- **编码映射**：`encoding_map` 记录 x/y位置、分组顺序、每条线/颜色/marker/hatch/line style 对应的变量/层；散点每个mark对应CSV的一行 `__row_id__`；热图颜色与文本用同一 `r_matrix[i][j]`、星号与BH q同格；hist bins/edges与counts同 `bin_rows`；bar误差线定义/高度/ n同 `bars`；堆叠 bottom/top/value同 `segments`。
- **无障碍审计**：sRGB相对亮度线性化（WCAG公式），在白底对比度、相邻系列灰度亮度差<0.06列出需靠冗余编码的对；颜色来自Okabe–Ito（或用户给的合法色）。它不做像素灰度/色盲模拟，不保证所有印刷机；最终由运行 Agent 视觉检查。
- **自动机器自检**（`qa/self_checks.json`与result：total/passed/all_passed/failed）：case_id 非空；raw snapshot文件SHA与内容重算哈希；清洗行守恒；change_log行数一致；所有请求图rendered；每图请求格式集合与导出集合一致+每个文件SHA校验；PNG≥300dpi（当产生PNG）；图注/x/y label非空；绘图表存在+哈希；统计p/q在[0,1]；claim JSON Pointer全可解析；结果可严格JSON序列化（非有限转null）；不出现明显API token模式；若原合同非空，已回显。
- `check` additionally重验每个figure/data table的SHA、claims指针、manifest列出文件/哈希及是否有未列出的文件；`verify_result.valid` 仅当无错误。`status=complete`须全部请求图成功且自检全过；fallback缺请求格式→`partial`；无图成功→`failed`；计划/输入错误→CLI退出2。`warnings`可存在（如缺失致n变、轴标签继承、字体替换），不因为warning自动判失败，但必须在答复/图注说明。

## 8. 可复现、版本与明确限制

- `reproducibility`存 case_sha256、plan_sha256、raw_snapshot/表哈希、cleaned表CSV hash、全部脚本源码哈希、运行命令、cwd、Python/平台、NumPy/SciPy/Matplotlib实际版本、随机性说明。`qa/environment.json`也存。`manifest.json`列出所有文件SHA-256但不含自身（无法含自己的哈希）。
- 可复现口径：同一代码+同一依赖版本/输入，统计与图数据应一致（数值最后一位可能因库版本/浮点平台略异）；`generated_at_utc`/manifest时间戳会不同，因此**文件SHA逐字节可能不同**；应比较语义数字、图表映射和源/计划hash，不把时间戳变化叫“结果变了”。抖动种子固定由图id；可选bootstrap固定seed，默认用SciPy与否可能在末位/p小差别，结果里记录backend/fallback。
- 本Skill不声称：完整推断模型、因果、稳健/加权HC、聚类/重复测量/配对、生存、预测泛化、自动分类编码/单位换算、多面板拼图、真字体嵌入的纯SVG后备、任何官方评估分数或相对白板增益。数据/任务缺失时写 `limitations/uncertainty`，不编造。
