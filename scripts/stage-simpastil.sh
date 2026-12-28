#!/usr/bin/env bash
# Produce a fresh upstream restore bundle, even if scheduled-backup ran hours ago.
set -euo pipefail
umask 077
stage=${1:?Usage: stage-simpastil.sh EMPTY_ABSOLUTE_DIRECTORY}
[[ $stage == /* && -d $stage && ! -L $stage && -z $(ls -A -- "$stage") ]] || exit 1
chmod 700 "$stage"
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../data/simpastil" && pwd -P)
cd "$root"
compose=(docker compose --env-file "$root/secret/compose.env")
"${compose[@]}" ps --services --status running | grep -Fxq postgres

# Keep the mounted Compose secrets outside the container's writable directory.
for name in compose.env revision database_url_{super,app,outbox} postgres_password \
    app_user_password outbox_user_password jwt_{private,public}.pem \
    totp_encryption_key delivery_payload_key; do
  [[ -s secret/$name && ! -L secret/$name ]] || { echo "Missing Simpastil $name" >&2; exit 1; }
done
# Even when the system backup runs as root, run Node as the deployment owner.
owner=$(stat -c '%u:%g' secret/compose.env)
install -d -m 0700 "$stage/export"
chown "$owner" "$stage/export"
# The backup image includes Node and pg_dump. Use the same writer as both
# upstream backup jobs, without starting dependencies or pruning local copies.
"${compose[@]}" run --rm --no-deps -T --user "$owner" \
  -v "$stage/export:/export" premigrate-backup node --input-type=module - <<'NODE'
import postgres from 'postgres';
import { readRuntimeEnvironment, loadDatabaseConfig } from './dist/config/app-config.js';
import { writeBackupBundle } from './dist/commands/premigrate-backup.js';

const databaseUrl = loadDatabaseConfig(readRuntimeEnvironment(), 'migrate').url;
const sql = postgres(databaseUrl, { max: 1, connect_timeout: 10 });
try {
  await writeBackupBundle(sql, {
    databaseUrl,
    roleGrantsSql: process.env.ROLE_GRANTS_SQL,
    crypto: {
      jwtPublicKey: '/run/secrets/jwt_public_key',
      totpKey: '/run/secrets/totp_encryption_key',
      outboxKey: '/run/secrets/delivery_payload_key',
      tlsCert: '/run/secrets/tls_cert',
    },
  }, '/export', 'bundle');
} finally {
  await sql.end();
}
NODE
(cd "$stage/export/bundle" && test -s database.dump && sha256sum -c checksums.sha256)
cp -a -- secret cert.pem "$stage/"