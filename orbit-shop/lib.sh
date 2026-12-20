#!/usr/bin/env bash
set -euo pipefail

OPS_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
ENV_FILE="$OPS_DIR/.env"
LOCK_FILE="/run/server-ops-orbit-shop.lock"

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
  flock -n 9 || die '已有另一个 orbit-shop 部署或备份任务正在运行，请稍候'
}

random_hex() {
  local bytes=$1
  if command -v openssl >/dev/null 2>&1; then
    openssl rand -hex "$bytes"
  else
    od -An -N"$bytes" -tx1 /dev/urandom | tr -d ' \n'
  fi
}

load_env() {
  [[ -f $ENV_FILE ]] || die "找不到 $ENV_FILE，请先运行 sudo bash init.sh"
  set -a
  # shellcheck disable=SC1090
  source "$ENV_FILE"
  set +a
  : "${ORBIT_SHOP_BACKEND_IMAGE:?请在 .env 中设置 ORBIT_SHOP_BACKEND_IMAGE}"
  : "${ORBIT_SHOP_FRONTEND_IMAGE:?请在 .env 中设置 ORBIT_SHOP_FRONTEND_IMAGE}"
  : "${ORBIT_SHOP_HOST_PORT:=3019}"
  : "${ORBIT_SHOP_DATA_DIR:=/opt/orbit-shop}"
  : "${ORBIT_SHOP_ORIGIN:?请在 .env 中设置 ORBIT_SHOP_ORIGIN（如 https://ai.thpvip.com）}"
  : "${POSTGRES_DB:=orbit_shop}"
  : "${POSTGRES_USER:=orbitshop}"
  : "${POSTGRES_PASSWORD:?请在 .env 中设置 POSTGRES_PASSWORD}"
  : "${APP_MASTER_KEY:?请在 .env 中设置 APP_MASTER_KEY}"
  : "${ADMIN_INIT_USERNAME:=admin}"
  : "${ADMIN_INIT_PASSWORD:?请在 .env 中设置 ADMIN_INIT_PASSWORD}"

  [[ $ORBIT_SHOP_ORIGIN =~ ^https://[a-z0-9.-]+$ ]] ||
    die "ORBIT_SHOP_ORIGIN 必须是合法的 HTTPS 域名来源：$ORBIT_SHOP_ORIGIN"
  [[ $ORBIT_SHOP_HOST_PORT =~ ^[0-9]+$ ]] &&
    ((ORBIT_SHOP_HOST_PORT >= 1024 && ORBIT_SHOP_HOST_PORT <= 65535)) ||
    die "ORBIT_SHOP_HOST_PORT 无效：$ORBIT_SHOP_HOST_PORT"
  [[ $POSTGRES_PASSWORD != change_me_by_init_sh ]] ||
    die 'POSTGRES_PASSWORD 仍为占位值，请先运行 init.sh 或修改 .env'
  [[ $APP_MASTER_KEY != change_me_by_init_sh && ${#APP_MASTER_KEY} -ge 32 ]] ||
    die 'APP_MASTER_KEY 无效或长度不足 32 位，请通过 init.sh 生成强密钥'
  [[ $ADMIN_INIT_PASSWORD != change_me_by_init_sh && ${#ADMIN_INIT_PASSWORD} -ge 8 ]] ||
    die 'ADMIN_INIT_PASSWORD 无效或长度不足 8 位，请通过 init.sh 生成强密码'
}

compose() {
  docker compose --project-directory "$OPS_DIR" -f "$OPS_DIR/docker-compose.yml" --env-file "$ENV_FILE" "$@"
}

ensure_data_dirs() {
  install -d -m 700 "$ORBIT_SHOP_DATA_DIR"
  install -d -m 700 "$ORBIT_SHOP_DATA_DIR/postgres" \
    "$ORBIT_SHOP_DATA_DIR/backups" \
    "$ORBIT_SHOP_DATA_DIR/state"
  if command -v chcon >/dev/null 2>&1 && command -v getenforce >/dev/null 2>&1; then
    if [[ $(getenforce 2>/dev/null || true) != Disabled ]]; then
      chcon -Rt svirt_sandbox_file_t "$ORBIT_SHOP_DATA_DIR/postgres" 2>/dev/null || true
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

create_pg_backup() {
  local ts suffix backup_dir
  ts=$(date +%Y%m%d-%H%M%S)
  suffix=$(random_hex 3)
  backup_dir="$ORBIT_SHOP_DATA_DIR/backups/${ts}.${suffix}"
  install -d -m 700 "$backup_dir"

  if [[ -n $(compose ps -q --status running postgres 2>/dev/null || true) ]]; then
    compose exec -T postgres pg_dump \
      -U "$POSTGRES_USER" \
      -d "$POSTGRES_DB" \
      --format=custom \
      --no-owner > "$backup_dir/db.dump"
  else
    die 'postgres 容器未运行，无法执行一致性逻辑备份'
  fi

  install -m 600 "$ENV_FILE" "$backup_dir/deployment.env"
  install -m 644 "$OPS_DIR/docker-compose.yml" "$backup_dir/docker-compose.yml"
  date -Iseconds > "$backup_dir/COMPLETE"
  printf '%s\n' "$backup_dir" > "$ORBIT_SHOP_DATA_DIR/state/last-backup"
  printf '%s\n' "$backup_dir"
}
