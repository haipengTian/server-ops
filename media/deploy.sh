#!/usr/bin/env bash
# 一键部署入口：依次执行 init -> install（如未运行）-> setup-nginx（若 DNS 与邮箱已就绪）。
set -euo pipefail
umask 077
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

usage() {
  cat <<'EOF'
用法：
  sudo bash media/deploy.sh [--mp-domain 域名] [--emby-domain 域名] [--email 邮箱] [--skip-nginx]

示例：
  sudo bash media/deploy.sh
  sudo bash media/deploy.sh --mp-domain mp.thpvip.com --emby-domain emby.thpvip.com --email you@example.com
EOF
}

require_root

INIT_ARGS=()
SKIP_NGINX=false
while (($#)); do
  case "$1" in
    --help|-h) usage; exit 0 ;;
    --mp-domain|--emby-domain|--email)
      (($# >= 2)) || die "$1 缺少值"
      INIT_ARGS+=("$1" "$2")
      shift 2 ;;
    --skip-nginx) SKIP_NGINX=true; shift ;;
    *) die "未知参数：$1（查看用法：sudo bash media/deploy.sh --help）" ;;
  esac
done

bash "$OPS_DIR/init.sh" "${INIT_ARGS[@]}"

load_env
check_docker

running=$(compose ps --status running -q)
if [[ -z $running ]]; then
  bash "$OPS_DIR/install.sh"
else
  printf 'media 容器已在运行，跳过初次安装，执行健康检查...\n'
  bash "$OPS_DIR/verify.sh"
fi

if [[ $SKIP_NGINX == true ]]; then
  printf '\n已跳过 Nginx HTTPS 配置（--skip-nginx）。就绪后可运行：sudo bash media/setup-nginx.sh\n'
  exit 0
fi

if [[ -z $CERTBOT_EMAIL ]]; then
  printf '\n[提示] 尚未设置 CERTBOT_EMAIL，暂未签发 HTTPS 证书。\n'
  printf '补全后运行：sudo bash media/deploy.sh --email 你的邮箱\n'
  exit 0
fi

require_commands getent
mp_dns=false
emby_dns=false
if getent ahosts "$MP_DOMAIN" >/dev/null 2>&1; then mp_dns=true; fi
if getent ahosts "$EMBY_DOMAIN" >/dev/null 2>&1; then emby_dns=true; fi

if [[ $mp_dns == true && $emby_dns == true ]]; then
  printf '\n检测到两个域名均已解析，开始自动配置 Nginx 与 HTTPS 证书...\n'
  bash "$OPS_DIR/setup-nginx.sh"
elif [[ $mp_dns == true ]]; then
  printf '\n仅 %s 已解析，先为其配置 HTTPS；%s 解析生效后再运行：sudo bash media/setup-nginx.sh --only emby\n' \
    "$MP_DOMAIN" "$EMBY_DOMAIN"
  bash "$OPS_DIR/setup-nginx.sh" --only mp
elif [[ $emby_dns == true ]]; then
  printf '\n仅 %s 已解析，先为其配置 HTTPS；%s 解析生效后再运行：sudo bash media/setup-nginx.sh --only mp\n' \
    "$EMBY_DOMAIN" "$MP_DOMAIN"
  bash "$OPS_DIR/setup-nginx.sh" --only emby
else
  printf '\n[提示] 域名 %s 和 %s 尚未检测到 DNS 解析，容器已在本地启动但暂未签发证书。\n' "$MP_DOMAIN" "$EMBY_DOMAIN"
  printf '请先在 DNS 添加两条 A 记录指向本机公网 IP，然后执行：\n'
  printf '  sudo bash media/setup-nginx.sh\n'
fi

printf '\n查看 MoviePilot 初始登录密码：\n'
printf '  sudo grep ^MP_SUPERUSER media/.env\n'
