import numpy as np
import pandas as pd

from steam_project.formal_evaluation import build_split, hash_ids, score


def frame():
    rows = []
    for user in range(60):
        for game in (10, 20, 30):
            rows.append({"review_id": str(user * 100 + game), "user_id": str(user),
                         "game_id": str(game), "recommended": int((user + game) % 2),
                         "playtime_minutes": float(60 + user), "playtime_basis": "at_review"})
    data = pd.DataFrame(rows)
    data["playtime_hours"] = data["playtime_minutes"] / 60
    return data


def test_split_is_reviewer_disjoint_and_stable():
    data = frame()
    first = build_split(data, seed=7)
    second = build_split(data, seed=7)
    assert first["report"]["fingerprint"] == second["report"]["fingerprint"]
    assert first["report"]["no_reviewer_leak"] is True
    seen = []
    for name in ("train", "validation", "test"):
        rows = first["indices"][name]
        assert len(rows) > 0
        seen.append(set(data["user_id"].iloc[rows]))
    assert not (seen[0] & seen[1]) and not (seen[0] & seen[2]) and not (seen[1] & seen[2])


def test_fingerprint_ignores_order_but_not_content():
    assert hash_ids(["b", "a"]) == hash_ids(["a", "b"])
    assert hash_ids(["a", "b"]) != hash_ids(["a", "c"])


def test_score_reports_shared_metrics():
    values = score(np.array([0, 1, 1, 1]), np.array([0.2, 0.7, 0.8, 0.6]))
    for key in ("roc_auc", "brier_score", "log_loss", "average_precision", "n"):
        assert key in values
    assert values["n"] == 4
