# Model start instructions (on-demand)

GPU inference servers are **installed but not running** by default. Start a model only when you need it; stop it when done to free the GPU for other work.

Install scripts (`install_*.sh`) leave the vLLM systemd unit **disabled and stopped**. They do not download model weights unless you opt into a smoke test (`INSTALL_RUN_SMOKE_TEST=1`).

---

## How long does start take?

| Situation | Typical time | What is happening |
|-----------|--------------|-------------------|
| **First start ever** (empty HF cache) | **15–60+ minutes** | Download weights into `/var/lib/<model>/hf`, then load into GPU |
| **Re-install without uninstall** (cache kept) | **2–10 minutes** | Weights already on disk; container starts and loads into VRAM |
| **Later starts** (after `stop`, cache intact) | **2–10 minutes** | Same as above — no re-download |
| **Service already running** | **Immediate** | API already listening |

The **15–60 minute** figure applies only when weights must be downloaded from Hugging Face. Re-running `install_olmocr.sh` without uninstall **does not** delete `/var/lib/olmocr/hf`, so the next start should be **minutes, not hours**.

Use `curl` (below) to know when the API is actually ready — `systemctl start` returning success only means the container launched, not that inference is ready.

---

## Check if a model is ready

```bash
curl -s http://127.0.0.1:8000/v1/models | head
```

You should see the served model name (e.g. `"id":"olmocr"`). If `curl` fails or the model is missing, keep watching logs:

```bash
sudo journalctl -u olmocr-vllm.service -f
```

Look for vLLM reporting the server is ready / Uvicorn running on port 8000.

---

## olmOCR

| Item | Value |
|------|-------|
| Service | `olmocr-vllm.service` |
| API | `http://127.0.0.1:8000/v1` |
| Served model name | `olmocr` |
| HF weights cache | `/var/lib/olmocr/hf` |
| GPU | Index **0** (see `/etc/olmocr/olmocr.env`) |
| Config | `/etc/olmocr/olmocr.env`, `/etc/olmocr/versions.json` |

### Start

```bash
cd ~/Projects/llm_amd_installs
sudo ./start_olmocr_vllm.sh
```

Or:

```bash
sudo systemctl start olmocr-vllm.service
sudo journalctl -u olmocr-vllm.service -f
```

### Stop (free GPU)

```bash
sudo ./stop_olmocr_vllm.sh
```

Or:

```bash
sudo systemctl stop olmocr-vllm.service
```

### Run OCR

After the API is ready:

```bash
export PATH="/opt/olmocr/bin:${PATH}"

olmocr /var/lib/olmocr/workspace/run1 \
  --server http://127.0.0.1:8000/v1 \
  --model olmocr \
  --markdown \
  --pdfs /path/to/file.pdf
```

### Batch test

`run_olmocr_test.sh` starts vLLM automatically if needed, waits up to 60 minutes for the API, runs the test, and **leaves the service running**:

```bash
sudo ./run_olmocr_test.sh
sudo ./stop_olmocr_vllm.sh   # when finished
```

### Diagnose

```bash
bash diagnose_olmocr.sh
```

Stopped/disabled is the **expected default**. Only treat it as a problem if `start` fails or the API never becomes ready.

---

## Chandra

| Item | Value |
|------|-------|
| Service | `chandra-vllm.service` |
| API | `http://127.0.0.1:8001/v1` |
| Served model name | `chandra` |
| HF weights cache | `/var/lib/chandra/hf` |
| GPU | Index **0** (same as olmOCR — stop the other service first) |
| Config | `/etc/chandra/chandra.env`, `/etc/chandra/versions.json` |

Qwen3.5 multimodal on ROCm vLLM 0.19.1 is **best-effort** — first start validates compatibility.

### Start

```bash
cd ~/Projects/llm_amd_installs
sudo ./start_chandra_vllm.sh
```

Or:

```bash
sudo systemctl start chandra-vllm.service
sudo journalctl -u chandra-vllm.service -f
```

### Stop (free GPU)

```bash
sudo ./stop_chandra_vllm.sh
```

Or:

```bash
sudo systemctl stop chandra-vllm.service
```

Stop olmOCR first if it is running on the same GPU:

```bash
sudo systemctl stop olmocr-vllm.service
sudo systemctl start chandra-vllm.service
```

### Run OCR

After the API is ready:

