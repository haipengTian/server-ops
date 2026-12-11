#!/usr/bin/env bash
# 执行真实部署入口；nginx、重载及 HTTPS 是模拟边界，文件回滚为真实操作。
set -euo pipefail
ROOT=$(cd -- "$(dirname -- "$0")/.." && pwd)
TEST_ROOT=$(mktemp -d /tmp/sub2api-nginx-tests-XXXXXXXX)
trap 'rm -rf -- "$TEST_ROOT"' EXIT
mkdir "$TEST_ROOT/bin"

cat > "$TEST_ROOT/bin/curl" <<'MOCK'
#!/usr/bin/env bash
set -euo pipefail
for arg in "$@"; do
  [[ $arg != -k && $arg != --insecure ]] || exit 90
done
echo "curl $*" >> "$SIM/events"
count=$(cat "$SIM/attempts")
count=$((count + 1))
echo "$count" > "$SIM/attempts"
if [[ $MODE == wrong-cert || $MODE == delayed && $count -le 3 ]]; then
  echo 'curl: (60) certificate hostname mismatch' >&2
  exit 60
fi
MOCK

cat > "$TEST_ROOT/bin/systemctl" <<'MOCK'
#!/usr/bin/env bash
echo "systemctl $*" >> "$SIM/events"
[[ $MODE != reload-failure ]]
MOCK

cat > "$TEST_ROOT/bin/nginx" <<'MOCK'
#!/usr/bin/env bash
exit 0
MOCK

cat > "$TEST_ROOT/bin/getent" <<'MOCK'
#!/usr/bin/env bash
echo 127.0.0.1
MOCK

cat > "$TEST_ROOT/bin/certbot" <<'MOCK'
#!/usr/bin/env bash
echo 'unexpected certificate request' >&2
exit 91
MOCK

cat > "$TEST_ROOT/bin/sleep" <<'MOCK'
#!/usr/bin/env bash
echo sleep >> "$SIM/events"
MOCK

chmod +x "$TEST_ROOT/bin/"*
export PATH="$TEST_ROOT/bin:$PATH"
count=0

fixture() {
  count=$((count + 1))
  export SIM="$TEST_ROOT/case$count" MODE=$1
  OPS="$SIM/ops"
  mkdir -p "$OPS/nginx" "$SIM/etc/nginx/conf.d" "$SIM/etc/letsencrypt/live/proxy.thpvip.xyz"
  cp "$ROOT/setup-nginx.sh" "$OPS/"
  cp "$ROOT/nginx/"* "$OPS/nginx/"
  # 沙箱替换固定系统目录，避免测试修改主机 nginx/证书。
  sed -i "s|/etc/|$SIM/etc/|g;s|/var/|$SIM/var/|g" "$OPS/setup-nginx.sh"
  cat > "$OPS/lib.sh" <<'MOCK'
OPS_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
require_root() { :; }
lock_operation() { :; }
require_commands() { :; }
load_env() { ADMIN_EMAIL=fixture@example.com; SUB2API_DOMAIN=proxy.thpvip.xyz; SUB2API_HOST_PORT=8088; }
die() { echo "错误：$*" >&2; exit 1; }
MOCK
  echo certificate-fixture > "$SIM/etc/letsencrypt/live/proxy.thpvip.xyz/fullchain.pem"
  echo 0 > "$SIM/attempts"
  : > "$SIM/events"
  CONF="$SIM/etc/nginx/conf.d/proxy.thpvip.xyz.conf"
  MAP="$SIM/etc/nginx/conf.d/00-sub2api-websocket-map.conf"
}

fail() {
  echo "FAIL: $*" >&2
  cat "$SIM/output" >&2
  exit 1
}

run_ok() { bash "$OPS/setup-nginx.sh" > "$SIM/output" 2>&1 || fail 'setup failed'; }
run_fail() { if bash "$OPS/setup-nginx.sh" > "$SIM/output" 2>&1; then fail 'unsafe setup succeeded'; fi; }

