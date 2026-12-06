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

## 4. `chandra_time` semantics (MOSTLY RESOLVED by your edit)

- It is now per-file in both `run_ocr` and `parallel_run_ocr`, which matches the README.
- Still open: who enforces it (the manager, or the pipeline via a subprocess timeout)?
- Also open: what happens to the tracker when it fires? Presumably `"No"`, with
  `chandra_attempted` staying `true`.

## 5. `run_ocr` workflow vs code

- It uses `is_ocr_d="Done"`, which isn't a valid value.
- It calls `update_ocr_tracker`, which doesn't exist.
- It calls `OCRPipeline().run_pipeline(...)`, but the method is now `run_pipeline_dev`.
  There is no production `run_pipeline` signature.
- `check_update_ocr_tracker(file_to_ocr, is_ocr_d)` takes `is_ocr_d`, but its
  docstring says it works out Yes/No by looking in `done_ocr/`. Should the argument be removed?
- `check_update_ocr_tracker` doesn't say who sets `time_confirmed` and `method`.
- It doesn't say how a pipeline failure is detected (an exception?). `run_pipeline_dev` returns `None`.
- "Waits for it to flag": the flag mechanism isn't defined.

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

## 9. Done-detection naming

For `scan.pdf`, is the output `done_ocr/scan/` or `done_ocr/scan.pdf/`? Is it
`scan.md` or `scan.pdf.md`?

## 10. Concurrency

- Threads or processes for the parallel managers?
- Several managers will read and write `ocr_tracker.json` at once. They need a lock
  and atomic writes (temp file, then rename).

## 11. vLLM control

- How is `sudo` invoked from Python: passwordless sudoers, or an interactive prompt?
- What timeout applies to the readiness probe on `/v1/models`? A first start can take up to 60 minutes.
- Should `turn_on_vllms` stop the other service first? Both share GPU 0.
- What should happen if the service fails to start, or never becomes ready?

## Minor

- `ocr_runner.py` (the entry point) doesn't exist yet.
- Files in `to_ocr/` aren't filtered. Should hidden files and subdirectories be skipped?
- `dev_plan.md` step 5 says "four remaining methods". `crash_cleanup` makes it five.
- Typos: "deleted" → "deletes", "turns of" → "turns off", "It's task" → "Its tasks".
