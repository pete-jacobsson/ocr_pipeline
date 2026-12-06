# Open gaps

Review of `dev_plan.md`, `README.md` and `src/ocr_pipeline/ocr_controllers.py`.
README is the source of truth.

## 1. Inputs missing from signatures (CLOSED)

**Gap:** the docstrings listed `data_dir`, `model_name`, `n_runners`, `chandra_time`
and `max_time` as INPUT, but no signature took them and no class had an `__init__`.
The run mode (Chandra or olmOCR) wasn't modelled.

**Resolution:**
- `OCROrchestrator.__init__(data_dir: Path, mode: Literal["chandra", "olmocr"], n_runners=4, chandra_time=300, max_time=7200)`
- `OCRManager.__init__(data_dir: Path, mode: Literal["chandra", "olmocr"])`
- `OCRPipeline.__init__(data_dir: Path, mode: Literal["chandra", "olmocr"])`
- The `__init__` bodies only store the arguments as attributes.
- `model_name` is replaced by `self.mode`.
- The INPUT sections now point to `self.*`.
- The method signatures themselves are unchanged.

**Left open:**
- The `mode` value isn't validated at runtime. Should `__init__` raise `ValueError` on a bad value?
- Should `"chandra" | "olmocr"` become a named type alias? That would add a public name, so I didn't add one.
- How do the managers share a tracker lock? See gap 10. It may need another `__init__` argument.

## 2. Tracker schema vs README (CLOSED)

**Gap:** the `set_up_ocr_tracker` docstring left out `chandra_attempted`. It said
`time confirmed` (README: `time_confirmed`) and used `NULL` instead of `null`.
`select_file_to_ocr` ignored `chandra_attempted`.

**Resolution:**
- `set_up_ocr_tracker` now lists the README fields, initial values and allowed values:
  `filename`, `is_ocr_d="No"`, `chandra_attempted=false`, `time_confirmed=null`, `method=null`.
- `select_file_to_ocr` now uses the README's eligibility rule for each mode.
- In Chandra mode, `select_file_to_ocr` also sets `chandra_attempted = true`.

**Left open:**
- The file's JSON shape isn't specified. It could be a list of records or a dict keyed
  by `filename`. The README doesn't say. **Closed:** approved as a JSON list of records,
  sorted by filename. This is now in the `set_up_ocr_tracker` docstring.
- A non-empty tracker is passed through unchanged. Files added to `to_ocr/` later are
  never added to it. Is that intended?
- `run_ocr` still uses `is_ocr_d = "Done"`, which isn't a valid value. Left for gap 5.

## 3. Crash recovery / `crash_cleanup` (CLOSED)

**Closed:** the proposed wording below was approved and added to the `crash_cleanup` docstring.

**README need:** when an existing tracker is set up, any file still marked
`"In Progress"` is reset to `"No"`.

**Current spec:**
- `parallel_run_ocr` runs `set_up_ocr_tracker`, then `crash_cleanup`.
- `crash_cleanup` "compares the tracker to the done_ocr directory and updates the tracker".

**Assessment:**
- The ordering matches the README. `set_up_ocr_tracker` passing a non-empty tracker
  through unchanged is fine, because `crash_cleanup` runs next.
- The intent goes further than the README: a file whose output landed before the
  crash becomes `"Yes"` instead of being redone. That's an improvement.
- The docstring doesn't state the README rule. These cases aren't specified:
  - `"In Progress"` with no output in `done_ocr/` → `"No"`. This is the README rule.
  - `"In Progress"` or `"No"` with output present → `"Yes"`. If so, what are
    `time_confirmed` (cleanup time?) and `method` (from the output type: directory →
    `"chandra"`, `.md` → `"olmocr"`)?
  - `"Yes"` with its output missing → reset to `"No"`, or leave it?
  - `chandra_attempted` → never touched.
- No test criteria are given.
- Also: the method name isn't private (`crash_cleanup`), and the README doesn't mention it.

**Proposed docstring wording, for your approval:**
> For every record: if done_ocr contains its output (directory → chandra, .md → olmocr),
> set is_ocr_d = "Yes", method accordingly and time_confirmed = now if it was null.
> Otherwise, if is_ocr_d is "In Progress", reset it to "No". chandra_attempted is not changed.
> TEST CRITERIA: mock tracker with In Progress / no output → "No"; In Progress / output → "Yes".

---

## 4. `chandra_time` semantics and enforcement (CLOSED)

- `chandra_time` is a per-file limit, which matches the README.
- Pattern: the orchestrator decides the limit, the pipeline enforces it, and the manager reacts to the result.
- `OCRPipeline` has two methods:
  - `run_chandra_pipeline(file_to_ocr, timeout)`: the orchestrator passes `self.chandra_time`.
  - `run_olmocr_pipeline(file_to_ocr, timeout=600)`: a safety timeout owned by the pipeline, not set by the higher-level controllers.
