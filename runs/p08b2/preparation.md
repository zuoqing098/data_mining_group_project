# P08b2 开发前准备（2026-12-10，Asia/Shanghai）

本记录仅为 qianchen060816-crypto 的本地准备材料，不是正式模型实现或验收成果。没有启动训练（含小样本试训），没有执行本轮模型测试。后续代码仍须等待 P08a 正式交付和成功 claim。本轮只新增 runs/p08b2/ 内的准备记录，不改公共文档、正式模型或测试。

## 1. 依据、现状与边界

- 工作区 main：`72c02e28fafec086430ba5dce39d2ae752cc80d2`；origin 为 `zuoqing098/data_mining_group_project`。本轮没有同步或切换代码。
- PR #10 固定读取提交：`218ebb1aec58efba7a6c3f7dd97474b2be390a5e`。本目录的 `pr10-formal-evaluation.snapshot.json` 和 `pr10-evaluation-protocol.snapshot.md` 是原 Git 对象的逐字节副本，只用于准备；其 `v1 proposed` 不能冒充正式发布版。本轮没有重新核实 PR 最新 tip 或合并状态。
- 任务定义：`.agents/skills/steam-relay/assets/task-p08b2.json`；依赖 P08a，消费 analysis_data/evaluation_protocol/model_split/evaluation_runner 各 v1；产出 course_model_results:v1。
- 上次已核实 P08b2 ready、waiting_on=[P08a]，四个输入版本 unset。本次 status 查询失败：`schannel: AcquireCredentialsHandle failed: SEC_E_NO_CREDENTIALS (0x8009030e)`，故当前远端状态未重新确认，不能将历史状态描述为本次查询结果。
- 正式修改范围仅 `steam_project/formal_model.py`、`tests/test_formal_model.py`、`reports/formal/course-model/`。本文件不固定新的公共接口或修改任务分工。
- README/HANDOFF 的内容交接不能代替 AGENTS、protocol 和 commands 规定的远端领取锁与正式发布。上次状态的阻塞仍须在开工前重新查询。
- 修改前 Git 状态只有 `?? data/`。不删除、不覆盖、不提交这些数据；将来 claim 前需妥善处理工作区清洁要求。本轮 runs/p08b2/ 已确认被 Git 忽略，记录尚未上传或交接。

## 2. 复用接口：实际代码及调用约束

### 2.1 校验与划分

位置：`steam_project/analysis.py:53` 的 `validate_curated`、`:225` 的 `reviewer_split`。

`validate_curated(frame) -> DataFrame` 复制输入；检查六个必需字段，ID 非空、review_id 唯一、标签仅 0/1、分钟有限且非负、单一合法时长口径；将三个 ID 转字符串，生成 `playtime_hours=playtime_minutes/60`。它同时允许 at_review/snapshot，但本次 PR #10 要求 **at_review**，模型入口须另外确认，不能因函数校验成功就接受 snapshot。不能静默删除无效记录改变样本。

`reviewer_split(data, seed=20261202) -> dict[str, np.ndarray]`：

1. 按 `user_id` 分组，用 GroupShuffleSplit(seed=20261202, test_size=0.2) 留出测试用户。
2. 对剩余用户用 seed=20261203、test_size=0.25 产生验证用户。
3. 返回 train、validation、test 三个**行位置索引数组**，须用 `.iloc` / NumPy 位置索引取行，不能把它当 DataFrame 标签索引或 review_id。
4. 函数本身不转换用户类型，也不校验全部输入；须使用通过上游校验的字符串用户 ID。60/20/20 指用户比例，不要求评论行数恰好按比例。
5. 正式使用 P08a 发布的 `review_id,partition` 映射，按 review_id 对齐当前文件并恢复位置索引。仅当复现发布映射时调用既有函数，并验证指纹；不自行建立另一套划分。行数相同不是映射相同的证明。

概念性调用示例（本轮未执行；不是新接口实现）：

```python
from steam_project.analysis import validate_curated, reviewer_split, _probability_metrics
data = validate_curated(frame)
# 仅复现上游既定划分时调用，并与 P08a 发布的映射指纹一致性核对
splits = reviewer_split(data, seed=20261202)
train_rows = data.iloc[splits["train"]]
```

