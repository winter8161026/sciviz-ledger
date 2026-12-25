# 失败、异常与边界处置

先读 `/app/output/result.json` 的 `status, errors, warnings, self_checks.failed, figures[].error`；若命令退出2，读 stderr 的结构化错误（`SCIVIZ_DEBUG=1` 可加栈，仅调试用）。**不要手改图、统计数字、manifest 或把失败状态改成 complete。** 修数据口径/计划后重跑。重跑自己的输出目录可在 `run` 加 `--overwrite`；不要覆盖平台或用户的无关目录。

## 常见错误速查

| 现象 / 消息 | 原因 | 正确处理 |
|---|---|---|
| `python ... sciviz.py: No such file` | `SKILL_DIR` 不是本包根目录 | 以 `SKILL.md` 所在目录设 `SKILL_DIR=/skills/weekly-skill`（或实际安装路径）；用 `$PY` 指向有Python3.10+的解释器 |
| `ModuleNotFoundError: matplotlib` / `partial` 且 warning 提 stdlib fallback | 环境无 Matplotlib，或导入/导出失败 | 已保留真实 SVG，可读/交付为 partial；如任务严格要求PDF/PNG，环境允许时安装 Matplotlib 后重跑。**不要**把SVG改后缀叫PDF/PNG，也不要说有300dpi。纯SVG主题 `formats:["svg"]` 时 fallback 可 complete（仅SVG） |
| `No module named scipy` | SciPy可选缺失 | 自动用 `numeric.py` 的纯 Python 后备（Shapiro不可用→按n D'Agostino/JB或小样本转秩），结果有 `backend/fallback`；可继续，必要时说明。不必声称做了Shapiro |
| `output directory is not empty ... use fresh or --overwrite` | 输出目录已有文件 | 若确是本轮自己生成的旧尝试，`--overwrite`重跑；否则换新目录，如 `/app/work/run2`，验证后复制到 `/app/output`。别删除来源不明的目录 |
| `plan.figures must be a nonempty list` / `plan.figures[i].id must match ...` / `duplicate figure id` | 计划结构错/图 id 非法重复 | id用字母开头、仅字母数字`._-`；至少一张图 |
| `figure 'x' has unsupported kind 'pie'` | 图型不支持 | 用七种受支持 kind（见 `plan_schema.md`），或明确说明任务指定图型无法支持，不伪造 |
| `column 'xxx' not found; available columns: [...]` | 猜了列名/数据表选错/大小写/空格 | 回 `inspect /input/case.json` 看实际列名和数据字典；如选择表错，显式 `source.table/path`；不要伪造列 |
| `no inline table or supported tabular input file was auto-detected` | 输入不是可自动发现的表 | 读 case 原文件/任务可能数据是另一种格式或嵌套字段；明确 `source`（如 `case_json` pointer）；若数据确实缺失/不可读，如实写 partial/limitation并向用户说明，不造数 |
| `case_json source needs a 'path'` / `value at ... is not an unambiguous table` | `source.path` 指到对象不是一个表 | 选 `inspect` 输出的 `candidate_tables[].path` 实际路径；若嵌套 JSON需要自己检查但不可猜 |
| `SQLite table ... not found; available: [...]` / multiple tables | SQLite有元数据/查找表 | 用 `inspect` 的 `sqlite_tables` 与实际数据字典选真实观测表，`source:{"type":"sqlite","path":...,"table":"..."}`；自动选最大表时核对 `source_notes`，别误选元数据/汇总表 |
| `only read-only SELECT/WITH query is allowed` | sql写了 INSERT/UPDATE/DDL/多语句 | 只给只读 `SELECT` 或 `WITH`；默认直接 `table` 更稳；SQLite以只读/query_only打开，写操作会失败是设计 |
| `JSONDecodeError ...` | case/plan JSON格式/BOM/非UTF8或语法错（尾逗号、注释） | 用实际JSON工具校验；计划按 `plan_schema`；不要用中文全角引号/注释。case原始问题不要修改，反馈 |
| `KeyError/TypeError` from plan nested fields（如 data missing） | `data` 少了必需 x/y/columns/hue | 按对应 kind 补实际列名，如 `group_comparison` 需 data.x,data.y；`heatmap`需 data.columns；`stacked_bar`需 data.x,data.hue |
| `statistics.test='welch_t' is not valid for 3 groups` | 2组检验套给多组 | 2组用 student_t/welch_t/mann_whitney；≥3组用 anova/welch_anova/kruskal 或 auto；2组不能做 posthoc |
| `statistics.test='none'` 分支 | 计划显式只描述 | 正常，不给 p；caption也不报告显著性；若有warning提示 nonep值未编造属预期 |
| `non-numeric value(s) ... excluded` warning | 数值列有未声明缺失码/带单位文本/脏值 | 先回数据字典，判断是合法缺失码（加入 `cleaning.missing_codes` 并说明声明来源）还是测量异常/文本（不要硬转）。查看 `numeric_coercion_audit` 行号/例；在报告/答复说明被排除数，不静默当0 |
| `Mean CI unavailable ... no error bar invented` / n<2 / zero variance | 某些格样本过少/全相同 | 保留真实点/箱线/描述，不要编造误差线；可合并临床上有依据的类别或直接展示原始点；caption/限制说明 |
| `statistical test undefined` / p=null | 组 n不足、常数列、设计矩阵奇异、完美相关退化等 | 保留 `null`/note，描述为主；不把 null 当 p=1或0；增加样本/降低范围需实际数据支持，不造点 |
| `only one group... no test defined` | group_comparison x只有一个实际值（筛选/编码） | 核对分组列和缺失码；单组只能描述分布，不要强行比较；改直方图或说明 |
| `p = < 0.001` | 旧版/外显文字bug（已修） | 本版使用 `p < 0.001`；不要手改JSON，重跑生成；raw p保留在result |
| `Matplotlib ... constrained_layout ... axes sizes collapsed` | 字号/标签/统计框在过窄画布过度占位 | 本版已对≤90mm自适应换行并测试；若自定义更小/更长文本仍遇，增大width_mm/height_mm、缩短展示用labels、减少一图系列/变量；不要设font_min_pt<7或dpi<300。若图仍bad→删/重写plan简化图集 |
| `requested_font unavailable; using ...` warning | 指定字体环境没有 | 用系统实际安装的字体名；CJK文字优先自动回退（Noto Sans CJK/Microsoft YaHei/SimHei等）；看实际PNG确认无豆腐块/乱码；Matplotlib路径SVG转轮廓、PDF嵌字体，纯SVG后备只Unicode字体栈→只能partial（若请求PDF/PNG） |
| `PNG width ... differs` / `PNG DPI below 300` self-check fail | 导出后端布局/尺寸错或异常 | 状态会partial；用正常Matplotlib重跑，确认 `theme.dpi>=300`、系统有足够空间；不要手动改png info；核查 `export.png_info` |
| `claim_evidence_pointers_resolve` failed | `plan.claims`手写指针拼错/字段名错 | 用实际result结构指针；自动claims无需手写。重跑后 `check`；别改result文本绕过 |
| `manifest ... missing file/hash mismatch` / `files not listed` | 手改/删/新增文件后未重生成或写入被中断 | 用run重生成整个输出目录；`check`只验证不修复；不要手改manifest哈希。只读检查以外写操作后必须重跑并check |
| `status partial` | fallback缺PNG/PDF、某个自检失败、导出失败 | 读 `self_checks.failed`（可能同时 `errors`为空因为SVG已成功）→修原因重跑。若不能修，最终答复必须明确partial及缺少什么 |
| `status failed` / errors | 没有图成功（计划所有图数据无效/列错） | 先 `inspect`/读原始数据；修最少一张能回答核心问题的图；不要伪造图件/状态 |
| `exit 2` 无JSON回执但 stderr有error | run在加载/计划阶段失败，可能未生成result | 按stderr修；若已有旧result，很可能是之前运行，不要误报为本次。查`SCIVIZ_DEBUG=1`栈 |
| 需要强制测试后备 | 想测无Matplotlib行为 | `SCIVIZ_DISABLE_MPL=1 python ... run ...`；会写 backend stdlib fallback warnings、请求pdf/png则partial；不是正式完成全格式的捷径 |

