#!/usr/bin/env bash
# start_chandra_vllm.sh — Start on-demand Chandra vLLM service.
#
# Run:   sudo ./start_chandra_vllm.sh

set -euo pipefail

readonly VLLM_SERVICE_NAME="chandra-vllm.service"

if [[ "${EUID:-}" -ne 0 ]]; then
  echo "ERROR: Run as root, e.g. sudo $0" >&2
  exit 1
fi

systemctl start "${VLLM_SERVICE_NAME}"
echo "Started ${VLLM_SERVICE_NAME}. Watch logs: journalctl -u ${VLLM_SERVICE_NAME} -f"
echo "Probe API: curl -s http://127.0.0.1:8001/v1/models | head"