- Timeout contract: the pipeline raises `TimeoutError`. The manager sets
  `is_ocr_d = "No"`, and `chandra_attempted` stays `true`. Documented in `run_ocr`.
- Partial output: the pipeline writes to `done_ocr/.staging_<stem>` and renames it on
  success. Documented in `run_chandra_pipeline`.
- Process groups: the whole group is killed on timeout. Documented in
  `run_chandra_pipeline`. Implemented in `_run_with_timeout`.
- Code added: the `run_chandra_pipeline` body and the private helper `_run_with_timeout`.
- `run_olmocr_pipeline` has no body yet. It's blocked on gap 8 (where olmocr writes its `.md`).

**Follow-ups:**
- After a hard crash (e.g. SIGKILL of the runner), the `finally` block doesn't run and
  `.staging_*` folders are left behind. **Closed:** `crash_cleanup` deletes them. Added to its docstring.
- Name clash on rename: moved to gap 9.
- Chandra output nesting: moved to gap 13.
- The `run_ocr` / `parallel_run_ocr` docstrings still describe enforcement in prose.
  They don't contradict the pattern.

## 5. `run_ocr` workflow vs code (CLOSED)

- `run_ocr` follows the README's one-manager-cycle-per-file workflow and calls the
  pipeline method for its mode. A dev flag selects `run_pipeline_dev`.
- The invalid value `"Done"` and the non-existent `update_ocr_tracker` call are removed.
  "Flag" means `run_ocr` returning.
- `check_update_ocr_tracker`: on `"Yes"` it sets `time_confirmed` and sets `method` from
  the output type. On `"No"` it leaves both null.
- Decisions:
  1. `check_update_ocr_tracker(self, file_to_ocr: str) -> None`: the `is_ocr_d` argument
     is dropped.
  2. `select_file_to_ocr() -> str | None`: `None` means no eligible file is left. Test
     criterion added.
  3. `OCROrchestrator.__init__(..., dev: bool = True)`: the default stays `True` until
     dev_plan step 5. Note added to `dev_plan.md`.
  4. `run_ocr` catches `Exception` from the pipeline, logs the file and the error, and
     carries on. `KeyboardInterrupt` stops the run.
  5. `run_ocr` drives the cycle. The README `OCRManager` row is updated.
  6. Run order: set up the tracker, run crash cleanup, turn on the vLLM, run the
     managers, turn off the vLLM. Updated in the README and the docstring.
  7. `parallel_run_ocr` turns the vLLM off in `try/finally`. Also stated in the README.
- README crash-recovery paragraph aligned with `crash_cleanup`.

## 6. `OCRManager` class docstring contradicts the orchestrator (CLOSED)

The class docstring now lists only the manager's jobs: select and mark the file, check
`done_ocr/`, update the tracker. It notes that `run_ocr` drives the cycle and that
vLLM control and tracker setup belong to the orchestrator.

## 7. `run_pipeline_dev` output doesn't satisfy done-detection (CLOSED)

- `run_pipeline_dev` now writes a placeholder that done-detection recognises:
  - Chandra mode: the file is copied into `done_ocr/<stem>/`.
  - olmOCR mode: a placeholder `done_ocr/<stem>.md` is written.
- It writes through the staging folder, the same as the real pipelines.
- "Flag" means the method returning normally.
- `OCRPipeline.__init__`'s `mode` docstring now says it's only used by `run_pipeline_dev`.

## 8. Production `OCRPipeline` (CLOSED)

- The pipelines call the local command-line tools (`chandra`, `/opt/olmocr/bin/olmocr`)
  against the local vLLM at `127.0.0.1`.
- Inputs are always PNG/JPEG, and olmocr accepts them through `--pdfs`.
- olmocr output: the staging folder is used as olmocr's workspace. The single `.md` it
  produces, wherever it lands inside the workspace, is renamed to `done_ocr/<stem>.md`.
  This means olmocr's internal folder layout doesn't need checking on the host.
- The `run_olmocr_pipeline` body is now written.

## 9. Done-detection naming (CLOSED)

For `scan.pdf`, is the output `done_ocr/scan/` or `done_ocr/scan.pdf/`? Is it
`scan.md` or `scan.pdf.md`?

**Name clashes (moved from gap 4):**
- `run_chandra_pipeline` names its output after the filename without its extension.
  `stage.rename(final)` fails if `done_ocr/<stem>` already exists.
- Two causes:
  - Two inputs share a stem (`scan.pdf` and `scan.png` both give `scan`). Worse, the
    second file could wrongly count as done because the first one's output exists.
  - A re-run when `done_ocr/<stem>` is already there.

