"""Stream a locally obtained Steam Reviews 2021 CSV into a bounded local table.

This module performs no downloads. The source is the CSV schema observed in
the najzeko/steam-reviews-2021 dataset and its separately identified HF mirror.
Full source scans and bounded output subsets are recorded separately. Output
reviews contain local user IDs and must remain under the private data area.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, BinaryIO

from .audit import COLUMNS


REQUIRED_SOURCE_COLUMNS = frozenset({
    "app_id", "review_id", "author.steamid", "recommended",
    "author.playtime_at_review", "timestamp_created",
})
HASH_PREFIX = "steam2021-review-v1:"
NULL_TOKENS = {"", "nan", "none", "null", "na", "n/a"}


class InvalidRow(ValueError):
    """A specific first failed field; safe to count without exposing row data."""


def _missing(value: Any) -> bool:
    return value is None or (isinstance(value, str) and value.strip().lower() in NULL_TOKENS)


def strict_identifier(value: Any, field: str) -> str:
    # Never pass identifiers through float: Steam IDs exceed IEEE-754 precision.
    if type(value) is int:
        text = str(value)
    elif isinstance(value, str):
        text = value.strip()
    else:
        raise InvalidRow(f"invalid_{field}")
    if not re.fullmatch(r"[0-9]+", text) or int(text) <= 0:
        raise InvalidRow(f"invalid_{field}")
    return text


def strict_boolean(value: Any, field: str, optional: bool = False) -> int | str:
    if optional and _missing(value):
        return ""
    if type(value) is bool:
        return int(value)
    if type(value) is int and value in (0, 1):
        return value
    if isinstance(value, str):
        token = value.strip().lower()
        if token in {"true", "1"}:
            return 1
        if token in {"false", "0"}:
            return 0
    raise InvalidRow(f"invalid_{field}")


def strict_minutes(value: Any, field: str, optional: bool = False) -> float | str:
    if optional and _missing(value):
        return ""
    if type(value) is bool:
        raise InvalidRow(f"invalid_{field}")
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        raise InvalidRow(f"invalid_{field}") from None
    if not math.isfinite(number) or number < 0:
        raise InvalidRow(f"invalid_{field}")
    return number


def strict_timestamp(value: Any, field: str, optional: bool = False) -> str:
    if optional and _missing(value):
        return ""
    try:
        seconds = strict_identifier(value, field)
        return datetime.fromtimestamp(int(seconds), tz=timezone.utc).isoformat()
    except (ValueError, OverflowError, OSError):
        raise InvalidRow(f"invalid_{field}") from None


def normalize_row(raw: dict[str, Any]) -> dict[str, Any]:
    """Normalize one CSV/HF row without carrying review text or vote counts."""
    if None in raw or any(value is None for value in raw.values()):
        # DictReader uses None for extra/missing CSV cells. JSON samples may
        # legitimately have optional nulls, so only require the source fields.
        if None in raw or any(raw.get(k) is None for k in REQUIRED_SOURCE_COLUMNS):
            raise InvalidRow("malformed_or_missing_required_cells")
    row = {name: "" for name in COLUMNS}
    row.update({
        "game_id": strict_identifier(raw.get("app_id"), "app_id"),
        "user_id": strict_identifier(raw.get("author.steamid"), "author.steamid"),
        "review_id": strict_identifier(raw.get("review_id"), "review_id"),
        "recommended": strict_boolean(raw.get("recommended"), "recommended"),
        "playtime_minutes": strict_minutes(raw.get("author.playtime_at_review"), "author.playtime_at_review"),
        "playtime_basis": "at_review",
        "created_at": strict_timestamp(raw.get("timestamp_created"), "timestamp_created"),
        "updated_at": strict_timestamp(raw.get("timestamp_updated"), "timestamp_updated", optional=True),
        "snapshot_minutes": strict_minutes(raw.get("author.playtime_forever"), "author.playtime_forever", optional=True),
    })
    for field in ("steam_purchase", "received_for_free", "written_during_early_access"):
        row[field] = strict_boolean(raw.get(field), field, optional=True)
    for source, target in (("language", "language"), ("app_name", "game_title")):
        value = raw.get(source)
        row[target] = str(value) if not _missing(value) else ""
    return row


def hash_selected(review_id: str, modulus: int = 1, residue: int = 0) -> bool:
    if modulus < 1 or not 0 <= residue < modulus:
        raise ValueError("requires modulus >= 1 and 0 <= residue < modulus")
    digest = hashlib.sha256((HASH_PREFIX + review_id).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") % modulus == residue


class _HashingReader(io.RawIOBase):
    """Hash bytes during CSV parsing, including quoted multiline records."""

    def __init__(self, source: BinaryIO):
        super().__init__()
        self.source = source
        self.digest = hashlib.sha256()
        self.n_bytes = 0

    def readable(self) -> bool:
        return True

    def readinto(self, buffer: Any) -> int:
        count = self.source.readinto(buffer)
        if count:
            self.digest.update(memoryview(buffer)[:count])
            self.n_bytes += count
        return count


def _json_save(path: Path, data: dict) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def import_csv(input_path: str | Path, out: str | Path, *, app_ids: list[str] | None = None,
               per_app_cap: int = 5000, max_output_rows: int = 100000,
               hash_modulus: int = 1, hash_residue: int = 0,
               max_source_rows: int | None = None) -> dict:
    """Scan the entire source by default, writing only a deterministic subset.

    Caps keep first valid eligible rows in source order and are not random
    samples. The selected review-ID set is bounded by max_output_rows; it
    ensures output uniqueness but does not audit source-wide ID uniqueness.
    """
    if per_app_cap <= 0 or max_output_rows <= 0 or (max_source_rows is not None and max_source_rows <= 0):
        raise ValueError("row limits must be positive")
    hash_selected("1", hash_modulus, hash_residue)
    allowed = {strict_identifier(value, "app_id") for value in app_ids} if app_ids else None
    source, destination = Path(input_path).resolve(), Path(out).resolve()
    if source.suffix.lower() != ".csv":
        raise ValueError("input must be an extracted local .csv, not a ZIP archive or URL")
    if destination.exists() and any(destination.iterdir()):
        raise ValueError("output directory must be fresh and empty")
    destination.mkdir(parents=True, exist_ok=True)
    manifest_path = destination / "import_manifest.json"
    manifest: dict[str, Any] = {
        "status": "running", "validation_passed": False,
        "started_at": datetime.now(timezone.utc).isoformat(),
        "source_dataset": "najzeko/steam-reviews-2021 (user-supplied local CSV; source authenticity not verified by filename)",
        "source_file_name": source.name, "source_scan_complete": False,
        "selection": {
            "app_ids": sorted(allowed) if allowed else "all encountered apps",
            "per_app_cap": per_app_cap, "max_output_rows": max_output_rows,
            "hash_modulus": hash_modulus, "hash_residue": hash_residue,
            "hash_rule": f"big-endian first 8 bytes SHA256('{HASH_PREFIX}' + exact review_id), modulo modulus",
            "max_source_rows": max_source_rows,
            "cap_rule": "first valid eligible rows in source order; caps do not stop a full source scan",
            "dedup_rule": "first retained valid review_id; only retained IDs tracked, not source-wide uniqueness",
        },
        "playtime_basis": "at_review", "normalized_columns": COLUMNS,
        "private_output_warning": "reviews.csv contains local user IDs and must not be committed or published",
        "limitations": [
            "Local source file size is separate from normalized analysis-subset size.",
            "A bounded prefix is a schema/format check, not a representative or whole-source analysis.",
            "Per-app/global caps retain source order; if hit, hash eligibility does not make the retained table a probability sample.",
            "The import establishes file and normalization evidence, not source license, version identity, or authenticity.",
            "The recorded recommendation may be updated after creation; at_review describes the playtime field only.",
        ],
    }
    _json_save(manifest_path, manifest)
    counters: Counter[str] = Counter()
    reasons: Counter[str] = Counter()
    per_game: dict[str, Counter] = defaultdict(Counter)
    seen: set[str] = set()
    hashing: _HashingReader | None = None
    part = destination / "reviews.csv.part"
    original_field_limit = csv.field_size_limit()
    try:
        stat_before = source.stat()
        manifest["source_size_bytes"] = stat_before.st_size
        # This bound concerns a single cell, not the full file or a text chunk.
        csv.field_size_limit(max(original_field_limit, 16 * 1024 * 1024))
        with source.open("rb") as binary, part.open("w", encoding="utf-8", newline="") as output:
            hashing = _HashingReader(binary)
            writer = csv.DictWriter(output, fieldnames=COLUMNS)
            writer.writeheader()
            with io.TextIOWrapper(io.BufferedReader(hashing), encoding="utf-8-sig", newline="") as text:
                reader = csv.DictReader(text, strict=True)
                header = reader.fieldnames or []
                if len(set(header)) != len(header):
                    raise ValueError("duplicate CSV header names")
                absent = REQUIRED_SOURCE_COLUMNS - set(header)
                if absent:
                    raise ValueError(f"missing required source columns: {sorted(absent)}")
                manifest["source_header"] = header
                while True:
                    if max_source_rows is not None and counters["source_rows_scanned"] >= max_source_rows:
                        manifest["stop_reason"] = "max_source_rows (logical CSV records, not physical lines)"
                        break
                    try:
                        raw = next(reader)
                    except StopIteration:
                        manifest["source_scan_complete"] = True
                        manifest["stop_reason"] = "end_of_file"
                        break
                    counters["source_rows_scanned"] += 1
                    try:
                        game = strict_identifier(raw.get("app_id"), "app_id")
                    except InvalidRow:
                        game = "invalid_app_id"
                    group = per_game[game]
                    group["source_rows_scanned"] += 1
                    try:
                        # CSV missing cells are distinct from optional JSON nulls.
                        if None in raw or any(value is None for value in raw.values()):
                            raise InvalidRow("malformed_csv_cells")
                        row = normalize_row(raw)
                    except InvalidRow as exc:
                        counters["invalid_rows"] += 1
                        group["invalid_rows"] += 1
                        reasons[str(exc)] += 1
                        continue
                    counters["valid_rows"] += 1
                    group["valid_rows"] += 1
                    if row["updated_at"] and row["updated_at"] != row["created_at"]:
                        counters["valid_rows_with_changed_timestamp"] += 1
                    if allowed is not None and row["game_id"] not in allowed:
                        counters["excluded_app_filter"] += 1
                        group["excluded_app_filter"] += 1
                        continue
                    if not hash_selected(row["review_id"], hash_modulus, hash_residue):
                        counters["excluded_hash_condition"] += 1
                        group["excluded_hash_condition"] += 1
                        continue
                    counters["hash_eligible_rows"] += 1
                    group["hash_eligible_rows"] += 1
                    if row["review_id"] in seen:
                        reason = "excluded_duplicate_retained_id"
                    elif group["written_rows"] >= per_app_cap:
                        reason = "excluded_per_app_cap"
                    elif counters["written_rows"] >= max_output_rows:
                        reason = "excluded_global_cap"
                    else:
                        writer.writerow(row)
                        seen.add(row["review_id"])
                        counters["written_rows"] += 1
                        group["written_rows"] += 1
                        group["written_recommended"] += row["recommended"]
                        group["written_not_recommended"] += 1 - row["recommended"]
                        group["written_zero_minutes"] += row["playtime_minutes"] == 0
                        group["written_long_not_recommended_10h"] += row["playtime_minutes"] >= 600 and row["recommended"] == 0
                        continue
                    counters[reason] += 1
                    group[reason] += 1
        stat_after = source.stat()
        if (stat_before.st_size, stat_before.st_mtime_ns) != (stat_after.st_size, stat_after.st_mtime_ns):
            raise RuntimeError("source changed during import; results are not a stable-file scan")
        if counters["valid_rows"] + counters["invalid_rows"] != counters["source_rows_scanned"]:
            raise AssertionError("source row accounting failed")
        selected_accounting = sum(counters[key] for key in (
            "written_rows", "excluded_app_filter", "excluded_hash_condition",
            "excluded_duplicate_retained_id", "excluded_per_app_cap", "excluded_global_cap",
        ))
        if selected_accounting != counters["valid_rows"]:
            raise AssertionError("selection row accounting failed")
        part.replace(destination / "reviews.csv")
        coverage = {game: dict(counts) for game, counts in sorted(per_game.items())}
        _json_save(destination / "import_coverage.json", {"per_game": coverage, "invalid_first_reason": dict(reasons)})
        manifest.update({
            "status": "completed", "validation_passed": True,
            "finished_at": datetime.now(timezone.utc).isoformat(),
            "counts": dict(counters), "invalid_first_reason": dict(reasons),
            "source_bytes_read_and_hashed": hashing.n_bytes,
            "source_sha256": hashing.digest.hexdigest(),
            "source_hash_scope": "whole_file" if hashing.n_bytes == stat_before.st_size else "read_prefix_including_buffer_readahead",
            "source_was_stable_during_scan": True,
            "output_id_uniqueness_checked": True, "source_wide_id_uniqueness_checked": False,
            "ready_for_analysis": counters["written_rows"] > 0,
            "output_rows": counters["written_rows"],
            "output_size_bytes": (destination / "reviews.csv").stat().st_size,
            "output_is_limited_subset": bool(max_source_rows is not None or allowed is not None or hash_modulus > 1
                                            or counters["excluded_per_app_cap"] or counters["excluded_global_cap"]),
            "outputs": ["reviews.csv (private individual rows)", "import_coverage.json (aggregate)"]
        })
        _json_save(manifest_path, manifest)
        return manifest
    except Exception as exc:
        manifest.update({"status": "failed", "validation_passed": False,
                         "finished_at": datetime.now(timezone.utc).isoformat(),
                         "counts": dict(counters), "invalid_first_reason": dict(reasons),
                         "error_type": type(exc).__name__, "error": str(exc)})
        if hashing is not None:
            manifest["source_bytes_read_and_hashed"] = hashing.n_bytes
            manifest["source_sha256_read_prefix"] = hashing.digest.hexdigest()
        _json_save(manifest_path, manifest)
        raise
    finally:
        csv.field_size_limit(original_field_limit)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, help="Already obtained, extracted CSV; no network requests")
    parser.add_argument("--out", required=True, help="Fresh private output directory (for example data/private/steam2021-audit)")
    parser.add_argument("--app-id", action="append", dest="app_ids", help="Repeat to restrict included app IDs")
    parser.add_argument("--per-app-cap", type=int, default=5000)
    parser.add_argument("--max-output-rows", type=int, default=100000)
    parser.add_argument("--hash-modulus", type=int, default=1)
    parser.add_argument("--hash-residue", type=int, default=0)
    parser.add_argument("--max-source-rows", type=int, help="Optional format-check prefix; default scans to EOF")
    args = parser.parse_args(argv)
    try:
        manifest = import_csv(args.input, args.out, app_ids=args.app_ids,
                              per_app_cap=args.per_app_cap, max_output_rows=args.max_output_rows,
                              hash_modulus=args.hash_modulus, hash_residue=args.hash_residue,
                              max_source_rows=args.max_source_rows)
    except Exception as exc:
        print(f"Import failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({"status": manifest["status"], "source_scan_complete": manifest["source_scan_complete"],
                      "source_rows_scanned": manifest["counts"].get("source_rows_scanned", 0),
                      "output_rows": manifest["output_rows"], "source_size_bytes": manifest["source_size_bytes"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
