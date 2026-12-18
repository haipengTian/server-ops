#!/usr/bin/env bash
set -euo pipefail
umask 077
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

usage() {
  cat <<'EOF'
用法：
  sudo bash media/init.sh [--mp-domain 域名] [--emby-domain 域名] [--email 邮箱]

说明：
  - 首次运行自动生成 media/.env 及随机 MP_SUPERUSER_PASSWORD、MP_API_TOKEN。
  - 若未传入 --email，会自动尝试从本机 pansou/.env 复用 CERTBOT_EMAIL。
  - 重复运行保留原密码和令牌；传入参数时仅更新对应域名或邮箱。
EOF
}

require_root
require_commands openssl
lock_operation

ARG_MP_DOMAIN=''
ARG_EMBY_DOMAIN=''
ARG_EMAIL=''
while (($#)); do
  case "$1" in
    --help|-h) usage; exit 0 ;;
    --mp-domain|--emby-domain|--email)
      (($# >= 2)) || die "$1 缺少值"
      case "$1" in
        --mp-domain) ARG_MP_DOMAIN=$2 ;;
        --emby-domain) ARG_EMBY_DOMAIN=$2 ;;
        --email) ARG_EMAIL=$2 ;;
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

  mp_pass=$(openssl rand -hex 12)
  mp_token=$(openssl rand -hex 32)
  sed -i "s|^MP_SUPERUSER_PASSWORD=.*|MP_SUPERUSER_PASSWORD=${mp_pass}|" "$temp"
  sed -i "s|^MP_API_TOKEN=.*|MP_API_TOKEN=${mp_token}|" "$temp"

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

load_env
if [[ $created == true ]]; then
  printf '已生成 media/.env（管理员 %s，密码与 API_TOKEN 已随机生成，可用 sudo grep ^MP_SUPERUSER media/.env 查看）。\n' "$MP_SUPERUSER"
fi
printf '当前域名：MoviePilot=%s | Emby=%s | 证书邮箱=%s\n' \
  "$MP_DOMAIN" "$EMBY_DOMAIN" "${CERTBOT_EMAIL:-未设置}"
