"""按微博账号记录并计算连续签到天数与累计签到天数。"""

from dataclasses import asdict, dataclass
from datetime import date, timedelta
from typing import Any


@dataclass(frozen=True)
class AccountStreak:
    account: str
    streak_days: int
    total_days: int
    last_checkin_date: str  # YYYY-MM-DD

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "AccountStreak | None":
        account = str(raw.get("account") or "").strip()
        last_date = str(raw.get("last_checkin_date") or "").strip()
        if not account or not last_date:
            return None
        try:
            date.fromisoformat(last_date)
            streak_days = max(0, int(raw.get("streak_days", 0)))
            total_days = max(streak_days, int(raw.get("total_days", streak_days)))
        except (TypeError, ValueError):
            return None
        return cls(
            account=account,
            streak_days=streak_days,
            total_days=total_days,
            last_checkin_date=last_date,
        )


def _lookup_key(streaks: dict[str, AccountStreak], account: str) -> str | None:
    target = account.strip().casefold()
    if not target:
        return None
    for key in streaks:
        if key.strip().casefold() == target:
            return key
    return None


def get_active_streak(
    streaks: dict[str, AccountStreak],
    account: str,
    today: date,
) -> tuple[int, int]:
    """返回当前未断签的 (连续天数, 累计天数)；若已断签或无记录返回 (0, total)。"""
    key = _lookup_key(streaks, account)
    if key is None:
        return 0, 0
    rec = streaks[key]
    try:
        last_dt = date.fromisoformat(rec.last_checkin_date)
    except ValueError:
        return 0, rec.total_days
    gap = (today - last_dt).days
    if gap <= 1:
        return rec.streak_days, rec.total_days
    return 0, rec.total_days


def record_checkin(
    streaks: dict[str, AccountStreak],
    account: str,
    today: date,
) -> tuple[AccountStreak, bool]:
    """登记一次真实有效签到，返回 (更新后的记录, 是否发生状态变更)。"""
    clean_account = account.strip()
    if not clean_account:
        raise ValueError("微博账号名不能为空")
    today_iso = today.isoformat()
    existing_key = _lookup_key(streaks, clean_account)
    if existing_key is None:
        updated = AccountStreak(
            account=clean_account,
            streak_days=1,
            total_days=1,
            last_checkin_date=today_iso,
        )
        streaks[clean_account] = updated
        return updated, True

    prev = streaks[existing_key]
    try:
        prev_dt = date.fromisoformat(prev.last_checkin_date)
    except ValueError:
        prev_dt = None

    if prev_dt is not None and today <= prev_dt:
        # 同一天重复签到（或时钟回拨）不重复累加，保持幂等。
        return prev, False

    if prev_dt is not None and (today - prev_dt).days == 1:
        next_streak = prev.streak_days + 1
    else:
        next_streak = 1

    updated = AccountStreak(
        account=prev.account,
        streak_days=next_streak,
        total_days=max(next_streak, prev.total_days + 1),
        last_checkin_date=today_iso,
    )
    streaks[existing_key] = updated
    return updated, True


def calibrate_streak(
    streaks: dict[str, AccountStreak],
    account: str,
    streak_days: int,
    *,
    today: date,
    already_checked_today: bool = False,
) -> AccountStreak:
    """手动校准已有连续签到天数（例如上线前已连签 N 天）。"""
    clean_account = account.strip()
    if not clean_account:
        raise ValueError("请填写微博账号昵称")
    if streak_days < 0 or streak_days > 9999:
        raise ValueError("连续签到天数需在 0 到 9999 之间")

    existing_key = _lookup_key(streaks, clean_account)
    store_key = existing_key or clean_account
    prev_total = streaks[existing_key].total_days if existing_key else 0

    if streak_days == 0:
        streaks.pop(store_key, None)
        return AccountStreak(account=clean_account, streak_days=0, total_days=prev_total, last_checkin_date="")

    # 未勾选“今日已签”时把上次签到日期记为昨天，今天首次签到即可自然递增为 streak_days + 1。
    anchor_date = today if already_checked_today else (today - timedelta(days=1))
    updated = AccountStreak(
        account=streaks[existing_key].account if existing_key else clean_account,
        streak_days=streak_days,
        total_days=max(prev_total, streak_days),
        last_checkin_date=anchor_date.isoformat(),
    )
    streaks[store_key] = updated
    return updated
