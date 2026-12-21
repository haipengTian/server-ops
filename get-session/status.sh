#!/usr/bin/env bash
set -euo pipefail
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

require_root
load_env
compose ps

printf '配置镜像：%s\n' "$GET_SESSION_IMAGE"
printf '公网地址：%s\n' "$GET_SESSION_ORIGIN"
printf '本机监听：127.0.0.1:%s\n' "$GET_SESSION_HOST_PORT"

if command -v curl >/dev/null 2>&1; then
  code=$(curl --noproxy '*' --silent --max-time 5 -o /dev/null -w '%{http_code}' "http://127.0.0.1:$GET_SESSION_HOST_PORT/healthz" || true)
  printf '本地健康检查：HTTP %s\n' "$code"
fi
