#!/usr/bin/env bash
# Give every service in HUB_DB_SERVICES its own schema and login role.
# Safe to run again: it adds missing services and updates passwords, and drops nothing.
set -euo pipefail

: "${POSTGRES_USER:?}" "${POSTGRES_DB:?}" "${HUB_DB_SERVICES:?}"

# LEARN: kiểm tra đủ mọi biến trước khi sửa gì, để thiếu một biến không để lại DB nửa vời.
for svc in $HUB_DB_SERVICES; do
    # Tên service thành tên role và schema, nên chỉ nhận ký tự an toàn.
    if [[ ! "$svc" =~ ^[a-z][a-z0-9_]{0,30}$ ]]; then
        echo "provision-db: invalid service name: $svc" >&2
        exit 1
    fi
    password_var="HUB_DB_PASSWORD_${svc^^}"
    if [[ -z "${!password_var:-}" ]]; then
        echo "provision-db: $password_var is not set" >&2
        exit 1
    fi
done

run_psql() {
    psql -v ON_ERROR_STOP=1 --quiet --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" "$@"
}

# Mặc định mọi role đều connect được vào mọi database và dùng được schema public; thu hồi hết.
run_psql <<'SQL'
REVOKE ALL ON DATABASE :"DBNAME" FROM PUBLIC;
REVOKE ALL ON DATABASE postgres FROM PUBLIC;
REVOKE ALL ON DATABASE template1 FROM PUBLIC;
REVOKE ALL ON SCHEMA public FROM PUBLIC;
SQL

for svc in $HUB_DB_SERVICES; do
    # WATCH: mật khẩu đi qua env và \getenv, không qua tham số, để không lộ trong `ps`.
    # :'x' là literal, :"x" là identifier; psql tự quote nên mật khẩu chứa ' vẫn đúng.
    run_psql -v svc="$svc" -v role="${svc}_svc" -v password_var="HUB_DB_PASSWORD_${svc^^}" <<'SQL'
\getenv password :password_var
SELECT format('CREATE ROLE %I LOGIN', :'role')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'role') \gexec
ALTER ROLE :"role" WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD :'password';
CREATE SCHEMA IF NOT EXISTS :"svc" AUTHORIZATION :"role";
-- WATCH: schema tạo tay từ trước vẫn thuộc superuser; IF NOT EXISTS ở trên bỏ qua nó.
ALTER SCHEMA :"svc" OWNER TO :"role";
GRANT CONNECT ON DATABASE :"DBNAME" TO :"role";
ALTER ROLE :"role" IN DATABASE :"DBNAME" SET search_path = :"svc";
SQL
done
