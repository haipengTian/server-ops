#!/usr/bin/env bash
set -euo pipefail

# Remnawave 节点主机加固脚本：
# 1) 开启 BBR + fq 与 TCP 优化（适合跨境弱网与小内存 VPS）
# 2) 配置 firewalld / ufw：仅允许 Remnawave 面板 IP 访问 NODE_PORT，公网仅开放 PROXY_PORT 与 SSH
# 3) 自动探测当前 SSH 端口并提前放行，避免误锁 SSH

PANEL_IP=""
NODE_PORT="2222"
PROXY_PORT="443"
SSH_PORT=""
FIREWALL_ZONE=""
DRY_RUN=0

usage() {
  cat <<'EOF'
用法: sudo bash harden.sh --panel-ip <面板IPv4> [选项]

选项:
  --panel-ip <IPv4>      Remnawave 面板服务器公网 IPv4（必填，或从同目录 .env 读取 PANEL_IP）
  --node-port <端口>     节点控制端口（默认 2222，仅对该 PANEL_IP 放行）
  --proxy-port <端口>    对外代理端口（默认 443）
  --ssh-port <端口>      当前 SSH 端口（默认自动检测 sshd 配置，检测不到时回退 22）
  --firewall-zone <区域> 指定 firewalld 区域（默认自动读取默认区域）
  --dry-run              仅打印将执行的配置，不修改主机状态
  -h, --help             显示帮助
EOF
}

die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

valid_ipv4() {
  local ip=$1 o1 o2 o3 o4
  [[ $ip =~ ^([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})\.([0-9]{1,3})$ ]] || return 1
  o1=${BASH_REMATCH[1]} o2=${BASH_REMATCH[2]} o3=${BASH_REMATCH[3]} o4=${BASH_REMATCH[4]}
  (( o1 <= 255 && o2 <= 255 && o3 <= 255 && o4 <= 255 ))
}

valid_port() {
  local p=$1
  [[ $p =~ ^[0-9]+$ ]] && (( p >= 1 && p <= 65535 ))
}

SCRIPT_DIR=$(cd -- "$(dirname -- "$0")" && pwd)
if [[ -f "$SCRIPT_DIR/.env" ]]; then
  while IFS='=' read -r k v; do
    case "$k" in
      PANEL_IP) [[ -n "$PANEL_IP" ]] || PANEL_IP=${v//\"/} ;;
      NODE_PORT) [[ -n "$v" ]] && NODE_PORT=${v//\"/} ;;
      PROXY_PORT) [[ -n "$v" ]] && PROXY_PORT=${v//\"/} ;;
    esac
  done < <(grep -E '^(PANEL_IP|NODE_PORT|PROXY_PORT)=' "$SCRIPT_DIR/.env" || true)
fi

while [[ $# -gt 0 ]]; do
  case "$1" in
    --panel-ip) PANEL_IP=${2:-}; shift 2 ;;
    --node-port) NODE_PORT=${2:-}; shift 2 ;;
    --proxy-port) PROXY_PORT=${2:-}; shift 2 ;;
    --ssh-port) SSH_PORT=${2:-}; shift 2 ;;
    --firewall-zone) FIREWALL_ZONE=${2:-}; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "未知参数: $1" ;;
  esac
done

valid_ipv4 "$PANEL_IP" || die "请通过 --panel-ip 或 .env 提供合法的面板 IPv4（例如 107.173.58.219）"
valid_port "$NODE_PORT" || die "NODE_PORT 不合法: $NODE_PORT"
valid_port "$PROXY_PORT" || die "PROXY_PORT 不合法: $PROXY_PORT"
[[ "$NODE_PORT" != "$PROXY_PORT" ]] || die "NODE_PORT 与 PROXY_PORT 不能相同"

if [[ -z "$SSH_PORT" ]]; then
  if command -v sshd >/dev/null 2>&1; then
    SSH_PORT=$(sshd -T 2>/dev/null | awk '/^port /{print $2; exit}' || true)
  fi
  SSH_PORT=${SSH_PORT:-22}
fi
valid_port "$SSH_PORT" || die "SSH 端口不合法: $SSH_PORT"

if (( DRY_RUN == 0 )) && [[ $(id -u) -ne 0 ]]; then
  die "请使用 root 或 sudo 运行本脚本（或加 --dry-run 预览）"
fi

run_cmd() {
  if (( DRY_RUN == 1 )); then
    printf '[dry-run] %s\n' "$*"
  else
    "$@"
  fi
}

