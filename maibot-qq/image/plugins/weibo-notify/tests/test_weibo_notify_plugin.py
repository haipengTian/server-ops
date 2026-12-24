"""End-to-end async tests for WeiboNotifyPlugin inside the pinned MaiBot SDK runtime."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
import importlib.util
import logging
import socket
import sys

import aiohttp
import pytest


ROOT = Path(__file__).resolve().parents[1]
GROUP_A = "900000001"
GROUP_B = "900000002"
USER_ADMIN = "100000001"
BOT_QQ = "3217664079"


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _load_plugin_module():
    spec = importlib.util.spec_from_file_location(
        "weibo_notify_under_test",
        ROOT / "plugin.py",
        submodule_search_locations=[str(ROOT)],
    )
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture
async def plugin(tmp_path):
    module = _load_plugin_module()
    inst = module.WeiboNotifyPlugin()
    cfg = inst.build_default_config()
    cfg["webhook"]["host"] = "127.0.0.1"
    cfg["webhook"]["port"] = _free_port()
    cfg["webhook"]["secret"] = "test-secret-token"
    cfg["format"]["panel_url"] = "https://wb.thpvip.xyz"
    inst.set_plugin_config(cfg)

    streams = [
        {"session_id": "stream-group-a", "platform": "qq", "group_id": GROUP_A, "user_id": "", "account_id": BOT_QQ},
        {"session_id": "stream-admin", "platform": "qq", "group_id": "", "user_id": USER_ADMIN, "account_id": BOT_QQ},
    ]

    async def open_session(capability, **kwargs):
        assert capability == "chat.open_session"
        if kwargs.get("chat_type") == "group":
            return {"success": True, "session_id": f"opened-group-{kwargs['group_id']}"}
        return {"success": True, "session_id": f"opened-private-{kwargs['user_id']}"}

    ctx = SimpleNamespace(
        paths=SimpleNamespace(data_dir=tmp_path),
        chat=SimpleNamespace(get_all_streams=AsyncMock(return_value=streams)),
        call_capability=AsyncMock(side_effect=open_session),
        send=SimpleNamespace(text=AsyncMock(return_value={"sent": True, "message_id": "m1"})),
        logger=logging.getLogger("weibo-notify-test"),
    )
    inst._set_context(ctx)
    await inst.on_load()
    try:
        yield inst
    finally:
        await inst.on_unload()


@pytest.mark.asyncio
async def test_webhook_auth_and_health(plugin):
    base = f"http://127.0.0.1:{plugin.config.webhook.port}"
    async with aiohttp.ClientSession() as session:
        async with session.get(f"{base}/health") as resp:
            assert resp.status == 200
            data = await resp.json()
            assert data["ok"] is True
            assert data["configured"] is True

        payload = {"msgtype": "text", "text": {"content": "微博签到面板·测试推送\n测试"}}
        async with session.post(f"{base}/webhook/wecom", json=payload) as resp:
            assert resp.status == 401
        async with session.post(f"{base}/webhook/wecom?token=wrong", json=payload) as resp:
            assert resp.status == 401
        async with session.post(f"{base}/webhook/wecom?token=test-secret-token", json=payload) as resp:
            assert resp.status == 200
            body = await resp.json()
            assert body["errcode"] == 0
            assert body["skipped"] is True


@pytest.mark.asyncio
async def test_per_account_and_event_routing_over_wecom_webhook(plugin):
    # 小明签到结果发群A，登录失效发管理员私聊；小红签到结果发群B（不存在于初始 streams，测试 open_session）
    r1 = await plugin.weibo_add_rule(account="小明", event="checkin", target_type="group", target_id=GROUP_A, note="主群")
    r2 = await plugin.weibo_add_rule(account="*", event="login_expired", target_type="private", target_id=USER_ADMIN)
    r3 = await plugin.weibo_add_rule(account="小红", event="checkin_success", target_type="group", target_id=GROUP_B)
    assert r1["success"] and r2["success"] and r3["success"]

    base = f"http://127.0.0.1:{plugin.config.webhook.port}"
    checkin_payload = {
        "msgtype": "text",
        "text": {
            "content": (
                "微博超话签到: 共12 成功10 失败0\n"
                "账号: 小明\n触发方式: 定时\n\n"
                "签到结果: 共 12 个超话\n"
                "├ 之前已签: 2 个\n"
                "├ 本次成功: 10 个\n"
                "└ 本次失败: 0 个"
            )
        },
    }
    async with aiohttp.ClientSession() as session:
        async with session.post(f"{base}/webhook/wecom?token=test-secret-token", json=checkin_payload) as resp:
            assert resp.status == 200
            assert (await resp.json())["errcode"] == 0

    assert plugin.ctx.send.text.await_count == 1
    sent_text, stream_id = plugin.ctx.send.text.await_args_list[0].args
    assert stream_id == "stream-group-a"
    assert "✨ 微博超话签到完成" in sent_text
    assert "小明" in sent_text
    assert "🔥 连续签到：第 1 天" in sent_text
    assert "本次新签：10 个" in sent_text
    assert plugin.ctx.send.text.await_args_list[0].kwargs["sync_to_maisaka_history"] is False

    # 手动校准小红上线前已连续签到 20 天（今日未包含），今日签到后应显示第 21 天
    cal = await plugin.weibo_set_streak(streak_account="小红", streak_days=20, already_checked_today=False)
    assert cal["success"] is True

    # 小红签到成功 -> 触发 open_session 打开群B
    red_payload = {
        "msgtype": "text",
        "text": {
            "content": (
                "微博超话签到: 共5 成功5 失败0\n"
                "账号: 小红\n触发方式: 手动\n\n"
                "签到结果: 共 5 个超话\n"
                "├ 之前已签: 0 个\n"
                "├ 本次成功: 5 个\n"
                "└ 本次失败: 0 个"
            )
        },
    }
    async with aiohttp.ClientSession() as session:
        async with session.post(
            f"{base}/webhook/wecom",
            headers={"Authorization": "Bearer test-secret-token"},
            json=red_payload,
        ) as resp:
            assert resp.status == 200
            assert (await resp.json())["errcode"] == 0

    assert plugin.ctx.send.text.await_count == 2
    red_text, stream_id_b = plugin.ctx.send.text.await_args_list[1].args
    assert stream_id_b == f"opened-group-{GROUP_B}"
    assert "🔥 连续签到：第 21 天" in red_text
    plugin.ctx.call_capability.assert_awaited_once()

    # 多账号例行检测：小明正常（未配 login_ok 路由），小红过期（命中管理员私聊，并附带已连签 21 天）
    monitor_payload = {
        "msgtype": "text",
        "text": {
            "content": (
                "微博登录检测: 1/2 正常\n"
                "检测结果: 共 2 个账号\n"
                "├ 小明: 正常\n"
                "└ 小红: 已过期, 请重新扫码登录\n\n"
                "下次检测: 今天 20:00"
            )
        },
    }
    async with aiohttp.ClientSession() as session:
        async with session.post(f"{base}/webhook/wecom?token=test-secret-token", json=monitor_payload) as resp:
            assert resp.status == 200
            assert (await resp.json())["errcode"] == 0

    assert plugin.ctx.send.text.await_count == 3
    expired_text, admin_stream = plugin.ctx.send.text.await_args_list[2].args
    assert admin_stream == "stream-admin"
    assert "小红" in expired_text
    assert "已连签 21 天" in expired_text
    assert "小明" not in expired_text
    assert "https://wb.thpvip.xyz" in expired_text


@pytest.mark.asyncio
async def test_webui_rule_lifecycle_and_delivery_failure_surfaces_errcode(plugin):
    added = await plugin.weibo_add_rule(account="*", event="all", target_type="group", target_id=GROUP_A)
    rule_id = added["rule_id"]

    # 模拟发送失败，确认返回非零 errcode 让微博面板记录推送失败
    plugin.ctx.send.text.return_value = {"sent": False, "error": "QQ离线"}
    base = f"http://127.0.0.1:{plugin.config.webhook.port}"
    async with aiohttp.ClientSession() as session:
        async with session.post(
            f"{base}/webhook/wecom?token=test-secret-token",
            json={"msgtype": "text", "text": {"content": "微博签到面板·测试推送\n测试"}},
        ) as resp:
            assert resp.status == 502
            body = await resp.json()
            assert body["errcode"] == 502

    # 停用规则后不再投递
    toggled = await plugin.weibo_toggle_rule(rule_id)
    assert toggled == {"success": True, "enabled": False}
    status = await plugin.weibo_notify_status()
    assert status["rule_count"] == 1
    assert status["enabled_rule_count"] == 0
    assert len(status["known_chats"]) == 2
    assert len(status["history"]) == 1

    # 预览排版不触发发送
    before_calls = plugin.ctx.send.text.await_count
    preview = await plugin.weibo_preview_sample("checkin_failed", "小测试")
    assert preview["success"] is True
    assert "失败明细" in preview["preview_text"]
    assert plugin.ctx.send.text.await_count == before_calls

    deleted = await plugin.weibo_delete_rule(rule_id)
    assert deleted["success"] is True
    assert (await plugin.weibo_notify_status())["rule_count"] == 0


@pytest.mark.asyncio
async def test_empty_secret_rejects_requests(plugin):
    cfg = plugin.build_default_config()
    cfg["webhook"]["host"] = "127.0.0.1"
    cfg["webhook"]["port"] = plugin.config.webhook.port
    cfg["webhook"]["secret"] = ""
    await plugin.on_config_update(cfg)

    base = f"http://127.0.0.1:{plugin.config.webhook.port}"
    async with aiohttp.ClientSession() as session:
        async with session.post(
            f"{base}/webhook/wecom?token=anything",
            json={"msgtype": "text", "text": {"content": "微博签到面板·测试推送\n测试"}},
        ) as resp:
            assert resp.status == 503
            assert (await resp.json())["errcode"] == 503
