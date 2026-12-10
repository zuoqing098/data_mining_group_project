"""Small synthetic CSV checks; none of these fixtures are research evidence."""

import csv
import hashlib
import json

import pytest

from steam_project.audit import COLUMNS
from steam_project.import_2021 import (
    InvalidRow, hash_selected, import_csv, normalize_row, strict_boolean,
    strict_identifier, strict_minutes,
)


def source_row(index=0, app="990000000001"):
    # Deliberately synthetic IDs: no actual preview identity is a test fixture.
    return {"app_id": app, "review_id": str(990000000000000001 + index),
            "author.steamid": str(90000000000000001 + index),
            "recommended": "False" if index % 2 else "True",
            "author.playtime_at_review": "1909.0", "author.playtime_forever": "1950.0",
            "timestamp_created": "1611381629", "timestamp_updated": "1611381629",
            "steam_purchase": "True", "received_for_free": "False",
            "written_during_early_access": "False", "language": "schinese",
            "app_name": "Fixture game", "review": "Synthetic quoted, cell\nsecond physical line"}


def write_source(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def read_normalized(out):
    with (out / "reviews.csv").open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream))


def test_ids_never_round_via_float_and_string_false_is_not_true():
    row = normalize_row(source_row(1))
    assert row["user_id"] == "90000000000000002"
    assert row["recommended"] == 0
    assert row["playtime_minutes"] == 1909.0
    assert row["playtime_basis"] == "at_review"
    assert row["steam_purchase"] == 1
    assert row["created_at"] == "2021-01-23T06:00:29+00:00"
    assert set(row) == set(COLUMNS)
    assert "review" not in row
    with pytest.raises(InvalidRow):
        strict_identifier(90000000000000001.0, "user_id")
    with pytest.raises(InvalidRow):
        strict_identifier("9.000000000000001e16", "user_id")


@pytest.mark.parametrize("value", ["unknown", 2, -1, "nan", "", 1.0])
def test_booleans_are_strict(value):
    with pytest.raises(InvalidRow):
        strict_boolean(value, "recommended")


@pytest.mark.parametrize("value", ["-1", "nan", "inf", float("inf"), True, ""])
def test_minutes_are_finite_nonnegative(value):
    with pytest.raises(InvalidRow):
        strict_minutes(value, "playtime")


def test_full_scan_keeps_caps_separate_and_hashes_all_bytes(tmp_path):
    source = tmp_path / "source.csv"
    rows = [source_row(i, "990000000001" if i < 5 else "990000000002") for i in range(8)]
    write_source(source, rows)
    out = tmp_path / "out"
    manifest = import_csv(source, out, per_app_cap=2)
    assert manifest["source_scan_complete"]
    assert manifest["counts"]["source_rows_scanned"] == 8
    assert manifest["counts"]["excluded_per_app_cap"] == 4
    assert manifest["output_rows"] == 4
    assert manifest["source_hash_scope"] == "whole_file"
    assert manifest["source_sha256"] == hashlib.sha256(source.read_bytes()).hexdigest()
    assert manifest["source_size_bytes"] == source.stat().st_size
    assert manifest["output_is_limited_subset"]
    assert len(read_normalized(out)) == 4
    assert "review" not in read_normalized(out)[0]
    # A physical newline in the text must not be counted as a new CSV record.
    assert source.read_text(encoding="utf-8-sig").count("\n") > 9


def test_hash_condition_is_reproducible_and_not_python_hash(tmp_path):
    source = tmp_path / "source.csv"
    rows = [source_row(i) for i in range(60)]
    write_source(source, rows)
    m1 = import_csv(source, tmp_path / "a", hash_modulus=5, hash_residue=2)
    m2 = import_csv(source, tmp_path / "b", hash_modulus=5, hash_residue=2)
    a, b = read_normalized(tmp_path / "a"), read_normalized(tmp_path / "b")
    assert a == b
    assert 0 < m1["output_rows"] < 60
    assert m1["counts"] == m2["counts"]
    for row in a:
        assert hash_selected(row["review_id"], 5, 2)
    with pytest.raises(ValueError):
        hash_selected("1", 0, 0)


def test_invalid_rows_dedup_and_filters_are_accounted(tmp_path):
    source = tmp_path / "source.csv"
    rows = [source_row(i) for i in range(6)]
    rows[1]["recommended"] = "uncertain"
    rows[2]["author.playtime_at_review"] = "-1"
    rows[3] = source_row(0)  # retained first, duplicate later
    rows[4]["app_id"] = "990000000002"
    write_source(source, rows)
    out = tmp_path / "out"
    result = import_csv(source, out, app_ids=["990000000001"])
    assert result["counts"]["invalid_rows"] == 2
    assert result["counts"]["valid_rows"] == 4
    assert result["counts"]["excluded_duplicate_retained_id"] == 1
    assert result["counts"]["excluded_app_filter"] == 1
    assert result["output_rows"] == 2
    assert len({r["review_id"] for r in read_normalized(out)}) == 2
    assert not result["source_wide_id_uniqueness_checked"]


def test_bounded_scan_not_reported_as_complete_even_if_buffer_read_ahead(tmp_path):
    source = tmp_path / "source.csv"
    write_source(source, [source_row(i) for i in range(8)])
    result = import_csv(source, tmp_path / "out", max_source_rows=3)
    assert not result["source_scan_complete"]
    assert result["counts"]["source_rows_scanned"] == 3
    assert result["output_rows"] == 3
    assert "max_source_rows" in result["stop_reason"]
    assert result["output_is_limited_subset"]


def test_global_output_limit_does_not_stop_source_scan(tmp_path):
    source = tmp_path / "source.csv"
    write_source(source, [source_row(i, str(500 + i)) for i in range(8)])
    out = tmp_path / "out"
    result = import_csv(source, out, max_output_rows=2)
    assert result["source_scan_complete"]
    assert result["counts"]["source_rows_scanned"] == 8
    assert result["output_rows"] == 2
    assert result["counts"]["excluded_global_cap"] == 6


def test_missing_required_header_fails_without_formal_output(tmp_path):
    source = tmp_path / "bad.csv"
    row = source_row()
    del row["author.playtime_at_review"]
    write_source(source, [row])
    out = tmp_path / "failed"
    with pytest.raises(ValueError, match="required"):
        import_csv(source, out)
    result = json.loads((out / "import_manifest.json").read_text(encoding="utf-8"))
    assert result["status"] == "failed"
    assert not result["validation_passed"]
    assert not (out / "reviews.csv").exists()


def test_optional_values_and_output_reuse(tmp_path):
    row = source_row()
    row["author.playtime_forever"] = ""
    row["steam_purchase"] = ""
    assert normalize_row(row)["snapshot_minutes"] == ""
    assert normalize_row(row)["steam_purchase"] == ""
    source = tmp_path / "source.csv"
    write_source(source, [row])
    out = tmp_path / "out"
    import_csv(source, out)
    with pytest.raises(ValueError, match="empty"):
        import_csv(source, out)
