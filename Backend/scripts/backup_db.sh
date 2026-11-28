#!/usr/bin/env bash
# Usa las variables estándar de PostgreSQL y la clave pública de age.
set -euo pipefail
umask 077

if [[ $# -ne 1 || "$1" != *.dump.age ]]; then
    echo "Uso: bash scripts/backup_db.sh /ruta/segura/safe-AAAA-MM-DD.dump.age" >&2
    exit 2
fi
: "${PGDATABASE:?Define PGDATABASE con la base de origen}"
: "${AGE_RECIPIENT:?Define AGE_RECIPIENT con la clave pública de respaldo}"

archive=$1
if [[ -e "$archive" || -L "$archive" ]]; then
    echo "Ya existe un respaldo en la ruta indicada" >&2
    exit 1
fi
temp=$(mktemp -- "$(dirname -- "$archive")/.safe-backup.XXXXXX")
trap 'rm -f -- "$temp"' EXIT

pg_dump --format=custom --exclude-table-data=admin.auth_attempts --dbname "$PGDATABASE" |
    age --encrypt --recipient "$AGE_RECIPIENT" > "$temp"
if ! mv -n -- "$temp" "$archive" || [[ -e "$temp" ]]; then
    echo "No se pudo guardar el respaldo en la ruta indicada" >&2
    exit 1
fi
printf 'Respaldo cifrado guardado en %s\n' "$archive"
