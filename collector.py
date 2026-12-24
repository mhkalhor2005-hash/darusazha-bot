#!/usr/bin/env python3
"""
جمع‌کننده‌ی خبر «داروسازها»

هر بار اجرا:
  ۱. همه‌ی منابع sources.yaml را می‌خواند (RSS و کانال‌های عمومی تلگرام)
  ۲. خبرهای قدیمی‌تر از MAX_AGE_DAYS و تکراری‌ها را کنار می‌گذارد
  ۳. به هر خبر امتیاز می‌دهد (اعتبار منبع + کلمه‌های کلیدی + تازگی)
  ۴. فهرست برترها را به کانال/گروه خصوصی ادمین‌ها در تلگرام می‌فرستد
  ۵. (اختیاری) اگر ANTHROPIC_API_KEY تنظیم شده باشد، برای ۳ خبر اول پیش‌نویس پست می‌سازد

هیچ چیزی را خودکار در کانال اصلی منتشر نمی‌کند. انتشار همیشه با تأیید انسان است.

متغیرهای محیطی:
  TELEGRAM_BOT_TOKEN   توکن بات از @BotFather
  ADMIN_CHAT_ID        آیدی عددی گروه/کانال خصوصی ادمین‌ها
  EXTRA_CHAT_IDS       (اختیاری) آیدی گیرنده‌های دیگر، با ویرگول از هم جدا
  ANTHROPIC_API_KEY    (اختیاری) برای پیش‌نویس خودکار
  MAX_AGE_DAYS         پیش‌فرض ۷
  TOP_N                پیش‌فرض ۱۰
  DRY_RUN=1            فقط چاپ، بدون ارسال
"""
from __future__ import annotations

import hashlib
import html
import json
import os
import re
import sqlite3
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode

import feedparser
import requests
import yaml

from recipients import recipients

HERE = Path(__file__).resolve().parent


def _load_env_file() -> None:
    """مقادیر فایل .env کنار اسکریپت را (اگر هست) در متغیرهای محیطی می‌گذارد."""
    env = HERE / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"'))


_load_env_file()
DB_PATH = Path(os.environ.get("DB_PATH", HERE / "seen.sqlite3"))
MAX_AGE_DAYS = int(os.environ.get("MAX_AGE_DAYS", "7"))
TOP_N = int(os.environ.get("TOP_N", "10"))
MAX_PER_SOURCE = 2            # از هر منبع حداکثر دو خبر در هر فهرست
GROUP_MAX = {"journal": 2}    # ژورنال‌ها سهم محدود دارند تا فهرست خشک نشود
DRY_RUN = os.environ.get("DRY_RUN") == "1"
UA = {"User-Agent": "Mozilla/5.0 (darusazha-news-bot)"}
PILLAR_FA = {"drug": "دارو", "med": "پزشکی", "ai": "هوش مصنوعی", "iran": "ایران"}
AI_WORDS = re.compile(r"\b(AI|artificial intelligence|machine learning|LLM|deep learning)\b|هوش مصنوعی", re.I)


@dataclass
class Item:
    title: str
    link: str
    source: str
    pillar: str
    weight: int
    published: datetime | None
    summary: str = ""
    score: float = 0.0
    hits: list[str] = field(default_factory=list)
    group: str = ""  # مثلاً journal؛ برای سهم محدود

    @property
    def key(self) -> str:
        norm = re.sub(r"\W+", "", self.title.lower())[:120]
        return hashlib.sha1(norm.encode()).hexdigest()


# ---------- خواندن منابع ----------

def _to_dt(struct) -> datetime | None:
    if not struct:
        return None
    try:
        return datetime(*struct[:6], tzinfo=timezone.utc)
    except Exception:
        return None


GNEWS = "https://news.google.com/rss/search"


def read_rss(src: dict) -> list[Item]:
    """type: rss از url می‌خواند؛ type: gnews همان سایت را از Google News می‌گیرد (برای سایت‌هایی که فید ندارند)."""
    gnews = src["type"] == "gnews"
    url = src.get("url")
    if gnews:
        url = f"{GNEWS}?{urlencode({'q': src['query'] + f' when:{MAX_AGE_DAYS}d', 'hl': 'en-US', 'gl': 'US', 'ceid': 'US:en'})}"
    try:
        resp = requests.get(url, headers=UA, timeout=25)
        resp.raise_for_status()
    except Exception as e:
        print(f"[skip] {src['name']}: {e}", file=sys.stderr)
        return []
    feed = feedparser.parse(resp.content)
    out = []
    for e in feed.entries:
        title = html.unescape(re.sub(r"<[^>]+>", "", e.get("title", ""))).strip()
        if gnews:  # گوگل اسم سایت را ته تیتر می‌چسباند
            title = title.rsplit(" - ", 1)[0].strip()
        if not title:
            continue
        out.append(Item(
            title=title,
            link=e.get("link", ""),
            source=src["name"],
            pillar=src.get("pillar", "med"),
            weight=int(src.get("weight", 1)),
            published=_to_dt(e.get("published_parsed") or e.get("updated_parsed")),
            summary=html.unescape(re.sub(r"<[^>]+>", " ", e.get("summary", "")))[:400].strip() if not gnews else "",
            group=src.get("group", ""),
        ))
    return out


