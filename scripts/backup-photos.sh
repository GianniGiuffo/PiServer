#!/usr/bin/env bash
set -euo pipefail

if [[ ${EUID} -ne 0 ]]; then
  echo "The user data backup must run through systemd or sudo." >&2
  exit 1
fi

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
REPO_DIR=$(cd -- "${SCRIPT_DIR}/.." && pwd)
app=${1:-immich}
BACKUP_ENV=/etc/raspberry-server/photos-backup.env
if [[ ! -r ${BACKUP_ENV} ]]; then
  echo "User data backup is not configured; skipping."
  exit 0
fi

set -a
# shellcheck disable=SC1090
source "${BACKUP_ENV}"
set +a
umask 077

case "${app}" in
  immich)
    enabled=${PHOTO_BACKUP_ENABLED:-false}
    source_path=${PHOTO_SOURCE:-}
    tag=${RESTIC_BACKUP_TAG:-photos}
    service=immich-server
    container_data_dir=/data
    ;;
  nextcloud)
    enabled=${NEXTCLOUD_BACKUP_ENABLED:-false}
    source_path=${NEXTCLOUD_SOURCE:-}
    tag=${NEXTCLOUD_BACKUP_TAG:-nextcloud}
    service=nextcloud
    container_data_dir=/var/www/html/data
    ;;
  *)
    echo "Usage: backup-photos.sh [immich|nextcloud]" >&2
    exit 2
    ;;
esac
case "${enabled}" in
  false)
    echo "${app} user data backup is disabled; skipping."
    exit 0
    ;;
  true) ;;
  *)
    echo "${app} backup flag must be true or false." >&2
    exit 1
    ;;
esac

: "${source_path:?Enabled backup requires a source directory}"
: "${PHOTO_MEDIA_MOUNTPOINT:?PHOTO_MEDIA_MOUNTPOINT is required}"
: "${RESTIC_REPOSITORY:?RESTIC_REPOSITORY is required}"
: "${RESTIC_PASSWORD_FILE:?RESTIC_PASSWORD_FILE is required}"

if [[ ${source_path} != /* || ${PHOTO_MEDIA_MOUNTPOINT} != /* ||
      ${PHOTO_MEDIA_MOUNTPOINT} == / ]]; then
  echo "Backup paths must be absolute and the media mount cannot be /." >&2
  exit 1
fi

marker=${PHOTO_MEDIA_MOUNTPOINT}/${PHOTO_MEDIA_MARKER:-.piserver-media}
# Traversing the marker activates the automount before checking the real mount.
if ! timeout 30s test -f "${marker}"; then
  echo "Missing media identity marker: ${marker}" >&2
  exit 1
fi
mount_record=$(findmnt -rn --mountpoint "${PHOTO_MEDIA_MOUNTPOINT}" \
  --output TARGET,FSTYPE | awk '$2 != "autofs" { print; exit }' || true)
read -r mounted_target _ <<<"${mount_record}"
if [[ ${mounted_target:-} != "${PHOTO_MEDIA_MOUNTPOINT}" ]]; then
  echo "User data storage is not mounted at ${PHOTO_MEDIA_MOUNTPOINT}." >&2
  exit 1
fi

if [[ ! -d ${source_path} ]]; then
  echo "Backup source does not exist: ${source_path}" >&2
  exit 1
fi

resolved_mount=$(readlink -f -- "${PHOTO_MEDIA_MOUNTPOINT}")
resolved_source=$(readlink -f -- "${source_path}")
if [[ ${resolved_source} != "${resolved_mount}"/* ]]; then
  echo "Backup source must resolve inside PHOTO_MEDIA_MOUNTPOINT." >&2
  exit 1
fi

exec 9>/run/lock/raspberry-server-photo-backup.lock
if ! flock -n 9; then
  echo "Another user data backup is already running." >&2
  exit 75
fi

XDG_CACHE_HOME=${XDG_CACHE_HOME:-/var/cache/raspberry-server/photos}
install -d -m 0700 -o root -g root "${XDG_CACHE_HOME}"
export XDG_CACHE_HOME

timeout_value=${RESTIC_OPERATION_TIMEOUT:-5h}
if ! timeout --kill-after=5s 30s restic --no-cache --no-lock cat config >/dev/null 2>&1; then
  echo "User data repository is not readable." >&2
  exit 1
fi

# shellcheck source=scripts/read-stack-path.sh
source "${SCRIPT_DIR}/read-stack-path.sh"
data_dir=$(read_stack_value "${REPO_DIR}/.env" DATA_DIR)
compose=(docker compose --project-directory "${REPO_DIR}"
  -f "${REPO_DIR}/compose.yaml" -f "${REPO_DIR}/compose.media.yaml")
container=$("${compose[@]}" ps -q "${service}")
if [[ -z ${container} ]]; then
  echo "${app} is not running." >&2
  exit 1
fi
mount_template="{{range .Mounts}}{{if eq .Destination \"${container_data_dir}\"}}{{.Source}}{{end}}{{end}}"
if [[ $(docker inspect --format "${mount_template}" "${container}") != "${resolved_source}" ]]; then
  echo "Backup source does not match the live ${app} data mount." >&2
  exit 1
fi

dump_dir=${XDG_CACHE_HOME}/database-dumps
install -d -m 0700 -o root -g root "${dump_dir}"
dump_file=${dump_dir}/${app}.sql
nextcloud_maintenance=false
nextcloud_cron_stopped=false
occ=("${compose[@]}" exec -T --user www-data nextcloud php occ)
cleanup() {
  local result=$?
  if [[ ${nextcloud_maintenance} == true ]]; then
    "${occ[@]}" maintenance:mode --off || result=1
  fi
  if [[ ${nextcloud_cron_stopped} == true ]]; then
    "${compose[@]}" start nextcloud-cron || result=1
  fi
  rm -f -- "${dump_file}" || result=1
  exit "${result}"
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

paths=("${resolved_source}" "${marker}" "${dump_file}")
if [[ ${app} == nextcloud ]]; then
  test -r "${data_dir}/nextcloud/html/config/config.php"
  "${occ[@]}" status --output=json |
    jq -e '.installed and (.maintenance == false) and (.needsDbUpgrade == false)' >/dev/null
  nextcloud_maintenance=true
  "${occ[@]}" maintenance:mode --on
  if "${compose[@]}" ps --services --status running | grep -Fxq nextcloud-cron; then
    nextcloud_cron_stopped=true
    "${compose[@]}" stop nextcloud-cron
  fi
  for directory in config custom_apps themes; do
    path=${data_dir}/nextcloud/html/${directory}
    [[ ! -d ${path} ]] || paths+=("${path}")
  done
fi

# Take Immich's database dump before scanning the live library. Nextcloud's
# database and data files are copied while writes are paused.
"${compose[@]}" exec -T "${app}-postgres" pg_dump -U "${app}" "${app}" > "${dump_file}"
test -s "${dump_file}"
command=(restic backup --tag "${tag}" --group-by host,tags --one-file-system "${paths[@]}")
if [[ ${RESTIC_REPOSITORY} == rest:* ]]; then
  command=(python3 "${SCRIPT_DIR}/run-restic-backup.py" "${command[@]}")
fi
timeout --foreground --kill-after=30s "${timeout_value}" "${command[@]}"
echo "${app} user data and database snapshot completed."
