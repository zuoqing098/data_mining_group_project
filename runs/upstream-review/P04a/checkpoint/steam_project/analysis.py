"""Reproducible descriptive analysis of playtime and reviewer recommendation.

Run ``python -m steam_project.analysis --input curated.parquet --out results``.
Only aggregate outputs are written: user IDs and review text never leave the
curated input. Descriptive summaries use all valid input rows. The optional
prediction exercise uses reviewer-disjoint partitions and has a separate,
explicitly non-temporal interpretation.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import json
import math
import platform
import sys
import traceback
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import norm


REQUIRED_COLUMNS = {
    "game_id", "user_id", "review_id", "recommended", "playtime_minutes", "playtime_basis"
}
FIXED_HOUR_EDGES = (0, 1, 5, 10, 20, 50, 100, math.inf)
SEED = 20261202


def wilson_interval(successes: int, total: int, confidence: float = 0.95) -> tuple[float, float]:
    """Binomial Wilson interval; row independence is an approximation here."""
    if not 0 < confidence < 1:
        raise ValueError("confidence must be between zero and one")
    if total < 0 or successes < 0 or successes > total:
        raise ValueError("expected 0 <= successes <= total")
    if total == 0:
        return (math.nan, math.nan)
    z = float(norm.ppf((1 + confidence) / 2))
    p = successes / total
    denom = 1 + z * z / total
    center = (p + z * z / (2 * total)) / denom
    half = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denom
    return (0.0 if successes == 0 else max(0.0, center - half),
            1.0 if successes == total else min(1.0, center + half))


def validate_curated(frame: pd.DataFrame) -> pd.DataFrame:
    """Validate a curated table strictly; do not silently change its population."""
    missing = sorted(REQUIRED_COLUMNS - set(frame.columns))
    if missing:
        raise ValueError(f"missing curated columns: {missing}")
    if frame.empty:
        raise ValueError("curated input has no rows")
    data = frame.copy()
    for name in ("game_id", "user_id", "review_id"):
        if data[name].isna().any() or data[name].astype(str).str.strip().eq("").any():
            raise ValueError(f"{name} must be nonempty")
        data[name] = data[name].astype(str)
    if data["review_id"].duplicated().any():
        raise ValueError("duplicate review_id: deduplicate in the curated-data stage")
    target = pd.to_numeric(data["recommended"], errors="coerce")
    if target.isna().any() or not target.isin([0, 1]).all():
        raise ValueError("recommended must contain only 0 and 1")
    minutes = pd.to_numeric(data["playtime_minutes"], errors="coerce")
    if not np.isfinite(minutes).all() or minutes.lt(0).any():
        raise ValueError("playtime_minutes must be finite and nonnegative")
    bases = data["playtime_basis"].dropna().astype(str).unique().tolist()
    if data["playtime_basis"].isna().any() or len(bases) != 1 or bases[0] not in {"at_review", "snapshot"}:
        raise ValueError("each run requires exactly one basis: at_review or snapshot")
    data["recommended"] = target.astype(int)
    data["playtime_minutes"] = minutes.astype(float)
    data["playtime_hours"] = minutes.astype(float) / 60
    return data


def _rate_record(successes: int, total: int) -> dict[str, Any]:
    lo, hi = wilson_interval(successes, total)
    return {"n_reviews": int(total), "n_recommended": int(successes),
            "recommendation_rate": successes / total if total else math.nan,
            "wilson_low": lo, "wilson_high": hi}


def _equal_game_interval(rates: np.ndarray, seed: int = SEED) -> tuple[float, float]:
    """Bootstrap games for an equal-game mean; not a user-cluster interval."""
    if len(rates) < 2:
        return math.nan, math.nan
    rng = np.random.default_rng(seed)
    # Limit memory even when a bin contains thousands of games.
    means = np.empty(500)
    for start in range(0, 500, 25):
        indices = rng.integers(0, len(rates), size=(min(25, 500 - start), len(rates)))
        means[start:start + len(indices)] = rates[indices].mean(axis=1)
    return tuple(float(v) for v in np.quantile(means, [0.025, 0.975]))


def coverage_tables(data: pd.DataFrame) -> tuple[dict[str, Any], pd.DataFrame]:
    group = data.groupby("game_id", sort=True)
    per_game = group.agg(
        n_reviews=("review_id", "size"), n_reviewers=("user_id", "nunique"),
        n_recommended=("recommended", "sum"), median_hours=("playtime_hours", "median"),
        min_hours=("playtime_hours", "min"), max_hours=("playtime_hours", "max"),
    ).reset_index()
    per_game["recommendation_rate"] = per_game["n_recommended"] / per_game["n_reviews"]
    bounds = [wilson_interval(int(k), int(n)) for k, n in
              zip(per_game["n_recommended"], per_game["n_reviews"])]
    per_game["wilson_low"] = [b[0] for b in bounds]
    per_game["wilson_high"] = [b[1] for b in bounds]
    summary = {
        "n_reviews": len(data), "n_games": data["game_id"].nunique(),
        "n_reviewers": data["user_id"].nunique(),
        "n_repeated_user_game_rows": int(data.duplicated(["user_id", "game_id"]).sum()),
        "n_reviewers_with_multiple_rows": int(data.groupby("user_id").size().gt(1).sum()),
        "zero_playtime_rows": int(data["playtime_minutes"].eq(0).sum()),
        "games_with_at_least_20_reviews": int(per_game["n_reviews"].ge(20).sum()),
        "largest_game_review_share": float(per_game["n_reviews"].max() / len(data)),
        "playtime_hours_quantiles": {str(q): float(data["playtime_hours"].quantile(q))
                                      for q in (0, 0.25, 0.5, 0.75, 0.9, 0.99, 1)},
    }
    summary.update(_rate_record(int(data["recommended"].sum()), len(data)))
    summary["equal_game_recommendation_rate"] = float(per_game["recommendation_rate"].mean())
    lo, hi = _equal_game_interval(per_game["recommendation_rate"].to_numpy())
    summary["equal_game_bootstrap_low"] = lo
    summary["equal_game_bootstrap_high"] = hi
    for column in ("created_at", "language", "steam_purchase"):
        if column in data:
            summary[f"{column}_missing_rows"] = int(data[column].isna().sum())
    return summary, per_game


def binned_rates(data: pd.DataFrame, edges: tuple | list = FIXED_HOUR_EDGES,
                 scheme: str = "fixed") -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return pooled/equal-game and per-game bin rates with explicit coverage."""
    edges = np.unique(np.asarray(edges, dtype=float))
    if len(edges) < 2 or edges[0] > 0 or not np.isposinf(edges[-1]):
        raise ValueError("bin edges must cover zero through infinity")
    labels = [f"[{a:g},{b:g})" for a, b in zip(edges[:-1], edges[1:])]
    working = data.assign(bin=pd.cut(data["playtime_hours"], edges, right=False, labels=labels))
    groups = working.groupby(["bin", "game_id"], observed=True, sort=True)["recommended"].agg(["size", "sum"])
    per_game = groups.reset_index().rename(columns={"size": "n_reviews", "sum": "n_recommended"})
    per_game["scheme"] = scheme
    per_game["recommendation_rate"] = per_game["n_recommended"] / per_game["n_reviews"]
    records = []
    for index, label in enumerate(labels):
        subset = per_game[per_game["bin"] == label]
        n = int(subset["n_reviews"].sum())
        k = int(subset["n_recommended"].sum())
        record = {"scheme": scheme, "bin": label, "lower_hours": edges[index],
                  "upper_hours": edges[index + 1], **_rate_record(k, n)}
        rates = subset["recommendation_rate"].to_numpy()
        low, high = _equal_game_interval(rates)
        record.update({"n_games": len(subset), "review_coverage": n / len(data),
                       "game_coverage": len(subset) / data["game_id"].nunique(),
                       "equal_game_rate": float(rates.mean()) if len(rates) else math.nan,
                       "equal_game_bootstrap_low": low, "equal_game_bootstrap_high": high})
        records.append(record)
    return pd.DataFrame(records), per_game


