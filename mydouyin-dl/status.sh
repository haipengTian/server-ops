#!/usr/bin/env bash
set -euo pipefail

dir=$(cd -- "$(dirname -- "$0")" && pwd)
cd "$dir"
port="${MYDOUYIN_DL_PORT:-8096}"

echo "=== 容器状态 ==="
docker compose ps

echo ""
echo "=== 本机健康检查 ==="
curl --noproxy '*' -fsS --max-time 5 "http://127.0.0.1:${port}/healthz"

echo ""
echo "=== 上游 Release 代理测试 (SHA256SUMS) ==="
curl --noproxy '*' -fsS --max-time 15 "http://127.0.0.1:${port}/mydouyin/SHA256SUMS"
