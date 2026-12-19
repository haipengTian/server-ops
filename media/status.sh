#!/usr/bin/env bash
set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

require_root
load_env
compose ps

printf '\n配置概览：\n'
printf '  MoviePilot：%s | 127.0.0.1:%s | https://%s\n' "$MP_IMAGE" "$MP_HOST_PORT" "$MP_DOMAIN"
printf '  Emby      ：%s | 127.0.0.1:%s (302: %s) | https://%s\n' "$EMBY_IMAGE" "$EMBY_HOST_PORT" "$EMBY_302_HOST_PORT" "$EMBY_DOMAIN"
printf '  OpenList  ：%s | 127.0.0.1:%s | https://%s\n' "$OPENLIST_IMAGE" "$OPENLIST_HOST_PORT" "$OPENLIST_DOMAIN"
printf '  media-mcp ：server-ops/media-mcp:local | 127.0.0.1:%s | 内网 http://media-mcp:8080/mcp\n' "$MCP_HOST_PORT"
printf '  数据目录  ：%s\n' "$MEDIA_DATA_DIR"

if [[ -d $MEDIA_DATA_DIR ]]; then
  printf '\n磁盘占用：\n'
  du -sh "$MEDIA_DATA_DIR/moviepilot/config" "$MEDIA_DATA_DIR/emby/config" "$MEDIA_DATA_DIR/strm" 2>/dev/null || true
fi

ids=$(compose ps -q)
if [[ -n $ids ]]; then
  printf '\n实时资源占用：\n'
  # shellcheck disable=SC2086
  docker stats --no-stream --format 'table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.MemPerc}}' $ids
fi
