# PerPay 个人支付宝收款网关部署手册

- **公网域名**：`https://pay.thpvip.com`
- **本机监听**：`127.0.0.1:6190`（仅回环暴露，由主机 nginx 统一反代与 TLS 终结）
- **上游项目**：<https://github.com/Mashiro0619/PerPay>
- **数据目录**：`/opt/perpay`（`data/` SQLite 库、`backups/` 自动备份、`secrets/` 主加密密钥，容器内 `1000:1000` 读写）

> ⚠️ **严禁执行 `docker compose down -v` 或删除 `/opt/perpay/secrets/`**，否则已加密存储的支付宝配置将无法解密。

---

## 一、服务器一键部署

1. 在域名控制台为 **`pay.thpvip.com`** 添加指向服务器公网 IP 的 `A` 记录。
2. 服务器执行：

```bash
cd /opt/server-ops && git pull
cd /opt/server-ops/perpay

sudo bash init.sh ghcr.io/mashiro0619/perpay:latest https://pay.thpvip.com
sudo bash install.sh
sudo bash setup-nginx.sh
sudo bash status.sh
```

3. 获取首次初始化管理员所需的一次性 `setup_token`：

```bash
cd /opt/server-ops/perpay
sudo docker compose logs --tail=80 app
```

打开 `https://pay.thpvip.com` 使用该令牌创建管理员账号。

---

## 二、对接瓜皮发卡（`https://ai.thpvip.com`）

1. **在 PerPay 后台（`https://pay.thpvip.com`）**：
   - 绑定你的支付宝收款码与开放平台查账应用；
   - 新建站点「瓜皮发卡」，在 **网站设置 → 接入与通知** 填写：
     - **通知来源**：`https://ai.thpvip.com`（仅填协议+域名，不带路径）
     - **返回来源**：`https://ai.thpvip.com`
   - 在「接入助手」选择 **易支付 V1（MD5）**，复制 **网关地址**（`https://pay.thpvip.com`）、**商户 PID** 和 **V1 商户密钥**。
2. **在瓜皮发卡后台（`https://ai.thpvip.com/admin/settings`）**：
   - 开启 **彩虹易支付协议（`epay`）**；
   - 填入 `https://pay.thpvip.com`、PID、KEY，并**关闭微信支付子通道（仅保留支付宝）**后保存；
   - 关闭最上方 **`manual_mock`（测试支付）**。
