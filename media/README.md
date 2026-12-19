# MoviePilot + Emby（115 云端影院）

与 PanSou 同机部署在海外服务器（CentOS Stream 9，Docker + 主机 Nginx + SELinux）：
- **MoviePilot**：默认监听 `127.0.0.1:3020`（域名示例 `mp.thpvip.com`），负责订阅追剧/追番、调 PanSou 转存或 115 离线、重命名整理、生成 `.strm` 及 302 跳转。
- **Emby**：默认监听 `127.0.0.1:8098`（域名示例 `emby.thpvip.com`，避开仓库内已占用的 8096），负责扫描 `/media` 下的 `.strm` 生成中文海报墙与多端同步播放。

两容器共享 `/opt/media/strm:/media:z`（注意是**小写 `:z`**，确保 SELinux Enforcing 下双容器可共同读写），私有配置目录使用 `:Z`。容器默认合计内存上限 `3g`（各 `1536m`），适配约 4GB 空闲内存。

---

## 1. 一键部署（推荐，免手动改配置）

先在 DNS 为 `mp.thpvip.com` 和 `emby.thpvip.com` 添加指向本机公网 IP 的 A 记录（若用 Cloudflare 首次签发请先选「仅 DNS」），然后在服务器执行一条命令：

```bash
cd /opt/server-ops
git pull --ff-only origin main
sudo bash media/deploy.sh
```

`deploy.sh` 会自动完成：
1. 生成 `media/.env`（权限 `600`），并**自动复用本机 `pansou/.env` 的 `CERTBOT_EMAIL`**；
2. 拉取镜像、创建 `/opt/media` 目录、启动 MoviePilot 与 Emby 并等待两者 HTTP 就绪；
3. 自动检测域名 DNS 解析：已解析的域名直接调用 [公共 Nginx 工具](../nginx/README.md) 签发 HTTPS 证书并配置反代；尚未解析的会明确提示，后续补完 DNS 再跑一次 `sudo bash media/setup-nginx.sh` 即可。

如需自定义域名或邮箱，直接传参即可（无需 `vi`）：

```bash
sudo bash media/deploy.sh --mp-domain mp.thpvip.com --emby-domain emby.thpvip.com --email 你的邮箱
```

部署完成后，直接打开 `https://<MP_DOMAIN>` 在首次设置向导页面创建 MoviePilot v3 的超级管理员账号与密码。

---

## 2. 分步部署（可选）

如果你想分步执行（例如先不绑域名，用 SSH 隧道本地预览）：

```bash
sudo bash media/init.sh
sudo bash media/install.sh
```

本地 SSH 隧道预览：

```bash
ssh -p 8866 -L 13020:127.0.0.1:3020 -L 18098:127.0.0.1:8098 avatar@服务器公网IP
```

保持隧道打开，在电脑访问：
- MoviePilot：`http://127.0.0.1:13020`
- Emby：`http://127.0.0.1:18098`

DNS 生效后再单独启用 HTTPS（支持 `--only mp` 或 `--only emby`）：

```bash
sudo bash media/setup-nginx.sh
```

---

## 3. 首次初始化顺序（按顺序做，少踩坑）

### 第一步：初始化 Emby（重要：关掉伤 115 的扫盘项）

打开 `https://<EMBY_DOMAIN>` 完成向导（语言选中文，先跳过添加媒体库），进入 **控制台**：
1. **API 密钥** → 新建一个密钥（命名 `MoviePilot`），复制备用。
2. **媒体库** → 新建 3 个库，文件夹分别选：
   - 电影 → `/media/movies`
   - 剧集 → `/media/tv`
   - 动漫（内容类型选「电视节目」）→ `/media/anime`
3. **关键防风控设置**（新建每个媒体库时点右上角「显示高级设置」）：
   - **关闭**「启用实时监控」（由 MoviePilot 入库时主动通知刷新）
   - **关闭**「视频预览缩略图 / 章节图片提取」
   - **关闭**「片头检测 / 音频指纹」（这些功能会触发 Emby 疯狂拉流读取 115，极易触发风控）

### 第二步：在 PanSou 后台建一个专用账号

本机 PanSou（`https://sou.thpvip.com`）已开启 `AUTH_ENABLED=true`。
请打开 `https://sou.thpvip.com/admin` → **用户管理**，新建一个普通用户（如 `moviepilot`）供 MoviePilot 侧插件调用，不要把管理员密码填到第三方插件里。

### 第三步：配置 MoviePilot

打开 `https://<MP_DOMAIN>`，完成首次向导创建超级管理员并登录：
1. **接入 Emby 媒体服务器**：
   - 设置 → 媒体服务器 → 添加 **Emby**
   - 服务器地址填容器内网地址：`http://emby:8096`
   - 外网访问地址填：`https://<EMBY_DOMAIN>`
   - API 密钥填第一步复制的 Emby API Key
2. **配置 115 网盘存储**：
   - 建议先在 115 网盘里建好两个目录：`/待整理` 和 `/媒体库`（下设 `电影`、`剧集`、`动漫`）。
   - 在 MoviePilot「存储」里接入 115（优先使用 115 开放平台授权或按插件文档扫码授权）。
