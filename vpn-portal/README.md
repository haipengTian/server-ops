# 星桥 VPN 客户门户（`vpn-portal`）生产部署手册

- **公网域名**：`https://v.thpvip.xyz`
- **本机监听**：`127.0.0.1:3018`（仅回环暴露，公网 80/443 由主机 nginx 统一反代与 TLS 终结）
- **应用源码仓库**：<https://github.com/haipengTian/vpn-portal>
- **容器镜像**：`ghcr.io/haipengtian/vpn-portal:v0.1.0`（`linux/amd64`，由 GitHub Actions 自动构建）
- **数据目录**：`/opt/vpn-portal/data`（保存 `portal.sqlite` 与 `uploads/` 收款码，容器内 `node` 用户 `uid=1000` 读写）

> **单副本约束**：业务采用 Node 22 内置单文件 SQLite，必须单容器单副本运行，勿多副本共享同一数据目录。

---

## 一、GitHub 镜像发布（首次必做）

`vpn-portal` 仓库内置了 `.github/workflows/docker-image.yml`：每次推送 `main` 或 `v*` 标签，会自动运行 `pnpm typecheck`、`pnpm test`，通过后构建 `linux/amd64` 镜像并推送到 GHCR。

1. 在 GitHub 网页新建空仓库：`https://github.com/new` → 仓库名填 **`vpn-portal`**（不勾选 README / .gitignore）。
2. 在本机推送代码与首版标签 `v0.1.0`：

```powershell
cd e:\workspace\personal\ai\vpn-portal
git push -u origin main
git push origin v0.1.0
```

3. 打开 `https://github.com/haipengTian/vpn-portal/actions`，等待 **Build and publish Docker image** 运行变绿（约 2～3 分钟）。
4. **首次发布设置包可见性**（二选一）：
   - **推荐（免服务器登录拉取）**：打开 GitHub 个人主页 → **Packages** → `vpn-portal` → **Package settings** → **Change visibility** → 设为 **Public**（镜像不含任何密钥或数据库）。
   - **或保持私有镜像**：在服务器执行 `docker login ghcr.io -u haipengTian`（使用带 `read:packages` 权限的 Classic PAT）。

---

## 二、服务器首次部署（AlmaLinux / CentOS Stream）

### 1. 配置 DNS
在域名控制台为 **`v.thpvip.xyz`** 添加指向服务器公网 IP 的 `A` 记录（仅在 IPv6 实际可达时再加 `AAAA`）。

### 2. 确认基础环境
服务器已有 Docker Engine、Compose 插件，且主机 nginx 已按 `../nginx/install.sh` 完成初始化；确认架构为 `x86_64`（`uname -m`）且公网 `80/443` 端口放行。

### 3. 拉取部署文件并启动服务

```bash
cd /opt/server-ops
git pull

cd /opt/server-ops/vpn-portal
sudo bash init.sh ghcr.io/haipengtian/vpn-portal:v0.1.0 https://v.thpvip.xyz
sudo bash install.sh
sudo bash setup-nginx.sh 你的证书邮箱
sudo bash status.sh
```

> **备用（不走 GHCR，服务器本机源码直接构建）**：
> 若源码已同步到 `/opt/vpn-portal-src`，可直接执行：
> `sudo bash init.sh vpn-portal:latest https://v.thpvip.xyz && sudo bash install.sh --build /opt/vpn-portal-src`

脚本自动完成的动作：
- `init.sh`：生成权限为 `600` 的 `.env`，初始化 `/opt/vpn-portal/data`、`backups/`、`state/` 并赋权 `1000:1000` 及 SELinux `:Z` 标签。
- `install.sh`：拉取镜像并 `docker compose up -d --wait`，直到健康检查确认 `/login` 返回 200、`PORTAL_MODE=live` 且匿名 `/api/portal/admin/customers` 返回 `401`。
- `setup-nginx.sh`：复核本地鉴权生效后调用 `../nginx/add-site.sh` 签发 Let's Encrypt 证书并写入 `/etc/nginx/conf.d/v.thpvip.xyz.conf`，再从公网验证 `https://v.thpvip.xyz/login`（200）与 `https://v.thpvip.xyz/api/portal/admin/customers`（401）。

---

## 三、首次访问与后台初始化（零 `.env` 密钥配置）

