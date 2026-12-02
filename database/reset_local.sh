#!/usr/bin/env bash
# Development helper: rebuild a LOCAL PostgreSQL database from the two SQL files.
# Usage: database/reset_local.sh [database_url]   (never point this at Supabase production)
set -euo pipefail
URL="${1:-postgresql://postgres:postgres@localhost:5432/quickserve}"
DIR="$(cd "$(dirname "$0")" && pwd)"
psql "$URL" -q -v ON_ERROR_STOP=1 -c "drop schema public cascade; create schema public;"
for f in 01_schema.sql 02_seed.sql; do psql "$URL" -q -v ON_ERROR_STOP=1 -f "$DIR/$f"; done
for f in "$DIR"/03_*.sql; do [ -e "$f" ] && psql "$URL" -q -v ON_ERROR_STOP=1 -f "$f"; done
echo "Database rebuilt: $URL"
