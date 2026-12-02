"""主动直连同机 weibo-checkin 面板（http://weibo-checkin:8787）的只读实时查询客户端。

仅调用面板的只读接口（/api/accounts、/api/stats、/api/logs），绝不接触微博 Cookie。
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
import logging
import os
from typing import Any

from urllib.parse import urlparse

import aiohttp


logger = logging.getLogger("weibo_notify.panel")
SHANGHAI = timezone(timedelta(hours=8))


def _fmt_ts(ts: Any) -> str:
    if not ts:
        return ""
    if isinstance(ts, str):
        return ts
    try:
        return datetime.fromtimestamp(float(ts), tz=SHANGHAI).strftime("%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError, OSError):
        return ""


class WeiboPanelClient:
    def __init__(
        self,
        base_url: str | None = None,
        username: str | None = None,
        password: str | None = None,
        timeout_sec: float = 8.0,
    ) -> None:
        self.base_url = (base_url or os.environ.get("WEIBO_PANEL_API_URL", "http://weibo-checkin:8787")).strip().rstrip("/")
        self.username = (username if username is not None else os.environ.get("WEIBO_PANEL_USER", "")).strip()
        self.password = (password if password is not None else os.environ.get("WEIBO_PANEL_PASSWORD", "")).strip()
        self.timeout_sec = timeout_sec
        self._lock = asyncio.Lock()
        self._session: aiohttp.ClientSession | None = None
        self._authed = False

    def is_configured(self) -> bool:
        return bool(self.base_url and self.username and self.password)

    async def _ensure_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            jar = aiohttp.CookieJar(unsafe=True)
            timeout = aiohttp.ClientTimeout(total=self.timeout_sec)
            self._session = aiohttp.ClientSession(cookie_jar=jar, timeout=timeout)
            self._authed = False
        return self._session

    async def close(self) -> None:
        if self._session is not None and not self._session.closed:
            await self._session.close()
        self._session = None
        self._authed = False

    async def _login(self, session: aiohttp.ClientSession) -> None:
        url = f"{self.base_url}/api/auth/login"
        body_payload = {"username": self.username, "password": self.password}

        candidates: list[dict[str, str]] = [
            {
                "X-Requested-With": "WeiboPortal",
                "Origin": self.base_url,
                "Referer": f"{self.base_url}/login",
            }
        ]
        public_url = os.environ.get("WEIBO_PANEL_URL", "").strip().rstrip("/")
        if public_url:
            parsed = urlparse(public_url)
            if parsed.scheme and parsed.netloc:
                origin = f"{parsed.scheme}://{parsed.netloc}"
                candidates.append(
                    {
                        "X-Requested-With": "WeiboPortal",
                        "Host": parsed.netloc,
                        "Origin": origin,
                        "Referer": f"{origin}/login",
                        "X-Forwarded-Proto": parsed.scheme,
                        "X-Forwarded-Host": parsed.netloc,
                    }
                )

        last_err = ""
        for headers in candidates:
            async with session.post(url, json=body_payload, headers=headers) as resp:
                if resp.status == 200:
                    data = await resp.json()
                    if data.get("ok"):
                        self._authed = True
                        return
                    raise RuntimeError(f"登录微博面板被拒: {data.get('msg') or ''}")
                body = await resp.text()
                last_err = f"登录微博面板失败 HTTP {resp.status}: {body[:120]}"
                if resp.status != 403:
                    raise RuntimeError(last_err)
        raise RuntimeError(last_err)

    async def _get_json(self, path: str) -> dict[str, Any]:
        session = await self._ensure_session()
        if not self._authed:
            await self._login(session)
        url = f"{self.base_url}{path}"
        headers = {"X-Requested-With": "WeiboPortal"}
        async with session.get(url, headers=headers) as resp:
            if resp.status == 401:
                self._authed = False
                await self._login(session)
                async with session.get(url, headers=headers) as retry:
                    if retry.status != 200:
                        raise RuntimeError(f"请求 {path} 失败 HTTP {retry.status}")
                    return await retry.json()
            if resp.status != 200:
                raise RuntimeError(f"请求 {path} 失败 HTTP {resp.status}")
            return await resp.json()

    async def fetch_snapshot(self) -> dict[str, Any]:
        if not self.is_configured():
            return {"connected": False, "configured": False, "error": "未配置 WEIBO_PANEL_USER / WEIBO_PANEL_PASSWORD"}
        async with self._lock:
            try:
                acc_data, stats_data, logs_data = await asyncio.gather(
                    self._get_json("/api/accounts"),
                    self._get_json("/api/stats"),
                    self._get_json("/api/logs"),
                )
            except Exception as exc:
                logger.warning("主动查询 weibo-checkin 面板失败: %s", exc)
                return {"connected": False, "configured": True, "error": str(exc)}

        accounts: list[dict[str, Any]] = []
        for raw in acc_data.get("accounts") or []:
            if not isinstance(raw, dict):
                continue
            name = str(raw.get("nickname") or raw.get("remark") or raw.get("uid") or "").strip()
            if not name:
                continue
            last_res = raw.get("last_result") if isinstance(raw.get("last_result"), dict) else {}
            failed_list = last_res.get("failed") if isinstance(last_res.get("failed"), list) else []
            status_raw = str(raw.get("status") or "ok").strip().lower()
            login_status = "login_expired" if status_raw == "expired" else "login_ok"
            checkin_status = ""
            if raw.get("last_checkin") or raw.get("last_checkin_date"):
                checkin_status = "checkin_failed" if len(failed_list) > 0 else "checkin_success"
            accounts.append(
                {
                    "account": name,
                    "remark": str(raw.get("remark") or "").strip(),
                    "uid": str(raw.get("uid") or "").strip(),
                    "last_checkin_at": _fmt_ts(raw.get("last_checkin")),
                    "last_checkin_date": str(raw.get("last_checkin_date") or "").strip(),
                    "last_checkin_status": checkin_status,
                    "last_trigger": str(last_res.get("trigger") or "").strip(),
                    "last_total": int(last_res.get("total") or 0),
                    "last_done_before": int(last_res.get("done_before") or 0),
                    "last_success": int(last_res.get("success") or 0),
                    "last_failed_count": len(failed_list),
                    "last_failed_details": [str(x) for x in failed_list[:10]],
                    "last_login_at": _fmt_ts(raw.get("last_alive")),
                    "last_login_status": login_status,
                    "last_login_text": "登录已过期，请重新扫码" if login_status == "login_expired" else "登录状态正常",
                    "source": "live_panel",
                }
            )

        raw_logs = logs_data.get("logs") if isinstance(logs_data, dict) else []
        logs: list[dict[str, Any]] = []
        if isinstance(raw_logs, list):
            for item in raw_logs[:15]:
                if isinstance(item, dict):
                    logs.append(
                        {
                            "time": _fmt_ts(item.get("ts") or item.get("time")) or str(item.get("time") or ""),
                            "level": str(item.get("level") or item.get("type") or "info"),
                            "msg": str(item.get("msg") or item.get("message") or ""),
                        }
                    )

        return {
            "connected": True,
            "configured": True,
            "accounts": accounts,
            "stats": stats_data if isinstance(stats_data, dict) else {},
            "logs": logs,
        }
