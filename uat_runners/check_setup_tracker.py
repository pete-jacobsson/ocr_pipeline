#!/usr/bin/env python3
"""UAT for dev_plan step 3: OCROrchestrator.set_up_ocr_tracker().

Run on the host, as your normal user, from anywhere in the repo:

    python3 uat_runners/check_setup_tracker.py [DATA_DIR] [--wait SECONDS]

DATA_DIR defaults to /home/pete/Documents/ocr_files/ocr_pipe_test_1/ and must contain
to_ocr/ and no ocr_tracker.json yet (remove it first for a fresh creation test).

Sequence:
  1. Run set_up_ocr_tracker(). Check that ocr_tracker.json appears and looks as expected:
     a JSON list, one record per regular non-hidden file in to_ocr/, sorted by filename,
     exactly the five README fields with their initial values. Check that to_ocr/ and its
     files are now read-only.
  2. Wait (default 60 s), then run set_up_ocr_tracker() again.
  3. Check that the tracker was not re-created: same modification time, same inode, and
     same content (the method's output is the tracker file).

Prints PASS/FAIL per check and an overall result; exit code 0 on success, 1 on failure.
Note: the run makes to_ocr/ read-only (by design). Undo with: chmod -R u+w <DATA_DIR>/to_ocr
"""

import argparse
import hashlib
import json
import stat
import sys
import time
from pathlib import Path

# Find the repo's src/ by walking up from this file, so no package install is needed.
_here = Path(__file__).resolve()
_src = next(
    (p / "src" for p in _here.parents if (p / "src" / "ocr_pipeline").is_dir()), None
)
if _src is None:
    sys.exit(f"Cannot find src/ocr_pipeline above {_here}")
sys.path.insert(0, str(_src))
from ocr_pipeline.ocr_controllers import OCROrchestrator

DEFAULT_DATA_DIR = Path("/home/pete/Documents/ocr_files/ocr_pipe_test_1/")
FIELDS = {"filename", "is_ocr_d", "chandra_attempted", "time_confirmed", "method"}
WRITE_BITS = stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH


class _Report:
    def __init__(self) -> None:
        self.results: list[bool] = []

    def check(self, ok: bool, label: str, detail: str = "") -> bool:
        self.results.append(ok)
        print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f": {detail}" if detail else ""))
        return ok


def _snapshot(path: Path) -> tuple[int, int, str]:
    st = path.stat()
    return st.st_mtime_ns, st.st_ino, hashlib.sha256(path.read_bytes()).hexdigest()


def _check_tracker(report: _Report, data_dir: Path) -> None:
    tracker = data_dir / "ocr_tracker.json"
    to_ocr = data_dir / "to_ocr"
    if not report.check(tracker.is_file(), "tracker file exists", str(tracker)):
        return
    try:
        records = json.loads(tracker.read_text())
    except json.JSONDecodeError as exc:
        report.check(False, "tracker is valid JSON", str(exc))
        return
    report.check(isinstance(records, list), "tracker is a JSON list")
    if not isinstance(records, list):
        return

    # Computed independently of the pipeline's own helpers.
    expected = sorted(
        p.name for p in to_ocr.iterdir() if p.is_file() and not p.name.startswith(".")
    )
    names = [r.get("filename") for r in records if isinstance(r, dict)]
    report.check(
        names == expected,
        "one record per regular non-hidden file in to_ocr/, sorted by filename",
        f"{len(names)} records, {len(expected)} files",
    )
    bad = [
        r
        for r in records
        if not isinstance(r, dict)
        or set(r) != FIELDS
        or r["is_ocr_d"] != "No"
        or r["chandra_attempted"] is not False
        or r["time_confirmed"] is not None
        or r["method"] is not None
    ]
    report.check(
        not bad,
        "every record has exactly the 5 fields with initial values "
        "(No / false / null / null)",
        f"first bad record: {bad[0]}" if bad else "",
    )
    skipped = sorted(p.name for p in to_ocr.iterdir() if p.name not in expected)
    if skipped:
        print(f"        (skipped hidden files / subdirectories: {', '.join(skipped)})")

    # Hidden files and subdirectories are skipped everywhere, including the lock; the
    # read-only directory already stops anything being added, removed or renamed.
    locked = [to_ocr, *(to_ocr / n for n in expected)]
    writable = [p.name for p in locked if p.stat().st_mode & WRITE_BITS]
    report.check(
        not writable,
        "to_ocr/ and its tracked files are read-only",
        f"still writable: {', '.join(writable)}" if writable else "",
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("data_dir", nargs="?", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--wait", type=float, default=60, help="seconds between runs")
    args = parser.parse_args(argv)
    data_dir: Path = args.data_dir
    tracker = data_dir / "ocr_tracker.json"
    report = _Report()

    print(f"Data dir: {data_dir}")
    print("\nPre-checks:")
    if not report.check((data_dir / "to_ocr").is_dir(), "to_ocr/ exists"):
        return _finish(report, data_dir)
    if not report.check(
        not tracker.exists(),
        "no ocr_tracker.json yet (needed for a creation test)",
        "remove it first" if tracker.exists() else "",
    ):
        return _finish(report, data_dir)

    orch = OCROrchestrator(data_dir, "chandra")

    print("\nRun 1: set_up_ocr_tracker() should create the tracker")
    try:
        orch.set_up_ocr_tracker()
        report.check(True, "set_up_ocr_tracker() returned without error")
    except Exception as exc:  # noqa: BLE001 - report any failure as a UAT fail
        report.check(False, "set_up_ocr_tracker() returned without error", repr(exc))
        return _finish(report, data_dir)
    _check_tracker(report, data_dir)
    if not tracker.is_file():
        return _finish(report, data_dir)
    before = _snapshot(tracker)

    print(f"\nWaiting {args.wait:.0f} s before run 2...", flush=True)
    time.sleep(args.wait)

    print("\nRun 2: set_up_ocr_tracker() should keep the existing tracker")
    try:
        orch.set_up_ocr_tracker()
        report.check(True, "set_up_ocr_tracker() returned without error")
    except Exception as exc:  # noqa: BLE001 - report any failure as a UAT fail
        report.check(False, "set_up_ocr_tracker() returned without error", repr(exc))
        return _finish(report, data_dir)
    if report.check(tracker.is_file(), "tracker file still exists"):
        after = _snapshot(tracker)
        report.check(after[0] == before[0], "modification time unchanged")
        report.check(after[1] == before[1], "same file (inode unchanged)")
        report.check(after[2] == before[2], "content unchanged (sha256)")

    return _finish(report, data_dir)


def _finish(report: _Report, data_dir: Path) -> int:
    ok = bool(report.results) and all(report.results)
    print(
        f"\nRESULT: {'SUCCESS' if ok else 'FAIL'} "
        f"({sum(report.results)}/{len(report.results)} checks passed)"
    )
    print(f"Inspect: {data_dir / 'ocr_tracker.json'}")
    print(f"Undo the read-only lock if needed: chmod -R u+w {data_dir / 'to_ocr'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
