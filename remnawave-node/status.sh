#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR=$(cd -- "$(dirname -- "$0")" && pwd)
NODE_PORT="2222"
PROXY_PORT="443"
PANEL_IP=""

if [[ -f "$SCRIPT_DIR/.env" ]]; then
  while IFS='=' read -r k v; do
    case "$k" in
      NODE_PORT) [[ -n "$v" ]] && NODE_PORT=${v//\"/} ;;
      PROXY_PORT) [[ -n "$v" ]] && PROXY_PORT=${v//\"/} ;;
      PANEL_IP) [[ -n "$v" ]] && PANEL_IP=${v//\"/} ;;
    esac
  done < <(grep -E '^(NODE_PORT|PROXY_PORT|PANEL_IP)=' "$SCRIPT_DIR/.env" || true)
fi

echo "=== 容器状态 ==="
docker compose -f "$SCRIPT_DIR/docker-compose.yml" ps

echo ""
echo "=== 端口监听 (NODE=${NODE_PORT}, PROXY=${PROXY_PORT}) ==="
ss -lntp "( sport = :${NODE_PORT} or sport = :${PROXY_PORT} )" || true

echo ""
echo "=== TCP 拥塞控制与内存 ==="
printf 'BBR: %s | qdisc: %s\n' \
  "$(sysctl -n net.ipv4.tcp_congestion_control 2>/dev/null || echo unknown)" \
  "$(sysctl -n net.core.default_qdisc 2>/dev/null || echo unknown)"
free -h

echo ""
echo "=== 防火墙规则摘要 ==="
if command -v firewall-cmd >/dev/null 2>&1 && systemctl is-active --quiet firewalld; then
  zone=$(firewall-cmd --get-default-zone)
  echo "firewalld zone: $zone"
  firewall-cmd --zone="$zone" --list-ports
  firewall-cmd --zone="$zone" --list-rich-rules
elif command -v ufw >/dev/null 2>&1; then
  ufw status numbered
else
  echo "未运行 firewalld/ufw，请确认云安全组已仅对 ${PANEL_IP:-面板IP} 放行 ${NODE_PORT}/tcp"
fi