## 数据/统计边界的具体处置

### 缺失、零、非法文本、全空列

- 先判定来源：空串/`null`自动缺失；`"NA"`、`"?"`、`-999`等只有在题面/字典明确写为缺失码时才列 `missing_codes`。**零是合法测量值**，保留；`"12 mg"`是带单位文本，`to_number`会拒绝，不能偷偷剥单位（若任务确实要求转换，需事先有换算规则；本工具不做单位转换，用描述/修正数据后再输入并记录来源）。 
- 若目标 y 全空/无有效数值：该图 `ChartError` → 图失败；不要手写图。在 result/答复写无法计算原因；可尝试同题其他可用变量或交付数据质量说明。
- 缺失不是自动按组用均值填。每个图只对必需坐标完整行作可用-case分析，图注/数字表/excluded记数。不同图因变量不同 n 可不同；结果中不要混用 n。 
- 缺失机制（MCAR/MAR/MNAR）不可从数据自动验证；只写观察到的缺失数量/影响，不做“缺失完全随机”的无据断言。

### 重复与离群

- 默认显示 `flag`，统计仍含全部行。若题目要求“去重后分析”，确认是否真的允许删完全重复行、是否按全部列还是主键；本工具只有 `drop_exact` 全列完全重复。其他近似重复/主键重复需要人工计划/预处理并记录，不能伪装成内置动作。删除后跨图一致使用清洗表，summary n减小并日志列出原行号。
- 不能为了把 p 变显著而删离群。IQR标记只是一个约定（1.5IQR），不是自动判错误；查看原始值/单位/录入证据。若做敏感性，需另写分析计划/在限制说明，本工具不会自动给“删后更显著”的结论。离群保留在绘图和n中；MAD/按组仅筛查选项已在清洗。

