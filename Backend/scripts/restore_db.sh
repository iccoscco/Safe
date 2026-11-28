#!/usr/bin/env bash
# Restaura en una base nueva; conserva los permisos para los roles existentes en el destino.
set -euo pipefail

if [[ $# -ne 1 || ! -f "$1" ]]; then
    echo "Uso: bash scripts/restore_db.sh /ruta/segura/safe-AAAA-MM-DD.dump.age" >&2
    exit 2
fi
: "${PGDATABASE:?Define PGDATABASE con una base de recuperación vacía}"
: "${AGE_IDENTITY_FILE:?Define AGE_IDENTITY_FILE con la ruta de la clave privada de recuperación}"

objects=$(psql --no-psqlrc --tuples-only --no-align --set ON_ERROR_STOP=1 --dbname "$PGDATABASE" --command "
    SELECT EXISTS (
        SELECT 1 FROM pg_namespace
        WHERE nspname !~ '^pg_' AND nspname NOT IN ('information_schema', 'public')
        UNION ALL
        SELECT 1 FROM pg_depend
        WHERE refclassid = 'pg_namespace'::regclass AND refobjid = 'public'::regnamespace
    );
")
if [[ "$objects" != f ]]; then
    echo "El destino ya contiene objetos. Usa una base nueva para recuperar el respaldo." >&2
    exit 1
fi

age --decrypt --identity "$AGE_IDENTITY_FILE" "$1" > /dev/null
age --decrypt --identity "$AGE_IDENTITY_FILE" "$1" |
    pg_restore --single-transaction --exit-on-error --no-owner --dbname "$PGDATABASE"
printf 'Respaldo restaurado en %s\n' "$PGDATABASE"
