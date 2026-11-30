#!/usr/bin/env bash
set -euo pipefail
umask 077
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

require_root
lock_operation

IMAGE=${1:-ghcr.io/haipengtian/vpn-portal:v0.1.0}
ORIGIN=${2:-https://v.thpvip.xyz}

[[ $ORIGIN =~ ^https://[a-z0-9.-]+$ ]] || die "域名来源格式无效，应为 https://v.thpvip.xyz（收到：$ORIGIN）"

if [[ -f $ENV_FILE ]]; then
  printf '已存在 %s，保留现有配置；如需切换镜像请使用 update.sh。\n' "$ENV_FILE"
  exit 0
fi

cat > "$ENV_FILE" <<EOF
VPN_PORTAL_IMAGE=$IMAGE
VPN_PORTAL_HOST_PORT=3018
VPN_PORTAL_DATA_DIR=/opt/vpn-portal
PORTAL_ORIGIN=$ORIGIN
PORTAL_MODE=live
VPN_PORTAL_MEM_LIMIT=512m
VPN_PORTAL_CPUS=1
TZ=Asia/Shanghai
EOF
chmod 600 "$ENV_FILE"

load_env
ensure_data_dirs
printf '已初始化 %s（镜像：%s，公网来源：%s，数据目录：%s/data）\n' \
  "$ENV_FILE" "$VPN_PORTAL_IMAGE" "$PORTAL_ORIGIN" "$VPN_PORTAL_DATA_DIR"