正式映射指纹按 PR #10：review_id 字符串按 UTF-8 字节排序；每条为无空格 JSON `[review_id,partition]`，ensure_ascii=False、UTF-8 无 BOM，每条末尾 LF，串接 SHA-256。优先复用 P08a 的生成与验证工具，不在森林中重复实现。

### 2.2 评分

实际名称是带下划线的 `_probability_metrics(y, probabilities)`，位置 `analysis.py:236`；目前没有名为 `probability_metrics` 的公共函数。既有 `prediction_baselines` 直接调用它。正式 P08a 若提供统一公共包装入口，森林改为调用该已发布入口，而非另写公式或擅改 analysis.py。

输入：等长且行对齐的一维数组，y 为二元 0/1，p 为 `P(recommended=1)`，有限且在 [0,1]。从 `predict_proba` 取概率时明确按 `classes_` 找到标签 1，不能在未验证类别顺序时盲取列。空集合由调用入口拦截，不向此函数传入。

返回键：`roc_auc`、`average_precision`（推荐）、`average_precision_nonrecommended`（用 1-y、1-p）、`brier_score`、`log_loss`。单类时前三个返回 None；Brier 与 `log_loss(labels=[0,1])` 仍可算。函数没有自行完成全部形状、概率有效性与空集合检查，调用边界需要检查并报告。不得另设概率裁剪 epsilon 改变评分，沿用共同软件版本的评分行为。

现有基线在各候选验证概率上调用评分器的 log_loss，选定后调用同一评分器取得测试指标。森林不得调用 `prediction_baselines` 来重新训练已有基线；最终比较读取指纹相容的正式 P08b1 输出。

## 3. 数据与模型输入/输出约定（待对接 P08a）

本地数据：`data/local/steam2021-model-data/steam2021-model-data/steam2021-model-4315814.parquet`，112,232,143 字节；不要误读 `__MACOSX/` 下的 163 字节同名侧车文件。

前次数据核验记录：`runs/p08b2-preflight/data-arrival-split-check.json`。本轮只读取该证据，没有重扫数据或重算划分。既有 SHA-256：`eaedaf8c52d12b301908bbf39cc5f66458b8f012af601241ed0d65251cceafa9`，与历史基线输入记录一致。

| 分区 | 评论数 | 用户数 | 推荐 | 不推荐 |
|---|---:|---:|---:|---:|
| train | 2,590,060 | 2,145,172 | 2,263,728 | 326,332 |
| validation | 863,264 | 715,058 | 754,379 | 108,885 |
| test | 862,490 | 715,058 | 753,941 | 108,549 |

历史核验每组315个游戏，三对用户交集为0。数据已是协议哈希模5的建模子样本，不再取20%、不重抽样、不对本文件再应用一次模5筛选。

输入合同：

- 模型只接收 `game_id`（字符串）与 `log1p(playtime_minutes/60)`；y 为 recommended。
- user_id 只用于划分/泄漏检查，review_id 只用于样本和预测对齐；playtime_basis 用于契约校验。文本、反馈票、快照累计时长、后续行为等不进入特征。
- 游戏 OneHotEncoder 仅在 train 拟合，handle_unknown='ignore'，保留稀疏输出；时长不加样条，不把游戏 ID 当连续数值。未知游戏的游戏列为0，仍保留时长列，并记录未知游戏覆盖比例。
- 消费正式输入文件/映射/配置与各自指纹，冻结运行环境和代码 SHA。文件名、P08a 公共入口的最终签名尚待发布，不提前伪造。

拟议内部职责（说明性设计，非已存在函数）：读取和校验输入 → 按发布映射对齐 → 仅 train 拟合特征 → 依序拟合候选、验证评分 → 冻结选中模型/校准边界 → 一次最终测试预测 → 将对齐概率交给共同评分/校准入口 → 写聚合结果和运行清单。最终命令行须在领取后的实现中确定，不在本准备文档伪称可运行。

正式输出拟放 `reports/formal/course-model/`；文件名是本地建议，若 P08a 发布统一名称则沿用：

