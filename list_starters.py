#!/usr/bin/env python3
"""
اسم و آیدی کسانی را که در ۲۴ ساعت گذشته به بات پیام داده‌اند، فقط برای ادمین می‌فرستد.
لاگ گیت‌هاب عمومی است؛ اسم و آیدی هیچ‌وقت چاپ نمی‌شود.
"""
import html
import os
import sys

import requests

API = f"https://api.telegram.org/bot{os.environ['TELEGRAM_BOT_TOKEN']}"
ADMIN = os.environ["ADMIN_CHAT_ID"].strip()

updates = requests.get(f"{API}/getUpdates", timeout=30).json().get("result", [])
people = {}
for u in updates:
    chat = (u.get("message") or u.get("my_chat_member") or {}).get("chat")
    if chat and str(chat["id"]) != ADMIN:
        name = chat.get("title") or " ".join(filter(None, [chat.get("first_name"), chat.get("last_name")]))
        user = f" (@{chat['username']})" if chat.get("username") else ""
        people[chat["id"]] = html.escape(name + user)
print(f"{len(people)} new chat(s) found")
text = "👥 <b>کسانی که بات را استارت زده‌اند</b>\n\n" + (
    "\n".join(f"{n}\n<code>{i}</code>" for i, n in people.items())
    or "کسی پیدا نشد. دوستت یک پیام تازه به بات بدهد و دوباره اجرا کن.")
r = requests.post(f"{API}/sendMessage", json={"chat_id": ADMIN, "text": text, "parse_mode": "HTML"}, timeout=30)
print("sent to admin" if r.ok else f"failed: {r.status_code}")
sys.exit(0 if r.ok else 1)
