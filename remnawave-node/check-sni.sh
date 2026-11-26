#!/usr/bin/env bash
set -euo pipefail

# 在新节点本机实测候选 REALITY 伪装目标站点（dest / SNI）：
# 要求：支持 TLS 1.3、X25519、ALPN h2、无跨域名跳转，且从本机房直连延迟低。

DEFAULT_CANDIDATES=(
  "www.apple.com"
  "www.microsoft.com"
  "www.amazon.com"
  "aws.amazon.com"
  "www.cloudflare.com"
  "www.nvidia.com"
  "www.intel.com"
  "www.sony.com"
  "www.samsung.com"
  "www.oracle.com"
  "www.ibm.com"
  "www.cisco.com"
  "www.amd.com"
  "www.dell.com"
  "www.adobe.com"
  "www.yahoo.com"
  "www.bing.com"
)

if [[ $# -gt 0 ]]; then
  CANDIDATES=("$@")
else
  CANDIDATES=("${DEFAULT_CANDIDATES[@]}")
fi

command -v openssl >/dev/null 2>&1 || { echo "缺少 openssl，请先安装: dnf install -y openssl" >&2; exit 1; }
command -v curl >/dev/null 2>&1 || { echo "缺少 curl，请先安装: dnf install -y curl" >&2; exit 1; }

printf '%-24s %-8s %-8s %-6s %-8s %-10s %s\n' "域名" "TLS" "曲线" "ALPN" "延迟ms" "HTTP" "判定"
printf '%s\n' "-------------------------------------------------------------------------------------"

tmp_results=$(mktemp)
trap 'rm -f -- "$tmp_results"' EXIT

for domain in "${CANDIDATES[@]}"; do
  # 使用 openssl 探测 TLS 1.3 + X25519 + ALPN h2
  tls_out=$(timeout 6 openssl s_client -4 -connect "${domain}:443" -servername "$domain" \
    -tls1_3 -alpn h2 -groups X25519 </dev/null 2>&1 || true)

  tls_ver="fail"
  curve="-"
  alpn="-"
  if grep -qE "Protocol[[:space:]]*:[[:space:]]*TLSv1\.3|New, TLSv1\.3" <<< "$tls_out"; then
    tls_ver="TLS1.3"
  fi
  if grep -qiE "Temp Key:.*X25519|Peer Temp Key:.*X25519|Negotiated TLS1\.3 group:.*X25519" <<< "$tls_out"; then
    curve="X25519"
  fi
  if grep -qiE "ALPN protocol:[[:space:]]*h2" <<< "$tls_out"; then
    alpn="h2"
  fi

  # 用 curl -4 测握手耗时与是否跨域名跳转
  curl_info=$(curl -4 -sS -o /dev/null --max-time 6 -I \
    -w '%{http_code} %{time_appconnect} %{redirect_url}' "https://${domain}/" 2>/dev/null || echo "000 9.999 ")
  read -r http_code appconnect redirect_url <<< "$curl_info"
  ms=$(awk -v t="${appconnect:-9.999}" 'BEGIN { printf "%d", t * 1000 }')

  note="不推荐"
  rank=999999
  if [[ "$tls_ver" == "TLS1.3" && "$curve" == "X25519" && "$alpn" == "h2" && "$http_code" != "000" ]]; then
    if [[ -n "${redirect_url:-}" ]] && [[ "$redirect_url" != "https://${domain}"* ]]; then
      note="跨站跳转(${redirect_url:0:28})"
      rank=$((ms + 5000))
    else
      note="推荐"
      rank=$ms
    fi
  fi

  printf '%06d\t%-24s %-8s %-8s %-6s %-8s %-10s %s\n' \
    "$rank" "$domain" "$tls_ver" "$curve" "$alpn" "${ms}ms" "$http_code" "$note" >> "$tmp_results"
done

sort -n "$tmp_results" | cut -f2-
echo ""
echo "建议优先挑选：判定为「推荐」、延迟最低且非热门教程默认占用的同区域大站作为 REALITY dest（域名:443）与 serverNames。"
