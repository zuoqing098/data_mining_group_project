"""Adjusted observational playtime/recommendation associations, not prediction.

Binomial GLM with game fixed effects and, when available, review-year fixed
effects; uncertainty clusters rows by reviewer. Standardization is restricted
to empirically supported game/year strata. No user-level output is written.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.metadata
import math
import sys
import traceback
import warnings
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import patsy
import statsmodels.api as sm
from scipy.special import expit, logit
from scipy.stats import norm
from statsmodels.tools.sm_exceptions import PerfectSeparationError, PerfectSeparationWarning

from .analysis import _write_json, validate_curated


ANCHOR_HOURS = (1.0, 2.0, 5.0, 10.0, 20.0, 50.0, 100.0)
CONTRASTS = ((10.0, 2.0), (20.0, 10.0), (50.0, 10.0))
CURVE_HOURS = tuple(float(x) for x in np.geomspace(10, 50, 21))
Z95 = float(norm.ppf(0.975))


def prepare_population(data: pd.DataFrame, min_game_reviews: int = 30,
                       min_game_class: int = 5) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Exclude unsupported game effects explicitly, without silent imputation."""
    data = validate_curated(data)
    coverage = data.groupby("game_id")["recommended"].agg(n_reviews="size", n_recommended="sum").reset_index()
    coverage["n_not_recommended"] = coverage["n_reviews"] - coverage["n_recommended"]
    coverage["eligible_for_glm"] = (
        coverage["n_reviews"].ge(min_game_reviews)
        & coverage["n_recommended"].ge(min_game_class)
        & coverage["n_not_recommended"].ge(min_game_class)
    )
    included = set(coverage.loc[coverage["eligible_for_glm"], "game_id"])
    fit_data = data[data["game_id"].isin(included)].copy()
    info: dict[str, Any] = {
        "n_input_reviews": len(data), "n_input_games": data["game_id"].nunique(),
        "n_fit_reviews": len(fit_data), "n_fit_games": fit_data["game_id"].nunique(),
        "min_game_reviews": min_game_reviews, "min_game_observations_per_class": min_game_class,
        "year_control": False,
    }
    strata_columns = ["game_id"]
    if "created_at" in fit_data and len(fit_data):
        years = pd.to_datetime(fit_data["created_at"], errors="coerce", utc=True).dt.year
        info["missing_or_invalid_review_date_rows"] = int(years.isna().sum())
        fit_data["review_year"] = years.astype("Int64").astype(str).replace("<NA>", "unknown")
        levels = fit_data["review_year"].nunique()
        if 2 <= levels <= 20:
            info["year_control"] = True
            strata_columns.append("review_year")
        elif levels > 20:
            info["year_control_omitted_reason"] = "more than 20 year levels; needs a separate protocol"
        if not info["year_control"]:
            fit_data = fit_data.drop(columns="review_year")
    fit_data["log_hours"] = np.log1p(fit_data["playtime_hours"])
    if len(fit_data):
        fit_data["support_id"] = fit_data.groupby(strata_columns, sort=True).ngroup()
    else:
        fit_data["support_id"] = pd.Series(dtype=int)
    info["support_strata"] = strata_columns
    info["n_reviewers"] = fit_data["user_id"].nunique()
    return fit_data, coverage, info


def support_at_hours(data: pd.DataFrame, hours: float, min_local: int = 5,
                     min_stratum: int = 20) -> pd.DataFrame:
    """Support requires 5--95% bounds plus >=5 rows near the proposed hour.

    Neighborhood is [hours/1.5, hours*1.5]; for zero it is [0, 0.5]. These
    diagnostic rules are fixed before fitting and are not positivity proofs.
    """
    if not math.isfinite(hours) or hours < 0:
        raise ValueError("hours must be finite and nonnegative")
    records = []
    for sid, subset in data.groupby("support_id", sort=True):
        h = subset["playtime_hours"]
        low, high = h.quantile([0.05, 0.95])
        a, b = (hours / 1.5, hours * 1.5) if hours else (0, 0.5)
        n_local = int(h.between(a, b).sum())
        supported = len(subset) >= min_stratum and low <= hours <= high and n_local >= min_local
        row = {"support_id": int(sid), "game_id": subset["game_id"].iloc[0],
               "hours": hours, "n_reviews": len(subset), "q05_hours": float(low),
               "q95_hours": float(high), "n_local": n_local, "supported": bool(supported)}
        if "review_year" in subset:
            row["review_year"] = subset["review_year"].iloc[0]
        records.append(row)
    return pd.DataFrame(records)


