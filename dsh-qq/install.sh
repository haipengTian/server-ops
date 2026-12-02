#!/usr/bin/env bash
# 第 1 步：构建镜像、启动 dsh-qq 与 weibo-notify，并自动安装 qfish 与 dsh-weibo-query 插件
set -euo pipefail
cd "$(dirname "$0")"
. ./lib.sh

require_root
load_env
command -v docker >/dev/null || { echo "没有找到 docker" >&2; exit 1; }
check_snowluma_network

# 端口被别的程序占用就提前退出（自己已在运行的容器除外）
if [ -z "$(docker compose ps --status running -q dsh-qq 2>/dev/null)" ]; then
  for port in "${DSH_QQ_HOST_PORT}" "${QFISH_CONSOLE_PORT}"; do
    if ss -tln | awk '{print $4}' | grep -qE "[:.]${port}\$"; then
      echo "❌ 端口 ${port} 已被占用，请在 .env 里换一个端口" >&2
      exit 1
    fi
  done
fi
if [ -z "$(docker compose ps --status running -q weibo-notify 2>/dev/null)" ]; then
  if ss -tln | awk '{print $4}' | grep -qE "[:.]${WEIBO_NOTIFY_WEB_PORT}\$"; then
    echo "❌ 端口 ${WEIBO_NOTIFY_WEB_PORT} 已被占用，请在 .env 里换一个 WEIBO_NOTIFY_WEB_PORT" >&2
    exit 1
  fi
fi

# 数据目录：容器里以 uid 1000 运行
mkdir -p "${DSH_QQ_DATA_DIR}/home" "${DSH_QQ_DATA_DIR}/workspace" "${DSH_QQ_DATA_DIR}/weibo-notify"
chown -R 1000:1000 "${DSH_QQ_DATA_DIR}"
chmod 750 "${DSH_QQ_DATA_DIR}"
fix_data_perms

echo "== 构建并启动 dsh-qq（DSH ${DSH_VERSION}）与 weibo-notify"
docker compose up -d --build
wait_ready
wait_weibo_notify_ready

# 自动安装 qfish 与 dsh-weibo-query 插件
PROFILE_PKG="${DSH_QQ_DATA_DIR}/home/profiles/web/package.json"
need_restart=0
if ! grep -q '"qfish"' "$PROFILE_PKG" 2>/dev/null; then
  echo "== 安装 qfish@${QFISH_VERSION} 插件"
  docker compose exec -T dsh-qq dsh plugin --profile web add "qfish@${QFISH_VERSION}"
  need_restart=1
fi
if ! grep -q '"dsh-weibo-query"' "$PROFILE_PKG" 2>/dev/null; then
  echo "== 安装 dsh-weibo-query（QQ 内 AI 查微博签到工具）"
  docker compose exec -T dsh-qq dsh plugin --profile web add /opt/dsh-weibo-query
  need_restart=1
fi

if [ "$need_restart" -eq 1 ]; then
  echo "== 重启 dsh-qq 让插件生效"
  docker compose restart dsh-qq >/dev/null
  wait_ready
fi

echo
echo "✅ dsh-qq 与 weibo-notify 已就绪。"
echo "   下一步：运行 ./setup-config.sh 检查配置，或运行 ./console-url.sh 查看各管理面板地址。"
