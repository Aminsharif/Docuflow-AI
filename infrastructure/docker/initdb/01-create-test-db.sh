#!/bin/sh
set -eu

# Runs once when the PostgreSQL data volume is initialized.
if ! psql -tAc "SELECT 1 FROM pg_database WHERE datname = 'docuflow_test'" | grep -q 1; then
    psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
        CREATE DATABASE docuflow_test OWNER "$POSTGRES_USER";
EOSQL
fi