def _supported_ids(support: pd.DataFrame) -> set[int]:
    if support.empty:
        return set()
    return set(support.loc[support["supported"], "support_id"].astype(int))


def _standardization_population(data: pd.DataFrame, ids: set[int]) -> tuple[pd.DataFrame, np.ndarray]:
    subset = data[data["support_id"].isin(ids)]
    group_columns = ["support_id", "game_id"] + (["review_year"] if "review_year" in data else [])
    population = subset.groupby(group_columns, sort=True).size().rename("weight").reset_index()
    weights = population["weight"].to_numpy(dtype=float)
    weights /= weights.sum()
    return population, weights


def standardized_risk(result: Any, design_info: Any, population: pd.DataFrame,
                       weights: np.ndarray, hours: float) -> tuple[float, np.ndarray, float, float]:
    """Delta-method mean probability with reviewer-cluster model covariance."""
    new_data = population.assign(log_hours=np.log1p(hours))
    matrix = np.asarray(patsy.build_design_matrices([design_info], new_data)[0], dtype=float)
    probabilities = expit(matrix @ np.asarray(result.params))
    risk = float(weights @ probabilities)
    gradient = (weights * probabilities * (1 - probabilities)) @ matrix
    variance = float(gradient @ np.asarray(result.cov_params()) @ gradient)
    if not math.isfinite(variance) or variance < -1e-8 or not 0 < risk < 1:
        raise ValueError("unstable standardized risk or covariance")
    se_logit = math.sqrt(max(0, variance)) / (risk * (1 - risk))
    lower, upper = expit(logit(risk) + np.array([-1, 1]) * Z95 * se_logit)
    return risk, gradient, float(lower), float(upper)


def _fit_model(data: pd.DataFrame, year_control: bool) -> tuple[Any, Any, list[dict]]:
    """Prespecified complexity fallback for rank, convergence, or separation."""
    attempts = []
    unique = data["log_hours"].nunique()
    hour_terms = []
    if unique >= 8:
        hour_terms.append(("cubic_bspline_df4", "bs(log_hours, df=4, degree=3, include_intercept=False)"))
    if unique >= 3:
        hour_terms.append(("quadratic_log1p", "log_hours + I(log_hours ** 2)"))
    if unique >= 2:
        hour_terms.append(("linear_log1p", "log_hours"))
    for label, term in hour_terms:
        formula = f"recommended ~ {term} + C(game_id)" + (" + C(review_year)" if year_control else "")
        attempt: dict[str, Any] = {"basis": label, "formula": formula}
        try:
            response, design = patsy.dmatrices(formula, data, return_type="dataframe", NA_action="raise")
            if np.linalg.matrix_rank(design) < design.shape[1]:
                raise ValueError("design is not full rank")
            if len(data) < 10 * design.shape[1]:
                raise ValueError("fewer than ten rows per fitted parameter")
            if data["user_id"].nunique() < max(30, design.shape[1] + 2):
                raise ValueError("too few reviewer clusters for the requested model")
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always", PerfectSeparationWarning)
                result = sm.GLM(response, design, family=sm.families.Binomial()).fit(
                    maxiter=100, cov_type="cluster",
                    cov_kwds={"groups": data["user_id"].to_numpy(), "use_correction": True},
                )
            if any(issubclass(w.category, PerfectSeparationWarning) for w in caught):
                raise ValueError("perfect separation warning")
            if not result.converged or not np.isfinite(result.params).all() or not np.isfinite(result.cov_params()).all().all():
                raise ValueError("fit or reviewer-cluster covariance did not converge")
            if np.max(np.abs(result.params)) > 50:
                raise ValueError("extreme coefficient suggests weak support or separation")
            attempt.update({"status": "fitted", "n_parameters": design.shape[1],
                            "design_rank": int(np.linalg.matrix_rank(design))})
            attempts.append(attempt)
            return result, design.design_info, attempts
        except (ValueError, np.linalg.LinAlgError, OverflowError, PerfectSeparationError) as exc:
            attempt.update({"status": "rejected", "reason": str(exc)})
            attempts.append(attempt)
    return None, None, attempts


