"""微博超话签到推送插件：接收面板 Webhook，按账号与事件路由并排版发到 QQ 群/私聊。"""

from contextlib import suppress
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import asyncio
import hmac
import json
from pathlib import Path
from typing import Any
from uuid import uuid4

from aiohttp import web
from maibot_sdk import API, MaiBotPlugin

from .config import WeiboNotifyConfig
from .formatter import format_events
from .parser import EVENT_LABELS, ParsedEvent, parse_webhook_payload
from .routing import (
    RULE_EVENT_LABELS,
    TARGET_TYPE_LABELS,
    RouteRule,
    Target,
    normalize_account_pattern,
    normalize_target_id,
    normalize_target_type,
    parse_target_list,
    resolve_deliveries,
)
from .streak import AccountStreak, calibrate_streak, get_active_streak, record_checkin


SHANGHAI = timezone(timedelta(hours=8))
MAX_WEBHOOK_BYTES = 64 * 1024
MAX_HISTORY_ITEMS = 40

SAMPLE_PAYLOADS = {
    "checkin_success": {
        "title": "微博超话签到: 共12 成功10 失败0",
        "content": (
            "账号: {account}\n触发方式: 定时\n\n"
            "签到结果: 共 12 个超话\n"
            "├ 之前已签: 2 个\n"
            "├ 本次成功: 10 个\n"
            "└ 本次失败: 0 个"
        ),
    },
    "checkin_failed": {
        "title": "微博超话签到: 共12 成功9 失败2",
        "content": (
            "账号: {account}\n触发方式: 定时\n\n"
            "签到结果: 共 12 个超话\n"
            "├ 之前已签: 1 个\n"
            "├ 本次成功: 9 个\n"
            "└ 本次失败: 2 个\n\n"
            "失败明细:\n"
            "- 示例超话A: 请求过于频繁\n"
            "- 示例超话B: 接口超时"
        ),
    },
    "login_expired": {
        "title": "微博签到·登录过期",
        "content": "账号【{account}】登录已过期，请打开签到面板重新扫码登录",
    },
    "monitor_expired": {
        "title": "微博登录检测: 1/2 正常",
        "content": (
            "检测结果: 共 2 个账号\n"
            "├ 正常示例号: 正常\n"
            "└ {account}: 已过期, 请重新扫码登录\n\n"
            "下次检测: 今天 20:00"
        ),
    },
    "test": {
        "title": "微博签到面板·测试推送",
        "content": "这是一条测试消息。收到即说明该渠道配置成功 ✓\n\n之后签到完成和登录过期提醒都会推送到这里。",
    },
}


