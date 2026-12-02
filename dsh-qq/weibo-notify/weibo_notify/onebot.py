"""通过 SnowLuma（OneBot v11 WebSocket）向指定 QQ 群或私聊发送文本消息。"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import re
import uuid
from typing import Any

import aiohttp

from .routing import Target


def resolve_onebot_token() -> str:
    """优先读环境变量 ONEBOT_ACCESS_TOKEN，否则尝试从只读挂载的 dsh 凭据文件读取。"""
    env_token = os.environ.get("ONEBOT_ACCESS_TOKEN", "").strip()
    if env_token:
        return env_token
    cred_path = Path(os.environ.get("DSH_CREDENTIALS_PATH", "/dsh-home/.credentials.yaml"))
    if cred_path.is_file():
        try:
            text = cred_path.read_text(encoding="utf-8")
            match = re.search(r"^[ \t]+ONEBOT_ACCESS_TOKEN:[ \t]*['\"]?([^'\"#\r\n]+)", text, re.MULTILINE)
            if match:
                return match.group(1).strip()
        except OSError:
            pass
    return ""


class OneBotSender:
    def __init__(self, ws_url: str | None = None, timeout_sec: float = 15.0) -> None:
        self.ws_url = (ws_url or os.environ.get("ONEBOT_WS_URL", "ws://snowluma:13001")).strip()
        self.timeout_sec = timeout_sec

    async def send_text(self, target: Target, text: str) -> dict[str, Any]:
        action = "send_group_msg" if target.target_type == "group" else "send_private_msg"
        id_key = "group_id" if target.target_type == "group" else "user_id"
        echo = f"wb-{uuid.uuid4().hex[:12]}"
        payload = {
            "action": action,
            "params": {
                id_key: int(target.target_id),
                "message": [{"type": "text", "data": {"text": text}}],
            },
            "echo": echo,
        }

        headers: dict[str, str] = {}
        token = resolve_onebot_token()
        if token:
            headers["Authorization"] = f"Bearer {token}"

        timeout = aiohttp.ClientTimeout(total=self.timeout_sec)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            async with session.ws_connect(self.ws_url, headers=headers, heartbeat=20) as ws:
                await ws.send_json(payload)
                deadline = asyncio.get_running_loop().time() + self.timeout_sec
                while True:
                    remaining = deadline - asyncio.get_running_loop().time()
                    if remaining <= 0:
                        raise TimeoutError("等待 OneBot 发送回执超时")
                    msg = await ws.receive(timeout=remaining)
                    if msg.type == aiohttp.WSMsgType.TEXT:
                        try:
                            data = json.loads(msg.data)
                        except json.JSONDecodeError:
                            continue
                        if str(data.get("echo") or "") != echo:
                            continue
                        status = str(data.get("status") or "").lower()
                        retcode = data.get("retcode")
                        if status == "ok" or retcode == 0:
                            return {
                                "ok": True,
                                "message_id": (data.get("data") or {}).get("message_id"),
                            }
                        raise RuntimeError(
                            f"OneBot 返回失败: status={status} retcode={retcode} msg={data.get('wording') or data.get('message') or ''}"
                        )
                    if msg.type in {aiohttp.WSMsgType.CLOSED, aiohttp.WSMsgType.CLOSE, aiohttp.WSMsgType.ERROR}:
                        raise RuntimeError(f"OneBot WebSocket 连接异常中断: {msg.type}")