TG_POST = re.compile(
    r'<div class="tgme_widget_message_text[^"]*"[^>]*>(?P<text>.*?)</div>.*?'
    r'<a class="tgme_widget_message_date" href="(?P<link>[^"]+)"><time datetime="(?P<dt>[^"]+)"',
    re.S,
)
TG_VIEWS = re.compile(r'<span class="tgme_widget_message_views">([^<]+)</span>')


def read_tg(src: dict) -> list[Item]:
    """کانال عمومی تلگرام: فقط موضوع و بازدید برای رصد. متن کپی نمی‌شود."""
    url = f"https://t.me/s/{src['url']}"
    try:
        page = requests.get(url, headers=UA, timeout=25).text
    except Exception as e:
        print(f"[skip] {src['name']}: {e}", file=sys.stderr)
        return []
    out = []
    for m in TG_POST.finditer(page):
        raw = re.sub(r"<br\s*/?>", "\n", m["text"])
        text = html.unescape(re.sub(r"<[^>]+>", " ", raw)).strip()
        first_line = re.split(r"[\n.!؟?]", text, maxsplit=1)[0][:140]
        try:
            dt = datetime.fromisoformat(m["dt"].replace("Z", "+00:00"))
        except ValueError:
            dt = None
        out.append(Item(first_line, m["link"], src["name"], src.get("pillar", "iran"),
                        int(src.get("weight", 1)), dt))
    return out


# ---------- امتیاز ----------

def _has(word: str, text: str) -> bool:
    w = word.lower()
    if re.fullmatch(r"[a-z0-9 ]+", w):  # کلمه‌ی لاتین: فقط کلمه‌ی کامل
        return re.search(rf"\b{re.escape(w)}\b", text) is not None
    return w in text


def matches_must(item: Item, must: list[str]) -> bool:
    """فیلتر منابع عمومی: کلمه‌ی لاتین از اول کلمه (drug شامل drugs)، فارسی هر جای متن."""
    text = f"{item.title} {item.summary}".lower()
    return any(
        re.search(rf"\b{re.escape(m.lower())}", text) if m.isascii() else m in text
        for m in must
    )


def score(item: Item, boost: list[str], now: datetime) -> float:
    text = f"{item.title} {item.summary}".lower()
    item.hits = [k for k in boost if _has(k, text)]
    s = item.weight * 2 + len(item.hits) * 1.5
    if item.published:
        age_h = (now - item.published).total_seconds() / 3600
        s += max(0.0, 3 - age_h / 24)  # تا سه روز اول امتیاز تازگی
    if item.pillar == "iran":
        s += 3  # خبر ایران همیشه جلوتر
    if item.pillar == "med" and not item.hits:
        s -= 1  # خبر عمومی پزشکی بدون کلمه‌ی کلیدی عقب‌تر
    if AI_WORDS.search(text):
        item.pillar = "ai" if item.pillar != "iran" else item.pillar
    return round(s, 2)


# ---------- حافظه‌ی تکراری‌ها ----------

def db() -> sqlite3.Connection:
    con = sqlite3.connect(DB_PATH)
    con.execute("create table if not exists seen (k text primary key, t text, at text)")
    return con


def is_new(con, item: Item) -> bool:
    return con.execute("select 1 from seen where k=?", (item.key,)).fetchone() is None


def remember(con, items: list[Item]) -> None:
    now = datetime.now(timezone.utc).isoformat()
    con.executemany("insert or ignore into seen values (?,?,?)", [(i.key, i.title, now) for i in items])
    con.commit()


# ---------- پیش‌نویس با Claude (اختیاری) ----------

PROMPT = """تو سردبیر کانال تلگرامی فارسی «داروسازها» برای داروسازها و دانشجویان داروسازی تهران هستی.
از روی این خبر یک پیش‌نویس پست ۵۰۰ تا ۹۰۰ کاراکتری بنویس:
- تیتر بولد خبری (حداکثر ۱۲ کلمه) با یک ایموجی
- یک پاراگراف: یافته‌ی اصلی، عدد کلیدی فقط اگر در متن خبر هست، نهاد/ژورنال، محدودیت
- یک خط «چرا برای داروساز مهمه؟»
- اگر به تأمین/توزیع ربط دارد یک خط «از نگاه پخش»
- نام دارو فارسی و انگلیسی
- هیچ عدد یا ادعایی که در متن خبر نیست اضافه نکن. توصیه‌ی درمانی و دوز نده.
- آخرش: [📎 منبع](لینک) و دو هشتگ فارسی

خبر:
عنوان: {title}
منبع: {source}
لینک: {link}
خلاصه: {summary}
"""


