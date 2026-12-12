# P08b2 / P08c / P09 阶段性交接

成员：`qianchen060816-crypto`  
日期：2026-12-12  
状态：独立探索成果；未执行 P08b2、P08c 或 P09 的正式 claim/submit/complete。

## 1. 覆盖范围

### P08b2：随机森林

已完成一次非正式 RF 实验，使用本地模型数据
`data/local/steam2021-model-data/steam2021-model-data/steam2021-model-4315814.parquet`：

- 4,315,814 行；SHA-256 `eaedaf8c52d12b301908bbf39cc5f66458b8f012af601241ed0d65251cceafa9`；
- 复用用户隔离划分，split fingerprint `434f9dfd66816a9aebc5241641857389`；
- 候选 `max_depth=8,12,16`，验证集 Log Loss 选出 16；
- 测试集 Log Loss `0.3056883666400342`、Brier `0.09093485897200419`、ROC AUC `0.8065508814291922`；
- 该次使用 `n_estimators=100`、`min_samples_leaf=100`，因此明确是 non-formal。

文件：`runs/p08b2/experimental_rf.py`、`runs/p08b2/experimental-rf-20261212/`、
`runs/p08b2/formal-delivery-map.md`。正式代码准备为
`steam_project/formal_model.py`，测试准备为 `tests/test_formal_model.py`。

未完成：P08a 正式发布后，按协议的 300 棵树、叶节点 200 条参数重新运行，生成
`reports/formal/course-model/metrics.csv`、`params.json`、`split_fingerprint.txt`。

### P08c：模型比较与解释

已完成非正式聚合比较，未重复训练：

- 逻辑回归基线来自 `reports/formal/evaluation/prediction_metrics.csv`；
- RF 来自上述既有实验；
- 统一比较测试集行数 862,490、共同 split fingerprint 和 Log Loss/Brier/ROC AUC/AP；
- `playtime_spline_game_controls` 基线测试 Log Loss `0.30210785`、AUC `0.81143016`；
- 旧参数 RF 测试 Log Loss `0.30568837`、AUC `0.80655088`，暂未显示额外预测优势。

文件：`runs/p08c-exploration/comparison_summary.csv`、`run_manifest.json`、
`interpretation.md`。没有逐条预测概率，所以尚未计算校准曲线、逐游戏错误率、
RF 特征重要性或配对区间。

### P09：游戏特定异质性

内部组织为 P09a–P09d，但未修改正式任务池：

- P09a：已有 P06/P07 描述性成果覆盖总体、游戏等权和共同斜率输入；本阶段不重复实现。
- P09b：逐游戏 Logistic 尚未完成；需要逐条 parquet 和统计依赖。
- P09c：逐游戏非线性尚未完成。
- P09d：综合稳健性尚未完成。

已实际完成方向一致性探索：固定比较 `[1,5)` 与 `[50,100)`，每区间至少 20 条且
两类标签均出现。315 个游戏中 277 个可估计、38 个不可估计；277 个中 271 个高区间
推荐率更高、6 个更低。该结果是分箱差异，不是逐游戏斜率或因果效应。

文件：`runs/p09-exploration/analysis_plan.md`、`direction_analysis.py`、
`direction_by_game.csv`、`direction_summary.json`、`direction_difference_histogram.svg`、
`README.md`。

## 2. 复现

方向分析：

```powershell
python runs/p09-exploration/direction_analysis.py *> runs/p09-exploration/reproduce-direction.txt
```

P08c 聚合比较不重新训练，直接读取既有 CSV；RF 非正式实验的原始运行命令和环境
记录在 `runs/p08b2/experimental_rf.py` 与其 manifest 中。正式 RF/P08c 复现必须先
确认 P08a 的发布版本和输入指纹。

## 3. 正式性与限制

- `runs/` 记录中的结果均为探索性或交接证据，不自动构成 relay 交付。
- P08b2 RF 参数尚未达到 HANDOFF 正式参数；P08c 尚无正式模型评价发布。
- P09 的逐游戏 Logistic、非线性和多重检验尚未完成。
- 当前环境缺少 `numpy/pytest`，不能在此环境宣称测试通过。
- 研究结论限于观测关联，不解释为游玩时长的因果效应。

## 4. 接续顺序

1. P08a 正式发布后核对输入版本、划分 fingerprint 和评价协议。
2. 在独立 P08b2 分支按正式参数完成 RF，并输出逐条测试概率。
3. 在共同测试行上完成 P08c 指标、校准、分游戏支持和解释。
4. 配置逐条分析依赖后，在预先固定的 277 个游戏集合上完成 P09b/P09c，最后做 P09d。
5. 所有正式结果都应单独通过 relay 审查；不得把本交接文档当作任务完成登记。
