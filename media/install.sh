#!/usr/bin/env bash
# 初次安装 MoviePilot + Emby；不覆盖正在运行的实例。
set -euo pipefail
umask 077
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

require_root
lock_operation
load_env
check_docker
require_commands ss

running=$(compose ps --status running -q)
[[ -z $running ]] || die '已有运行中的 media 容器；安装已取消。更新请用 update.sh'

for port in "$MP_HOST_PORT" "$EMBY_HOST_PORT" "$EMBY_302_HOST_PORT" "$OPENLIST_HOST_PORT" "$MCP_HOST_PORT"; do
  listeners=$(ss -H -ltn "sport = :$port")
  [[ -z $listeners ]] || die "本机端口 $port 已被占用"
done

ensure_data_dirs

compose pull --ignore-buildable
compose build media-mcp

finish() {
  local status=$?
  if (( status != 0 )); then
    compose stop || printf '停止失败，请检查 Docker 与 media 容器状态。\n' >&2
    printf '安装未完成，数据已保留。请查看 docker compose 日志后重试。\n' >&2
  fi
  exit "$status"
}
trap finish EXIT

compose up -d
wait_ready

printf '\n部署就绪：\n'
printf '  MoviePilot：http://127.0.0.1:%s （首次打开网页按向导创建超级管理员）\n' "$MP_HOST_PORT"
printf '  Emby      ：http://127.0.0.1:%s\n' "$EMBY_HOST_PORT"
printf '\n下一步：\n'
printf '  1. 为 %s 与 %s 添加指向本机公网 IP 的 DNS A 记录\n' "$MP_DOMAIN" "$EMBY_DOMAIN"
printf '  2. 运行：sudo bash media/setup-nginx.sh\n'
