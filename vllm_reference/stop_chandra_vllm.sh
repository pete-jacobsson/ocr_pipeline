#!/usr/bin/env bash
# stop_chandra_vllm.sh — Stop on-demand Chandra vLLM service.
#
# Run:   sudo ./stop_chandra_vllm.sh

set -euo pipefail

readonly VLLM_SERVICE_NAME="chandra-vllm.service"

if [[ "${EUID:-}" -ne 0 ]]; then
  echo "ERROR: Run as root, e.g. sudo $0" >&2
  exit 1
fi

systemctl stop "${VLLM_SERVICE_NAME}" 2>/dev/null || true
systemctl status "${VLLM_SERVICE_NAME}" --no-pager 2>/dev/null | head -5 || echo "Stopped ${VLLM_SERVICE_NAME}."
