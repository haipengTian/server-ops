#!/usr/bin/env bash
# 升级 DSH 或 qfish：先在 .env 修改 DSH_VERSION / QFISH_VERSION，再运行本脚本。
# 数据在 DSH_QQ_DATA_DIR（默认 /opt/dsh-qq），重启和重建镜像不会丢失人设和记忆。
set -euo pipefail
cd "$(dirname "$0")"
. ./lib.sh

require_root
load_env
check_snowluma_network
fix_data_perms

echo "== 用 DSH_VERSION=${DSH_VERSION} 重新构建并启动 dsh-qq"
docker compose up -d --build
docker image prune -f >/dev/null
wait_ready

echo "== 同步 qfish@${QFISH_VERSION}"
docker compose exec -T dsh-qq dsh plugin --profile web add "qfish@${QFISH_VERSION}"
docker compose restart dsh-qq >/dev/null
wait_ready

echo "容器已重启，查看最新地址：./console-url.sh"
