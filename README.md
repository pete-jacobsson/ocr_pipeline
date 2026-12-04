# ocr-pipeline

This project covers the OCR process with Chandra and OLMOCR

The principle is that we send all jobs to Chandra and if they take to long, the Ppipeline stops and sends them to OLMOCR for faster resolution.

The project assumes that Chandra and OLM are available as vLLM.

The project relies on the following two classes:
* OCROrchestrator: turns on/off vLLMs and run OCRManagers in parallel
* OCRManager: responsible for tracking which files have been processed and sending them to the OCRPipe
* OCRPipe: responsible for sending files to Chandra, allowing for x s. to complete, if not complete on time switch to OLM, when done send flag to OCROrchestrator that confirms the job has been done and informs of the method.

The assumed data directory structure is:
Data
|
|---to_ocr/
|
|---done_ocr/
|
|---ocr_tracker.json

ocr_tracker.json is set up by the OCROrchestrator and contains the following information
* filename: inherited from the original file naming
* is_ocr_d: "No", "In Progress", "Yes"
* time confirmed: yyyymmdd_hhmmss (applied to "Done" only)
* method: "chandra" or "olmocr"