#!/usr/bin/env bash
set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

require_root
lock_operation
load_env
[[ -n $CERTBOT_EMAIL ]] || die '请在 media/.env 填写 CERTBOT_EMAIL'

target=all
use_302=$EMBY_USE_302
while (($#)); do
  case "$1" in
    --only)
      (($# >= 2)) || die '--only 需要参数 mp、emby 或 list'
      case "$2" in
        mp|emby|list) target=$2 ;;
        *) die '用法：sudo bash media/setup-nginx.sh [--only mp|emby|list] [--use-302|--direct-emby]' ;;
      esac
      shift 2 ;;
    --use-302) use_302=true; shift ;;
    --direct-emby) use_302=false; shift ;;
    *) die '用法：sudo bash media/setup-nginx.sh [--only mp|emby|list] [--use-302|--direct-emby]' ;;
  esac
done

if [[ $target == all || $target == mp ]]; then
  check_mp_http || die "MoviePilot 本地未就绪（127.0.0.1:$MP_HOST_PORT）"
  bash "$OPS_DIR/../nginx/add-site.sh" \
    --domain "$MP_DOMAIN" \
    --upstream "http://127.0.0.1:$MP_HOST_PORT" \
    --email "$CERTBOT_EMAIL"
fi

if [[ $target == all || $target == emby ]]; then
  emby_port=$EMBY_HOST_PORT
  if [[ $use_302 == true ]]; then
    check_emby_http "$EMBY_302_HOST_PORT" ||
      die "Emby 302 反向代理端口 127.0.0.1:$EMBY_302_HOST_PORT 未响应，请先在 MoviePilot 启用「Emby 302 反向代理」插件并配置 Emby 地址为 http://emby:8096"
    emby_port=$EMBY_302_HOST_PORT
  else
    check_emby_http "$EMBY_HOST_PORT" || die "Emby 本地未就绪（127.0.0.1:$EMBY_HOST_PORT）"
  fi
  bash "$OPS_DIR/../nginx/add-site.sh" \
    --domain "$EMBY_DOMAIN" \
    --upstream "http://127.0.0.1:$emby_port" \
    --email "$CERTBOT_EMAIL"
  emby_conf="/etc/nginx/conf.d/$EMBY_DOMAIN.conf"
  emby_changed=0
  if [[ -f $emby_conf ]] && ! grep -q 'Referrer-Policy' "$emby_conf"; then
    sed -i '/client_max_body_size/a\    add_header Referrer-Policy "no-referrer" always;' "$emby_conf"
    emby_changed=1
  fi
  if [[ -f $emby_conf ]] && ! grep -q 'api/danmu/' "$emby_conf"; then
    sed -i "/^    location \/ {\$/i\\    location ~ ^/(?:emby/)?api/danmu/ {\\n        proxy_pass http://127.0.0.1:${MCP_HOST_PORT};\\n        proxy_http_version 1.1;\\n        proxy_set_header Host \$host;\\n        proxy_set_header X-Real-IP \$remote_addr;\\n        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;\\n        proxy_set_header X-Forwarded-Proto \$scheme;\\n        proxy_read_timeout 45s;\\n    }\\n" "$emby_conf"
    emby_changed=1
  fi
  if [[ -f $emby_conf ]] && ! grep -q '/Subtitles/' "$emby_conf"; then
    sed -i "/^    location \/ {\$/i\\    location ~* /Subtitles/ {\\n        proxy_pass http://127.0.0.1:${EMBY_HOST_PORT};\\n        proxy_http_version 1.1;\\n        proxy_set_header Host \$host;\\n        proxy_set_header X-Real-IP \$remote_addr;\\n        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;\\n        proxy_set_header X-Forwarded-Proto \$scheme;\\n        proxy_buffering off;\\n        proxy_read_timeout 60s;\\n    }\\n" "$emby_conf"
    emby_changed=1
  fi
  if (( emby_changed == 1 )); then
    nginx -t && systemctl reload nginx
  fi
fi

if [[ $target == list ]]; then
  check_openlist_http || die "OpenList 本地未就绪（127.0.0.1:$OPENLIST_HOST_PORT）"
  bash "$OPS_DIR/../nginx/add-site.sh" \
    --domain "$OPENLIST_DOMAIN" \
    --upstream "http://127.0.0.1:$OPENLIST_HOST_PORT" \
    --email "$CERTBOT_EMAIL"
  list_conf="/etc/nginx/conf.d/$OPENLIST_DOMAIN.conf"
  if [[ -f $list_conf ]] && ! grep -q 'lavf|ffmpeg|ffprobe' "$list_conf"; then
    sed -i '/location \/ {/a\        if ($http_user_agent ~* "(lavf|ffmpeg|ffprobe)") { return 403; }' "$list_conf"
    nginx -t && systemctl reload nginx
  fi
fi

printf '\nHTTPS 入口配置完成：\n'
if [[ $target == all || $target == mp ]]; then
  printf '  MoviePilot：https://%s -> 127.0.0.1:%s\n' "$MP_DOMAIN" "$MP_HOST_PORT"
fi
if [[ $target == all || $target == emby ]]; then
  printf '  Emby      ：https://%s -> 127.0.0.1:%s（302 模式：%s）\n' "$EMBY_DOMAIN" "$emby_port" "$use_302"
fi
if [[ $target == list ]]; then
  printf '  OpenList  ：https://%s -> 127.0.0.1:%s\n' "$OPENLIST_DOMAIN" "$OPENLIST_HOST_PORT"
fi