def quantile_edges(data: pd.DataFrame) -> tuple[float, ...]:
    """Exploratory quartiles; duplicate cut points are collapsed, never jittered."""
    interior = data["playtime_hours"].quantile([0.25, 0.5, 0.75]).to_numpy()
    return tuple(np.unique(np.r_[0.0, interior, math.inf]))


def quadrant_sensitivity(data: pd.DataFrame, threshold_hours: float = 10,
                         min_game_reviews: int = 20) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Fixed thresholds and within-game quantiles; equal values count as long."""
    if not math.isfinite(threshold_hours) or threshold_hours <= 0:
        raise ValueError("threshold_hours must be finite and positive")
    definitions: list[tuple[str, pd.DataFrame, Any]] = []
    for threshold in dict.fromkeys([threshold_hours, 2.0, 5.0, 20.0, 50.0]):
        definitions.append((f"fixed_{threshold:g}h", data, threshold))
    eligible = data[data.groupby("game_id")["review_id"].transform("size").ge(min_game_reviews)]
    for q in (0.5, 0.75):
        if len(eligible):
            cut = eligible.groupby("game_id")["playtime_hours"].transform(lambda x: x.quantile(q))
            definitions.append((f"within_game_q{q:g}_min{min_game_reviews}", eligible, cut))
    summaries, games = [], []
    for name, subset, threshold in definitions:
        is_long = subset["playtime_hours"].ge(threshold)
        negative = subset["recommended"].eq(0)
        part = subset.assign(is_long=is_long, long_negative=is_long & negative,
                             long_positive=is_long & ~negative,
                             short_negative=~is_long & negative, short_positive=~is_long & ~negative)
        counts = {key: int(part[key].sum()) for key in
                  ("long_negative", "long_positive", "short_negative", "short_positive")}
        per_game = part.groupby("game_id").agg(
            n_reviews=("review_id", "size"), n_long=("is_long", "sum"),
            n_negative=("recommended", lambda x: int(x.eq(0).sum())),
            n_long_negative=("long_negative", "sum"),
        ).reset_index()
        per_game["threshold"] = name
        if np.isscalar(threshold):
            per_game["cutoff_hours"] = float(threshold)
        else:
            cutoffs = pd.DataFrame({"game_id": subset["game_id"], "cutoff_hours": threshold})
            per_game["cutoff_hours"] = per_game["game_id"].map(cutoffs.groupby("game_id")["cutoff_hours"].first())
        per_game["long_negative_share"] = per_game["n_long_negative"] / per_game["n_reviews"]
        per_game["negative_among_long"] = per_game["n_long_negative"].div(per_game["n_long"].replace(0, np.nan))
        per_game["long_among_negative"] = per_game["n_long_negative"].div(per_game["n_negative"].replace(0, np.nan))
        games.append(per_game)
        n_long = counts["long_negative"] + counts["long_positive"]
        n_negative = counts["long_negative"] + counts["short_negative"]
        lo, hi = wilson_interval(counts["long_negative"], n_long)
        summaries.append({
            "threshold": name, "n_reviews": len(part), "n_games": part["game_id"].nunique(),
            "review_coverage": len(part) / len(data), **counts,
            "long_negative_share": counts["long_negative"] / len(part),
            "negative_among_long": counts["long_negative"] / n_long if n_long else math.nan,
            "negative_among_long_wilson_low": lo, "negative_among_long_wilson_high": hi,
            "long_among_negative": counts["long_negative"] / n_negative if n_negative else math.nan,
            "equal_game_long_negative_share": float(per_game["long_negative_share"].mean()),
            "equal_game_negative_among_long": float(per_game["negative_among_long"].mean()),
            "games_with_long_reviews": int(per_game["n_long"].gt(0).sum()),
        })
    return pd.DataFrame(summaries), pd.concat(games, ignore_index=True)


def reviewer_split(data: pd.DataFrame, seed: int = SEED) -> dict[str, np.ndarray]:
    """60/20/20 reviewer-disjoint random partitions, not prospective validation."""
    from sklearn.model_selection import GroupShuffleSplit
    groups = data["user_id"].to_numpy()
    first = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=seed)
    trainval, test = next(first.split(data, groups=groups))
    second = GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=seed + 1)
    train_local, val_local = next(second.split(data.iloc[trainval], groups=groups[trainval]))
    return {"train": trainval[train_local], "validation": trainval[val_local], "test": test}


def _probability_metrics(y: np.ndarray, probabilities: np.ndarray) -> dict[str, float | None]:
    from sklearn.metrics import average_precision_score, brier_score_loss, log_loss, roc_auc_score
    return {
        "roc_auc": float(roc_auc_score(y, probabilities)) if len(np.unique(y)) == 2 else None,
        "average_precision": float(average_precision_score(y, probabilities)) if len(np.unique(y)) == 2 else None,
        "average_precision_nonrecommended": float(average_precision_score(1 - y, 1 - probabilities)) if len(np.unique(y)) == 2 else None,
        "brier_score": float(brier_score_loss(y, probabilities)),
        "log_loss": float(log_loss(y, probabilities, labels=[0, 1])),
    }


def prediction_baselines(data: pd.DataFrame, seed: int = SEED, min_reviews: int = 500,
                         min_reviewers: int = 50) -> tuple[dict[str, Any], pd.DataFrame]:
    """Regularized nonlinear logistic controls; no causal or future claim.

    The playtime spline is fit on log1p(hours). C is selected using validation
    log loss only; the test labels are used once for final reporting. One-hot
    game controls permit comparisons within observed games but cannot remove
    all confounding. A snapshot model is explicitly a retrospective association.
    """
    from sklearn.compose import ColumnTransformer
    from sklearn.exceptions import ConvergenceWarning
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import FunctionTransformer, OneHotEncoder, SplineTransformer
    import warnings

    meta: dict[str, Any] = {
        "status": "skipped", "seed": seed, "split_unit": "user_id", "temporal_split": False,
        "interpretation": "Retrospective held-out-reviewer classification; not forecasting or a causal effect.",
        "playtime_basis": str(data["playtime_basis"].iloc[0]),
        "controls": ["game_id"], "unmeasured_confounding_remains": True,
        "selection_metric": "validation_log_loss", "candidate_C": [0.1, 1.0, 10.0],
        "average_precision_labels": {"average_precision": "recommended", "average_precision_nonrecommended": "not recommended"},
    }
    if len(data) < min_reviews or data["user_id"].nunique() < min_reviewers:
        meta["reason"] = f"requires at least {min_reviews} rows and {min_reviewers} reviewers"
        return meta, pd.DataFrame()
    if data["playtime_hours"].nunique() < 5:
        meta["reason"] = "fewer than five distinct playtimes; nonlinear feature model is uninformative"
        return meta, pd.DataFrame()
    splits = reviewer_split(data, seed)
    meta["partitions"] = {}
    for name, indices in splits.items():
        subset = data.iloc[indices]
        n_pos = int(subset["recommended"].sum())
        meta["partitions"][name] = {
            "n_reviews": len(subset), "n_reviewers": subset["user_id"].nunique(),
            "n_games": subset["game_id"].nunique(), "n_recommended": n_pos,
            "n_not_recommended": len(subset) - n_pos,
        }
        if min(n_pos, len(subset) - n_pos) < 5:
            meta["reason"] = f"{name} has fewer than five observations of one class"
            return meta, pd.DataFrame()
    sets = {k: set(data.iloc[v]["user_id"]) for k, v in splits.items()}
    if any(sets[a] & sets[b] for a, b in (("train", "validation"), ("train", "test"), ("validation", "test"))):
        raise AssertionError("reviewer leakage between partitions")
    x = data[["playtime_hours", "game_id"]]
    y = data["recommended"].to_numpy()
    train, val, test = (splits[k] for k in ("train", "validation", "test"))
    known_games = set(data.iloc[train]["game_id"])
    meta["test_unseen_game_share"] = float((~data.iloc[test]["game_id"].isin(known_games)).mean())
    records: list[dict[str, Any]] = []
    prevalence = float(y[train].mean())
    records.append({"model": "train_prevalence", "C": None,
                    "validation_log_loss": _probability_metrics(y[val], np.full(len(val), prevalence))["log_loss"],
                    **_probability_metrics(y[test], np.full(len(test), prevalence)),
                    "n_test": len(test)})
    for name, use_hours, use_games in (
        ("game_only", False, True), ("playtime_spline", True, False),
        ("playtime_spline_game_controls", True, True),
    ):
        best, best_loss, best_c = None, math.inf, None
        trials = []
        for c in meta["candidate_C"]:
            transformers = []
            if use_hours:
                hours = Pipeline([
                    ("log1p", FunctionTransformer(np.log1p)),
                    ("spline", SplineTransformer(n_knots=4, degree=3, include_bias=False,
                                                  extrapolation="linear")),
                ])
                transformers.append(("hours", hours, ["playtime_hours"]))
            if use_games:
                transformers.append(("games", OneHotEncoder(handle_unknown="ignore"), ["game_id"]))
            model = Pipeline([
                ("features", ColumnTransformer(transformers, sparse_threshold=1.0)),
                ("logistic", LogisticRegression(C=c, max_iter=2000, solver="lbfgs", random_state=seed)),
            ])
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always", ConvergenceWarning)
                model.fit(x.iloc[train], y[train])
            converged = not any(issubclass(w.category, ConvergenceWarning) for w in caught)
            loss = _probability_metrics(y[val], model.predict_proba(x.iloc[val])[:, 1])["log_loss"]
            trials.append({"C": c, "validation_log_loss": loss, "converged": converged})
            if converged and loss < best_loss:
                best, best_loss, best_c = model, loss, c
        meta.setdefault("tuning", {})[name] = trials
        if best is None:
            meta.setdefault("omitted_models", {})[name] = "no converged candidate"
            continue
        # Keep the selected train-only fit. No use of test labels in tuning.
        records.append({"model": name, "C": best_c, "validation_log_loss": best_loss,
                        **_probability_metrics(y[test], best.predict_proba(x.iloc[test])[:, 1]),
                        "n_test": len(test)})
    meta["status"] = "completed"
    meta["refit_on_train_validation"] = False
    meta["test_used_for_tuning"] = False
    return meta, pd.DataFrame(records)


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, np.generic):
        value = value.item()
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def _write_json(path: Path, payload: dict) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(_jsonable(payload), ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def _plot_summary(bins: pd.DataFrame, quadrants: pd.DataFrame, basis: str, out: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 2, figsize=(13, 5), constrained_layout=True)
    x = np.arange(len(bins))
    y = bins["recommendation_rate"].to_numpy()
    errors = np.vstack([y - bins["wilson_low"], bins["wilson_high"] - y])
    axes[0].errorbar(x, y, yerr=errors, marker="o", capsize=3, label="Pooled reviews (Wilson)")
    axes[0].plot(x, bins["equal_game_rate"], "s--", label="Equal weight per represented game")
    axes[0].set_xticks(x, bins["bin"], rotation=35)
    axes[0].set(xlabel="Playtime hours (fixed bins)", ylabel="Recommendation rate", ylim=(0, 1),
                title="Association and game composition")
    axes[0].legend(fontsize=8)
    main = quadrants.iloc[0]
    names = ["short_negative", "short_positive", "long_negative", "long_positive"]
    values = [main[n] / main["n_reviews"] for n in names]
    bars = axes[1].barh(["Short / not recommended", "Short / recommended", "Long / not recommended", "Long / recommended"],
                        values, color=["#b56576", "#457b9d", "#b56576", "#457b9d"])
    for bar, name in zip(bars, names):
        axes[1].text(bar.get_width() + 0.005, bar.get_y() + bar.get_height() / 2,
                     f"{main[name]:,.0f} ({bar.get_width():.1%})", va="center", fontsize=8)
    axes[1].set(xlabel="Share of included reviews", xlim=(0, max(values) * 1.4 + 0.05),
                title=f"Four descriptive groups: {main['threshold']}")
    axes[1].invert_yaxis()
    fig.suptitle(f"Playtime and reviewer recommendation | basis: {basis}\n"
                 "Selected observed reviews; no causal or satisfaction interpretation", fontsize=12)
    fig.savefig(out / "playtime_recommendation.png", dpi=170)
    plt.close(fig)


def run_analysis(input_path: str | Path, out: str | Path, threshold_hours: float = 10,
                 seed: int = SEED, skip_models: bool = False, make_plots: bool = True) -> dict:
    """Write a fresh result directory with running/completed/failed manifest."""
    source, destination = Path(input_path).resolve(), Path(out).resolve()
    if destination.exists() and any(destination.iterdir()):
        raise ValueError("output directory must be empty; use a fresh run directory")
    destination.mkdir(parents=True, exist_ok=True)
    manifest_path = destination / "analysis_manifest.json"
    manifest: dict[str, Any] = {
        "status": "running", "started_at": datetime.now(timezone.utc).isoformat(),
        "input_file_name": source.name, "threshold_hours": threshold_hours, "seed": seed,
        "python": platform.python_version(),
        "packages": {p: importlib.metadata.version(p) for p in ("numpy", "pandas", "scipy", "scikit-learn")},
        "validation_passed": False,
    }
    _write_json(manifest_path, manifest)
    try:
        digest = hashlib.sha256()
        with source.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        manifest["input_sha256"] = digest.hexdigest()
        if source.suffix.lower() in {".parquet", ".pq"}:
            raw = pd.read_parquet(source)
        elif source.suffix.lower() == ".csv":
            raw = pd.read_csv(source, dtype={"game_id": str, "user_id": str, "review_id": str})
        else:
            raise ValueError("input must be a curated .parquet or .csv table")
        data = validate_curated(raw)
        basis = str(data["playtime_basis"].iloc[0])
        coverage, games = coverage_tables(data)
        fixed, fixed_games = binned_rates(data)
        quantile, quantile_games = binned_rates(data, quantile_edges(data), "pooled_quartiles_exploratory")
        quadrants, quadrant_games = quadrant_sensitivity(data, threshold_hours)
        tables = {
            "per_game_coverage.csv": games, "fixed_bins.csv": fixed,
            "fixed_bins_per_game.csv": fixed_games,
            "quantile_bins_sensitivity.csv": quantile,
            "quantile_bins_per_game.csv": quantile_games,
            "quadrant_sensitivity.csv": quadrants,
            "quadrant_sensitivity_per_game.csv": quadrant_games,
        }
        models, metrics = ({"status": "skipped", "reason": "explicit --skip-models"}, pd.DataFrame()) if skip_models else prediction_baselines(data, seed)
        if not metrics.empty:
            tables["prediction_metrics.csv"] = metrics
        for name, table in tables.items():
            table.to_csv(destination / name, index=False)
        caveats = [
            "Population is the supplied curated reviews, not all Steam users or owners; upstream sampling matters.",
            "Recommendation is an observed reviewer label, not a direct satisfaction measure.",
            "This is observational association; long playtime does not establish liking, addiction, or a causal effect.",
            "Wilson intervals approximate independent rows; repeated reviewers and games create dependence.",
            "Equal-game bootstrap intervals resample games only; reviewers spanning games remain a dependency.",
            "Each bin's equal-game mean uses games represented in that bin; its game composition can change.",
            "Fixed thresholds are descriptive conventions; quantile thresholds are exploratory sensitivity analyses.",
            "Equal-to-cutoff rows count as long, including ties at within-game quantile cutoffs.",
            "Full-data descriptive summaries are distinct from held-out-reviewer prediction metrics.",
            "A finite selected sample cannot establish absence or prevalence in the wider Steam population.",
        ]
        if basis == "snapshot":
            caveats.append("Snapshot playtime may include time after the review; do not call it playtime at review or prospective prediction.")
        else:
            caveats.append("Playtime-at-review still does not identify temporal changes within a reviewer or causal effects.")
        summary = {"playtime_basis": basis, "coverage": coverage, "models": models, "caveats": caveats,
                   "fixed_bin_edges_hours": list(FIXED_HOUR_EDGES),
                   "quantile_bin_edges_hours": list(quantile_edges(data)),
                   "long_rule": "hours >= threshold; short is strictly below threshold",
                   "within_game_quantile_minimum_reviews": 20}
        _write_json(destination / "summary.json", summary)
        if make_plots:
            _plot_summary(fixed, quadrants, basis, destination)
        if not all(path.exists() and path.stat().st_size > 0 for path in [destination / name for name in tables]):
            raise RuntimeError("one or more expected output tables are missing or empty")
        manifest.update({"status": "completed", "finished_at": datetime.now(timezone.utc).isoformat(),
                         "validation_passed": True, "n_input_rows": len(raw), "n_analyzed_rows": len(data),
                         "playtime_basis": basis, "models_status": models["status"],
                         "outputs": sorted(p.name for p in destination.iterdir() if p != manifest_path)})
        _write_json(manifest_path, manifest)
        return summary
    except Exception as exc:
        manifest.update({"status": "failed", "finished_at": datetime.now(timezone.utc).isoformat(),
                         "error_type": type(exc).__name__, "error": str(exc)})
        _write_json(manifest_path, manifest)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Curated CSV or Parquet table")
    parser.add_argument("--out", required=True, help="Fresh, empty result directory")
    parser.add_argument("--threshold-hours", type=float, default=10)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--skip-models", action="store_true")
    parser.add_argument("--no-plots", action="store_true")
    args = parser.parse_args(argv)
    try:
        summary = run_analysis(args.input, args.out, args.threshold_hours, args.seed,
                               args.skip_models, not args.no_plots)
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return 1
    print(json.dumps({"status": "completed", "reviews": summary["coverage"]["n_reviews"],
                      "basis": summary["playtime_basis"], "models": summary["models"]["status"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
