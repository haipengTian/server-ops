#!/usr/bin/env bash
set -euo pipefail

dir=$(cd -- "$(dirname -- "$0")" && pwd)
cd "$dir"

port="${MYDOUYIN_DL_PORT:-8096}"
docker compose up -d --build

echo "等待 mydouyin-dl 就绪 (127.0.0.1:${port})..."
for _ in $(seq 1 30); do
  if curl --noproxy '*' -fsS --max-time 3 "http://127.0.0.1:${port}/healthz" >/dev/null 2>&1; then
    echo "mydouyin-dl 已启动并健康。"
    exit 0
  fi
  sleep 1
done

echo "mydouyin-dl 未能在预期时间内就绪，请检查 docker compose logs" >&2
docker compose logs --tail=50 >&2 || true
exit 1
