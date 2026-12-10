"""Scientific invariants and failure paths for the formal analysis entry point."""

import json

import numpy as np
import pandas as pd
import pytest

from steam_project.analysis import (
    binned_rates, coverage_tables, prediction_baselines, quadrant_sensitivity,
    quantile_edges, reviewer_split, run_analysis, validate_curated, wilson_interval,
)


def fixture_frame(n=120):
    return pd.DataFrame({
        "game_id": [f"g{i % 3}" for i in range(n)],
        "user_id": [f"u{i // 2}" for i in range(n)],
        "review_id": [f"r{i}" for i in range(n)],
        "recommended": [int(i % 5 != 0) for i in range(n)],
        "playtime_minutes": [float((i % 30) * 60) for i in range(n)],
        "playtime_basis": ["snapshot"] * n,
    })


def test_wilson_known_bounds_and_empty():
    lo, hi = wilson_interval(5, 10)
    assert lo == pytest.approx(0.236593, abs=1e-6)
    assert hi == pytest.approx(0.763407, abs=1e-6)
    assert wilson_interval(0, 10)[0] == 0
    assert wilson_interval(10, 10)[1] == 1
    assert np.isnan(wilson_interval(0, 0)[0])
    with pytest.raises(ValueError):
        wilson_interval(11, 10)


@pytest.mark.parametrize("column,value", [
    ("playtime_minutes", -1), ("playtime_minutes", np.inf),
    ("recommended", 2), ("playtime_basis", "at_review"), ("user_id", ""),
])
def test_strict_curated_rejects_bad_or_mixed_inputs(column, value):
    raw = fixture_frame()
    raw.loc[0, column] = value
    with pytest.raises(ValueError):
        validate_curated(raw)


def test_duplicate_review_rejected_and_input_not_mutated():
    raw = fixture_frame()
    cleaned = validate_curated(raw)
    assert "playtime_hours" not in raw
    assert cleaned["playtime_hours"].max() == 29
    raw.loc[1, "review_id"] = raw.loc[0, "review_id"]
    with pytest.raises(ValueError, match="duplicate"):
        validate_curated(raw)


def test_fixed_bin_boundaries_preserve_all_reviews():
    raw = fixture_frame(8)
    raw["playtime_minutes"] = np.array([0, 0.99, 1, 5, 10, 20, 50, 100]) * 60
    frame = validate_curated(raw)
    bins, per_game = binned_rates(frame)
    assert bins["n_reviews"].sum() == len(frame)
    assert per_game["n_reviews"].sum() == len(frame)
    assert bins.set_index("bin").loc["[0,1)", "n_reviews"] == 2
    assert bins.set_index("bin").loc["[100,inf)", "n_reviews"] == 1


def test_equal_game_weight_does_not_reproduce_large_game_dominance():
    raw = fixture_frame(11)
    raw["game_id"] = ["large"] * 10 + ["small"]
    raw["recommended"] = [1] * 10 + [0]
    raw["playtime_minutes"] = 60
    frame = validate_curated(raw)
    summary, games = coverage_tables(frame)
    bins, _ = binned_rates(frame)
    assert summary["recommendation_rate"] == pytest.approx(10 / 11)
    assert summary["equal_game_recommendation_rate"] == pytest.approx(0.5)
    assert bins.loc[bins["n_reviews"] > 0, "equal_game_rate"].iloc[0] == 0.5
    assert games["n_reviews"].sum() == 11


def test_quadrants_have_correct_denominators_and_threshold_boundary():
    raw = fixture_frame(4)
    raw["playtime_minutes"] = [0, 60, 600, 1200]
    raw["recommended"] = [0, 1, 0, 1]
    table, by_game = quadrant_sensitivity(validate_curated(raw), 10)
    row = table.iloc[0]
    assert all(row[x] == 1 for x in ("short_negative", "short_positive", "long_negative", "long_positive"))
    assert row["long_negative_share"] == 0.25
    assert row["negative_among_long"] == 0.5
    assert row["long_among_negative"] == 0.5
    assert by_game.loc[by_game["threshold"] == "fixed_10h", "cutoff_hours"].eq(10).all()


def test_quantiles_collapse_ties_and_small_games_not_used_for_relative_cut():
    raw = fixture_frame(10)
    raw["playtime_minutes"] = 0
    data = validate_curated(raw)
    assert quantile_edges(data) == (0, np.inf)
    sensitivity, _ = quadrant_sensitivity(data)
    assert not sensitivity["threshold"].str.startswith("within_game").any()


def test_reviewer_partition_is_disjoint_exhaustive_deterministic():
    data = validate_curated(fixture_frame(120))
    splits = reviewer_split(data)
    users = {k: set(data.iloc[v]["user_id"]) for k, v in splits.items()}
    assert not users["train"] & users["validation"]
    assert not users["train"] & users["test"]
    assert not users["validation"] & users["test"]
    assert sorted(np.concatenate(list(splits.values()))) == list(range(120))
    assert all(np.array_equal(splits[k], reviewer_split(data)[k]) for k in splits)


def test_small_input_explicitly_skips_model():
    meta, metrics = prediction_baselines(validate_curated(fixture_frame(30)))
    assert meta["status"] == "skipped"
    assert metrics.empty
    assert "requires at least" in meta["reason"]


def test_logistic_controls_use_held_out_reviewers():
    data = validate_curated(fixture_frame(600))
    meta, metrics = prediction_baselines(data)
    assert meta["status"] == "completed"
    assert not meta["test_used_for_tuning"]
    assert not meta["temporal_split"]
    assert set(metrics["model"]) == {
        "train_prevalence", "game_only", "playtime_spline", "playtime_spline_game_controls"
    }
    assert metrics["brier_score"].between(0, 1).all()


def test_manifest_and_aggregate_only_outputs(tmp_path):
    source = tmp_path / "curated.csv"
    fixture_frame().to_csv(source, index=False)
    out = tmp_path / "result"
    summary = run_analysis(source, out, make_plots=False)
    manifest = json.loads((out / "analysis_manifest.json").read_text())
    assert manifest["status"] == "completed"
    assert manifest["validation_passed"]
    assert summary["models"]["status"] == "skipped"
    assert any("Snapshot" in x for x in summary["caveats"])
    for path in out.glob("*.csv"):
        assert "user_id" not in pd.read_csv(path).columns
        assert "review_id" not in pd.read_csv(path).columns
    with pytest.raises(ValueError, match="empty"):
        run_analysis(source, out)


def test_failure_not_published_as_completed(tmp_path):
    source = tmp_path / "invalid.csv"
    raw = fixture_frame()
    raw.loc[0, "playtime_minutes"] = -1
    raw.to_csv(source, index=False)
    out = tmp_path / "failed"
    with pytest.raises(ValueError):
        run_analysis(source, out, make_plots=False)
    manifest = json.loads((out / "analysis_manifest.json").read_text())
    assert manifest["status"] == "failed"
    assert not manifest["validation_passed"]
    assert not (out / "summary.json").exists()
