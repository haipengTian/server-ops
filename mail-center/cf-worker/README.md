# Cloudflare Email Worker 入站转发

无需开放服务器 TCP 25 端口，将所有托管在 Cloudflare 的域名邮件经 HMAC-SHA256 签名后实时转发至 `mail-center`。

## 部署步骤（约 3 分钟）

1. **在 Mail Center 开启入站转发**
   - 登录 Mail Center → **设置 → 项目配置**，在「收件域名」中加入所有要收信的域名（例如 `thpvipemail.top`、`inbox.thpvip.xyz`），保存。
   - 进入 **设置 → Cloudflare 入站转发** → 开启开关 → 点击 **保存配置**（自动生成 64 位签名密钥，或点「生成/轮换密钥」），复制生成的签名密钥和 Webhook 地址（如 `https://mail.thpvip.xyz/api/v1/inbound/cf`）。

2. **在 Cloudflare 创建转发 Worker（二选一）**
   - **网页控制台**：进入 Cloudflare Dashboard → Workers & Pages → 创建 Worker（例如命名为 `mail-center-cf-inbound`）→ 粘贴 `worker.js` 代码并部署 → 在 Worker **Settings → Variables and Secrets** 中添加：
     - 普通变量：`MAIL_CENTER_WEBHOOK_URL` = `https://mail.thpvip.xyz/api/v1/inbound/cf`
     - 机密（Secret）：`INBOUND_WEBHOOK_SECRET` = 第 1 步生成的密钥
   - **Wrangler CLI**：
     ```bash
     cp wrangler.toml.example wrangler.toml
     # 修改 wrangler.toml 中的 MAIL_CENTER_WEBHOOK_URL
     npx wrangler secret put INBOUND_WEBHOOK_SECRET
     npx wrangler deploy
     ```

3. **绑定任意数量的域名**
   - 在 Cloudflare 中选中每个需要收信的域名（如 `thpvipemail.top`）→ **Email → Email Routing → Routing rules**。
   - 启用 **Catch-All address** → Action 选择 **Send to a Worker** → 选择刚部署的 `mail-center-cf-inbound`。
   - 以后每新增一个临时邮箱域名，只需重复第 1 步加域名 + 第 3 步绑定同一个 Worker 即可。
