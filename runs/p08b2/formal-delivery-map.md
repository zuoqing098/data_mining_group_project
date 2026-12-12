# P08b2 交付映射（独立准备阶段）

## Continuation record (2026-12-12)

This file is the single handoff record for the current P08b2 preparation. Existing
experimental files were preserved and not rerun:

| Item | Location | State |
|---|---|---|
| Non-formal training entry point | `runs/p08b2/experimental_rf.py` | Complete; uses the verified local input and shared split |
| Run manifest | `runs/p08b2/experimental-rf-20261212/run_manifest.json` | Complete; records input SHA, split fingerprints, parameters, runtime, and metrics |
| Validation/test tables | `runs/p08b2/experimental-rf-20261212/validation_trials.csv`, `test_metrics.csv` | Complete; explicitly non-formal |
| Formal module draft | `steam_project/formal_model.py` | Added; no formal training run |
| Unit-test draft | `tests/test_formal_model.py` | Added; syntax-checked; runtime blocked because this environment lacks numpy/pytest |

The old run used `n_estimators=100`, `min_samples_leaf=100`, selected depth 16,
and produced test Log Loss `0.3056883666400342`, Brier `0.09093485897200419`, and
ROC AUC `0.8065508814291922`. It cannot be called the formal result because the
HANDOFF requires 300 trees and leaf size 200. Input SHA-256 is
`eaedaf8c52d12b301908bbf39cc5f66458b8f012af601241ed0d65251cceafa9`; shared split
fingerprint is `434f9dfd66816a9aebc5241641857389`.

## Remaining work and next handoff

1. Wait for formal P08a publication and re-check its input version/fingerprint.
2. On a dedicated P08b2 branch, run `formal_model.py` with HANDOFF parameters;
   select depth on validation only and evaluate test once.
3. Produce `reports/formal/course-model/metrics.csv`, `params.json`,
   `split_fingerprint.txt`, and optional `feature_importance.csv`.
4. Run tests in an environment containing numpy, pandas, scikit-learn, and pytest,
   saving command/output as evidence. Only then prepare relay submission.

## Preservation and local commit plan

`steam_project/formal_model.py` and `tests/test_formal_model.py` are untracked;
`runs/p08b2` is ignored and remains local. When preservation is authorized, use an
independent branch and commit only approved files:

```powershell
git switch -c work/P08b2-qianchen060816-crypto
git add steam_project/formal_model.py tests/test_formal_model.py
git commit -m "Prepare random-forest course model interface"
```

Do not push this branch or modify `main` until relay claim and upload rules allow it.

## 已完成并可复用

- `experimental_rf.py`：读取 4,315,814 行本地模型数据，复用 `validate_curated` 与用户隔离划分。
- `experimental-rf-20261212/run_manifest.json`：记录输入 SHA-256、共享 split fingerprint、分区 fingerprint、运行参数和运行时间。
- `validation_trials.csv`：`max_depth` 8/12/16 的验证集 Log Loss；旧实验选出 16。
- `test_metrics.csv`：旧实验测试集指标。该结果仍标记为 non-formal。

## 本次补齐

- `steam_project/formal_model.py`：正式模块接口，固定 HANDOFF 要求的
  `n_estimators=300`、`min_samples_leaf=200`、`random_state=20261202`，并提供
  train-only game 编码、模型构造、统一指标和验证集选深度函数。
- `tests/test_formal_model.py`：特征映射、参数协议、指标与选模规则测试。

## 尚未完成

旧实验使用 `n_estimators=100`、`min_samples_leaf=100`，不能直接作为正式结果。待
P08a 正式发布并确认输入版本后，需用 `formal_model.py` 在同一 split 上按正式参数运行，
将正式结果写入 `reports/formal/course-model/`（`metrics.csv`、`params.json`、
`split_fingerprint.txt`，以及可选 `feature_importance.csv`）。本准备阶段不创建这些
正式结果文件，也不执行重复训练。
