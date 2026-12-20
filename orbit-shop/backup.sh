#!/usr/bin/env bash
set -euo pipefail
umask 077
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"

require_root
require_commands docker
lock_operation
load_env
ensure_data_dirs

backup_dir=$(create_pg_backup)
printf 'PostgreSQL 一致性备份完成：%s\n' "$backup_dir"
