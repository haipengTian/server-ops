#!/usr/bin/env bash
set -euo pipefail
umask 077
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

require_root
lock_operation
load_env
check_docker
require_commands tar

[[ -d $MEDIA_DATA_DIR/moviepilot/config && -d $MEDIA_DATA_DIR/emby/config && -d $MEDIA_DATA_DIR/strm ]] ||
  die '媒体数据目录不完整，无法备份'

running=$(compose ps --status running -q)
resume() {
  local status=$?
  trap - EXIT
  if [[ -n $running ]]; then
    if ! compose up -d --no-recreate --pull never || ! wait_ready; then
      printf '备份后恢复服务失败，请检查 media 容器。\n' >&2
      status=1
    fi
  fi
  exit "$status"
}
trap resume EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

[[ -z $running ]] || compose stop

mkdir -p "$MEDIA_DATA_DIR/backups"
chmod 700 "$MEDIA_DATA_DIR/backups"
backup=$(mktemp -d "$MEDIA_DATA_DIR/backups/$(date -u +%Y%m%dT%H%M%SZ).XXXXXX")

# 跳过浏览器内核缓存 moviepilot/core，仅备份配置、数据库、MCP 订阅与 .strm 文件
mkdir -p "$MEDIA_DATA_DIR/mcp" "$MEDIA_DATA_DIR/openlist"
tar --numeric-owner -czf "$backup/data.tar.gz" -C "$MEDIA_DATA_DIR" \
  moviepilot/config emby/config openlist mcp strm
tar -tzf "$backup/data.tar.gz" >/dev/null

install -m 600 "$ENV_FILE" "$backup/deployment.env"
install -m 644 "$OPS_DIR/docker-compose.yml" "$backup/docker-compose.yml"
date -Iseconds > "$backup/COMPLETE"

printf '备份完成：%s（含配置、数据库与密钥，请妥善保存）\n' "$backup"
