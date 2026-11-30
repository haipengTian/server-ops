#!/usr/bin/env bash
set -euo pipefail
umask 077
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

require_root
require_commands docker tar mktemp
lock_operation
load_env
ensure_data_dirs

was_running=false
if [[ -n $(compose ps -q --status running vpn-portal 2>/dev/null || true) ]]; then
  was_running=true
fi

restart_if_needed() {
  if [[ $was_running == true ]]; then
    compose start vpn-portal >/dev/null 2>&1 || true
  fi
}
trap restart_if_needed EXIT

ts=$(date +%Y%m%d-%H%M%S)
suffix=$(od -An -N3 -tx1 /dev/urandom | tr -d ' \n')
backup_dir="$VPN_PORTAL_DATA_DIR/backups/${ts}.${suffix}"
install -d -m 700 "$backup_dir"

if [[ $was_running == true ]]; then
  printf '暂停容器以保证 SQLite WAL 一致性备份...\n'
  compose stop vpn-portal
fi

tar --numeric-owner -czf "$backup_dir/data.tar.gz" -C "$VPN_PORTAL_DATA_DIR/data" .
install -m 600 "$ENV_FILE" "$backup_dir/deployment.env"
install -m 644 "$OPS_DIR/docker-compose.yml" "$backup_dir/docker-compose.yml"
date -Iseconds > "$backup_dir/COMPLETE"
printf '%s\n' "$backup_dir" > "$VPN_PORTAL_DATA_DIR/state/last-backup"

if [[ $was_running == true ]]; then
  compose start vpn-portal
  was_running=false
fi

printf '备份完成：%s\n' "$backup_dir"
