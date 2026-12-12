# MyDouyin 更新加速镜像部署

将 MyDouyin 手机端/电视端更新镜像服务部署到 **https://dl.thpvip.com**。

- **本机端口**：`127.0.0.1:8096`，由主机 nginx 提供 HTTPS 反向代理。
- **核心能力**：在海外服务器内部跟随 GitHub Release 的 302 跳转（`github.com` → `release-assets.githubusercontent.com`）并流式返回，手机端全程直连 `dl.thpvip.com`，不访问 GitHub。
- **安全边界**：仅放行 `haipengTian/gpYule` 的 `SHA256SUMS`、`update-android.json`、`update-linux-amd64.json` 和 `mydouyin-tv-*.apk`，其他路径一律返回 `404`，防止被当作开放代理滥用。
- **即时生效**：`SHA256SUMS` 与 `update-*.json` 返回 `Cache-Control: no-store`，发新版本后秒级生效；无需重启此容器。

## 1. 启动加速容器

```bash
cd /opt/server-ops
git pull --ff-only origin main
cd mydouyin-dl
sudo bash install.sh
sudo bash status.sh
```

## 2. 绑定 HTTPS 域名 `dl.thpvip.com`

先将 `dl.thpvip.com` 的 DNS A 记录指向本服务器公网 IPv4（如用 Cloudflare 首次签发证书先选“仅 DNS”），然后执行：

```bash
cd /opt/server-ops/mydouyin-dl
read -r -p '证书通知邮箱: ' email
sudo bash setup-nginx.sh "$email"
```

## 3. 验证公网访问

```bash
curl -fsS https://dl.thpvip.com/mydouyin/SHA256SUMS
curl -fsS https://dl.thpvip.com/mydouyin/update-android.json
```

看到 `mydouyin-tv-*.apk` 的 SHA-256 列表和版本 JSON 即说明国内手机直连更新已就绪。
