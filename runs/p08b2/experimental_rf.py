"""Non-formal P08b2 experiment; does not publish task outputs."""
from __future__ import annotations
import json, time, platform
import sys
from pathlib import Path
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import average_precision_score, brier_score_loss, log_loss, roc_auc_score
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from steam_project.analysis import reviewer_split, validate_curated
DATA = ROOT / "data/local/steam2021-model-data/steam2021-model-data/steam2021-model-4315814.parquet"
OUT = ROOT / "runs/p08b2/experimental-rf-20261212"

def metrics(y, p):
    return {"log_loss": float(log_loss(y, p, labels=[0, 1]),),
            "brier_score": float(brier_score_loss(y, p)),
            "roc_auc": float(roc_auc_score(y, p)),
            "average_precision": float(average_precision_score(y, p)),
            "average_precision_nonrecommended": float(average_precision_score(1-y, 1-p)),
            "n": int(len(y))}

def main():
    OUT.mkdir(parents=True, exist_ok=True)
    started = time.time()
    cols = ["game_id", "user_id", "review_id", "recommended", "playtime_minutes", "playtime_basis"]
    raw = pd.read_parquet(DATA, columns=cols)
    data = validate_curated(raw)
    split = reviewer_split(data, seed=20261202)
    train, val, test = (split[k] for k in ("train", "validation", "test"))
    mapping = {v: i for i, v in enumerate(sorted(data.iloc[train]["game_id"].unique()))}
    game = data["game_id"].map(mapping).fillna(-1).astype("int32")
    X = np.column_stack([data["playtime_hours"].to_numpy(dtype="float32"), game.to_numpy()])
    y = data["recommended"].to_numpy(dtype="int8")
    manifest = {"status":"running", "formal":False, "data":str(DATA.relative_to(ROOT)),
                "input_rows":int(len(data)), "split_seed":20261202,
                "partitions":{k:int(len(v)) for k,v in split.items()},
                "features":["playtime_hours","game_id_ordinal_train_only"],
                "candidates": [8,12,16], "params":{"n_estimators":100,"min_samples_leaf":100,
                "max_features":"sqrt","criterion":"gini","bootstrap":True,"max_samples":None,
                "class_weight":None,"random_state":20261202,"n_jobs":2},
                "python":platform.python_version()}
    trials=[]; selected=None
    for depth in (8,12,16):
        t=time.time(); model=RandomForestClassifier(max_depth=depth, n_estimators=100,
            min_samples_leaf=100, max_features="sqrt", criterion="gini", bootstrap=True,
            max_samples=None, class_weight=None, random_state=20261202, n_jobs=2)
        model.fit(X[train], y[train])
        pv=model.predict_proba(X[val])[:,1]
        rec={"max_depth":depth,"validation_log_loss":float(log_loss(y[val],pv,labels=[0,1])),
             "fit_seconds":time.time()-t}
        trials.append(rec)
        if selected is None or rec["validation_log_loss"] < selected["validation_log_loss"]:
            selected={**rec,"model":model}
        del model
    # Refit only the selected candidate on train, as required by the preparation protocol.
    depth=selected["max_depth"]
    model=RandomForestClassifier(max_depth=depth,n_estimators=100,min_samples_leaf=100,
        max_features="sqrt",criterion="gini",bootstrap=True,max_samples=None,class_weight=None,
        random_state=20261202,n_jobs=2)
    model.fit(X[train], y[train]); pt=model.predict_proba(X[test])[:,1]
    manifest.update({"status":"completed","runtime_seconds":time.time()-started,
                     "trials":[{k:v for k,v in x.items()} for x in trials],
                     "selected_max_depth":depth,"test_metrics":metrics(y[test],pt),
                     "note":"Non-formal local experiment; revalidate against published P08a before submission."})
    (OUT/"run_manifest.json").write_text(json.dumps(manifest,indent=2),encoding="utf-8")
    pd.DataFrame(trials).to_csv(OUT/"validation_trials.csv",index=False)
    pd.DataFrame([metrics(y[test],pt)]).to_csv(OUT/"test_metrics.csv",index=False)
    print(json.dumps(manifest,indent=2))

if __name__ == "__main__": main()
