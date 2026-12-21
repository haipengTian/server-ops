#!/usr/bin/env bash
set -euo pipefail

OPS_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
ENV_FILE="$OPS_DIR/.env"
LOCK_FILE="/run/server-ops-get-session.lock"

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
  flock -n 9 || die '已有另一个 get-session 部署任务正在运行，请稍候'
}

load_env() {
  [[ -f $ENV_FILE ]] || die "找不到 $ENV_FILE，请先运行 sudo bash init.sh"
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
  : "${GET_SESSION_IMAGE:=nginx:1.27-alpine}"
  : "${GET_SESSION_HOST_PORT:=3021}"
  : "${GET_SESSION_ORIGIN:?请在 .env 中设置 GET_SESSION_ORIGIN（如 https://session.thpvip.com）}"

  [[ $GET_SESSION_ORIGIN =~ ^https://[a-z0-9.-]+$ ]] ||
    die "GET_SESSION_ORIGIN 必须是合法的 HTTPS 域名来源：$GET_SESSION_ORIGIN"
  [[ $GET_SESSION_HOST_PORT =~ ^[0-9]+$ ]] &&
    ((GET_SESSION_HOST_PORT >= 1024 && GET_SESSION_HOST_PORT <= 65535)) ||
    die "GET_SESSION_HOST_PORT 无效：$GET_SESSION_HOST_PORT"
}

compose() {
  docker compose --project-directory "$OPS_DIR" -f "$OPS_DIR/docker-compose.yml" --env-file "$ENV_FILE" "$@"
}

ensure_site_files() {
  [[ -f $OPS_DIR/site/index.html && -f $OPS_DIR/site/style.css && -f $OPS_DIR/site/app.js ]] ||
    die "缺少静态站点文件（$OPS_DIR/site/index.html / style.css / app.js）"
  if command -v chcon >/dev/null 2>&1 && command -v getenforce >/dev/null 2>&1; then
    if [[ $(getenforce 2>/dev/null || true) != Disabled ]]; then
      chcon -Rt svirt_sandbox_file_t "$OPS_DIR/site" "$OPS_DIR/nginx.conf" 2>/dev/null || true
    fi
  fi
}
