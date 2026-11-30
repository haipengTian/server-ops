#!/usr/bin/env bash
set -euo pipefail

OPS_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
ENV_FILE="$OPS_DIR/.env"
LOCK_FILE="/run/server-ops-vpn-portal.lock"

die() {
  printf '错误：%s\n' "$*" >&2
  exit 1
}

require_root() {
  [[ ${EUID:-$(id -u)} -eq 0 ]] || die '请使用 sudo / root 运行本脚本'
}

require_commands() {
  local cmd
  for cmd in "$@"; do
    command -v "$cmd" >/dev/null 2>&1 || die "缺少依赖命令：$cmd"
  done
}

lock_operation() {
  require_commands flock
  exec 9>"$LOCK_FILE"
  flock -n 9 || die '已有另一个 vpn-portal 部署或备份任务正在运行，请稍候'
}

load_env() {
  [[ -f $ENV_FILE ]] || die "找不到 $ENV_FILE，请先运行 sudo bash init.sh"
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
  : "${VPN_PORTAL_IMAGE:?请在 .env 中设置 VPN_PORTAL_IMAGE}"
  : "${VPN_PORTAL_HOST_PORT:=3018}"
  : "${VPN_PORTAL_DATA_DIR:=/opt/vpn-portal}"
  : "${PORTAL_ORIGIN:?请在 .env 中设置 PORTAL_ORIGIN（如 https://v.thpvip.xyz）}"
  : "${PORTAL_MODE:=live}"
  [[ $PORTAL_MODE == live ]] || die '生产部署只允许 PORTAL_MODE=live'
  [[ $PORTAL_ORIGIN =~ ^https://[a-z0-9.-]+$ ]] || die "PORTAL_ORIGIN 必须是合法的 HTTPS 域名来源：$PORTAL_ORIGIN"
  [[ $VPN_PORTAL_HOST_PORT =~ ^[0-9]+$ ]] && ((VPN_PORTAL_HOST_PORT >= 1024 && VPN_PORTAL_HOST_PORT <= 65535)) ||
    die "VPN_PORTAL_HOST_PORT 无效：$VPN_PORTAL_HOST_PORT"
}

compose() {
  docker compose --project-directory "$OPS_DIR" -f "$OPS_DIR/docker-compose.yml" --env-file "$ENV_FILE" "$@"
}

ensure_data_dirs() {
  install -d -m 700 "$VPN_PORTAL_DATA_DIR"
  install -d -m 700 "$VPN_PORTAL_DATA_DIR/data" "$VPN_PORTAL_DATA_DIR/data/uploads" \
    "$VPN_PORTAL_DATA_DIR/backups" "$VPN_PORTAL_DATA_DIR/state"
  # 容器内以 node 用户（uid=1000, gid=1000）运行，需要读写 SQLite 与 uploads/
  chown -R 1000:1000 "$VPN_PORTAL_DATA_DIR/data"
  if command -v chcon >/dev/null 2>&1 && command -v getenforce >/dev/null 2>&1; then
    if [[ $(getenforce 2>/dev/null || true) != Disabled ]]; then
      chcon -Rt svirt_sandbox_file_t "$VPN_PORTAL_DATA_DIR/data" 2>/dev/null || true
    fi
  fi
}

update_env_value() {
  local key=$1 value=$2 tmp
  tmp=$(mktemp)
  if grep -q "^${key}=" "$ENV_FILE"; then
    awk -v k="$key" -v v="$value" 'BEGIN{FS=OFS="="} $1==k{$0=k"="v} {print}' "$ENV_FILE" > "$tmp"
  else
    cat "$ENV_FILE" > "$tmp"
    printf '%s=%s\n' "$key" "$value" >> "$tmp"
  fi
  install -m 600 "$tmp" "$ENV_FILE"
  rm -f "$tmp"
}
