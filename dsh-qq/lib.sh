#!/usr/bin/env bash
# 各脚本共用的函数；由其他脚本 source，不单独运行

ensure_env_key() {
  local key="$1"
  local default_val="$2"
  if ! grep -qE "^${key}=" .env; then
    printf '%s=%s\n' "$key" "$default_val" >> .env
  fi
}

load_env() {
  if [ ! -f .env ]; then
    cp .env.example .env
    echo "已从 .env.example 生成 .env（需要改端口、版本或网络名就编辑它）"
  fi
  # 自动补齐新增的微博推送配置项，并确保管理密码存在
  ensure_env_key WEIBO_NOTIFY_WEB_PORT 18789
  ensure_env_key WEIBO_NOTIFY_NETWORK maibot-notify
  ensure_env_key WEIBO_PANEL_URL https://wb.thpvip.com
  ensure_env_key WEIBO_PANEL_API_URL http://weibo-checkin:8787
  ensure_env_key WEIBO_PANEL_USER ""
  ensure_env_key WEIBO_PANEL_PASSWORD ""
  ensure_env_key WEIBO_NOTIFY_ADMIN_PASSWORD ""

  # 若本机存在 /opt/weibo-checkin/.env 且尚未同步面板账号密码，自动同步供 AI 主动实时查询（绝不打印密钥）
  if [ -f /opt/weibo-checkin/.env ]; then
    if grep -qE '^WEIBO_PANEL_USER=[[:space:]]*$' .env; then
      local wb_u
      wb_u="$(sed -nE 's/^PANEL_USER=(.+)$/\1/p' /opt/weibo-checkin/.env | head -1 | tr -d '\r')"
      if [ -n "$wb_u" ]; then
        sed -i "s|^WEIBO_PANEL_USER=.*|WEIBO_PANEL_USER=${wb_u}|" .env
      fi
    fi
    if grep -qE '^WEIBO_PANEL_PASSWORD=[[:space:]]*$' .env; then
      local wb_p
      wb_p="$(sed -nE 's/^PANEL_PASSWORD=(.+)$/\1/p' /opt/weibo-checkin/.env | head -1 | tr -d '\r')"
      if [ -n "$wb_p" ]; then
        sed -i "s|^WEIBO_PANEL_PASSWORD=.*|WEIBO_PANEL_PASSWORD=${wb_p}|" .env
        chmod 600 .env
        echo "已自动同步同机 weibo-checkin 面板只读查询凭据到 .env（权限 600）"
      fi
    fi
  fi

  if grep -qE '^WEIBO_NOTIFY_ADMIN_PASSWORD=[[:space:]]*$' .env; then
    local gen_pwd
    gen_pwd="$(openssl rand -hex 16 2>/dev/null || head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n')"
    sed -i "s|^WEIBO_NOTIFY_ADMIN_PASSWORD=.*|WEIBO_NOTIFY_ADMIN_PASSWORD=${gen_pwd}|" .env
    chmod 600 .env
    echo "已自动生成微博推送面板管理密码并保存到 .env（权限 600）"
  fi

  set -a
  # shellcheck disable=SC1091
  . ./.env
  set +a
  : "${DSH_VERSION:?.env 缺少 DSH_VERSION}"
  QFISH_VERSION="${QFISH_VERSION:-0.3.39}"
  DSH_QQ_HOST_PORT="${DSH_QQ_HOST_PORT:-3082}"
  QFISH_CONSOLE_PORT="${QFISH_CONSOLE_PORT:-3083}"
  WEIBO_NOTIFY_WEB_PORT="${WEIBO_NOTIFY_WEB_PORT:-18789}"
  DSH_QQ_DATA_DIR="${DSH_QQ_DATA_DIR:-/opt/dsh-qq}"
  SNOWLUMA_NETWORK="${SNOWLUMA_NETWORK:-maibot-qq_default}"
  WEIBO_NOTIFY_NETWORK="${WEIBO_NOTIFY_NETWORK:-maibot-notify}"
}

fix_data_perms() {
  mkdir -p "${DSH_QQ_DATA_DIR}/home" "${DSH_QQ_DATA_DIR}/workspace" "${DSH_QQ_DATA_DIR}/weibo-notify"
  chown -R 1000:1000 "${DSH_QQ_DATA_DIR}/home" "${DSH_QQ_DATA_DIR}/weibo-notify"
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
  if ! docker network inspect "${WEIBO_NOTIFY_NETWORK}" >/dev/null 2>&1; then
    echo "== 创建内部推送网络 ${WEIBO_NOTIFY_NETWORK}"
    docker network create --internal "${WEIBO_NOTIFY_NETWORK}" >/dev/null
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

wait_weibo_notify_ready() {
  printf '等待 weibo-notify 启动'
  for _ in $(seq 1 30); do
    local code
    code="$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:${WEIBO_NOTIFY_WEB_PORT}/health" || true)"
    if [ "$code" = "200" ]; then
      echo
      echo "✅ weibo-notify 已在 127.0.0.1:${WEIBO_NOTIFY_WEB_PORT} 就绪"
      return 0
    fi
    printf '.'
    sleep 2
  done
  echo
  echo "❌ weibo-notify 1 分钟内没有响应，最近日志：" >&2
  docker compose logs --tail 40 weibo-notify >&2
  return 1
}
