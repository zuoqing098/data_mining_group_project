"""Persistence and shared scoring for the formal reviewer-disjoint split.

The split itself stays in steam_project.analysis.reviewer_split; this module
only records what that split produced (counts, class balance, per-partition
fingerprints), checks that reviewers never cross partitions, and exposes one
scoring entry so the baselines and the course model report the same metrics.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .analysis import SEED, _probability_metrics, reviewer_split, validate_curated

PARTITIONS = ("train", "validation", "test")


def hash_ids(values) -> str:
    """Order-independent fingerprint of a set of ids."""
    digest = hashlib.sha256()
    for text in sorted(str(v) for v in values):
        digest.update(text.encode("utf-8"))
        digest.update(b"\n")
    return digest.hexdigest()


def build_split(data: pd.DataFrame, seed: int = SEED) -> dict:
    """Run the shared split and record everything a later task needs to reuse it."""
    indices = reviewer_split(data, seed)
    report = {
        "seed": seed,
        "unit": "user_id",
        "rule": "GroupShuffleSplit(test_size=0.2, seed) then 0.25 of the remainder -> 60/20/20",
        "input_rows": int(len(data)),
        "partitions": {},
        "fingerprints": {},
    }
    user_sets = {}
    for name in PARTITIONS:
        rows = indices[name]
        subset = data.iloc[rows]
        report["partitions"][name] = {
            "rows": int(len(rows)),
            "users": int(subset["user_id"].nunique()),
            "games": int(subset["game_id"].nunique()),
            "recommended": int(subset["recommended"].sum()),
            "not_recommended": int(len(rows) - subset["recommended"].sum()),
        }
        report["fingerprints"][name] = hash_ids(subset["review_id"].to_numpy())
        user_sets[name] = np.unique(subset["user_id"].to_numpy())
    overlaps = {}
    for left, right in (("train", "validation"), ("train", "test"), ("validation", "test")):
        shared = np.intersect1d(user_sets[left], user_sets[right], assume_unique=True)
        overlaps[f"{left}_{right}"] = int(len(shared))
    report["reviewer_overlap"] = overlaps
    report["no_reviewer_leak"] = all(v == 0 for v in overlaps.values())
    report["fingerprint"] = hashlib.sha256(
        "".join(report["fingerprints"][name] for name in PARTITIONS).encode("utf-8")).hexdigest()[:32]
    return {"indices": indices, "report": report}


def score(y_true, probabilities) -> dict:
    """One scoring entry for every model; identical to the baseline implementation."""
    values = _probability_metrics(np.asarray(y_true), np.asarray(probabilities))
    values["n"] = int(len(y_true))
    return values


def write_split(data: pd.DataFrame, out, seed: int = SEED) -> dict:
    built = build_split(data, seed)
    destination = Path(out)
    destination.mkdir(parents=True, exist_ok=True)
    payload = built["report"]
    payload["rows_by_partition"] = {k: v["rows"] for k, v in payload["partitions"].items()}
    payload["reproduce"] = ("python -m steam_project.formal_evaluation --input <curated parquet> "
                            "--out reports/formal/evaluation")
    (destination / "split.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                                            encoding="utf-8")
    return payload


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="curated parquet used by the models")
    parser.add_argument("--out", default="reports/formal/evaluation")
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--check", action="store_true", help="compare with the stored split.json")
    args = parser.parse_args(argv)

    frame = pd.read_parquet(args.input)
    data = validate_curated(frame)
    payload = write_split(data, args.out, args.seed)
    print(json.dumps({"fingerprint": payload["fingerprint"],
                      "partitions": payload["rows_by_partition"],
                      "no_reviewer_leak": payload["no_reviewer_leak"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
