#!/usr/bin/env bash
set -euo pipefail
umask 077
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

usage() {
  cat <<'EOF'
用法：
  sudo bash install.sh                         # 拉取或使用本机已存在的 VPN_PORTAL_IMAGE 启动
  sudo bash install.sh --build /opt/vpn-portal-src  # 从本机源码目录直接构建镜像并启动
EOF
}

BUILD_SRC=''
while (($#)); do
  case "$1" in
    --help|-h) usage; exit 0 ;;
    --build)
      (($# >= 2)) || die '--build 需要指定 vpn-portal 源码目录路径'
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
  [[ -f $BUILD_SRC/Dockerfile ]] || die "源码目录缺少 Dockerfile：$BUILD_SRC"
  printf '正在从源码构建镜像 %s ...\n' "$VPN_PORTAL_IMAGE"
  docker build -t "$VPN_PORTAL_IMAGE" "$BUILD_SRC"
elif ! docker image inspect "$VPN_PORTAL_IMAGE" >/dev/null 2>&1; then
  printf '本机未找到镜像 %s，尝试拉取...\n' "$VPN_PORTAL_IMAGE"
  docker pull "$VPN_PORTAL_IMAGE"
fi

compose up -d --force-recreate --wait
printf '%s\n' "$VPN_PORTAL_IMAGE" > "$VPN_PORTAL_DATA_DIR/state/current-image"
printf 'vpn-portal 容器已启动并通过健康检查（127.0.0.1:%s）\n' "$VPN_PORTAL_HOST_PORT"
printf '下一步：执行 sudo bash setup-nginx.sh <证书邮箱> 配置 %s HTTPS 入口。\n' "$PORTAL_ORIGIN"