fixture delayed
run_ok
[[ $(cat "$SIM/attempts") == 4 && -f $CONF && -f $MAP ]] || fail 'did not wait for reload'
grep -q 'HTTPS 和 nginx 已就绪' "$SIM/output" || fail 'success missing'
grep -q -- "--noproxy \*" "$SIM/events" || fail 'local HTTPS check did not bypass proxy settings'
grep -q 'sub2api_auth_limit' "$MAP" || fail 'auth rate limit zone missing from map file'
grep -q 'limit_req zone=sub2api_auth_limit' "$CONF" || fail 'auth rate limit missing from site config'
grep -q 'sub2api-access.log' "$CONF" || fail 'dedicated sub2api access log missing from site config'
echo 'PASS: transient old certificate waits for reload and retains the site'

fixture wrong-cert
echo original-site > "$CONF"
echo original-map > "$MAP"
run_fail
[[ $(cat "$SIM/attempts") -gt 1 && $(cat "$SIM/attempts") -le 15 ]] || fail 'retry is not bounded'
[[ $(cat "$CONF") == original-site && $(cat "$MAP") == original-map ]] || fail 'existing files not restored'
echo 'PASS: persistent certificate failure is bounded and restores existing files'

fixture reload-failure
run_fail
[[ $(cat "$SIM/attempts") == 0 && ! -e $CONF && ! -e $MAP ]] || fail 'reload failure ignored'
echo 'PASS: reload failure stops before HTTPS checks'

cat > "$TEST_ROOT/bin/fail2ban-client" <<'MOCK'
#!/usr/bin/env bash
echo "fail2ban-client $*" >> "$SIM/events"
if [[ $1 == -t && $MODE == fail2ban-invalid ]]; then
  exit 1
fi
exit 0
MOCK
chmod +x "$TEST_ROOT/bin/fail2ban-client"

fixture_fail2ban() {
  count=$((count + 1))
  export SIM="$TEST_ROOT/case$count" MODE=$1
  OPS="$SIM/ops"
  mkdir -p "$OPS/fail2ban" "$SIM/etc/fail2ban/filter.d" "$SIM/etc/fail2ban/jail.d" "$SIM/var/log/nginx"
  cp "$ROOT/setup-fail2ban.sh" "$OPS/"
  cp "$ROOT/fail2ban/"* "$OPS/fail2ban/"
  sed -i "s|/etc/|$SIM/etc/|g;s|/var/|$SIM/var/|g" "$OPS/setup-fail2ban.sh"
  cat > "$OPS/lib.sh" <<'MOCK'
OPS_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
require_root() { :; }
lock_operation() { :; }
require_commands() { :; }
die() { echo "错误：$*" >&2; exit 1; }
MOCK
  : > "$SIM/events"
  F_DST="$SIM/etc/fail2ban/filter.d/sub2api-auth.conf"
  J_DST="$SIM/etc/fail2ban/jail.d/sub2api-auth.conf"
}

fixture_fail2ban ok
bash "$OPS/setup-fail2ban.sh" > "$SIM/output" 2>&1 || fail 'fail2ban setup failed'
[[ -f $F_DST && -f $J_DST && -f "$SIM/var/log/nginx/sub2api-access.log" ]] || fail 'fail2ban files not installed'
grep -q 'failregex' "$F_DST" || fail 'fail2ban filter content missing'
grep -q '\[sub2api-auth\]' "$J_DST" || fail 'fail2ban jail content missing'
echo 'PASS: fail2ban setup installs filter, jail, and enables service'

fixture_fail2ban fail2ban-invalid
echo orig-filter > "$F_DST"
echo orig-jail > "$J_DST"
if bash "$OPS/setup-fail2ban.sh" > "$SIM/output" 2>&1; then fail 'invalid fail2ban config succeeded'; fi
[[ $(cat "$F_DST") == orig-filter && $(cat "$J_DST") == orig-jail ]] || fail 'fail2ban rollback failed'
echo 'PASS: fail2ban validation failure restores both filter and jail independently'

echo "All $count nginx/fail2ban fixtures passed."
