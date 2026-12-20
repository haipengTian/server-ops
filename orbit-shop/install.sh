#!/usr/bin/env bash
set -euo pipefail
umask 077
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

usage() {
  cat <<'EOF'
用法：
  sudo bash install.sh                             # 拉取或使用本机已存在的镜像启动
  sudo bash install.sh --build /opt/orbit-shop-src # 从本机源码目录构建前后端镜像并启动
EOF
}

BUILD_SRC=''
while (($#)); do
  case "$1" in
    --help|-h) usage; exit 0 ;;
    --build)
      (($# >= 2)) || die '--build 需要指定 orbit-shop 源码根目录路径（包含 backend/ 与 frontend/）'
      BUILD_SRC=$2
      shift 2 ;;
    *) die "未知参数：$1" ;;
  esac
done

require_root
require_commands docker ss
lock_operation
load_env
ensure_data_dirs

if [[ -n $BUILD_SRC ]]; then
  [[ -f $BUILD_SRC/backend/Dockerfile ]] || die "源码目录缺少 backend/Dockerfile：$BUILD_SRC"
  [[ -f $BUILD_SRC/frontend/Dockerfile ]] || die "源码目录缺少 frontend/Dockerfile：$BUILD_SRC"
  printf '正在构建后端镜像 %s ...\n' "$ORBIT_SHOP_BACKEND_IMAGE"
  docker build -t "$ORBIT_SHOP_BACKEND_IMAGE" "$BUILD_SRC/backend"
  printf '正在构建前端镜像 %s ...\n' "$ORBIT_SHOP_FRONTEND_IMAGE"
  docker build \
    --build-arg BACKEND_INTERNAL_URL=http://backend:8080 \
    -t "$ORBIT_SHOP_FRONTEND_IMAGE" \
    "$BUILD_SRC/frontend"
else
  if ! docker image inspect "$ORBIT_SHOP_BACKEND_IMAGE" >/dev/null 2>&1; then
    printf '本机未找到后端镜像 %s，尝试拉取...\n' "$ORBIT_SHOP_BACKEND_IMAGE"
    docker pull "$ORBIT_SHOP_BACKEND_IMAGE"
  fi
  if ! docker image inspect "$ORBIT_SHOP_FRONTEND_IMAGE" >/dev/null 2>&1; then
    printf '本机未找到前端镜像 %s，尝试拉取...\n' "$ORBIT_SHOP_FRONTEND_IMAGE"
    docker pull "$ORBIT_SHOP_FRONTEND_IMAGE"
  fi
fi

compose up -d --force-recreate --wait
printf '%s\n' "$ORBIT_SHOP_BACKEND_IMAGE" > "$ORBIT_SHOP_DATA_DIR/state/current-backend-image"
printf '%s\n' "$ORBIT_SHOP_FRONTEND_IMAGE" > "$ORBIT_SHOP_DATA_DIR/state/current-frontend-image"
printf '瓜皮发卡（orbit-shop）容器已启动并通过健康检查（127.0.0.1:%s）\n' "$ORBIT_SHOP_HOST_PORT"
printf '下一步：执行 sudo bash setup-nginx.sh <证书邮箱> 配置 %s HTTPS 入口。\n' "$ORBIT_SHOP_ORIGIN"