**Decision (added to the `set_up_ocr_tracker` docstring):**
- Usage rule: files are added to `to_ocr/` only once, before the first run.
- First run only (the tracker doesn't exist or was empty):
  1. A private helper (e.g. `_find_duplicate_names`) checks `to_ocr/` for files whose
     names clash once the extension is removed. If it finds any, setup stops before the
     tracker is created and raises `ValueError` listing them. Raises entry added.
  2. If there are no clashes, a private helper (e.g. `_lock_to_ocr`) makes `to_ocr/` and
     its files read-only.
- Neither runs when a non-empty tracker already exists.

**Closed:**
- Root bypass: the runner runs as the normal user, and only the `systemctl` calls use
  `sudo`. Added to the `turn_on_vllms` / `turn_off_vllms` docstrings and the README.
- Tests: two criteria added to `set_up_ocr_tracker` (a clash raises `ValueError` and no
  tracker is created; after the first run `to_ocr/` is read-only).
- README: the add-once rule, the clash check and the read-only lock are documented
  under "Data layout".
- Output naming: outputs use the filename without its extension
  (`scan.pdf` → `done_ocr/scan/` or `done_ocr/scan.md`), so the duplicate-name check is
  mandatory. Updated in the README, `check_update_ocr_tracker` and `crash_cleanup`.
- File ownership: only one user ever touches the pipeline, so multi-user cases are out
  of scope. A failing chmod just raises `PermissionError`, with no special handling.

## 10. Concurrency (CLOSED)

- Threads: `ThreadPoolExecutor(max_workers=n_runners)`. Described in the
  `parallel_run_ocr` docstring.
- One private lock for the module, `_TRACKER_LOCK`. It is held for every
  read-modify-write of the tracker (`select_file_to_ocr`, `check_update_ocr_tracker`,
  `crash_cleanup`).
- Safe writes: `_write_tracker` writes a temp file, then calls `os.replace`.
  `set_up_ocr_tracker` uses it too.
- `max_time`: no new files after the deadline, and running ones finish. The overrun is
  at most one per-file timeout.

## 11. vLLM control (CLOSED)

- The runner runs as the normal user and calls `sudo -n systemctl ...`. It needs a
  passwordless sudoers rule for exactly start/stop of the two services. Example in the README.
- `turn_on_vllms`:
  1. stop the other mode's service;
  2. start this mode's service;
  3. call `_wait_until_ready`, which checks `127.0.0.1:<port>/v1/models` every 10 s for
     up to 3600 s and checks `systemctl is-active` on every poll.
- `turn_off_vllms`: stop the service, then call `_wait_until_inactive`.
- Failure: `RuntimeError`. The try/finally in `parallel_run_ocr` now covers the vLLM
  start as well (steps 3–5).
- Config lives in the private `_VLLM_CONFIG` (service, port and model name per mode).
- Private helpers written: `_systemctl`, `_is_active`, `_wait_until_ready`,
  `_wait_until_inactive`.

## 12. Does vLLM abort the request when the client is killed? (DEFERRED: host check is step 6 in `dev_plan.md`)

- When the pipeline kills `chandra` or `olmocr` on timeout, the vLLM server may keep
  generating for the abandoned request. The GPU would stay busy with work nobody is
  waiting for, and every later file would be slower.
- vLLM usually aborts a request when the client disconnects. This hasn't been checked
  for these services or this vLLM version (ROCm vLLM 0.19.1).
- How to check: start a long file, kill the CLI, then watch
  `journalctl -u chandra-vllm.service -f` and the GPU load. A "request aborted" log line
  or the load dropping confirms it.
- If vLLM doesn't abort: lower `VLLM_MAX_NUM_SEQS`, or restart the service after
  repeated timeouts.

## 13. Chandra output folder nesting (CLOSED)

- `run_chandra_pipeline` uses the same rglob approach as olmOCR. It finds the single
  `.md` file Chandra produced anywhere in `done_ocr/.staging_<stem>/` and renames the
  folder holding it to `done_ocr/<stem>/`. The result has no extra nesting level,
  whatever layout Chandra uses.
- It raises `RuntimeError` if there isn't exactly one `.md`. Docstring updated.
- **Assumption (check with the first real run):** Chandra writes exactly one `.md` per
  input image. If it writes none, every file fails and is left to olmOCR.

## Minor

- `ocr_runner.py` (the entry point) doesn't exist yet. **Deferred** for now.
- Hidden files in `to_ocr/`: **closed**. They are skipped (not tracked, not checked for
  duplicates). Added to the `set_up_ocr_tracker` docstring with a test criterion, and to
  the README.
- Subdirectories in `to_ocr/`: **closed**. They are skipped, like hidden files.
- `dev_plan.md` step 5 method count: **closed**. Step 5 now lists every remaining method,
  including `crash_cleanup` and the two real pipelines.
- Typos: **closed** ("deletes", "Its tasks", "turns off").
- Drift fixed alongside these:
  - `turn_on_vllms`, `turn_off_vllms` and `parallel_run_ocr` now refer to the single vLLM
    of the current pass, not "the vLLMs".
  - The module docstring no longer says "Returning the results".