```bash
chandra /path/to/input.png /path/to/output --method vllm
```

The `/usr/local/bin/chandra` wrapper sets `VLLM_API_BASE` and `VLLM_MODEL_NAME` automatically.

### Batch test

`run_chandra_test.sh` mirrors `run_olmocr_test.sh`: same `rus_raw` / `ukr_raw` inputs, output under `~/Documents/ocr_files/chandra_test/`, starts vLLM if needed, and **leaves the service running**. Default **4 parallel runners** (`PARALLEL_JOBS=4`); for single-page JPEGs that is roughly four concurrent vLLM requests. Keep `PARALLEL_JOBS` ≤ `VLLM_MAX_NUM_SEQS` in `/etc/chandra/chandra.env` (default 24).

```bash
sudo ./run_chandra_test.sh
sudo ./stop_chandra_vllm.sh   # when finished
```

Override paths or parallelism:

```bash
sudo RUS_DIR=... UKR_DIR=... OUT_DIR=... PARALLEL_JOBS=8 ./run_chandra_test.sh
```

### Diagnose

```bash
bash diagnose_chandra.sh
```

Stopped/disabled is the **expected default**. Uses the same GPU as olmOCR — never run both vLLM services at once.

More detail: `chandra_install_doc.md`.

---

## Gemma 4 (extraction / agents)

| Item | Value |
|------|-------|
| Service | `gemma-vllm.service` |
| API | `http://127.0.0.1:8002/v1` |
| Served model name | `gemma` |
| HF weights cache | `/var/lib/gemma/hf` |
| GPU | Index **1** (can run alongside olmOCR or Chandra on GPU 0) |
| Config | `/etc/gemma/gemma.env`, `/etc/gemma/versions.json` |
| HF token | **Required** — `/etc/gemma/hf_token.env` (mode 0600) |

Default weights: `RedHatAI/gemma-4-12B-it-FP8-Dynamic`. First start validates 12B FP8 on gfx120X.

### Start

```bash
cd ~/Projects/llm_amd_installs
sudo ./start_gemma_vllm.sh
```

Or:

```bash
sudo systemctl start gemma-vllm.service
sudo journalctl -u gemma-vllm.service -f
```

### Stop (free GPU 1)

```bash
sudo ./stop_gemma_vllm.sh
```

### Probe

```bash
curl -s http://127.0.0.1:8002/v1/models | head
```

### Smoke test

```bash
sudo ./run_gemma_test.sh
sudo ./stop_gemma_vllm.sh   # when finished
```

Stopped/disabled is the **expected default** after `install_gemma.sh`.

More detail: `gemma_install_doc.md`.

---

## Other models

Same on-demand pattern: `install_<model>.sh` → `systemctl start <model>-vllm.service` → wait for API → run CLI → `systemctl stop`. Use a **different port** per model; share GPU 0 but **never run two vLLM services at once**.

---

## One model at a time (same GPU)

olmOCR and Chandra both use **GPU 0**. Only one vLLM service should run at a time:

```bash
sudo systemctl stop olmocr-vllm.service
sudo systemctl start chandra-vllm.service
# ... work ...
sudo systemctl stop chandra-vllm.service
```

---

## Quick reference

| Action | Command |
|--------|---------|
| Start olmOCR vLLM | `sudo ./start_olmocr_vllm.sh` |
| Stop olmOCR vLLM | `sudo ./stop_olmocr_vllm.sh` |
| Start Chandra vLLM | `sudo ./start_chandra_vllm.sh` |
| Stop Chandra vLLM | `sudo ./stop_chandra_vllm.sh` |
| Start Gemma vLLM | `sudo ./start_gemma_vllm.sh` |
| Stop Gemma vLLM | `sudo ./stop_gemma_vllm.sh` |
| olmOCR API probe | `curl -s http://127.0.0.1:8000/v1/models \| head` |
| Chandra API probe | `curl -s http://127.0.0.1:8001/v1/models \| head` |
| Gemma API probe | `curl -s http://127.0.0.1:8002/v1/models \| head` |
| olmOCR logs | `journalctl -u olmocr-vllm.service -f` |
| Chandra logs | `journalctl -u chandra-vllm.service -f` |
| Gemma logs | `journalctl -u gemma-vllm.service -f` |

More detail: `olmocr_install_doc.md`, `chandra_install_doc.md`, `gemma_install_doc.md`.
