#!/usr/bin/env bash
# 第 3 步：打印 SSH 隧道命令、qfish 控制台地址、以及 DSH Web 登录地址。
# 这些网址里的令牌等同于密码，只在自己的浏览器打开，不要分享给别人。
set -euo pipefail
cd "$(dirname "$0")"
. ./lib.sh

load_env

echo "=== 1. 本机建 SSH 隧道（在 Windows PowerShell 运行）==="
echo
echo "  ssh -N -L ${DSH_QQ_HOST_PORT}:127.0.0.1:${DSH_QQ_HOST_PORT} -L ${QFISH_CONSOLE_PORT}:127.0.0.1:${QFISH_CONSOLE_PORT} root@你的服务器地址"
echo

echo "=== 2. qfish 控制台（改人设/心情/记忆/黑话/看运行日志）==="
echo
PATCH="${DSH_QQ_DATA_DIR}/home/profiles/web/cordis.patch.yml"
TOKEN_FILE="${DSH_QQ_DATA_DIR}/home/profiles/web/onebot-data/console-token.txt"
qfish_token=""

if [ -f "$PATCH" ]; then
  qfish_token="$(sed -nE "s/^[[:space:]]*consoleToken:[[:space:]]*['\"]?([^'\"#[:space:]]+)['\"]?.*/\1/p" "$PATCH" | head -1 || true)"
fi
if [ -z "$qfish_token" ] && [ -f "$TOKEN_FILE" ]; then
  qfish_token="$(tr -d '[:space:]' < "$TOKEN_FILE")"
fi
if [ -z "$qfish_token" ]; then
  qfish_token="$(docker compose logs --no-log-prefix dsh-qq 2>/dev/null \
    | sed 's/\x1b\[[0-9;]*m//g' \
    | grep -oE '\?t=[^[:space:]"'\''<>()]+' \
    | tail -1 \
    | sed 's/^?t=//' || true)"
fi

if [ -n "$qfish_token" ]; then
  echo "  http://127.0.0.1:${QFISH_CONSOLE_PORT}/?t=${qfish_token}"
else
  echo "  暂未找到 qfish 控制台令牌。检查容器日志：docker compose logs --tail 40 dsh-qq"
fi
echo

echo "=== 3. DSH Web 管理页（看底层会话与模型设置）==="
echo
line="$(docker compose logs --no-log-prefix dsh-qq 2>/dev/null \
  | sed 's/\x1b\[[0-9;]*m//g' \
  | grep -F 'dsh web: http' \
  | tail -1 || true)"
raw="$(printf '%s' "$line" | grep -oE "https?://[^[:space:]\"'<>()]+" | head -1 || true)"

if [ -n "$raw" ]; then
  local_url="$(printf '%s' "$raw" | sed -E "s|^https?://[^/?#]+|http://127.0.0.1:${DSH_QQ_HOST_PORT}|")"
  echo "  SSH 隧道：${local_url}"
  if [ -n "${DSH_QQ_DOMAIN:-}" ]; then
    domain_url="$(printf '%s' "$raw" | sed -E "s|^https?://[^/?#]+|https://${DSH_QQ_DOMAIN}|")"
    echo "  域名访问：${domain_url}"
  fi
else
  echo "  暂未在日志里找到 DSH 登录网址。检查日志：docker compose logs --tail 30 dsh-qq"
fi
echo
echo "⚠️  以上带 token 的网址等同于密码，不要发到群里。"
