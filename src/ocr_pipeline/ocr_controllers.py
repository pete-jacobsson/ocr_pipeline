"""This file contains the controllers for the OCR pipeline.

The controllers are responsible for:
- Turning the vLLM for the current pass (Chandra or olmOCR) on and off
- Sending files to Chandra
- Sending files to OLMOCR
- Tracking the status of the files in ocr_tracker.json
"""

import os
import shutil
import signal
import subprocess
from pathlib import Path
from typing import Literal


class OCROrchestrator:
    """
    This class is responsible for turning on/off the vLLMs for Chandra and OLMOCR, setting up the ocr_tracker.json and running OCRManagers in parallel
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

        Model start is acknowledged in the terminal when the model is ready to accept files.

        Privileges: the runner runs as the normal user (not under sudo). Only the systemctl
        call is made with sudo, so the read-only lock on to_ocr stays effective.

        **TEST CRITERIA:** None (manual check)
        """

    def turn_off_vllms(self) -> None:
        """
        This method is responsible for turning off the vLLM for the current pass
        (Chandra or olmOCR, selected by self.mode).
        *INPUT:*
        - self.mode = "chandra" or "olmocr"

        Model shutdown is acknowledged in the terminal when the model has shut down.

        Privileges: the runner runs as the normal user (not under sudo). Only the systemctl
        call is made with sudo, so the read-only lock on to_ocr stays effective.

        **TEST CRITERIA:** None (manual check)
        """

    def set_up_ocr_tracker(self) -> None:
        """
        This method is responsible for setting up the ocr_tracker.json.

        First it checks if the ocr_tracker.json exists in the target data directory.

        If it does exist, it checks if the file is empty.

        If it is not empty, it passes.

        If it is empty, it deletes the empty file and proceeds

        Hidden files in to_ocr (names starting with ".") are skipped everywhere: they are
        not tracked and not included in the duplicate-name check.

        First run (tracker does not exist or was empty): before creating the tracker it
        runs two private helpers. Usage rule: files are added to to_ocr only once, before
        the first run.
        1. Duplicate-name check (e.g. _find_duplicate_names): finds files in to_ocr whose
           names clash once the extension is removed (e.g. scan.pdf and scan.png). If any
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
        "first eligible file" in OCRManager.select_file_to_ocr).


        **TEST CRITERIA:**
        - Run test against mock OCR tracker present and confirm that the method passes
        - Run test against mock empty OCR tracker and confirm that the method creates a new ocr_tracker.json with the correct fields
        - Run test against no OCR tracker present and confirm that the method creates a new ocr_tracker.json with the correct fields
        - Run test against mock to_ocr containing scan.pdf and scan.png and confirm that ValueError is raised and no ocr_tracker.json is created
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

        After each manager flag (a run_ocr call returning), the method checks if there are any remaining files to be OCR'd.
        If there are no remaining files, the method turns off the vLLM and returns.
        If there are remaining files, the method continues to run the OCRManagers in parallel.

        If hit the max_time, the method allows current batch to finish, but stops the process of starting up new OCRManagers.
        Order of each run (README):
        1. set_up_ocr_tracker (a duplicate-name ValueError stops the run before any
           model start)
        2. crash_cleanup
        3. turn_on_vllms (for self.mode)
        4. run_ocr in parallel (self.n_runners at a time) until no eligible files remain
           or self.max_time is reached
        5. turn_off_vllms

        Steps 4-5 are wrapped in try/finally: turn_off_vllms always runs once the vLLM
        has been turned on, including after a crash or Ctrl+C, so the GPU is never left
        occupied.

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

        It then updates the ocr_tracker.json with the results.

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

        Runs the chandra CLI on to_ocr/<file_to_ocr>. Output is written to a staging
        directory (done_ocr/.staging_<stem>) and renamed to done_ocr/<stem> only on
        success. The rename is atomic, so done-detection and crash_cleanup never see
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
        - RuntimeError if the CLI exits with a non-zero code
        """
        src = self.data_dir / "to_ocr" / file_to_ocr
        stem = Path(file_to_ocr).stem
        stage = self.data_dir / "done_ocr" / f".staging_{stem}"
        final = self.data_dir / "done_ocr" / stem
        try:
            _run_with_timeout(
                ["chandra", str(src), str(stage), "--method", "vllm"], timeout
            )
            stage.rename(final)
        finally:
            shutil.rmtree(stage, ignore_errors=True)

    def run_olmocr_pipeline(self, file_to_ocr: str, timeout: float | None = 600) -> None:
        """
        This method is responsible for running the olmOCR pipeline.

        olmOCR is the fallback model for files Chandra could not handle, so it gets its
        own per-file safety timeout. The default (600 s = 10 minutes) lives here, not in
        the higher-level controllers.

        Same staging, process-group and timeout rules as run_chandra_pipeline. The
        output is done_ocr/<stem>.md.

        *INPUT:*
        - file_to_ocr = filename of the file in to_ocr
        - timeout = per-file limit in seconds (default 600); None means no limit

        *RAISES:*
        - TimeoutError if the run exceeds timeout
        - RuntimeError if the CLI exits with a non-zero code
        """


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
