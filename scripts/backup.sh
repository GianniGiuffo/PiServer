#!/usr/bin/env bash
set -euo pipefail

if [[ ${EUID} -ne 0 ]]; then
  echo "The backup reads root-owned state; run it through systemd or sudo." >&2
  exit 1
fi

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
REPO_DIR=$(cd -- "${SCRIPT_DIR}/.." && pwd)
BACKUP_ENV=/etc/raspberry-server/backup.env
STACK_ENV=${REPO_DIR}/.env
# shellcheck source=scripts/read-stack-path.sh
source "${SCRIPT_DIR}/read-stack-path.sh"

# Prevent a direct/manual run from overlapping the systemd service.
exec 9>/run/lock/raspberry-server-backup.lock
if ! flock -n 9; then
  echo "Another PiServer backup is already running." >&2
  exit 75
fi

BACKUP_STARTED_EPOCH=$(date +%s)
early_failure_status() {
  local exit_status=$?
  if (( exit_status != 0 )); then
    local duration=$(( $(date +%s) - BACKUP_STARTED_EPOCH ))
    bash "${SCRIPT_DIR}/refresh-backup-status.sh" failure "${duration}" ||
      echo "WARNING: failed to update Homepage backup status." >&2
  fi
}
trap early_failure_status EXIT

if [[ ! -r ${BACKUP_ENV} ]]; then
  echo "Missing ${BACKUP_ENV}; see docs/backup-and-restore.md." >&2
  exit 1
fi
if [[ ! -r ${STACK_ENV} ]]; then
  echo "Missing ${STACK_ENV}." >&2
  exit 1
fi

set -a
# This administrator-owned file may contain S3/SFTP credentials for Restic.
# shellcheck disable=SC1090
source "${BACKUP_ENV}"
set +a
umask 077

RESTIC_OPERATION_TIMEOUT=${RESTIC_OPERATION_TIMEOUT:-2h}
RESTIC_BACKUP_TAG=${RESTIC_BACKUP_TAG:-pi-server}
RESTIC_SKIP_RETENTION=${RESTIC_SKIP_RETENTION:-false}
JELLYFIN_FULL_BACKUP=${JELLYFIN_FULL_BACKUP:-false}
if [[ ${RESTIC_SKIP_RETENTION} != true && ${RESTIC_SKIP_RETENTION} != false ]]; then
  echo "RESTIC_SKIP_RETENTION must be true or false." >&2
  exit 1
fi
if [[ ${JELLYFIN_FULL_BACKUP} != true && ${JELLYFIN_FULL_BACKUP} != false ]]; then
  echo "JELLYFIN_FULL_BACKUP must be true or false." >&2
  exit 1
fi

