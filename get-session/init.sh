#!/usr/bin/env bash
set -euo pipefail
umask 077
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

require_root
lock_operation

ORIGIN=${1:-https://session.thpvip.com}
IMAGE=${2:-nginx:1.27-alpine}

[[ $ORIGIN =~ ^https://[a-z0-9.-]+$ ]] ||
  die "域名来源格式无效，应为 https://session.thpvip.com（收到：$ORIGIN）"

if [[ -f $ENV_FILE ]]; then
  printf '已存在 %s，保留现有配置。\n' "$ENV_FILE"
  exit 0
fi

cat > "$ENV_FILE" <<EOF
GET_SESSION_IMAGE=$IMAGE
GET_SESSION_HOST_PORT=3021
GET_SESSION_ORIGIN=$ORIGIN
CERTBOT_EMAIL=tianhaipeng34@gmail.com
GET_SESSION_MEM_LIMIT=64m
GET_SESSION_CPUS=0.25
TZ=Asia/Shanghai
EOF
chmod 600 "$ENV_FILE"

load_env
ensure_site_files

printf '已初始化 %s（公网来源：%s，本机端口：127.0.0.1:%s）\n' \
  "$ENV_FILE" "$GET_SESSION_ORIGIN" "$GET_SESSION_HOST_PORT"
