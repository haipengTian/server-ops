#!/usr/bin/env bash
set -euo pipefail
[[ $# == 1 ]] || { echo '用法：sudo bash setup-nginx.sh 证书通知邮箱' >&2; exit 1; }
root=$(cd -- "$(dirname -- "$0")/.." && pwd)
port=$(bash "$root/suiji/manage.sh" port)
exec bash "$root/nginx/add-site.sh" --domain nav.thpvip.xyz --upstream "http://127.0.0.1:$port" --email "$1"
