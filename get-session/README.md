# ChatGPT Session 一键导出工具（`get-session`）生产部署手册

- **公网域名**：`https://session.thpvip.com`
- **本机监听**：`127.0.0.1:3021`（仅回环暴露只读 `nginx:1.27-alpine` 容器，公网 80/443 由主机 nginx 统一做 TLS 终结）
- **静态文件**：随本目录 `site/`（`index.html`、`style.css`、`app.js`）托管，纯前端本地运行，零后端、零数据上传

---

## 一、服务器一键部署

1. 在域名控制台为 **`session.thpvip.com`** 添加指向服务器公网 IP 的 `A` 记录。
2. 服务器执行：

```bash
cd /opt/server-ops && git pull
cd /opt/server-ops/get-session

sudo bash init.sh https://session.thpvip.com
sudo bash install.sh
sudo bash setup-nginx.sh
sudo bash status.sh
```

---

## 二、后续更新静态页面

将新版 `index.html`、`style.css`、`app.js` 提交到 `server-ops/get-session/site/` 并推送后，在服务器执行：

```bash
cd /opt/server-ops && git pull
cd /opt/server-ops/get-session
sudo bash update.sh
sudo bash status.sh
```
