#!/usr/bin/env bash
OPS_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
ENV_FILE="$OPS_DIR/.env"

die() { printf '错误：%s\n' "$*" >&2; exit 1; }

require_root() { [[ $(id -u) == 0 ]] || die '请用 sudo 或 root 执行'; }

require_commands() {
  local cmd
  for cmd in "$@"; do
    command -v "$cmd" >/dev/null 2>&1 || die "缺少命令：$cmd"
  done
}

lock_operation() {
  require_commands flock
  exec 9>"$OPS_DIR/.operation.lock"
  flock -n 9 || die '另一个 media 部署或维护操作正在进行'
}

validate_port() {
  local name=$1 val=$2
  [[ $val =~ ^[0-9]{4,5}$ ]] || die "$name 端口无效：$val（应在 1024-65535 之间）"
  ((10#$val >= 1024 && 10#$val <= 65535)) || die "$name 端口应在 1024-65535 之间：$val"
}

validate_domain() {
  local name=$1 val=$2
  [[ $val =~ ^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$ ]] || die "$name 域名无效：$val"
}

validate_mem() {
  local name=$1 val=$2
  [[ $val =~ ^[1-9][0-9]*[mg]$ ]] || die "$name 内存上限应为正整数加 m 或 g：$val"
}

validate_cpus() {
  local name=$1 val=$2
  [[ $val =~ ^[0-9]+(\.[0-9]+)?$ && $val =~ [1-9] ]] || die "$name CPU 上限应为正数：$val"
}

load_env() {
  require_commands realpath
  [[ -f $ENV_FILE && ! -L $ENV_FILE ]] || die '先运行 sudo bash media/init.sh；.env 不能是符号链接'
  local line key value required
  local -A seen=()
  while IFS= read -r line || [[ -n $line ]]; do
    line=${line%$'\r'}
    [[ -z $line || $line == \#* ]] && continue
    [[ $line == *=* ]] || die '.env 格式须为 KEY=value'
    key=${line%%=*}; value=${line#*=}
    case "$key" in
      MP_IMAGE|EMBY_IMAGE|OPENLIST_IMAGE|DANMU_IMAGE|COMPOSE_PROJECT_NAME|TZ|MEDIA_DATA_DIR|MEDIA_WAIT_SECONDS|\
      MP_HOST_PORT|EMBY_HOST_PORT|EMBY_302_HOST_PORT|EMBY_USE_302|OPENLIST_HOST_PORT|MCP_HOST_PORT|DANMU_HOST_PORT|\
      MP_DOMAIN|EMBY_DOMAIN|OPENLIST_DOMAIN|\
      MP_MEM_LIMIT|MP_CPUS|EMBY_MEM_LIMIT|EMBY_CPUS|OPENLIST_MEM_LIMIT|OPENLIST_CPUS|MCP_MEM_LIMIT|MCP_CPUS|DANMU_MEM_LIMIT|DANMU_CPUS|\
      MP_SUPERUSER|MP_SUPERUSER_PASSWORD|MP_API_TOKEN|MP_USERNAME|MP_PASSWORD|\
      OPENLIST_USERNAME|OPENLIST_PASSWORD|EMBY_API_KEY|DANMU_TOKEN|QUARK_STRM_MIN_MB|\
      TELEGRAM_BOT_TOKEN|TELEGRAM_CHAT_ID|\
      JYHUI_URL|JYHUI_USERNAME|JYHUI_PASSWORD|\
      SEEDHUB_BASE_URL|SEEDHUB_BROWSER_URL|\
      MIKAN_POLL_MINUTES|MP_SUB_POLL_MINUTES|MP_SUB_MAX_PER_CYCLE|MP_SUB_PANSOU_FALLBACK|ORGANIZE_POLL_MINUTES|\
      RANK_SYNC_ENABLED|RANK_SYNC_POLL_MINUTES|RANK_SYNC_START_DELAY_SECONDS|\
      RANK_SYNC_INITIAL_LIMIT|RANK_SYNC_DAILY_LIMIT|RANK_SYNC_SOURCE_COUNT|\
      PANSOU_URL|PANSOU_USERNAME|PANSOU_PASSWORD|MCP_AUTH_TOKEN|CERTBOT_EMAIL) ;;
      *) die "不支持的配置键：$key" ;;
    esac
    [[ ! ${seen[$key]+set} ]] || die "配置键重复：$key"
    seen[$key]=1
    # 配置按字面数据解析，绝不 source 成 root shell，同时避免 Compose 插值注入
    [[ $value != *[[:space:]\$\`\"\'\\\#]* ]] || die "配置 $key 不支持空白、引号、反斜杠、井号或变量展开"
    export "$key=$value"
  done < "$ENV_FILE"

  for required in MP_IMAGE EMBY_IMAGE COMPOSE_PROJECT_NAME TZ MEDIA_DATA_DIR MEDIA_WAIT_SECONDS \
    MP_HOST_PORT EMBY_HOST_PORT MP_DOMAIN EMBY_DOMAIN MP_MEM_LIMIT MP_CPUS EMBY_MEM_LIMIT EMBY_CPUS; do
    [[ ${seen[$required]+set} && -n ${!required} ]] || die "请填写 .env 中的 $required"
  done

  [[ $MP_IMAGE =~ ^[a-z0-9._/-]+(:[A-Za-z0-9._-]+|@sha256:[a-f0-9]{64})$ ]] || die "MP_IMAGE 格式无效：$MP_IMAGE"
  [[ $EMBY_IMAGE =~ ^[a-z0-9._/-]+(:[A-Za-z0-9._-]+|@sha256:[a-f0-9]{64})$ ]] || die "EMBY_IMAGE 格式无效：$EMBY_IMAGE"
  export OPENLIST_IMAGE=${OPENLIST_IMAGE:-openlistteam/openlist:latest}
  [[ $OPENLIST_IMAGE =~ ^[a-z0-9._/-]+(:[A-Za-z0-9._-]+|@sha256:[a-f0-9]{64})$ ]] || die "OPENLIST_IMAGE 格式无效：$OPENLIST_IMAGE"
  export DANMU_IMAGE=${DANMU_IMAGE:-logvar/danmu-api:latest}
  [[ $DANMU_IMAGE =~ ^[a-z0-9._/-]+(:[A-Za-z0-9._-]+|@sha256:[a-f0-9]{64})$ ]] || die "DANMU_IMAGE 格式无效：$DANMU_IMAGE"
  [[ $COMPOSE_PROJECT_NAME =~ ^[a-z][a-z0-9_-]{2,40}$ ]] || die 'COMPOSE_PROJECT_NAME 无效'
  [[ $TZ =~ ^[A-Za-z_]+(/[A-Za-z0-9_+-]+)*$ ]] || die 'TZ 时区格式无效'
  [[ $MEDIA_DATA_DIR =~ ^/([a-zA-Z0-9_-]+/)*[a-zA-Z0-9_-]+$ ]] || die 'MEDIA_DATA_DIR 应为无空白、无 .. 的专用绝对路径'
  case "$MEDIA_DATA_DIR" in /opt|/var|/root|/home|/etc|/usr|/tmp|/var/lib) die '请使用专用数据子目录' ;; esac
  [[ $(realpath -m -- "$MEDIA_DATA_DIR") == "$MEDIA_DATA_DIR" ]] || die 'MEDIA_DATA_DIR 不能经过符号链接'
  [[ $MEDIA_WAIT_SECONDS =~ ^[0-9]{2,4}$ ]] && ((10#$MEDIA_WAIT_SECONDS >= 30)) || die 'MEDIA_WAIT_SECONDS 至少 30 秒'

  validate_port MP_HOST_PORT "$MP_HOST_PORT"
  validate_port EMBY_HOST_PORT "$EMBY_HOST_PORT"
  export EMBY_302_HOST_PORT=${EMBY_302_HOST_PORT:-8099}
  export EMBY_USE_302=${EMBY_USE_302:-false}
  export OPENLIST_HOST_PORT=${OPENLIST_HOST_PORT:-5244}
  export MCP_HOST_PORT=${MCP_HOST_PORT:-8089}
  export DANMU_HOST_PORT=${DANMU_HOST_PORT:-9321}
  validate_port EMBY_302_HOST_PORT "$EMBY_302_HOST_PORT"
  validate_port OPENLIST_HOST_PORT "$OPENLIST_HOST_PORT"
  validate_port MCP_HOST_PORT "$MCP_HOST_PORT"
  validate_port DANMU_HOST_PORT "$DANMU_HOST_PORT"
  [[ $MP_HOST_PORT != "$EMBY_HOST_PORT" && $MP_HOST_PORT != "$EMBY_302_HOST_PORT" && $EMBY_HOST_PORT != "$EMBY_302_HOST_PORT" && $OPENLIST_HOST_PORT != "$MCP_HOST_PORT" ]] ||
    die '服务端口存在冲突，请检查 .env 端口设置'
  [[ $EMBY_USE_302 == true || $EMBY_USE_302 == false ]] || die 'EMBY_USE_302 必须是 true 或 false'

  validate_domain MP_DOMAIN "$MP_DOMAIN"
  validate_domain EMBY_DOMAIN "$EMBY_DOMAIN"
  export OPENLIST_DOMAIN=${OPENLIST_DOMAIN:-list.thpvip.com}
  validate_domain OPENLIST_DOMAIN "$OPENLIST_DOMAIN"
  [[ $MP_DOMAIN != "$EMBY_DOMAIN" && $MP_DOMAIN != "$OPENLIST_DOMAIN" && $EMBY_DOMAIN != "$OPENLIST_DOMAIN" ]] || die '域名不能重复'

  validate_mem MP_MEM_LIMIT "$MP_MEM_LIMIT"
  validate_cpus MP_CPUS "$MP_CPUS"
  validate_mem EMBY_MEM_LIMIT "$EMBY_MEM_LIMIT"
  validate_cpus EMBY_CPUS "$EMBY_CPUS"
  export OPENLIST_MEM_LIMIT=${OPENLIST_MEM_LIMIT:-256m}
  export OPENLIST_CPUS=${OPENLIST_CPUS:-0.5}
  validate_mem OPENLIST_MEM_LIMIT "$OPENLIST_MEM_LIMIT"
  validate_cpus OPENLIST_CPUS "$OPENLIST_CPUS"
  export MCP_MEM_LIMIT=${MCP_MEM_LIMIT:-192m}
  export MCP_CPUS=${MCP_CPUS:-0.5}
  validate_mem MCP_MEM_LIMIT "$MCP_MEM_LIMIT"
  validate_cpus MCP_CPUS "$MCP_CPUS"
  export DANMU_MEM_LIMIT=${DANMU_MEM_LIMIT:-256m}
  export DANMU_CPUS=${DANMU_CPUS:-0.5}
  validate_mem DANMU_MEM_LIMIT "$DANMU_MEM_LIMIT"
  validate_cpus DANMU_CPUS "$DANMU_CPUS"
  export DANMU_TOKEN=${DANMU_TOKEN:-87654321}
  export PANSOU_URL=${PANSOU_URL:-https://sou.thpvip.com}
  export PANSOU_USERNAME=${PANSOU_USERNAME:-}
  export PANSOU_PASSWORD=${PANSOU_PASSWORD:-}
  export JYHUI_URL=${JYHUI_URL:-https://www.jyhui.net}
  export JYHUI_USERNAME=${JYHUI_USERNAME:-}
  export JYHUI_PASSWORD=${JYHUI_PASSWORD:-}
  export SEEDHUB_BASE_URL=${SEEDHUB_BASE_URL:-https://www.seedhub.cc}
  export SEEDHUB_BROWSER_URL=${SEEDHUB_BROWSER_URL:-http://seedhub-browser:4444}
  export MP_API_TOKEN=${MP_API_TOKEN:-}
  export MP_USERNAME=${MP_USERNAME:-}
  export MP_PASSWORD=${MP_PASSWORD:-}
  export OPENLIST_USERNAME=${OPENLIST_USERNAME:-}
  export OPENLIST_PASSWORD=${OPENLIST_PASSWORD:-}
  export EMBY_API_KEY=${EMBY_API_KEY:-}
  export MCP_AUTH_TOKEN=${MCP_AUTH_TOKEN:-}
  export CERTBOT_EMAIL=${CERTBOT_EMAIL:-}
}

compose() {
  docker compose --project-directory "$OPS_DIR" --env-file "$ENV_FILE" -f "$OPS_DIR/docker-compose.yml" -p "$COMPOSE_PROJECT_NAME" "$@"
}

check_docker() {
  require_commands docker curl
  docker info >/dev/null 2>&1 || die 'Docker 未启动或当前用户无权访问'
  docker compose version >/dev/null || die '需要 Docker Compose 插件'
  compose config --quiet
}

ensure_data_dirs() {
  local sub
  for sub in "" moviepilot moviepilot/config moviepilot/core emby emby/config openlist mcp danmu danmu/cache backups \
    strm strm/movies strm/movies/华语电影 strm/movies/外语电影 strm/movies/动画电影 \
    strm/tv strm/tv/国产剧 strm/tv/欧美剧 strm/tv/亚洲剧 strm/tv/国漫 strm/tv/日番 strm/tv/其他动画 strm/tv/纪录片 strm/tv/综艺 strm/tv/儿童 \
    strm/anime strm/study; do
    local target="$MEDIA_DATA_DIR${sub:+/$sub}"
    [[ ! -L $target ]] || die "数据目录不能是符号链接：$target"
  done
  install -d -m 700 "$MEDIA_DATA_DIR" "$MEDIA_DATA_DIR/backups" \
    "$MEDIA_DATA_DIR/moviepilot" "$MEDIA_DATA_DIR/moviepilot/config" "$MEDIA_DATA_DIR/moviepilot/core" \
    "$MEDIA_DATA_DIR/emby" "$MEDIA_DATA_DIR/emby/config" "$MEDIA_DATA_DIR/openlist" "$MEDIA_DATA_DIR/mcp" \
    "$MEDIA_DATA_DIR/danmu" "$MEDIA_DATA_DIR/danmu/cache"
  # OpenList v4.1+ 以容器内固定 UID/GID 1001:1001 运行
  chown -R 1001:1001 "$MEDIA_DATA_DIR/openlist"
  install -d -m 755 \
    "$MEDIA_DATA_DIR/strm" \
    "$MEDIA_DATA_DIR/strm/movies" "$MEDIA_DATA_DIR/strm/movies/华语电影" "$MEDIA_DATA_DIR/strm/movies/外语电影" "$MEDIA_DATA_DIR/strm/movies/动画电影" \
    "$MEDIA_DATA_DIR/strm/tv" "$MEDIA_DATA_DIR/strm/tv/国产剧" "$MEDIA_DATA_DIR/strm/tv/欧美剧" "$MEDIA_DATA_DIR/strm/tv/亚洲剧" \
    "$MEDIA_DATA_DIR/strm/tv/国漫" "$MEDIA_DATA_DIR/strm/tv/日番" "$MEDIA_DATA_DIR/strm/tv/其他动画" \
    "$MEDIA_DATA_DIR/strm/tv/纪录片" "$MEDIA_DATA_DIR/strm/tv/综艺" "$MEDIA_DATA_DIR/strm/tv/儿童" \
    "$MEDIA_DATA_DIR/strm/anime" "$MEDIA_DATA_DIR/strm/study"
}

check_mp_http() {
  local code
  code=$(curl --noproxy '*' --silent --show-error --connect-timeout 3 --max-time 10 \
    -o /dev/null -w '%{http_code}' "http://127.0.0.1:$MP_HOST_PORT/" 2>/dev/null || true)
  [[ $code =~ ^(200|301|302|304)$ ]]
}

check_emby_http() {
  local port=${1:-$EMBY_HOST_PORT} body
  body=$(curl --noproxy '*' --fail --silent --connect-timeout 3 --max-time 10 \
    "http://127.0.0.1:$port/System/Ping" 2>/dev/null || true)
  [[ $body == *Emby* ]]
}

check_openlist_http() {
  local body
  body=$(curl --noproxy '*' --fail --silent --connect-timeout 3 --max-time 10 \
    "http://127.0.0.1:$OPENLIST_HOST_PORT/ping" 2>/dev/null || true)
  [[ $body == *pong* ]]
}

check_mcp_http() {
  local body
  body=$(curl --noproxy '*' --fail --silent --connect-timeout 3 --max-time 10 \
    "http://127.0.0.1:$MCP_HOST_PORT/health" 2>/dev/null || true)
  [[ $body == *'"status":"ok"'* || $body == *'"status": "ok"'* ]]
}

verify_http() {
  check_mp_http || { printf 'MoviePilot 本地 HTTP 未就绪（127.0.0.1:%s）\n' "$MP_HOST_PORT" >&2; return 1; }
  check_emby_http "$EMBY_HOST_PORT" || { printf 'Emby 本地 HTTP 未就绪（127.0.0.1:%s/System/Ping）\n' "$EMBY_HOST_PORT" >&2; return 1; }
  check_openlist_http || { printf 'OpenList 本地 HTTP 未就绪（127.0.0.1:%s/ping）\n' "$OPENLIST_HOST_PORT" >&2; return 1; }
  check_mcp_http || { printf 'media-mcp 本地 HTTP 未就绪（127.0.0.1:%s/health）\n' "$MCP_HOST_PORT" >&2; return 1; }
}

wait_ready() {
  local deadline=$((SECONDS + 10#$MEDIA_WAIT_SECONDS))
  local mp_ok=0 emby_ok=0 ol_ok=0 mcp_ok=0
  printf '等待 MoviePilot、Emby、OpenList 与 media-mcp 就绪（最长 %s 秒）...\n' "$MEDIA_WAIT_SECONDS"
  while (( SECONDS < deadline )); do
    if (( mp_ok == 0 )) && check_mp_http; then
      mp_ok=1
      printf '  [OK] MoviePilot 已响应（127.0.0.1:%s）\n' "$MP_HOST_PORT"
    fi
    if (( emby_ok == 0 )) && check_emby_http "$EMBY_HOST_PORT"; then
      emby_ok=1
      printf '  [OK] Emby 已响应（127.0.0.1:%s）\n' "$EMBY_HOST_PORT"
    fi
    if (( ol_ok == 0 )) && check_openlist_http; then
      ol_ok=1
      printf '  [OK] OpenList 已响应（127.0.0.1:%s）\n' "$OPENLIST_HOST_PORT"
    fi
    if (( mcp_ok == 0 )) && check_mcp_http; then
      mcp_ok=1
      printf '  [OK] media-mcp 已响应（127.0.0.1:%s）\n' "$MCP_HOST_PORT"
    fi
    if (( mp_ok == 1 && emby_ok == 1 && ol_ok == 1 && mcp_ok == 1 )); then
      return 0
    fi
    sleep 3
  done
  printf '等待超时：MoviePilot=%s Emby=%s OpenList=%s media-mcp=%s。请检查 docker compose 日志。\n' "$mp_ok" "$emby_ok" "$ol_ok" "$mcp_ok" >&2
  return 1
}
