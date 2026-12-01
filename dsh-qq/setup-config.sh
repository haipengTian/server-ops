#!/usr/bin/env bash
# 第 2 步：生成模型与 qfish 配置文件（已存在不覆盖），修正权限，并校验必填项。
# 本脚本不会打印任何密钥或令牌内容。
set -euo pipefail
cd "$(dirname "$0")"
. ./lib.sh

require_root
load_env

HOME_DIR="${DSH_QQ_DATA_DIR}/home"
PROFILE_DIR="${HOME_DIR}/profiles/web"
PATCH="${PROFILE_DIR}/cordis.patch.yml"
CRED="${HOME_DIR}/.credentials.yaml"
PLACEHOLDER="把这里换成"

[ -d "$HOME_DIR" ] || { echo "没有 ${HOME_DIR}，先运行 ./install.sh" >&2; exit 1; }

mkdir -p "$PROFILE_DIR"
chown 1000:1000 "${HOME_DIR}/profiles" "$PROFILE_DIR"

copy_if_absent() {
  if [ -e "$2" ]; then
    echo "已存在，保持不动：$2"
  else
    cp "$1" "$2"
    echo "已生成：$2"
  fi
}

copy_if_absent model/cordis.patch.example.yml "$PATCH"
copy_if_absent model/credentials.example.yaml "$CRED"
chown 1000:1000 "$PATCH" "$CRED"
chmod 644 "$PATCH"
chmod 600 "$CRED"

echo
problems=0

# 检查 apiKeyEnv 和非空的 accessTokenRef 在 .credentials.yaml 中都有真实值
names="$(sed -nE "s/^[[:space:]]*(apiKeyEnv|accessTokenRef):[[:space:]]*['\"]?([A-Za-z0-9_]+)['\"]?.*/\2/p" "$PATCH" | sort -u)"
for name in $names; do
  line="$(grep -E "^[[:space:]]+${name}:" "$CRED" || true)"
  if [ -z "$line" ]; then
    echo "⚠️  ${CRED} 的 refs 下缺少 ${name}，加一行：  ${name}: <对应密钥>"
    problems=1
  elif printf '%s' "$line" | grep -q "$PLACEHOLDER"; then
    echo "⚠️  ${name} 还是模板里的占位文字，换成真实值"
    problems=1
  fi
done

if grep -qE 'relay\.example\.com|your-model-id' "$PATCH"; then
  echo "⚠️  ${PATCH} 里的 baseURL 或模型 ID 还是示例值（注意 llm-pi-ai 和 agent-default-model 两处都要改）"
  problems=1
fi

if grep -q "$PLACEHOLDER" "$PATCH"; then
  echo "⚠️  ${PATCH} 里还有占位文字（例如 groupIds 里的测试群号）未替换"
  problems=1
fi

# 若检测到现有 maibot-qq 的 snowluma-adapter 配置了非空 token，提醒核对 accessTokenRef
MAIBOT_ADAPTER="/opt/maibot-qq/runtime/plugins/snowluma-adapter/config.toml"
if [ -f "$MAIBOT_ADAPTER" ] \
  && grep -Eq '^[[:space:]]*token[[:space:]]*=[[:space:]]*"[^"]+"' "$MAIBOT_ADAPTER" \
  && grep -Eq "^[[:space:]]*accessTokenRef:[[:space:]]*''[[:space:]]*$" "$PATCH"; then
  echo "⚠️  检测到现有 SnowLuma 适配器配置了 OneBot token，但 ${PATCH} 里 accessTokenRef 还是空字符串。"
  echo "   请把 accessTokenRef 改为 ONEBOT_ACCESS_TOKEN，并在 ${CRED} 的 refs 下填入相同的 ONEBOT_ACCESS_TOKEN。"
  problems=1
fi

if [ "$problems" -eq 0 ]; then
  echo "✅ 检查通过！"
  echo "   1. 请确认测试群号【没有】同时在糯糯（MaiBot）后台的白名单里，避免同一个群两边同时回复"
  echo "   2. 重启生效：docker compose restart dsh-qq"
  echo "   3. 查看控制台和登录地址：./console-url.sh"
else
  echo
  echo "请编辑这两个文件："
  echo "  vi ${PATCH}"
  echo "  vi ${CRED}"
  echo "改完再运行一次 ./setup-config.sh 检查。"
fi
