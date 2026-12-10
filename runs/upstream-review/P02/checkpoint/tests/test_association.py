"""Support and inference checks for the adjusted observational baseline."""

import json

import numpy as np
import pandas as pd
import pytest

from steam_project.association import (
    adjusted_association, prepare_population, run_association, support_at_hours,
)


def synthetic_population(n=1200, seed=11):
    rng = np.random.default_rng(seed)
    hours = np.exp(rng.uniform(np.log(.5), np.log(120), n))
    game = np.arange(n) % 3
    years = np.arange(n) % 2 + 2023
    probability = 1 / (1 + np.exp(-(-.5 + .6 * np.log1p(hours) + .3 * game)))
    return pd.DataFrame({
        "game_id": [f"g{i}" for i in game], "user_id": [f"u{i // 2}" for i in range(n)],
        "review_id": [f"r{i}" for i in range(n)],
        "recommended": rng.binomial(1, probability), "playtime_minutes": hours * 60,
        "playtime_basis": "at_review", "created_at": [f"{y}-05-01T00:00:00Z" for y in years],
    })


def test_sparse_game_is_explicitly_excluded_not_fitted():
    data = synthetic_population()
    data.loc[data["game_id"] == "g2", "recommended"] = 1
    fit_data, coverage, info = prepare_population(data)
    assert set(fit_data["game_id"]) == {"g0", "g1"}
    assert not coverage.set_index("game_id").loc["g2", "eligible_for_glm"]
    assert info["n_input_reviews"] == 1200
    assert info["n_fit_reviews"] == 800
    assert info["year_control"]


def test_support_rejects_extrapolation_and_sparse_neighborhood():
    data, _, _ = prepare_population(synthetic_population())
    assert not support_at_hours(data, 1000)["supported"].any()
    assert support_at_hours(data, 10)["supported"].any()
    assert not support_at_hours(data, 10, min_local=10000)["supported"].any()


def test_small_population_no_spurious_effect_estimate():
    summary, tables = adjusted_association(synthetic_population(60))
    assert summary["model_status"] == "not_estimable"
    assert "adjusted_risk_differences.csv" not in tables


def test_cluster_adjusted_effect_and_fixed_population_curve():
    summary, tables = adjusted_association(synthetic_population())
    assert summary["model_status"] == "fitted"
    assert "C(game_id)" in summary["fitted_formula"]
    assert "C(review_year)" in summary["fitted_formula"]
    effects = tables["adjusted_risk_differences.csv"]
    effect = effects.query("high_hours == 10 and low_hours == 2").iloc[0]
    assert effect["status"] == "estimated"
    assert effect["risk_difference"] == pytest.approx(effect["probability_high"] - effect["probability_low"])
    assert effect["ci_low"] < effect["risk_difference"] < effect["ci_high"]
    assert effect["risk_difference"] > 0
    curve = tables["adjusted_common_support_curve.csv"]
    assert curve["n_reviews"].nunique() == 1
    assert curve["n_strata"].nunique() == 1
    assert curve["adjusted_probability"].between(0, 1).all()
    assert (curve["ci_low"] <= curve["adjusted_probability"]).all()


def test_unsupported_two_hour_contrast_is_not_extrapolated():
    data = synthetic_population()
    data["playtime_minutes"] += 10 * 60
    summary, tables = adjusted_association(data)
    assert summary["model_status"] == "fitted"
    effects = tables["adjusted_risk_differences.csv"]
    row = effects.query("high_hours == 10 and low_hours == 2").iloc[0]
    assert row["status"] == "not_estimable"
    assert row["n_reviews"] == 0
    assert "risk_difference" not in row or pd.isna(row["risk_difference"])


def test_no_date_is_a_documented_game_only_control():
    summary, _ = adjusted_association(synthetic_population().drop(columns="created_at"))
    assert summary["model_status"] == "fitted"
    assert not summary["population"]["year_control"]
    assert "review_year" not in summary["fitted_formula"]


def test_few_reviewers_prevent_cluster_inference():
    data = synthetic_population()
    data["user_id"] = [f"u{i % 10}" for i in range(len(data))]
    summary, _ = adjusted_association(data)
    assert summary["model_status"] == "not_estimable"
    assert "reviewer clusters" in summary["reason"]


def test_run_records_actual_status_and_no_user_ids(tmp_path):
    source = tmp_path / "curated.csv"
    synthetic_population().to_csv(source, index=False)
    out = tmp_path / "association"
    summary = run_association(source, out, make_plot=False)
    assert summary["model_status"] == "fitted"
    manifest = json.loads((out / "association_manifest.json").read_text())
    assert manifest["status"] == "completed"
    assert manifest["validation_passed"]
    for path in out.glob("*.csv"):
        assert "user_id" not in pd.read_csv(path).columns
        assert "review_id" not in pd.read_csv(path).columns
    with pytest.raises(ValueError, match="empty"):
        run_association(source, out)


def test_failed_input_marks_manifest_failed(tmp_path):
    source = tmp_path / "bad.csv"
    synthetic_population().drop(columns="recommended").to_csv(source, index=False)
    out = tmp_path / "failed"
    with pytest.raises(ValueError):
        run_association(source, out, make_plot=False)
    manifest = json.loads((out / "association_manifest.json").read_text())
    assert manifest["status"] == "failed"
    assert not manifest["validation_passed"]
