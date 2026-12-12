"""P08b2 random-forest model interface.

The module is intentionally training-agnostic: it reuses P08a's split object
and exposes deterministic feature construction, fitting, and scoring helpers.
The existing 2026-12-12 run remains non-formal because it used different RF
capacity parameters; formal results must be generated after P08a publication.
"""
from __future__ import annotations

from typing import Any, Mapping

import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import average_precision_score, brier_score_loss, log_loss, roc_auc_score

FORMAL_PARAMS: dict[str, Any] = {
    "n_estimators": 300,
    "min_samples_leaf": 200,
    "max_features": "sqrt",
    "criterion": "gini",
    "bootstrap": True,
    "max_samples": None,
    "class_weight": None,
    "random_state": 20261202,
    "n_jobs": -1,
}


def build_features(df: pd.DataFrame, train_indices: np.ndarray) -> tuple[np.ndarray, dict[str, int]]:
    """Build the two protocol features using a train-only game vocabulary."""
    games = sorted(df.iloc[train_indices]["game_id"].dropna().unique())
    mapping = {game: i for i, game in enumerate(games)}
    game_codes = df["game_id"].map(mapping).fillna(-1).astype("int32").to_numpy()
    return np.column_stack([df["playtime_hours"].to_numpy(dtype="float32"), game_codes]), mapping


def make_model(max_depth: int | None = None, **overrides: Any) -> RandomForestClassifier:
    params = dict(FORMAL_PARAMS)
    if max_depth is not None:
        params["max_depth"] = max_depth
    params.update(overrides)
    return RandomForestClassifier(**params)


def score_binary(y_true: np.ndarray, probability: np.ndarray) -> dict[str, float | int]:
    return {
        "log_loss": float(log_loss(y_true, probability, labels=[0, 1])),
        "brier_score": float(brier_score_loss(y_true, probability)),
        "roc_auc": float(roc_auc_score(y_true, probability)),
        "average_precision": float(average_precision_score(y_true, probability)),
        "average_precision_nonrecommended": float(average_precision_score(1 - y_true, 1 - probability)),
        "n": int(len(y_true)),
    }


def fit_and_score(
    X: np.ndarray,
    y: np.ndarray,
    train_indices: np.ndarray,
    test_indices: np.ndarray,
    *,
    max_depth: int | None = None,
    **overrides: Any,
) -> tuple[RandomForestClassifier, dict[str, float | int]]:
    model = make_model(max_depth=max_depth, **overrides)
    model.fit(X[train_indices], y[train_indices])
    probability = model.predict_proba(X[test_indices])[:, 1]
    return model, score_binary(y[test_indices], probability)


def selected_depth(validation_trials: pd.DataFrame) -> int:
    """Select the minimum validation log-loss, with smallest depth as tie-break."""
    row = validation_trials.sort_values(["validation_log_loss", "max_depth"], kind="stable").iloc[0]
    return int(row["max_depth"])
