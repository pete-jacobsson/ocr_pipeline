1. Implement model start up (OCROrchestrator().turn_on_vllms()) — **done**, checked on host with `check_vllm_start_stop.py`
2. Implement model wind-down (OCROrchestrator().turn_off_vllms()) — **done**, same check
3. Implement set_up_ocr_tracker (OCROrchestrator().set_up_ocr_tracker())
4. Implement OCRPipeline().run_pipeline_dev()
5. Implement the remaining methods, first with `run_pipeline_dev` (no OCR) to prove the
   orchestration, then hook up the real OCR. 5a–5d run with `dev=True`; only 5e switches
   to the real pipelines.

   **5a. Tracker logic (OCRManager)** (container, automated tests)
   - `select_file_to_ocr`, `check_update_ocr_tracker`, using `_read_tracker` /
     `_write_tracker` under `_TRACKER_LOCK`.
   - Tests as listed in their docstrings.

   **5b. Crash recovery (OCROrchestrator.crash_cleanup)** (container, automated tests)
   - Tests as listed in its docstring.

   **5c. One cycle (OCROrchestrator.run_ocr, dev=True)** (container, manual check)
   - Use a scratch data_dir with a few dummy PNG/JPEG files.
   - Run `set_up_ocr_tracker`, then call `run_ocr` once per file.
   - Check: each call takes the next file, creates `done_ocr/<stem>/` (Chandra mode) or
     `<stem>.md` (olmOCR mode), and the tracker shows `"Yes"`, `time_confirmed` and
     `method`.
   - Check: once nothing is left, `run_ocr` returns without doing anything.
   - Check the failure path: make `run_pipeline_dev` raise once (e.g. temporarily). The
     error is logged, the file goes to `"No"`, and the next call carries on.

   **5d. Parallel run (OCROrchestrator.parallel_run_ocr, dev=True)** (host, manual check)
   - Run on the host, because `parallel_run_ocr` starts and stops the real vLLM, even
     though `run_pipeline_dev` doesn't use it.
   - Check:
     - the run order: tracker setup → crash cleanup → vLLM on → n_runners threads → vLLM off;
     - every file ends `"Yes"`;
     - the tracker stays valid JSON throughout;
     - no file is picked twice.
   - `max_time`: set it low (e.g. 5 s, with a sleep added to `run_pipeline_dev`).
     Confirm that running files finish, no new ones start, and the vLLM is turned off.
   - Ctrl+C mid-run: the vLLM is turned off.
   - Crash recovery: kill the process (`kill -9`) mid-run, then run again. Stale
     `"In Progress"` files are reset or confirmed, and `.staging_*` folders are removed.
   - Duplicate names: a scratch `to_ocr/` with `scan.png` and `scan.jpg` stops with
     `ValueError` before the vLLM starts.
   - olmOCR pass: `run_pipeline_dev` always succeeds, so the Chandra pass leaves nothing
     for olmOCR. To test that pass, edit a scratch tracker so some files are `"No"` with
     `chandra_attempted = true`, then run in olmOCR mode.

   **5e. Real OCR (run_chandra_pipeline, run_olmocr_pipeline)** (host, manual check)
   - Switch `dev` to `False` for these runs. Make it the default once 5e passes.
   - Run each pipeline on 2–3 real images. Confirm:
     - outputs land in `done_ocr/<stem>/` and `done_ocr/<stem>.md`;
     - Chandra writes exactly one `.md` per image (the gap 13 assumption);
     - no `.staging_*` folders are left behind.
   - Timeout: run one known-stuck file with a low `chandra_time`. Confirm `TimeoutError`
     is raised, the file goes to `"No"` with `chandra_attempted = true`, and no `chandra`
     processes are left (`pgrep -f chandra`).

   **5f. End-to-end on a small real batch** (host)
   - Chandra pass, then olmOCR pass, on about 20 images including a few known-stuck ones.
   - Every file should end `"Yes"`, with `method` showing which model handled it.

   **Open question (decide before 5d):** should `dev=True` skip the vLLM start/stop?
   That would let 5d run in the container in seconds instead of waiting minutes for a
   model start on the host. The downside is that the vLLM on/off part of the
   orchestration is only covered on the host (in 5e/5f).

> **Note (dev flag):** `OCROrchestrator.__init__` has `dev: bool = True`, so `run_ocr` uses
> `OCRPipeline.run_pipeline_dev` (no real OCR) through steps 1–4 and 5a–5d. At step 5e,
> when everything needs to be up and running, switch the default to `dev=False` so the real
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
