#!/usr/bin/env bash
set -euo pipefail

ROOT=$(cd -- "$(dirname -- "$0")/.." && pwd)

echo "==> Checking shell syntax"
for script in harden.sh check-sni.sh status.sh tests/run.sh; do
  bash -n "$ROOT/$script"
done

if command -v shellcheck >/dev/null 2>&1; then
  echo "==> Running shellcheck"
  shellcheck "$ROOT/harden.sh" "$ROOT/check-sni.sh" "$ROOT/status.sh" "$ROOT/tests/run.sh"
fi

echo "==> Validating docker-compose.yml with synthetic SECRET_KEY"
if grep -qE '^[[:space:]]*init:[[:space:]]*true' "$ROOT/docker-compose.yml"; then
  echo "remnanode uses s6-overlay and must not set init: true" >&2
  exit 1
fi
SECRET_KEY="synthetic-base64-secret-for-validation" \
  docker compose --env-file "$ROOT/.env.example" -f "$ROOT/docker-compose.yml" config --quiet

echo "==> Validating reality-profile.example.json"
python3 - "$ROOT/reality-profile.example.json" <<'PY'
import json, sys
from pathlib import Path

doc = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
assert doc["log"]["loglevel"] == "warning"
inbound = doc["inbounds"][0]
assert inbound["port"] == 443
assert inbound["protocol"] == "vless"
assert inbound["streamSettings"]["security"] == "reality"
assert inbound["sniffing"]["routeOnly"] is True

rules = doc["routing"]["rules"]
assert any(r.get("protocol") == ["bittorrent"] and r.get("outboundTag") == "BLOCK" for r in rules)
assert any(r.get("ip") == ["geoip:private"] and r.get("outboundTag") == "BLOCK" for r in rules)
assert any("25" in str(r.get("port", "")) and r.get("outboundTag") == "BLOCK" for r in rules)
print("reality-profile.example.json OK")
PY

echo "==> Testing harden.sh --dry-run validation and panel IP restriction"
if bash "$ROOT/harden.sh" --panel-ip "not-an-ip" --dry-run >/dev/null 2>&1; then
  echo "harden.sh unexpectedly accepted invalid IP" >&2
  exit 1
fi
if bash "$ROOT/harden.sh" --panel-ip "107.173.58.219" --node-port 443 --proxy-port 443 --dry-run >/dev/null 2>&1; then
  echo "harden.sh unexpectedly accepted colliding ports" >&2
  exit 1
fi
dry_out=$(bash "$ROOT/harden.sh" --panel-ip "107.173.58.219" --node-port 2222 --proxy-port 443 --ssh-port 22 --dry-run)
grep -q "net.ipv4.tcp_congestion_control = bbr" <<< "$dry_out"
grep -q "107.173.58.219" <<< "$dry_out"
grep -q "2222" <<< "$dry_out"
echo "All remnawave-node checks passed."