def draft(item: Item) -> str | None:
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return None
    try:
        r = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": key, "anthropic-version": "2023-06-01", "content-type": "application/json"},
            json={
                "model": os.environ.get("CLAUDE_MODEL", "claude-sonnet-5-5"),
                "max_tokens": 900,
                "messages": [{"role": "user", "content": PROMPT.format(**item.__dict__)}],
            },
            timeout=60,
        )
        r.raise_for_status()
        return r.json()["content"][0]["text"]
    except Exception as e:
        print(f"[draft failed] {e}", file=sys.stderr)
        return None


# ---------- ارسال به تلگرام ----------

def send(text: str) -> None:
    if DRY_RUN:
        print(text, "\n" + "-" * 40)
        return
    token = os.environ["TELEGRAM_BOT_TOKEN"]
    for n, chat in enumerate(recipients(os.environ["ADMIN_CHAT_ID"]), 1):
        for chunk in [text[i:i + 3900] for i in range(0, len(text), 3900)]:
            r = requests.post(
                f"https://api.telegram.org/bot{token}/sendMessage",
                json={"chat_id": chat, "text": chunk, "parse_mode": "HTML", "disable_web_page_preview": True},
                timeout=25,
            )
            # لاگ گیت‌هاب عمومی است: فقط شماره‌ی گیرنده، نه آیدی
            print(f"[telegram] recipient {n}: {'ok' if r.ok else f'{r.status_code} {r.text}'}", file=sys.stderr)
            time.sleep(1)


def fmt_digest(items: list[Item]) -> str:
    stamp = datetime.now(timezone(timedelta(hours=3, minutes=30))).strftime("%Y-%m-%d %H:%M")
    lines = [f"<b>📰 کاندیدهای خبر</b> · {stamp} تهران\n"]
    for n, i in enumerate(items, 1):
        date = i.published.strftime("%m-%d") if i.published else "؟"
        hits = "، ".join(i.hits[:3])
        lines.append(
            f"{n}. <b>{html.escape(i.title)}</b>\n"
            f"   {PILLAR_FA.get(i.pillar, i.pillar)} · {html.escape(i.source)} · {date} · امتیاز {i.score}"
            + (f" · {html.escape(hits)}" if hits else "")
            + f"\n   <a href=\"{html.escape(i.link)}\">لینک</a>\n"
        )
    lines.append("قبل از انتشار: لینک اصلی را باز کنید و عددها را با منبع چک کنید.")
    return "\n".join(lines)


def main() -> None:
    cfg = yaml.safe_load((HERE / "sources.yaml").read_text(encoding="utf-8"))
    boost = cfg["keywords"]["boost"]
    drop = [d.lower() for d in cfg["keywords"]["drop"]]
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=MAX_AGE_DAYS)

    items: list[Item] = []
    for src in cfg["sources"]:
        reader = read_tg if src["type"] == "tg" else read_rss
        got = reader(src)
        must = src.get("must")  # برای خبرگزاری‌های عمومی: فقط خبرهای مرتبط
        if must:
            got = [i for i in got if matches_must(i, must)]
        print(f"[ok] {src['name']}: {len(got)}", file=sys.stderr)
        items += got

    con = db()
    fresh, keys = [], set()
    for i in items:
        if i.published and i.published < cutoff:
            continue
        if any(d in i.title.lower() for d in drop):
            continue
        if i.key in keys or not is_new(con, i):
            continue
        keys.add(i.key)
        i.score = score(i, boost, now)
        fresh.append(i)

    fresh.sort(key=lambda x: x.score, reverse=True)
    # سهم هر ستون، تا یک منبع یا یک ستون همه‌ی فهرست را نگیرد
    quota = {"iran": 4, "drug": 3, "med": 2, "ai": 1}
    top, used, by_source, by_group = [], {}, {}, {}

    def fits(i: Item) -> bool:
        return (by_source.get(i.source, 0) < MAX_PER_SOURCE
                and (not i.group or by_group.get(i.group, 0) < GROUP_MAX.get(i.group, TOP_N)))

    def take(i: Item) -> None:
        top.append(i)
        used[i.pillar] = used.get(i.pillar, 0) + 1
        by_source[i.source] = by_source.get(i.source, 0) + 1
        if i.group:
            by_group[i.group] = by_group.get(i.group, 0) + 1

    for i in fresh:
        if used.get(i.pillar, 0) < quota.get(i.pillar, 1) and fits(i):
            take(i)
    for i in fresh:  # اگر ستونی کم آورد، با بقیه پر می‌شود
        if len(top) >= TOP_N:
            break
        if i not in top and fits(i):
            take(i)
    top = sorted(top[:TOP_N], key=lambda x: x.score, reverse=True)
    print(f"{len(items)} read, {len(fresh)} new, sending {len(top)}", file=sys.stderr)
    if not top:
        return

    send(fmt_digest(top))
    for i in top[:3]:
        d = draft(i)
        if d:
            send(f"✍️ <b>پیش‌نویس</b> (حتماً بازبینی شود)\n\n{html.escape(d)}")
    if not DRY_RUN:
        remember(con, top)


if __name__ == "__main__":
    main()
