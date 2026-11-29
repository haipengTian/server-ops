# Suiji 个人主页书签部署

把个人主页书签工作台部署到 **https://nav.thpvip.xyz**。

- 端口：仅发布 `127.0.0.1:3015`，由主机 nginx 提供 HTTPS 反向代理。
- 存储：单容器原子 JSON 文件持久化到 `/opt/suiji/data`（包含 `suiji.json` 与 `suiji.json.bak`），停机备份存于 `/opt/suiji/backups`。
- 镜像：支持 GHCR 固定版本镜像（如 `ghcr.io/haipengtian/suiji:v0.1.0`）或服务器本地固定构建镜像（如 `suiji:v0.1.0`），拒绝 `latest` 滚动标签。

## 1. 准备镜像并启动容器

### 方式 A：通过 GitHub Actions + GHCR 发布（推荐）

将本地 `suiji` 项目推送到 `haipengTian/suiji` 仓库并打 tag（例如 `v0.1.0`），确认 `.github/workflows/release-image.yml` 运行成功。若仓库为私有，先在服务器登录 GHCR：

```bash
docker login ghcr.io
```

然后在服务器执行首次安装：

```bash
cd /opt/server-ops
git pull --ff-only origin main
cd suiji
sudo bash install.sh ghcr.io/haipengtian/suiji:v0.1.0
sudo bash status.sh
```

### 方式 B：服务器就地源码构建（不依赖 GHCR）

将 `suiji` 源码上传到服务器（例如 `/opt/suiji/src`），先构建固定版本镜像再安装：

```bash
docker build -t suiji:v0.1.0 /opt/suiji/src
cd /opt/server-ops/suiji
sudo bash install.sh suiji:v0.1.0
sudo bash status.sh
```

`install.sh` 会自动生成 `.env`、校验空数据目录、将 `/opt/suiji/data` 授权给容器内 `node` 用户（`1000:1000`），并等待容器健康检查通过。

## 2. 开放 HTTPS 域名 `nav.thpvip.xyz`

将 `nav.thpvip.xyz` 的 DNS A/AAAA 记录指向服务器，确认公网 80/443 可达主机 nginx，在服务器执行：

```bash
cd /opt/server-ops/suiji
read -r -p '证书通知邮箱: ' email
sudo bash setup-nginx.sh "$email"
```

脚本复用公共 [nginx/add-site.sh](../nginx/add-site.sh)，签发 Let's Encrypt 证书并配置反向代理到 `http://127.0.0.1:3015`，先 `nginx -t` 再重载，不影响其他站点。

## 3. 初始化管理员与一键收藏

直接打开 <https://nav.thpvip.xyz>：

1. 点击右上角 **「初始化管理」**，设置管理员密码并自动登录。
2. 点击左侧 **「一键收藏工具」**，把 **「收藏到 Suiji」** 拖到浏览器书签栏，即可在任意网站一键收藏。

## 4. 备份与升级

每次升级前都会先停机打包完整 `/opt/suiji/data`、`.env` 与旧镜像引用到 `/opt/suiji/backups`：

```bash
cd /opt/server-ops/suiji
# 单独停机备份
sudo bash backup.sh

# 升级到新固定版本（GHCR 或本地构建均可）
sudo bash update.sh ghcr.io/haipengtian/suiji:v0.1.1
# 或：sudo bash update.sh suiji:v0.1.1
sudo bash status.sh
```

## 5. 回滚与恢复

若升级失败或需要回退到历史备份，使用备份目录执行恢复（解压到新的 `data.restore-<时间>`，不覆盖原数据目录）：

```bash
cd /opt/server-ops/suiji
sudo bash restore.sh /opt/suiji/backups/替换成实际备份目录
sudo bash status.sh
```
