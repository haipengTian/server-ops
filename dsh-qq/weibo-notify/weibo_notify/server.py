"""双端口异步服务：
- 18788（仅容器内网）：接收 weibo-checkin 的企微 Webhook + 给 dsh-qq 提供 AI 只读查询接口
- 18789（宿主机 127.0.0.1 映射，经 nginx 反代）：密码保护的网页配置与记录面板
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
import hashlib
import hmac
import logging
import os
from pathlib import Path
import time
from typing import Any

from aiohttp import web

from .formatter import format_events
from .onebot import OneBotSender
from .panel_client import WeiboPanelClient
from .parser import ParsedEvent, parse_webhook_payload
from .routing import RULE_EVENT_LABELS, TARGET_TYPE_LABELS, resolve_deliveries
from .store import WeiboNotifyStore


logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s [%(name)s] %(message)s")
logger = logging.getLogger("weibo_notify")

WEBUI_HTML = (Path(__file__).parent / "webui.html").read_text(encoding="utf-8")
SESSION_COOKIE = "wb_notify_session"
SESSION_TTL_SEC = 7 * 86400


def _admin_password() -> str:
    return os.environ.get("WEIBO_NOTIFY_ADMIN_PASSWORD", "").strip()


def _sign_session(ts: int, secret: str) -> str:
    mac = hmac.new(secret.encode("utf-8"), f"wb-admin:{ts}".encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{ts}.{mac}"


def _verify_session(cookie_val: str, secret: str) -> bool:
    if not cookie_val or not secret or "." not in cookie_val:
        return False
    ts_str, sig = cookie_val.split(".", 1)
    if not ts_str.isdigit():
        return False
    ts = int(ts_str)
    if abs(time.time() - ts) > SESSION_TTL_SEC:
        return False
    expected = _sign_session(ts, secret).split(".", 1)[1]
    return hmac.compare_digest(sig, expected)


class WeiboNotifyApp:
    def __init__(
        self,
        store: WeiboNotifyStore,
        sender: OneBotSender,
        panel_client: WeiboPanelClient | None = None,
    ) -> None:
        self.store = store
        self.sender = sender
        self.panel_client = panel_client or WeiboPanelClient()

    async def _deliver_events(self, events: list[ParsedEvent]) -> tuple[list[ParsedEvent], list[dict[str, Any]]]:
        enriched = self.store.enrich_and_record_events(events)
        rules = self.store.get_rule_objects()
        settings = self.store.get_settings()
        deliveries_map = resolve_deliveries(enriched, rules)

        delivery_results: list[dict[str, Any]] = []
        for target, target_events in deliveries_map.items():
            text = format_events(
                target_events,
                style=settings.get("style", "card"),
                panel_url=settings.get("panel_url", "https://wb.thpvip.com"),
            )
            if not text:
                continue
            try:
                res = await self.sender.send_text(target, text)
                delivery_results.append(
                    {
                        "target": target.display(),
                        "target_type": target.target_type,
                        "target_id": target.target_id,
                        "ok": True,
                        "message_id": res.get("message_id"),
                    }
                )
            except Exception as exc:
                logger.warning("推送到 %s 失败: %s", target.display(), exc)
                delivery_results.append(
                    {
                        "target": target.display(),
                        "target_type": target.target_type,
                        "target_id": target.target_id,
                        "ok": False,
                        "error": str(exc),
                    }
                )

        self.store.append_history(enriched, delivery_results)
        return enriched, delivery_results

    # ===== 内部端口 18788：Webhook + AI 查询 =====

    async def handle_health(self, _request: web.Request) -> web.Response:
        return web.json_response({"ok": True, "service": "weibo-notify"})

    async def handle_wecom_webhook(self, request: web.Request) -> web.Response:
        expected_secret = self.store.get_settings().get("webhook_secret", "")
        token = (request.query.get("token") or request.headers.get("X-Webhook-Token") or "").strip()
        if not expected_secret or not token or not hmac.compare_digest(token, expected_secret):
            return web.json_response({"errcode": 401, "errmsg": "invalid webhook token"}, status=401)
        try:
            payload = await request.json()
        except Exception:
            return web.json_response({"errcode": 400, "errmsg": "invalid json"}, status=400)
        if not isinstance(payload, dict):
            return web.json_response({"errcode": 400, "errmsg": "payload must be json object"}, status=400)

        try:
            parsed = parse_webhook_payload(payload)
        except ValueError as exc:
            return web.json_response({"errcode": 400, "errmsg": str(exc)}, status=400)

        enriched, deliveries = await self._deliver_events(parsed)
        failed = [d for d in deliveries if not d.get("ok")]
        logger.info(
            "收到微博 Webhook: %d 条事件, 推送 %d 个目标 (失败 %d)",
            len(enriched),
            len(deliveries),
            len(failed),
        )
        return web.json_response(
            {
                "errcode": 0,
                "errmsg": "ok",
                "events": len(enriched),
                "delivered": len(deliveries) - len(failed),
                "failed": len(failed),
            }
        )

    def _sync_panel_client(self) -> None:
        s = self.store.get_settings()
        self.panel_client.configure(
            username=str(s.get("panel_user") or ""),
            password=str(s.get("panel_password") or ""),
        )

    async def poll_once(self) -> int:
        """轮询一次 weibo-portal，发现新完成的签到或新失效登录立即按路由推送到 QQ。"""
        self._sync_panel_client()
        if not self.panel_client.is_configured():
            return 0
        live_panel = await self.panel_client.fetch_snapshot()
        if not live_panel.get("connected"):
            return 0
        new_events, raw_ids = self.store.detect_new_panel_events(live_panel)
        if not new_events:
            return 0
        hydrated: list[ParsedEvent] = []
        for ev, raw_id in zip(new_events, raw_ids):
            if raw_id:
                try:
                    details = await self.panel_client.fetch_run_failed_details(raw_id)
                    if details:
                        ev = replace(ev, failed_details=tuple(details))
                except Exception:
                    pass
            hydrated.append(ev)
        enriched, deliveries = await self._deliver_events(hydrated)
        failed = [d for d in deliveries if not d.get("ok")]
        logger.info(
            "轮询检测到 %d 条新微博事件，推送 %d 个目标 (失败 %d)",
            len(enriched),
            len(deliveries),
            len(failed),
        )
        return len(enriched)

    async def run_poll_loop(self, interval_sec: int = 60) -> None:
        await asyncio.sleep(5)
        while True:
            try:
                await self.poll_once()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.warning("后台轮询 weibo-portal 异常: %s", exc)
            await asyncio.sleep(max(15, interval_sec))

    async def handle_ai_query(self, request: web.Request) -> web.Response:
        group_id = request.query.get("caller_group_id", "").strip()
        user_id = request.query.get("caller_user_id", "").strip()
        if not self.store.is_ai_caller_allowed(group_id=group_id, user_id=user_id):
            return web.json_response(
                {
                    "ok": False,
                    "denied": True,
                    "summary": "当前群或账号没有开启微博签到查询权限（可在微博推送管理面板的「基本设置」里调整）。",
                },
                status=403,
            )
        action = request.query.get("action", "overview").strip() or "overview"
        account = request.query.get("account", "").strip()
        try:
            limit = int(request.query.get("limit", "10"))
        except ValueError:
            limit = 10
        self._sync_panel_client()
        live_panel = await self.panel_client.fetch_snapshot()
        data = self.store.query_for_ai(action=action, account=account, limit=limit, live_panel=live_panel)
        return web.json_response(data)

    # ===== 管理端口 18789：网页配置界面 =====

    def _is_authed(self, request: web.Request) -> bool:
        pwd = _admin_password()
        if not pwd:
            return False
        return _verify_session(request.cookies.get(SESSION_COOKIE, ""), pwd)

    def _require_auth(self, request: web.Request) -> None:
        if not self._is_authed(request):
            raise web.HTTPUnauthorized(
                text='{"ok":false,"error":"请先登录"}',
                content_type="application/json",
            )

    async def handle_ui_index(self, _request: web.Request) -> web.Response:
        return web.Response(text=WEBUI_HTML, content_type="text/html", charset="utf-8")

    async def handle_auth_status(self, request: web.Request) -> web.Response:
        return web.json_response(
            {
                "ok": True,
                "authenticated": self._is_authed(request),
                "password_configured": bool(_admin_password()),
            }
        )

    async def handle_login(self, request: web.Request) -> web.Response:
        pwd = _admin_password()
        if not pwd:
            return web.json_response({"ok": False, "error": "服务端未配置 WEIBO_NOTIFY_ADMIN_PASSWORD"}, status=500)
        try:
            body = await request.json()
        except Exception:
            return web.json_response({"ok": False, "error": "请求格式错误"}, status=400)
        submitted = str((body or {}).get("password") or "")
        if not hmac.compare_digest(submitted, pwd):
            return web.json_response({"ok": False, "error": "密码错误"}, status=401)
        resp = web.json_response({"ok": True})
        is_https = request.headers.get("X-Forwarded-Proto", "").lower() == "https"
        resp.set_cookie(
            SESSION_COOKIE,
            _sign_session(int(time.time()), pwd),
            max_age=SESSION_TTL_SEC,
            httponly=True,
            samesite="Lax",
            secure=is_https,
            path="/",
        )
        return resp

    async def handle_logout(self, _request: web.Request) -> web.Response:
        resp = web.json_response({"ok": True})
        resp.del_cookie(SESSION_COOKIE, path="/")
        return resp

    def _public_settings(self, s: dict[str, Any]) -> dict[str, Any]:
        out = dict(s)
        out["panel_password_set"] = bool(out.get("panel_password"))
        out.pop("panel_password", None)
        return out

    async def handle_state(self, request: web.Request) -> web.Response:
        self._require_auth(request)
        settings = self.store.get_settings()
        self._sync_panel_client()
        live_panel = await self.panel_client.fetch_snapshot()
        return web.json_response(
            {
                "ok": True,
                "settings": self._public_settings(settings),
                "webhook_url": f"http://weibo-notify:18788/webhook/wecom?token={settings['webhook_secret']}",
                "rules": self.store.list_rules(),
                "accounts": self.store.list_accounts_snapshot(live_panel=live_panel),
                "live_panel": {
                    "connected": bool(live_panel.get("connected")),
                    "configured": bool(live_panel.get("configured")),
                    "error": live_panel.get("error", ""),
                },
                "history": self.store.list_history(limit=50),
                "meta": {
                    "event_labels": RULE_EVENT_LABELS,
                    "target_labels": TARGET_TYPE_LABELS,
                },
            }
        )

    async def handle_save_settings(self, request: web.Request) -> web.Response:
        self._require_auth(request)
        try:
            body = await request.json()
            updated = self.store.update_settings(body if isinstance(body, dict) else {})
        except ValueError as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)
        self._sync_panel_client()
        live_panel = await self.panel_client.fetch_snapshot()
        return web.json_response(
            {
                "ok": True,
                "settings": self._public_settings(updated),
                "live_panel": {
                    "connected": bool(live_panel.get("connected")),
                    "configured": bool(live_panel.get("configured")),
                    "error": live_panel.get("error", ""),
                    "account_count": len(live_panel.get("accounts") or []),
                },
                "webhook_url": f"http://weibo-notify:18788/webhook/wecom?token={updated['webhook_secret']}",
            }
        )

    async def handle_rotate_secret(self, request: web.Request) -> web.Response:
        self._require_auth(request)
        secret = self.store.rotate_webhook_secret()
        return web.json_response(
            {
                "ok": True,
                "webhook_secret": secret,
                "webhook_url": f"http://weibo-notify:18788/webhook/wecom?token={secret}",
            }
        )

    async def handle_upsert_rule(self, request: web.Request) -> web.Response:
        self._require_auth(request)
        try:
            body = await request.json()
            rule = self.store.upsert_rule(body if isinstance(body, dict) else {})
        except ValueError as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)
        return web.json_response({"ok": True, "rule": rule})

    async def handle_delete_rule(self, request: web.Request) -> web.Response:
        self._require_auth(request)
        rule_id = request.match_info["rule_id"]
        deleted = self.store.delete_rule(rule_id)
        return web.json_response({"ok": deleted})

    async def handle_calibrate_streak(self, request: web.Request) -> web.Response:
        self._require_auth(request)
        try:
            body = await request.json()
            rec = self.store.calibrate_account_streak(
                str((body or {}).get("account") or ""),
                int((body or {}).get("streak_days", 0)),
                already_checked_today=bool((body or {}).get("already_checked_today", False)),
            )
        except (TypeError, ValueError) as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)
        return web.json_response({"ok": True, "streak": rec})

    async def handle_test_push(self, request: web.Request) -> web.Response:
        self._require_auth(request)
        _, deliveries = await self._deliver_events(
            [ParsedEvent(event_type="test", title="测试推送", raw_content="来自管理面板的连通测试")]
        )
        return web.json_response({"ok": True, "deliveries": deliveries})

    def build_internal_app(self) -> web.Application:
        app = web.Application(client_max_size=2 * 1024 * 1024)
        app.router.add_get("/health", self.handle_health)
        app.router.add_post("/webhook/wecom", self.handle_wecom_webhook)
        app.router.add_get("/api/ai/query", self.handle_ai_query)
        return app

    def build_admin_app(self) -> web.Application:
        app = web.Application(client_max_size=2 * 1024 * 1024)
        app.router.add_get("/health", self.handle_health)
        app.router.add_get("/", self.handle_ui_index)
        app.router.add_get("/api/auth/status", self.handle_auth_status)
        app.router.add_post("/api/auth/login", self.handle_login)
        app.router.add_post("/api/auth/logout", self.handle_logout)
        app.router.add_get("/api/state", self.handle_state)
        app.router.add_post("/api/settings", self.handle_save_settings)
        app.router.add_post("/api/settings/rotate-secret", self.handle_rotate_secret)
        app.router.add_post("/api/rules", self.handle_upsert_rule)
        app.router.add_delete("/api/rules/{rule_id}", self.handle_delete_rule)
        app.router.add_post("/api/streaks/calibrate", self.handle_calibrate_streak)
        app.router.add_post("/api/test-push", self.handle_test_push)
        return app


async def main() -> None:
    data_dir = os.environ.get("WEIBO_NOTIFY_DATA_DIR", "/data")
    internal_port = int(os.environ.get("WEIBO_NOTIFY_INTERNAL_PORT", "18788"))
    admin_port = int(os.environ.get("WEIBO_NOTIFY_ADMIN_PORT", "18789"))

    store = WeiboNotifyStore(data_dir)
    sender = OneBotSender()
    panel_client = WeiboPanelClient()
    service = WeiboNotifyApp(store, sender, panel_client)

    internal_runner = web.AppRunner(service.build_internal_app())
    admin_runner = web.AppRunner(service.build_admin_app())
    await internal_runner.setup()
    await admin_runner.setup()

    internal_site = web.TCPSite(internal_runner, "0.0.0.0", internal_port)
    admin_site = web.TCPSite(admin_runner, "0.0.0.0", admin_port)
    await internal_site.start()
    await admin_site.start()

    poll_interval = int(os.environ.get("WEIBO_POLL_INTERVAL_SEC", "60"))
    logger.info(
        "weibo-notify 已启动: internal=0.0.0.0:%d, webui=0.0.0.0:%d, onebot=%s, poll_interval=%ds",
        internal_port,
        admin_port,
        sender.ws_url,
        poll_interval,
    )
    poll_task = asyncio.create_task(service.run_poll_loop(poll_interval))
    stop_event = asyncio.Event()
    try:
        await stop_event.wait()
    finally:
        poll_task.cancel()
        try:
            await poll_task
        except asyncio.CancelledError:
            pass
        await panel_client.close()
        await internal_runner.cleanup()
        await admin_runner.cleanup()


if __name__ == "__main__":
    asyncio.run(main())