def adjusted_association(raw: pd.DataFrame) -> tuple[dict, dict[str, pd.DataFrame]]:
    data, coverage, population_info = prepare_population(raw)
    summary: dict[str, Any] = {
        "model_status": "not_estimable", "population": population_info,
        "playtime_basis": str(raw["playtime_basis"].iloc[0]) if len(raw) else None,
        "uncertainty": "95% delta-method intervals using reviewer-cluster sandwich covariance with small-sample correction",
        "interpretation": "Adjusted observational association in the selected observed reviews; not causal or a direct satisfaction measure.",
        "support_rule": {"quantile_bounds": [0.05, 0.95], "min_stratum_reviews": 20,
                         "min_neighbor_reviews": 5, "neighborhood_factor": 1.5,
                         "minimum_supported_games": 2},
        "contrasts_hours": list(CONTRASTS), "curve_hours": list(CURVE_HOURS),
        "limitations": [
            "Game and review-year fixed effects do not remove unmeasured confounding or reviewer selection.",
            "Reviewer clustering allows repeated reviewer dependence, not arbitrary game-level shocks; few selected games prevent reliable game-cluster inference.",
            "The cluster sandwich and delta method are asymptotic; sparse negatives may still give unstable estimates.",
            "Support checks reduce extrapolation but are not proof of positivity or identification.",
            "Point-specific standardized populations can differ; only the common-support curve and each paired contrast hold population weights fixed.",
            "Standardization weights strata by observed review counts, not equally by game and not by the Steam owner population.",
            "Intervals describe model-based uncertainty in this nonprobability review sample; they do not repair sampling bias or justify Steam-wide prevalence claims.",
            "The model shares one playtime function across included games; fixed effects adjust baselines, not game-specific playtime slopes.",
        ],
    }
    if summary["playtime_basis"] == "snapshot":
        summary["limitations"].append("Snapshot playtime may include post-review activity; these results are retrospective associations only.")
    tables: dict[str, pd.DataFrame] = {"association_game_eligibility.csv": coverage}
    if len(data) < 200 or data["game_id"].nunique() < 2 or data["user_id"].nunique() < 30:
        summary["reason"] = "requires >=200 eligible reviews, >=2 eligible games, and >=30 reviewer clusters"
        return summary, tables
    if data["game_id"].nunique() > 40:
        summary["reason"] = "more than 40 game fixed effects; this bounded baseline needs a separate scaling protocol"
        return summary, tables
    if min(int(data["recommended"].sum()), int(data["recommended"].eq(0).sum())) < 20:
        summary["reason"] = "fewer than 20 eligible observations of one recommendation class"
        return summary, tables
    result, design_info, attempts = _fit_model(data, population_info["year_control"])
    summary["fit_attempts"] = attempts
    if result is None:
        summary["reason"] = "no supported, converged fixed-effect model"
        return summary, tables
    summary["model_status"] = "fitted"
    summary["fitted_formula"] = attempts[-1]["formula"]
    support_cache: dict[float, pd.DataFrame] = {}

    def support(hours: float) -> pd.DataFrame:
        if hours not in support_cache:
            support_cache[hours] = support_at_hours(data, hours)
        return support_cache[hours]

    def subset_info(ids: set[int]) -> dict:
        subset = data[data["support_id"].isin(ids)]
        return {"n_reviews": len(subset), "n_games": subset["game_id"].nunique(),
                "n_strata": len(ids), "fit_review_coverage": len(subset) / len(data)}

    point_records = []
    for hours in ANCHOR_HOURS:
        ids = _supported_ids(support(hours))
        info = subset_info(ids)
        row = {"hours": hours, **info, "status": "not_estimable"}
        if info["n_games"] >= 2:
            population, weights = _standardization_population(data, ids)
            try:
                risk, _, lower, upper = standardized_risk(result, design_info, population, weights, hours)
                row.update({"status": "estimated", "adjusted_probability": risk,
                            "ci_low": lower, "ci_high": upper})
            except ValueError as exc:
                row["reason"] = str(exc)
        else:
            row["reason"] = "fewer than two games support this hour"
        point_records.append(row)
    tables["adjusted_supported_points.csv"] = pd.DataFrame(point_records)
    contrasts = []
    for high, low in CONTRASTS:
        ids = _supported_ids(support(high)) & _supported_ids(support(low))
        info = subset_info(ids)
        row = {"high_hours": high, "low_hours": low, **info, "status": "not_estimable"}
        if info["n_games"] >= 2:
            population, weights = _standardization_population(data, ids)
            try:
                p_high, g_high, _, _ = standardized_risk(result, design_info, population, weights, high)
                p_low, g_low, _, _ = standardized_risk(result, design_info, population, weights, low)
                gradient = g_high - g_low
                variance = float(gradient @ np.asarray(result.cov_params()) @ gradient)
                if variance < -1e-8 or not math.isfinite(variance):
                    raise ValueError("unstable contrast covariance")
                se = math.sqrt(max(0, variance))
                difference = p_high - p_low
                row.update({"status": "estimated", "probability_high": p_high,
                            "probability_low": p_low, "risk_difference": difference,
                            "standard_error": se, "ci_low": difference - Z95 * se,
                            "ci_high": difference + Z95 * se})
            except ValueError as exc:
                row["reason"] = str(exc)
        else:
            row["reason"] = "no common support in at least two games; do not extrapolate this contrast"
        contrasts.append(row)
    tables["adjusted_risk_differences.csv"] = pd.DataFrame(contrasts)
    # A connected curve uses one fixed population supported at every grid point.
    common = set(data["support_id"].unique())
    for hours in CURVE_HOURS:
        common &= _supported_ids(support(hours))
    summary["curve_population"] = subset_info(common)
    curve_records = []
    if summary["curve_population"]["n_games"] >= 2:
        population, weights = _standardization_population(data, common)
        try:
            for hours in CURVE_HOURS:
                risk, _, lo, hi = standardized_risk(result, design_info, population, weights, hours)
                curve_records.append({"hours": hours, "adjusted_probability": risk, "ci_low": lo,
                                      "ci_high": hi, **summary["curve_population"]})
            summary["curve_status"] = "estimated"
        except ValueError as exc:
            curve_records = []
            summary["curve_status"] = "not_estimable"
            summary["curve_reason"] = str(exc)
    else:
        summary["curve_status"] = "not_estimable"
        summary["curve_reason"] = "fewer than two games support every point from 10 to 50 hours"
    if curve_records:
        tables["adjusted_common_support_curve.csv"] = pd.DataFrame(curve_records)
    tables["association_support.csv"] = pd.concat(support_cache.values(), ignore_index=True)
    summary["contrast_estimates"] = contrasts
    return summary, tables


