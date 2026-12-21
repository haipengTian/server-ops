#!/usr/bin/env bash
set -euo pipefail
umask 077
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

require_root
require_commands docker
lock_operation
load_env
ensure_data_dirs

new_image=${1:-$PERPAY_IMAGE}
old_image=$PERPAY_IMAGE

printf '正在拉取目标镜像 %s ...\n' "$new_image"
docker pull "$new_image"

printf '%s\n' "$old_image" > "$PERPAY_DATA_DIR/state/previous-image"
update_env_value PERPAY_IMAGE "$new_image"
load_env

if ! compose up -d --force-recreate --wait app; then
  printf '升级启动失败，请检查日志；升级前镜像记录在 %s/state/previous-image\n' "$PERPAY_DATA_DIR" >&2
  exit 1
fi
compose up -d --force-recreate backup

printf '%s\n' "$new_image" > "$PERPAY_DATA_DIR/state/current-image"
printf 'PerPay 升级成功：%s -> %s\n' "$old_image" "$new_image"
