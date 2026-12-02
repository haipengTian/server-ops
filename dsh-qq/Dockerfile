# DeepSeek Harness + qfish + dsh-weibo-query（QQ 群聊独立隔离实例）
# Node 要求 >=24.9.0；用 Debian bookworm-slim 避免原生模块缺 glibc
FROM node:24-bookworm-slim

ARG DSH_VERSION
# `dsh plugin` 使用 PATH 上的 pnpm 安装插件
ARG PNPM_VERSION=11.7.0

# ffmpeg 供 qfish 抽取 B 站视频画面帧；bubblewrap 为命令沙箱；socat 转发容器回环端口
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
       ca-certificates git curl bash python3 ripgrep procps less bubblewrap socat ffmpeg \
    && rm -rf /var/lib/apt/lists/*

RUN test -n "$DSH_VERSION" \
    && npm install -g "@deepseek-ai/dsh@${DSH_VERSION}" "pnpm@${PNPM_VERSION}" \
    && npm cache clean --force

COPY entrypoint.sh /usr/local/bin/dsh-qq-entrypoint
COPY plugins/dsh-weibo-query /opt/dsh-weibo-query
RUN chmod 755 /usr/local/bin/dsh-qq-entrypoint \
    && chown -R 1000:1000 /opt/dsh-weibo-query

# 以非 root 的 node 用户（uid 1000）运行
ENV DSH_HOME=/data/home
USER node
WORKDIR /workspace

ENTRYPOINT ["/usr/local/bin/dsh-qq-entrypoint"]
