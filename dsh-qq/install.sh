#!/usr/bin/env bash
# 第 1 步：构建镜像、启动独立的 dsh-qq 容器，并自动安装 qfish 插件
set -euo pipefail
cd "$(dirname "$0")"
. ./lib.sh

require_root
load_env
command -v docker >/dev/null || { echo "没有找到 docker" >&2; exit 1; }
check_snowluma_network

# 端口被别的程序占用就提前退出（自己已在运行的 dsh-qq 容器除外）
if [ -z "$(docker compose ps --status running -q dsh-qq 2>/dev/null)" ]; then
  for port in "${DSH_QQ_HOST_PORT}" "${QFISH_CONSOLE_PORT}"; do
    if ss -tln | awk '{print $4}' | grep -qE "[:.]${port}\$"; then
      echo "❌ 端口 ${port} 已被占用，请在 .env 里换一个端口" >&2
      exit 1
    fi
  done
fi

# 数据目录：容器里以 node 用户（uid 1000）运行
mkdir -p "${DSH_QQ_DATA_DIR}/home" "${DSH_QQ_DATA_DIR}/workspace"
chown -R 1000:1000 "${DSH_QQ_DATA_DIR}"
chmod 750 "${DSH_QQ_DATA_DIR}"
fix_data_perms

echo "== 构建并启动 dsh-qq（DSH ${DSH_VERSION}，首次构建需下载依赖和 ffmpeg）"
docker compose up -d --build
wait_ready

# 自动安装 qfish 插件（已安装则跳过）
PROFILE_PKG="${DSH_QQ_DATA_DIR}/home/profiles/web/package.json"
if ! grep -q '"qfish"' "$PROFILE_PKG" 2>/dev/null; then
  echo "== 安装 qfish@${QFISH_VERSION} 插件"
  docker compose exec -T dsh-qq dsh plugin --profile web add "qfish@${QFISH_VERSION}"
  echo "== 重启 dsh-qq 让 qfish 生效"
  docker compose restart dsh-qq >/dev/null
  wait_ready
else
  echo "== qfish 已安装，跳过"
fi

echo
echo "下一步：运行 ./setup-config.sh 生成并填写模型、SnowLuma 和测试群白名单配置"
