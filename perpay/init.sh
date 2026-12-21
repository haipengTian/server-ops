#!/usr/bin/env bash
set -euo pipefail
umask 077
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

require_root
lock_operation

IMAGE=${1:-ghcr.io/mashiro0619/perpay:latest}
ORIGIN=${2:-https://pay.thpvip.com}

[[ $ORIGIN =~ ^https://[a-z0-9.-]+$ ]] ||
  die "域名来源格式无效，应为 https://pay.thpvip.com（收到：$ORIGIN）"

if [[ -f $ENV_FILE ]]; then
  printf '已存在 %s，保留现有配置；如需切换镜像请使用 update.sh。\n' "$ENV_FILE"
  exit 0
fi

cat > "$ENV_FILE" <<EOF
PERPAY_IMAGE=$IMAGE
PERPAY_HOST_PORT=6190
PERPAY_DATA_DIR=/opt/perpay
PERPAY_ORIGIN=$ORIGIN
CERTBOT_EMAIL=tianhaipeng34@gmail.com
PERPAY_TRUSTED_PROXY_CIDRS=127.0.0.1/32,172.16.0.0/12
PERPAY_SETUP_TOKEN_ENABLED=true
PERPAY_APP_MEM_LIMIT=512m
PERPAY_APP_CPUS=1
PERPAY_BACKUP_MEM_LIMIT=256m
PERPAY_BACKUP_CPUS=0.5
TZ=Asia/Shanghai
EOF
chmod 600 "$ENV_FILE"

load_env
ensure_data_dirs

printf '已初始化 %s（镜像：%s，公网来源：%s，本机端口：127.0.0.1:%s）\n' \
  "$ENV_FILE" "$PERPAY_IMAGE" "$PERPAY_ORIGIN" "$PERPAY_HOST_PORT"
