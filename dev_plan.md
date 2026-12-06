1. Implement model start up (OCROrchestrator().turn_on_vllms())
2. Implement model wind-down (OCROrchestrator().turn_off_vllms())
3. Implement set_up_ocr_tracker (OCROrchestrator().set_up_ocr_tracker())
4. Implement OCRPipeline().run_pipeline_dev()
5. Implement the remaining methods:
   - OCRManager: select_file_to_ocr, check_update_ocr_tracker
   - OCROrchestrator: run_ocr, parallel_run_ocr, crash_cleanup
   - OCRPipeline: run_chandra_pipeline (proposal code exists), run_olmocr_pipeline

> **Note (dev flag):** `OCROrchestrator.__init__` has `dev: bool = True`, so `run_ocr` uses
> `OCRPipeline.run_pipeline_dev` (no real OCR) through steps 1–4. At step 5, when everything
> needs to be up and running, switch the default to `dev=False` so the real
> `run_chandra_pipeline` / `run_olmocr_pipeline` are used.
