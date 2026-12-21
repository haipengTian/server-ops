#!/usr/bin/env bash
set -euo pipefail
umask 077
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

require_root
require_commands docker
lock_operation
load_env
ensure_site_files

docker pull "$GET_SESSION_IMAGE"
compose up -d --force-recreate --wait
printf 'get-session 已更新并重新加载（%s）\n' "$GET_SESSION_ORIGIN"
