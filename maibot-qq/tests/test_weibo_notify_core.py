"""Host-independent unit tests for weibo-notify parsing, formatting, routing, and declarations."""

from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
import importlib.util
import json
from pathlib import Path
import sys
import unittest


PLUGIN_ROOT = Path(__file__).resolve().parents[1] / "image/plugins/weibo-notify"


def _load_submodule(pkg_name: str, mod_name: str):
    pkg = sys.modules.get(pkg_name)
    if pkg is None:
        pkg = importlib.util.module_from_spec(
            importlib.util.spec_from_loader(pkg_name, loader=None, is_package=True)
        )
        pkg.__path__ = [str(PLUGIN_ROOT)]
        sys.modules[pkg_name] = pkg
    full = f"{pkg_name}.{mod_name}"
    if full in sys.modules:
        return sys.modules[full]
    spec = importlib.util.spec_from_file_location(full, PLUGIN_ROOT / f"{mod_name}.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[full] = module
    spec.loader.exec_module(module)
    return module


parser_mod = _load_submodule("weibo_notify_core", "parser")
formatter_mod = _load_submodule("weibo_notify_core", "formatter")
routing_mod = _load_submodule("weibo_notify_core", "routing")
streak_mod = _load_submodule("weibo_notify_core", "streak")

FIXED_NOW = datetime(2026, 11, 26, 8, 0, tzinfo=timezone(timedelta(hours=8)))


class WeiboNotifyCoreTests(unittest.TestCase):
    def test_parse_and_format_checkin_success_card_and_compact(self):
        payload = {
            "msgtype": "text",
            "text": {
                "content": (
                    "微博超话签到: 共12 成功10 失败0\n"
                    "账号: 小明同学\n触发方式: 定时\n\n"
                    "签到结果: 共 12 个超话\n"
                    "├ 之前已签: 2 个\n"
                    "├ 本次成功: 10 个\n"
                    "└ 本次失败: 0 个"
                )
            },
        }
        events = parser_mod.parse_webhook_payload(payload)
        self.assertEqual(len(events), 1)
        ev = events[0]
        self.assertEqual(ev.event_type, "checkin_success")
        self.assertEqual(ev.account, "小明同学")
        self.assertEqual((ev.total, ev.done_before, ev.success, ev.failed_count), (12, 2, 10, 0))

        card = formatter_mod.format_events(events, style="card", now=FIXED_NOW)
        self.assertIn("✨ 微博超话签到完成", card)
        self.assertIn("👤 账号：小明同学", card)
        self.assertIn("11-26 08:00（定时）", card)
        self.assertIn("全部完成", card)

        compact = formatter_mod.format_events(events, style="compact", now=FIXED_NOW)
        self.assertIn("✨ 微博签到完成｜小明同学", compact)
        self.assertIn("新签 10｜已签 2｜失败 0", compact)

    def test_parse_and_format_checkin_failure_includes_details_and_panel_url(self):
        payload = {
            "msgtype": "text",
            "text": {
                "content": (
                    "微博超话签到: 共10 成功8 失败2\n"
                    "账号: 小红\n触发方式: 手动\n\n"
                    "签到结果: 共 10 个超话\n"
                    "├ 之前已签: 0 个\n"
                    "├ 本次成功: 8 个\n"
                    "└ 本次失败: 2 个\n\n"
                    "失败明细:\n"
                    "- 超话甲: 接口超时\n"
                    "- 超话乙: 请求频繁"
                )
            },
        }
        events = parser_mod.parse_webhook_payload(payload)
        self.assertEqual(events[0].event_type, "checkin_failed")
        self.assertEqual(events[0].failed_details, ("超话甲: 接口超时", "超话乙: 请求频繁"))

        rendered = formatter_mod.format_events(events, style="card", panel_url="https://wb.thpvip.xyz", now=FIXED_NOW)
        self.assertIn("⚠️ 微博超话签到异常", rendered)
        self.assertIn("• 超话甲: 接口超时", rendered)
        self.assertIn("https://wb.thpvip.xyz", rendered)

    def test_monitor_summary_splits_per_account_and_merges_per_target(self):
        payload = {
            "msgtype": "text",
            "text": {
                "content": (
                    "微博登录检测: 1/3 正常\n"
                    "检测结果: 共 3 个账号\n"
                    "├ 小明: 正常\n"
                    "├ 小红: 已过期, 请重新扫码登录\n"
                    "└ 小蓝: 检测异常 (timeout)\n\n"
                    "下次检测: 今天 14:00"
                )
            },
        }
        events = parser_mod.parse_webhook_payload(payload)
        self.assertEqual(
            [(e.account, e.event_type) for e in events],
            [("小明", "login_ok"), ("小红", "login_expired"), ("小蓝", "login_expired")],
        )

        rules = [
            routing_mod.RouteRule("r1", "*", "login_expired", "private", "100000001"),
            routing_mod.RouteRule("r2", "小明, 小红", "login_expired", "group", "900000001"),
            routing_mod.RouteRule("r3", "小明", "login_ok", "group", "900000002"),
        ]
        deliveries = routing_mod.resolve_deliveries(events, rules)

        admin = routing_mod.Target("private", "100000001")
        group1 = routing_mod.Target("group", "900000001")
        group2 = routing_mod.Target("group", "900000002")

        self.assertEqual([e.account for e in deliveries[admin]], ["小红", "小蓝"])
        self.assertEqual([e.account for e in deliveries[group1]], ["小红"])
        self.assertEqual([e.account for e in deliveries[group2]], ["小明"])

        admin_msg = formatter_mod.format_events(deliveries[admin], style="card", now=FIXED_NOW)
        self.assertIn("🚨 微博登录检测异常", admin_msg)
        self.assertIn("小红", admin_msg)
        self.assertIn("小蓝", admin_msg)
        self.assertNotIn("小明", admin_msg)
        self.assertIn("今天 14:00", admin_msg)

    def test_single_login_expired_and_default_targets(self):
        payload = {
            "msgtype": "text",
            "text": {"content": "微博签到·登录过期\n账号【小刚】登录已过期，请打开签到面板重新扫码登录"},
        }
        events = parser_mod.parse_webhook_payload(payload)
        self.assertEqual(events[0].event_type, "login_expired")
        self.assertEqual(events[0].account, "小刚")

        defaults = {
            "login_expired": routing_mod.parse_target_list("private:100000009, 群:88888888, bad-entry"),
        }
        deliveries = routing_mod.resolve_deliveries(events, [], defaults)
        self.assertEqual(
            list(deliveries.keys()),
            [routing_mod.Target("private", "100000009"), routing_mod.Target("group", "88888888")],
        )

    def test_streak_tracking_idempotency_reset_calibration_and_formatting(self):
        streaks = {}
        day1 = date(2026, 11, 20)
        r1, changed1 = streak_mod.record_checkin(streaks, "小明", day1)
        self.assertTrue(changed1)
        self.assertEqual((r1.streak_days, r1.total_days), (1, 1))

        # 同一天重复签到不重复累加
        r1_dup, changed_dup = streak_mod.record_checkin(streaks, "小明", day1)
        self.assertFalse(changed_dup)
        self.assertEqual((r1_dup.streak_days, r1_dup.total_days), (1, 1))

        # 次日连续签到递增
        r2, _ = streak_mod.record_checkin(streaks, "小明", date(2026, 11, 21))
        self.assertEqual((r2.streak_days, r2.total_days), (2, 2))

        # 间隔两天断签重置连续天数，但累计天数继续增长
        r3, _ = streak_mod.record_checkin(streaks, "小明", date(2026, 11, 24))
        self.assertEqual((r3.streak_days, r3.total_days), (1, 3))

        # 手动校准（今日尚未签到）：今天签到后应自然变为 11 天
        streak_mod.calibrate_streak(streaks, "小红", 10, today=date(2026, 11, 26), already_checked_today=False)
        red, _ = streak_mod.record_checkin(streaks, "小红", date(2026, 11, 26))
        self.assertEqual((red.streak_days, red.total_days), (11, 11))

        # 排版中展示连续签到（及累计天数）与过期防断签提醒
        ev = replace(
            parser_mod.parse_webhook_payload(
                {
                    "title": "微博超话签到: 共12 成功12 失败0",
                    "content": "账号: 小明\n触发方式: 定时\n\n签到结果: 共 12 个超话\n├ 之前已签: 0 个\n├ 本次成功: 12 个\n└ 本次失败: 0 个",
                }
            )[0],
            streak_days=7,
            total_checkin_days=15,
        )
        card = formatter_mod.format_events([ev], style="card", now=FIXED_NOW)
        self.assertIn("🔥 连续签到：第 7 天（累计 15 天）", card)
        compact = formatter_mod.format_events([ev], style="compact", now=FIXED_NOW)
        self.assertIn("🔥 连签 7 天（累计 15 天）", compact)

        expired = replace(
            parser_mod.parse_webhook_payload(
                {"title": "微博签到·登录过期", "content": "账号【小红】登录已过期，请打开签到面板重新扫码登录"}
            )[0],
            streak_days=11,
            total_checkin_days=11,
        )
        expired_msg = formatter_mod.format_events([expired], style="card", now=FIXED_NOW)
        self.assertIn("当前已连签 11 天", expired_msg)

    def test_manifest_and_webui_json_basic_structure(self):
        manifest = json.loads((PLUGIN_ROOT / "_manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(manifest["id"], "haipengtian.weibo-notify")
        self.assertIn("send.text", manifest["capabilities"])
        self.assertIn("chat.open_session", manifest["capabilities"])

        webui = json.loads((PLUGIN_ROOT / "webui.json").read_text(encoding="utf-8"))
        self.assertEqual(webui["schema_version"], 2)
        page = webui["pages"][0]
        # Every dialog must be top-level and every button action declared.
        top_dialogs = {node["name"] for node in page["content"] if node.get("type") == "dialog"}
        self.assertEqual(top_dialogs, {"ruleDetailDialog", "historyDetailDialog"})


if __name__ == "__main__":
    unittest.main()
