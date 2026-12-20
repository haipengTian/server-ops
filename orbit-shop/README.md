# 瓜皮发卡（`orbit-shop`）生产部署手册

- **公网域名**：`https://ai.thpvip.com`
- **本机监听**：`127.0.0.1:3019`（仅回环暴露前端容器，`/api/v1/*` 经 Docker 内网反代至 Go 后端，公网 80/443 由主机 nginx 统一做 TLS 终结）
- **容器拓扑**：`frontend`（Next.js 16） + `backend`（Go 1.26 / Gin） + `postgres`（PostgreSQL 16，不暴露宿主机端口）
- **数据目录**：`/opt/orbit-shop`（`postgres/` 持久化数据、`backups/` 备份、`state/` 运行状态）

---

## 一、服务器首次部署（AlmaLinux / CentOS Stream）

### 1. 配置 DNS
在域名控制台为 **`ai.thpvip.com`** 添加指向服务器公网 IP 的 `A` 记录（仅在 IPv6 实际可达时再加 `AAAA`）。

### 2. 初始化环境配置

```bash
cd /opt/server-ops
git pull

cd /opt/server-ops/orbit-shop
sudo bash init.sh v0.1.0 https://ai.thpvip.com
```

`init.sh` 会自动生成权限为 `600` 的 `.env`（包含高熵随机 `POSTGRES_PASSWORD`、`APP_MASTER_KEY`、`ADMIN_INIT_PASSWORD`），并在终端打印初始管理员账号密码。

### 3. 填入 Orbitcard 密钥（推荐启动前填写）

编辑 `/opt/server-ops/orbit-shop/.env`：

```bash
sudo nano /opt/server-ops/orbit-shop/.env
```

填写以下关键项：
- `ORBITCARD_API_KEY`
- `ORBITCARD_API_SECRET`
- `ORBITCARD_PROXY_URL`（可选：如果服务器直连 `orbitcard.cc` 触发 Cloudflare 地区限制 403，则填可用出口代理地址；直连正常则留空）

### 4. 构建并启动容器

#### 方式 A：服务器本机源码直接构建（无需配置 GHCR，推荐首次上线）

先将 `orbit-shop` 源码目录上传或 clone 到 `/opt/orbit-shop-src`（需包含 `backend/` 和 `frontend/`），然后执行：

```bash
cd /opt/server-ops/orbit-shop
sudo bash install.sh --build /opt/orbit-shop-src
```

#### 方式 B：拉取 GHCR 预构建镜像

```bash
cd /opt/server-ops/orbit-shop
sudo bash install.sh
```

`install.sh` 会等待 `postgres`、`backend`、`frontend` 全部通过健康检查（包含 `/api/v1/health` 正常与匿名访问 `/api/v1/admin/dashboard` 返回 `401`）。

### 5. 配置主机 Nginx 与 HTTPS 证书

```bash
cd /opt/server-ops/orbit-shop
sudo bash setup-nginx.sh tianhaipeng34@gmail.com
sudo bash status.sh
```

`setup-nginx.sh` 会先在本地复核健康检查与后台 401 鉴权，再调用 `../nginx/add-site.sh` 签发 Let's Encrypt 证书并写入 `/etc/nginx/conf.d/ai.thpvip.com.conf`，最后从公网复测 `https://ai.thpvip.com/`、`/redeem` 及 `/api/v1/admin/dashboard`。

---

## 二、首次访问与业务配置

1. **登录管理后台**：打开 `https://ai.thpvip.com/admin/login`，使用 `init.sh` 输出的初始管理员凭据登录，并在「支付与安全设置」尽快修改管理员密码。
2. **核对上游连接**：进入后台总览与「卡列表与卡池」，确认 Orbitcard 余额与可用 BIN 产品码实时拉取正常。
3. **配置支付渠道**：在「支付与安全设置」按需配置易支付（Epay）或支付宝当面付（密钥经 `APP_MASTER_KEY` AES-256-GCM 静态加密存库）：
   - 易支付异步回调地址：`https://ai.thpvip.com/api/v1/webhooks/payment/epay`
   - 支付宝当面付异步回调地址：`https://ai.thpvip.com/api/v1/webhooks/payment/alipay_f2f`
   - 正式上线前请关闭 `manual_mock`（测试模拟支付）。
4. **配置商品与库存**：在「商品与套餐配置」核对各商品映射的 `plan_type`（可一键同步 Orbitcard 最新套餐）并批量生成 CDK。

---

## 三、日常运维：备份、升级与恢复

### 1. 在线一致性备份（无需停服）

```bash
cd /opt/server-ops/orbit-shop
sudo bash backup.sh
```

使用 `pg_dump --format=custom` 导出一致快照到 `/opt/orbit-shop/backups/<时间.随机后缀>/db.dump`，同时归档 `deployment.env`（600 权限）与 `docker-compose.yml`。

### 2. 升级版本（自动先备份）

```bash
cd /opt/server-ops/orbit-shop
# 从源码重构建并升级
sudo bash update.sh --build /opt/orbit-shop-src v0.1.1

# 或拉取新版本 GHCR 镜像
sudo bash update.sh v0.1.1

sudo bash status.sh
```

### 3. 从备份恢复数据库

```bash
sudo bash <<'BASH'
set -euo pipefail
cd /opt/server-ops/orbit-shop
source lib.sh
load_env
backup=$(cat "$ORBIT_SHOP_DATA_DIR/state/last-backup")
test -f "$backup/COMPLETE"
compose stop backend frontend
compose exec -T postgres pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner < "$backup/db.dump"
compose start backend frontend
bash status.sh
BASH
```

---

## 四、常用排障命令

```bash
# 查看容器状态、健康接口与备份记录
cd /opt/server-ops/orbit-shop && sudo bash status.sh

# 查看实时日志（backend / frontend / postgres）
cd /opt/server-ops/orbit-shop && sudo docker compose logs -f --tail=100 backend

# 确认仅监听回环 127.0.0.1:3019
ss -lntp '( sport = :3019 )'

# 检查 nginx 与证书
sudo nginx -t && sudo certbot certificates -d ai.thpvip.com
```
