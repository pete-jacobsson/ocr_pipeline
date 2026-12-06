"""Tests for OCROrchestrator.set_up_ocr_tracker (one per docstring TEST CRITERIA entry)."""

import json
import stat
from pathlib import Path

import pytest

from ocr_pipeline.ocr_controllers import OCROrchestrator

FIELDS = {"filename", "is_ocr_d", "chandra_attempted", "time_confirmed", "method"}


def _make_data_dir(tmp_path: Path, files: list[str]) -> Path:
    to_ocr = tmp_path / "to_ocr"
    to_ocr.mkdir()
    for name in files:
        (to_ocr / name).write_bytes(b"img")
    return tmp_path


def _assert_fresh_tracker(data_dir: Path, expected_files: list[str]) -> None:
    records = json.loads((data_dir / "ocr_tracker.json").read_text())
    assert [r["filename"] for r in records] == sorted(expected_files)
    for r in records:
        assert set(r) == FIELDS
        assert r["is_ocr_d"] == "No"
        assert r["chandra_attempted"] is False
        assert r["time_confirmed"] is None
        assert r["method"] is None


def test_existing_tracker_passes(tmp_path: Path) -> None:
    data_dir = _make_data_dir(tmp_path, ["a.png", "b.jpg"])
    tracker = data_dir / "ocr_tracker.json"
    content = '[{"filename": "a.png", "is_ocr_d": "Yes"}]'
    tracker.write_text(content)

    OCROrchestrator(data_dir, "chandra").set_up_ocr_tracker()

    assert tracker.read_text() == content


def test_empty_tracker_is_recreated(tmp_path: Path) -> None:
    data_dir = _make_data_dir(tmp_path, ["b.jpg", "a.png"])
    (data_dir / "ocr_tracker.json").write_text("")

    OCROrchestrator(data_dir, "chandra").set_up_ocr_tracker()

    _assert_fresh_tracker(data_dir, ["a.png", "b.jpg"])


def test_missing_tracker_is_created(tmp_path: Path) -> None:
    data_dir = _make_data_dir(tmp_path, ["b.jpg", "a.png"])

    OCROrchestrator(data_dir, "chandra").set_up_ocr_tracker()

    _assert_fresh_tracker(data_dir, ["a.png", "b.jpg"])


def test_duplicate_names_raise_and_no_tracker(tmp_path: Path) -> None:
    data_dir = _make_data_dir(tmp_path, ["scan.png", "scan.jpg", "other.png"])

    with pytest.raises(ValueError, match=r"scan\.jpg, scan\.png"):
        OCROrchestrator(data_dir, "chandra").set_up_ocr_tracker()

    assert not (data_dir / "ocr_tracker.json").exists()


def test_first_run_makes_to_ocr_read_only(tmp_path: Path) -> None:
    data_dir = _make_data_dir(tmp_path, ["a.png", "b.jpg"])

    OCROrchestrator(data_dir, "chandra").set_up_ocr_tracker()

    to_ocr = data_dir / "to_ocr"
    write_bits = stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH
    assert to_ocr.stat().st_mode & write_bits == 0
    for path in to_ocr.iterdir():
        assert path.stat().st_mode & write_bits == 0


def test_hidden_file_not_tracked(tmp_path: Path) -> None:
    data_dir = _make_data_dir(tmp_path, ["a.png", ".DS_Store"])

    OCROrchestrator(data_dir, "chandra").set_up_ocr_tracker()

    _assert_fresh_tracker(data_dir, ["a.png"])
