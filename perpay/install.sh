#!/usr/bin/env bash
set -euo pipefail
umask 077
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

require_root
require_commands docker ss
lock_operation
load_env
ensure_data_dirs

docker pull "$PERPAY_IMAGE"
compose up -d --force-recreate --wait app
compose up -d --force-recreate backup
printf '%s\n' "$PERPAY_IMAGE" > "$PERPAY_DATA_DIR/state/current-image"

printf 'PerPay 容器已启动并通过健康检查（127.0.0.1:%s）\n' "$PERPAY_HOST_PORT"
printf '提示：首次创建管理员所需的一次性 setup_token 请查看：\n'
printf '  sudo docker compose -f %s/docker-compose.yml --env-file %s logs --tail=80 app\n' "$OPS_DIR" "$ENV_FILE"
printf '下一步：执行 sudo bash setup-nginx.sh 配置 %s HTTPS 入口。\n' "$PERPAY_ORIGIN"
