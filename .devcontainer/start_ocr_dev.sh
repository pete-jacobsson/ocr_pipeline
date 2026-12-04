#!/usr/bin/env bash
# start_ocr_dev.sh: rebuild the dev container, set it up, and start Claude.
set -euo pipefail

WS="/home/pete/Projects/ocr_pipeline"
CWS="/workspaces/ocr_pipeline"

# Requires the devcontainer CLI on the host:
#   npm install -g @devcontainers/cli

echo "==> 1. Rebuilding container"
devcontainer up --workspace-folder "$WS" --remove-existing-container

echo "==> 2. Installing system packages"
devcontainer exec --workspace-folder "$WS" bash -lc '
  sudo apt-get update &&
  sudo apt-get install -y python3 python3-venv python3-pip bubblewrap socat
'

echo "==> 3. Creating venv and installing requirements"
devcontainer exec --workspace-folder "$WS" bash -lc "
  cd $CWS &&
  [ -d .venv ] || python3 -m venv .venv &&
  . .venv/bin/activate &&
  pip install --upgrade pip &&
  if [ -f requirements.txt ]; then pip install -r requirements.txt; fi
"

echo "==> 4. Installing Claude Code if missing"
devcontainer exec --workspace-folder "$WS" bash -lc '
  command -v claude >/dev/null 2>&1 || curl -fsSL https://claude.ai/install.sh | bash
'

echo "==> 5. Starting Claude"
devcontainer exec --workspace-folder "$WS" bash -lc "cd $CWS && claude"