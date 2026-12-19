#!/usr/bin/env bash
set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

require_root
load_env
check_docker
verify_http

mp_state=$(compose ps --format '{{.State}}' moviepilot 2>/dev/null || true)
emby_state=$(compose ps --format '{{.State}}' emby 2>/dev/null || true)
ol_state=$(compose ps --format '{{.State}}' openlist 2>/dev/null || true)
mcp_state=$(compose ps --format '{{.State}}' media-mcp 2>/dev/null || true)
[[ $mp_state == running ]] || die "MoviePilot 容器状态异常：${mp_state:-未运行}"
[[ $emby_state == running ]] || die "Emby 容器状态异常：${emby_state:-未运行}"
[[ $ol_state == running ]] || die "OpenList 容器状态异常：${ol_state:-未运行}"
[[ $mcp_state == running ]] || die "media-mcp 容器状态异常：${mcp_state:-未运行}"

strm_count=$(find "$MEDIA_DATA_DIR/strm" -type f -name '*.strm' 2>/dev/null | wc -l)
printf '检查通过：\n'
printf '  MoviePilot：running（http://127.0.0.1:%s -> https://%s）\n' "$MP_HOST_PORT" "$MP_DOMAIN"
printf '  Emby      ：running（http://127.0.0.1:%s -> https://%s，302 端口：%s）\n' "$EMBY_HOST_PORT" "$EMBY_DOMAIN" "$EMBY_302_HOST_PORT"
printf '  OpenList  ：running（http://127.0.0.1:%s -> https://%s）\n' "$OPENLIST_HOST_PORT" "$OPENLIST_DOMAIN"
printf '  media-mcp ：running（http://127.0.0.1:%s/health，内网 MCP：http://media-mcp:8080/mcp）\n' "$MCP_HOST_PORT"
printf '  STRM 文件 ：%s 个（%s/strm）\n' "$strm_count" "$MEDIA_DATA_DIR"