3. **添加 115 插件仓库并安装插件**：
   - 插件市场 → 插件仓库设置 → 添加：`https://github.com/DDSRem-Dev/MoviePilot-Plugins`
   - 安装核心插件 **115网盘STRM助手（`P115StrmHelper`）**：
     - 本地 STRM 目录映射为 `/media`（对应 `/media/movies`、`/media/tv`、`/media/anime`）
     - 302 跳转外部地址填 `https://<MP_DOMAIN>`（由 MoviePilot 内置 Nginx 转发 `/api/` 到 3001）
     - 开启入库后自动通知 Emby 刷新
4. **接入 PanSou 与追番源**：
   - **影视剧 / 完结番（0 离线配额）**：安装支持 PanSou 的网盘订阅/搜索插件，地址填 `https://sou.thpvip.com`（使用第二步创建的普通账号），限定网盘类型为 `115`，自动秒转存进 `/待整理`。
   - **当季连载动漫（用 1500 次/月离线配额）**：在 MoviePilot 接入 **蜜柑计划（Mikanani）** 等公开追番源，将下载器指向 115 离线下载。

---

## 4. Emby 302 零带宽直连播放（不走服务器流量）

容器已默认映射 `127.0.0.1:8099` 到 MoviePilot 的 **`Emby 302 反向代理`** 插件端口：
1. 在 MoviePilot 打开 **我的插件 → `Emby 302 反向代理` → 配置**：
   - 开启 **启用插件**（可选开启 **外部播放器**）
   - **Emby 服务器地址**：填 `http://emby:8096`
   - **代理监听地址**：`0.0.0.0`，**代理监听端口**：`8099`
   - 保存后确认 `Emby 302 反向代理` 运行中。
2. 在服务器执行一条命令把 `https://emby.thpvip.com` 切换到 302 反代入口：
   ```bash
   sudo bash media/setup-nginx.sh --only emby --use-302
   ```
   切换后用客户端（VidHub / Infuse / SenPlayer / Yamby / Hills / Emby Theater）播放时，视频流直接 302 跳转到 115 阿里云 OSS CDN，**不消耗海外 VPS 视频带宽**。

---

## 5. 对话加片 + 蜜柑计划自动追番（`media-mcp`）

`media-mcp` 容器运行在同网络 `http://media-mcp:8080/mcp`（仅内网可见），内置 **PanSou 115 搜索排序、115 分享永久转存、115 离线下载、蜜柑计划追番 30 分钟后台巡检**：
1. 在服务器用 `init.sh` 写入本地凭据（不会提交 Git），然后重启 `media-mcp`：
   ```bash
   sudo bash media/init.sh \
     --pansou-user moviepilot --pansou-pass 你的PanSou密码 \
     --mp-user 你的MP管理员 --mp-pass 你的MP密码 --mp-api-token 你的MP_API_TOKEN
   sudo bash media/update.sh
   ```
2. 在 MoviePilot **设定 → 系统 → 智能助手配置** 中：
   - 填好你的 LLM 提供商（如 DeepSeek / OpenAI 兼容地址 `sub2api` / `cliproxyapi`）和 API Key；
   - 在 **外部 MCP 工具 → 设置 MCP → 添加服务器**：
     - 名称：`media-mcp`
     - 传输类型：`HTTP`
     - 服务地址：`http://media-mcp:8080/mcp`
   - 在 **设定 → 消息 & 交互** 绑定你的 Telegram / 微信 ClawBot / QQ，即可随时发一句话自动找片转存入库或追更蜜柑新番。

---

## 6. 夸克 SVIP 接入（OpenList 夸克 TV 302 + 自动转存 STRM）

`openlist` 容器运行在 `127.0.0.1:5244`（内网 `http://openlist:5244`），与 Emby 302 反向代理同网互通：
1. **挂载夸克 TV 驱动（用于 302 零带宽播放）**：
   - 如需公网管理 OpenList，先给 `list.thpvip.com` 加 A 记录后运行 `sudo bash media/setup-nginx.sh --only list`（或用 SSH 隧道 `-L 15244:127.0.0.1:5244` 访问）；
   - 查看 OpenList 初始管理员密码：`sudo docker compose --project-directory media --env-file media/.env -p media logs openlist | grep -i password`；
   - 登录 OpenList 后台 → **存储 → 添加 → 驱动选 `夸克TV`**，挂载路径填 **`/quark`**，保存后按提示扫码授权（并禁用再启用一次以写入 Token）。
2. **写入夸克 Cookie（用于 Telegram / 订阅自动秒转存夸克分享）**：
   ```bash
   sudo install -d -m 700 /opt/media/mcp
   sudo sh -c 'cat > /opt/media/mcp/quark.cookie' <<'EOF'
   粘贴你的夸克网页Cookie（pan.quark.cn 任意请求的 Cookie）
   EOF
   sudo chmod 600 /opt/media/mcp/quark.cookie
   ```
   无需重启容器，立即生效；验证 `curl -s http://127.0.0.1:8089/health` 显示 `"quark_cookie_configured":true`。

---

## 7. 日常检查、备份与升级

```bash
sudo bash media/verify.sh
sudo bash media/status.sh
sudo bash media/backup.sh
sudo bash media/update.sh

# 查看日志
sudo docker compose --project-directory media --env-file media/.env -p media logs --tail=100 moviepilot
sudo docker compose --project-directory media --env-file media/.env -p media logs --tail=100 emby
```

备份保存在 `/opt/media/backups/<时间戳>/`（含 MoviePilot 配置、Emby 配置、`.strm` 目录及 `.env`，跳过浏览器缓存），确认出现 `COMPLETE` 文件即为完整备份。
