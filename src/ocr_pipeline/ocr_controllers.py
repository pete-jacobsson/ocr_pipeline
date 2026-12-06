"""This file contains the controllers for the OCR pipeline.

The controllers are responsible for:
- Turning the vLLM for the current pass (Chandra or olmOCR) on and off
- Sending files to Chandra
- Sending files to OLMOCR
- Tracking the status of the files in ocr_tracker.json
"""

import json
import os
import shutil
import signal
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Literal

# One process, several manager threads: every read-modify-write of ocr_tracker.json
# must hold this lock.
_TRACKER_LOCK = threading.Lock()

# Per-mode vLLM service config: (systemd unit, local port, served model name).
# vLLM runs on the same machine as this code, so all calls go to 127.0.0.1.
_VLLM_CONFIG: dict[str, tuple[str, int, str]] = {
    "chandra": ("chandra-vllm.service", 8001, "chandra"),
    "olmocr": ("olmocr-vllm.service", 8000, "olmocr"),
}

_OLMOCR_BIN = "/opt/olmocr/bin/olmocr"

_TrackerRecord = dict[str, str | bool | None]


class OCROrchestrator:
    """
    This class is responsible for turning on/off the vLLM for the current pass (Chandra or OLMOCR), setting up the ocr_tracker.json and running OCRManagers in parallel
    """

    def __init__(
        self,
        data_dir: Path,
        mode: Literal["chandra", "olmocr"],
        n_runners: int = 4,
        chandra_time: int = 300,
        max_time: int = 7200,
        dev: bool = True,
    ) -> None:
        """
        Store the run configuration.

        *INPUT:*
        - data_dir = directory containing to_ocr/, done_ocr/ and ocr_tracker.json
        - mode = "chandra" or "olmocr" (the pass to run; selects the vLLM to control)
        - n_runners = number of OCRManagers run in parallel
        - chandra_time = per-file limit (seconds) in the Chandra pass
        - max_time = per-pass limit (seconds)
        - dev = True: run_ocr uses OCRPipeline.run_pipeline_dev (no real OCR);
          False: the real Chandra/olmOCR pipelines. Default stays True until
          dev_plan step 5.
        """
        self.data_dir = data_dir
        self.mode = mode
        self.n_runners = n_runners
        self.chandra_time = chandra_time
        self.max_time = max_time
        self.dev = dev

    def turn_on_vllms(self) -> None:
        """
        This method is responsible for turning on the vLLM for the current pass
        (Chandra or olmOCR, selected by self.mode).
        *INPUT:*
        - self.mode = "chandra" or "olmocr"

        Steps (service, port and model name come from _VLLM_CONFIG):
        1. Stop the other mode's service first (both share GPU 0) and wait until it is
           inactive (_wait_until_inactive), so its GPU memory is free before the new
           model loads. Stopping an already-stopped service is harmless.
        2. Start this mode's service: _systemctl("start", service).
        3. Wait until ready (_wait_until_ready): poll http://127.0.0.1:<port>/v1/models
           every 10 s until the served model name appears, for up to 3600 s (covers a
           first start that downloads weights). Each poll also checks
           systemctl is-active, so a crashed service fails fast.

        Model start is acknowledged in the terminal when the model is ready to accept files.

        sudo is called non-interactively (sudo -n), so a missing permission fails at
        once instead of hanging on a password prompt. This needs a passwordless sudoers
        rule for exactly systemctl start/stop of the two services (see README).

        *RAISES:*
        - RuntimeError if sudo/systemctl fails, the service stops while starting, or the
          model is not ready within the timeout

        Privileges: the runner runs as the normal user (not under sudo). Only the systemctl
        call is made with sudo, so the read-only lock on to_ocr stays effective.

        **TEST CRITERIA:** None (manual check)
        """
        service, port, model = _VLLM_CONFIG[self.mode]
        other = "olmocr" if self.mode == "chandra" else "chandra"
        other_service = _VLLM_CONFIG[other][0]

        print(f"Stopping {other_service} first (shares GPU 0)...", flush=True)
        _systemctl("stop", other_service)
        _wait_until_inactive(other_service)

        print(f"Starting {service}...", flush=True)
        _systemctl("start", service)
        print(
            f"Waiting for model '{model}' on 127.0.0.1:{port} (up to 3600 s)...",
            flush=True,
        )
        _wait_until_ready(service, port, model)
        print(f"{service} is ready: model '{model}' on 127.0.0.1:{port}.", flush=True)

    def turn_off_vllms(self) -> None:
        """
        This method is responsible for turning off the vLLM for the current pass
        (Chandra or olmOCR, selected by self.mode).
        *INPUT:*
        - self.mode = "chandra" or "olmocr"

        Steps: _systemctl("stop", service), then wait until systemctl is-active reports
        the service as inactive (_wait_until_inactive).

        Model shutdown is acknowledged in the terminal when the model has shut down.

        sudo is called non-interactively (sudo -n); see turn_on_vllms.

        *RAISES:*
        - RuntimeError if sudo/systemctl fails or the service does not stop in time

        Privileges: the runner runs as the normal user (not under sudo). Only the systemctl
        call is made with sudo, so the read-only lock on to_ocr stays effective.

        **TEST CRITERIA:** None (manual check)
        """
        service = _VLLM_CONFIG[self.mode][0]
        print(f"Stopping {service}...", flush=True)
        _systemctl("stop", service)
        _wait_until_inactive(service)
        print(f"{service} has shut down.", flush=True)

    def set_up_ocr_tracker(self) -> None:
        """
        This method is responsible for setting up the ocr_tracker.json.

        First it checks if the ocr_tracker.json exists in the target data directory.

        If it does exist, it checks if the file is empty.

        If it is not empty, it passes.

        If it is empty, it deletes the empty file and proceeds

        Only regular, non-hidden files in to_ocr are used. Hidden files (names starting
        with ".") and subdirectories are skipped everywhere: they are not tracked and not
        included in the duplicate-name check. Inputs are PNG/JPEG images.

        First run (tracker does not exist or was empty): before creating the tracker it
        runs two private helpers. Usage rule: files are added to to_ocr only once, before
        the first run.
        1. Duplicate-name check (e.g. _find_duplicate_names): finds files in to_ocr whose
           names clash once the extension is removed (e.g. scan.png and scan.jpg). If any
           are found, it stops before creating the tracker and raises ValueError listing
           them, so the user can rename the source files.
        2. Lock input (e.g. _lock_to_ocr): if there are no clashes, it makes the to_ocr
           directory and its files read-only, to prevent later additions or edits.
        Neither check runs when a non-empty tracker already exists.

        It then creates a new ocr_tracker.json with one record
        per file in the to_ocr directory, with the following fields (see README):
        * filename = name of the file in to_ocr
        * is_ocr_d = "No" ("No" | "In Progress" | "Yes")
        * chandra_attempted = false (false | true)
        * time_confirmed = null (null until OCR is confirmed, then yyyymmdd_hhmmss)
        * method = null (null | "chandra" | "olmocr")

        The file is a JSON list of records, sorted by filename (this order defines
        "first eligible file" in OCRManager.select_file_to_ocr). It is written with
        _write_tracker (temp file + os.replace), so a crash never leaves a half-written
        tracker.


        **TEST CRITERIA:**
        - Run test against mock OCR tracker present and confirm that the method passes
        - Run test against mock empty OCR tracker and confirm that the method creates a new ocr_tracker.json with the correct fields
        - Run test against no OCR tracker present and confirm that the method creates a new ocr_tracker.json with the correct fields
        - Run test against mock to_ocr containing scan.png and scan.jpg and confirm that ValueError is raised and no ocr_tracker.json is created
        - Run test on first run and confirm that to_ocr and its files are read-only afterwards
        - Run test against mock to_ocr containing a hidden file (e.g. .DS_Store) and confirm that it is not in ocr_tracker.json

        **INPUT:**
        - self.data_dir

        **OUTPUT:**
        - ocr_tracker.json with the correct fields and populated with the filenames of the files in the to_ocr directory

        **RAISES:**
        - ValueError (first run only) if to_ocr contains files whose names clash once
          the extension is removed; the message lists them

        """
        tracker = self.data_dir / "ocr_tracker.json"
        if tracker.exists():
            if tracker.read_text().strip():
                return
            tracker.unlink()

        filenames = self._list_input_files()
        duplicates = self._find_duplicate_names(filenames)
        if duplicates:
            raise ValueError(
                "to_ocr contains files whose names clash once the extension is "
                f"removed; rename them and run again: {', '.join(duplicates)}"
            )
        self._lock_to_ocr(filenames)

        records: list[_TrackerRecord] = [
            {
                "filename": name,
                "is_ocr_d": "No",
                "chandra_attempted": False,
                "time_confirmed": None,
                "method": None,
            }
            for name in filenames
        ]
        with _TRACKER_LOCK:
            _write_tracker(tracker, records)

    def _list_input_files(self) -> list[str]:
        """Sorted names of the regular, non-hidden files in to_ocr."""
        to_ocr = self.data_dir / "to_ocr"
        return sorted(
            p.name for p in to_ocr.iterdir() if p.is_file() and not p.name.startswith(".")
        )

    def _find_duplicate_names(self, filenames: list[str]) -> list[str]:
        """Sorted filenames whose stem (name without extension) is shared with another."""
        by_stem: dict[str, list[str]] = {}
        for name in filenames:
            by_stem.setdefault(Path(name).stem, []).append(name)
        return sorted(n for names in by_stem.values() if len(names) > 1 for n in names)

    def _lock_to_ocr(self, filenames: list[str]) -> None:
        """Remove write permission from the given to_ocr files and the directory."""
        to_ocr = self.data_dir / "to_ocr"
        for name in filenames:
            path = to_ocr / name
            path.chmod(path.stat().st_mode & ~0o222)
        to_ocr.chmod(to_ocr.stat().st_mode & ~0o222)


    def run_ocr(self) -> None:
        """
        This method is responsible for running one OCRManager cycle on one file.

        **INPUT:**
        - self.data_dir
        - self.mode = "chandra" or "olmocr"
        - self.dev = True -> run_pipeline_dev, False -> real pipelines
        - self.chandra_time = 300 (300 seconds = 5 minutes) ## time at which the Chandra run is interrupted and we skip over to the next file.

        Workflow (run_ocr drives one manager cycle; see README):
        1. manager = OCRManager(self.data_dir, self.mode)
        2. file_to_ocr = manager.select_file_to_ocr()
           (marks it "In Progress"; in Chandra mode also sets chandra_attempted = true).
           If it returns None (no eligible file left), return immediately.
        3. pipeline = OCRPipeline(self.data_dir, self.mode), then:
           - self.dev is True: pipeline.run_pipeline_dev(file_to_ocr)
           - Chandra: pipeline.run_chandra_pipeline(file_to_ocr, timeout=self.chandra_time)
           - olmOCR: pipeline.run_olmocr_pipeline(file_to_ocr)
             (uses the pipeline's own default timeout of 600 s; not set here)
        4. manager.check_update_ocr_tracker(file_to_ocr) sets is_ocr_d to "Yes" or "No"
           by checking done_ocr.

        Failures: if the pipeline raises any Exception (e.g. TimeoutError on timeout,
        RuntimeError on a non-zero CLI exit), the error is caught and logged with the
        filename (logging module), and step 4 still runs. Staging guarantees that there is
        no output in done_ocr, so the file is set to "No". chandra_attempted stays true,
        so the olmOCR pass picks the file up. One bad file does not stop the batch.
        KeyboardInterrupt (Ctrl+C) is not caught and stops the run.

        Timeout contract: the orchestrator owns the Chandra limit (self.chandra_time) and
        passes it down. The pipeline enforces it. The manager reacts to the result.

        The "flag" that parallel_run_ocr waits for is this method returning.

        **TEST CRITERIA:** None (manual check and confirm that the method passes)
        """

    def parallel_run_ocr(self) -> None:
        """
        This method is responsible for running the OCRManagers in parallel.

        **INPUT:**
        - self.data_dir
        - self.n_runners = 4
        - self.chandra_time = 300 (300 seconds = 5 minutes) ## time at which the Chandra run is interrupted and we skip over to the next file.
        - self.max_time = 7200 (7200 seconds = 2 hours) ## time at which the orchestrator stops the parallel runs and turns off vLLM
        - self.mode = "chandra" or "olmocr" (selects the vLLM and which files are eligible)

        Concurrency: managers run as threads (concurrent.futures.ThreadPoolExecutor with
        max_workers = self.n_runners). Each manager mostly waits on an external CLI, so
        threads are enough, and they share the in-process _TRACKER_LOCK.

        After each manager flag (a run_ocr call returning), the method checks if there are any remaining files to be OCR'd.
        If there are no remaining files, no new run_ocr calls are submitted; once the
        running ones return, the method turns off the vLLM and returns.
        If there are remaining files, the method continues to run the OCRManagers in parallel.

        If hit the max_time, the method allows current batch to finish, but stops the process of starting up new OCRManagers.
        The overrun is bounded by one per-file timeout (300 s Chandra, 600 s olmOCR).
        Order of each run (README):
        1. set_up_ocr_tracker (a duplicate-name ValueError stops the run before any
           model start)
        2. crash_cleanup
        3. turn_on_vllms (for self.mode)
        4. run_ocr in parallel (self.n_runners at a time) until no eligible files remain
           or self.max_time is reached
        5. turn_off_vllms

        Steps 3-5 are wrapped in try/finally: turn_off_vllms always runs once the start
        has been attempted, including after a failed or half-finished start, a crash or
        Ctrl+C, so the GPU is never left occupied.

        **TEST CRITERIA:** None (manual check and confirm that the method passes)
        """

    def crash_cleanup(self) -> None:
        """
        This method is responsible for cleaning up the OCR pipeline in the event of a crash.
        It compares the tracker to the done_ocr directory and updates the tracker with the results.

        For every record:
        - If done_ocr contains its output, named after the file without its extension
          (done_ocr/<stem>/ -> chandra, done_ocr/<stem>.md -> olmocr), set
          is_ocr_d = "Yes", method accordingly, and time_confirmed = now if it was null.
        - Otherwise, if is_ocr_d is "In Progress", reset it to "No".
        - chandra_attempted is not changed.
        - Leftover staging directories (done_ocr/.staging_*) from an interrupted pipeline
          run are deleted.

        The tracker is read and written under _TRACKER_LOCK, using _read_tracker and
        _write_tracker.

        **TEST CRITERIA:**
        - Mock tracker with an "In Progress" record and no output: confirm it is reset to "No"
        - Mock tracker with an "In Progress" record and output present: confirm it is set to "Yes"
        """


