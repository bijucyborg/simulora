#!/bin/sh
# Write a database backup to backups/. Run before every upgrade.
set -eu
cd "$(dirname "$0")/.."
umask 077
mkdir -p backups
file="backups/simulora-$(date +%Y%m%d-%H%M%S).dump"
docker compose exec -T postgres pg_dump -U simulora -Fc simulora > "$file.part"
mv "$file.part" "$file"
echo "$file"
