#!/usr/bin/env bash
set -euo pipefail
umask 077
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

usage() {
  cat <<'EOF'
用法：
  sudo bash media/init.sh [--mp-domain 域名] [--emby-domain 域名] [--email 邮箱] \
    [--pansou-user 账号] [--pansou-pass 密码] [--mp-user 账号] [--mp-pass 密码] [--mp-api-token 令牌] \
    [--openlist-user 账号] [--openlist-pass 密码] [--emby-api-key 密钥]

说明：
  - 首次运行自动生成 media/.env，并尝试从本机 pansou/.env 复用 CERTBOT_EMAIL。
  - MoviePilot v3 管理员账号与 API_TOKEN 在首次 Web 访问页面创建。
  - 重复运行保留原配置；传入参数时仅更新对应域名或邮箱。
EOF
}

require_root
lock_operation

ARG_MP_DOMAIN=''
ARG_EMBY_DOMAIN=''
ARG_EMAIL=''
ARG_PANSOU_USER=''
ARG_PANSOU_PASS=''
ARG_MP_USER=''
ARG_MP_PASS=''
ARG_MP_TOKEN=''
ARG_OL_USER=''
ARG_OL_PASS=''
ARG_EMBY_KEY=''
while (($#)); do
  case "$1" in
    --help|-h) usage; exit 0 ;;
    --mp-domain|--emby-domain|--email|--pansou-user|--pansou-pass|--mp-user|--mp-pass|--mp-api-token|--openlist-user|--openlist-pass|--emby-api-key)
      (($# >= 2)) || die "$1 缺少值"
      case "$1" in
        --mp-domain) ARG_MP_DOMAIN=$2 ;;
        --emby-domain) ARG_EMBY_DOMAIN=$2 ;;
        --email) ARG_EMAIL=$2 ;;
        --pansou-user) ARG_PANSOU_USER=$2 ;;
        --pansou-pass) ARG_PANSOU_PASS=$2 ;;
        --mp-user) ARG_MP_USER=$2 ;;
        --mp-pass) ARG_MP_PASS=$2 ;;
        --mp-api-token) ARG_MP_TOKEN=$2 ;;
        --openlist-user) ARG_OL_USER=$2 ;;
        --openlist-pass) ARG_OL_PASS=$2 ;;
        --emby-api-key) ARG_EMBY_KEY=$2 ;;
      esac
      shift 2 ;;
    *) die "未知参数：$1（查看用法：sudo bash media/init.sh --help）" ;;
  esac
done

[[ -z $ARG_MP_DOMAIN ]] || validate_domain MP_DOMAIN "$ARG_MP_DOMAIN"
[[ -z $ARG_EMBY_DOMAIN ]] || validate_domain EMBY_DOMAIN "$ARG_EMBY_DOMAIN"
if [[ -n $ARG_EMAIL ]]; then
  [[ $ARG_EMAIL =~ ^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,63}$ ]] || die "CERTBOT_EMAIL 格式无效：$ARG_EMAIL"
fi

detect_sibling_email() {
  local f val
  for f in "$OPS_DIR/../pansou/.env" "$OPS_DIR"/../*/.env; do
    [[ -f $f && ! -L $f && $f != "$ENV_FILE" ]] || continue
    val=$(awk -F= '$1=="CERTBOT_EMAIL"{sub(/^[^=]*=/,""); gsub(/\r/,""); print; exit}' "$f" 2>/dev/null || true)
    if [[ $val =~ ^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,63}$ ]]; then
      printf '%s' "$val"
      return 0
    fi
  done
  return 1
}

set_env_key() {
  local file=$1 key=$2 val=$3 tmp
  tmp=$(mktemp "$OPS_DIR/.env.XXXXXX")
  awk -v k="$key" -v v="$val" '
    BEGIN { found=0 }
    $0 ~ ("^" k "=") { print k "=" v; found=1; next }
    { print }
    END { if (!found) print k "=" v }
  ' "$file" > "$tmp"
  chmod 600 "$tmp"
  mv -- "$tmp" "$file"
}

created=false
if [[ ! -e $ENV_FILE && ! -L $ENV_FILE ]]; then
  temp=$(mktemp "$OPS_DIR/.env.XXXXXX")
  trap 'rm -f -- "$temp"' EXIT
  cp "$OPS_DIR/.env.example" "$temp"

  if [[ -z $ARG_EMAIL ]]; then
    if sibling_email=$(detect_sibling_email); then
      ARG_EMAIL=$sibling_email
      printf '已自动复用本机已有服务的 CERTBOT_EMAIL：%s\n' "$ARG_EMAIL"
    fi
  fi

  chmod 600 "$temp"
  mv -- "$temp" "$ENV_FILE"
  trap - EXIT
  created=true
elif [[ -L $ENV_FILE ]]; then
  die '.env 不能是符号链接'
else
  printf '.env 已存在，保留原密码与令牌。\n'
fi

[[ -z $ARG_MP_DOMAIN ]] || set_env_key "$ENV_FILE" MP_DOMAIN "$ARG_MP_DOMAIN"
[[ -z $ARG_EMBY_DOMAIN ]] || set_env_key "$ENV_FILE" EMBY_DOMAIN "$ARG_EMBY_DOMAIN"
if [[ -n $ARG_EMAIL ]]; then
  set_env_key "$ENV_FILE" CERTBOT_EMAIL "$ARG_EMAIL"
fi
[[ -z $ARG_PANSOU_USER ]] || set_env_key "$ENV_FILE" PANSOU_USERNAME "$ARG_PANSOU_USER"
[[ -z $ARG_PANSOU_PASS ]] || set_env_key "$ENV_FILE" PANSOU_PASSWORD "$ARG_PANSOU_PASS"
[[ -z $ARG_MP_USER ]] || set_env_key "$ENV_FILE" MP_USERNAME "$ARG_MP_USER"
[[ -z $ARG_MP_PASS ]] || set_env_key "$ENV_FILE" MP_PASSWORD "$ARG_MP_PASS"
[[ -z $ARG_MP_TOKEN ]] || set_env_key "$ENV_FILE" MP_API_TOKEN "$ARG_MP_TOKEN"
[[ -z $ARG_OL_USER ]] || set_env_key "$ENV_FILE" OPENLIST_USERNAME "$ARG_OL_USER"
[[ -z $ARG_OL_PASS ]] || set_env_key "$ENV_FILE" OPENLIST_PASSWORD "$ARG_OL_PASS"
[[ -z $ARG_EMBY_KEY ]] || set_env_key "$ENV_FILE" EMBY_API_KEY "$ARG_EMBY_KEY"

load_env
if [[ $created == true ]]; then
  printf '已生成 media/.env（MoviePilot v3 管理员账号与密码在首次打开 Web 页面时创建）。\n'
fi
printf '当前域名：MoviePilot=%s | Emby=%s | 证书邮箱=%s\n' \
  "$MP_DOMAIN" "$EMBY_DOMAIN" "${CERTBOT_EMAIL:-未设置}"