def _plot_curve(table: pd.DataFrame, basis: str, destination: Path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(8, 5), constrained_layout=True)
    ax.plot(table["hours"], table["adjusted_probability"], color="#325a83")
    ax.fill_between(table["hours"], table["ci_low"], table["ci_high"], color="#325a83", alpha=.2)
    ax.set(xlabel="Playtime hours", ylabel="Standardized recommendation probability", ylim=(0, 1),
           title=f"Adjusted association, common-support population | {basis}\n"
                 "Game/year controls; reviewer-cluster 95% intervals; not causal")
    fig.savefig(destination / "adjusted_common_support_curve.png", dpi=170)
    plt.close(fig)


def run_association(input_path: str | Path, out: str | Path, make_plot: bool = True) -> dict:
    source, destination = Path(input_path).resolve(), Path(out).resolve()
    if destination.exists() and any(destination.iterdir()):
        raise ValueError("output directory must be empty; use a fresh run directory")
    destination.mkdir(parents=True, exist_ok=True)
    manifest_path = destination / "association_manifest.json"
    manifest: dict[str, Any] = {
        "status": "running", "validation_passed": False,
        "started_at": datetime.now(timezone.utc).isoformat(), "input_file_name": source.name,
        "packages": {name: importlib.metadata.version(name) for name in ("statsmodels", "patsy", "numpy", "pandas")},
    }
    _write_json(manifest_path, manifest)
    try:
        digest = hashlib.sha256()
        with source.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
        manifest["input_sha256"] = digest.hexdigest()
        if source.suffix.lower() in {".pq", ".parquet"}:
            raw = pd.read_parquet(source)
        elif source.suffix.lower() == ".csv":
            raw = pd.read_csv(source, dtype={"game_id": str, "user_id": str, "review_id": str})
        else:
            raise ValueError("input must be a curated CSV or Parquet")
        summary, tables = adjusted_association(raw)
        for name, table in tables.items():
            table.to_csv(destination / name, index=False)
        if make_plot and "adjusted_common_support_curve.csv" in tables:
            _plot_curve(tables["adjusted_common_support_curve.csv"], summary["playtime_basis"], destination)
        _write_json(destination / "association_summary.json", summary)
        if not all((destination / name).stat().st_size for name in tables):
            raise RuntimeError("missing aggregate output")
        manifest.update({"status": "completed", "validation_passed": True,
                         "finished_at": datetime.now(timezone.utc).isoformat(),
                         "model_status": summary["model_status"],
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
    parser.add_argument("--input", required=True)
    parser.add_argument("--out", required=True, help="Fresh empty result directory")
    parser.add_argument("--no-plot", action="store_true")
    args = parser.parse_args(argv)
    try:
        result = run_association(args.input, args.out, make_plot=not args.no_plot)
    except Exception:
        traceback.print_exc(file=sys.stderr)
        return 1
    print(f"Analysis completed; adjusted model: {result['model_status']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
