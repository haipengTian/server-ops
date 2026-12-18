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
1. 生成 `media/.env` 与强随机 `MP_SUPERUSER_PASSWORD` / `MP_API_TOKEN`（权限 `600`），并**自动复用本机 `pansou/.env` 的 `CERTBOT_EMAIL`**；
2. 拉取镜像、创建 `/opt/media` 目录、启动 MoviePilot 与 Emby 并等待两者 HTTP 就绪；
3. 自动检测域名 DNS 解析：已解析的域名直接调用 [公共 Nginx 工具](../nginx/README.md) 签发 HTTPS 证书并配置反代；尚未解析的会明确提示，后续补完 DNS 再跑一次 `sudo bash media/setup-nginx.sh` 即可。

如需自定义域名或邮箱，直接传参即可（无需 `vi`）：

```bash
sudo bash media/deploy.sh --mp-domain mp.thpvip.com --emby-domain emby.thpvip.com --email 你的邮箱
```

查看自动生成的 MoviePilot 管理员账号与密码：

```bash
sudo grep '^MP_SUPERUSER' media/.env
```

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

打开 `https://<MP_DOMAIN>`，用 `media/.env` 中的管理员账号密码登录：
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

## 4. 海外 VPS 播放 302 防 403 说明

115 返回的播放直链通常会校验**请求直链的 IP** 与 **实际播放设备的 IP** 是否一致：
- **情况 A（推荐）**：你的看片设备（或家里软路由）挂了与这台海外 VPS 同出口的代理 → 直接走 **302 重定向**，0 带宽中转消耗，流畅播 4K。
- **情况 B**：看片设备国内直连不挂代理，如果 302 报 `403`：
  - 若 VPS 线路好、流量充裕：在 `P115StrmHelper` 中切换为**代理流模式（中转）**，由 VPS 中转视频流，国内直连不报 403；
  - 若 VPS 流量紧张：保留 VPS 端 MoviePilot 全自动追剧整理进 115，看片端直接用 **VidHub / Infuse / 网易爆米花** 直连 115 播放。

---

## 5. 日常检查、备份与升级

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
