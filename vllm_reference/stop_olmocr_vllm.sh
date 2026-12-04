#!/usr/bin/env bash
# stop_olmocr_vllm.sh — Stop on-demand olmOCR vLLM service.
#
# Run:   sudo ./stop_olmocr_vllm.sh

set -euo pipefail

readonly VLLM_SERVICE_NAME="olmocr-vllm.service"

if [[ "${EUID:-}" -ne 0 ]]; then
  echo "ERROR: Run as root, e.g. sudo $0" >&2
  exit 1
fi

systemctl stop "${VLLM_SERVICE_NAME}" 2>/dev/null || true
systemctl status "${VLLM_SERVICE_NAME}" --no-pager 2>/dev/null | head -5 || echo "Stopped ${VLLM_SERVICE_NAME}."
