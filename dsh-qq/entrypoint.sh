#!/bin/sh
# dsh 网页服务拒绝监听 0.0.0.0，只监听容器内 127.0.0.1:3080；
# 这里用 socat 把容器网卡 3081 转发到 127.0.0.1:3080，宿主机只映射到 127.0.0.1。
# qfish 控制台直接监听容器内 0.0.0.0:8090，宿主机同样只映射到 127.0.0.1。
set -eu

CRED="${DSH_HOME}/.credentials.yaml"
if [ -f "$CRED" ] && ! chmod 600 "$CRED" 2>/dev/null; then
  echo "dsh-qq-entrypoint: 无法把 $CRED 改成 600（属主不是 uid 1000），请运行 ./setup-config.sh" >&2
fi

# 清理上次异常退出遗留的写锁，避免容器 PID 复用导致 `dsh plugin` 卡超时
find "$DSH_HOME" -name node_modules -prune -o -type f -name '*.lock' -print 2>/dev/null | while IFS= read -r lock; do
  if [ "$(wc -l < "$lock")" -le 1 ] && grep -qxE '[0-9]+' "$lock"; then
    rm -f "$lock" && echo "dsh-qq-entrypoint: 清除上次残留的写锁 $lock" >&2
  fi
done

socat TCP-LISTEN:3081,fork,reuseaddr TCP:127.0.0.1:3080 &

HOST_PORT="${DSH_QQ_HOST_PORT:-3082}"
set -- --profile web \
  --no-open \
  --host 127.0.0.1 \
  --port 3080 \
  --trusted-host "127.0.0.1:${HOST_PORT}" \
  --trusted-host "localhost:${HOST_PORT}"

if [ -n "${DSH_QQ_DOMAIN:-}" ]; then
  set -- "$@" --trusted-host "$DSH_QQ_DOMAIN"
fi

exec dsh "$@"
