#!/usr/bin/env bash
set -euo pipefail
umask 077
# shellcheck source=lib.sh
source "$(dirname -- "$0")/lib.sh"
require_root
lock_operation
require_commands systemctl
command -v fail2ban-client >/dev/null ||
  die '缺少 fail2ban-client；AlmaLinux 可执行：dnf install -y epel-release && dnf install -y fail2ban fail2ban-firewalld'

filter_src="$OPS_DIR/fail2ban/sub2api-auth.conf"
jail_src="$OPS_DIR/fail2ban/sub2api-auth.jail.conf"
[[ -f $filter_src && -f $jail_src ]] || die '缺少 fail2ban 模板文件'

filter_dst=/etc/fail2ban/filter.d/sub2api-auth.conf
jail_dst=/etc/fail2ban/jail.d/sub2api-auth.conf
access_log=/var/log/nginx/sub2api-access.log

saved=$(mktemp -d)
[[ ! -f $filter_dst ]] || cp -p -- "$filter_dst" "$saved/filter.conf"
[[ ! -f $jail_dst ]] || cp -p -- "$jail_dst" "$saved/jail.conf"
completed=false
restore_on_exit() {
  local status=$?
  trap - EXIT
  if [[ $completed != true ]]; then
    if [[ -f $saved/filter.conf ]]; then
      cp -p -- "$saved/filter.conf" "$filter_dst"
    else
      rm -f -- "$filter_dst"
    fi
    if [[ -f $saved/jail.conf ]]; then
      cp -p -- "$saved/jail.conf" "$jail_dst"
    else
      rm -f -- "$jail_dst"
    fi
    if fail2ban-client -t >/dev/null 2>&1; then
      systemctl reload fail2ban >/dev/null 2>&1 || systemctl restart fail2ban >/dev/null 2>&1 || status=1
    fi
    printf 'fail2ban 配置未完成，已恢复本次修改的文件。\n' >&2
  fi
  rm -rf -- "$saved"
  exit "$status"
}
trap restore_on_exit EXIT

mkdir -p /etc/fail2ban/filter.d /etc/fail2ban/jail.d /var/log/nginx
if [[ ! -e $access_log ]]; then
  touch "$access_log"
  chmod 644 "$access_log"
  if command -v restorecon >/dev/null 2>&1; then
    restorecon "$access_log" >/dev/null 2>&1 || true
  fi
fi

cp "$filter_src" "$filter_dst"
cp "$jail_src" "$jail_dst"
chmod 644 "$filter_dst" "$jail_dst"

fail2ban-client -t
systemctl enable --now fail2ban
if ! fail2ban-client reload sub2api-auth >/dev/null 2>&1; then
  systemctl reload fail2ban || systemctl restart fail2ban
fi
fail2ban-client status sub2api-auth

completed=true
printf 'fail2ban 防爆破规则已启用（监控 %s）。\n' "$access_log"
