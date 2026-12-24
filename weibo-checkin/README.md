# 扫码登录微博，每天自动签到超话

使用 [ranqingwen/weibo-chaohua-checkin](https://github.com/ranqingwen/weibo-chaohua-checkin) 的独立 Web 面板：扫码添加微博账号，自动保存 Cookie，定时签到并发送结果及失效通知。只用扫码方式，不保存微博密码。

目标服务器 `107.173.58.219`（CentOS Stream 9 / x86_64）。专用面板使用独立域名 `wb.thpvip.xyz`，监听 `127.0.0.1:8787`，数据单独放在 `/opt/weibo-checkin/data`。`ql.thpvip.xyz` 继续指向青龙 `127.0.0.1:5700`，不切换其入口，青龙容器和数据保留。若青龙里已有微博签到任务，启用新面板定时前先禁用旧任务。

用户已执行启动和检查：容器 `healthy`、登录页 HTTP 200、未登录账号接口 HTTP 401。`wb.thpvip.xyz` 的 A 记录已解析到目标服务器；HTTPS 接入、扫码、真实签到和通知接收待实际操作确认。

## 1. 准备服务器本地目录和密码

以 root 执行。先确认 `ss` 没有显示 8787 的监听服务。`compose.yaml` 和 `.env` 如已存在，应直接检查原文件，不覆盖。

```bash
ss -lntp 'sport = :8787'
install -d -m 700 /opt/weibo-checkin
install -d -o 10001 -g 10001 -m 700 /opt/weibo-checkin/data
cd /opt/weibo-checkin
(
  set -e
  umask 077
  set -o noclobber
  panel_password=$(openssl rand -hex 24)
  printf 'PANEL_USER=avatar\nPANEL_PASSWORD=%s\n' "$panel_password" > .env
)
```

将本目录 `docker-compose.yml` 保存为服务器 `/opt/weibo-checkin/compose.yaml`，并将 `cookie_writeback.py` 保存为 `/opt/weibo-checkin/cookie_writeback.py`（权限 `chmod 644` 供容器内 UID `10001` 只读加载）。不要执行上游默认 Compose：上游默认会将 8787 暴露到公网，且带示例密码。

本配置继续使用上游固定摘要镜像，通过只读挂载的 `cookie_writeback.py` 启动 `uvicorn cookie_writeback:app`：在确认微博登录有效且未被并发重扫码覆盖的前提下，自动将微博响应下发的新非空 `Set-Cookie`（如 `SUB` / `SUBP` / `XSRF-TOKEN`）合并回写到 `accounts.json`（只增改不删除已有登录键、日志只记录 Cookie 名称不记录值），尽量延长自然有效期。如需停用该增强，删除 `command` 与 `cookie_writeback.py` 挂载行即可回退纯上游入口。

本配置让应用以 UID/GID `10001:10001` 运行，程序文件只读，数据卷可写，`:Z` 适配 SELinux。服务器面板密码由 OpenSSL 随机生成，仅保存在 root 可读的 `.env`，没有写进部署文件。面板需要的是新账号，与青龙账号无关。

## 2. 启动并检查鉴权

```bash
cd /opt/weibo-checkin
docker compose config --quiet
docker compose pull
docker compose up -d --wait --wait-timeout 120
docker compose ps
curl --noproxy '*' --max-time 10 -sS -o /dev/null \
  -w '登录页面 HTTP %{http_code}\n' http://127.0.0.1:8787/login
curl --noproxy '*' --max-time 10 -sS -o /dev/null \
  -w '未登录账号接口 HTTP %{http_code}\n' http://127.0.0.1:8787/api/accounts
```

预期容器为 `healthy`、登录页 `200`、未登录账号接口 `401`。如不符合，保持原域名入口，查看本服务日志：

```bash
docker compose -f /opt/weibo-checkin/compose.yaml logs --tail=80
```

本配置固定公开可拉取的 linux/amd64 镜像摘要 `sha256:be8d3441ae7fd4b073f1f5b44121c2c9952fc695e664fe6a681bba948edfb38a`；镜像的源码标签对应提交 `a07695ab0f47cc92d81dcefc93fae1268c57d3e4`。没有使用会漂移的 `latest` 标签，也没有自动更新容器。

## 3. 用 wb.thpvip.xyz 接入新面板

只有上一步检查通过才执行。使用现有 [Nginx 接入工具](../nginx/README.md)，为新域名签发独立证书并配置上游 8787，不修改青龙的域名和证书。域名如使用 Cloudflare，首次接入保持仅 DNS：

```bash
read -r -p '证书通知邮箱: ' cert_email
bash /opt/server-ops/nginx/add-site.sh \
  --domain wb.thpvip.xyz \
  --upstream http://127.0.0.1:8787 \
  --email "$cert_email"
```

若接入脚本报错，按其错误修复，不覆盖其他站点。它会在签发、配置检查或 HTTPS 检查失败时恢复原站点。

浏览器打开 **https://wb.thpvip.xyz**，应看到「微博超话签到面板」登录页。在自己的 SSH 终端用下面命令查看密码，记录到密码管理器；不要把这个输出截图或发到聊天：

```bash
cat /opt/weibo-checkin/.env
```

使用 `avatar` 和该随机密码登录。青龙仍通过 **https://ql.thpvip.xyz** 访问。

## 4. 扫码并验证一次真实签到

1. 点击「添加账号」→「扫码登录」，使用微博 App 扫码并在手机确认。成功后检查账号昵称是否正确。
2. 先点击「检测登录」和「检测签到」，确认登录有效、关注超话数量符合预期。
3. 点击「立即签到」，再在微博里核对今日签到状态。界面显示成功但超话数量为 0 时，应先排查列表获取，不能算验收成功。
4. 打开设置：自动签到设为每天 `08:00`，关闭密码自动重登，登录检测间隔设为 `6` 小时。完成账号检测后保存设置，并确认页面显示下一次登录检测时间。该固定版本在没有账号检测记录时，登录检测任务可能不排期，因此顺序不能省略。
5. 配置推送渠道：
   - **通过同机麦麦推送到 QQ 群/私聊（推荐）**：
     1. 先按 `codex/maibot-docker` 分支的 `maibot-qq/RELEASES.md` 升级麦麦到包含 `微博签到推送`（`haipengtian.weibo-notify`）插件的镜像；升级会自动创建内部网络 `maibot-notify`。
     2. 在服务器将本目录最新的 `docker-compose.yml` 同步到 `/opt/weibo-checkin/compose.yaml`（新增 `maibot-notify` 外部网络接入），再执行 `docker compose -f /opt/weibo-checkin/compose.yaml up -d --wait`。
     3. 在麦麦后台 **插件管理 → 微博签到推送 → 设置** 填入随机生成的 `Webhook 密钥`（例如 `openssl rand -hex 24`）并保存；然后在麦麦左侧边栏 **插件扩展 → 微博签到推送** 中按微博账号与事件类型（签到成功/失败、登录失效/异常、测试推送等）配置目标 QQ 群或 QQ 私聊。
     4. 回到微博面板 **设置 → 推送渠道 → 企业微信 Webhook** 填入：
        ```text
        http://maibot:18788/webhook/wecom?token=你的Webhook密钥
        ```
     5. 保留「签到成功」「签到失败」「检测登录失败」等需要的事件开关，推送整点留空避免失效通知被时间过滤，点击「测试推送」确认对应 QQ 群/私聊收到排版消息。
   - **或配置其他已有推送渠道**：点击「测试推送」，确认手机实际收到。

扫码后仍使用 Cookie，只是不再手工复制；有效期由微博决定。失效通知后重新扫码。上游支持同 UID 更新账号，重新扫码可更新已有账号凭据，无需先删除。

上游还提供实验性微博密码登录，会将记住的密码明文存入数据文件；不要使用此方式。登录会话也保存在数据目录，变更面板密码并不会自动撤销已存在的会话；怀疑凭据泄露时应停止服务并单独撤销旧会话，而不只修改 `.env`。

## 停止使用专用面板

如新面板不能使用，青龙仍可从 `ql.thpvip.xyz` 访问，无需切换入口、删容器或重建数据。需要暂停新面板时执行：

```bash
docker compose -f /opt/weibo-checkin/compose.yaml stop
```

停止后 `wb.thpvip.xyz` 会因后端停用返回错误，但数据保留；需恢复时运行同一 Compose 的 `start`。切回旧签到任务前先停用新面板，防止两个服务同时签到。

## 备份和后续检查

备份前停止新面板，将整个 `/opt/weibo-checkin` 目录保存到受保护的位置，再启动服务。它包含面板密码、微博 Cookie、通知令牌和会话，不公开分享、不提交 Git。升级前保留旧 Compose 和完整数据备份；升级后的数据不能直接交给旧镜像回退，需恢复配套备份。

本地已检查 Compose 配置和镜像元数据，服务器健康和匿名接口鉴权已由用户输出确认。新域名 HTTPS、扫码、真实签到与通知接收，以实际操作结果验收。
