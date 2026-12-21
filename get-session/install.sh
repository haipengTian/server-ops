#!/usr/bin/env bash
set -euo pipefail
umask 077
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

require_root
require_commands docker ss
lock_operation
load_env
ensure_site_files

docker pull "$GET_SESSION_IMAGE"
compose up -d --force-recreate --wait

printf 'get-session 静态容器已启动并通过健康检查（127.0.0.1:%s）\n' "$GET_SESSION_HOST_PORT"
printf '下一步：执行 sudo bash setup-nginx.sh 配置 %s HTTPS 入口。\n' "$GET_SESSION_ORIGIN"
