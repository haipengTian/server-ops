"""将结构化微博签到事件格式化为美观清晰的 QQ 群/私聊文本消息。"""

from datetime import datetime, timedelta, timezone

from .parser import ParsedEvent


DIVIDER = "━━━━━━━━━━━━━━"
SHANGHAI = timezone(timedelta(hours=8))


def _now_label(now: datetime | None = None) -> str:
    current = now or datetime.now(SHANGHAI)
    return current.strftime("%m-%d %H:%M")


def _clean_panel_url(panel_url: str) -> str:
    return panel_url.strip().rstrip("/")


def _streak_text(event: ParsedEvent, *, compact: bool = False) -> str:
    if event.streak_days <= 0:
        return ""
    if compact:
        if event.total_checkin_days > event.streak_days:
            return f"🔥 连签 {event.streak_days} 天（累计 {event.total_checkin_days} 天）"
        return f"🔥 连签 {event.streak_days} 天"
    if event.total_checkin_days > event.streak_days:
        return f"🔥 连续签到：第 {event.streak_days} 天（累计 {event.total_checkin_days} 天）"
    return f"🔥 连续签到：第 {event.streak_days} 天"


def _format_checkin(event: ParsedEvent, *, style: str, panel_url: str, time_str: str) -> str:
    account = event.account or "未命名账号"
    trigger_part = f"（{event.trigger}）" if event.trigger else ""
    is_failed = event.event_type == "checkin_failed"
    completed = event.done_before + event.success

    if style == "compact":
        icon = "⚠️" if is_failed else "✨"
        header = f"{icon} 微博签到{'异常' if is_failed else '完成'}｜{account}"
        streak_part = _streak_text(event, compact=True)
        time_line = f"时间：{time_str}{trigger_part}" + (f"｜{streak_part}" if streak_part else "")
        lines = [
            header,
            time_line,
            f"结果：共 {event.total} 个｜新签 {event.success}｜已签 {event.done_before}｜失败 {event.failed_count}",
        ]
        if event.failed_details:
            lines.append("失败：" + "；".join(event.failed_details[:5]))
        if is_failed and panel_url:
            lines.append(f"面板：{panel_url}")
        return "\n".join(lines)

    streak_line = _streak_text(event, compact=False)
    if is_failed:
        lines = [
            "⚠️ 微博超话签到异常",
            DIVIDER,
            f"👤 账号：{account}",
            f"🕒 时间：{time_str}{trigger_part}",
        ]
        if streak_line:
            lines.append(streak_line)
        lines.extend(
            [
                f"📊 进度：共 {event.total} 个超话（完成 {completed} / {event.total}）",
                f"  ✅ 本次新签：{event.success} 个",
                f"  📌 之前已签：{event.done_before} 个",
                f"  ❌ 本次失败：{event.failed_count} 个",
            ]
        )
        if event.failed_details:
            lines.append("")
            lines.append("📋 失败明细：")
            for detail in event.failed_details[:8]:
                lines.append(f"  • {detail}")
            if len(event.failed_details) > 8:
                lines.append(f"  • 其余 {len(event.failed_details) - 8} 项请在面板查看")
        if panel_url:
            lines.extend([DIVIDER, f"🔗 面板：{panel_url}"])
        return "\n".join(lines)

    progress_note = " · 全部完成" if event.total > 0 and completed >= event.total else ""
    lines = [
        "✨ 微博超话签到完成",
        DIVIDER,
        f"👤 账号：{account}",
        f"🕒 时间：{time_str}{trigger_part}",
    ]
    if streak_line:
        lines.append(streak_line)
    lines.extend(
        [
            f"📊 进度：共 {event.total} 个超话{progress_note}",
            f"  ✅ 本次新签：{event.success} 个",
            f"  📌 之前已签：{event.done_before} 个",
            f"  ❌ 本次失败：{event.failed_count} 个",
        ]
    )
    return "\n".join(lines)


def _format_single_login_expired(event: ParsedEvent, *, style: str, panel_url: str, time_str: str) -> str:
    account = event.account or "未命名账号"
    detail = event.status_text or "Cookie 登录已过期，请重新扫码登录"

    if style == "compact":
        lines = [
            f"🚨 微博登录已失效｜{account}",
            f"时间：{time_str}",
            f"说明：{detail}",
        ]
        if event.streak_days > 0:
            lines.append(f"🔥 当前已连签 {event.streak_days} 天，请尽快扫码避免断签")
        if panel_url:
            lines.append(f"扫码地址：{panel_url}")
        return "\n".join(lines)

    lines = [
        "🚨 微博登录已失效",
        DIVIDER,
        f"👤 账号：{account}",
        f"🕒 时间：{time_str}",
        f"❗ 说明：{detail}",
    ]
    if event.streak_days > 0:
        lines.append(f"🔥 提醒：当前已连签 {event.streak_days} 天，请尽快重新扫码避免断签")
    if panel_url:
        lines.append(f"👉 重新扫码：{panel_url}")
    return "\n".join(lines)


