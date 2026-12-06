#!/usr/bin/env bash
# install_ocr_sudoers.sh — Passwordless sudo for starting/stopping the OCR vLLM services.
#
# Allows exactly these commands for one user, without a password:
#   systemctl start|stop chandra-vllm.service
#   systemctl start|stop olmocr-vllm.service
# Nothing else is granted. The pipeline calls them as `sudo -n systemctl ...`.
#
# Usage:
#   ./install_ocr_sudoers.sh --check [USER]     print the rule and validate it (no root, writes nothing)
#   sudo ./install_ocr_sudoers.sh [USER]        install /etc/sudoers.d/ocr-pipeline
#   sudo ./install_ocr_sudoers.sh --uninstall   remove /etc/sudoers.d/ocr-pipeline
#
# USER defaults to the user who called sudo ($SUDO_USER), or the current user in --check mode.

set -euo pipefail

readonly SUDOERS_FILE="/etc/sudoers.d/ocr-pipeline"
readonly SERVICES=("chandra-vllm.service" "olmocr-vllm.service")
readonly ACTIONS=("start" "stop")
# Directories sudo searches (Debian/Ubuntu default secure_path).
readonly SEARCH_DIRS=(/usr/local/sbin /usr/local/bin /usr/sbin /usr/bin /sbin /bin)

die() { echo "ERROR: $*" >&2; exit 1; }

# Every distinct systemctl binary sudo could resolve to. sudo matches commands by
# path and by inode, so /bin and /usr/bin on merged-/usr systems need only one entry.
systemctl_paths() {
  local dir path real
  local -A seen=()
  for dir in "${SEARCH_DIRS[@]}"; do
    path="${dir}/systemctl"
    [[ -x "${path}" ]] || continue
    real="$(readlink -f "${path}")"
    [[ -n "${seen[${real}]:-}" ]] && continue
    seen[${real}]=1
    echo "${path}"
  done
}

build_rule() {
  local user="$1" path service action
  local -a cmds=()
  while IFS= read -r path; do
    for service in "${SERVICES[@]}"; do
      for action in "${ACTIONS[@]}"; do
        cmds+=("${path} ${action} ${service}")
      done
    done
  done < <(systemctl_paths)
  ((${#cmds[@]} > 0)) || die "systemctl not found in: ${SEARCH_DIRS[*]}"

  echo "# Managed by install_ocr_sudoers.sh (ocr_pipeline). Do not edit by hand."
  echo "# Lets ${user} start/stop the OCR vLLM services without a password."
  local alias_line="Cmnd_Alias OCR_PIPELINE_VLLM ="
  local i
  for i in "${!cmds[@]}"; do
    if ((i == 0)); then
      alias_line+=" ${cmds[i]}"
    else
      alias_line+=", \\"$'\n'"    ${cmds[i]}"
    fi
  done
  echo "${alias_line}"
  echo "${user} ALL=(root) NOPASSWD: OCR_PIPELINE_VLLM"
}

validate_user() {
  local user="$1"
  [[ "${user}" =~ ^[a-z_][a-z0-9_-]*\$?$ ]] || die "invalid user name: '${user}'"
  [[ "${user}" != "root" ]] || die "refusing to target root; pass the normal user that runs the pipeline"
  id -u "${user}" >/dev/null 2>&1 || die "user '${user}' does not exist"
}

mode="install"
case "${1:-}" in
  --check) mode="check"; shift ;;
  --uninstall) mode="uninstall"; shift ;;
  -h|--help) sed -n '2,15p' "$0"; exit 0 ;;
esac

if [[ "${mode}" == "uninstall" ]]; then
  [[ "${EUID}" -eq 0 ]] || die "run as root, e.g. sudo $0 --uninstall"
  if [[ -e "${SUDOERS_FILE}" ]]; then
    rm -f "${SUDOERS_FILE}"
    echo "Removed ${SUDOERS_FILE}."
  else
    echo "Nothing to remove: ${SUDOERS_FILE} does not exist."
  fi
  exit 0
fi

if [[ "${mode}" == "check" ]]; then
  user="${1:-$(id -un)}"
else
  user="${1:-${SUDO_USER:-}}"
  [[ -n "${user}" ]] || die "no user given and \$SUDO_USER is empty; pass USER explicitly"
fi
validate_user "${user}"

rule="$(build_rule "${user}")"

if [[ "${mode}" == "check" ]]; then
  echo "----- rule that would be written to ${SUDOERS_FILE} -----"
  echo "${rule}"
  echo "---------------------------------------------------------"
  # Syntax check from stdin: writes nothing.
  printf '%s\n' "${rule}" | visudo -c -q -f - || die "visudo rejected the rule"
  echo "OK: visudo accepts the rule. Nothing was written."
  exit 0
fi

[[ "${EUID}" -eq 0 ]] || die "run as root, e.g. sudo $0 ${user}"

for service in "${SERVICES[@]}"; do
  systemctl cat "${service}" >/dev/null 2>&1 \
    || echo "WARNING: ${service} not found by systemd (rule is installed anyway)." >&2
done

tmp="$(mktemp)"
trap 'rm -f "${tmp}"' EXIT
printf '%s\n' "${rule}" > "${tmp}"
visudo -c -q -f "${tmp}" || die "visudo rejected the rule; nothing installed"
install -m 0440 -o root -g root "${tmp}" "${SUDOERS_FILE}"
# Re-check the whole sudoers configuration with the new file in place.
if ! visudo -c -q; then
  rm -f "${SUDOERS_FILE}"
  die "full sudoers check failed with the new file; removed it again"
fi
echo "Installed ${SUDOERS_FILE} for user '${user}'."

# Confirm sudo grants exactly the intended commands (this only queries, it runs nothing).
first_path="$(systemctl_paths | head -1)"
for service in "${SERVICES[@]}"; do
  for action in "${ACTIONS[@]}"; do
    if sudo -l -U "${user}" "${first_path}" "${action}" "${service}" >/dev/null 2>&1; then
      echo "  allowed: ${first_path} ${action} ${service}"
    else
      die "sudo does not allow '${first_path} ${action} ${service}' for ${user}"
    fi
  done
done
echo "Done. Test as ${user}: sudo -n systemctl stop olmocr-vllm.service"
