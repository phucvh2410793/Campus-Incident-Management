#!/bin/sh
set -eu
umask 077

usage() {
    echo 'Usage: snapshot.sh backup|restore SNAPSHOT_ID' >&2
    exit 2
}

[ "$#" -eq 2 ] || usage
case "$2" in
    ''|*[!a-zA-Z0-9_-]*) usage ;;
esac

snapshot="/backups/$2"
case "$1" in
    backup)
        [ ! -e "$snapshot" ] || { echo 'Snapshot already exists' >&2; exit 1; }
        staging=$(mktemp -d /backups/.incomplete-XXXXXXXX)
        cd "$staging"
        pg_dump --format=custom --no-owner --no-acl --file=database.dump
        for volume in evidence n8n gateway; do
            tar -C "/snapshot/$volume" -czf "$volume.tar.gz" .
        done
        sha256sum database.dump evidence.tar.gz n8n.tar.gz gateway.tar.gz > SHA256SUMS
        cd /backups
        mv -T "$staging" "$snapshot"
        printf 'Snapshot saved: %s\n' "$2"
        ;;
    restore)
        cd "$snapshot"
        sha256sum -c SHA256SUMS
        pg_restore --list database.dump >/dev/null
        tables=$(psql -At -v ON_ERROR_STOP=1 -c \
            "SELECT count(*) FROM pg_catalog.pg_tables WHERE schemaname NOT IN ('pg_catalog','information_schema')")
        [ "$tables" = 0 ] || { echo 'Restore requires an empty application database' >&2; exit 1; }
        for volume in evidence n8n gateway; do
            [ -z "$(ls -A "/snapshot/$volume")" ] || {
                echo "Restore requires an empty $volume volume" >&2; exit 1;
            }
            tar -tzf "$volume.tar.gz" >/dev/null
        done
        pg_restore --exit-on-error --single-transaction --no-owner --no-acl --dbname="$PGDATABASE" database.dump
        psql -v ON_ERROR_STOP=1 -c 'UPDATE user_sessions SET revoked_at = CURRENT_TIMESTAMP WHERE revoked_at IS NULL'
        for volume in evidence n8n gateway; do
            tar -C "/snapshot/$volume" -xzf "$volume.tar.gz"
        done
        printf 'Snapshot restored: %s\n' "$2"
        ;;
    *) usage ;;
esac