### 配对/重复测量/聚类/加权/复杂调查

- 本工具所有自动 t/ANOVA/相关/回归 p 都按独立观测常规公式，**未做配对/聚类稳健方差/抽样权重**。如果 task 的实际设计是同一受试者前后、重复测量或簇抽样，应：不使用推断性 `group_comparison` p，可改描述性箱线+点、散点/线图；在 `statistics` 里不要选参数检验/不写因果/明确 `limitations:["observations not independent; auto tests not applicable"]`。或者生成图但汇报“仅探索性描述，p不作确证”。不能用它假装配对分析。 
- 加权/复杂调查需专门方法，本 Skill 不支持；可用加权与否由任务/数据字典决定，不能忽略权重后当总体代表。

### 多重比较、p与因果

- 热图星号=BH q<alpha跨全部可检验唯一对；pairwise组间星号/表用Holm。其他 p 未自动校正，若计划/答复做了多图多结局筛查，应明确探索性。不能为了显著反复换检验/排除组/改分箱。 
- p 小不等于效应大；报告估计、CI、n与效应量，不把统计显著当临床/实际重要。横断面观察关联不能写“导致/降低风险/治疗效果”；用“相关/差异/在观测范围内与…相关”。 
- `statistics.test:"auto"`的假设门控仅是保守辅助；组数多、严重偏态、离群多时箱线+秩/描述或更简单图可能更合适。模型诊断不通过应写限制，必要时改秩/仅描述，不硬堆参数p。

### 图型不适用

- 配对/时间序列自相关：线图可描述，普通OLS趋势p仅探索性；不能当预测模型或因果。需要误差带/重复汇总时本工具不自动，不能硬套；改有依据的汇总后再图并记规则。
- 多分类+多组太多：不要强塞一张图/把字号压到<7pt；拆成多个 `panel_label`独立图或选核心对比。所有子图各自有caption/alt；本工具不生成 stitched composite。 
- 分布右偏、离群巨大：均值柱+CI可能误导；改箱线+点/直方图并同时报告median/IQR。 
- 任务需要未支持的图型（饼图/热图外的生存曲线/地图/网络/3D等）：不把它伪装为支持的图；说明能力边界并交付最相关的可验证结果，若无法满足必须指出缺口，不编造。

## 合同与最终核对

- `output_contract` 是字符串/数组/对象：原样存 `output_contract_snapshot` 与hash，`contract_alignment.status`为 `echoed_pending_analyst_reconciliation`，需要你读 task 并人工核对。`extra_result`只能加非保留的顶层字段，不覆盖`case_id,status,figures,self_checks`等。
- 1.1.0 自动填充：合同对象的键、字段名列表，以及 `task.md` 中 `.json`/`fields` 行里点名的字段，会在结果生成后按名称规则用真实结果填充（`figures*`→图件清单、`caption*`→图注、`statistic*/test*/correlation`→统计结果、`finding*/answer*/summary*/key_findings`→headline+claims、`quality*/clean*/missing*`→数据质量、`reproduc*/code*/provenance*/source*`→复现信息、`limit*/uncertain*`→局限、`warning*/error*`→警告）。看 `contract_alignment.autofill.filled`（来源指针）与 `unfilled`；无法映射的键必须由你用 `plan.extra_result` 提供真实值，或在答复中说明为何无法提供。 
- 若合同字段是“必须导出图 x”“必须包含某表”“必须回答特定问题”：确认 `figures[].files/data_tables/captions` 真有条目，再用 `extra_result` 放引用/答案；不要创建空文件或声称做了未做分析。 
- 最后必做：看每张PNG/SVG、读 `report.md`、`result.json.self_checks`、跑 `check` 得 `valid:true`（full路径）。`warnings`即便 complete也要看：轴标签继承/单位未确认、小样本CI不可用、变量剔除、字体替换都需在最终答复或报告的限制里体现。
- 超过预算/工具失败：优先保存已运行的真实partial产物和 `errors/warnings/limitations`，在最终答复诚实说明哪些没完成；绝不编造图/数字/分数。
