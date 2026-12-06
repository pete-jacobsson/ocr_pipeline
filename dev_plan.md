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

## Later (host checks, after step 5)

6. **Gap 12: does vLLM drop a request when its client is killed?** (see `open_gaps.md`)
   For each model (Chandra on port 8001, olmOCR on port 8000):
   1. Start the service and wait until it's ready.
   2. Watch the running-request count:
      `watch -n1 'curl -s 127.0.0.1:<port>/metrics | grep -E "^vllm:num_requests_(running|waiting)"'`
   3. Start a known-stuck file and kill its process group after 30 s:
      `setsid chandra /path/to/stuck.png /tmp/chandra_test --method vllm & PID=$!; sleep 30; kill -TERM -- -$PID`
   4. **Pass:** `num_requests_running` drops to 0 within seconds, and the service log
      (`journalctl -u <service>`) shows "Aborted request". Close gap 12, no code change.
      **Fail:** cap the maximum output length in the vLLM service config first. Only if
      that isn't enough: poll `/metrics` after each timeout, or restart the service after
      repeated timeouts.
