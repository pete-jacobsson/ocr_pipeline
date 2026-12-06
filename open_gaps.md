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

## 5. `run_ocr` workflow vs code (PARTLY RESOLVED)

**Done (docstrings):**
- `run_ocr` now follows the README: one manager cycle per file. Select the file, run
  the mode's pipeline, then check `done_ocr/` and update the tracker.
- The pipeline call depends on the mode:
  - Chandra: `run_chandra_pipeline(f, timeout=self.chandra_time)`
  - olmOCR: `run_olmocr_pipeline(f)` (the 600 s default is owned by the pipeline)
  - during development: `run_pipeline_dev(f)`
- The invalid value `"Done"` and the non-existent `update_ocr_tracker` call are removed.
- Failure path: the pipeline raises, `check_update_ocr_tracker` still runs, and because
  staging leaves no output the file is set to `"No"`. `chandra_attempted` stays `true`.
- "Flag" is defined as `run_ocr` returning.
- `check_update_ocr_tracker`: on `"Yes"` it sets `time_confirmed` and sets `method` from
  the output type (same rule as `crash_cleanup`). On `"No"` it leaves both null.
- `parallel_run_ocr`:
  - The run order follows the README: turn on the vLLM, set up the tracker, run crash
    cleanup, run the managers, turn off the vLLM.
  - `self.mode` is listed as an input.
  - Typo fixed: "turns of" → "turns off".

**Questions:**
1. `check_update_ocr_tracker(file_to_ocr, is_ocr_d)` keeps an `is_ocr_d` argument it
   doesn't use, because the result comes from `done_ocr/`.
   *Suggestion:* drop the argument, making the signature `(self, file_to_ocr: str) -> None`.
2. What does `select_file_to_ocr() -> str` return when no eligible file is left?
   *Suggestion:* change it to `-> str | None`, with `None` meaning no file left. The
   manager loop in `parallel_run_ocr` can then stop cleanly. The other option, raising
   `LookupError`, uses exceptions for normal control flow.
3. How does `run_ocr` switch between `run_pipeline_dev` and the real pipelines?
   *Suggestion:* add `dev: bool = False` to `OCROrchestrator.__init__`. It's explicit and
   needs no code edits when switching. The other option is a temporary hard-coded call,
   swapped after step 5.
4. When the pipeline raises, does `run_ocr` swallow the exception or re-raise it?
   *Suggestion:* catch `Exception`, log the file name and error, and return normally. One
   bad file shouldn't stop the batch. Don't catch `KeyboardInterrupt`.
5. The README puts the manager in charge of sending the file to `OCRPipeline`, but there
   is no `OCRManager` method for "process one file", so `run_ocr` runs the steps.
   *Suggestion:* keep it in `run_ocr`, which avoids a new public method. Change the
   README `OCRManager` row to: "selects the next file, marks it, and updates the
   tracker; `run_ocr` drives one manager cycle".
6. Run order: the README turns on the vLLM before setting up the tracker. The vLLM can
   take 2–60 minutes to start, and only then would the duplicate-name check stop the run.
   *Suggestion:* set up the tracker and run crash cleanup first, then turn on the vLLM.
   The docstring follows the README for now; the README needs a one-line change if you agree.
7. Should `turn_off_vllms` also run when the run crashes or is interrupted (Ctrl+C)?
   *Suggestion:* yes. Wrap steps 2–4 of `parallel_run_ocr` in `try/finally`, so a crash
   never leaves the GPU occupied.

## 6. `OCRManager` class docstring contradicts the orchestrator

It says the manager turns the vLLMs on and off and sets up the tracker. Those are
`OCROrchestrator` jobs.

## 7. `run_pipeline_dev` output doesn't satisfy done-detection

- It copies the file into `done_ocr/`. Done-detection looks for a directory or a
  `.md` file, so a copied `scan.pdf` would never count as OCR'd.
- Suggestion: create `done_ocr/<stem>/` (in Chandra mode) or write `done_ocr/<stem>.md`
  (in olmOCR mode).
- "Sends the flag to the OCRManager": the mechanism is undefined. A return value?

## 8. Production `OCRPipeline` unspecified (needed after dev_plan step 5)

- Does it call the CLI (`chandra`, `olmocr`) or the HTTP API?
- Are the inputs PDFs, images, or both?
- The olmocr CLI writes to a workspace directory. How does its output get moved into `done_ocr/`?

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

## 10. Concurrency

- Threads or processes for the parallel managers?
- Several managers will read and write `ocr_tracker.json` at once. They need a lock
  and atomic writes (temp file, then rename).

## 11. vLLM control

- Decided: the runner runs as the normal user, and only `systemctl` uses `sudo` (see gap 9).
- How is `sudo` invoked from Python: passwordless sudoers, or an interactive prompt?
- What timeout applies to the readiness probe on `/v1/models`? A first start can take up to 60 minutes.
- Should `turn_on_vllms` stop the other service first? Both share GPU 0.
- What should happen if the service fails to start, or never becomes ready?

## 12. Does vLLM abort the request when the client is killed? (NEW, verify on host)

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

## 13. Chandra output folder nesting (NEW, verify on host)

**Gap:** `run_chandra_pipeline` passes `done_ocr/.staging_<stem>` as Chandra's output
folder. If `chandra <in> <out>` creates its own `<stem>/` folder inside `<out>`, the
final result is `done_ocr/<stem>/<stem>/...`, one level deeper than intended.
Done-detection still works (the top folder exists), so this is cosmetic. It still
needs fixing for a clean layout.

**Approved solution:**
1. On the host, run Chandra on one file and see where it writes:
   `chandra /path/to/scan.pdf /tmp/chandra_out --method vllm`, then look at what's
   inside `/tmp/chandra_out`.
2. Rename the right folder level in `run_chandra_pipeline`:
   - Chandra writes straight into `<out>`: keep `stage.rename(final)` as it is.
   - Chandra creates `<out>/<stem>/`: use `(stage / <stem>).rename(final)`, and the
     `finally` block removes the empty `stage`.
3. Record the observed layout in the `run_chandra_pipeline` docstring.

## Minor

- `ocr_runner.py` (the entry point) doesn't exist yet.
- Files in `to_ocr/` aren't filtered. Should hidden files and subdirectories be skipped?
- `dev_plan.md` step 5 says "four remaining methods". `crash_cleanup` makes it five.
- Typos: "deleted" → "deletes", "turns of" → "turns off", "It's task" → "Its tasks".