| 建议文件 | 内容 |
|---|---|
| run_manifest.json | input_sha256、split_sha256、config_sha256、code_commit、software_versions、partition_counts、pairwise_reviewer_overlap、feature_list、tuning_trials、selected_candidate、fit_status、runtime_seconds；另记运行ID、阶段状态、耗时/内存、失败原因、时长口径、编码与未见游戏比例 |
| prediction_metrics.csv | model, validation_log_loss, n_test, log_loss, brier_score, roc_auc, average_precision_nonrecommended, average_precision |
| calibration.csv | model, bin, lower, upper, n, sum_predicted, n_recommended, mean_predicted, observed_rate；边界来源/冻结值在清单记录 |
| model_notes.md | 课程出处、森林原理、固定参数、选模理由、实际运行与限制；可复核解释依据。若报告特征重要性，记录计算方式并说明其偏差及非因果含义，不把重要性当时长效应 |

个人命令、失败日志、逐条概率、映射、模型大文件留 `runs/p08b2/<run_id>/`，不将用户/评论 ID 或完整预测发布进正式报告。只有成功且完整的运行进入正式结果，不覆盖旧运行。已有基线表留在原处；其校准、指纹不足由上游正式交付补齐，不由森林重造公共评分接口。

## 4. PR #10 完整参数与选择流程

机器配置以本目录 snapshot 为完整依据；除正式协议后续发布修订外，不改动这些要求。

| 配置 | 固定值 |
|---|---|
| estimator | RandomForestClassifier |
| n_estimators | 100 |
| min_samples_leaf | 100 |
| max_features | 'sqrt' |
| criterion | 'gini' |
| bootstrap | true |
| max_samples | null（每棵树按训练集规模有放回抽样） |
| class_weight | null |
| random_state | 20261202 |
| n_jobs | 2 |
| 候选 max_depth 顺序 | 8、12、16 |

没有类别重采样/权重调整，不减少正式数据或树数来迁就硬件，不添加第四个候选。配置未列出的 sklearn 默认参数在正式环境中通过 get_params 记录，不将它们说成 PR 明文指定。三个候选依序运行，避免另开候选并行池叠加 n_jobs。

共同预算为每个可调模型最多3个候选，不意味着森林与逻辑回归耗时相同。原基线 C=0.1/1/10、lbfgs、max_iter=2000、样条4节点/3次/include_bias=False/extrapolation=linear 均保留；本任务不重写它们。

流程：

1. 检查正式输入版本、样本/映射指纹、用户互斥与完整覆盖；入口最少500行、50用户、5个不同时长，每分区每类至少5条。不满足则暂停正式比较并记录。
2. 仅训练集拟合编码器与森林；每个候选记录完整参数、起止时间、成功/失败、异常和验证 log_loss。森林没有逻辑回归式迭代收敛条件，不虚造 converged 检查；用实际 fit 成功与合法概率判定可评价。
3. 仅在成功且验证 log_loss 有限的候选中取最小值，同值保留先列出的成功候选。失败仍保留日志；全部失败则无选中模型、不计算正式测试成绩。
4. 保留该候选的 train-only 拟合，不 train+validation refit；不看测试结果选择深度、预处理、特征或阈值。
5. 用选中模型的 validation 概率冻结校准边界，之后才对 test 作最终预测与统一评分；不为每个候选生成测试成绩。重复复现仅用于一致性核验，不追加测试驱动调参。
6. 保留持平/下降结果；历史基线测试结果已经公开，任何基于已见测试信息新增的分析须标探索性，不宣称全程盲测。

## 5. 校准：分箱诊断，不是另拟合模型

PR #10 要求线性插值计算 validation 概率的0.1、0.2、…、0.9分位数，重复内部边界去重，使用 searchsorted(..., side='left') 将边界上的值分到较低箱；两端覆盖[0,1]。冻结边界应用于 test，仅输出非空箱。

校准表按每条测试评论等权，包含边界、人数、预测概率和、推荐人数、平均概率和观测推荐率。常数概率应只有一个非空箱；0和1也必须被计入。计数合计与测试标签计数闭合。单类分层的AUC/AP为空并附类别计数；空层不评分。

不增加 Platt/isotonic/CalibratedClassifierCV，不用测试概率重定箱，不报告未经协议定义的 ECE 作为额外选模标准。共同校准入口尚待 P08a 正式交付；若届时仍缺，交还上游补齐，不在森林里复制一套。

## 6. Windows 资源评估（静态推算，非训练实测）

本次只读检查：Win32 CIM 查询被拒绝（HRESULT 0x80041003），改用 GlobalMemoryStatusEx 成功。可复核原始字节数见 preparation-evidence.json：物理内存约31.52 GiB，当时可用约7.77 GiB；逻辑CPU18个，物理核心数未核实；C盘空闲约16.37 GiB。可用量会变化。不能据此把 n_jobs 改成18。

