import json
import os
import re
import sys
import hashlib
from pathlib import Path
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

import feedparser
import requests

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
SEEN_FILE = Path("seen.json")
FEEDS_FILE = Path("feeds.json")
MAX_ITEMS_PER_RUN = int(os.getenv("MAX_ITEMS_PER_RUN", "20"))
BOOTSTRAP_MODE = os.getenv("BOOTSTRAP_MODE", "true").lower() == "true"
MAX_AGE_HOURS = int(os.getenv("MAX_AGE_HOURS", "12"))

HEADERS = {"User-Agent": "BreakingNewsIntelligenceMonitor/2.0 (personal feed monitor)"}
SESSION = requests.Session()
SESSION.headers.update(HEADERS)

# The alert filter is intentionally broad but not a substitute for editorial verification.
URGENT_TERMS = [
    # English
    "breaking", "just in", "urgent", "developing", "emergency", "explosion",
    "airstrike", "air strike", "missile", "attack", "mass shooting", "massacre",
    "killed", "dead", "fatal", "casualties", "coup", "resigns", "resignation",
    "declares war", "state of emergency", "earthquake", "tsunami", "major fire",
    "hostage", "evacuation", "sanctions", "ceasefire", "assassination", "detained",
    "arrested", "invasion", "military operation", "border clash", "terror attack",
    # Arabic
    "عاجل", "الآن", "قبل قليل", "تطور عاجل", "انفجار", "قصف", "غارة", "هجوم",
    "هجمات", "اشتباكات", "مجزرة", "قتلى", "ضحايا", "زلزال", "فيضان", "تسونامي",
    "انقلاب", "استقالة", "حالة طوارئ", "إعلان حرب", "اغتيال", "اختطاف", "رهائن",
    "اعتقال", "اجتياح", "عملية عسكرية", "وقف إطلاق النار", "عقوبات", "إخلاء",
]


def load_json(path, default):
    if not path.exists():
        return default
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return default


def save_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def parse_date(entry):
    for key in ("published", "updated", "created"):
        value = entry.get(key)
        if value:
            try:
                dt = parsedate_to_datetime(value) if isinstance(value, str) else None
                if dt is None:
                    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return dt.astimezone(timezone.utc)
            except Exception:
                pass
        parsed = entry.get(key + "_parsed")
        if parsed:
            from calendar import timegm
            return datetime.fromtimestamp(timegm(parsed), tz=timezone.utc)
    return None


def stable_id(entry, feed_url):
    raw = entry.get("id") or entry.get("guid") or entry.get("link") or entry.get("title", "")
    return hashlib.sha256((feed_url + "|" + str(raw)).encode("utf-8")).hexdigest()


def is_urgent(title, summary):
    text = (title + " " + summary).lower()
    return any(term.lower() in text for term in URGENT_TERMS)


def source_domain(url):
    return urlparse(url).netloc.lower().removeprefix("www.")


def send_telegram(message):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    response = SESSION.post(url, json={
        "chat_id": CHAT_ID,
        "text": message,
        "disable_web_page_preview": True,
    }, timeout=25)
    response.raise_for_status()
    result = response.json()
    if not result.get("ok"):
        raise RuntimeError(f"Telegram API error: {result}")


def fetch_feed(feed):
    url = feed["url"]
    response = SESSION.get(url, timeout=25)
    response.raise_for_status()
    parsed = feedparser.parse(response.content)
    if parsed.bozo and not parsed.entries:
        raise RuntimeError(str(parsed.bozo_exception))

    results = []
    for entry in parsed.entries:
        title = re.sub(r"\s+", " ", entry.get("title", "")).strip()
        link = entry.get("link", "").strip()
        summary = re.sub(r"<[^>]+>", " ", entry.get("summary", ""))
        summary = re.sub(r"\s+", " ", summary).strip()
        if not title or not link:
            continue
        published = parse_date(entry)
        if published and published < datetime.now(timezone.utc) - timedelta(hours=MAX_AGE_HOURS):
            continue
        if not is_urgent(title, summary):
            continue
        results.append({
            "id": stable_id(entry, url),
            "title": title,
            "link": link,
            "published": published,
            "feed_name": feed.get("name", source_domain(url)),
            "source_type": feed.get("type", "official"),
            "language": feed.get("language", "unknown"),
            "domain": source_domain(link),
        })
    return results


def format_message(item):
    when = item["published"].strftime("%Y-%m-%d %H:%M UTC") if item["published"] else "Time not provided by source"
    return (
        "🚨 BREAKING / URGENT\n\n"
        f"{item['title']}\n\n"
        f"Original feed: {item['feed_name']}\n"
        f"Source type: {item['source_type']}\n"
        f"Published: {when}\n"
        f"🔗 {item['link']}"
    )


def main():
    feeds = load_json(FEEDS_FILE, [])
    if not feeds:
        raise RuntimeError("feeds.json is empty. Add trusted original-source RSS feeds first.")

    seen = set(load_json(SEEN_FILE, []))
    first_run = not seen
    all_items = []
    errors = []

    for feed in feeds:
        if not feed.get("enabled", True):
            continue
        try:
            all_items.extend(fetch_feed(feed))
        except Exception as exc:
            errors.append(f"{feed.get('name', feed.get('url'))}: {exc}")

    unique = {}
    for item in all_items:
        unique.setdefault(item["id"], item)

    if first_run and BOOTSTRAP_MODE:
        seen.update(unique.keys())
        send_telegram(
            "✅ Breaking News Intelligence Monitor is connected.\n"
            f"Monitoring {len(feeds)} configured source feeds.\n"
            "This first run establishes a baseline; urgent items found in later checks will be sent."
        )
        print(f"Initial baseline: {len(unique)} urgent items marked as seen.")
    else:
        fresh = [item for key, item in unique.items() if key not in seen]
        fresh.sort(key=lambda x: x["published"] or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
        for item in fresh[:MAX_ITEMS_PER_RUN]:
            send_telegram(format_message(item))
            seen.add(item["id"])
            print("Sent:", item["title"])
        # Mark overflow as seen to avoid flooding on the next run.
        if len(fresh) > MAX_ITEMS_PER_RUN:
            seen.update(item["id"] for item in fresh[MAX_ITEMS_PER_RUN:])

    save_json(SEEN_FILE, sorted(seen)[-10000:])
    print(f"Feeds checked: {len(feeds)}; urgent unique items: {len(unique)}")
    for error in errors:
        print("FEED ERROR:", error)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"FATAL: {exc}", file=sys.stderr)
        raise