class OCRManager:
    """
    This class is responsible for tracking the status of the files in ocr_tracker.json.

    Its tasks include:
    * Selecting the next eligible file and marking it "In Progress"
      (and chandra_attempted = true in Chandra mode)
    * Confirming, by checking done_ocr, whether a file has been processed by Chandra or OLMOCR
    * Updating the ocr_tracker.json with the results

    OCROrchestrator.run_ocr drives one manager cycle (select, send to OCRPipeline, check).
    Turning the vLLM on/off and setting up the tracker are OCROrchestrator jobs.

    """

    def __init__(self, data_dir: Path, mode: Literal["chandra", "olmocr"]) -> None:
        """
        Store the run configuration.

        *INPUT:*
        - data_dir = directory containing to_ocr/, done_ocr/ and ocr_tracker.json
        - mode = "chandra" or "olmocr" (decides which files are eligible)
        """
        self.data_dir = data_dir
        self.mode = mode

    def select_file_to_ocr(self) -> str | None:
        """
        This method is responsible for selecting a file from the to_ocr directory to be OCR'd.

        It looks at the ocr_tracker.json and selects the first eligible file:
        - Chandra mode: is_ocr_d = "No" and chandra_attempted = false
        - olmOCR mode: is_ocr_d = "No" and chandra_attempted = true

        It then changes is_ocr_d in the ocr_tracker.json to "In Progress"
        (and, in Chandra mode, sets chandra_attempted = true).

        It then returns the filename.

        If no eligible file is left, it returns None and does not change the tracker.

        The whole read-select-mark-write happens under _TRACKER_LOCK (using _read_tracker
        and _write_tracker), so two managers never select the same file.

        **TEST CRITERIA:**
        - Run test against mock OCR tracker present and confirm that the method selects the first file with a status of "No"
        - Run test against mock OCR tracker with no eligible file and confirm that the method returns None
        """
        raise NotImplementedError

    def check_update_ocr_tracker(self, file_to_ocr: str) -> None:
        """
        This method is responsible for checking if the file has been OCR'd and updating the ocr_tracker.json accordingly.

        It checks whether the corresponding output is present in the done_ocr, named after the file without its extension (either as <stem>.md for OLMOCR outputs, or as a <stem>/ directory for Chandra outputs)
        If yes, flips the flag to "Yes", sets time_confirmed = now (yyyymmdd_hhmmss) and
        method from the output type (<stem>/ -> "chandra", <stem>.md -> "olmocr").
        If no, flips the flag to "No" and leaves time_confirmed and method as null.
        chandra_attempted is not changed.

        It then updates the ocr_tracker.json with the results. The read-modify-write
        happens under _TRACKER_LOCK, using _read_tracker and _write_tracker.

        **TEST CRITERIA:**
        - Run test against mock OCR tracker present and confirm that the method updates the ocr_tracker.json accordingly
        """


