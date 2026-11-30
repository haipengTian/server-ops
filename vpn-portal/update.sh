#!/usr/bin/env bash
set -euo pipefail
umask 077
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

usage() {
  cat <<'EOF'
用法：
  sudo bash update.sh <新镜像名>                        # 备份后拉取并切换到新镜像
  sudo bash update.sh --build /opt/vpn-portal-src [镜像标签]  # 备份后从本机源码重构建并升级
EOF
}

BUILD_SRC=''
NEW_IMAGE=''
if [[ ${1:-} == --help || ${1:-} == -h ]]; then
  usage
  exit 0
elif [[ ${1:-} == --build ]]; then
  (($# >= 2)) || die '--build 需要指定 vpn-portal 源码目录'
  BUILD_SRC=$2
  NEW_IMAGE=${3:-}
else
  (($# == 1)) || die '请传入目标镜像名，或使用 --build <源码目录>'
  NEW_IMAGE=$1
fi

require_root
require_commands docker tar
lock_operation
load_env
ensure_data_dirs

target_image=${NEW_IMAGE:-$VPN_PORTAL_IMAGE}
old_image=$VPN_PORTAL_IMAGE

if [[ -n $BUILD_SRC ]]; then
  [[ -f $BUILD_SRC/Dockerfile ]] || die "源码目录缺少 Dockerfile：$BUILD_SRC"
  printf '正在从源码构建目标镜像 %s ...\n' "$target_image"
  docker build -t "$target_image" "$BUILD_SRC"
else
  printf '正在拉取目标镜像 %s ...\n' "$target_image"
  docker pull "$target_image"
fi

# 升级前先在当前锁内执行一致性备份
ts=$(date +%Y%m%d-%H%M%S)
suffix=$(od -An -N3 -tx1 /dev/urandom | tr -d ' \n')
backup_dir="$VPN_PORTAL_DATA_DIR/backups/${ts}.${suffix}"
install -d -m 700 "$backup_dir"

compose stop vpn-portal || true
tar --numeric-owner -czf "$backup_dir/data.tar.gz" -C "$VPN_PORTAL_DATA_DIR/data" .
install -m 600 "$ENV_FILE" "$backup_dir/deployment.env"
install -m 644 "$OPS_DIR/docker-compose.yml" "$backup_dir/docker-compose.yml"
date -Iseconds > "$backup_dir/COMPLETE"
printf '%s\n' "$backup_dir" > "$VPN_PORTAL_DATA_DIR/state/last-backup"
printf '%s\n' "$old_image" > "$VPN_PORTAL_DATA_DIR/state/previous-image"

update_env_value VPN_PORTAL_IMAGE "$target_image"
load_env

if ! compose up -d --force-recreate --wait; then
  printf '新镜像启动或健康检查失败，已停止容器；升级前备份保留在：%s\n' "$backup_dir" >&2
  compose stop vpn-portal || true
  exit 1
fi

printf '%s\n' "$target_image" > "$VPN_PORTAL_DATA_DIR/state/current-image"
printf '升级成功：%s -> %s（升级前备份：%s）\n' "$old_image" "$target_image" "$backup_dir"
