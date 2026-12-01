# DeepSeek Harness + qfish（QQ 群聊独立实例）

独立隔离的 [DeepSeek Harness](https://github.com/deepseek-ai/deepseek-harness) + [qfish](https://github.com/hyun20202023-ui/dsh-qfish) 部署：复用服务器上已运行的 `maibot-qq` 中的 **SnowLuma（OneBot v11 `13001`）**，通过**分群白名单**在测试群/朋友群试玩 DSH 拟人群友，不影响现有的糯糯（MaiBot）和干活用的 `/opt/dsh`。

```text
                      ┌──► maibot（糯糯）  ──► 原有群 + 私聊
QQ 小号 ──► SnowLuma ─┤  (ws://snowluma:13001，容器内网 maibot-qq_default)
                      └──► dsh-qq（qfish） ──► 只放行测试群 / 新朋友群（关闭私聊）
```

## 隔离与安全边界

- **与 `/opt/dsh` 隔离**：独立数据目录 `/opt/dsh-qq/home` 与空工作区 `/opt/dsh-qq/workspace`，不挂载宿主机任何项目目录。
- **与 `maibot-qq` 隔离**：仅加入 `maibot-qq_default` 网络连接 `ws://snowluma:13001`，不挂载 `/opt/maibot-qq`；默认 `respondToPrivate: false` + 群白名单，确保和糯糯不抢话。
- **仅监听 `127.0.0.1`**：DSH 管理页（`3082`）和 qfish 控制台（`3083`）默认只绑定本机回环地址，通过 SSH 隧道访问（需要域名时再用仓库公共 `nginx/add-site.sh` 挂反代）。
- **费用控制**：建议在中转站单独开一个带每日额度上限的 API Key 填给本实例。

## 部署步骤

都用 `root` 在服务器上执行（先确保 `maibot-qq` 的 `snowluma` 容器正在运行）：

```bash
cd /opt/server-ops/dsh-qq
./install.sh          # 构建镜像（含 ffmpeg）、启动容器并自动安装 qfish
./setup-config.sh     # 生成配置模板并检查权限
```

按 `./setup-config.sh` 的提示编辑两个文件：

| 文件（服务器上） | 填什么 |
|---|---|
| `/opt/dsh-qq/home/profiles/web/cordis.patch.yml` | 中转地址、模型 ID（`llm-pi-ai` 和 `agent-default-model` 两处都要改）、测试群号 `groupIds`；若 SnowLuma 设了 token 则把 `accessTokenRef` 改为 `ONEBOT_ACCESS_TOKEN` |
| `/opt/dsh-qq/home/.credentials.yaml` | 独立限额的 `RELAY_API_KEY`（以及可选的 `ONEBOT_ACCESS_TOKEN`） |

> **如何确认 SnowLuma 有没有设 OneBot token？**
> 查看现有适配器配置里的 `token` 字段（如果非空就需要填进 `ONEBOT_ACCESS_TOKEN`）：
> `grep -i token /opt/maibot-qq/runtime/plugins/snowluma-adapter/config.toml`

填完后校验、重启并获取控制台地址：

```bash
./setup-config.sh               # 确认全部 ✅ 通过
docker compose restart dsh-qq   # 让配置生效
./console-url.sh                # 打印 SSH 隧道命令、qfish 控制台地址和 DSH 登录地址
```

## 分群白名单注意事项（避免和糯糯打架）

1. 先拉一个**测试群**，把小号拉进去。
2. 确认这个测试群的群号**只在 `/opt/dsh-qq/home/profiles/web/cordis.patch.yml` 的 `groupIds` 里**，**不要**放进糯糯（`maimai.thpvip.xyz`）的群聊放行名单里。
3. 模板里默认已设为：
   - `respondToPrivate: false`（私聊继续归糯糯）
   - `userAccessMode: blocklist` + `userIds: []`（白名单群里的所有朋友都能正常对话）
   - `groupAccessMode: allowlist`（只响应 `groupIds` 里的群）

## 打开 qfish 控制台调人设与行为

按 `./console-url.sh` 打印的命令在本地 Windows PowerShell 建好 SSH 隧道后，打开浏览器访问 `http://127.0.0.1:3083/?t=<令牌>`：

- **确认连通**：在控制台状态 /「运行日志」里看 OneBot 是否已连接上 `ws://snowluma:13001`。
- **调人设**：在「人设 / 肥鱼底色」里直接改 markdown 人设，保存即生效。
- **调接话频率与成本**：在「配置 → 参数」里调接话概率、回复条数上限、会话轮换轮次（建议群聊调到 `15~20` 轮以控制 Token 开销）和 B 站视频时长上限。

> 如果后续想给控制台配 HTTPS 域名，可直接复用仓库的公共 nginx 工具：
> `bash /opt/server-ops/nginx/add-site.sh --domain qfish.thpvip.xyz --upstream http://127.0.0.1:3083 --email 你的邮箱`

## 排查与回退

| 现象 | 处理 |
|---|---|
| 启动报找不到网络 `maibot-qq_default` | 确认 `maibot-qq` 已启动；运行 `docker network ls` 核对实际网络名后改 `.env` 的 `SNOWLUMA_NETWORK` |
| 日志报 OneBot 鉴权失败（401/403） | SnowLuma 13001 配置了 token：把 `cordis.patch.yml` 的 `accessTokenRef` 设为 `ONEBOT_ACCESS_TOKEN`，并在 `.credentials.yaml` 的 `refs` 下填入相同值后重启 |
| SnowLuma 13001 只允许单客户端连接导致断连 | 打开 SnowLuma WebUI（`15099`）新增第二个 OneBot v11 WebSocket 服务端（例如端口 `13002`，消息格式 `array`），把 `cordis.patch.yml` 的 `url` 改为 `ws://snowluma:13002` 后重启 |
| 群里 `@` 它不回、日志显示 `blocked` | ① 检查 `agent-default-model` 是否和 `llm-pi-ai` 里的模型 ID 一致；② 若 DSH 把会话标为归档，停容器后清理 `/opt/dsh-qq/home/storages/workspace.json` 里 `archivedSessionIds` 中 `onebot:` 开头的条目再启动 |
| 升级到 DSH 0.2.2+ 后不回消息 | 确认 `agent-default-model` 下**没有**写 `reasoningEffort` |
| 不玩了想彻底卸载 | `docker compose down`，按需删 `/opt/dsh-qq`；对现有 `maibot-qq` 和 `/opt/dsh` 零影响 |
