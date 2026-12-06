# ocr-pipeline

Batch OCR of scanned files using two vLLM-served models: **Chandra** and **olmOCR**.

## Workflow

The pipeline runs in two passes. Chandra and olmOCR share GPU 0, so only one
vLLM service runs at a time.

### 1. Chandra pass

1. `OCROrchestrator` is started in **Chandra mode**.
2. It sets up `ocr_tracker.json` from the files in `to_ocr/` and runs crash
   cleanup (see below). This happens before the model start, so a name clash
   stops the run early.
3. It turns on the Chandra vLLM (`chandra-vllm.service`, port 8001).
4. Managers pick files with `is_ocr_d = "No"` and `chandra_attempted = false`.
5. When a manager first picks a file, it sets `chandra_attempted = true`.
6. `chandra_time` (default 300 s) is a **per-file** limit. If Chandra has no
   result for a file after that time, the attempt is skipped and the file stays
   `is_ocr_d = "No"`. Chandra can get stuck on some files; olmOCR picks these
   up in the next pass.
7. When no files are left, or `max_time` is reached, the orchestrator turns off
   the Chandra vLLM.

### 2. olmOCR pass

1. `OCROrchestrator` is started in **olmOCR mode**.
2. It sets up the existing tracker and runs crash cleanup, then turns on the
   olmOCR vLLM (`olmocr-vllm.service`, port 8000).
3. Managers pick files with `is_ocr_d = "No"` **and** `chandra_attempted = true`.
4. When no files are left, or `max_time` is reached, the orchestrator turns off
   the olmOCR vLLM.

## Components

| Component | Role |
|-----------|------|
| `OCROrchestrator` | Takes the run mode (Chandra or olmOCR). Turns the matching vLLM on/off, sets up `ocr_tracker.json`, runs `OCRManager`s in parallel (`n_runners`, default 4) until no files are left or `max_time` is reached. |
| `OCRManager` | Selects the next eligible file, marks it `"In Progress"` (and `chandra_attempted = true` in Chandra mode), and updates the tracker after checking `done_ocr/`. `OCROrchestrator.run_ocr` drives one manager cycle: select, send to `OCRPipeline`, check. |
| `OCRPipeline` | Runs OCR on a single file. |
| `ocr_runner.py` | Entry point, run from the host terminal. |

## `ocr_tracker.json`

One record per file in `to_ocr/`:

| Field | Values |
|-------|--------|
| `filename` | name of the file in `to_ocr/` |
| `is_ocr_d` | `"No"`, `"In Progress"`, `"Yes"` |
| `chandra_attempted` | `false`, `true` |
| `time_confirmed` | `null` until OCR is confirmed, then `yyyymmdd_hhmmss` |
| `method` | `null`, `"chandra"`, `"olmocr"` |

A file counts as OCR'd if `done_ocr/` contains a directory named after the file
without its extension (Chandra output, e.g. `scan.png` → `done_ocr/scan/`) or a
matching `.md` file (olmOCR output, e.g. `done_ocr/scan.md`).

**Crash recovery:** after setting up the tracker, the orchestrator compares it with
`done_ocr/`:
- a file whose output exists is marked `"Yes"`;
- a file still marked `"In Progress"` with no output (left over from a crash) is reset
  to `"No"`;
- leftover `done_ocr/.staging_*` folders are deleted.

The vLLM is always turned off at the end of a pass, even after a crash or Ctrl+C.

## Time limits

| Limit | Default | Applies to |
|-------|---------|------------|
| `chandra_time` | 300 s | Each file in the Chandra pass |
| olmOCR per-file timeout | 600 s | Each file in the olmOCR pass (set in `OCRPipeline.run_olmocr_pipeline`, not in the orchestrator) |
| `max_time` | 7200 s | Each pass (Chandra and olmOCR). When reached, running managers finish their current file, but no new ones start. |

## Data layout

```
<data_dir>/
├── to_ocr/            # input scans (never modified)
├── done_ocr/          # OCR outputs
└── ocr_tracker.json
```

**Input rule:** files are added to `to_ocr/` only once, before the first run.
Inputs are PNG/JPEG images. Hidden files (names starting with `.`) and
subdirectories are ignored. On the
first run (no tracker yet, or an empty one), the orchestrator:

1. checks `to_ocr/` for files whose names clash once the extension is removed
   (e.g. `scan.png` and `scan.jpg`). If any are found, it stops and lists them. Rename
   them and run again.
2. if there are no clashes, makes `to_ocr/` and its files read-only.

## vLLM control

vLLM services run on the host under systemd and need `sudo`. Run
`ocr_runner.py` from a host terminal, not from inside the dev container.

Run `ocr_runner.py` as your normal user, **not** under `sudo`. Only the `systemctl`
calls use `sudo`. Root ignores file permissions, so running the whole runner as root
would bypass the read-only lock on `to_ocr/`.

The runner calls `sudo -n` (non-interactive), so the user who runs it needs
passwordless sudo for exactly `systemctl start|stop` of `chandra-vllm.service` and
`olmocr-vllm.service`, and nothing else. Set this up once on the host, outside the
pipeline:

```bash
cd vllm_reference
./install_ocr_sudoers.sh --check            # preview the rule and check its syntax (no root, writes nothing)
sudo ./install_ocr_sudoers.sh               # install /etc/sudoers.d/ocr-pipeline for the calling user
sudo -k && sudo -n systemctl stop olmocr-vllm.service   # test without cached sudo credentials
sudo ./install_ocr_sudoers.sh --uninstall   # remove the rule
```

The vLLMs run on the same machine as the runner, so all API calls go to `127.0.0.1`.
