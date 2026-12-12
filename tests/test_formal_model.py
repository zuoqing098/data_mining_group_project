import numpy as np
import pandas as pd

from steam_project.formal_model import FORMAL_PARAMS, build_features, make_model, score_binary, selected_depth


def test_features_use_train_only_game_mapping():
    df = pd.DataFrame({"game_id": ["b", "a", "c"], "playtime_hours": [1.0, 2.0, 3.0]})
    X, mapping = build_features(df, np.array([0, 1]))
    assert mapping == {"a": 0, "b": 1}
    assert X[:, 1].tolist() == [1, 0, -1]


def test_formal_defaults_match_handoff():
    assert FORMAL_PARAMS["n_estimators"] == 300
    assert FORMAL_PARAMS["min_samples_leaf"] == 200
    assert FORMAL_PARAMS["random_state"] == 20261202
    assert make_model().get_params()["n_jobs"] == -1


def test_score_and_depth_selection():
    result = score_binary(np.array([0, 1, 1, 0]), np.array([0.1, 0.8, 0.7, 0.2]))
    assert result["n"] == 4
    trials = pd.DataFrame({"max_depth": [8, 12, 16], "validation_log_loss": [0.4, 0.2, 0.2]})
    assert selected_depth(trials) == 12
