#!/bin/sh
# Temporal setup, run by the `temporal-admin-tools` image (no bash there: POSIX sh only).
#   setup-schema.sh schema      create or upgrade the tables of both databases (before the server)
#   setup-schema.sh namespace   wait for the server, then create the `hub` namespace if missing
# Safe to run again: setup-schema at 0.0 and update-schema skip what is already there.
# temporal-sql-tool reads SQL_PLUGIN, SQL_HOST, SQL_PORT, SQL_USER, SQL_PASSWORD from the env;
# the temporal CLI reads TEMPORAL_ADDRESS.
set -eu

SCHEMA_ROOT=/etc/temporal/schema/postgresql/v12
NAMESPACE=hub
RETENTION=7d
WAIT_SECONDS=120
POLL_SECONDS=2

setup_schema() {
    : "${SQL_PLUGIN:?}" "${SQL_HOST:?}" "${SQL_USER:?}" "${SQL_PASSWORD:?}"
    # LEARN: setup-schema -v 0.0 chỉ tạo bảng schema_version; update-schema mới chạy các bản
    # migration trong versioned/ tới bản mới nhất, nên chạy lại sau khi nâng image là đủ.
    temporal-sql-tool --db temporal setup-schema -v 0.0
    temporal-sql-tool --db temporal update-schema -d "$SCHEMA_ROOT/temporal/versioned"
    temporal-sql-tool --db temporal_visibility setup-schema -v 0.0
    temporal-sql-tool --db temporal_visibility update-schema -d "$SCHEMA_ROOT/visibility/versioned"
}

wait_for_server() {
    : "${TEMPORAL_ADDRESS:?}"
    waited=0
    until temporal operator cluster health >/dev/null 2>&1; do
        if [ "$waited" -ge "$WAIT_SECONDS" ]; then
            echo "setup-schema: Temporal at $TEMPORAL_ADDRESS not healthy after ${WAIT_SECONDS}s" >&2
            exit 1
        fi
        sleep "$POLL_SECONDS"
        waited=$((waited + POLL_SECONDS))
    done
}

create_namespace() {
    wait_for_server
    if temporal operator namespace describe --namespace "$NAMESPACE" >/dev/null 2>&1; then
        echo "setup-schema: namespace $NAMESPACE already exists"
        return
    fi
    temporal operator namespace create --namespace "$NAMESPACE" --retention "$RETENTION"
}

case "${1:-}" in
    schema) setup_schema ;;
    namespace) create_namespace ;;
    *)
        echo "usage: setup-schema.sh schema|namespace" >&2
        exit 2
        ;;
esac
