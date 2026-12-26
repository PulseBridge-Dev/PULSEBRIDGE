#!/usr/bin/env bash
set -euo pipefail
umask 077
db=${PB_BACKUP_DATABASE:?Missing database name}
recipient=${PB_BACKUP_RECIPIENT:?Missing age public recipient}
[[ "$db" =~ ^[A-Za-z0-9_-]{1,63}$ && "$db" != admin && "$db" != local && "$db" != config ]]
[[ "$recipient" =~ ^age1[a-z0-9]+$ ]]
test -r /run/secrets/mongo-config
test -w /archives
mkdir -p "/archives/$db"
cd "/archives/$db"
tmp=''
trap 'if [[ -n "$tmp" ]]; then rm -f -- "$tmp"; fi' EXIT
while true; do
  name="pulsebridge-$(date -u +%Y%m%dT%H%M%SZ).archive.gz.age"
  tmp=$(mktemp .partial.XXXXXXXX)
  if timeout 2h mongodump --config=/run/secrets/mongo-config --quiet --db="$db" --archive --gzip \
      2>/dev/null | age -r "$recipient" > "$tmp" && test -s "$tmp"; then
    mv -- "$tmp" "$name"
    tmp=''
    printf '{"event":"backup.completed","file":"%s"}\n' "$name"
    # Retain the newest 14 successful dumps, even after an extended outage.
    mapfile -t archives < <(find . -maxdepth 1 -type f -name 'pulsebridge-????????T??????Z.archive.gz.age' | sort -r)
    for old in "${archives[@]:14}"; do rm -- "$old"; done
    if [[ ${1:-} == once ]]; then exit 0; fi
    sleep 86400
  else
    printf '{"event":"backup.failed"}\n' >&2
    rm -f -- "$tmp"
    tmp=''
    if [[ ${1:-} == once ]]; then exit 1; fi
    sleep 900
  fi
done
