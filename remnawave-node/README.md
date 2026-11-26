# Remnawave 节点加固部署（VLESS + XTLS-Vision + REALITY）

面向独立海外节点 VPS（如 AlmaLinux 9 / CentOS Stream 9 / Rocky 9 / Debian / Ubuntu），默认对接主面板服务器 `107.173.58.219`。不含任何真实密钥：`SECRET_KEY`、REALITY 密钥对与 `shortId` 均仅在服务器/面板本地生成保存。

## 加固要点

1. **协议与伪装**：主力使用 **VLESS + XTLS-Vision + REALITY（TCP 443）**，通过 `check-sni.sh` 在新节点本机实测挑选低延迟、支持 TLS 1.3 + X25519 + H2、无跨站跳转的正规目标站，避开烂大街默认域名。
2. **隐藏控制端口**：`harden.sh` 通过 `firewalld` / `ufw` 将节点控制端口 `2222/tcp` **严格限制为仅面板 IP (`107.173.58.219/32`) 可达**，防止全网扫描识别节点 API；公网仅暴露 `443/tcp` 与 SSH。
3. **防滥用与防回环路由**：[reality-profile.example.json](reality-profile.example.json) 屏蔽 `bittorrent`、`geoip:private` 与外发邮件端口 `25,465,587`，并启用 `routeOnly: true` 的轻量嗅探及 `warning` 日志级别。
4. **小内存与弱网优化**：自动开启 **BBR + fq** 拥塞控制，容器限制内存 `384m` 与日志轮转（适配 765Mi～1Gi 小内存 VPS，配合 1～2G Swap 避免 OOM）。

---

## 1. 节点机前置准备（AlmaLinux 9 示例）

先确认已配置好 Swap（小内存机建议 1～2G）和正常 DNS（如 `1.1.1.1` / `8.8.8.8`），再安装 Docker 与 Compose v2（若已安装可跳过）：

```bash
dnf install -y dnf-plugins-core git openssl curl tar
dnf config-manager --add-repo https://download.docker.com/linux/centos/docker-ce.repo
dnf install -y docker-ce docker-ce-cli containerd.io docker-compose-plugin
systemctl enable --now docker
docker compose version
```

拉取部署文件到 `/opt/remnawave-node`（或统一 clone 到 `/opt/server-ops` 后复制本目录）：

```bash
install -d -m 700 /opt/remnawave-node
cd /opt/server-ops
git fetch origin
cp -a remnawave-node/. /opt/remnawave-node/
cd /opt/remnawave-node
```

## 2. 主机网络与防火墙加固

先用 `--dry-run` 预览确认探测到的 SSH 端口无误，再正式执行：

```bash
cd /opt/remnawave-node
bash harden.sh --panel-ip 107.173.58.219 --node-port 2222 --proxy-port 443 --dry-run
sudo bash harden.sh --panel-ip 107.173.58.219 --node-port 2222 --proxy-port 443
```

> **重要**：云厂商后台安全组也请同步收紧——只放行 `107.173.58.219/32` 访问 TCP `2222`，公网仅放行 TCP `443` 和你的 SSH 端口。

## 3. 在本机实测挑选 REALITY 伪装目标（SNI）

```bash
bash /opt/remnawave-node/check-sni.sh
```

也可传入你想测试的自定义域名（例如同机房/同地区的常见大站）：

```bash
bash /opt/remnawave-node/check-sni.sh www.nvidia.com www.amd.com www.sony.com
```

选一个判定为 **`推荐`**、延迟最低（理想 `< 20ms`）且不常见的域名，记作 `<SELECTED_SNI>`。

## 4. 在 Remnawave 面板配置 Profile 并创建节点

1. **生成 REALITY 密钥与 `shortId`**（任选面板自带生成按钮，或在节点机执行）：
   ```bash
   # 生成随机 16 位 hex shortId（8 字节）
   openssl rand -hex 8
   ```
   REALITY 的 `privateKey` / `publicKey` 直接在 Remnawave 面板 Xray Profile 界面生成，或用 `docker run --rm remnawave/node:3.4.6 xray x25519` 生成。
2. **配置 Xray Config Profile**：
   - 参考 [reality-profile.example.json](reality-profile.example.json)，将 `REPLACE_WITH_SELECTED_SNI`、`REPLACE_WITH_REALITY_PRIVATE_KEY`、`REPLACE_WITH_8_TO_16_HEX_SHORT_ID` 替换为实际值；
   - 在 Remnawave 面板对应的 **Inbound / Host** 中将 `flow` 设为 **`xtls-rprx-vision`**，指纹（fingerprint）建议选 `chrome` 或 `randomized`。
3. **在 Remnawave 面板新建节点**（Nodes → Management → Add Node）：
   - 填写本机公网 IPv4、端口 `2222`、绑定上面的 Config Profile；
   - 复制面板生成的 **`SECRET_KEY`**（Base64 字符串，包含节点证书与鉴权信息，切勿发到聊天或提交 Git）。

## 5. 写入本地 `.env` 并启动节点

先确认 443 和 2222 未被其他进程占用：

```bash
ss -lntp '( sport = :443 or sport = :2222 )'
```

在 `/opt/remnawave-node` 创建仅 root 可读的 `.env`：

```bash
cd /opt/remnawave-node
install -m 600 .env.example .env
# 编辑 .env，将 Remnawave 面板生成的 SECRET_KEY 填入 SECRET_KEY=...
# 同时核对 REMNANODE_IMAGE 版本与面板要求的节点版本一致
vi .env
```

启动并检查：

```bash
docker compose config --quiet
docker compose pull
docker compose up -d
bash status.sh
docker compose logs --tail=50
```

## 6. 验收清单

1. **面板连接状态**：在 Remnawave 面板查看新节点显示 `Online` / Xray 运行正常。
2. **端口隐身验证**：从**非面板 IP**（例如自己电脑）测试 `2222` 端口应超时/被拒，证明控制端口未暴露公网：
   ```powershell
   Test-NetConnection <新节点IP> -Port 2222
   ```
3. **REALITY 回落与实测**：在客户端导入该节点订阅（确认使用 `VLESS + xtls-rprx-vision + reality`），测试网页与视频连通及速度；若后续需要抗封锁备用链路，可再为节点增配一条自有域名 + CDN（XHTTP/WS）入站。
