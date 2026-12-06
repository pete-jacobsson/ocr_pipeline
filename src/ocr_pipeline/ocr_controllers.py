"""This file contains the controllers for the OCR pipeline.

The controllers are responsible for:
- Sending files to Chandra
- Sending files to OLMOCR
- Tracking the status of the files
- Returning the results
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
    ) -> None:
        """
        Store the run configuration.

        *INPUT:*
        - data_dir = directory containing to_ocr/, done_ocr/ and ocr_tracker.json
        - mode = "chandra" or "olmocr" (the pass to run; selects the vLLM to control)
        - n_runners = number of OCRManagers run in parallel
        - chandra_time = per-file limit (seconds) in the Chandra pass
        - max_time = per-pass limit (seconds)
        """
        self.data_dir = data_dir
        self.mode = mode
        self.n_runners = n_runners
        self.chandra_time = chandra_time
        self.max_time = max_time

    def turn_on_vllms(self) -> None:
        """
        This method is responsible for turning on the vLLMs for Chandra and OLMOCR.
        *INPUT:*
        - self.mode = "chandra" or "olmocr"

        Model start is acknowledged in the terminal when the model is ready to accept files.

        **TEST CRITERIA:** None (manual check)
        """

    def turn_off_vllms(self) -> None:
        """
        This method is responsible for turning off the vLLMs for Chandra and OLMOCR.
        *INPUT:*
        - self.mode = "chandra" or "olmocr"

        Model shutdown is acknowledged in the terminal when the model has shut down.

        **TEST CRITERIA:** None (manual check)
        """

    def set_up_ocr_tracker(self) -> None:
        """
        This method is responsible for setting up the ocr_tracker.json.

        First it checks if the ocr_tracker.json exists in the target data directory.

        If it does exist, it checks if the file is empty.

        If it is not empty, it passes.

        If it is empty, it deleted the empty file and proceeds

        If it does not exist (or was empty), it creates a new ocr_tracker.json with one record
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

        **INPUT:**
        - self.data_dir

        **OUTPUT:**
        - ocr_tracker.json with the correct fields and populated with the filenames of the files in the to_ocr directory

        """

    def run_ocr(self) -> None:
        """
        This method is responsible for running the OCRManager

        **INPUT:**
        - self.data_dir
        - self.chandra_time = 300 (300 seconds = 5 minutes) ## time at which the Chandra run is interrupted and we skip over to the next file.

        The method starts a single OCRManager and waits for it to flag.

        Workflow:
        - file_to_ocr = OCRManager().select_file_to_ocr()
        - OCRPipeline().run_pipeline(file_to_ocr)
        - OCRManager().check_update_ocr_tracker(file_to_ocr, is_ocr_d = "Done")

        If OCRPipeline fails:
        - OCRManager().update_ocr_tracker(file_to_ocr, is_ocr_d = "No")

        Timeout contract: the orchestrator owns the Chandra limit (self.chandra_time) and
        passes it to OCRPipeline.run_chandra_pipeline(file_to_ocr, timeout=self.chandra_time).
        The pipeline enforces it. If the pipeline raises TimeoutError, the manager sets
        is_ocr_d = "No"; chandra_attempted stays true, so the olmOCR pass picks the file up.
        The olmOCR per-file timeout is the pipeline's own default and is not set here.

        **TEST CRITERIA:** None (manual check and confirm that the method passes)
        """

    def parallel_run_ocr(self) -> None:
        """
        This method is responsible for running the OCRManagers in parallel.

        **INPUT:**
        - self.data_dir
        - self.n_runners = 4
        - self.chandra_time = 300 (300 seconds = 5 minutes) ## time at which the Chandra run is interrupted and we skip over to the next file.
        - self.max_time = 7200 (7200 seconds = 2 hours) ## time at which the orchestrator stops the parallel runs and turns of vLLM

        After each manager flag, the method checks if there are any remaining files to be OCR'd.
        If there are no remaining files, the method turns off the vLLMs and returns.
        If there are remaining files, the method continues to run the OCRManagers in parallel.

        If hit the max_time, the method allows current batch to finish, but stops the process of starting up new OCRManagers.
        On the start of each run, 
        1. the method needs to run set_up_ocr_tracker
        2. the method needs to run the crash cleanup before starting the run_ocr in parallel.

        **TEST CRITERIA:** None (manual check and confirm that the method passes)
        """

    def crash_cleanup(self) -> None:
        """
        This method is responsible for cleaning up the OCR pipeline in the event of a crash.
        It compares the tracker to the done_ocr directory and updates the tracker with the results.

        For every record:
        - If done_ocr contains its output (directory -> chandra, .md -> olmocr), set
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
    This class is responsible for tracking the status of the files and sending them to the OCRPipe.

    It's task includes:
    * Turning on the vLLMs for Chandra and OLMOCR
    * Setting up and updating the ocr_tracker.json
    * Sending files to OCRPipe and changing file status in the tracker to "In Progress"
    * Confirming that the files have been processed by either Chandra or OLMOCR on receipt of flag
    * Updating the ocr_tracker.json with the results
    * turning off the vLLMs when done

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

    def select_file_to_ocr(self) -> str:
        """
        This method is responsible for selecting a file from the to_ocr directory to be OCR'd.

        It looks at the ocr_tracker.json and selects the first eligible file:
        - Chandra mode: is_ocr_d = "No" and chandra_attempted = false
        - olmOCR mode: is_ocr_d = "No" and chandra_attempted = true

        It then changes is_ocr_d in the ocr_tracker.json to "In Progress"
        (and, in Chandra mode, sets chandra_attempted = true).

        It then returns the filename.

        **TEST CRITERIA:**
        - Run test against mock OCR tracker present and confirm that the method selects the first file with a status of "No"
        """
        raise NotImplementedError

    def check_update_ocr_tracker(self, file_to_ocr: str, is_ocr_d: str) -> None:
        """
        This method is responsible for checking if the file has been OCR'd and updating the ocr_tracker.json accordingly.

        It checks whether the corresponding filename is present in the done_ocr (either as .md for OLMOCR outputs, or as a directory for Chandra outputs)
        If yes, flips the flag to "Yes"
        If no, flips the flag to "No"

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
        - mode = "chandra" or "olmocr" (model to run the file through)
        """
        self.data_dir = data_dir
        self.mode = mode

    def run_pipeline_dev(self, file_to_ocr: str) -> None:
        """
        This method is responsible for running the OCRPipeline.
        It takes on a file, copies it to the done_ocr directory and sends the flag to the OCRManager.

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