本机 Python3.14.7 / numpy2.3.5 / pandas2.3.3 / scipy1.16.3 / sklearn1.7.2 / pyarrow26.0.1。历史基线 manifest 自述 Python3.14.6 / numpy2.4.6 / pandas3.0.3 / scipy1.18.0 / sklearn1.9.0。本轮没有安装或变更依赖；正式运行按 P08a 的可复现环境确认，特别是 log_loss 默认数值行为和划分指纹，不能假定跨版本可直接比较。

### 内存

假设315个训练游戏、一列时长，每行至多两个非零值，float32数据/int32索引：

| 结构 | 公式/静态容量 |
|---|---|
| 全样本稠密特征 | 4,315,814×316×4字节 ≈5.08 GiB（float64翻倍） |
| train稠密特征 | 2,590,060×316×4 ≈3.05 GiB（float64翻倍） |
| 全样本CSR稀疏特征 | 至多2N非零，(4+4)×2N+4×(N+1) ≈82.3 MiB |
| train CSR | 同公式，约49.4 MiB |
| 单个全样本float64向量 | N×8 ≈32.9 MiB |
| 100棵树，深度8/12/16的节点+二分类值容量上界 | 约3.9 / 62.5 / 395.2 MiB |

树上界使用本机 NODE_DTYPE=64字节，加每节点两个float64类别值16字节；节点数上界为 min(2^(depth+1)-1, 2×floor(N_train/100)-1)。该值不含分配容量冗余、Python对象、树构建工作数组、bootstrap数组和线程开销，不是峰值上界。bootstrap下实际可用唯一样本更少，此处使用保守样本数。

已检查本机 sklearn 源码：训练会转 float32 CSC，预测接受 float32 CSR，森林优先线程并行。必须允许 CSR/CSC转置格式副本、float64→float32副本以及2个树构建线程的临时内存；不得假定只有一份稀疏矩阵。谨防 ColumnTransformer 密度阈值、toarray 或默认编码dtype造成意外放大。

主要不确定项是数百万字符串ID的 pandas 展开、validate_curated复制、分区切片、用户集合/映射校验和树工作数组。112MB压缩Parquet不能代表内存占用。优先只读必需列、复用上游映射、释放已用中间对象，候选串行且只保留当前最佳与当前候选，预测可分批但必须保持行对齐和同一指标口径。float32精度/转换须在正式测试中对照 sklearn 预处理行为，不能私自量化或舍入时长。

判断：32GiB机器具备尝试此规模稀疏实现的条件，但当前约7.8GiB空闲并不能证明全流程足够。建议正式开跑前释放无关进程、预留至少12GiB可用内存作为工程目标（新增资源建议，非研究门槛，也非通过保证），监测峰值RSS/系统可用内存；若不足暂停并换资源，不改正式参数。C盘空间可容纳准备与有限预测缓存，但须按实际保存数量估计，避免重复CSV和保留全部候选模型。

### 运行时间

本轮没有训练计时，PR #10 仅文字说明20,000训练/5,000验证的试跑，没有可用于本机外推的森林耗时；历史约69秒的 analysis 运行记录不是森林基准。

工作量是3候选×100棵=300棵全训练集树；n_jobs=2不是300棵同时运行。验证最多3×863,264行，测试仅选中模型×862,490行。深度8/12/16对应每棵树最多511/8191/131071节点（深度16还受叶样本量限制），因此不能简单假定3个候选等时。稀疏游戏特征、实际节点数、内存换页和散热都会影响耗时，GPU不能直接加速这个既定sklearn实现。

总耗时应记为 T_load+T_validate/split+T_encode+Σ(T_fit_depth+T_validation_depth)+T_test+T_score/calibration+T_write。仅作调度敏感性演示：若实际每候选拟合加验证平均为5/20/60分钟，则三候选部分为15/60/180分钟；这些是假设值，不是本机预测或实测。当前无法给出可信分钟级保证。

正式交付后先在测试夹具上验证接口，再按既定顺序执行深度8的完整候选并计时/记录峰值；该次即计入正式3候选预算并保留结果，不额外重跑冒充新候选。据实更新剩余运行时间，深度12/16仍保留不确定范围。不得把任务卡 estimate_minutes=90 当训练时限，或因超时改样本/树数。

