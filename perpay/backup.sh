#!/usr/bin/env bash
set -euo pipefail
umask 077
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

require_root
require_commands docker tar
lock_operation
load_env
ensure_data_dirs

was_running=false
if [[ -n $(compose ps -q --status running app 2>/dev/null || true) ]]; then
  was_running=true
fi

restart_if_needed() {
  if [[ $was_running == true ]]; then
    compose start app backup >/dev/null 2>&1 || true
  fi
}
trap restart_if_needed EXIT

ts=$(date +%Y%m%d-%H%M%S)
suffix=$(od -An -N3 -tx1 /dev/urandom | tr -d ' \n')
archive_dir="$PERPAY_DATA_DIR/backups/ops-${ts}.${suffix}"
install -d -m 700 "$archive_dir"

if [[ $was_running == true ]]; then
  printf '暂停 PerPay 容器以确保 SQLite WAL 与主密钥一致备份...\n'
  compose stop app backup
fi

tar --numeric-owner -czf "$archive_dir/data.tar.gz" -C "$PERPAY_DATA_DIR/data" .
tar --numeric-owner -czf "$archive_dir/secrets.tar.gz" -C "$PERPAY_DATA_DIR/secrets" .
install -m 600 "$ENV_FILE" "$archive_dir/deployment.env"
install -m 644 "$OPS_DIR/docker-compose.yml" "$archive_dir/docker-compose.yml"
date -Iseconds > "$archive_dir/COMPLETE"
printf '%s\n' "$archive_dir" > "$PERPAY_DATA_DIR/state/last-backup"

if [[ $was_running == true ]]; then
  compose start app backup
  was_running=false
fi

printf 'PerPay 一致性备份完成（含 data 与 secrets 主密钥）：%s\n' "$archive_dir"
