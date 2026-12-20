#!/usr/bin/env bash
set -euo pipefail
umask 077
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

require_root
lock_operation

TAG=${1:-v0.1.0}
ORIGIN=${2:-https://ai.thpvip.com}

[[ $ORIGIN =~ ^https://[a-z0-9.-]+$ ]] ||
  die "域名来源格式无效，应为 https://ai.thpvip.com（收到：$ORIGIN）"
[[ $TAG =~ ^[a-zA-Z0-9._-]+$ ]] ||
  die "版本标签格式无效：$TAG"

if [[ -f $ENV_FILE ]]; then
  printf '已存在 %s，保留现有配置；如需切换镜像或升级请使用 update.sh。\n' "$ENV_FILE"
  exit 0
fi

PG_PASS=$(random_hex 16)
MASTER_KEY=$(random_hex 32)
ADMIN_PASS=$(random_hex 12)

cat > "$ENV_FILE" <<EOF
ORBIT_SHOP_BACKEND_IMAGE=ghcr.io/haipengtian/orbit-shop-backend:$TAG
ORBIT_SHOP_FRONTEND_IMAGE=ghcr.io/haipengtian/orbit-shop-frontend:$TAG
ORBIT_SHOP_HOST_PORT=3019
ORBIT_SHOP_DATA_DIR=/opt/orbit-shop
ORBIT_SHOP_ORIGIN=$ORIGIN
CERTBOT_EMAIL=tianhaipeng34@gmail.com

POSTGRES_IMAGE=postgres:16-alpine
POSTGRES_DB=orbit_shop
POSTGRES_USER=orbitshop
POSTGRES_PASSWORD=$PG_PASS

APP_MASTER_KEY=$MASTER_KEY
ADMIN_INIT_USERNAME=admin
ADMIN_INIT_PASSWORD=$ADMIN_PASS

ORBITCARD_BASE_URL=https://orbitcard.cc
ORBITCARD_API_KEY=
ORBITCARD_API_SECRET=
ORBITCARD_PROXY_URL=
SUBSCRIPTION_MAX_CONCURRENCY=5

POSTGRES_MEM_LIMIT=512m
POSTGRES_CPUS=1
BACKEND_MEM_LIMIT=512m
BACKEND_CPUS=1
FRONTEND_MEM_LIMIT=512m
FRONTEND_CPUS=1
TZ=Asia/Shanghai
EOF
chmod 600 "$ENV_FILE"

load_env
ensure_data_dirs

printf '已初始化 %s\n' "$ENV_FILE"
printf '  公网来源：%s\n' "$ORBIT_SHOP_ORIGIN"
printf '  本机端口：127.0.0.1:%s\n' "$ORBIT_SHOP_HOST_PORT"
printf '  数据目录：%s\n' "$ORBIT_SHOP_DATA_DIR"
printf '  初始管理员：%s / %s（请妥善保存，首次登录后建议在后台修改密码）\n' \
  "$ADMIN_INIT_USERNAME" "$ADMIN_INIT_PASSWORD"
printf '提示：请先编辑 %s 填入 ORBITCARD_API_KEY 与 ORBITCARD_API_SECRET（如需代理同时填 ORBITCARD_PROXY_URL），再运行 sudo bash install.sh。\n' \
  "$ENV_FILE"
