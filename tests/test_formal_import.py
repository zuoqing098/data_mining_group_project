import json

import pyarrow as pa
import pyarrow.parquet as pq

from steam_project.formal_import import main

COLUMNS = [("app_id", pa.int64()), ("app_name", pa.string()), ("review_id", pa.int64()),
           ("recommended", pa.bool_()), ("language", pa.string()),
           ("timestamp_created", pa.int64()), ("timestamp_updated", pa.int64()),
           ("steam_purchase", pa.bool_()), ("received_for_free", pa.bool_()),
           ("written_during_early_access", pa.bool_()), ("author.steamid", pa.int64()),
           ("author.playtime_at_review", pa.float64()), ("author.playtime_forever", pa.float64())]


def shard(path, rows):
    table = pa.Table.from_pylist(rows, schema=pa.schema(COLUMNS))
    pq.write_table(table, path)


def row(app, user, review, recommended, minutes, created=1577836800, snapshot=None):
    return {"app_id": app, "app_name": "game-%d" % app, "review_id": review,
            "recommended": recommended, "language": "english",
            "timestamp_created": created, "timestamp_updated": created,
            "steam_purchase": True, "received_for_free": False,
            "written_during_early_access": False, "author.steamid": user,
            "author.playtime_at_review": minutes,
            "author.playtime_forever": minutes if snapshot is None else snapshot}


def test_formal_import_applies_filters_dedup_and_writes_aggregates(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    shard(raw / "0000.parquet", [row(100, 1, 10, True, 600.0),
                                 row(100, 2, 11, False, 0.0)])
    shard(raw / "0001.parquet", [row(200, 3, 10, True, 600.0),          # exact duplicate of review 10
                                 row(200, 4, 12, True, None),           # playtime missing
                                 row(200, 5, 13, True, 300.0),
                                 row(200, 6, 14, True, 300.0, created=1640000000)])  # outside window (2021-12)
    config = tmp_path / "sample.json"
    config.write_text(json.dumps({"sampling": {"modeling": {"modulus": 5, "residue": 0}}}), encoding="utf-8")

    out, reports = tmp_path / "curated", tmp_path / "reports"
    assert main(["--config", str(config), "--input", str(raw),
                 "--out", str(out), "--reports", str(reports)]) == 0

    curated = pq.read_table(out / "reviews.parquet").to_pandas()
    assert len(curated) == 3
    assert set(curated["review_id"]) == {"10", "11", "13"}
    assert curated["playtime_basis"].unique().tolist() == ["at_review"]
    assert curated["recommended"].tolist() == [1, 0, 1]

    flow = dict(zip(*[column.tolist() for column in
                      __import__("pandas").read_csv(reports / "flow.csv").T.values]))
    assert flow["source_rows"] == 6
    assert flow["playtime_invalid"] == 1
    assert flow["time_invalid"] == 1
    assert flow["exact_duplicate_rows"] == 1
    assert flow["curated_rows"] == 3
    manifest = json.loads((reports / "import_manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "completed"
    assert manifest["source_shards"] == 2
    coverage = __import__("pandas").read_csv(reports / "coverage.csv")
    assert len(coverage) == 2
    assert "user_id" not in (reports / "coverage.csv").read_text(encoding="utf-8")


def test_coverage_median_uses_all_shards(tmp_path):
    import pandas as pd

    raw = tmp_path / "raw"
    raw.mkdir()
    shard(raw / "0000.parquet", [row(100, 1, 1, True, 0.0)])
    shard(raw / "0001.parquet", [row(100, 2, 2, True, 20.0),
                                 row(100, 3, 3, False, 60.0)])
    config = tmp_path / "sample.json"
    config.write_text(json.dumps({"sampling": {"modeling": {"modulus": 1, "residue": 0}}}))
    reports = tmp_path / "reports"
    assert main(["--config", str(config), "--input", str(raw),
                 "--out", str(tmp_path / "curated"), "--reports", str(reports), "--write-csv"]) == 0
    game = pd.read_csv(reports / "coverage.csv").iloc[0]
    assert game["reviews"] == 3
    assert game["median_playtime_minutes"] == 20.0
    manifest = json.loads((reports / "import_manifest.json").read_text(encoding="utf-8"))
    exported = pd.read_csv(manifest["outputs"]["curated_csv"])
    assert list(exported.columns) == manifest["columns"]
    assert exported.playtime_minutes.tolist() == [0.0, 20.0, 60.0]
