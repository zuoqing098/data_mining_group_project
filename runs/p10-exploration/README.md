# P10 稳健性研究框架

本目录不修改正式任务池，也不发布 `reports/formal/robustness/`。三项内部组织与
原任务池保持一致：P10a（去重、极值、缺失）、P10b（用户/游戏权重与不确定性）、
P10c（时间解释与时期敏感性）。

## R1–R6 原协议映射

| 编号 | 检验 | 所需字段 | 当前状态 |
|---|---|---|---|
| R1 | 时长截断到 99.9 分位 | `playtime_minutes` | 框架已就绪；需逐条分析表和依赖环境 |
| R2 | 排除 2020 年评论 | `created_at` | 设计已就绪；模型 parquet 不含日期，待完整分析表 |
| R3 | 仅英语评论 | `language` | 设计已就绪；模型 parquet 不含语言，待完整分析表 |
| R4 | 仅未编辑评论 | 编辑历史/可识别字段 | 当前快照缺少可靠历史编辑字段，记录为不可执行，不虚构 |
| R5 | 仅 Steam 购买 | `steam_purchase` | 设计已就绪；模型 parquet 不含该字段，待完整分析表 |
| R6 | 累计时长替代评价时长 | `snapshot_minutes` | 当前模型 parquet 不含累计时长，需 P05/原始导入补充 |

## 已可复用基准

- `reports/formal/descriptive/fixed_bins.csv`：总体分箱、评论加权/游戏等权和 Wilson 区间。
- `reports/formal/descriptive/fixed_bins_per_game.csv`：逐游戏分箱结果。
- `reports/formal/descriptive/quantile_bins_sensitivity.csv`：分位数敏感性，直接复用。
- `reports/formal/quadrants/quadrant_sensitivity.csv`：四象限阈值敏感性，直接复用。
- `reports/formal/evaluation/prediction_metrics.csv`：已有模型基准；不能替代 R1–R6 描述性稳健性。

## 统一输出协议

每项运行输出一行或一组记录，至少包含：`experiment_id`、`input_version`、
`n_input`、`n_analyzed`、`affected_rows`、`affected_fraction`、核心效应量、
相对基准变化、方向是否一致、`status`、限制和运行命令。未执行的检验必须使用
`blocked`，并写明缺少字段或版本，不得写成通过。

## 当前实际可做的工作

本环境的 Python 缺少 `numpy/pandas`，且本地模型 parquet 只有建模字段，不能安全
执行逐条 R1–R6。已完成字段/基准盘点和可复用模块框架；没有生成虚构的稳健性数值。
待完整分析表和依赖可用后，按 `robustness_framework.py` 单独运行每个检验，不必重跑全部分析。

## 阶段性交接记录

- 完成人：`qianchen060816-crypto`
- 完成日期：2026-12-12
- 实际贡献：整理 P10a/P10b/P10c 研究边界，映射 R1–R6，盘点输入字段与正式基准，
  建立独立实验配置、统一输出字段和可复用运行框架。
- 已验证：框架 Python 语法检查通过；已有描述性、四象限和模型基准文件路径已核对。
- 尚未运行：R1–R6 的正式逐条稳健性分析；当前环境缺少 `numpy/pandas`，本地模型表
  也不含日期、语言、购买、累计时长和编辑历史字段。
- 后续计划：取得正式 `analysis_data` 后逐项运行 P10a/P10b/P10c，固定筛选规则后报告
  受影响记录、效应变化、方向一致性和限制；正式结果目标目录为
  `reports/formal/robustness/`。
