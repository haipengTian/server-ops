"""按微博账号与事件类型计算命中的 QQ 群/私聊目标。"""

from collections import OrderedDict
from dataclasses import asdict, dataclass
import re
from typing import Iterable

from .parser import ParsedEvent


RULE_EVENT_LABELS = {
    "all": "全部事件",
    "checkin": "签到结果（成功+失败）",
    "checkin_success": "仅签到成功",
    "checkin_failed": "仅签到失败",
    "login_expired": "登录失效/异常",
    "login_ok": "登录检测正常",
    "test": "测试推送",
}

TARGET_TYPE_LABELS = {
    "group": "QQ群",
    "private": "QQ私聊",
}

VALID_RULE_EVENTS = set(RULE_EVENT_LABELS)
VALID_TARGET_TYPES = set(TARGET_TYPE_LABELS)


@dataclass(frozen=True)
class Target:
    target_type: str  # group | private
    target_id: str

    def display(self) -> str:
        return f"{TARGET_TYPE_LABELS.get(self.target_type, self.target_type)}:{self.target_id}"


@dataclass(frozen=True)
class RouteRule:
    id: str
    account: str  # "*" 表示全部账号，或逗号分隔的微博账号昵称
    event: str  # all | checkin | checkin_success | checkin_failed | login_expired | login_ok | test
    target_type: str  # group | private
    target_id: str
    enabled: bool = True
    note: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict) -> "RouteRule":
        target_type = normalize_target_type(str(raw.get("target_type") or ""))
        target_id = normalize_target_id(str(raw.get("target_id") or ""))
        event = str(raw.get("event") or "all").strip()
        if event not in VALID_RULE_EVENTS:
            raise ValueError(f"不支持的事件类型: {event}")
        return cls(
            id=str(raw.get("id") or "").strip(),
            account=normalize_account_pattern(str(raw.get("account") or "*")),
            event=event,
            target_type=target_type,
            target_id=target_id,
            enabled=bool(raw.get("enabled", True)),
            note=str(raw.get("note") or "").strip()[:80],
        )


def normalize_target_type(value: str) -> str:
    cleaned = value.strip().lower()
    if cleaned in {"group", "g", "群", "qq群"}:
        return "group"
    if cleaned in {"private", "p", "user", "私聊", "qq私聊"}:
        return "private"
    raise ValueError("目标类型必须为 group（QQ群）或 private（QQ私聊）")


def normalize_target_id(value: str) -> str:
    cleaned = value.strip()
    if not cleaned.isascii() or not cleaned.isdecimal() or not (5 <= len(cleaned) <= 15):
        raise ValueError("QQ 群号或 QQ 号必须为 5-15 位纯数字")
    return cleaned


def normalize_account_pattern(value: str) -> str:
    parts = [part.strip() for part in re.split(r"[,，、;\n]+", value.strip()) if part.strip()]
    if not parts or any(part in {"*", "全部", "所有"} for part in parts):
        return "*"
    seen: list[str] = []
    for part in parts:
        if part not in seen:
            seen.append(part)
    return ", ".join(seen)


def parse_target_list(raw: str) -> list[Target]:
    """解析类似 `group:123456, private:987654` 的配置串。"""
    targets: list[Target] = []
    seen: set[Target] = set()
    for token in re.split(r"[,，;\n]+", str(raw or "").strip()):
        entry = token.strip()
        if not entry:
            continue
        if ":" in entry:
            kind_raw, id_raw = entry.split(":", 1)
        elif "：" in entry:
            kind_raw, id_raw = entry.split("：", 1)
        else:
            continue
        try:
            target = Target(normalize_target_type(kind_raw), normalize_target_id(id_raw))
        except ValueError:
            continue
        if target not in seen:
            seen.add(target)
            targets.append(target)
    return targets


def _event_matches(rule_event: str, event_type: str) -> bool:
    if rule_event == "all":
        return True
    if rule_event == "checkin":
        return event_type in {"checkin_success", "checkin_failed"}
    return rule_event == event_type


def _account_matches(rule_account: str, event_account: str, event_type: str) -> bool:
    if event_type == "test":
        return True
    normalized = normalize_account_pattern(rule_account)
    if normalized == "*":
        return True
    if not event_account:
        return False
    allowed = {part.strip().casefold() for part in normalized.split(",") if part.strip()}
    return event_account.strip().casefold() in allowed


def resolve_deliveries(
    events: Iterable[ParsedEvent],
    rules: Iterable[RouteRule],
    default_targets_by_event: dict[str, list[Target]] | None = None,
) -> OrderedDict[Target, list[ParsedEvent]]:
    """计算每个目标应收到哪些事件（同一目标合并成一条消息，避免刷屏）。"""
    active_rules = [rule for rule in rules if rule.enabled]
    defaults = default_targets_by_event or {}
    deliveries: OrderedDict[Target, list[ParsedEvent]] = OrderedDict()

    for event in events:
        matched_targets: list[Target] = []
        seen: set[Target] = set()

        def add_target(target: Target) -> None:
            if target not in seen:
                seen.add(target)
                matched_targets.append(target)

        for rule in active_rules:
            if _event_matches(rule.event, event.event_type) and _account_matches(
                rule.account, event.account, event.event_type
            ):
                add_target(Target(rule.target_type, rule.target_id))

        for target in defaults.get(event.event_type, ()):
            add_target(target)

        for target in matched_targets:
            deliveries.setdefault(target, []).append(event)

    return deliveries
