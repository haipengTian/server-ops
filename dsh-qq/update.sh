#!/usr/bin/env bash
# 升级或同步插件：修改 .env 的 DSH_VERSION / QFISH_VERSION，或拉取新代码后运行本脚本。
# 数据在 DSH_QQ_DATA_DIR（默认 /opt/dsh-qq），重建镜像不会丢失人设、记忆、表情库和微博推送规则。
set -euo pipefail
cd "$(dirname "$0")"
. ./lib.sh

require_root
load_env
check_snowluma_network
fix_data_perms

echo "== 用 DSH_VERSION=${DSH_VERSION} 重新构建并启动 dsh-qq 与 weibo-notify"
docker compose up -d --build
docker image prune -f >/dev/null
wait_ready
wait_weibo_notify_ready

echo "== 同步 qfish@${QFISH_VERSION} 与 dsh-weibo-query 插件"
docker compose exec -T dsh-qq dsh plugin --profile web add "qfish@${QFISH_VERSION}"
docker compose exec -T dsh-qq dsh plugin --profile web add /opt/dsh-weibo-query
docker compose restart dsh-qq >/dev/null
wait_ready

echo "容器已更新并重启，查看最新地址：./console-url.sh"
