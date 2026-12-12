# 数据来源、口径与分析表

## 来源和使用优先级

| 来源 | 支持的研究 | 下载与复现 |
|---|---|---|
| Valve `IUserReviewsService/GetAppReviews/v1/` | 已跑通的独立试采和来源对照。使用 `author.playtime_at_review` 与 `voted_up` | `configs/pilot.json` 固定试采参数。`steam_project.fetch` 保存响应、请求单元和时间戳。正式研究另建配置，保留试采版本。 [接口文档](https://partner.steamgames.com/doc/webapi/IUserReviewsService?l=english) |
| UCSD v1 评论与用户游戏 | 历史敏感性对照。按同一 `user_id × item_id` 连接后得到累计游玩时长 | 下载 `australian_user_reviews.json.gz` 和 `australian_users_items.json.gz`。审计同时读取 `bundle_data.json.gz` 和 v2 `steam_games.json.gz` 作来源盘点。 [UCSD 下载页](https://cseweb.ucsd.edu/~jmcauley/datasets.html#steam_data) |
| UCSD v2 评论 | 评估字段和备选可行性。当前抽查无法确认推荐标签及 `hours` 的时点 | `steam_reviews.json.gz` 可用 HTTP Range 取得压缩前缀用于模式审计。完整压缩包约 1.3 GB。 [UCSD 下载页](https://cseweb.ucsd.edu/~jmcauley/datasets.html#steam_data) |
| Steam Reviews Dataset 2021 | 正式数据源。具备评价时长、累计时长、推荐、创建及更新时间 | 已核验镜像的 17 个 Parquet 分片，共 21,747,371 行。Kaggle v1 下载包为 3,193,406,910 字节，包内目录标注 CSV 解压后为 8,171,787,229 字节。两种来源的文件规模分开记录。[Kaggle 原源](https://www.kaggle.com/datasets/najzeko/steam-reviews-2021) · [镜像规模](https://datasets-server.huggingface.co/size?dataset=GianLucaSpagnolo%2FSteam_Reviews_Dataset_2021) |

共享仓库公开。只上传代码、配置、审计统计、说明和经过复核的聚合结果。原始评论、用户标识、用户级分析表和真实文本编码留在本机或小组明确约定的数据位置。第三方平台注明的许可、数据本身的使用条件及课程提交要求需要在重新发布之前各自核对。

规模验收以 `final.pdf` 原文的 `>99M` 为准。记录实际下载字节、解压字节和数据行数。若课程方按百万条记录核验，2021 版约 2,175 万条，需要重新选源。可核查 Kaggle 上声明约 1.14 亿条的全量 Steam 数据及其评价时长字段，按有用度筛过的子表另计。 [课程验收](course/REQUIREMENTS.md) · [备选数据](https://www.kaggle.com/datasets/kieranpoc/steam-reviews)

正式候选 CSV 用 `steam_project.import_2021` 流式审计及导入。源表的 `app_id`、`author.steamid`、`review_id`、`recommended`、`author.playtime_at_review` 直接映射到下表字段。`import_manifest.json` 记录实际字节、扫描行数与筛选规则，`import_coverage.json` 记录游戏覆盖及排除。输出上限只约束本地分析样本，来源统计按实际扫描范围呈现。按源文件先后达到上限的组需检查选择偏差，正式采样规则单独登记。 [运行方法](../README.md#正式数据导入)

## 试采与历史数据的通用字段

一行对应一个可区分的评论者和游戏。在本仓库的采集范围内，同一条评价可由 Valve `recommendationid` 跨分页识别。游戏 ID 和用户 ID 均以字符串保存，避免长整数被表格软件转换为浮点数。删除完全重复的观察。发现同一评论 ID 的时长、标签、创建时间等实质字段冲突，或同一用户游戏对有多个无法可靠区分的评论，排除该组并记录计数。不同来源的行分开存储、分开运行。

| 标准字段 | 类型 | Valve 映射与解释 |
|---|---|---|
| `game_id` | 非空字符串 | 请求 `appid` |
| `user_id` | 非空字符串，本地 | `author.steamid`，支持按人分组划分和聚类 |
| `review_id` | 非空字符串，本地 | `recommendationid` |
| `recommended` | 0 或 1 | `voted_up`，当前抓取的 Steam 推荐选择，是有限的口碑代理 |
| `playtime_minutes` | 有限且 ≥0 | `author.playtime_at_review`。UCSD v1 版本改用 `playtime_forever` 并将口径标为 `snapshot` |
| `playtime_basis` | `at_review` 或 `snapshot` | 一次运行只接收一种口径。全程以分钟存储，展示时换算成小时 |
| `created_at`、`updated_at` | 日期或 UTC ISO 时间 | 评论发表和最近修改。编辑标签的历史版本无法从快照恢复 |
| `snapshot_minutes` | 分钟数，可空 | `author.playtime_forever`。仅供口径敏感性比较和审计 |
| `language`、`steam_purchase` | 类别、0/1 或空 | 评论语言、Steam 购买。缺失单列。购买状态不是随机分配 |
| `received_for_free`、`written_during_early_access`、`refunded` | 0/1 或空 | Steam 字段。先确认有足够变化，再用于分组说明 |
| `game_title` | 字符串，可空 | 采集配置或源元数据提供的显示标签。关联键始终使用游戏 ID |

剔除缺少身份键、非法标签、未知目标时长或超出采集窗口的行。缺失时长保留为缺失统计。0 是可核查的有效取值。对 `updated_at < created_at`、累计时长异常小于评价时长、极端值分别计数并挂入正式稳健性检查。无年份的 UCSD 日期保持未知。辅助字段缺失不必删除整行，需检查它与推荐或游戏的关系。

## 正式数据 v1（2026-12-09 定稿）

本节把旧契约落到已审计的 Steam Reviews Dataset 2021 上。机器可读版本见 [configs/formal-sample.json](../configs/formal-sample.json)；数据证据见 [正式数据核验](DATA_AUDIT.md#正式数据核验steam-reviews-dataset-2021)。

### 来源与版本

| 项目 | v1 取值 |
|---|---|
| 数据 | Steam Reviews Dataset 2021（Kaggle `najzeko`），Hugging Face 镜像的 17 个 parquet 分片 |
| 输入规模 | 实际分析的 17 个分片共 4,578,317,191 字节。配置中 `original_zip_bytes` 的 7,771,724,101 字节来自镜像接口的 ZIP 元数据，详见 [P01 核验](DATA_AUDIT.md) |
| 行数 | 21,747,371 |
| 逐文件指纹 | `docs/data/steam2021/files.csv`（每片 SHA-256） |

### 观测单位与字段映射

一行 = 一条评论记录，唯一键 `review_id`。源字段到标准字段的映射：

| 标准字段 | 源字段 | 规则 |
|---|---|---|
| `game_id` | `app_id` | 转字符串，用于游戏内比较。模型划分按评论者隔离 |
| `user_id` | `author.steamid` | 仅本地保存，用于按评论者隔离划分与聚类 |
| `review_id` | `review_id` | 去重键 |
| `recommended` | `recommended` | 布尔，原样转 0/1 |
| `playtime_minutes` | `author.playtime_at_review` | 评价时点，分钟，要求有限且 ≥ 0 |
| `playtime_basis` | 常量 | `at_review` |
| `snapshot_minutes` | `author.playtime_forever` | 仅作口径敏感性，不进入主分析 |
| `created_at` / `updated_at` | `timestamp_created` / `timestamp_updated` | UTC ISO 时间 |
| `language`、`steam_purchase`、`received_for_free`、`written_during_early_access` | 同名列 | 原样保留 |
| `game_title` | `app_name` | 显示用，关联一律用 `game_id` |

示例（无个人标识，时长已换算）：一条 `at_review` 为 10.0 小时、`snapshot` 为 15.0 小时、标签为推荐的记录，应记为 `playtime_minutes=600, snapshot_minutes=900, recommended=1`，并标注 `snapshot_before_review=false`。

### 纳入顺序与预期流转

按下列顺序执行，每一步记录被排除的行数：

1. 标签存在：`recommended` 非空（预计排除 0 行）。
2. 时长有效：`author.playtime_at_review` 有限且 ≥ 0（预计排除 25,682 行）。
3. 创建时间落在 2010-11-19 20:17:16 至 2021-01-23 18:24:47 之间（UTC，含两端）。更新时间不参与筛选。
4. 在通过前三步的记录中，按 `review_id` 去重。同一编号的标签、评价时长和创建时间一致时，按分片文件名升序、片内原顺序保留第一条。三项中任一项冲突时，**整组排除**并计数。P01 的 134,927 是筛选前的重复副本数。若有冲突组，排除量还须计入组内首条。

保留两种异常记录并打标记，供稳健性检查使用。`snapshot_before_review` 表示累计时长小于评价时长（原始审计中有 6,188 行）。`updated_after_window` 表示更新时间晚于 2021-01-31 00:00:00 UTC，含 2042 年异常值。

### 处理示例与实测流转

| 无个人标识的输入例子 | v1 处理 |
|---|---|
| 一条评论的评价时长为 0 分钟，其他必需字段有效 | 保留。缺失、负数或非有限时长在时间筛选及去重之前排除。 |
| 同一评论编号有两条，其标签、评价时长和创建时间相同 | 在均通过筛选的版本中保留一条。当前实现只比较这三个字段；其他字段一致性须另行检验。 |
| 同一评论编号有两条有效记录，推荐选择互相矛盾 | 整组排除，计入冲突行数。 |
| 更新时间晚于 2021 年 1 月 31 日，创建时间仍在窗口内 | 保留并设置更新时间异常标记。主分析取发表评价时的时长。 |

17 个分片共有 21,747,371 行。时长筛选排除 25,682 行，再去掉 134,899 个重复副本。标签缺失、创建时间越界、冲突组各排除 0 行。正式总体为 21,586,790 条，建模子集为 4,315,814 条。配置中的 `expected_rows` 与 `expected_drop` 保留设计时估计，P05 复建以[实测流转](../reports/formal/data/flow.csv)逐步核对。课程的“99M”单位仍待授课方解释，见[课程原文核对](course/REQUIREMENTS.md)。

### 目标总体与权重

主分析的目标总体是**本次快照与纳入规则下可观测的有效评论**，不是全部 Steam 玩家。主估计按评论加权；游戏等权作为第二种总体单独报告，两者不合并成同一个效应。

纳入[审计清单](data/steam2021/apps.csv)中的全部 315 个游戏。描述性分析保留所有合格评论。建模时，将固定前缀 `steam2021-review-v1:` 与十进制评论编号拼接，按 UTF-8 编码，计算 SHA-256，将前 8 字节按大端序转成无符号整数，保留模 5 余 0 的记录。无随机种子、单游戏截断或全局行数上限。`coverage` 中的门槛用于检查游戏覆盖，导入时不据此删行。见[正式导入入口](../steam_project/formal_import.py)。

### 契约与分析的时间顺序

P01 在 `32d18b3` 已展示原始评论的粗分箱推荐率，属于探索性描述。12 月 9 日北京时间 10:10:53，`3660e91` 提交正式总体与抽样配置。[导入记录](../reports/formal/data/import_manifest.json)中的配置摘要与该提交一致，分析表于 10:18:14 生成，[正式描述分析](../reports/formal/descriptive/analysis_manifest.json)于 10:20 启动。两项记录均随 `d62b661` 入库。

这次复核沿用原有样本定义。上述时间能核实已登记的正式分析顺序，无法证明此前无人看过任何关联。P04a、P04b 应区分已有探索和预先约定，明确标注查看结果后新增的判断。

### 不能回答的问题

- 没有评论的玩家不可见，不能推断"不评论的人满意度"。
- 推荐标签是二元选择，不是满意度量表，也不是文本情感。
- 时间止于 2021-01，且只覆盖 315 个应用，不能外推到 2021 年之后的 Steam。
- 数据是第三方镜像转换版本，与 Kaggle 原始 CSV 的逐值一致性未验证。

## 样本变更和质量检查

1. 下载或采集时保存来源、版本、时间、筛选参数、各游戏与时间窗的返回量、字节及文件摘要。采集确认分页、重复 ID、结束条件和请求失败。匿名限速时降低频率并记录中断。
2. 入表后核对总量、去重、排除流转、先后时点、类别、用户游戏重复结构。展示每游戏每期与各语言的覆盖，也展示极少或完全缺失的一类标签。
3. 正式样本设计需在比较结果前决定目标总体。可以用分层时间窗完整翻页，或在每游戏内先抽取分散日期再完整捕捉这些日期的评论。固定随机种子、抽样单位与权重。试采的每格头 100 条只用于可行性，无法代表整月。
4. 数据源、样本或时间口径更新时写出新的数据版本和哪些结果要重算。把不同时间、来源或覆盖规则的结果分开呈现。