1. **立即打开 `https://v.thpvip.xyz/login`**：
   - 首次启动展示「创建管理员账号」，填写管理员用户名与强密码（≥ 8 位）提交。
   - 提交后 `/api/portal/auth/setup` 自动永久锁定，任何人无法再次注册管理员。
2. **自动进入「面板与设置」（`/admin/settings`）**：
   - **面板连接**：填写 Remnawave 面板地址（如 `https://panel.thpvip.xyz`）和 API Token（无需加 `Bearer `），点击「保存连接配置并检测」。
   - **默认开通组**：从下拉列表选择新用户默认分配的内部组（如 `Default-Squad` 或 `NORMAL`）并点击「保存开通组」，状态徽章变为绿色「面板就绪」。
   - **站点与客服**：配置品牌名、首页公告与微信/QQ/Telegram 联系方式。
   - **收款码设置**：填写收款人核对名并上传微信/支付宝收款码。
   - **客户端下载**：如 GitHub 国内下载慢，可替换为你的网盘或加速链接。
3. **导入已有老用户（`/admin/customers`）**：
   - 点击「导入 Remnawave 老用户」，勾选面板现有用户生成门户账号并一键复制交付话术发给客户。
   - 随时可点击行内「改分组」按钮调整用户的多个 Remnawave 内部组，或点「加量/延期」手动续费。

---

## 四、上线验收清单

- [ ] 匿名访问 `https://v.thpvip.xyz/api/portal/admin/customers` 返回 `401`
- [ ] `https://v.thpvip.xyz/login` 显示正常，且完成首次管理员初始化后再次访问不再出现初始化表单
- [ ] 管理员登录 `/admin/settings` 显示面板绿色「就绪」，节点数与内部组列表准确
- [ ] 客户登录 `/home` 可见真实流量环形图与近 14 天趋势面积图，`/subscription` 可一键导入与扫码，`/guides` 按设备展示图文教程
- [ ] 测试一次 CDK 生成与兑换（或套餐下单 → 管理员勾选到账核账开通），确认 Remnawave 面板流量与到期时间同步生效

---

## 五、日常运维：备份、升级与回滚

### 1. 手动一致性备份

```bash
cd /opt/server-ops/vpn-portal
sudo bash backup.sh
```

脚本会短暂停止容器保证 SQLite WAL 落盘一致，打包完整 `data/`（含 `portal.sqlite` 与 `uploads/` 收款码）到 `/opt/vpn-portal/backups/<时间.随机后缀>/data.tar.gz`，再自动恢复容器运行。备份目录权限 `700`，内含后台保存的面板 Token，请妥善保管。

### 2. 发布新版本并升级

本机发版：
```powershell
cd e:\workspace\personal\ai\vpn-portal
git tag -a v0.1.1 -m "v0.1.1"
git push origin main --tags
```
待 GitHub Actions 构建完成后，在服务器一键升级（自动先备份再换镜）：
```bash
cd /opt/server-ops/vpn-portal
sudo bash update.sh ghcr.io/haipengtian/vpn-portal:v0.1.1
sudo bash status.sh
```

### 3. 从备份恢复

```bash
sudo bash <<'BASH'
set -euo pipefail
cd /opt/server-ops/vpn-portal
docker compose stop vpn-portal
cat /opt/vpn-portal/state/last-backup
backup=/opt/vpn-portal/backups/替换为实际备份目录
test -f "$backup/COMPLETE"
recovery=/opt/vpn-portal-recovery-$(date +%Y%m%d-%H%M%S)
install -d -m 700 "$recovery/data"
tar --numeric-owner -xzf "$backup/data.tar.gz" -C "$recovery/data"
chown -R 1000:1000 "$recovery/data"
cp "$backup/deployment.env" .env
chmod 600 .env
sed -i "s|^VPN_PORTAL_DATA_DIR=.*|VPN_PORTAL_DATA_DIR=$recovery|" .env
bash install.sh
bash status.sh
BASH
```

---

## 六、常用排障命令

```bash
# 查看容器状态与健康检查结果
cd /opt/server-ops/vpn-portal && sudo bash status.sh

# 查看最近 100 行实时日志
cd /opt/server-ops/vpn-portal && sudo docker compose logs -f --tail=100

# 确认仅监听回环 127.0.0.1:3018
ss -lntp '( sport = :3018 )'

# 检查 nginx 配置与证书状态
sudo nginx -t && sudo certbot certificates -d v.thpvip.xyz
```
