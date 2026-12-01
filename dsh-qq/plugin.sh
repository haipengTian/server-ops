#!/usr/bin/env bash
# 管理 dsh-qq 插件：在容器里运行 `dsh plugin --profile web ...`，改动后自动重启容器。
# 用法：./plugin.sh list    ./plugin.sh add qfish@0.3.39    ./plugin.sh remove qfish
set -euo pipefail
cd "$(dirname "$0")"
. ./lib.sh

require_root
load_env

if [ $# -eq 0 ]; then
  sed -n '3p' "$0" | sed 's/^# //'
  exit 1
fi
if [ -z "$(docker compose ps --status running -q dsh-qq 2>/dev/null)" ]; then
  echo "dsh-qq 没有在运行，先 ./install.sh 或 ./update.sh" >&2
  exit 1
fi

docker compose exec -T dsh-qq dsh plugin --profile web "$@"

case "$1" in
  add|remove|rm|uninstall|update|up|upgrade|allow-version)
    echo "== 重启 dsh-qq 让插件生效"
    docker compose restart dsh-qq >/dev/null
    wait_ready
    echo "查看新地址：./console-url.sh"
    ;;
esac
