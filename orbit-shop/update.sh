#!/usr/bin/env bash
set -euo pipefail
umask 077
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

usage() {
  cat <<'EOF'
用法：
  sudo bash update.sh <新版本标签，如 v0.1.1>                   # 备份后拉取并切换到新标签镜像
  sudo bash update.sh --build /opt/orbit-shop-src [新版本标签]  # 备份后从本机源码重构建并升级
EOF
}

BUILD_SRC=''
NEW_TAG=''
if [[ ${1:-} == --help || ${1:-} == -h ]]; then
  usage
  exit 0
elif [[ ${1:-} == --build ]]; then
  (($# >= 2)) || die '--build 需要指定 orbit-shop 源码根目录'
  BUILD_SRC=$2
  NEW_TAG=${3:-}
else
  (($# == 1)) || die '请传入目标版本标签（如 v0.1.1），或使用 --build <源码目录>'
  NEW_TAG=$1
fi

if [[ -n $NEW_TAG ]]; then
  [[ $NEW_TAG =~ ^[a-zA-Z0-9._-]+$ ]] || die "版本标签格式无效：$NEW_TAG"
fi

require_root
require_commands docker
lock_operation
load_env
ensure_data_dirs

old_backend=$ORBIT_SHOP_BACKEND_IMAGE
old_frontend=$ORBIT_SHOP_FRONTEND_IMAGE

if [[ -n $NEW_TAG ]]; then
  target_backend="${old_backend%:*}:$NEW_TAG"
  target_frontend="${old_frontend%:*}:$NEW_TAG"
else
  target_backend=$old_backend
  target_frontend=$old_frontend
fi

if [[ -n $BUILD_SRC ]]; then
  [[ -f $BUILD_SRC/backend/Dockerfile ]] || die "源码目录缺少 backend/Dockerfile：$BUILD_SRC"
  [[ -f $BUILD_SRC/frontend/Dockerfile ]] || die "源码目录缺少 frontend/Dockerfile：$BUILD_SRC"
  printf '正在从源码构建后端镜像 %s ...\n' "$target_backend"
  docker build -t "$target_backend" "$BUILD_SRC/backend"
  printf '正在从源码构建前端镜像 %s ...\n' "$target_frontend"
  docker build \
    --build-arg BACKEND_INTERNAL_URL=http://backend:8080 \
    -t "$target_frontend" \
    "$BUILD_SRC/frontend"
else
  printf '正在拉取后端镜像 %s ...\n' "$target_backend"
  docker pull "$target_backend"
  printf '正在拉取前端镜像 %s ...\n' "$target_frontend"
  docker pull "$target_frontend"
fi

# 升级前在当前锁内执行一致性数据库备份
backup_dir=$(create_pg_backup)
printf '%s\n' "$old_backend" > "$ORBIT_SHOP_DATA_DIR/state/previous-backend-image"
printf '%s\n' "$old_frontend" > "$ORBIT_SHOP_DATA_DIR/state/previous-frontend-image"

update_env_value ORBIT_SHOP_BACKEND_IMAGE "$target_backend"
update_env_value ORBIT_SHOP_FRONTEND_IMAGE "$target_frontend"
load_env

if ! compose up -d --force-recreate --wait; then
  printf '新版本启动或健康检查失败；升级前备份保留在：%s\n' "$backup_dir" >&2
  exit 1
fi

printf '%s\n' "$target_backend" > "$ORBIT_SHOP_DATA_DIR/state/current-backend-image"
printf '%s\n' "$target_frontend" > "$ORBIT_SHOP_DATA_DIR/state/current-frontend-image"
printf '升级成功：\n  backend : %s -> %s\n  frontend: %s -> %s\n  升级前备份：%s\n' \
  "$old_backend" "$target_backend" "$old_frontend" "$target_frontend" "$backup_dir"
