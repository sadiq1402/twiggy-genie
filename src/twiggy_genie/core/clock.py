from datetime import datetime
from zoneinfo import ZoneInfo

from twiggy_genie.config import get_settings

IST = ZoneInfo("Asia/Kolkata")


def now_ist(override: str | None = None) -> datetime:
    now = datetime.now(IST)
    override = override or get_settings().clock_override
    if not override:
        return now
    hour, minute = map(int, override.split(":"))
    return now.replace(hour=hour, minute=minute, second=0, microsecond=0)
