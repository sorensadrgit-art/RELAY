"""Backup/restore drill (Plan 5 Task 6): pure comparison helpers; the pg_dump round trip
itself runs only in CI."""

from scripts.backup_drill import compare_counts, verdict


def test_compare_counts_reports_each_differing_table() -> None:
    src = {"tasks": 1, "task_events": 2, "receipts": 1}
    dst = {"tasks": 1, "task_events": 1, "receipts": 0}
    assert compare_counts(src, dst) == ["task_events: 2 != 1", "receipts: 1 != 0"]


def test_compare_counts_is_empty_when_equal() -> None:
    assert compare_counts({"tasks": 1}, {"tasks": 1}) == []


def test_missing_table_on_restore_is_a_difference() -> None:
    assert compare_counts({"tasks": 1}, {}) == ["tasks: 1 != 0"]


def test_zero_source_rows_is_a_failure() -> None:
    assert verdict({"tasks": 0}, {"tasks": 0}, "abc", "abc") == [
        "source has no tasks: nothing was drilled"
    ]


def test_digest_mismatch_is_a_failure() -> None:
    assert verdict({"tasks": 1}, {"tasks": 1}, "abc", "abd") == ["receipt digest abc != abd"]


def test_verdict_passes_when_everything_matches() -> None:
    assert verdict({"tasks": 1, "receipts": 1}, {"tasks": 1, "receipts": 1}, "abc", "abc") == []


def test_drill_compares_every_app_table() -> None:
    from scripts.backup_drill import TABLES
    from scripts.benchmark import APP_TABLES

    assert set(TABLES) == set(APP_TABLES)
