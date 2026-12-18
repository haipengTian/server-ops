#!/usr/bin/env bash
set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

require_root
lock_operation
load_env
[[ -n $CERTBOT_EMAIL ]] || die '请在 media/.env 填写 CERTBOT_EMAIL'

target=all
if [[ $# -eq 2 && $1 == --only ]]; then
  case "$2" in
    mp|emby) target=$2 ;;
    *) die '用法：sudo bash media/setup-nginx.sh [--only mp|emby]' ;;
  esac
elif [[ $# -ne 0 ]]; then
  die '用法：sudo bash media/setup-nginx.sh [--only mp|emby]'
fi

if [[ $target == all || $target == mp ]]; then
  check_mp_http || die "MoviePilot 本地未就绪（127.0.0.1:$MP_HOST_PORT）"
  bash "$OPS_DIR/../nginx/add-site.sh" \
    --domain "$MP_DOMAIN" \
    --upstream "http://127.0.0.1:$MP_HOST_PORT" \
    --email "$CERTBOT_EMAIL"
fi

if [[ $target == all || $target == emby ]]; then
  check_emby_http || die "Emby 本地未就绪（127.0.0.1:$EMBY_HOST_PORT）"
  bash "$OPS_DIR/../nginx/add-site.sh" \
    --domain "$EMBY_DOMAIN" \
    --upstream "http://127.0.0.1:$EMBY_HOST_PORT" \
    --email "$CERTBOT_EMAIL"
fi

printf '\nHTTPS 入口配置完成：\n'
if [[ $target == all || $target == mp ]]; then
  printf '  MoviePilot：https://%s\n' "$MP_DOMAIN"
fi
if [[ $target == all || $target == emby ]]; then
  printf '  Emby      ：https://%s\n' "$EMBY_DOMAIN"
fi
