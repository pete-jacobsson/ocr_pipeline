#!/usr/bin/env bash
# start_olmocr_vllm.sh — Start on-demand olmOCR vLLM service.
#
# Run:   sudo ./start_olmocr_vllm.sh

set -euo pipefail

readonly VLLM_SERVICE_NAME="olmocr-vllm.service"

if [[ "${EUID:-}" -ne 0 ]]; then
  echo "ERROR: Run as root, e.g. sudo $0" >&2
  exit 1
fi

systemctl start "${VLLM_SERVICE_NAME}"
echo "Started ${VLLM_SERVICE_NAME}. Watch logs: journalctl -u ${VLLM_SERVICE_NAME} -f"
echo "Probe API: curl -s http://127.0.0.1:8000/v1/models | head"
