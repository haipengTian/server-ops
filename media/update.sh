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

[[ $# == 0 ]] || die '用法：sudo bash media/update.sh'

printf '正在拉取镜像并构建 media-mcp（%s / %s）...\n' "$MP_IMAGE" "$EMBY_IMAGE"
compose pull --ignore-buildable
compose build media-mcp
ensure_data_dirs

# 升级前在锁内做一致性备份
mkdir -p "$MEDIA_DATA_DIR/backups"
chmod 700 "$MEDIA_DATA_DIR/backups"
backup=$(mktemp -d "$MEDIA_DATA_DIR/backups/$(date -u +%Y%m%dT%H%M%SZ).XXXXXX")

compose stop || true
tar --numeric-owner -czf "$backup/data.tar.gz" -C "$MEDIA_DATA_DIR" \
  moviepilot/config emby/config openlist mcp strm
tar -tzf "$backup/data.tar.gz" >/dev/null
install -m 600 "$ENV_FILE" "$backup/deployment.env"
install -m 644 "$OPS_DIR/docker-compose.yml" "$backup/docker-compose.yml"
date -Iseconds > "$backup/COMPLETE"
printf '升级前备份已完成：%s\n' "$backup"

if ! compose up -d --force-recreate || ! wait_ready; then
  printf '升级后启动或健康检查失败，已停止容器；升级前备份保留在：%s\n' "$backup" >&2
  compose stop || true
  exit 1
fi

printf '升级完成，MoviePilot 与 Emby 均已就绪。\n'