echo "==> 1. 配置 BBR + fq 与 TCP 优化 (/etc/sysctl.d/99-remnawave-node.conf)"
SYSCTL_CONTENT=$(cat <<'EOF'
# Managed by server-ops/remnawave-node
net.core.default_qdisc = fq
net.ipv4.tcp_congestion_control = bbr
net.ipv4.tcp_fastopen = 3
net.ipv4.tcp_slow_start_after_idle = 0
net.ipv4.conf.all.rp_filter = 1
net.ipv4.conf.default.rp_filter = 1
net.ipv4.icmp_echo_ignore_broadcasts = 1
EOF
)

if (( DRY_RUN == 1 )); then
  printf '[dry-run] 写入 /etc/sysctl.d/99-remnawave-node.conf:\n%s\n' "$SYSCTL_CONTENT"
  printf '[dry-run] sysctl --system\n'
else
  modprobe tcp_bbr 2>/dev/null || true
  printf '%s\n' "$SYSCTL_CONTENT" > /etc/sysctl.d/99-remnawave-node.conf
  sysctl --system >/dev/null
  printf '当前拥塞控制: %s (qdisc: %s)\n' \
    "$(sysctl -n net.ipv4.tcp_congestion_control)" \
    "$(sysctl -n net.core.default_qdisc)"
fi

echo "==> 2. 配置主机防火墙（SSH=${SSH_PORT}, PROXY=${PROXY_PORT}, NODE=${NODE_PORT} 仅限 ${PANEL_IP}）"
RICH_RULE="rule family=\"ipv4\" source address=\"${PANEL_IP}/32\" port port=\"${NODE_PORT}\" protocol=\"tcp\" accept"

if command -v firewall-cmd >/dev/null 2>&1; then
  if (( DRY_RUN == 0 )) && ! systemctl is-active --quiet firewalld; then
    run_cmd systemctl enable --now firewalld
  fi
  if [[ -z "$FIREWALL_ZONE" ]]; then
    if (( DRY_RUN == 1 )); then
      FIREWALL_ZONE="public"
    else
      FIREWALL_ZONE=$(firewall-cmd --get-default-zone 2>/dev/null || echo "public")
    fi
  fi
  echo "使用 firewalld 区域: $FIREWALL_ZONE"
  run_cmd firewall-cmd --permanent --zone="$FIREWALL_ZONE" --add-port="${SSH_PORT}/tcp"
  run_cmd firewall-cmd --permanent --zone="$FIREWALL_ZONE" --add-port="${PROXY_PORT}/tcp"
  # 确保存量公网 NODE_PORT 规则被移除，仅保留指向面板 IP 的白名单规则
  if (( DRY_RUN == 1 )); then
    printf '[dry-run] firewall-cmd --permanent --zone=%s --remove-port=%s/tcp || true\n' "$FIREWALL_ZONE" "$NODE_PORT"
  else
    firewall-cmd --permanent --zone="$FIREWALL_ZONE" --remove-port="${NODE_PORT}/tcp" >/dev/null 2>&1 || true
  fi
  run_cmd firewall-cmd --permanent --zone="$FIREWALL_ZONE" --add-rich-rule="$RICH_RULE"
  run_cmd firewall-cmd --reload
elif command -v ufw >/dev/null 2>&1; then
  echo "使用 ufw 防火墙"
  run_cmd ufw allow "${SSH_PORT}/tcp" comment "SSH"
  run_cmd ufw allow "${PROXY_PORT}/tcp" comment "Remnawave Proxy"
  run_cmd ufw delete allow "${NODE_PORT}/tcp" || true
  run_cmd ufw allow from "${PANEL_IP}" to any port "${NODE_PORT}" proto tcp comment "Remnawave Panel Only"
  if (( DRY_RUN == 0 )); then
    ufw --force enable
  else
    printf '[dry-run] ufw --force enable\n'
  fi
else
  echo "WARN: 未检测到 firewalld 或 ufw。请在云厂商安全组严格配置：" >&2
  echo "  - 仅放行 ${PANEL_IP}/32 访问 TCP ${NODE_PORT}" >&2
  echo "  - 放行 TCP ${PROXY_PORT} 与 SSH TCP ${SSH_PORT}" >&2
fi

echo "==> 加固完成。注意：云厂商后台安全组同样需仅对 ${PANEL_IP}/32 放行 TCP ${NODE_PORT}。"
