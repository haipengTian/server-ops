#!/usr/bin/env bash
set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

require_root
[[ $# == 1 ]] || die '用法：sudo bash setup-nginx.sh <HTTPS证书邮箱>'
email=$1
lock_operation
load_env
require_commands curl python3

base="http://127.0.0.1:$VPN_PORTAL_HOST_PORT"
domain=${PORTAL_ORIGIN#https://}

me=$(curl --noproxy '*' --fail --silent --show-error --max-time 10 -H "Host: $domain" "$base/api/portal/auth/me")
has_admin=$(printf '%s' "$me" | python3 -c '
import json, sys
v = json.load(sys.stdin)
if v.get("mode") != "live" or v.get("user") is not None:
    sys.exit(1)
print("true" if v.get("hasAdmin") else "false")
') || die '本地服务未处于 live 模式或会话状态异常，拒绝开放公网'

for path in /api/portal/admin/customers /api/portal/admin/connection /api/portal/nodes /api/portal/orders; do
  code=$(curl --noproxy '*' --silent --show-error --max-time 10 -o /dev/null -w '%{http_code}' -H "Host: $domain" "$base$path")
  [[ $code == 401 ]] || die "匿名接口 $path 未被拒绝（HTTP $code），拒绝开放公网"
done

bash "$OPS_DIR/../nginx/add-site.sh" --domain "$domain" --upstream "$base" --email "$email"

pub_code=$(curl --noproxy '*' --silent --show-error --max-time 15 -o /dev/null -w '%{http_code}' "$PORTAL_ORIGIN/api/portal/admin/customers")
[[ $pub_code == 401 ]] || die "公网匿名鉴权检查失败（HTTP $pub_code），请检查 DNS 与 nginx"

login_code=$(curl --noproxy '*' --silent --show-error --max-time 15 -o /dev/null -w '%{http_code}' "$PORTAL_ORIGIN/login")
[[ $login_code == 200 ]] || die "公网登录页检查失败（HTTP $login_code）"

printf '公网 HTTPS 入口已就绪：%s\n' "$PORTAL_ORIGIN"
if [[ $has_admin == false ]]; then
  printf '重要提醒：当前尚未初始化管理员，请立即打开 %s/login 创建首个管理员账号，并在「面板与设置」填写 Remnawave 连接。\n' "$PORTAL_ORIGIN"
fi
