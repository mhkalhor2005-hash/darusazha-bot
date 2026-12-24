#!/usr/bin/env python3
"""
فرستادن پست‌های آماده با بات «داروسازها».

استفاده:
    python send_posts.py posts.md

فایل posts.md: هر پست بین دو خط «---» (سه خط تیره در یک خط جدا).
قالب نوشتن همان مارک‌داون تلگرام است: **بولد** و [متن](لینک)

اگر ADMIN_CHAT_ID در .env خالی باشد، اسکریپت آن را از آخرین پیامی که
به بات داده‌اید (مثلاً زدن Start) پیدا می‌کند و در .env ذخیره می‌کند.
"""
import html
import os
import re
import sys
import time
from pathlib import Path

import requests

from recipients import recipients

HERE = Path(__file__).resolve().parent
ENV = HERE / ".env"


def load_env() -> dict:
    vals = {}
    if ENV.exists():
        for line in ENV.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                vals[k.strip()] = v.strip().strip('"')
    return vals


def save_env_value(key: str, value: str) -> None:
    lines = ENV.read_text(encoding="utf-8").splitlines() if ENV.exists() else []
    out, done = [], False
    for line in lines:
        if line.split("=", 1)[0].strip() == key:
            out.append(f"{key}={value}"); done = True
        else:
            out.append(line)
    if not done:
        out.append(f"{key}={value}")
    ENV.write_text("\n".join(out) + "\n", encoding="utf-8")


def find_chat_id(token: str) -> str | None:
    r = requests.get(f"https://api.telegram.org/bot{token}/getUpdates", timeout=30).json()
    for upd in reversed(r.get("result", [])):
        msg = upd.get("message") or upd.get("channel_post") or upd.get("my_chat_member") or {}
        chat = msg.get("chat")
        if chat:
            return str(chat["id"])
    return None


def md_to_html(text: str) -> str:
    text = html.escape(text, quote=False)
    text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", text)
    text = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)",
                  lambda m: f'<a href="{m[2].replace(chr(34), "%22")}">{m[1]}</a>', text)
    return text


def main() -> None:
    if len(sys.argv) < 2:
        sys.exit("استفاده: python send_posts.py posts.md")
    env = load_env()
    token = env.get("TELEGRAM_BOT_TOKEN") or os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        sys.exit("توکن بات در .env نیست (TELEGRAM_BOT_TOKEN).")
    chat = env.get("ADMIN_CHAT_ID") or os.environ.get("ADMIN_CHAT_ID")
    if not chat:
        chat = find_chat_id(token)
        if not chat:
            sys.exit("آیدی چت پیدا نشد. اول در تلگرام بات را باز کنید و Start را بزنید.")
        save_env_value("ADMIN_CHAT_ID", chat)
        print(f"ADMIN_CHAT_ID ذخیره شد.")
    posts = [p.strip() for p in re.split(r"(?m)^---\s*$", Path(sys.argv[1]).read_text(encoding="utf-8"))]
    posts = [p for p in posts if p]
    failed = False
    for n, target in enumerate(recipients(chat, env.get("EXTRA_CHAT_IDS")), 1):
        sent = 0
        for p in posts:
            r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                              json={"chat_id": target, "text": md_to_html(p), "parse_mode": "HTML",
                                    "disable_web_page_preview": True}, timeout=30)
            if r.ok:
                sent += 1
            else:
                print("خطا:", r.status_code, r.text[:200])
            time.sleep(1.2)
        # لاگ گیت‌هاب عمومی است: فقط شماره‌ی گیرنده، نه آیدی
        print(f"گیرنده {n}: {sent} از {len(posts)} پست فرستاده شد.")
        failed = failed or sent < len(posts)
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