class OCRPipeline:
    """
    This class is responsible for running the OCRPipeline.
    """

    def __init__(self, data_dir: Path, mode: Literal["chandra", "olmocr"]) -> None:
        """
        Store the run configuration.

        *INPUT:*
        - data_dir = directory containing to_ocr/ and done_ocr/
        - mode = "chandra" or "olmocr" (used by run_pipeline_dev to choose the output
          shape; the real pipelines are the mode-specific methods run_chandra_pipeline
          and run_olmocr_pipeline)
        """
        self.data_dir = data_dir
        self.mode = mode

    def run_pipeline_dev(self, file_to_ocr: str) -> None:
        """
        This method is responsible for running the OCRPipeline.
        It takes on a file and creates a placeholder output in done_ocr that satisfies
        done-detection (named after the file without its extension):
        - Chandra mode: copies the file into done_ocr/<stem>/
        - olmOCR mode: writes a placeholder done_ocr/<stem>.md
        The output is written to done_ocr/.staging_<stem> first and renamed on success,
        the same as the real pipelines. Returning normally is the flag that the file is
        done; the caller then checks done_ocr.

        The method does not actually run OCRs: the goal is to ensure that the remainder of the pipeline runs before implementing

        *INPUT:* 
        - file_to_ocr = filename of the file to be OCR'd
        """

    def run_chandra_pipeline(self, file_to_ocr: str, timeout: float | None) -> None:
        """
        This method is responsible for running the Chandra pipeline.

        Runs the local chandra CLI (the /usr/local/bin/chandra wrapper points it at the
        local vLLM) on to_ocr/<file_to_ocr>, a PNG/JPEG image. Output is written to a staging
        directory (done_ocr/.staging_<stem>) and renamed to done_ocr/<stem> only on
        success. Chandra may nest its output (e.g. .staging_<stem>/<stem>/), so the
        folder that is renamed is the one holding the single .md file chandra produced,
        found anywhere inside the staging directory (rglob). This keeps the result at
        done_ocr/<stem>/ with no extra nesting level. The rename is atomic, so done-detection and crash_cleanup never see
        partial output. The staging directory is removed after a timeout or failure.

        The CLI runs in its own process group (new session). On timeout the whole group
        is killed (SIGTERM, then SIGKILL after a grace period), because chandra may start
        child processes that would otherwise keep running.

        *INPUT:*
        - file_to_ocr = filename of the file in to_ocr
        - timeout = per-file limit in seconds (passed down from OCROrchestrator.chandra_time);
          None means no limit

        *RAISES:*
        - TimeoutError if the run exceeds timeout
        - RuntimeError if the CLI exits with a non-zero code, or does not produce
          exactly one .md file
        """
        src = self.data_dir / "to_ocr" / file_to_ocr
        stem = Path(file_to_ocr).stem
        stage = self.data_dir / "done_ocr" / f".staging_{stem}"
        final = self.data_dir / "done_ocr" / stem
        try:
            _run_with_timeout(
                ["chandra", str(src), str(stage), "--method", "vllm"], timeout
            )
            outputs = list(stage.rglob("*.md"))
            if len(outputs) != 1:
                raise RuntimeError(
                    f"chandra produced {len(outputs)} .md files for {file_to_ocr}"
                )
            outputs[0].parent.rename(final)
        finally:
            shutil.rmtree(stage, ignore_errors=True)

    def run_olmocr_pipeline(self, file_to_ocr: str, timeout: float | None = 600) -> None:
        """
        This method is responsible for running the olmOCR pipeline.

        olmOCR is the fallback model for files Chandra could not handle, so it gets its
        own per-file safety timeout. The default (600 s = 10 minutes) lives here, not in
        the higher-level controllers.

        Runs the local olmocr CLI (_OLMOCR_BIN) on to_ocr/<file_to_ocr>, a PNG/JPEG
        image, against the local vLLM (--server http://127.0.0.1:8000/v1, --model olmocr,
        --markdown). The olmocr workspace is the staging directory
        done_ocr/.staging_<stem>. On success the single .md file olmocr produced (found
        anywhere inside the workspace) is renamed to done_ocr/<stem>.md. The staging
        directory is then removed, as it is after a timeout or failure.

        Same process-group and timeout rules as run_chandra_pipeline.

        *INPUT:*
        - file_to_ocr = filename of the file in to_ocr
        - timeout = per-file limit in seconds (default 600); None means no limit

        *RAISES:*
        - TimeoutError if the run exceeds timeout
        - RuntimeError if the CLI exits with a non-zero code, or does not produce
          exactly one .md file
        """
        _, port, model = _VLLM_CONFIG["olmocr"]
        src = self.data_dir / "to_ocr" / file_to_ocr
        stem = Path(file_to_ocr).stem
        stage = self.data_dir / "done_ocr" / f".staging_{stem}"
        final = self.data_dir / "done_ocr" / f"{stem}.md"
        try:
            _run_with_timeout(
                [
                    _OLMOCR_BIN,
                    str(stage),
                    "--server",
                    f"http://127.0.0.1:{port}/v1",
                    "--model",
                    model,
                    "--markdown",
                    "--pdfs",
                    str(src),
                ],
                timeout,
            )
            outputs = list(stage.rglob("*.md"))
            if len(outputs) != 1:
                raise RuntimeError(
                    f"olmocr produced {len(outputs)} .md files for {file_to_ocr}"
                )
            outputs[0].rename(final)
        finally:
            shutil.rmtree(stage, ignore_errors=True)


