"""主动直连同机 weibo-portal / weibo-checkin 面板（http://weibo-checkin:8787）的只读实时查询客户端。

兼容：
- 定制多用户版 weibo-portal（X-Requested-With: WeiboPortal、/api/accounts、/api/runs、/api/stats、/api/logs、/api/admin/*）
- 上游单用户版 weibo-chaohua-checkin（/api/accounts、/api/stats、/api/logs）
仅调用只读接口，绝不接触微博 Cookie。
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
        return ts.replace("T", " ")[:19]
    try:
        return datetime.fromtimestamp(float(ts), tz=SHANGHAI).strftime("%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError, OSError):
        return ""


def _pick_list(data: Any, *keys: str) -> list[dict[str, Any]]:
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if isinstance(data, dict):
        for k in keys:
            val = data.get(k)
            if isinstance(val, list):
                return [x for x in val if isinstance(x, dict)]
    return []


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
        self._cookie_header: str = ""

    def configure(self, *, username: str = "", password: str = "", base_url: str = "") -> None:
        changed = False
        if base_url and base_url.strip().rstrip("/") != self.base_url:
            self.base_url = base_url.strip().rstrip("/")
            changed = True
        if username.strip() and username.strip() != self.username:
            self.username = username.strip()
            changed = True
        if password and password != self.password:
            self.password = password
            changed = True
        if changed:
            self._cookie_header = ""

    def is_configured(self) -> bool:
        return bool(self.base_url and self.username and self.password)

    async def _ensure_session(self) -> aiohttp.ClientSession:
        if self._session is None or self._session.closed:
            timeout = aiohttp.ClientTimeout(total=self.timeout_sec)
            self._session = aiohttp.ClientSession(timeout=timeout)
            self._cookie_header = ""
        return self._session

    async def close(self) -> None:
        if self._session is not None and not self._session.closed:
            await self._session.close()
        self._session = None
        self._cookie_header = ""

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
                    # 直接从 Set-Cookie 提取所有 cookie，绕开 HTTP 内网传输 Secure cookie 被 CookieJar 丢弃的问题
                    cookie_pairs = [f"{k}={v.value}" for k, v in resp.cookies.items() if v.value]
                    if cookie_pairs:
                        self._cookie_header = "; ".join(cookie_pairs)
                        return
                    data = await resp.json(content_type=None)
                    if isinstance(data, dict) and (data.get("ok") or data.get("user")):
                        return
                    raise RuntimeError("登录成功但未返回会话 Cookie")
                body = await resp.text()
                last_err = f"登录微博面板失败 HTTP {resp.status}: {body[:120]}"
                if resp.status != 403:
                    raise RuntimeError(last_err)
        raise RuntimeError(last_err)

    async def _get_json(self, path: str, *, allow_error: bool = False) -> Any:
        session = await self._ensure_session()
        if not self._cookie_header:
            await self._login(session)
        url = f"{self.base_url}{path}"
        headers = {"X-Requested-With": "WeiboPortal"}
        if self._cookie_header:
            headers["Cookie"] = self._cookie_header
        async with session.get(url, headers=headers) as resp:
            if resp.status == 401:
                self._cookie_header = ""
                await self._login(session)
                headers["Cookie"] = self._cookie_header
                async with session.get(url, headers=headers) as retry:
                    if retry.status != 200:
                        if allow_error:
                            return None
                        raise RuntimeError(f"请求 {path} 失败 HTTP {retry.status}")
                    return await retry.json(content_type=None)
            if resp.status != 200:
                if allow_error:
                    return None
                raise RuntimeError(f"请求 {path} 失败 HTTP {resp.status}")
            return await resp.json(content_type=None)

    def _normalize_account(self, raw: dict[str, Any], runs_by_acc: dict[str, dict[str, Any]]) -> dict[str, Any] | None:
        name = str(
            raw.get("nickname")
            or raw.get("screen_name")
            or raw.get("name")
            or raw.get("remark")
            or raw.get("uid")
            or ""
        ).strip()
        if not name:
            return None

        acc_id = str(raw.get("id") or raw.get("account_id") or "")
        uid = str(raw.get("uid") or "").strip()
        latest_run = runs_by_acc.get(acc_id) or runs_by_acc.get(uid) or runs_by_acc.get(name.casefold()) or {}
        last_res = raw.get("last_result") if isinstance(raw.get("last_result"), dict) else {}

        failed_raw = last_res.get("failed") or latest_run.get("failed_details") or latest_run.get("failed") or []
        failed_list = [str(x) for x in failed_raw[:10]] if isinstance(failed_raw, list) else []

        total = int(
            last_res.get("total")
            or latest_run.get("total_topics")
            or latest_run.get("total")
            or raw.get("topic_count")
            or 0
        )
        done_before = int(last_res.get("done_before") or latest_run.get("already_signed") or latest_run.get("done_before") or 0)
        success = int(last_res.get("success") or latest_run.get("signed_count") or latest_run.get("success_count") or latest_run.get("success") or 0)
        failed_count = int(
            len(failed_list)
            or latest_run.get("failed_count")
            or (failed_raw if isinstance(failed_raw, int) else 0)
        )

        status_raw = str(raw.get("status") or raw.get("login_status") or "ok").strip().lower()
        login_status = "login_expired" if status_raw in {"expired", "invalid", "error", "failed"} else "login_ok"

        last_checkin_at = _fmt_ts(
            raw.get("last_checkin")
            or raw.get("last_checkin_at")
            or latest_run.get("finished_at")
            or latest_run.get("started_at")
            or latest_run.get("created_at")
        )
        last_checkin_date = str(raw.get("last_checkin_date") or "").strip()
        if not last_checkin_date and last_checkin_at:
            last_checkin_date = last_checkin_at[:10]

        run_status = str(latest_run.get("status") or "").strip().lower()
        checkin_status = ""
        if last_checkin_at or last_checkin_date:
            if failed_count > 0 or run_status in {"failed", "error", "partial"}:
                checkin_status = "checkin_failed"
            else:
                checkin_status = "checkin_success"

        return {
            "account": name,
            "remark": str(raw.get("remark") or "").strip(),
            "uid": uid,
            "last_checkin_at": last_checkin_at,
            "last_checkin_date": last_checkin_date,
            "last_checkin_status": checkin_status,
            "last_trigger": str(last_res.get("trigger") or latest_run.get("trigger") or "").strip(),
            "last_total": total,
            "last_done_before": done_before,
            "last_success": success,
            "last_failed_count": failed_count,
            "last_failed_details": failed_list,
            "last_login_at": _fmt_ts(raw.get("last_alive") or raw.get("last_checked_at") or raw.get("updated_at")),
            "last_login_status": login_status,
            "last_login_text": "登录已过期，请重新扫码" if login_status == "login_expired" else "登录状态正常",
            "source": "live_panel",
        }

    def _normalize_run(self, r: dict[str, Any], acc_name_by_id: dict[str, str]) -> dict[str, Any] | None:
        raw_id = r.get("id") if r.get("id") is not None else r.get("run_id")
        acc_id = str(r.get("account_id") or "")
        uid = str(r.get("uid") or "")
        account = str(
            r.get("account_nickname")
            or r.get("account_name")
            or r.get("nickname")
            or r.get("account")
            or acc_name_by_id.get(acc_id)
            or acc_name_by_id.get(uid)
            or uid
            or ""
        ).strip()
        status = str(r.get("status") or "").strip().lower()
        finished_at = _fmt_ts(r.get("finished_at") or r.get("completed_at") or r.get("ended_at"))
        started_at = _fmt_ts(r.get("started_at") or r.get("created_at"))
        run_id = str(raw_id).strip() if raw_id is not None and str(raw_id).strip() else ""
        if not run_id:
            if not account or not (finished_at or started_at):
                return None
            run_id = f"ts:{account}:{finished_at or started_at}"

        failed_raw = r.get("failed_details") or r.get("failed") or []
        failed_details = [str(x) for x in failed_raw[:10]] if isinstance(failed_raw, list) else []
        total = int(r.get("total_topics") or r.get("total") or 0)
        done_before = int(r.get("already_signed") or r.get("done_before") or 0)
        success = int(r.get("signed_count") or r.get("success_count") or r.get("success") or 0)
        failed_count = int(
            r.get("failed_count")
            or len(failed_details)
            or (failed_raw if isinstance(failed_raw, int) else 0)
        )
        if total == 0 and (done_before + success + failed_count) > 0:
            total = done_before + success + failed_count

        in_progress = status in {"pending", "queued", "running", "in_progress"} or (
            not status and not finished_at
        )
        is_failed = failed_count > 0 or status in {"failed", "error", "partial", "expired"}
        error_msg = str(r.get("error") or r.get("message") or r.get("summary") or "").strip()
        if is_failed and not failed_details and error_msg:
            failed_details = [error_msg]

        return {
            "run_id": run_id,
            "raw_id": str(raw_id).strip() if raw_id is not None else "",
            "account": account,
            "status": status,
            "in_progress": in_progress,
            "is_failed": is_failed,
            "trigger": str(r.get("trigger") or r.get("trigger_type") or "").strip(),
            "total": total,
            "done_before": done_before,
            "success": success,
            "failed_count": failed_count,
            "failed_details": failed_details,
            "finished_at": finished_at or started_at,
        }

    async def fetch_run_failed_details(self, raw_run_id: str) -> list[str]:
        if not raw_run_id:
            return []
        async with self._lock:
            data = await self._get_json(f"/api/runs/{raw_run_id}/topics", allow_error=True)
        topics = _pick_list(data, "topics", "items", "records")
        details: list[str] = []
        for t in topics:
            st = str(t.get("status") or "").strip().lower()
            if st in {"failed", "error"} or t.get("ok") is False:
                name = str(t.get("topic_name") or t.get("name") or t.get("title") or "未命名超话").strip()
                msg = str(t.get("message") or t.get("error") or t.get("detail") or "签到失败").strip()
                details.append(f"{name}：{msg}")
        return details[:10]

    async def fetch_snapshot(self) -> dict[str, Any]:
        if not self.is_configured():
            return {"connected": False, "configured": False, "error": "请在「Webhook 与 AI 权限」填写 wb.thpvip.com 登录账号密码"}
        async with self._lock:
            try:
                # 先确保登录一次，再并发拉取各只读接口
                await self._get_json("/api/accounts")
                acc_data, stats_data, runs_data, logs_data, admin_maibot, admin_runs, admin_stats = await asyncio.gather(
                    self._get_json("/api/accounts"),
                    self._get_json("/api/stats", allow_error=True),
                    self._get_json("/api/runs", allow_error=True),
                    self._get_json("/api/logs", allow_error=True),
                    self._get_json("/api/admin/maibot", allow_error=True),
                    self._get_json("/api/admin/runs?page=1&page_size=30", allow_error=True),
                    self._get_json("/api/admin/stats", allow_error=True),
                )
            except Exception as exc:
                logger.warning("主动查询 weibo-portal 面板失败: %s", exc)
                return {"connected": False, "configured": True, "error": str(exc)}

        # 合并运行记录（优先管理员全量 runs，回退个人 runs）
        runs_list = _pick_list(admin_runs, "items", "records", "runs") or _pick_list(runs_data, "items", "records", "runs")
        runs_by_acc: dict[str, dict[str, Any]] = {}
        for r in runs_list:
            for k in (
                str(r.get("account_id") or ""),
                str(r.get("uid") or ""),
                str(r.get("account_nickname") or r.get("nickname") or r.get("account") or "").strip().casefold(),
            ):
                if k and k not in runs_by_acc:
                    runs_by_acc[k] = r

        # 合并账号列表（管理员视角 /api/admin/maibot 的全量账号 + 当前用户 /api/accounts）
        raw_accounts = _pick_list(admin_maibot, "accounts") + _pick_list(acc_data, "accounts")
        acc_name_by_id: dict[str, str] = {}
        for raw in raw_accounts:
            nm = str(
                raw.get("nickname") or raw.get("screen_name") or raw.get("name") or raw.get("remark") or raw.get("uid") or ""
            ).strip()
            if nm:
                if raw.get("id") is not None:
                    acc_name_by_id[str(raw["id"])] = nm
                if raw.get("uid"):
                    acc_name_by_id[str(raw["uid"])] = nm

        seen_names: set[str] = set()
        accounts: list[dict[str, Any]] = []
        for raw in raw_accounts:
            norm = self._normalize_account(raw, runs_by_acc)
            if norm and norm["account"] not in seen_names:
                seen_names.add(norm["account"])
                accounts.append(norm)

        normalized_runs: list[dict[str, Any]] = []
        seen_rids: set[str] = set()
        for r in runs_list:
            nr = self._normalize_run(r, acc_name_by_id)
            if nr and nr["run_id"] not in seen_rids:
                seen_rids.add(nr["run_id"])
                normalized_runs.append(nr)

        # 合并统计信息
        stats_src = admin_stats if isinstance(admin_stats, dict) and admin_stats else (stats_data if isinstance(stats_data, dict) else {})
        stats = {
            "accounts": stats_src.get("accounts") or stats_src.get("total_accounts") or len(accounts),
            "checked_today": stats_src.get("checked_today") or sum(1 for a in accounts if a.get("last_checkin_date") == datetime.now(SHANGHAI).date().isoformat()),
            "today_success": stats_src.get("today_success") or stats_src.get("signed_topics") or sum(a["last_success"] + a["last_done_before"] for a in accounts if a.get("last_checkin_date") == datetime.now(SHANGHAI).date().isoformat()),
            "today_failed": stats_src.get("today_failed") or stats_src.get("failed_topics") or sum(a["last_failed_count"] for a in accounts if a.get("last_checkin_date") == datetime.now(SHANGHAI).date().isoformat()),
            "expired": stats_src.get("expired") or sum(1 for a in accounts if a.get("last_login_status") == "login_expired"),
            "next_check": stats_src.get("next_check") or "",
        }

        raw_logs = _pick_list(logs_data, "logs", "items", "records")
        logs: list[dict[str, Any]] = []
        for item in raw_logs[:15]:
            logs.append(
                {
                    "time": _fmt_ts(item.get("ts") or item.get("created_at") or item.get("time")) or str(item.get("time") or ""),
                    "level": str(item.get("level") or item.get("status") or item.get("category") or "info"),
                    "msg": str(item.get("msg") or item.get("message") or item.get("detail") or ""),
                }
            )
        if not logs and runs_list:
            for r in runs_list[:8]:
                who = str(r.get("account_nickname") or r.get("nickname") or r.get("account") or r.get("uid") or "账号")
                st = str(r.get("status") or "")
                logs.append(
                    {
                        "time": _fmt_ts(r.get("finished_at") or r.get("started_at") or r.get("created_at")),
                        "level": st or "checkin",
                        "msg": f"{who} 签到({st})：成功 {r.get('signed_count', r.get('success', 0))}，已签 {r.get('already_signed', r.get('done_before', 0))}，失败 {r.get('failed_count', 0)}",
                    }
                )

        return {
            "connected": True,
            "configured": True,
            "accounts": accounts,
            "runs": normalized_runs,
            "stats": stats,
            "logs": logs,
        }
