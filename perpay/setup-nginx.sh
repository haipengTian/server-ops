#!/usr/bin/env bash
set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

require_root
(($# <= 1)) || die '用法：sudo bash setup-nginx.sh [HTTPS证书邮箱]'
lock_operation
load_env
email=${1:-${CERTBOT_EMAIL:-tianhaipeng34@gmail.com}}
[[ $email =~ ^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,63}$ ]] ||
  die "HTTPS 证书邮箱格式无效：$email"
require_commands curl

base="http://127.0.0.1:$PERPAY_HOST_PORT"
domain=${PERPAY_ORIGIN#https://}

health_code=$(curl --noproxy '*' --silent --show-error --max-time 10 -o /dev/null -w '%{http_code}' -H "Host: $domain" "$base/healthz")
[[ $health_code == 200 ]] || die "本地 PerPay 健康检查失败（HTTP $health_code），拒绝开放公网"

bash "$OPS_DIR/../nginx/add-site.sh" --domain "$domain" --upstream "$base" --email "$email"

pub_health=$(curl --noproxy '*' --silent --show-error --max-time 15 -o /dev/null -w '%{http_code}' "$PERPAY_ORIGIN/healthz")
[[ $pub_health == 200 ]] || die "公网健康检查失败（HTTP $pub_health），请检查 DNS 与 nginx"

printf 'PerPay 公网 HTTPS 入口已就绪：%s\n' "$PERPAY_ORIGIN"
printf '请打开 %s 完成首次管理员初始化（setup_token 可在 docker compose logs app 中查看）。\n' "$PERPAY_ORIGIN"
