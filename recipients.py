"""گیرنده‌های پیام بات: ادمین اصلی و هر آیدی دیگری که در EXTRA_CHAT_IDS باشد."""
import os
import re


def recipients(admin: str, extra: str | None = None) -> list[str]:
    extra = extra or os.environ.get("EXTRA_CHAT_IDS", "")
    ids = [admin.strip(), *re.split(r"[\s,،]+", extra.strip())]
    return list(dict.fromkeys(i for i in ids if i))
