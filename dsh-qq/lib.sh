#!/usr/bin/env bash
# 各脚本共用的函数；由其他脚本 source，不单独运行

load_env() {
  if [ ! -f .env ]; then
    cp .env.example .env
    echo "已从 .env.example 生成 .env（需要改端口、版本或网络名就编辑它）"
  fi
  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
  : "${DSH_VERSION:?.env 缺少 DSH_VERSION}"
  QFISH_VERSION="${QFISH_VERSION:-0.3.39}"
  DSH_QQ_HOST_PORT="${DSH_QQ_HOST_PORT:-3082}"
  QFISH_CONSOLE_PORT="${QFISH_CONSOLE_PORT:-3083}"
  DSH_QQ_DATA_DIR="${DSH_QQ_DATA_DIR:-/opt/dsh-qq}"
  SNOWLUMA_NETWORK="${SNOWLUMA_NETWORK:-maibot-qq_default}"
}

fix_data_perms() {
  chown -R 1000:1000 "${DSH_QQ_DATA_DIR}/home"
  if [ -f "${DSH_QQ_DATA_DIR}/home/.credentials.yaml" ]; then
    chmod 600 "${DSH_QQ_DATA_DIR}/home/.credentials.yaml"
  fi
}

require_root() {
  [ "$(id -u)" -eq 0 ] || { echo "请用 root 运行" >&2; exit 1; }
}

check_snowluma_network() {
  if ! docker network inspect "${SNOWLUMA_NETWORK}" >/dev/null 2>&1; then
    echo "❌ 没有找到 Docker 网络 ${SNOWLUMA_NETWORK}" >&2
    echo "   请先确认 maibot-qq（SnowLuma）正在运行，或在 .env 里把 SNOWLUMA_NETWORK 改成实际网络名（docker network ls 查看）" >&2
    exit 1
  fi
}

wait_ready() {
  printf '等待 dsh-qq 启动'
  for _ in $(seq 1 60); do
    local code
    code="$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:${DSH_QQ_HOST_PORT}/" || true)"
    if [ "$code" != "000" ]; then
      echo
      echo "✅ dsh-qq 已在 127.0.0.1:${DSH_QQ_HOST_PORT} 响应（HTTP ${code}）"
      return 0
    fi
    printf '.'
    sleep 2
  done
  echo
  echo "❌ 2 分钟内没有响应，最近日志：" >&2
  docker compose logs --tail 40 dsh-qq >&2
  return 1
}