def _format_single_login_ok(event: ParsedEvent, *, style: str, time_str: str) -> str:
    account = event.account or "未命名账号"
    detail = event.status_text or "登录状态正常"
    if style == "compact":
        return f"✅ 微博登录恢复正常｜{account}\n时间：{time_str}\n说明：{detail}"
    return "\n".join(
        [
            "✅ 微博登录状态正常",
            DIVIDER,
            f"👤 账号：{account}",
            f"🕒 时间：{time_str}",
            f"📌 状态：{detail}",
        ]
    )


def _format_monitor_batch(events: list[ParsedEvent], *, style: str, panel_url: str, time_str: str) -> str:
    has_expired = any(item.event_type == "login_expired" for item in events)
    next_check = next((item.next_check for item in events if item.next_check), "")
    header = "🚨 微博登录检测异常" if has_expired else "✅ 微博登录状态正常"

    if style == "compact":
        lines = [f"{header}（{time_str}）"]
        for item in events:
            icon = "🚨" if item.event_type == "login_expired" else "✅"
            who = item.account or "未知账号"
            streak_suffix = f"（已连签 {item.streak_days} 天）" if item.streak_days > 0 else ""
            lines.append(f"{icon} {who}：{item.status_text or '状态未知'}{streak_suffix}")
        if next_check:
            lines.append(f"下次检测：{next_check}")
        if has_expired and panel_url:
            lines.append(f"重新扫码：{panel_url}")
        return "\n".join(lines)

    lines = [header, DIVIDER, f"🕒 时间：{time_str}"]
    for item in events:
        icon = "🚨" if item.event_type == "login_expired" else "✅"
        who = item.account or "未知账号"
        streak_suffix = f"（已连签 {item.streak_days} 天）" if item.streak_days > 0 else ""
        lines.append(f"  {icon} {who}：{item.status_text or '状态未知'}{streak_suffix}")
    if next_check:
        lines.append(f"⏰ 下次检测：{next_check}")
    if has_expired and panel_url:
        lines.extend([DIVIDER, f"👉 重新扫码：{panel_url}"])
    return "\n".join(lines)


def _format_test(*, style: str, time_str: str) -> str:
    if style == "compact":
        return f"🔔 微博签到推送测试成功（{time_str}）\nDSH-QQ 已收到面板测试推送，QQ 通道可用。"
    return "\n".join(
        [
            "🔔 微博签到推送连通测试",
            DIVIDER,
            f"🕒 时间：{time_str}",
            "✅ DSH-QQ 已收到微博签到面板的测试推送，当前 QQ 推送通道配置成功！",
        ]
    )


def _format_unknown(event: ParsedEvent, *, style: str, time_str: str) -> str:
    body = event.raw_content.strip()[:1200]
    if style == "compact":
        return f"📢 {event.title}（{time_str}）\n{body}".strip()
    lines = [f"📢 {event.title}", DIVIDER, f"🕒 时间：{time_str}"]
    if body:
        lines.append(body)
    return "\n".join(lines)


def format_events(
    events: list[ParsedEvent],
    *,
    style: str = "card",
    panel_url: str = "https://wb.thpvip.com",
    now: datetime | None = None,
) -> str:
    """将命中同一目标的一个或多个事件排版成一条可读 QQ 消息。"""
    if not events:
        return ""
    clean_url = _clean_panel_url(panel_url)
    time_str = _now_label(now)
    normalized_style = "compact" if style == "compact" else "card"

    if all(item.source_kind == "monitor" for item in events):
        return _format_monitor_batch(events, style=normalized_style, panel_url=clean_url, time_str=time_str)

    blocks: list[str] = []
    for event in events:
        if event.event_type in {"checkin_success", "checkin_failed"}:
            blocks.append(_format_checkin(event, style=normalized_style, panel_url=clean_url, time_str=time_str))
        elif event.event_type == "login_expired":
            blocks.append(
                _format_single_login_expired(event, style=normalized_style, panel_url=clean_url, time_str=time_str)
            )
        elif event.event_type == "login_ok":
            blocks.append(_format_single_login_ok(event, style=normalized_style, time_str=time_str))
        elif event.event_type == "test":
            blocks.append(_format_test(style=normalized_style, time_str=time_str))
        else:
            blocks.append(_format_unknown(event, style=normalized_style, time_str=time_str))
    return "\n\n".join(blocks)
