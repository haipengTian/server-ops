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
      MP_IMAGE|EMBY_IMAGE|COMPOSE_PROJECT_NAME|TZ|MEDIA_DATA_DIR|MEDIA_WAIT_SECONDS|\
      MP_HOST_PORT|EMBY_HOST_PORT|MP_DOMAIN|EMBY_DOMAIN|\
      MP_MEM_LIMIT|MP_CPUS|EMBY_MEM_LIMIT|EMBY_CPUS|\
      MP_SUPERUSER|MP_SUPERUSER_PASSWORD|MP_API_TOKEN|CERTBOT_EMAIL) ;;
      *) die "不支持的配置键：$key" ;;
    esac
    [[ ! ${seen[$key]+set} ]] || die "配置键重复：$key"
    seen[$key]=1
    # 配置按字面数据解析，绝不 source 成 root shell，同时避免 Compose 插值注入
    [[ $value != *[[:space:]\$\`\"\'\\\#]* ]] || die "配置 $key 不支持空白、引号、反斜杠、井号或变量展开"
    export "$key=$value"
  done < "$ENV_FILE"

  for required in MP_IMAGE EMBY_IMAGE COMPOSE_PROJECT_NAME TZ MEDIA_DATA_DIR MEDIA_WAIT_SECONDS \
    MP_HOST_PORT EMBY_HOST_PORT MP_DOMAIN EMBY_DOMAIN MP_MEM_LIMIT MP_CPUS EMBY_MEM_LIMIT EMBY_CPUS \
    MP_SUPERUSER MP_SUPERUSER_PASSWORD MP_API_TOKEN; do
    [[ ${seen[$required]+set} && -n ${!required} ]] || die "请填写 .env 中的 $required"
  done

  [[ $MP_IMAGE =~ ^[a-z0-9._/-]+(:[A-Za-z0-9._-]+|@sha256:[a-f0-9]{64})$ ]] || die "MP_IMAGE 格式无效：$MP_IMAGE"
  [[ $EMBY_IMAGE =~ ^[a-z0-9._/-]+(:[A-Za-z0-9._-]+|@sha256:[a-f0-9]{64})$ ]] || die "EMBY_IMAGE 格式无效：$EMBY_IMAGE"
  [[ $COMPOSE_PROJECT_NAME =~ ^[a-z][a-z0-9_-]{2,40}$ ]] || die 'COMPOSE_PROJECT_NAME 无效'
  [[ $TZ =~ ^[A-Za-z_]+(/[A-Za-z0-9_+-]+)*$ ]] || die 'TZ 时区格式无效'
  [[ $MEDIA_DATA_DIR =~ ^/([a-zA-Z0-9_-]+/)*[a-zA-Z0-9_-]+$ ]] || die 'MEDIA_DATA_DIR 应为无空白、无 .. 的专用绝对路径'
  case "$MEDIA_DATA_DIR" in /opt|/var|/root|/home|/etc|/usr|/tmp|/var/lib) die '请使用专用数据子目录' ;; esac
  [[ $(realpath -m -- "$MEDIA_DATA_DIR") == "$MEDIA_DATA_DIR" ]] || die 'MEDIA_DATA_DIR 不能经过符号链接'
  [[ $MEDIA_WAIT_SECONDS =~ ^[0-9]{2,4}$ ]] && ((10#$MEDIA_WAIT_SECONDS >= 30)) || die 'MEDIA_WAIT_SECONDS 至少 30 秒'

  validate_port MP_HOST_PORT "$MP_HOST_PORT"
  validate_port EMBY_HOST_PORT "$EMBY_HOST_PORT"
  [[ $MP_HOST_PORT != "$EMBY_HOST_PORT" ]] || die 'MP_HOST_PORT 与 EMBY_HOST_PORT 不能相同'

  validate_domain MP_DOMAIN "$MP_DOMAIN"
  validate_domain EMBY_DOMAIN "$EMBY_DOMAIN"
  [[ $MP_DOMAIN != "$EMBY_DOMAIN" ]] || die 'MP_DOMAIN 与 EMBY_DOMAIN 不能相同'

  validate_mem MP_MEM_LIMIT "$MP_MEM_LIMIT"
  validate_cpus MP_CPUS "$MP_CPUS"
  validate_mem EMBY_MEM_LIMIT "$EMBY_MEM_LIMIT"
  validate_cpus EMBY_CPUS "$EMBY_CPUS"

  [[ $MP_SUPERUSER =~ ^[A-Za-z0-9_.-]{3,32}$ ]] || die 'MP_SUPERUSER 需为 3-32 位字母/数字/._-'
  [[ ${#MP_SUPERUSER_PASSWORD} -ge 12 ]] || die 'MP_SUPERUSER_PASSWORD 长度至少 12 位'
  [[ ${#MP_API_TOKEN} -ge 16 ]] || die 'MP_API_TOKEN 长度至少 16 位'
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
  for sub in "" moviepilot moviepilot/config moviepilot/core emby emby/config strm strm/movies strm/tv strm/anime backups; do
    local target="$MEDIA_DATA_DIR${sub:+/$sub}"
    [[ ! -L $target ]] || die "数据目录不能是符号链接：$target"
  done
  install -d -m 700 "$MEDIA_DATA_DIR" "$MEDIA_DATA_DIR/backups" \
    "$MEDIA_DATA_DIR/moviepilot" "$MEDIA_DATA_DIR/moviepilot/config" "$MEDIA_DATA_DIR/moviepilot/core" \
    "$MEDIA_DATA_DIR/emby" "$MEDIA_DATA_DIR/emby/config"
  install -d -m 755 "$MEDIA_DATA_DIR/strm" \
    "$MEDIA_DATA_DIR/strm/movies" "$MEDIA_DATA_DIR/strm/tv" "$MEDIA_DATA_DIR/strm/anime"
}

check_mp_http() {
  local code
  code=$(curl --noproxy '*' --silent --show-error --connect-timeout 3 --max-time 10 \
    -o /dev/null -w '%{http_code}' "http://127.0.0.1:$MP_HOST_PORT/" 2>/dev/null || true)
  [[ $code =~ ^(200|301|302|304)$ ]]
}

check_emby_http() {
  local body
  body=$(curl --noproxy '*' --fail --silent --connect-timeout 3 --max-time 10 \
    "http://127.0.0.1:$EMBY_HOST_PORT/System/Ping" 2>/dev/null || true)
  [[ $body == *Emby* ]]
}

verify_http() {
  check_mp_http || { printf 'MoviePilot 本地 HTTP 未就绪（127.0.0.1:%s）\n' "$MP_HOST_PORT" >&2; return 1; }
  check_emby_http || { printf 'Emby 本地 HTTP 未就绪（127.0.0.1:%s/System/Ping）\n' "$EMBY_HOST_PORT" >&2; return 1; }
}

wait_ready() {
  local deadline=$((SECONDS + 10#$MEDIA_WAIT_SECONDS))
  local mp_ok=0 emby_ok=0
  printf '等待 MoviePilot 与 Emby 就绪（最长 %s 秒）...\n' "$MEDIA_WAIT_SECONDS"
  while (( SECONDS < deadline )); do
    if (( mp_ok == 0 )) && check_mp_http; then
      mp_ok=1
      printf '  [OK] MoviePilot 已响应（127.0.0.1:%s）\n' "$MP_HOST_PORT"
    fi
    if (( emby_ok == 0 )) && check_emby_http; then
      emby_ok=1
      printf '  [OK] Emby 已响应（127.0.0.1:%s）\n' "$EMBY_HOST_PORT"
    fi
    if (( mp_ok == 1 && emby_ok == 1 )); then
      return 0
    fi
    sleep 3
  done
  printf '等待超时：MoviePilot=%s Emby=%s。请检查 docker compose 日志。\n' "$mp_ok" "$emby_ok" >&2
  return 1
}