class WeiboNotifyPlugin(MaiBotPlugin):
    config_model = WeiboNotifyConfig

    def __init__(self):
        super().__init__()
        self.rules: list[RouteRule] = []
        self.streaks: dict[str, AccountStreak] = {}
        self.history: list[dict[str, Any]] = []
        self.stats: dict[str, int] = {"received": 0, "sent": 0, "failed": 0}
        self._preview_text: str = ""
        self._state_lock = asyncio.Lock()
        self._server_lock = asyncio.Lock()
        self._runner: web.AppRunner | None = None
        self._site: web.TCPSite | None = None
        self._bound_addr: tuple[str, int] | None = None
        self._server_error: str = ""

    @property
    def data_dir(self) -> Path:
        return Path(self.ctx.paths.data_dir)

    async def _load_state(self) -> None:
        path = self.data_dir / "state.json"

        def read_raw() -> dict[str, Any]:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            if not path.exists():
                return {}
            return json.loads(path.read_text(encoding="utf-8"))

        raw = await asyncio.to_thread(read_raw)
        loaded_rules: list[RouteRule] = []
        for item in raw.get("rules", []):
            if not isinstance(item, dict):
                continue
            try:
                rule = RouteRule.from_dict(item)
                if rule.id:
                    loaded_rules.append(rule)
            except ValueError:
                continue
        self.rules = loaded_rules
        loaded_streaks: dict[str, AccountStreak] = {}
        raw_streaks = raw.get("streaks")
        if isinstance(raw_streaks, dict):
            for key, item in raw_streaks.items():
                if isinstance(item, dict):
                    parsed = AccountStreak.from_dict({"account": key, **item})
                    if parsed is not None:
                        loaded_streaks[parsed.account] = parsed
        self.streaks = loaded_streaks
        self.history = [item for item in raw.get("history", []) if isinstance(item, dict)][:MAX_HISTORY_ITEMS]
        raw_stats = raw.get("stats") if isinstance(raw.get("stats"), dict) else {}
        self.stats = {
            "received": int(raw_stats.get("received", 0)),
            "sent": int(raw_stats.get("sent", 0)),
            "failed": int(raw_stats.get("failed", 0)),
        }

    async def _save_state(self) -> None:
        payload = json.dumps(
            {
                "rules": [rule.to_dict() for rule in self.rules],
                "streaks": {name: item.to_dict() for name, item in self.streaks.items()},
                "history": self.history[:MAX_HISTORY_ITEMS],
                "stats": self.stats,
            },
            ensure_ascii=False,
            indent=2,
        )

        def write_raw() -> None:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            temp = self.data_dir / "state.tmp"
            temp.write_text(payload, encoding="utf-8")
            temp.replace(self.data_dir / "state.json")

        await asyncio.to_thread(write_raw)

    async def on_load(self) -> None:
        await self._load_state()
        await self._sync_server()

    async def on_unload(self) -> None:
        await self._stop_server()

    async def on_config_update(self, config: dict[str, Any]) -> None:
        self.set_plugin_config(config)
        await self._sync_server()

    async def _stop_server(self) -> None:
        async with self._server_lock:
            runner = self._runner
            self._runner = None
            self._site = None
            self._bound_addr = None
            if runner is not None:
                with suppress(Exception):
                    await runner.cleanup()

    async def _sync_server(self) -> None:
        if not self.config.plugin.enabled:
            await self._stop_server()
            self._server_error = ""
            return
        host = str(self.config.webhook.host or "0.0.0.0").strip() or "0.0.0.0"
        port = int(self.config.webhook.port)
        async with self._server_lock:
            if self._runner is not None and self._bound_addr == (host, port):
                return
            old_runner = self._runner
            self._runner = None
            self._site = None
            self._bound_addr = None
            if old_runner is not None:
                with suppress(Exception):
                    await old_runner.cleanup()
            try:
                app = self._build_http_app()
                runner = web.AppRunner(app, access_log=None)
                await runner.setup()
                site = web.TCPSite(runner, host=host, port=port)
                await site.start()
                self._runner = runner
                self._site = site
                self._bound_addr = (host, port)
                self._server_error = ""
                self.ctx.logger.info(f"[weibo-notify] Webhook 服务已监听 {host}:{port}")
            except Exception as exc:
                self._server_error = f"监听 {host}:{port} 失败：{exc}"
                self.ctx.logger.error(f"[weibo-notify] {self._server_error}")

    def _build_http_app(self) -> web.Application:
        app = web.Application(client_max_size=MAX_WEBHOOK_BYTES)
        app.router.add_get("/health", self._handle_health)
        app.router.add_post("/webhook/wecom", self._handle_webhook)
        app.router.add_post("/webhook", self._handle_webhook)
        return app

    async def _handle_health(self, request: web.Request) -> web.Response:
        del request
        secret_configured = bool(str(self.config.webhook.secret or "").strip())
        return web.json_response(
            {
                "ok": True,
                "plugin": "haipengtian.weibo-notify",
                "configured": secret_configured,
                "rules": len(self.rules),
            }
        )

    def _extract_token(self, request: web.Request) -> str:
        query_token = request.query.get("token", "").strip()
        if query_token:
            return query_token
        header_token = request.headers.get("X-Webhook-Token", "").strip()
        if header_token:
            return header_token
        auth_header = request.headers.get("Authorization", "").strip()
        if auth_header.lower().startswith("bearer "):
            return auth_header[7:].strip()
        return ""

    async def _handle_webhook(self, request: web.Request) -> web.Response:
        expected_secret = str(self.config.webhook.secret or "").strip()
        if not expected_secret:
            return web.json_response(
                {"errcode": 503, "errmsg": "webhook secret not configured in MaiBot plugin settings"},
                status=503,
            )
        provided = self._extract_token(request)
        if not provided or not hmac.compare_digest(provided, expected_secret):
            return web.json_response({"errcode": 401, "errmsg": "unauthorized"}, status=401)
        try:
            payload = await request.json()
        except Exception:
            return web.json_response({"errcode": 400, "errmsg": "invalid json payload"}, status=400)
        if not isinstance(payload, dict):
            return web.json_response({"errcode": 400, "errmsg": "json payload must be an object"}, status=400)
        try:
            events = parse_webhook_payload(payload)
        except ValueError as exc:
            return web.json_response({"errcode": 400, "errmsg": str(exc)}, status=400)

        report = await self._dispatch_events(events, source="webhook")
        if report["matched"] == 0:
            return web.json_response({"errcode": 0, "errmsg": "ok", "delivered": 0, "skipped": True})
        if report["failed"] == 0:
            return web.json_response({"errcode": 0, "errmsg": "ok", "delivered": report["sent"]})
        if report["sent"] > 0:
            return web.json_response(
                {
                    "errcode": 1,
                    "errmsg": f"partial delivery failure ({report['sent']}/{report['matched']})",
                    "delivered": report["sent"],
                    "failed": report["failed"],
                }
            )
        return web.json_response(
            {
                "errcode": 502,
                "errmsg": report["error"] or "all QQ deliveries failed",
                "delivered": 0,
                "failed": report["failed"],
            },
            status=502,
        )

    def _default_targets_by_event(self) -> dict[str, list[Target]]:
        defaults = self.config.defaults
        return {
            "checkin_success": parse_target_list(defaults.checkin_success_targets),
            "checkin_failed": parse_target_list(defaults.checkin_failed_targets),
            "login_expired": parse_target_list(defaults.login_expired_targets),
            "login_ok": parse_target_list(defaults.login_ok_targets),
            "test": parse_target_list(defaults.test_targets),
        }

    async def _list_qq_streams(self) -> list[dict[str, Any]]:
        raw = await self.ctx.chat.get_all_streams(platform="qq")
        if isinstance(raw, dict):
            items = raw.get("streams", [])
        elif isinstance(raw, list):
            items = raw
        else:
            items = []
        return [item for item in items if isinstance(item, dict)]

    async def _resolve_stream_id(self, target: Target, streams: list[dict[str, Any]]) -> str:
        for stream in streams:
            group_id = str(stream.get("group_id") or "").strip()
            user_id = str(stream.get("user_id") or "").strip()
            session_id = str(stream.get("session_id") or stream.get("stream_id") or "").strip()
            if not session_id:
                continue
            if target.target_type == "group" and group_id == target.target_id:
                return session_id
            if target.target_type == "private" and not group_id and user_id == target.target_id:
                return session_id

        account_ids = {str(s.get("account_id") or "").strip() for s in streams if str(s.get("account_id") or "").strip()}
        account_id = next(iter(account_ids)) if len(account_ids) == 1 else ""
        args: dict[str, Any] = {
            "platform": "qq",
            "chat_type": target.target_type,
            "group_id": target.target_id if target.target_type == "group" else "",
            "user_id": target.target_id if target.target_type == "private" else "",
        }
        if account_id:
            args["account_id"] = account_id
        opened = await self.ctx.call_capability("chat.open_session", **args)
        if not isinstance(opened, dict) or not opened.get("success", True):
            error = opened.get("error", "无法打开目标会话") if isinstance(opened, dict) else "无法打开目标会话"
            raise RuntimeError(str(error))
        stream_id = str(
            opened.get("session_id")
            or opened.get("stream_id")
            or (opened.get("stream") or {}).get("session_id")
            or ""
        ).strip()
        if not stream_id:
            raise RuntimeError("宿主未返回目标聊天流 ID")
        return stream_id

    async def _send_to_target(self, target: Target, text: str, streams: list[dict[str, Any]]) -> tuple[bool, str]:
        try:
            stream_id = await self._resolve_stream_id(target, streams)
            result = await self.ctx.send.text(
                text,
                stream_id,
                return_details=True,
                sync_to_maisaka_history=bool(self.config.format.sync_to_maisaka_history),
            )
            if isinstance(result, dict):
                if result.get("sent") or result.get("success"):
                    return True, ""
                return False, str(result.get("error") or "平台未确认发送成功")
            if result:
                return True, ""
            return False, "平台未确认发送成功"
        except Exception as exc:
            return False, str(exc)[:160]

    def _enrich_with_streaks(
        self,
        events: list[ParsedEvent],
        *,
        now: datetime,
        record_real: bool,
        preview_fallback: bool = False,
    ) -> list[ParsedEvent]:
        today = now.date()
        enriched: list[ParsedEvent] = []
        for event in events:
            if not event.account:
                enriched.append(event)
                continue
            is_valid_checkin = (
                event.event_type == "checkin_success" and (event.total > 0 or event.success > 0 or event.done_before > 0)
            ) or (
                event.event_type == "checkin_failed" and (event.success + event.done_before) > 0
            )
            if record_real and is_valid_checkin:
                updated, _ = record_checkin(self.streaks, event.account, today)
                enriched.append(
                    replace(
                        event,
                        streak_days=updated.streak_days,
                        total_checkin_days=updated.total_days,
                    )
                )
            else:
                streak_days, total_days = get_active_streak(self.streaks, event.account, today)
                if streak_days == 0 and preview_fallback:
                    streak_days, total_days = 7, 15
                enriched.append(
                    replace(
                        event,
                        streak_days=streak_days,
                        total_checkin_days=total_days,
                    )
                )
        return enriched

    async def _dispatch_events(self, events: list[ParsedEvent], *, source: str) -> dict[str, Any]:
        now = datetime.now(SHANGHAI)
        async with self._state_lock:
            events = self._enrich_with_streaks(
                events,
                now=now,
                record_real=(source == "webhook"),
                preview_fallback=(source != "webhook"),
            )
        deliveries = resolve_deliveries(events, self.rules, self._default_targets_by_event())
        style = self.config.format.style
        panel_url = self.config.format.panel_url

        sent_count = 0
        failed_count = 0
        errors: list[str] = []
        target_summaries: list[str] = []
        first_preview = format_events(events, style=style, panel_url=panel_url, now=now)

        if deliveries:
            try:
                streams = await self._list_qq_streams()
            except Exception as exc:
                streams = []
                self.ctx.logger.warning(f"[weibo-notify] 读取 QQ 会话列表失败，将尝试直接打开会话：{exc}")

            for idx, (target, target_events) in enumerate(deliveries.items()):
                message = format_events(target_events, style=style, panel_url=panel_url, now=now)
                if idx == 0:
                    first_preview = message
                ok, err = await self._send_to_target(target, message, streams)
                if ok:
                    sent_count += 1
                    target_summaries.append(f"{target.display()} ✓")
                else:
                    failed_count += 1
                    errors.append(f"{target.display()}: {err}")
                    target_summaries.append(f"{target.display()} ✗")

        accounts = sorted({item.account for item in events if item.account})
        event_names = sorted({EVENT_LABELS.get(item.event_type, item.event_type) for item in events})
        if not deliveries:
            result_label = "已忽略（无匹配路由）"
        elif failed_count == 0:
            result_label = f"已发送（{sent_count} 个目标）"
        elif sent_count > 0:
            result_label = f"部分失败（成功 {sent_count} / 失败 {failed_count}）"
        else:
            result_label = f"发送失败（{failed_count} 个目标）"

        record = {
            "id": uuid4().hex[:10],
            "time": now.strftime("%m-%d %H:%M:%S"),
            "source": "面板Webhook" if source == "webhook" else "后台试发",
            "event_label": " / ".join(event_names),
            "accounts": "、".join(accounts) if accounts else "全部/通用",
            "result_label": result_label,
            "targets_summary": "；".join(target_summaries) if target_summaries else "无命中目标",
            "formatted_preview": first_preview[:2000],
            "error": "；".join(errors)[:500],
        }

        async with self._state_lock:
            self.stats["received"] += 1
            self.stats["sent"] += sent_count
            self.stats["failed"] += failed_count
            self.history.insert(0, record)
            self.history = self.history[:MAX_HISTORY_ITEMS]
            await self._save_state()

        return {
            "matched": len(deliveries),
            "sent": sent_count,
            "failed": failed_count,
            "error": "; ".join(errors),
            "preview": first_preview,
        }

    def _build_sample_events(self, sample_kind: str, account_name: str = "") -> list[ParsedEvent]:
        template = SAMPLE_PAYLOADS.get(sample_kind) or SAMPLE_PAYLOADS["checkin_success"]
        account = account_name.strip() or "测试微博账号"
        payload = {
            "title": template["title"],
            "content": template["content"].format(account=account),
        }
        return parse_webhook_payload(payload)

    @API("weibo_notify_status", description="查询微博签到推送状态、路由规则、已知 QQ 会话与最近记录")
    async def weibo_notify_status(self) -> dict[str, Any]:
        port = int(self.config.webhook.port)
        secret_ready = bool(str(self.config.webhook.secret or "").strip())
        if not self.config.plugin.enabled:
            server_status = "插件已停用"
        elif self._server_error:
            server_status = self._server_error
        elif self._bound_addr:
            server_status = f"运行中（{self._bound_addr[0]}:{self._bound_addr[1]}）"
        else:
            server_status = "未启动"

        known_chats: list[dict[str, str]] = []
        try:
            streams = await self._list_qq_streams()
            seen_targets: set[tuple[str, str]] = set()
            for stream in streams:
                group_id = str(stream.get("group_id") or "").strip()
                user_id = str(stream.get("user_id") or "").strip()
                if group_id:
                    key = ("group", group_id)
                elif user_id:
                    key = ("private", user_id)
                else:
                    continue
                if key in seen_targets:
                    continue
                seen_targets.add(key)
                known_chats.append(
                    {
                        "target_type": key[0],
                        "target_type_label": TARGET_TYPE_LABELS[key[0]],
                        "target_id": key[1],
                        "session_id": str(stream.get("session_id") or stream.get("stream_id") or ""),
                    }
                )
        except Exception:
            known_chats = []

        rule_rows = [
            {
                "id": rule.id,
                "account": rule.account,
                "account_label": "全部账号 (*)" if rule.account == "*" else rule.account,
                "event": rule.event,
                "event_label": RULE_EVENT_LABELS.get(rule.event, rule.event),
                "target_type": rule.target_type,
                "target_id": rule.target_id,
                "target_label": Target(rule.target_type, rule.target_id).display(),
                "status_label": "已启用" if rule.enabled else "已停用",
                "note": rule.note or "-",
            }
            for rule in self.rules
        ]

        now = datetime.now(SHANGHAI)
        today = now.date()
        streak_rows = []
        for rec in sorted(self.streaks.values(), key=lambda item: (-item.streak_days, item.account)):
            active_days, total_days = get_active_streak(self.streaks, rec.account, today)
            streak_rows.append(
                {
                    "account": rec.account,
                    "streak_label": f"连续 {active_days} 天" if active_days > 0 else "已断签（0 天）",
                    "total_label": f"累计 {total_days} 天",
                    "last_checkin_date": rec.last_checkin_date,
                }
            )

        sample_events = self._enrich_with_streaks(
            self._build_sample_events("checkin_success", "示例微博号"),
            now=now,
            record_real=False,
            preview_fallback=True,
        )
        preview = self._preview_text or format_events(
            sample_events,
            style=self.config.format.style,
            panel_url=self.config.format.panel_url,
            now=now,
        )

        return {
            "server_status": server_status,
            "secret_status": "已配置（密钥已隐藏保护）" if secret_ready else "未配置！请先到插件设置填写 Webhook 密钥",
            "webhook_url_hint": f"http://maibot:{port}/webhook/wecom?token=你的Webhook密钥",
            "style_label": "精致卡片风 (card)" if self.config.format.style == "card" else "简洁紧凑风 (compact)",
            "rule_count": len(self.rules),
            "enabled_rule_count": sum(1 for rule in self.rules if rule.enabled),
            "total_received": self.stats["received"],
            "total_sent": self.stats["sent"],
            "total_failed": self.stats["failed"],
            "rules": rule_rows,
            "streaks": streak_rows,
            "known_chats": known_chats,
            "history": self.history,
            "preview_text": preview,
        }

    @API("weibo_add_rule", description="新增一条微博签到推送路由规则")
    async def weibo_add_rule(
        self,
        account: str = "*",
        event: str = "checkin",
        target_type: str = "group",
        target_id: str = "",
        note: str = "",
    ) -> dict[str, Any]:
        try:
            rule = RouteRule.from_dict(
                {
                    "id": uuid4().hex[:8],
                    "account": account or "*",
                    "event": event,
                    "target_type": normalize_target_type(target_type),
                    "target_id": normalize_target_id(target_id),
                    "enabled": True,
                    "note": note,
                }
            )
        except ValueError as exc:
            return {"success": False, "error": str(exc)}

        async with self._state_lock:
            for existing in self.rules:
                if (
                    existing.account == rule.account
                    and existing.event == rule.event
                    and existing.target_type == rule.target_type
                    and existing.target_id == rule.target_id
                ):
                    return {"success": False, "error": "已存在相同账号、事件和目标的路由规则"}
            self.rules.append(rule)
            await self._save_state()
        return {"success": True, "rule_id": rule.id, "message": "路由规则已添加"}

    @API("weibo_toggle_rule", description="启用或停用指定的路由规则")
    async def weibo_toggle_rule(self, rule_id: str) -> dict[str, Any]:
        async with self._state_lock:
            for idx, rule in enumerate(self.rules):
                if rule.id == rule_id:
                    updated = RouteRule(
                        id=rule.id,
                        account=rule.account,
                        event=rule.event,
                        target_type=rule.target_type,
                        target_id=rule.target_id,
                        enabled=not rule.enabled,
                        note=rule.note,
                    )
                    self.rules[idx] = updated
                    await self._save_state()
                    return {"success": True, "enabled": updated.enabled}
        return {"success": False, "error": "未找到该路由规则"}

    @API("weibo_delete_rule", description="删除指定的路由规则")
    async def weibo_delete_rule(self, rule_id: str) -> dict[str, Any]:
        async with self._state_lock:
            before = len(self.rules)
            self.rules = [rule for rule in self.rules if rule.id != rule_id]
            if len(self.rules) == before:
                return {"success": False, "error": "未找到该路由规则"}
            await self._save_state()
        return {"success": True, "message": "已删除路由规则"}

    @API("weibo_set_streak", description="校准指定微博账号的连续签到天数（上线前已连签时使用）")
    async def weibo_set_streak(
        self,
        streak_account: str = "",
        streak_days: int = 0,
        already_checked_today: bool = False,
    ) -> dict[str, Any]:
        today = datetime.now(SHANGHAI).date()
        async with self._state_lock:
            try:
                updated = calibrate_streak(
                    self.streaks,
                    streak_account,
                    int(streak_days),
                    today=today,
                    already_checked_today=bool(already_checked_today),
                )
            except ValueError as exc:
                return {"success": False, "error": str(exc)}
            await self._save_state()
        return {
            "success": True,
            "account": updated.account,
            "streak_days": updated.streak_days,
            "last_checkin_date": updated.last_checkin_date,
        }

    @API("weibo_preview_sample", description="按当前排版风格预览指定事件的 QQ 消息样式（不发送 QQ）")
    async def weibo_preview_sample(self, sample_kind: str = "checkin_success", account_name: str = "") -> dict[str, Any]:
        now = datetime.now(SHANGHAI)
        events = self._enrich_with_streaks(
            self._build_sample_events(sample_kind, account_name),
            now=now,
            record_real=False,
            preview_fallback=True,
        )
        self._preview_text = format_events(
            events,
            style=self.config.format.style,
            panel_url=self.config.format.panel_url,
            now=now,
        )
        return {"success": True, "preview_text": self._preview_text}

    @API("weibo_send_test", description="按当前路由规则实际发送一条模拟测试消息到匹配的 QQ 群或私聊")
    async def weibo_send_test(self, sample_kind: str = "test", account_name: str = "") -> dict[str, Any]:
        events = self._build_sample_events(sample_kind, account_name)
        report = await self._dispatch_events(events, source="webui_test")
        self._preview_text = report["preview"]
        if report["matched"] == 0:
            return {"success": False, "error": "没有命中的 QQ 路由规则，请先添加匹配该账号与事件的规则"}
        if report["failed"] > 0:
            return {"success": False, "error": f"发送异常：{report['error']}"}
        return {"success": True, "delivered": report["sent"], "message": f"已发送到 {report['sent']} 个目标"}

    @API("weibo_clear_history", description="清空最近推送记录")
    async def weibo_clear_history(self) -> dict[str, Any]:
        async with self._state_lock:
            self.history = []
            await self._save_state()
        return {"success": True}


def create_plugin() -> WeiboNotifyPlugin:
    return WeiboNotifyPlugin()
