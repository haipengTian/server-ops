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
require_commands curl python3

base="http://127.0.0.1:$ORBIT_SHOP_HOST_PORT"
domain=${ORBIT_SHOP_ORIGIN#https://}

health=$(curl --noproxy '*' --fail --silent --show-error --max-time 10 -H "Host: $domain" "$base/api/v1/health")
orbit_ready=$(printf '%s' "$health" | python3 -c '
import json, sys
v = json.load(sys.stdin)
d = v.get("data") or {}
if v.get("code") != 0 or d.get("status") != "ok":
    sys.exit(1)
print("true" if d.get("orbit_configured") else "false")
') || die '本地健康检查异常，拒绝开放公网'

shop_code=$(curl --noproxy '*' --silent --show-error --max-time 10 -o /dev/null -w '%{http_code}' -H "Host: $domain" "$base/api/v1/shop/products")
[[ $shop_code == 200 ]] || die "本地商城商品接口检查失败（HTTP $shop_code），拒绝开放公网"

for path in \
  /api/v1/admin/dashboard \
  /api/v1/admin/orbit/balance \
  /api/v1/admin/orders \
  /api/v1/admin/payment-configs; do
  code=$(curl --noproxy '*' --silent --show-error --max-time 10 -o /dev/null -w '%{http_code}' -H "Host: $domain" "$base$path")
  [[ $code == 401 ]] || die "匿名后台接口 $path 未被拒绝（HTTP $code），拒绝开放公网"
done

bash "$OPS_DIR/../nginx/add-site.sh" --domain "$domain" --upstream "$base" --email "$email"

pub_home=$(curl --noproxy '*' --silent --show-error --max-time 15 -o /dev/null -w '%{http_code}' "$ORBIT_SHOP_ORIGIN/")
[[ $pub_home == 200 ]] || die "公网首页检查失败（HTTP $pub_home），请检查 DNS 与 nginx"

pub_redeem=$(curl --noproxy '*' --silent --show-error --max-time 15 -o /dev/null -w '%{http_code}' "$ORBIT_SHOP_ORIGIN/redeem")
[[ $pub_redeem == 200 ]] || die "公网 CDK 激活页检查失败（HTTP $pub_redeem）"

pub_admin=$(curl --noproxy '*' --silent --show-error --max-time 15 -o /dev/null -w '%{http_code}' "$ORBIT_SHOP_ORIGIN/api/v1/admin/dashboard")
[[ $pub_admin == 401 ]] || die "公网后台匿名鉴权检查失败（HTTP $pub_admin）"

printf '公网 HTTPS 入口已就绪：\n'
printf '  发卡商城：%s/\n' "$ORBIT_SHOP_ORIGIN"
printf '  CDK 激活：%s/redeem\n' "$ORBIT_SHOP_ORIGIN"
printf '  订单查询：%s/orders\n' "$ORBIT_SHOP_ORIGIN"
printf '  管理后台：%s/admin/login\n' "$ORBIT_SHOP_ORIGIN"
if [[ $orbit_ready == false ]]; then
  printf '提醒：尚未配置 ORBITCARD_API_KEY / ORBITCARD_API_SECRET，请编辑 %s 后执行 sudo bash install.sh 生效。\n' "$ENV_FILE"
fi
