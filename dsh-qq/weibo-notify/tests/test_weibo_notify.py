"""weibo-notify 核心逻辑测试：解析、路由、连签、排版、存储与 AI 查询权限。"""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from weibo_notify.formatter import format_events
from weibo_notify.parser import parse_webhook_payload
from weibo_notify.routing import resolve_deliveries
from weibo_notify.store import WeiboNotifyStore


SHANGHAI = timezone(timedelta(hours=8))


class TestWeiboNotify(unittest.TestCase):
    def test_parse_and_format_checkin_success_and_failure(self) -> None:
        ok_payload = {
            "msgtype": "text",
            "text": {
                "content": (
                    "微博超话签到完成\n"
                    "账号：糯糯大号\n"
                    "触发方式：定时签到\n"
                    "共 5 个超话，之前已签：1 个，本次成功：4 个，本次失败：0 个"
                )
            },
        }
        events = parse_webhook_payload(ok_payload)
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0].event_type, "checkin_success")
        self.assertEqual(events[0].account, "糯糯大号")
        self.assertEqual(events[0].success, 4)

        fail_payload = {
            "msgtype": "text",
            "text": {
                "content": (
                    "微博超话签到结果\n"
                    "账号：糯糯大号\n"
                    "触发方式：手动签到\n"
                    "共 5 个超话，之前已签：2 个，本次成功：2 个，本次失败：1 个\n"
                    "失败明细：\n"
                    "- 测试超话：接口超时"
                )
            },
        }
        fail_events = parse_webhook_payload(fail_payload)
        self.assertEqual(fail_events[0].event_type, "checkin_failed")
        self.assertEqual(fail_events[0].failed_count, 1)
        self.assertEqual(fail_events[0].failed_details, ("测试超话：接口超时",))

        rendered = format_events(fail_events, style="card", panel_url="https://wb.thpvip.com")
        self.assertIn("测试超话：接口超时", rendered)
        self.assertIn("https://wb.thpvip.com", rendered)

    def test_store_routes_streaks_and_ai_query(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = WeiboNotifyStore(tmp)
            rule = store.upsert_rule(
                {
                    "account": "*",
                    "event": "checkin",
                    "target_type": "group",
                    "target_id": "123456789",
                    "note": "朋友群",
                }
            )
            self.assertEqual(rule["target_id"], "123456789")

            day1 = datetime(2026, 12, 1, 8, 5, tzinfo=SHANGHAI)
            day2 = datetime(2026, 12, 2, 8, 5, tzinfo=SHANGHAI)

            ev1 = parse_webhook_payload(
                {
                    "title": "微博超话签到完成",
                    "content": "账号：测试号\n共 3 个超话\n之前已签：0 个\n本次成功：3 个\n本次失败：0 个",
                }
            )
            enriched1 = store.enrich_and_record_events(ev1, now=day1)
            self.assertEqual(enriched1[0].streak_days, 1)
            store.append_history(enriched1, [{"target": "QQ群:123456789", "ok": True}], now=day1)

            ev2 = parse_webhook_payload(
                {
                    "title": "微博超话签到完成",
                    "content": "账号：测试号\n共 3 个超话\n之前已签：0 个\n本次成功：2 个\n本次失败：1 个\n失败明细：\n- 小黑子超话：风控",
                }
            )
            enriched2 = store.enrich_and_record_events(ev2, now=day2)
            self.assertEqual(enriched2[0].streak_days, 2)
            deliveries = resolve_deliveries(enriched2, store.get_rule_objects())
            self.assertEqual(len(deliveries), 1)
            store.append_history(enriched2, [{"target": "QQ群:123456789", "ok": True}], now=day2)

            overview = store.query_for_ai(action="overview", now=day2)
            self.assertIn("测试号", overview["summary"])
            self.assertIn("连签 2 天", overview["summary"])
            self.assertIn("小黑子超话：风控", overview["summary"])

            failures = store.query_for_ai(action="failures", now=day2)
            self.assertEqual(len(failures["records"]), 1)
            self.assertIn("小黑子超话：风控", failures["summary"])

            # 权限测试：默认 all 允许；切 allowlist 后严格校验群号/QQ号
            self.assertTrue(store.is_ai_caller_allowed(group_id="999999", user_id="888888"))
            store.update_settings(
                {
                    "ai_query_mode": "allowlist",
                    "ai_allowed_groups": ["123456789"],
                    "ai_allowed_users": ["100001"],
                }
            )
            self.assertTrue(store.is_ai_caller_allowed(group_id="123456789", user_id="999999"))
            self.assertTrue(store.is_ai_caller_allowed(group_id="555555", user_id="100001"))
            self.assertFalse(store.is_ai_caller_allowed(group_id="555555", user_id="999999"))

    def test_live_panel_merge_without_webhook_history(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = WeiboNotifyStore(tmp)
            day = datetime(2026, 12, 2, 15, 30, tzinfo=SHANGHAI)
            live_panel = {
                "connected": True,
                "configured": True,
                "stats": {
                    "accounts": 1,
                    "checked_today": 1,
                    "today_success": 6,
                    "today_failed": 0,
                    "expired": 0,
                    "next_check": "2026-12-02 20:00",
                },
                "accounts": [
                    {
                        "account": "实时账号A",
                        "remark": "",
                        "uid": "12345",
                        "last_checkin_at": "2026-12-02 08:01:00",
                        "last_checkin_date": "2026-12-02",
                        "last_checkin_status": "checkin_success",
                        "last_trigger": "定时",
                        "last_total": 6,
                        "last_done_before": 0,
                        "last_success": 6,
                        "last_failed_count": 0,
                        "last_failed_details": [],
                        "last_login_at": "2026-12-02 14:00:00",
                        "last_login_status": "login_ok",
                        "last_login_text": "登录状态正常",
                    }
                ],
                "logs": [{"time": "2026-12-02 08:01:00", "level": "checkin", "msg": "账号【实时账号A】签到完成"}],
            }
            overview = store.query_for_ai(action="overview", now=day, live_panel=live_panel)
            self.assertTrue(overview["live_connected"])
            self.assertIn("实时直连微博面板", overview["summary"])
            self.assertIn("实时账号A", overview["summary"])
            self.assertIn("今日已签", overview["summary"])
            self.assertIn("新签6", overview["summary"])

    def test_panel_poll_seeds_baseline_and_detects_new_runs_idempotently(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = WeiboNotifyStore(tmp)
            baseline = {
                "connected": True,
                "accounts": [
                    {"account": "账号A", "last_checkin_at": "2026-12-02 09:00:00", "last_login_status": "login_ok"},
                ],
                "runs": [
                    {"run_id": "101", "raw_id": "101", "account": "账号A", "status": "success", "in_progress": False, "is_failed": False, "total": 5, "done_before": 0, "success": 5, "failed_count": 0, "failed_details": []},
                ],
            }
            # 1. 首次轮询建立基线，不补推旧记录
            evs0, _ = store.detect_new_panel_events(baseline)
            self.assertEqual(evs0, [])

            # 2. 进行中的任务先不推；完成后 + 账号过期立即触发推送
            next_snap = {
                "connected": True,
                "accounts": [
                    {"account": "账号A", "last_checkin_at": "2026-12-03 09:00:00", "last_login_status": "login_expired", "last_login_text": "Cookie过期"},
                ],
                "runs": [
                    {"run_id": "103", "raw_id": "103", "account": "账号B", "status": "running", "in_progress": True, "is_failed": False},
                    {"run_id": "102", "raw_id": "102", "account": "账号A", "status": "partial", "in_progress": False, "is_failed": True, "trigger": "定时", "total": 5, "done_before": 1, "success": 3, "failed_count": 1, "failed_details": []},
                    {"run_id": "101", "raw_id": "101", "account": "账号A", "status": "success", "in_progress": False, "is_failed": False, "total": 5, "done_before": 0, "success": 5, "failed_count": 0, "failed_details": []},
                ],
            }
            evs1, raw_ids1 = store.detect_new_panel_events(next_snap)
            self.assertEqual([e.event_type for e in evs1], ["checkin_failed", "login_expired"])
            self.assertEqual(raw_ids1, ["102", ""])

            # 3. 再次轮询同一快照完全幂等，不重复推送
            evs2, _ = store.detect_new_panel_events(next_snap)
            self.assertEqual(evs2, [])


if __name__ == "__main__":
    unittest.main()
