"""Modular P10 robustness runner.

The runner consumes a complete curated table and an existing baseline summary.
Each experiment is independent and emits the common output schema. It is not
invoked automatically because the current environment lacks the required data
fields/dependencies; this file is preparation, not a formal P10 submission.
"""
from __future__ import annotations
import json
from pathlib import Path
from typing import Callable

import pandas as pd

REQUIRED = {"review_id", "user_id", "game_id", "recommended", "playtime_minutes", "playtime_basis"}
OPTIONAL = {"created_at", "updated_at", "language", "steam_purchase", "snapshot_minutes", "edited"}

def inventory(df: pd.DataFrame) -> dict:
    return {"n_input": int(len(df)), "columns": sorted(df.columns),
            "missing_required": sorted(REQUIRED - set(df.columns)),
            "available_optional": sorted(OPTIONAL & set(df.columns)),
            "missing_optional": sorted(OPTIONAL - set(df.columns))}

def result_row(experiment_id: str, input_version: str, n_input: int, n_analyzed: int,
               affected_rows: int, effect: float | None, baseline: float | None,
               status: str, limitation: str, command: str) -> dict:
    delta = None if effect is None or baseline is None else effect - baseline
    return {"experiment_id": experiment_id, "input_version": input_version,
            "n_input": n_input, "n_analyzed": n_analyzed,
            "affected_rows": affected_rows,
            "affected_fraction": affected_rows / n_input if n_input else None,
            "effect": effect, "baseline_effect": baseline, "absolute_change": delta,
            "direction_consistent": None if delta is None or baseline == 0 else (effect * baseline >= 0),
            "status": status, "limitation": limitation, "command": command}

def run_independent(df: pd.DataFrame, baseline_effect: float | None,
                    experiments: dict[str, Callable[[pd.DataFrame], pd.DataFrame]],
                    input_version: str, command: str) -> list[dict]:
    """Run each supplied filter independently; model/effect calculation is caller-owned."""
    rows=[]
    for name, transform in experiments.items():
        subset=transform(df)
        rows.append(result_row(name, input_version, len(df), len(subset),
                               len(df)-len(subset), None, baseline_effect, "prepared",
                               "Effect callback must be supplied using the frozen protocol.", command))
    return rows

def write_manifest(path: str | Path, payload: dict) -> None:
    Path(path).write_text(json.dumps(payload, indent=2), encoding="utf-8")

if __name__ == "__main__":
    raise SystemExit("Provide a complete curated table and explicit experiment callbacks; no default run is performed.")
