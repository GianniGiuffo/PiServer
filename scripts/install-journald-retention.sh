#!/usr/bin/env bash
set -euo pipefail

if [[ ${EUID} -ne 0 ]]; then
  echo "Run with sudo." >&2
  exit 1
fi

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
configuration=${script_dir}/../config/journald/90-piserver.conf
destination=/etc/systemd/journald.conf.d/90-piserver.conf

if ! cmp -s "${configuration}" "${destination}"; then
  install -D -m 0644 "${configuration}" "${destination}"
  systemctl restart systemd-journald.service
elif ! systemctl is-active --quiet systemd-journald.service; then
  systemctl start systemd-journald.service
fi
