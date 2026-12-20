#!/usr/bin/env bash
set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

require_root
load_env
compose ps

printf '后端镜像：%s\n' "$ORBIT_SHOP_BACKEND_IMAGE"
printf '前端镜像：%s\n' "$ORBIT_SHOP_FRONTEND_IMAGE"
printf '公网地址：%s\n' "$ORBIT_SHOP_ORIGIN"
printf '本机监听：127.0.0.1:%s\n' "$ORBIT_SHOP_HOST_PORT"
printf '数据目录：%s\n' "$ORBIT_SHOP_DATA_DIR"

if command -v curl >/dev/null 2>&1; then
  health=$(curl --noproxy '*' --silent --max-time 5 "http://127.0.0.1:$ORBIT_SHOP_HOST_PORT/api/v1/health" || true)
  if [[ -n $health ]]; then
    printf '健康接口：%s\n' "$health"
  fi
fi

if [[ -d $ORBIT_SHOP_DATA_DIR/postgres ]]; then
  db_size=$(du -sh "$ORBIT_SHOP_DATA_DIR/postgres" | awk '{print $1}')
  printf '数据库盘：%s/postgres (%s)\n' "$ORBIT_SHOP_DATA_DIR" "$db_size"
fi

for name in current-backend-image current-frontend-image previous-backend-image previous-frontend-image last-backup; do
  [[ ! -f $ORBIT_SHOP_DATA_DIR/state/$name ]] || printf '%s：%s\n' "$name" "$(cat "$ORBIT_SHOP_DATA_DIR/state/$name")"
done