## 7. 验收清单（全部为待实施/待运行项）

以下不是PASS清单；本轮只完成需求设计。现有 tests/test_analysis.py 包含划分复现/互斥及基线测试，复用而不复制它们；正式阶段运行必要的回归检查。

| 阶段 | 验收内容 | 必须留下的证据 |
|---|---|---|
| 正式开工门槛 | P08a effective_done，四输入版本匹配；成功claim；使用返回SHA与分支；scope无冲突 | status、claim回执与精确SHA；不自行新建任务 |
| 数据 | 文件哈希/口径/行数匹配，必需列完整，ID非空/唯一，标签合法，分钟有限非负；拒绝无效数据而非静默清洗 | 输入清单与校验记录；故障夹具验证明确失败 |
| 划分 | 读P08a映射，review_id对齐、一条不漏且不重复、三对用户交集0、每组类别和行数闭合，指纹相同 | split_sha256、计数、交集数；测试打乱行顺序后按ID仍对齐，错误映射被拒绝 |
| 特征防泄漏 | 白名单仅时长+游戏；编码器仅fit train；未知游戏不报错且游戏列全0；零分钟变0；不使用user/review ID、标签统计、反馈或snapshot | 小型夹具及训练数据边界检查，特征名/顺序记录 |
| 参数 | 固定参数逐项等于PR #10，候选顺序8/12/16，总预算3，无重采样/调权 | 实际get_params与配置对照；候选次数记录 |
| 选模 | 仅validation log_loss；同值选首个成功项；失败/非有限分数不参与；全失败不访问test；不train+val refit | 用轻量桩或夹具覆盖胜出、同值、部分失败、全失败；失败日志保留 |
| 概率与评分 | 按classes_提取正类；长度/行序一致、值有限且[0,1]；调用共同评分器；不推荐AP用1-y/1-p；单类为空、空集不评 | 小数组与既有函数对照；NaN、越界、缺行、错位、单类/空集测试；不用人工复制指标 |
| 测试隔离 | 所有候选和校准规则冻结后仅选中模型进入最终测试评价；测试标签/指标不进入fit或选择 | 调用边界测试和阶段日志；不对3候选逐个查看test |
| 校准 | validation十分位linear插值、去重、左侧归箱；冻结到test；0/1、重复边界、常数概率、空箱均正确 | 表中人数和推荐数闭合、sum_predicted/人数=均值；边界来源与值；复用P08a评分校准实现 |
| 资源与复现 | 稀疏矩阵不意外densify；运行环境/输入/映射/配置/代码指纹齐备；相同环境与固定种子可复核；记录峰值/耗时 | 夹具复现概率与指标；正式运行真实日志，不以未运行项宣称通过 |
| 模型效果与解释 | 五项指标及校准输出完整，附少数类比例、未知游戏占比；保留不提升结果；仅与同指纹基线比较 | 正式聚合表、绝对指标差与分母、原理/适用范围/局限说明；不宣称因果、未来或跨游戏泛化 |
| 交付流程 | runs仅个人日志，正式小型结果在规定目录；无ID/大模型误入库；完整运行才标completed；另一真实成员独立验收 | 要求—交付—证据映射、提交/PR/候选检查点和交接；Codex自检不替代同伴验收 |

配对用户bootstrap差值区间仅在需要且协议/任务确认时开展，不作为本轮额外必做模型或调参。P08c负责统一比较；P08b2提供足够的可复核森林证据，不侵占P08c模块。

## 8. 下一步及尚缺交付

等待P08a发布：正式输入及配置版本、准确映射/获取或重建入口、split_sha256、统一评分与校准命令/接口、软件环境和无泄漏证据。已有数据、划分函数、评分函数和基线不重新索取整套，不重新实现。P08b1不是P08b2直接领取依赖，但正式森林—基线比较须等待其相容输出（尤其指纹与校准）。

解除依赖后重新查询远端并按commands领取；读取P08a最终发布版与本准备快照的差异后，只在任务scope内实现与测试，保持PR #10规则。若正式协议变化，应记录影响而不是静默沿用本草案。

本轮检查命令、源文件与快照哈希、硬件数据、状态查询失败和未运行项见 `preparation-evidence.json`。本地计划已形成，模型开发/训练/验收均未开始。
