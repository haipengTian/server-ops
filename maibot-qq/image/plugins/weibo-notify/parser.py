"""解析微博超话签到面板（ranqingwen/weibo-chaohua-checkin）的 Webhook 推送内容。"""

from dataclasses import dataclass, field
import re
from typing import Any


EVENT_LABELS = {
    "checkin_success": "签到成功",
    "checkin_failed": "签到失败",
    "login_expired": "登录失效/异常",
    "login_ok": "登录检测正常",
    "test": "测试推送",
    "unknown": "其他通知",
}


@dataclass(frozen=True)
class ParsedEvent:
    event_type: str  # checkin_success | checkin_failed | login_expired | login_ok | test | unknown
    title: str
    raw_content: str
    account: str = ""
    trigger: str = ""
    total: int = 0
    done_before: int = 0
    success: int = 0
    failed_count: int = 0
    failed_details: tuple[str, ...] = field(default_factory=tuple)
    status_text: str = ""
    next_check: str = ""
    source_kind: str = "single"  # single | monitor
    streak_days: int = 0
    total_checkin_days: int = 0


def extract_title_and_body(payload: dict[str, Any]) -> tuple[str, str]:
    """兼容企业微信 Webhook（msgtype=text）与直接 {title, content} JSON。"""
    if isinstance(payload.get("text"), dict) and isinstance(payload["text"].get("content"), str):
        full = payload["text"]["content"].replace("\r\n", "\n").strip()
        lines = full.split("\n", 1)
        title = lines[0].strip()
        body = lines[1].strip() if len(lines) > 1 else ""
        return title, body
    if isinstance(payload.get("title"), str) or isinstance(payload.get("content"), str):
        title = str(payload.get("title") or "").replace("\r\n", "\n").strip()
        body = str(payload.get("content") or "").replace("\r\n", "\n").strip()
        return title, body
    raise ValueError("不支持的 Webhook 请求格式，需要 text.content 或 title/content 字段")


def _int_match(pattern: str, text: str, default: int = 0) -> int:
    match = re.search(pattern, text)
    return int(match.group(1)) if match else default


def _parse_checkin(title: str, body: str) -> ParsedEvent:
    account_match = re.search(r"(?:^|\n)账号[:：]\s*(.+)", body)
    trigger_match = re.search(r"(?:^|\n)触发方式[:：]\s*(.+)", body)
    account = account_match.group(1).strip() if account_match else ""
    trigger = trigger_match.group(1).strip() if trigger_match else ""

    total = _int_match(r"共\s*(\d+)\s*个超话", body, _int_match(r"共\s*(\d+)", title))
    done_before = _int_match(r"之前已签[:：]\s*(\d+)\s*个", body)
    success = _int_match(r"本次成功[:：]\s*(\d+)\s*个", body, _int_match(r"成功\s*(\d+)", title))
    failed_count = _int_match(r"本次失败[:：]\s*(\d+)\s*个", body, _int_match(r"失败\s*(\d+)", title))

    failed_details: list[str] = []
    if "失败明细" in body:
        after = body.split("失败明细", 1)[1]
        for line in after.splitlines():
            cleaned = line.strip()
            if cleaned.startswith("- "):
                failed_details.append(cleaned[2:].strip())
            elif cleaned.startswith("• "):
                failed_details.append(cleaned[2:].strip())

    has_failure = failed_count > 0 or bool(failed_details)
    event_type = "checkin_failed" if has_failure else "checkin_success"
    return ParsedEvent(
        event_type=event_type,
        title=title,
        raw_content=body,
        account=account,
        trigger=trigger,
        total=total,
        done_before=done_before,
        success=success,
        failed_count=failed_count or len(failed_details),
        failed_details=tuple(failed_details),
    )


def _parse_monitor(title: str, body: str) -> list[ParsedEvent]:
    next_match = re.search(r"(?:^|\n)下次检测[:：]\s*(.+)", body)
    next_check = next_match.group(1).strip() if next_match else ""

    events: list[ParsedEvent] = []
    for line in body.splitlines():
        stripped = line.strip()
        if not (stripped.startswith("├") or stripped.startswith("└")):
            continue
        item = stripped[1:].strip()
        if ":" in item:
            name, status = item.split(":", 1)
        elif "：" in item:
            name, status = item.split("：", 1)
        else:
            continue
        name = name.strip()
        status = status.strip()
        is_problem = any(keyword in status for keyword in ("已过期", "过期", "异常", "失败"))
        # 曾过期但已自动重登成功视为恢复正常
        if "已自动重登成功" in status or "重新登录" in status and "请" not in status:
            is_problem = False
        events.append(
            ParsedEvent(
                event_type="login_expired" if is_problem else "login_ok",
                title=title,
                raw_content=body,
                account=name,
                status_text=status,
                next_check=next_check,
                source_kind="monitor",
            )
        )

    if events:
        return events

    all_ok = "全部正常" in title
    return [
        ParsedEvent(
            event_type="login_ok" if all_ok else "login_expired",
            title=title,
            raw_content=body,
            account="",
            status_text=body.strip(),
            next_check=next_check,
            source_kind="monitor",
        )
    ]


def _extract_bracket_account(text: str) -> str:
    match = re.search(r"账号【([^】]+)】", text)
    if match:
        return match.group(1).strip()
    match = re.search(r"(?:^|\n)账号[:：]\s*(.+)", text)
    return match.group(1).strip() if match else ""


def parse_webhook_payload(payload: dict[str, Any]) -> list[ParsedEvent]:
    """将上游一次推送解析为一个或多个结构化事件（例行多账号检测会按账号拆分）。"""
    title, body = extract_title_and_body(payload)
    if not title and not body:
        raise ValueError("推送内容为空")

    if "测试推送" in title:
        return [ParsedEvent(event_type="test", title=title, raw_content=body)]

    if title.startswith("微博超话签到"):
        return [_parse_checkin(title, body)]

    if title.startswith("微博登录检测"):
        return _parse_monitor(title, body)

    if "登录过期" in title or "自动重登失败" in title:
        account = _extract_bracket_account(body)
        status = re.sub(r"^账号【[^】]+】", "", body).strip()
        return [
            ParsedEvent(
                event_type="login_expired",
                title=title,
                raw_content=body,
                account=account,
                status_text=status or "登录已过期，请打开签到面板重新扫码登录",
            )
        ]

    if "自动重登成功" in title:
        account = _extract_bracket_account(body)
        status = re.sub(r"^账号【[^】]+】", "", body).strip()
        return [
            ParsedEvent(
                event_type="login_ok",
                title=title,
                raw_content=body,
                account=account,
                status_text=status or "登录过期后已自动重新登录",
            )
        ]

    return [
        ParsedEvent(
            event_type="unknown",
            title=title or "微博签到通知",
            raw_content=body,
            account=_extract_bracket_account(body),
            status_text=body,
        )
    ]
