#!/usr/bin/env bash
set -euo pipefail

if [[ ${EUID} -ne 0 || $(dpkg --print-architecture) != arm64 ]]; then
  echo "Run with sudo on rack-pi (arm64)." >&2
  exit 1
fi

RACK_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
VERSION=b12359
ARCHIVE_SHA=dc7aa17a67884619b7223870aca9fd6addbc01717713b04a714add1c31137359
case "${1:-lfm-2.6b}" in
  lfm-2.6b)
    MODEL_REPO=LiquidAI/LFM2.5-2.6B-GGUF
    MODEL_REV=e7caca5d835a3901a8e0d63e94009429bafafdfc
    MODEL_SHA=02a8b7e17487d326e46d68ce0ba24211e1b80a14c4cd0597fa73c1cd697f52ed
    MODEL_NAME=LFM2.5-2.6B-Q4_K_M.gguf
    ;;
  granite-350m)
    MODEL_REPO=ibm-granite/granite-4.0-350m-GGUF
    MODEL_REV=75119b68a6ed20831cffe953629acfad5944ca28
    MODEL_SHA=771c588a49607f274a2bba3185733607ebe6f74b996ab90e2d6bee0d98bcec52
    MODEL_NAME=granite-4.0-350m-Q4_K_M.gguf
    ;;
  *)
    echo "Usage: $0 [lfm-2.6b|granite-350m]" >&2
    exit 1
    ;;
esac
INSTALL_DIR=/opt/rack-llama-cpp
MODEL_DIR=/var/lib/rack-llama-cpp
MODEL_FILE=${MODEL_DIR}/${MODEL_NAME}
tailscale_fqdn=$(tailscale status --json | jq -er \
  'select(.BackendState == "Running") | .Self.DNSName | rtrimstr(".") | select(length > 0)')

install -d -m 0755 "${INSTALL_DIR}" "${MODEL_DIR}"
exec 9>"${INSTALL_DIR}/install.lock"
flock 9
staging=$(mktemp -d "${INSTALL_DIR}/.install.XXXXXX")
trap 'rm -rf -- "${staging}"' EXIT

check_sha() {
  printf '%s  %s\n' "$1" "$2" | sha256sum --check
}

if [[ ! -x ${INSTALL_DIR}/llama-${VERSION}/llama-server ]]; then
  archive=${staging}/llama.tar.gz
  curl -fsSL --retry 3 --output "${archive}" \
    "https://github.com/ggml-org/llama.cpp/releases/download/${VERSION}/llama-${VERSION}-bin-ubuntu-arm64.tar.gz"
  check_sha "${ARCHIVE_SHA}" "${archive}"
  tar --no-same-owner -xzf "${archive}" -C "${staging}"
  "${staging}/llama-${VERSION}/llama-server" --version
  mv -T -- "${staging}/llama-${VERSION}" "${INSTALL_DIR}/llama-${VERSION}"
fi

if ! [[ -f ${MODEL_FILE} ]] || ! check_sha "${MODEL_SHA}" "${MODEL_FILE}"; then
  curl -fsSL --retry 3 --continue-at - --output "${MODEL_FILE}.part" \
    "https://huggingface.co/${MODEL_REPO}/resolve/${MODEL_REV}/${MODEL_NAME}"
  if ! check_sha "${MODEL_SHA}" "${MODEL_FILE}.part"; then
    rm -f -- "${MODEL_FILE}.part"
    exit 1
  fi
  chmod 0644 "${MODEL_FILE}.part"
  mv -T -- "${MODEL_FILE}.part" "${MODEL_FILE}"
fi

ln -s "llama-${VERSION}" "${staging}/current"
mv -Tf -- "${staging}/current" "${INSTALL_DIR}/current"
printf 'LLAMA_ARG_CORS_ORIGINS=https://%s:8458\nLLAMA_MODEL_FILE=%s\nLLAMA_MODEL_ALIAS=%s\n' \
  "${tailscale_fqdn}" "${MODEL_FILE}" "${MODEL_NAME%.gguf}" > "${staging}/llama-cpp.env"
install -d -m 0700 /etc/rack-pi
install -m 0640 "${staging}/llama-cpp.env" /etc/rack-pi/llama-cpp.env
install -m 0644 "${RACK_DIR}/systemd/rack-llama-cpp.service" /etc/systemd/system/
systemctl daemon-reload
systemctl restart rack-llama-cpp.service
if ! curl -fs --retry 89 --retry-all-errors --retry-delay 2 --retry-max-time 180 \
  --max-time 3 http://127.0.0.1:8083/health >/dev/null; then
  echo "llama.cpp did not become ready. Check journalctl -u rack-llama-cpp.service." >&2
  exit 1
fi
systemctl enable rack-llama-cpp.service
tailscale serve --bg --https=8458 --set-path=/ http://127.0.0.1:8083