def _read_tracker(path: Path) -> list[_TrackerRecord]:
    """Read ocr_tracker.json. Callers that modify it must hold _TRACKER_LOCK."""
    records: list[_TrackerRecord] = json.loads(path.read_text())
    return records


def _write_tracker(path: Path, records: list[_TrackerRecord]) -> None:
    """Write ocr_tracker.json atomically (temp file in the same dir + os.replace)."""
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(records, indent=2))
    os.replace(tmp, path)


def _systemctl(action: str, service: str) -> None:
    """Run `sudo -n systemctl <action> <service>`; raise RuntimeError on failure."""
    result = subprocess.run(
        ["sudo", "-n", "systemctl", action, service],
        capture_output=True,
        check=False,
        text=True,
    )
    if result.returncode != 0:
        raise RuntimeError(
            f"sudo systemctl {action} {service} failed: {result.stderr.strip()}"
        )


def _is_active(service: str) -> bool:
    """Return True if systemd reports the service as active (no sudo needed)."""
    result = subprocess.run(
        ["systemctl", "is-active", "--quiet", service],
        capture_output=True,
        check=False,
    )
    return result.returncode == 0


def _wait_until_ready(
    service: str, port: int, model: str, timeout: float = 3600, interval: float = 10
) -> None:
    """Poll the local /v1/models until `model` is served; raise RuntimeError on failure."""
    url = f"http://127.0.0.1:{port}/v1/models"
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _is_active(service):
            raise RuntimeError(f"{service} is not active while waiting for readiness")
        try:
            with urllib.request.urlopen(url, timeout=5) as resp:
                data = json.loads(resp.read())
            if any(m.get("id") == model for m in data.get("data", [])):
                return
        except (urllib.error.URLError, OSError, ValueError):
            pass  # not listening yet / incomplete response
        time.sleep(interval)
    raise RuntimeError(f"{service} not ready on port {port} after {timeout}s")


def _wait_until_inactive(service: str, timeout: float = 120, interval: float = 2) -> None:
    """Wait until systemd reports the service as inactive; raise RuntimeError on timeout."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _is_active(service):
            return
        time.sleep(interval)
    raise RuntimeError(f"{service} still active after {timeout}s")


def _run_with_timeout(cmd: list[str], timeout: float | None) -> None:
    """Run cmd in its own process group; kill the whole group on timeout."""
    proc = subprocess.Popen(cmd, start_new_session=True)
    try:
        rc = proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGTERM)
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait()
        raise TimeoutError(f"{cmd[0]} exceeded {timeout}s") from None
    if rc != 0:
        raise RuntimeError(f"{cmd[0]} exited with code {rc}")
