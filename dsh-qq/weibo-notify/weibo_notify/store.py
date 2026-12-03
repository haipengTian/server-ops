"""持久化存储：配置、推送路由规则、连签统计、账号最新快照、推送历史与 AI 查询汇总。"""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import secrets
import threading
import uuid
from typing import Any

from .parser import EVENT_LABELS, ParsedEvent
from .routing import RouteRule, normalize_target_id
from .streak import AccountStreak, calibrate_streak, get_active_streak, record_checkin


SHANGHAI = timezone(timedelta(hours=8))
MAX_HISTORY = 200


def now_shanghai() -> datetime:
    return datetime.now(SHANGHAI)


def _normalize_id_list(raw: Any) -> list[str]:
    if isinstance(raw, str):
        items = [x.strip() for x in raw.replace("，", ",").replace("\n", ",").split(",") if x.strip()]
    elif isinstance(raw, list):
        items = [str(x).strip() for x in raw if str(x).strip()]
    else:
        return []
    out: list[str] = []
    for item in items:
        try:
            nid = normalize_target_id(item)
        except ValueError:
            continue
        if nid not in out:
            out.append(nid)
    return out


class WeiboNotifyStore:
    def __init__(self, data_dir: str | Path) -> None:
        self.data_dir = Path(data_dir)
        self.state_file = self.data_dir / "state.json"
        self._lock = threading.RLock()
        self.settings: dict[str, Any] = {}
        self.rules: list[RouteRule] = []
        self.streaks: dict[str, AccountStreak] = {}
        self.accounts: dict[str, dict[str, Any]] = {}
        self.history: list[dict[str, Any]] = []
        self.poll_state: dict[str, Any] = {
            "initialized": False,
            "seen_run_ids": [],
            "account_last_checkin": {},
            "account_last_login": {},
        }
        self._load()

    def _default_settings(self) -> dict[str, Any]:
        return {
            "webhook_secret": os.environ.get("WEIBO_NOTIFY_WEBHOOK_SECRET", "").strip() or secrets.token_hex(24),
            "style": "card",
            "panel_url": os.environ.get("WEIBO_PANEL_URL", "https://wb.thpvip.com").strip() or "https://wb.thpvip.com",
            "panel_user": os.environ.get("WEIBO_PANEL_USER", "").strip(),
            "panel_password": os.environ.get("WEIBO_PANEL_PASSWORD", "").strip(),
            "ai_query_mode": "all",  # all | allowlist
            "ai_allowed_groups": [],
            "ai_allowed_users": [],
        }

    def _load(self) -> None:
        with self._lock:
            self.data_dir.mkdir(parents=True, exist_ok=True)
            defaults = self._default_settings()
            if not self.state_file.exists():
                self.settings = defaults
                self._save_locked()
                return
            try:
                raw = json.loads(self.state_file.read_text(encoding="utf-8"))
            except Exception:
                raw = {}
            saved_settings = raw.get("settings") if isinstance(raw.get("settings"), dict) else {}
            merged = dict(defaults)
            merged.update({k: v for k, v in saved_settings.items() if v is not None})
            if not str(merged.get("webhook_secret") or "").strip():
                merged["webhook_secret"] = secrets.token_hex(24)
            merged["style"] = "compact" if merged.get("style") == "compact" else "card"
            merged["ai_query_mode"] = "allowlist" if merged.get("ai_query_mode") == "allowlist" else "all"
            merged["ai_allowed_groups"] = _normalize_id_list(merged.get("ai_allowed_groups"))
            merged["ai_allowed_users"] = _normalize_id_list(merged.get("ai_allowed_users"))
            self.settings = merged

            rules: list[RouteRule] = []
            for item in raw.get("rules") or []:
                if isinstance(item, dict):
                    try:
                        rule = RouteRule.from_dict(item)
                        if not rule.id:
                            rule = replace(rule, id=uuid.uuid4().hex[:10])
                        rules.append(rule)
                    except ValueError:
                        continue
            self.rules = rules

            streaks: dict[str, AccountStreak] = {}
            raw_streaks = raw.get("streaks")
            if isinstance(raw_streaks, dict):
                for item in raw_streaks.values():
                    if isinstance(item, dict):
                        rec = AccountStreak.from_dict(item)
                        if rec is not None:
                            streaks[rec.account] = rec
            self.streaks = streaks

            raw_accounts = raw.get("accounts")
            self.accounts = dict(raw_accounts) if isinstance(raw_accounts, dict) else {}

            raw_history = raw.get("history")
            self.history = list(raw_history)[:MAX_HISTORY] if isinstance(raw_history, list) else []

            raw_poll = raw.get("poll_state")
            if isinstance(raw_poll, dict):
                self.poll_state = {
                    "initialized": bool(raw_poll.get("initialized", False)),
                    "seen_run_ids": [str(x) for x in (raw_poll.get("seen_run_ids") or [])][-500:],
                    "account_last_checkin": dict(raw_poll.get("account_last_checkin") or {}),
                    "account_last_login": dict(raw_poll.get("account_last_login") or {}),
                }
            self._save_locked()

    def _save_locked(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "settings": self.settings,
            "rules": [r.to_dict() for r in self.rules],
            "streaks": {k: v.to_dict() for k, v in self.streaks.items()},
            "accounts": self.accounts,
            "history": self.history[:MAX_HISTORY],
            "poll_state": self.poll_state,
        }
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, self.state_file)

    def get_settings(self) -> dict[str, Any]:
        with self._lock:
            return dict(self.settings)

    def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            if "webhook_secret" in patch:
                secret = str(patch["webhook_secret"] or "").strip()
                if not secret or len(secret) < 8:
                    raise ValueError("Webhook 密钥至少需要 8 位字符")
                self.settings["webhook_secret"] = secret
            if "style" in patch:
                style = str(patch["style"] or "card").strip()
                if style not in {"card", "compact"}:
                    raise ValueError("排版风格必须为 card 或 compact")
                self.settings["style"] = style
            if "panel_url" in patch:
                self.settings["panel_url"] = str(patch["panel_url"] or "").strip().rstrip("/")
            if "panel_user" in patch:
                self.settings["panel_user"] = str(patch["panel_user"] or "").strip()
            if "panel_password" in patch and str(patch["panel_password"] or "") != "":
                self.settings["panel_password"] = str(patch["panel_password"])
            if "ai_query_mode" in patch:
                mode = str(patch["ai_query_mode"] or "all").strip()
                if mode not in {"all", "allowlist"}:
                    raise ValueError("AI 查询权限模式必须为 all 或 allowlist")
                self.settings["ai_query_mode"] = mode
            if "ai_allowed_groups" in patch:
                self.settings["ai_allowed_groups"] = _normalize_id_list(patch["ai_allowed_groups"])
            if "ai_allowed_users" in patch:
                self.settings["ai_allowed_users"] = _normalize_id_list(patch["ai_allowed_users"])
            self._save_locked()
            return dict(self.settings)

    def rotate_webhook_secret(self) -> str:
        with self._lock:
            secret = secrets.token_hex(24)
            self.settings["webhook_secret"] = secret
            self._save_locked()
            return secret

    def list_rules(self) -> list[dict[str, Any]]:
        with self._lock:
            return [r.to_dict() for r in self.rules]

    def get_rule_objects(self) -> list[RouteRule]:
        with self._lock:
            return list(self.rules)

    def upsert_rule(self, raw: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            rule_id = str(raw.get("id") or "").strip() or uuid.uuid4().hex[:10]
            rule = RouteRule.from_dict({**raw, "id": rule_id})
            replaced = False
            for idx, existing in enumerate(self.rules):
                if existing.id == rule_id:
                    self.rules[idx] = rule
                    replaced = True
                    break
            if not replaced:
                self.rules.append(rule)
            self._save_locked()
            return rule.to_dict()

    def delete_rule(self, rule_id: str) -> bool:
        with self._lock:
            before = len(self.rules)
            self.rules = [r for r in self.rules if r.id != rule_id]
            changed = len(self.rules) != before
            if changed:
                self._save_locked()
            return changed

    def enrich_and_record_events(
        self,
        events: list[ParsedEvent],
        *,
        now: datetime | None = None,
    ) -> list[ParsedEvent]:
        """更新连签统计与账号最新状态，并返回附带连签天数的事件列表。"""
        current = now or now_shanghai()
        today = current.date()
        ts = current.strftime("%Y-%m-%d %H:%M:%S")
        enriched: list[ParsedEvent] = []

        with self._lock:
            for ev in events:
                streak_days = 0
                total_days = 0
                acc = ev.account.strip()

                if acc and ev.event_type in {"checkin_success", "checkin_failed"}:
                    completed = ev.done_before + ev.success
                    if ev.event_type == "checkin_success" or completed > 0:
                        rec, _ = record_checkin(self.streaks, acc, today)
                        streak_days, total_days = rec.streak_days, rec.total_days
                    else:
                        streak_days, total_days = get_active_streak(self.streaks, acc, today)
                elif acc:
                    streak_days, total_days = get_active_streak(self.streaks, acc, today)

                updated_ev = replace(ev, streak_days=streak_days, total_checkin_days=total_days)
                enriched.append(updated_ev)

                if acc:
                    snap = dict(self.accounts.get(acc) or {"account": acc})
                    snap["account"] = acc
                    snap["updated_at"] = ts
                    if ev.event_type in {"checkin_success", "checkin_failed"}:
                        snap["last_checkin_at"] = ts
                        snap["last_checkin_date"] = today.isoformat()
                        snap["last_checkin_status"] = ev.event_type
                        snap["last_trigger"] = ev.trigger
                        snap["last_total"] = ev.total
                        snap["last_done_before"] = ev.done_before
                        snap["last_success"] = ev.success
                        snap["last_failed_count"] = ev.failed_count
                        snap["last_failed_details"] = list(ev.failed_details)
                    elif ev.event_type in {"login_expired", "login_ok"}:
                        snap["last_login_at"] = ts
                        snap["last_login_status"] = ev.event_type
                        snap["last_login_text"] = ev.status_text
                        if ev.next_check:
                            snap["next_check"] = ev.next_check
                    self.accounts[acc] = snap

            self._save_locked()
        return enriched

    def append_history(
        self,
        events: list[ParsedEvent],
        deliveries: list[dict[str, Any]],
        *,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        current = now or now_shanghai()
        entry = {
            "id": uuid.uuid4().hex[:10],
            "time": current.strftime("%Y-%m-%d %H:%M:%S"),
            "events": [
                {
                    "event_type": ev.event_type,
                    "event_label": EVENT_LABELS.get(ev.event_type, ev.event_type),
                    "account": ev.account,
                    "title": ev.title,
                    "trigger": ev.trigger,
                    "total": ev.total,
                    "done_before": ev.done_before,
                    "success": ev.success,
                    "failed_count": ev.failed_count,
                    "failed_details": list(ev.failed_details),
                    "status_text": ev.status_text,
                    "streak_days": ev.streak_days,
                    "total_checkin_days": ev.total_checkin_days,
                }
                for ev in events
            ],
            "deliveries": deliveries,
        }
        with self._lock:
            self.history.insert(0, entry)
            self.history = self.history[:MAX_HISTORY]
            self._save_locked()
        return entry

    def calibrate_account_streak(
        self,
        account: str,
        streak_days: int,
        *,
        already_checked_today: bool = False,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        today = (now or now_shanghai()).date()
        with self._lock:
            rec = calibrate_streak(
                self.streaks,
                account,
                streak_days,
                today=today,
                already_checked_today=already_checked_today,
            )
            if account.strip() and account.strip() not in self.accounts:
                self.accounts[account.strip()] = {"account": account.strip()}
            self._save_locked()
            return rec.to_dict()

    def list_accounts_snapshot(
        self,
        *,
        now: datetime | None = None,
        live_panel: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        today = (now or now_shanghai()).date()
        today_iso = today.isoformat()
        live_by_name: dict[str, dict[str, Any]] = {}
        if isinstance(live_panel, dict) and live_panel.get("connected"):
            for item in live_panel.get("accounts") or []:
                if isinstance(item, dict) and item.get("account"):
                    live_by_name[str(item["account"]).strip()] = item

        with self._lock:
            names = sorted(set(self.accounts.keys()) | set(self.streaks.keys()) | set(live_by_name.keys()))
            result: list[dict[str, Any]] = []
            for name in names:
                snap = dict(self.accounts.get(name) or {"account": name})
                live = live_by_name.get(name)
                if live:
                    for key in (
                        "remark",
                        "uid",
                        "last_checkin_at",
                        "last_checkin_date",
                        "last_checkin_status",
                        "last_trigger",
                        "last_total",
                        "last_done_before",
                        "last_success",
                        "last_failed_count",
                        "last_failed_details",
                        "last_login_at",
                        "last_login_status",
                        "last_login_text",
                    ):
                        val = live.get(key)
                        if val is not None and val != "":
                            snap[key] = val
                        elif key in {"last_total", "last_done_before", "last_success", "last_failed_count", "last_failed_details"}:
                            snap[key] = val
                    snap["source"] = "live_panel"
                active_streak, total_days = get_active_streak(self.streaks, name, today)
                rec = self.streaks.get(name)
                snap["account"] = name
                snap["streak_days"] = active_streak
                snap["total_checkin_days"] = total_days
                snap["last_streak_date"] = rec.last_checkin_date if rec else ""
                snap["checked_in_today"] = (
                    snap.get("last_checkin_date") == today_iso
                    or (rec is not None and rec.last_checkin_date == today_iso)
                )
                result.append(snap)
            return result

    def list_history(self, limit: int = 30) -> list[dict[str, Any]]:
        with self._lock:
            return list(self.history[: max(1, min(limit, MAX_HISTORY))])

    def detect_new_panel_events(self, live_panel: dict[str, Any]) -> tuple[list[ParsedEvent], list[str]]:
        """对比 weibo-portal 实时快照，找出新完成的签到任务和新增登录失效。

        首次初始化时只记录基线，不补推历史旧记录，防止重启/升级刷屏。
        返回: (待推送的 ParsedEvent 列表, 需补查失败明细的 raw_run_id 对应索引列表)
        """
        if not isinstance(live_panel, dict) or not live_panel.get("connected"):
            return [], []

        runs = [r for r in (live_panel.get("runs") or []) if isinstance(r, dict) and not r.get("in_progress")]
        accounts = [a for a in (live_panel.get("accounts") or []) if isinstance(a, dict) and a.get("account")]

        with self._lock:
            seen_ids: list[str] = list(self.poll_state.get("seen_run_ids") or [])
            seen_set = set(seen_ids)
            last_checkins: dict[str, str] = dict(self.poll_state.get("account_last_checkin") or {})
            last_logins: dict[str, str] = dict(self.poll_state.get("account_last_login") or {})

            if not self.poll_state.get("initialized"):
                for r in runs:
                    rid = str(r.get("run_id") or "")
                    if rid and rid not in seen_set:
                        seen_ids.append(rid)
                        seen_set.add(rid)
                for a in accounts:
                    name = str(a["account"])
                    if a.get("last_checkin_at"):
                        last_checkins[name] = str(a["last_checkin_at"])
                    if a.get("last_login_status"):
                        last_logins[name] = str(a["last_login_status"])
                self.poll_state = {
                    "initialized": True,
                    "seen_run_ids": seen_ids[-500:],
                    "account_last_checkin": last_checkins,
                    "account_last_login": last_logins,
                }
                self._save_locked()
                return [], []

            new_events: list[ParsedEvent] = []
            raw_ids_for_details: list[str] = []

            if runs:
                # 按旧到新顺序推送新完成的 run
                for r in reversed(runs):
                    rid = str(r.get("run_id") or "")
                    if not rid or rid in seen_set:
                        continue
                    seen_ids.append(rid)
                    seen_set.add(rid)
                    ev_type = "checkin_failed" if r.get("is_failed") else "checkin_success"
                    new_events.append(
                        ParsedEvent(
                            event_type=ev_type,
                            title="微博超话签到异常" if ev_type == "checkin_failed" else "微博超话签到完成",
                            raw_content="",
                            account=str(r.get("account") or ""),
                            trigger=str(r.get("trigger") or "自动签到"),
                            total=int(r.get("total") or 0),
                            done_before=int(r.get("done_before") or 0),
                            success=int(r.get("success") or 0),
                            failed_count=int(r.get("failed_count") or 0),
                            failed_details=tuple(str(x) for x in (r.get("failed_details") or [])),
                        )
                    )
                    raw_ids_for_details.append(str(r.get("raw_id") or "") if ev_type == "checkin_failed" and not r.get("failed_details") else "")
            else:
                # 若面板没有 runs 列表，回退到按账号 last_checkin_at 变化触发
                for a in accounts:
                    name = str(a["account"])
                    cur_ts = str(a.get("last_checkin_at") or "")
                    if cur_ts and cur_ts != last_checkins.get(name, ""):
                        ev_type = "checkin_failed" if a.get("last_checkin_status") == "checkin_failed" else "checkin_success"
                        new_events.append(
                            ParsedEvent(
                                event_type=ev_type,
                                title="微博超话签到异常" if ev_type == "checkin_failed" else "微博超话签到完成",
                                raw_content="",
                                account=name,
                                trigger=str(a.get("last_trigger") or "自动签到"),
                                total=int(a.get("last_total") or 0),
                                done_before=int(a.get("last_done_before") or 0),
                                success=int(a.get("last_success") or 0),
                                failed_count=int(a.get("last_failed_count") or 0),
                                failed_details=tuple(str(x) for x in (a.get("last_failed_details") or [])),
                            )
                        )
                        raw_ids_for_details.append("")

            # 检测登录状态变为失效（仅在首次失效时告警，恢复正常后重置）
            for a in accounts:
                name = str(a["account"])
                if a.get("last_checkin_at"):
                    last_checkins[name] = str(a["last_checkin_at"])
                cur_login = str(a.get("last_login_status") or "")
                prev_login = last_logins.get(name, "")
                if cur_login == "login_expired" and prev_login != "login_expired":
                    new_events.append(
                        ParsedEvent(
                            event_type="login_expired",
                            title="微博登录已失效",
                            raw_content="",
                            account=name,
                            status_text=str(a.get("last_login_text") or "Cookie 登录已过期，请重新扫码登录"),
                        )
                    )
                    raw_ids_for_details.append("")
                if cur_login:
                    last_logins[name] = cur_login

            self.poll_state = {
                "initialized": True,
                "seen_run_ids": seen_ids[-500:],
                "account_last_checkin": last_checkins,
                "account_last_login": last_logins,
            }
            self._save_locked()
            return new_events, raw_ids_for_details

    def is_ai_caller_allowed(self, group_id: str = "", user_id: str = "") -> bool:
        with self._lock:
            if self.settings.get("ai_query_mode", "all") != "allowlist":
                return True
            gid = str(group_id or "").strip()
            uid = str(user_id or "").strip()
            if gid and gid in self.settings.get("ai_allowed_groups", []):
                return True
            if uid and uid in self.settings.get("ai_allowed_users", []):
                return True
            return False

    def query_for_ai(
        self,
        *,
        action: str = "overview",
        account: str = "",
        limit: int = 10,
        now: datetime | None = None,
        live_panel: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        current = now or now_shanghai()
        today_iso = current.date().isoformat()
        limit = max(1, min(int(limit or 10), 30))
        live_ok = isinstance(live_panel, dict) and bool(live_panel.get("connected"))
        live_stats = (live_panel.get("stats") or {}) if live_ok else {}
        live_logs = (live_panel.get("logs") or []) if live_ok else []
        accounts = self.list_accounts_snapshot(now=current, live_panel=live_panel)
        history = self.list_history(limit=80)
        q_acc = account.strip().casefold()

        if q_acc:
            accounts = [
                a for a in accounts
                if q_acc in str(a.get("account", "")).casefold()
                or q_acc in str(a.get("remark", "")).casefold()
            ]

        def filter_events(predicate) -> list[dict[str, Any]]:
            matched: list[dict[str, Any]] = []
            for row in history:
                for ev in row.get("events") or []:
                    if q_acc and q_acc not in str(ev.get("account", "")).casefold():
                        continue
                    if predicate(ev):
                        matched.append({"time": row.get("time", ""), **ev})
                        if len(matched) >= limit:
                            return matched
            return matched

        if action == "failures":
            events = filter_events(lambda e: e.get("event_type") in {"checkin_failed", "login_expired"})
            live_issues = [
                a for a in accounts
                if a.get("last_login_status") == "login_expired" or int(a.get("last_failed_count") or 0) > 0
            ]
            lines = [f"微博签到/登录异常记录（当前日期 {today_iso}）："]
            if live_issues:
                lines.append("当前面板实时异常：")
                for a in live_issues:
                    detail_parts = []
                    if a.get("last_login_status") == "login_expired":
                        detail_parts.append("登录已过期，需重新扫码")
                    if a.get("last_failed_details"):
                        detail_parts.append("失败超话：" + "；".join(a["last_failed_details"][:5]))
                    elif int(a.get("last_failed_count") or 0) > 0:
                        detail_parts.append(f"失败 {a.get('last_failed_count')} 个")
                    lines.append(f"- {a['account']}｜" + "｜".join(detail_parts))
            if events:
                lines.append(f"历史异常推送（最近 {len(events)} 条）：")
                for ev in events:
                    who = ev.get("account") or "未知账号"
                    label = ev.get("event_label") or ev.get("event_type")
                    detail = "；".join(ev.get("failed_details") or []) or ev.get("status_text") or ""
                    lines.append(
                        f"- [{ev['time']}] {who}｜{label}"
                        + (f"｜成功{ev.get('success',0)}/失败{ev.get('failed_count',0)}" if ev.get("event_type") == "checkin_failed" else "")
                        + (f"｜{detail}" if detail else "")
                    )
            if not live_issues and not events:
                lines.append("目前所有账号均无签到失败或登录失效记录。")
            return {"ok": True, "today": today_iso, "live_connected": live_ok, "live_issues": live_issues, "records": events, "summary": "\n".join(lines)}

        if action == "streaks":
            lines = [f"微博超话连签统计（{today_iso}）："]
            if not accounts:
                lines.append("暂无微博账号。")
            for a in accounts:
                today_tag = "今日已签" if a.get("checked_in_today") else "今日未签"
                lines.append(
                    f"- {a['account']}：连续 {a.get('streak_days', 0)} 天（累计 {a.get('total_checkin_days', 0)} 天）｜{today_tag}"
                )
            return {"ok": True, "today": today_iso, "live_connected": live_ok, "accounts": accounts, "summary": "\n".join(lines)}

        if action == "history":
            events = filter_events(lambda e: e.get("event_type") != "test")
            lines = [f"最近微博签到/检测记录："]
            if events:
                for ev in events:
                    who = ev.get("account") or "未知账号"
                    label = ev.get("event_label") or ev.get("event_type")
                    extra = ""
                    if ev.get("event_type") in {"checkin_success", "checkin_failed"}:
                        extra = f"（共{ev.get('total',0)}｜新签{ev.get('success',0)}｜已签{ev.get('done_before',0)}｜失败{ev.get('failed_count',0)}）"
                        if ev.get("failed_details"):
                            extra += " 失败：" + "；".join(ev["failed_details"][:4])
                    elif ev.get("status_text"):
                        extra = "：" + str(ev["status_text"])
                    lines.append(f"- [{ev['time']}] {who}｜{label}{extra}")
            if live_logs:
                lines.append("面板实时日志：")
                for lg in live_logs[: min(limit, 10)]:
                    if q_acc and q_acc not in str(lg.get("msg", "")).casefold():
                        continue
                    lines.append(f"- [{lg.get('time', '')}] {lg.get('msg', '')}")
            if not events and not live_logs:
                lines.append("暂无记录。")
            return {"ok": True, "today": today_iso, "live_connected": live_ok, "records": events, "panel_logs": live_logs, "summary": "\n".join(lines)}

        # overview 或 account
        recent = filter_events(lambda e: e.get("event_type") != "test")[: min(limit, 8)]
        source_tag = "实时直连微博面板" if live_ok else "本地推送记录"
        lines = [f"微博超话签到总览（北京时间 {current.strftime('%Y-%m-%d %H:%M')}，数据源：{source_tag}）："]
        if live_ok and live_stats:
            next_c = live_stats.get("next_check") or ""
            lines.append(
                f"面板统计：共 {live_stats.get('accounts', len(accounts))} 个账号，"
                f"今日已签 {live_stats.get('checked_today', 0)} 个，"
                f"今日已签超话 {live_stats.get('today_success', 0)} 个，失败 {live_stats.get('today_failed', 0)} 个，"
                f"登录过期 {live_stats.get('expired', 0)} 个"
                + (f"，下次检测 {next_c}" if next_c else "")
            )
        if not accounts:
            lines.append("微博面板里目前还没有添加任何微博账号（请先在 wb.thpvip.com 扫码添加账号）。")
        else:
            for a in accounts:
                today_tag = "今日已签" if a.get("checked_in_today") else "今日未签"
                c_status = EVENT_LABELS.get(a.get("last_checkin_status", ""), "未签到")
                l_status = EVENT_LABELS.get(a.get("last_login_status", ""), "未检测")
                part = (
                    f"- {a['account']}：{today_tag}｜最近签到：{c_status}"
                    f"（{a.get('last_checkin_at') or '无'}，共{a.get('last_total', 0)}/新签{a.get('last_success', 0)}/已签{a.get('last_done_before', 0)}/失败{a.get('last_failed_count', 0)}）"
                    f"｜连签 {a.get('streak_days', 0)} 天（累计 {a.get('total_checkin_days', 0)} 天）"
                    f"｜登录：{l_status}"
                )
                if a.get("last_failed_details"):
                    part += "｜失败明细：" + "；".join(a["last_failed_details"][:5])
                if a.get("last_login_status") == "login_expired" and a.get("last_login_text"):
                    part += f"（{a['last_login_text']}）"
                lines.append(part)
        if live_logs:
            lines.append("面板最新日志：")
            for lg in live_logs[:5]:
                lines.append(f"  • [{lg.get('time', '')}] {lg.get('msg', '')}")
        elif recent:
            lines.append("最近动态：")
            for ev in recent[:5]:
                who = ev.get("account") or "系统"
                lines.append(f"  • [{ev['time']}] {who} - {ev.get('event_label', ev.get('event_type'))}")
        return {
            "ok": True,
            "today": today_iso,
            "live_connected": live_ok,
            "panel_url": self.settings.get("panel_url", ""),
            "accounts": accounts,
            "recent": recent,
            "summary": "\n".join(lines),
        }