# systemd does not define HOME for this service, so Restic otherwise disables
# its cache and makes prune substantially slower and more CPU intensive.
XDG_CACHE_HOME=${XDG_CACHE_HOME:-/var/cache/raspberry-server}
if [[ ${XDG_CACHE_HOME} != /* || ${XDG_CACHE_HOME} == "/" ]]; then
  echo "XDG_CACHE_HOME must be a non-root absolute path." >&2
  exit 1
fi
install -d -m 0700 -o root -g root "${XDG_CACHE_HOME}"
export XDG_CACHE_HOME

DATA_DIR=$(read_stack_value "${STACK_ENV}" DATA_DIR)
STAGING_DIR=$(read_stack_value "${STACK_ENV}" STAGING_DIR)
: "${RESTIC_REPOSITORY:?RESTIC_REPOSITORY is required in ${BACKUP_ENV}}"
: "${RESTIC_PASSWORD_FILE:?RESTIC_PASSWORD_FILE is required in ${BACKUP_ENV}}"

bash "${SCRIPT_DIR}/check-backup-target.sh"

# Once an existing local repository has been verified, persist an explicit
# disk identity marker for future stale/wrong-mount protection.
if [[ -n ${RESTIC_MOUNTPOINT:-} ]]; then
  touch "${RESTIC_MOUNTPOINT}/.piserver-restic-backup"
fi

mkdir -p "${STAGING_DIR}"
rm -f \
  "${STAGING_DIR}/onlyoffice.sql" \
  "${STAGING_DIR}/nextcloud.sql" \
  "${STAGING_DIR}/immich.sql" \
  "${STAGING_DIR}/n8n.sql"
BASE=(docker compose --project-directory "${REPO_DIR}" -f "${REPO_DIR}/compose.yaml")
MEDIA=("${BASE[@]}" -f "${REPO_DIR}/compose.media.yaml")
AUTOMATION=("${BASE[@]}" -f "${REPO_DIR}/compose.automation.yaml")

is_running() {
  local array_name=${1:?compose array is required}
  local service=${2:?service is required}
  local -n compose_ref=${array_name}
  "${compose_ref[@]}" ps --services --status running | grep -qx "${service}"
}

NEXTCLOUD_MAINTENANCE=false
N8N_STOPPED=false
IMMICH_STOPPED=false
JELLYFIN_STOPPED=false
KAPOWARR_STOPPED=false
KOMGA_STOPPED=false
OMNIBUS_STOPPED=false
OMNIBUS_ENGINE_STOPPED=false
OMNIBUS_REDIS_STOPPED=false
SEERR_STOPPED=false
RADARR_STOPPED=false
SONARR_STOPPED=false
PROWLARR_STOPPED=false
QBITTORRENT_STOPPED=false
STREAMINGCOMMUNITY_STOPPED=false
SEERR_BRIDGE_STOPPED=false
SEERR_FRONT_STOPPED=false
AURRAL_STOPPED=false
NAVIDROME_STOPPED=false
LIDARR_STOPPED=false
SLSKD_STOPPED=false
UPTIME_STOPPED=false
VAULTWARDEN_STOPPED=false
PIHOLE_STOPPED=false
STIRLING_STOPPED=false
PENPOT_RESUME=false
PENPOT_STAGED=false
ACTUAL_STAGE=
SIMPASTIL_STAGE=
PENPOT_STAGE=${STAGING_DIR}/penpot
BACKUP_COMPLETED=false

cleanup() {
  local exit_status=$?
  local media_can_restart=true
  if [[ -n ${SIMPASTIL_STAGE} ]]; then
    rm -rf -- "${SIMPASTIL_STAGE}" || echo "WARNING: failed to clean Simpastil staging." >&2
  fi
  if [[ -n ${ACTUAL_STAGE} ]]; then
    rm -rf -- "${ACTUAL_STAGE}" || echo "WARNING: failed to clean Actual staging." >&2
  fi
  if [[ ${PENPOT_RESUME} == true ]]; then
    "${BASE[@]}" start penpot-backend || echo "WARNING: Penpot needs a manual restart." >&2
  fi
  if [[ ${PENPOT_STAGED} == true ]]; then
    rm -rf -- "${PENPOT_STAGE}" || echo "WARNING: failed to clean Penpot staging." >&2
  fi
  if [[ ${NEXTCLOUD_MAINTENANCE} == true ||
        ${IMMICH_STOPPED} == true ||
        ${JELLYFIN_STOPPED} == true ||
        ${KAPOWARR_STOPPED} == true ||
        ${KOMGA_STOPPED} == true ||
        ${OMNIBUS_STOPPED} == true ||
        ${OMNIBUS_ENGINE_STOPPED} == true ||
        ${OMNIBUS_REDIS_STOPPED} == true ||
        ${SEERR_STOPPED} == true ||
        ${RADARR_STOPPED} == true ||
        ${SONARR_STOPPED} == true ||
        ${PROWLARR_STOPPED} == true ||
        ${QBITTORRENT_STOPPED} == true ||
        ${STREAMINGCOMMUNITY_STOPPED} == true ||
        ${SEERR_BRIDGE_STOPPED} == true ||
        ${SEERR_FRONT_STOPPED} == true ||
        ${AURRAL_STOPPED} == true ||
        ${NAVIDROME_STOPPED} == true ||
        ${LIDARR_STOPPED} == true ||
        ${SLSKD_STOPPED} == true ]]; then
    if ! bash "${SCRIPT_DIR}/check-media-mount.sh"; then
      echo "WARNING: media mount failed validation; media services remain stopped." >&2
      media_can_restart=false
    fi
  fi
  if [[ ${PIHOLE_STOPPED} == true ]]; then
    "${BASE[@]}" start pihole || true
  fi
  if [[ ${STIRLING_STOPPED} == true ]]; then
    "${BASE[@]}" start stirling-pdf || true
  fi
  if [[ ${VAULTWARDEN_STOPPED} == true ]]; then
    "${BASE[@]}" start vaultwarden || true
  fi
  if [[ ${UPTIME_STOPPED} == true ]]; then
    "${BASE[@]}" start uptime-kuma || true
  fi
  if [[ ${JELLYFIN_STOPPED} == true && ${media_can_restart} == true ]]; then
    "${MEDIA[@]}" start jellyfin || true
  fi
  if [[ ${KAPOWARR_STOPPED} == true && ${media_can_restart} == true ]]; then
    "${MEDIA[@]}" start kapowarr || true
  fi
  if [[ ${KOMGA_STOPPED} == true && ${media_can_restart} == true ]]; then
    "${MEDIA[@]}" start komga || true
  fi
  if [[ ${OMNIBUS_REDIS_STOPPED} == true && ${media_can_restart} == true ]]; then
    "${MEDIA[@]}" start omnibus-redis || true
  fi
  if [[ ${OMNIBUS_ENGINE_STOPPED} == true && ${media_can_restart} == true ]]; then
    "${MEDIA[@]}" start omnibus-engine || true
  fi
  if [[ ${OMNIBUS_STOPPED} == true && ${media_can_restart} == true ]]; then
    "${MEDIA[@]}" start omnibus || true
  fi
  if [[ ${QBITTORRENT_STOPPED} == true && ${media_can_restart} == true ]]; then
    "${MEDIA[@]}" start qbittorrent || true
  fi
  if [[ ${RADARR_STOPPED} == true && ${media_can_restart} == true ]]; then
    "${MEDIA[@]}" start radarr || true
  fi
  if [[ ${SONARR_STOPPED} == true && ${media_can_restart} == true ]]; then
    "${MEDIA[@]}" start sonarr || true
  fi
  if [[ ${PROWLARR_STOPPED} == true && ${media_can_restart} == true ]]; then
    "${MEDIA[@]}" start prowlarr || true
  fi
  if [[ ${SEERR_STOPPED} == true && ${media_can_restart} == true ]]; then
    "${MEDIA[@]}" start seerr || true
  fi
  if [[ ${STREAMINGCOMMUNITY_STOPPED} == true && ${media_can_restart} == true ]]; then
    "${MEDIA[@]}" start streamingcommunity || true
  fi
  if [[ ${SEERR_BRIDGE_STOPPED} == true && ${media_can_restart} == true ]]; then
    "${MEDIA[@]}" start seerr-streamingcommunity-bridge || true
  fi
  if [[ ${SEERR_FRONT_STOPPED} == true && ${media_can_restart} == true ]]; then
    "${MEDIA[@]}" start seerr-front || true
  fi
  if [[ ${IMMICH_STOPPED} == true && ${media_can_restart} == true ]]; then
    "${MEDIA[@]}" start immich-server || true
  fi
  if [[ ${SLSKD_STOPPED} == true && ${media_can_restart} == true ]]; then
    "${MEDIA[@]}" start slskd || true
  fi
  if [[ ${LIDARR_STOPPED} == true && ${media_can_restart} == true ]]; then
    "${MEDIA[@]}" start lidarr || true
  fi
  if [[ ${NAVIDROME_STOPPED} == true && ${media_can_restart} == true ]]; then
    "${MEDIA[@]}" start navidrome || true
  fi
  if [[ ${AURRAL_STOPPED} == true && ${media_can_restart} == true ]]; then
    "${MEDIA[@]}" start aurral || true
  fi
  if [[ ${N8N_STOPPED} == true ]]; then
    "${AUTOMATION[@]}" start n8n || true
  fi
  if [[ ${NEXTCLOUD_MAINTENANCE} == true && ${media_can_restart} == true ]]; then
    "${MEDIA[@]}" exec -T --user www-data nextcloud \
      php occ maintenance:mode --off || true
  fi
  local duration
  duration=$(( $(date +%s) - BACKUP_STARTED_EPOCH ))
  if [[ ${BACKUP_COMPLETED} == true && ${exit_status} -eq 0 ]]; then
    bash "${SCRIPT_DIR}/refresh-backup-status.sh" success "${duration}" ||
      echo "WARNING: failed to update Homepage backup status." >&2
  else
    bash "${SCRIPT_DIR}/refresh-backup-status.sh" failure "${duration}" ||
      echo "WARNING: failed to update Homepage backup status." >&2
  fi
}
trap cleanup EXIT

# Fail before pausing other services if the installed sync server cannot be saved.
if [[ -d ${REPO_DIR}/data/simpastil ]]; then
  SIMPASTIL_STAGE=$(mktemp -d "${STAGING_DIR}/simpastil.XXXXXXXX")
  bash "${SCRIPT_DIR}/stage-simpastil.sh" "${SIMPASTIL_STAGE}"
fi

# STAGING_DIR is already included in BACKUP_PATHS. Use a private, fresh copy.
ACTUAL_STAGE=$(mktemp -d "${STAGING_DIR}/actual.XXXXXXXX")
bash "${SCRIPT_DIR}/stage-actual-budget.sh" "${ACTUAL_STAGE}"

# Keep the logical database and the filesystem objects at the same point in
# time. Resume the backend before the network transfer or other backup work.
if [[ -d ${DATA_DIR}/penpot ]]; then
  PENPOT_STAGED=true
  install -d -m 0700 "${PENPOT_STAGE}" "${PENPOT_STAGE}/assets"
  if is_running BASE penpot-backend; then
    PENPOT_RESUME=true
    "${BASE[@]}" stop penpot-backend
  fi
  "${BASE[@]}" exec -T penpot-postgres pg_dump -Fc -U penpot -d penpot \
    > "${PENPOT_STAGE}/penpot.dump"
  rsync -aHAX --numeric-ids --delete -- \
    "${DATA_DIR}/penpot/assets/" "${PENPOT_STAGE}/assets/"
  if [[ ${PENPOT_RESUME} == true ]]; then
    "${BASE[@]}" start penpot-backend
    PENPOT_RESUME=false
  fi
fi

# SQL databases are dumped after their application writer is quiesced. Raw
# PostgreSQL directories are never copied while running.
# ONLYOFFICE versions with bundled PostgreSQL store collaboration state there.
# Community versions with in-process state have no SQL database to dump.
if is_running BASE onlyoffice; then
  ONLYOFFICE_DUMP_TOOL=$("${BASE[@]}" exec -T onlyoffice sh -c 'command -v pg_dump || true')
  if [[ -n ${ONLYOFFICE_DUMP_TOOL} ]]; then
    "${BASE[@]}" exec -T --user postgres onlyoffice \
      pg_dump --no-acl onlyoffice > "${STAGING_DIR}/onlyoffice.sql"
  else
    echo "ONLYOFFICE has no bundled PostgreSQL; skipping the collaboration database dump."
  fi
else
  echo "WARNING: ONLYOFFICE is not running; this snapshot has no new ONLYOFFICE dump." >&2
fi
if is_running AUTOMATION n8n; then
  "${AUTOMATION[@]}" stop n8n
  N8N_STOPPED=true
fi
if is_running AUTOMATION n8n-postgres; then
  "${AUTOMATION[@]}" exec -T n8n-postgres pg_dump -U n8n n8n \
    > "${STAGING_DIR}/n8n.sql"
else
  echo "WARNING: n8n-postgres is not running; this snapshot has no new n8n dump." >&2
fi

if is_running MEDIA nextcloud; then
  "${MEDIA[@]}" exec -T --user www-data nextcloud \
    php occ maintenance:mode --on
  NEXTCLOUD_MAINTENANCE=true
fi
if is_running MEDIA nextcloud-postgres; then
  "${MEDIA[@]}" exec -T nextcloud-postgres \
    pg_dump -U nextcloud nextcloud > "${STAGING_DIR}/nextcloud.sql"
else
  echo "WARNING: nextcloud-postgres is not running; this snapshot has no new Nextcloud dump." >&2
fi
if [[ ${NEXTCLOUD_MAINTENANCE} == true ]]; then
  # The consistent database dump is complete. Keeping Nextcloud in maintenance
  # mode during the unrelated Restic transfer makes active Text sessions lose
  # their connection for the full backup duration.
  "${MEDIA[@]}" exec -T --user www-data nextcloud \
    php occ maintenance:mode --off
  NEXTCLOUD_MAINTENANCE=false
fi

if is_running MEDIA immich-server; then
  "${MEDIA[@]}" stop immich-server
  IMMICH_STOPPED=true
fi
if is_running MEDIA immich-postgres; then
  "${MEDIA[@]}" exec -T immich-postgres \
    pg_dump -U immich immich > "${STAGING_DIR}/immich.sql"
else
  echo "WARNING: immich-postgres is not running; this snapshot has no new Immich dump." >&2
fi
if [[ ${IMMICH_STOPPED} == true ]]; then
  # Immich assets are immutable once stored, and the live photo backup runs
  # separately. Resume uploads immediately after the consistent database dump
  # instead of keeping the application down during the state transfer.
  "${MEDIA[@]}" start immich-server
  IMMICH_STOPPED=false
fi

# SQLite-backed services are stopped briefly so their database and WAL files
# belong to the same point in time.
if is_running MEDIA omnibus; then
  "${MEDIA[@]}" stop omnibus
  OMNIBUS_STOPPED=true
fi
if is_running MEDIA omnibus-engine; then
  "${MEDIA[@]}" stop omnibus-engine
  OMNIBUS_ENGINE_STOPPED=true
fi
if is_running MEDIA omnibus-redis; then
  "${MEDIA[@]}" stop omnibus-redis
  OMNIBUS_REDIS_STOPPED=true
fi
if is_running MEDIA komga; then
  "${MEDIA[@]}" stop komga
  KOMGA_STOPPED=true
fi
if is_running MEDIA kapowarr; then
  "${MEDIA[@]}" stop kapowarr
  KAPOWARR_STOPPED=true
fi
if is_running BASE stirling-pdf; then
  "${BASE[@]}" stop stirling-pdf
  STIRLING_STOPPED=true
fi
if is_running MEDIA prowlarr; then
  "${MEDIA[@]}" stop prowlarr
  PROWLARR_STOPPED=true
fi
if is_running MEDIA sonarr; then
  "${MEDIA[@]}" stop sonarr
  SONARR_STOPPED=true
fi
if is_running MEDIA radarr; then
  "${MEDIA[@]}" stop radarr
  RADARR_STOPPED=true
fi
if is_running MEDIA qbittorrent; then
  "${MEDIA[@]}" stop qbittorrent
  QBITTORRENT_STOPPED=true
fi
if is_running MEDIA aurral; then
  "${MEDIA[@]}" stop aurral
  AURRAL_STOPPED=true
fi
if is_running MEDIA navidrome; then
  "${MEDIA[@]}" stop navidrome
  NAVIDROME_STOPPED=true
fi
if is_running MEDIA lidarr; then
  "${MEDIA[@]}" stop lidarr
  LIDARR_STOPPED=true
fi
if is_running MEDIA slskd; then
  "${MEDIA[@]}" stop slskd
  SLSKD_STOPPED=true
fi
if is_running MEDIA seerr-front; then
  "${MEDIA[@]}" stop seerr-front
  SEERR_FRONT_STOPPED=true
fi
if is_running MEDIA seerr-streamingcommunity-bridge; then
  "${MEDIA[@]}" stop seerr-streamingcommunity-bridge
  SEERR_BRIDGE_STOPPED=true
fi
if is_running MEDIA streamingcommunity; then
  "${MEDIA[@]}" stop streamingcommunity
  STREAMINGCOMMUNITY_STOPPED=true
fi
if is_running MEDIA seerr; then
  "${MEDIA[@]}" stop seerr
  SEERR_STOPPED=true
fi
if is_running MEDIA jellyfin; then
  "${MEDIA[@]}" stop jellyfin
  JELLYFIN_STOPPED=true
fi
if is_running BASE uptime-kuma; then
  "${BASE[@]}" stop uptime-kuma
  UPTIME_STOPPED=true
fi
if is_running BASE vaultwarden; then
  "${BASE[@]}" stop vaultwarden
  VAULTWARDEN_STOPPED=true
fi
if is_running BASE pihole; then
  "${BASE[@]}" stop pihole
  PIHOLE_STOPPED=true
fi

# User files and reproducible caches are intentionally excluded. In particular,
# nothing below MEDIA_DIR, Nextcloud data, Immich photos/videos, Jellyfin media,
# thumbnails or transcodes enters this repository.
BACKUP_PATHS=(
  "${REPO_DIR}/.env"
  "${DATA_DIR}/pihole"
  "${DATA_DIR}/vaultwarden"
  "${DATA_DIR}/caddy"
  "${DATA_DIR}/uptime-kuma"
  "${STAGING_DIR}"
  "/etc/raspberry-server"
)
# The self-hosted relay's seed is needed to preserve its pairing identity.
if altersend_relay_data=$(docker volume inspect --format '{{.Mountpoint}}' piserver-altersend_relay-data 2>/dev/null) &&
  [[ ${altersend_relay_data} == /* && -s ${altersend_relay_data}/seed.hex ]]; then
  BACKUP_PATHS+=("${altersend_relay_data}")
  if [[ -f ${REPO_DIR}/config/direct-access/altersend/.env ]]; then
    BACKUP_PATHS+=("${REPO_DIR}/config/direct-access/altersend/.env")
  fi
fi
if [[ ${PENPOT_STAGED} == true ]]; then
  BACKUP_PATHS+=(
    "${REPO_DIR}/compose.yaml"
    "${REPO_DIR}/Caddyfile"
    "${SCRIPT_DIR}/configure-tailscale-serve.sh"
  )
fi

# Cockpit is installed on the host; keep its local auth/proxy/socket settings.
for cockpit_config in \
  /etc/cockpit /etc/systemd/system/cockpit.socket.d \
  /etc/apt/sources.list.d/piserver-cockpit-backports.list; do
  [[ -e ${cockpit_config} ]] && BACKUP_PATHS+=("${cockpit_config}")
done

if [[ -e ${DATA_DIR}/jellyfin/config ]]; then
  BACKUP_PATHS+=("${DATA_DIR}/jellyfin/config")
fi
if [[ -e ${DATA_DIR}/kapowarr ]]; then
  BACKUP_PATHS+=("${DATA_DIR}/kapowarr")
fi
if [[ -e ${DATA_DIR}/komga ]]; then
  BACKUP_PATHS+=("${DATA_DIR}/komga")
fi
if [[ -e ${DATA_DIR}/omnibus ]]; then
  BACKUP_PATHS+=("${DATA_DIR}/omnibus")
fi
for nextcloud_path in \
  "${DATA_DIR}/nextcloud/html/config" \
  "${DATA_DIR}/nextcloud/html/custom_apps" \
  "${DATA_DIR}/nextcloud/html/themes"; do
  [[ -e ${nextcloud_path} ]] && BACKUP_PATHS+=("${nextcloud_path}")
done
if [[ -e ${DATA_DIR}/n8n/n8n ]]; then
  BACKUP_PATHS+=("${DATA_DIR}/n8n/n8n")
fi
if [[ -e ${DATA_DIR}/streamingcommunity ]]; then
  BACKUP_PATHS+=("${DATA_DIR}/streamingcommunity")
fi
if [[ -e ${DATA_DIR}/seerr-streamingcommunity-bridge ]]; then
  BACKUP_PATHS+=("${DATA_DIR}/seerr-streamingcommunity-bridge")
fi
if [[ -e ${DATA_DIR}/seerr ]]; then
  BACKUP_PATHS+=("${DATA_DIR}/seerr")
fi
for video_automation_state_path in \
  "${DATA_DIR}/radarr" \
  "${DATA_DIR}/sonarr" \
  "${DATA_DIR}/prowlarr" \
  "${DATA_DIR}/qbittorrent"; do
  [[ -e ${video_automation_state_path} ]] && BACKUP_PATHS+=("${video_automation_state_path}")
done
for music_state_path in \
  "${DATA_DIR}/aurral" \
  "${DATA_DIR}/lidarr" \
  "${DATA_DIR}/slskd" \
  "${DATA_DIR}/navidrome"; do
  [[ -e ${music_state_path} ]] && BACKUP_PATHS+=("${music_state_path}")
done

for document_state_path in \
  "${DATA_DIR}/stirling-pdf/configs" \
  "${DATA_DIR}/onlyoffice/data"; do
  [[ -e ${document_state_path} ]] && BACKUP_PATHS+=("${document_state_path}")
done
# Pipeline definitions can contain credentials. Processed documents, queues
# and output are user files and are excluded along with the PDF tool's cache.
if [[ -e ${DATA_DIR}/stirling-pdf/pipeline/defaultWebUIConfigs ]]; then
  BACKUP_PATHS+=("${DATA_DIR}/stirling-pdf/pipeline/defaultWebUIConfigs")
fi

RESTIC_EXCLUDES=(
  --exclude "${DATA_DIR}/omnibus/config/logs"
  --exclude "${DATA_DIR}/omnibus/config/cache"
  --exclude "${DATA_DIR}/omnibus/config/backups"
  --exclude "${DATA_DIR}/komga/logs"
  --exclude "${DATA_DIR}/stirling-pdf/configs/heap_dumps"
  --exclude "${DATA_DIR}/stirling-pdf/configs/cache"
  --exclude "${DATA_DIR}/jellyfin/config/log"
  --exclude "${DATA_DIR}/jellyfin/config/transcodes"
  --exclude "${DATA_DIR}/aurral/cache"
  --exclude "${DATA_DIR}/aurral/image-cache"
  --exclude "${DATA_DIR}/aurral/_staging"
  --exclude "${DATA_DIR}/lidarr/logs"
  --exclude "${DATA_DIR}/lidarr/MediaCover"
  --exclude "${DATA_DIR}/slskd/logs"
  --exclude "${DATA_DIR}/radarr/logs"
  --exclude "${DATA_DIR}/radarr/MediaCover"
  --exclude "${DATA_DIR}/sonarr/logs"
  --exclude "${DATA_DIR}/sonarr/MediaCover"
  --exclude "${DATA_DIR}/prowlarr/logs"
  --exclude "${DATA_DIR}/qbittorrent/qBittorrent/logs"
)
if [[ ${JELLYFIN_FULL_BACKUP} == false ]]; then
  RESTIC_EXCLUDES+=(--exclude "${DATA_DIR}/jellyfin/config/metadata")
fi

if [[ -n ${RESTIC_MOUNTPOINT:-} ]]; then
  # This repository is on a disk attached only to this host. Clear locks left
  # by an interrupted process after systemd confirms no other run is active.
  timeout --foreground --kill-after=1m 10m restic unlock
fi
backup_command=(restic backup --tag "${RESTIC_BACKUP_TAG}"
  "${RESTIC_EXCLUDES[@]}" "${BACKUP_PATHS[@]}")
if [[ ${RESTIC_REPOSITORY} == rest:* ]]; then
  backup_command=(python3 "${SCRIPT_DIR}/run-restic-backup.py" "${backup_command[@]}")
fi
timeout --foreground --kill-after=30s "${RESTIC_OPERATION_TIMEOUT}" \
  "${backup_command[@]}"

# A remote append-only Rest Server deliberately refuses forget/prune. In that
# layout retention is performed locally by the protected rack-pi administrator.
if [[ ${RESTIC_SKIP_RETENTION} == true ]]; then
  echo "Retention delegated to the repository host."
elif [[ ${RESTIC_SKIP_RETENTION} == false ]]; then
  timeout --foreground --kill-after=5m "${RESTIC_OPERATION_TIMEOUT}" \
    restic forget --prune --tag "${RESTIC_BACKUP_TAG}" \
    --keep-daily 7 --keep-weekly 4 --keep-monthly 12
fi

rm -f \
  "${STAGING_DIR}/nextcloud.sql" \
  "${STAGING_DIR}/immich.sql" \
  "${STAGING_DIR}/n8n.sql"
BACKUP_COMPLETED=true
echo "Encrypted configuration and database backup completed."
