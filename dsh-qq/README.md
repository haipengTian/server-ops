# DeepSeek Harness + qfish + 微博签到推送（QQ 群聊独立实例）

独立隔离的 [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness) + [qfish](https://github.com/hyun20202023-ui/dsh-qfish) + `weibo-notify` 部署：复用服务器上已运行的 `maibot-qq` 中的 **SnowLuma（OneBot v11 `13001`）**，并与 `weibo-checkin`（`wb.thpvip.com`）联动，实现：

1. **QQ 拟人聊天**（`dsh-qq` + `qfish`）：人设、情绪、记忆、表情包、黑话、识图、B 站看视频。
2. **微博签到自动推送**（`weibo-notify`）：接收 `wb.thpvip.com` 的企微 Webhook，无论签到成功、失败还是登录失效，按网页配置的规则推送到指定 QQ 群或 QQ 个人，并统计连续签到天数。
3. **QQ 内向 AI 查询微博签到**（`dsh-weibo-query` 插件）：在 QQ 群或私聊直接问 AI「今天微博签到了吗 / 谁失败了 / 连签几天了」，AI 自动调用工具查真实记录并按人设回复。

```text
wb.thpvip.com (weibo-checkin)
   │  WeCom Webhook (内网 maibot-notify: http://weibo-notify:18788/webhook/wecom?token=...)
   ▼
weibo-notify ──► SnowLuma (ws://snowluma:13001) ──► 推送到网页配置的 QQ 群 / 私聊
   ▲
   │  内网只读查询 (/api/ai/query)
dsh-qq (qfish + dsh-weibo-query) ◄──► SnowLuma ◄──► QQ 群 / 私聊对话与 AI 查询
```

## 端口与数据目录

| 组件 | 本机回环端口 | 建议域名 | 数据目录 |
|---|---|---|---|
| DSH 管理页 | `127.0.0.1:3082` | `dshqq.thpvip.com` | `/opt/dsh-qq/home` |
| qfish 控制台 | `127.0.0.1:3083` | `qfish.thpvip.com` | `/opt/dsh-qq/home/profiles/web/onebot-data` |
| 微博推送配置面板 | `127.0.0.1:18789` | `wbnotify.thpvip.com` | `/opt/dsh-qq/weibo-notify` |

## 部署 / 升级

```bash
cd /opt/server-ops/dsh-qq
./install.sh          # 首次部署（构建镜像、启动 dsh-qq 与 weibo-notify、自动装插件）
# 已有实例拉取新代码后执行：
./update.sh           # 重新构建、自动生成微博面板密码并安装 dsh-weibo-query
```

## 接入微博签到面板（`wb.thpvip.com`）

1. **为微博推送配置页配 HTTPS 域名**（DNS 先加 `wbnotify.thpvip.com` 的 A 记录）：
   ```bash
   bash /opt/server-ops/nginx/add-site.sh \
     --domain wbnotify.thpvip.com \
     --upstream http://127.0.0.1:18789 \
     --email 你的邮箱
   ```
2. **查看自动生成的登录密码**（切勿分享）：
   ```bash
   grep WEIBO_NOTIFY_ADMIN_PASSWORD /opt/server-ops/dsh-qq/.env
   ```
3. **打开 `https://wbnotify.thpvip.com` 登录**：
   - 在 **「推送路由」** 里添加规则（例如：账号 `*`，事件选 `签到结果（成功+失败）` 或 `全部事件`，目标选 QQ 群或 QQ 私聊并填群号/QQ 号）；
   - 点击右上角 **「一键测试推送」** 确认对应 QQ 群/私聊能收到测试卡片；
   - 切到 **「Webhook 与 AI 权限」**，点「复制」拿到 Webhook 地址（形如 `http://weibo-notify:18788/webhook/wecom?token=...`），也可以按需切换 AI 查询权限（全部可查 / 仅限白名单群和 QQ 号）。
4. **填进微博签到面板（`https://wb.thpvip.com`）**：
   - 打开 **设置 → 推送渠道 → 企业微信 Webhook**，粘贴刚才复制的地址；
   - 勾选 **「签到成功」「签到失败」「检测登录失败」** 等需要的事件开关，保存后点 **「测试推送」**，确认 QQ 收到卡片即完成打通。
5. **在 QQ 群或私聊问 AI**：
   - 直接发「今天微博签到了吗」「查一下连签几天了」「最近有没有签到失败的超话」，AI 会自动调用 `weibo_checkin_query` 工具回答。
