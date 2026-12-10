"""Build the curated Steam 2021 analysis table from the audited parquet shards.

Two streaming passes: the first decides which valid rows survive (filters and
duplicate rules from configs/formal-sample.json), the second writes the private
curated parquet and the aggregate evidence. Row counts are kept as numpy arrays
so memory stays near one gigabyte instead of loading the whole table.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from tempfile import NamedTemporaryFile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.csv as arrow_csv
import pyarrow.parquet as pq

HASH_PREFIX = "steam2021-review-v1:"
SOURCE_COLUMNS = ["app_id", "app_name", "review_id", "recommended", "language",
                  "timestamp_created", "timestamp_updated", "steam_purchase",
                  "received_for_free", "written_during_early_access",
                  "author.steamid", "author.playtime_at_review", "author.playtime_forever"]
WINDOW_START = int(pd.Timestamp("2010-11-19T20:17:16Z").timestamp())
WINDOW_END = int(pd.Timestamp("2021-01-23T18:24:47Z").timestamp())
UPDATED_LIMIT = int(pd.Timestamp("2021-01-31T00:00:00Z").timestamp())

SCHEMA = pa.schema([
    ("game_id", pa.string()), ("user_id", pa.string()), ("review_id", pa.string()),
    ("recommended", pa.int8()), ("playtime_minutes", pa.float64()),
    ("playtime_basis", pa.string()), ("created_at", pa.string()), ("updated_at", pa.string()),
    ("language", pa.string()), ("steam_purchase", pa.int8()), ("game_title", pa.string()),
    ("snapshot_minutes", pa.float64()), ("received_for_free", pa.int8()),
    ("written_during_early_access", pa.int8()),
    ("snapshot_before_review", pa.bool_()), ("updated_after_window", pa.bool_()),
])


def sha256_file(path: Path, chunk: int = 1 << 22) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for block in iter(lambda: stream.read(chunk), b""):
            digest.update(block)
    return digest.hexdigest()


def scan_filters(paths: list[Path]) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, list[dict], dict]:
    """First pass: keep the four decision columns for rows that pass the filters."""
    blocks: list[tuple[np.ndarray, ...]] = []
    per_file, counts = [], {"source_rows": 0, "label_missing": 0, "playtime_invalid": 0, "time_invalid": 0}
    for path in paths:
        table = pq.read_table(path, columns=["review_id", "recommended",
                                             "author.playtime_at_review", "timestamp_created"])
        ids = table["review_id"].to_numpy(zero_copy_only=False).astype(np.int64)
        recommended = table["recommended"].to_numpy(zero_copy_only=False)
        minutes = table["author.playtime_at_review"].to_numpy(zero_copy_only=False).astype(np.float64)
        created = table["timestamp_created"].to_numpy(zero_copy_only=False).astype(np.int64)
        counts["source_rows"] += len(ids)
        label_ok = ~pd.isna(recommended)
        playtime_ok = np.isfinite(minutes) & (minutes >= 0)
        time_ok = (created >= WINDOW_START) & (created <= WINDOW_END)
        counts["label_missing"] += int((~label_ok).sum())
        counts["playtime_invalid"] += int((label_ok & ~playtime_ok).sum())
        counts["time_invalid"] += int((label_ok & playtime_ok & ~time_ok).sum())
        valid = label_ok & playtime_ok & time_ok
        per_file.append({"file": path.name, "source_rows": int(len(ids)), "valid_rows": int(valid.sum()),
                         "bytes": path.stat().st_size, "sha256": sha256_file(path)})
        blocks.append((ids[valid], recommended[valid].astype(np.int8), minutes[valid], created[valid]))
        print(f"scan {path.name}: {len(ids)} rows, {int(valid.sum())} valid", flush=True)
    ids = np.concatenate([b[0] for b in blocks])
    recommended = np.concatenate([b[1] for b in blocks])
    minutes = np.concatenate([b[2] for b in blocks])
    created = np.concatenate([b[3] for b in blocks])
    return ids, recommended, minutes, created, per_file, counts


def dedup_mask(ids: np.ndarray, recommended: np.ndarray, minutes: np.ndarray, created: np.ndarray) -> tuple[np.ndarray, dict]:
    """Exact duplicate ids collapse to one row; ids whose rows disagree are dropped entirely."""
    order = np.argsort(ids, kind="stable")
    sorted_ids = ids[order]
    same = np.zeros(len(ids), dtype=bool)
    same[1:] = sorted_ids[1:] == sorted_ids[:-1]
    starts = np.flatnonzero(~same)
    ends = np.append(starts[1:], len(ids))
    sizes = ends - starts
    keep = np.ones(len(ids), dtype=bool)
    exact_duplicates = conflicts = 0
    for start, end in zip(starts[sizes > 1], ends[sizes > 1]):
        first = order[start]
        identical = True
        for position in range(start + 1, end):
            index = order[position]
            if (recommended[index] != recommended[first] or minutes[index] != minutes[first]
                    or created[index] != created[first]):
                identical = False
                break
        if identical:
            keep[order[start + 1:end]] = False
            exact_duplicates += int(end - start - 1)
        else:
            keep[order[start:end]] = False
            conflicts += int(end - start)
    return keep, {"conflicting_rows": conflicts, "exact_duplicate_rows": exact_duplicates,
                  "kept_rows": int(keep.sum())}


def model_flags(review_ids, offsets: np.ndarray, modulus: int, residue: int) -> np.ndarray:
    flags = np.zeros(len(review_ids), dtype=bool)
    for index, value in enumerate(review_ids):
        digest = hashlib.sha256((HASH_PREFIX + str(value)).encode("utf-8")).digest()
        flags[index] = int.from_bytes(digest[:8], "big") % modulus == residue
    return flags


def to_table(frame: pd.DataFrame) -> pa.Table:
    minutes = frame["author.playtime_at_review"].to_numpy(dtype=np.float64)
    snapshot = frame["author.playtime_forever"].to_numpy(dtype=np.float64)
    created = frame["timestamp_created"].to_numpy(dtype=np.int64)
    updated = frame["timestamp_updated"].to_numpy(dtype=np.int64)
    out = pd.DataFrame({
        "game_id": frame["app_id"].astype("int64").astype(str),
        "user_id": frame["author.steamid"].astype("int64").astype(str),
        "review_id": frame["review_id"].astype("int64").astype(str),
        "recommended": frame["recommended"].to_numpy(dtype=np.int8),
        "playtime_minutes": minutes,
        "playtime_basis": "at_review",
        "created_at": pd.to_datetime(created, unit="s", utc=True).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "updated_at": pd.to_datetime(updated, unit="s", utc=True).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "language": frame["language"].astype(str),
        "steam_purchase": frame["steam_purchase"].to_numpy(dtype=np.int8),
        "game_title": frame["app_name"].astype(str),
        "snapshot_minutes": snapshot,
        "received_for_free": frame["received_for_free"].to_numpy(dtype=np.int8),
        "written_during_early_access": frame["written_during_early_access"].to_numpy(dtype=np.int8),
        "snapshot_before_review": snapshot < minutes,
        "updated_after_window": updated > UPDATED_LIMIT,
    })
    return pa.Table.from_pandas(out, schema=SCHEMA, preserve_index=False, safe=False)


def export_private_csv(source: Path, target: Path) -> None:
    temporary = NamedTemporaryFile(dir=target.parent, suffix=".tmp", delete=False)
    temp_path = Path(temporary.name)
    try:
        with temporary as stream, pq.ParquetFile(source) as table:
            with arrow_csv.CSVWriter(stream, table.schema_arrow) as writer:
                for batch in table.iter_batches(batch_size=65536):
                    writer.write_batch(batch)
        temp_path.replace(target)
    finally:
        temp_path.unlink(missing_ok=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="configs/formal-sample.json")
    parser.add_argument("--input", default="data/raw/steam2021")
    parser.add_argument("--out", default="data/processed/steam2021-curated")
    parser.add_argument("--reports", default="reports/formal/data")
    parser.add_argument("--write-csv", action="store_true",
                        help="Also export reviews.csv next to the private curated Parquet table")
    args = parser.parse_args(argv)

    paths = sorted(Path(args.input).glob("*.parquet"))
    if not paths:
        print("no parquet shards", file=sys.stderr)
        return 1
    config = json.loads(Path(args.config).read_text(encoding="utf-8"))
    modulus = config["sampling"]["modeling"]["modulus"]
    residue = config["sampling"]["modeling"]["residue"]

    ids, recommended, minutes, created, per_file, counts = scan_filters(paths)
    keep, dedup = dedup_mask(ids, recommended, minutes, created)
    del ids, recommended, minutes, created
    print("dedup", dedup, flush=True)

    out_dir = Path(args.out)
    model_dir = out_dir.parent / (out_dir.name + "-model")
    out_dir.mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)
    full_path, model_path = out_dir / "reviews.parquet", model_dir / "reviews.parquet"
    for stale in (full_path, model_path):
        stale.unlink(missing_ok=True)

    cursor = 0
    written = model_written = 0
    coverage: dict[str, list] = {}
    full_writer = pq.ParquetWriter(full_path, SCHEMA, compression="zstd")
    model_writer = pq.ParquetWriter(model_path, SCHEMA, compression="zstd")
    for path, meta in zip(paths, per_file):
        rows = meta["source_rows"]
        valid = meta["valid_rows"]
        keep_valid = keep[cursor:cursor + valid]
        cursor += valid
        frame = pq.read_table(path, columns=SOURCE_COLUMNS).to_pandas()
        label_ok = frame["recommended"].notna()
        playtime_ok = np.isfinite(frame["author.playtime_at_review"].to_numpy(dtype=np.float64)) & \
            (frame["author.playtime_at_review"].to_numpy(dtype=np.float64) >= 0)
        created_col = frame["timestamp_created"].to_numpy(dtype=np.int64)
        time_ok = (created_col >= WINDOW_START) & (created_col <= WINDOW_END)
        valid_mask = np.asarray(label_ok & playtime_ok & time_ok)
        selected = frame.loc[valid_mask].reset_index(drop=True).loc[keep_valid].reset_index(drop=True)
        table = to_table(selected)
        full_writer.write_table(table)
        written += len(selected)
        flags = model_flags(selected["review_id"].to_numpy(dtype=np.int64), None, modulus, residue)
        if flags.any():
            model_writer.write_table(table.filter(pa.array(flags)))
            model_written += int(flags.sum())
        for app_id, game in selected.groupby("app_id"):
            entry = coverage.setdefault(str(int(app_id)), [game["app_name"].iloc[0], 0, 0, []])
            entry[1] += len(game)
            entry[2] += int(game["recommended"].sum())
            entry[3].append(game["author.playtime_at_review"].to_numpy(dtype=np.float64, copy=True))
        print(f"write {path.name}: {len(selected)} kept, total {written}", flush=True)
    full_writer.close()
    model_writer.close()
    if args.write_csv:
        export_private_csv(full_path, out_dir / "reviews.csv")

    flow = {**counts, **dedup, "curated_rows": written, "model_rows": model_written}
    flow["excluded_total"] = counts["source_rows"] - written
    reports = Path(args.reports)
    reports.mkdir(parents=True, exist_ok=True)
    pd.DataFrame([{"step": k, "rows": v} for k, v in flow.items()]).to_csv(reports / "flow.csv", index=False)
    pd.DataFrame(per_file).to_csv(reports / "source_files.csv", index=False)
    coverage_frame = pd.DataFrame(
        [{"game_id": k, "game_title": v[0], "reviews": v[1], "recommended": v[2],
          "recommend_rate": v[2] / v[1],
          "median_playtime_minutes": float(np.median(np.concatenate(v[3])))} for k, v in coverage.items()]
    ).sort_values("reviews", ascending=False)
    coverage_frame["review_share"] = coverage_frame["reviews"] / coverage_frame["reviews"].sum()
    coverage_frame.to_csv(reports / "coverage.csv", index=False)

    manifest = {
        "status": "completed",
        "built_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "command": "python -m steam_project.formal_import",
        "config": Path(args.config).as_posix(), "config_sha256": sha256_file(Path(args.config)),
        "config_semantic_sha256": hashlib.sha256(
            json.dumps(config, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
        ).hexdigest(),
        "input_glob": (Path(args.input) / "*.parquet").as_posix(),
        "source_shards": len(paths),
        "flow": flow,
        "columns": SCHEMA.names,
        "missing_columns": {"refunded": "the 2021 source has no refund field"},
        "outputs": {"curated_parquet": full_path.as_posix(), "curated_rows": written,
                    "model_parquet": model_path.as_posix(), "model_rows": model_written},
        "private_warning": "curated parquet holds local user ids; it stays out of the repository",
    }
    if args.write_csv:
        manifest["outputs"]["curated_csv"] = (out_dir / "reviews.csv").as_posix()
    (reports / "import_manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"flow": flow}, ensure_ascii=False), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
