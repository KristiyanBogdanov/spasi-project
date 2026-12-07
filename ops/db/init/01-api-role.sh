#!/bin/sh
# Runs once, when the database volume is initialised. Creates the read-only login used by the API.
# Privileges are granted by the first migration; `sportatlas-etl db migrate` re-applies the password.
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
     -v api_password="${POSTGRES_API_PASSWORD:-change-me-api}" <<'SQL'
SELECT format('CREATE ROLE sportatlas_api LOGIN PASSWORD %L', :'api_password')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'sportatlas_api') \gexec
ALTER ROLE sportatlas_api SET default_transaction_read_only = on;
SQL
