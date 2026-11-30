#!/usr/bin/env bash
set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

require_root
load_env
compose ps

printf '配置镜像：%s\n' "$VPN_PORTAL_IMAGE"
printf '公网地址：%s\n' "$PORTAL_ORIGIN"
printf '本机监听：127.0.0.1:%s\n' "$VPN_PORTAL_HOST_PORT"
printf '数据目录：%s/data\n' "$VPN_PORTAL_DATA_DIR"

if [[ -f $VPN_PORTAL_DATA_DIR/data/portal.sqlite ]]; then
  db_size=$(du -h "$VPN_PORTAL_DATA_DIR/data/portal.sqlite" | awk '{print $1}')
  printf 'SQLite 库：%s/data/portal.sqlite (%s)\n' "$VPN_PORTAL_DATA_DIR" "$db_size"
fi

for name in current-image previous-image last-backup; do
  [[ ! -f $VPN_PORTAL_DATA_DIR/state/$name ]] || printf '%s：%s\n' "$name" "$(cat "$VPN_PORTAL_DATA_DIR/state/$name")"
done
