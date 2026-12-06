"""This file contains the controllers for the OCR pipeline.

The controllers are responsible for:
- Sending files to Chandra
- Sending files to OLMOCR
- Tracking the status of the files
- Returning the results
"""


class OCROrchestrator:
    """
    This class is responsible for turning on/off the vLLMs for Chandra and OLMOCR, setting up the ocr_tracker.json and running OCRManagers in parallel
    """

    def turn_on_vllms(self) -> None:
        """
        This method is responsible for turning on the vLLMs for Chandra and OLMOCR.
        *INPUT:* 
        - model_name = "chandra" or "olmocr"

        Model start is acknowledged in the terminal when the model is ready to accept files.

        **TEST CRITERIA:** None (manual check)
        """

    def turn_off_vllms(self) -> None:
        """
        This method is responsible for turning off the vLLMs for Chandra and OLMOCR.
        *INPUT:* 
        - model_name = "chandra" or "olmocr"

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

        If it does not exist (or was empty), it creates a new ocr_tracker.json with the following fields:
        * filename
        * is_ocr_d
        * time confirmed
        * method

        Then it populates the ocr_tracker.json with the filenames of the files in the to_ocr directory.
        Then it sets all the is_ocr_d to "No"
        Then it leaves the time confirmed and method fields as NULL


        **TEST CRITERIA:**
        - Run test against mock OCR tracker present and confirm that the method passes
        - Run test against mock empty OCR tracker and confirm that the method creates a new ocr_tracker.json with the correct fields
        - Run test against no OCR tracker present and confirm that the method creates a new ocr_tracker.json with the correct fields

        **INPUT:**
        - data_dir

        **OUTPUT:**
        - ocr_tracker.json with the correct fields and populated with the filenames of the files in the to_ocr directory

        """

    def run_ocr(self) -> None:
        """
        This method is responsible for running the OCRManager

        **INPUT:**
        - data_dir
        - chandra_time = 300 (300 seconds = 5 minutes) ## time at which the orchestrator stops the chandra OCRManager and turns of vLLM

        The method starts a single OCRManager and waits for it to flag.

        Workflow:
        - file_to_ocr = OCRManager().select_file_to_ocr()
        - OCRPipeline().run_pipeline(file_to_ocr)
        - OCRManager().check_update_ocr_tracker(file_to_ocr, is_ocr_d = "Done")

        If OCRPipeline fails:
        - OCRManager().update_ocr_tracker(file_to_ocr, is_ocr_d = "No")

        **TEST CRITERIA:** None (manual check and confirm that the method passes)
        """

    def parallel_run_ocr(self) -> None:
        """
        This method is responsible for running the OCRManagers in parallel.

        **INPUT:**
        - data_dir
        - n_runners = 4
        - chandra_time = 300 (300 seconds = 5 minutes) ## time at which the orchestrator stops the chandra OCRManager and turns of vLLM
        - max_time = 7200 (7200 seconds = 2 hours) ## time at which the orchestrator stops the parallel runs and turns of vLLM

        After each manager flag, the method checks if there are any remaining files to be OCR'd.
        If there are no remaining files, the method turns off the vLLMs and returns.
        If there are remaining files, the method continues to run the OCRManagers in parallel.

        If hit the max_time, the method allows current batch to finish, but stops the process of starting up new OCRManagers.


        **TEST CRITERIA:** None (manual check and confirm that the method passes)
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

    def select_file_to_ocr(self) -> str:
        """
        This method is responsible for selecting a file from the to_ocr directory to be OCR'd.

        It looks at the ocr_tracker.json and selects the first file with a status of "No".

        It then changes the status in the ocr_tracker.json to "In Progress".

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

    def run_pipeline(self, file_to_ocr: str) -> None:
        """
        This method is responsible for running the OCRPipeline.
        """
