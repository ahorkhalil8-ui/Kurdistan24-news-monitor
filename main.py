import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlencode
import xml.etree.ElementTree as ET

import requests

BOT_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]
SEEN_FILE = Path("seen.json")
MAX_PER_RUN = int(os.getenv("MAX_PER_RUN", "15"))
BOOTSTRAP = os.getenv("BOOTSTRAP_MODE", "true").lower() == "true"

# Local timezone for Erbil / Baghdad (UTC+3)
LOCAL_TZ = timezone(timedelta(hours=3))
ONLY_TODAY = os.getenv("ONLY_TODAY", "true").lower() == "true"

QUERIES = [
    # English: Kurdish regions, neighboring states, and international affairs.
    ("English", '"Kurdistan Region" OR Kurdistan OR Erbil'),
    ("English", 'Iraq OR Baghdad'),
    ("English", 'Rojava OR "Western Kurdistan" OR Syria OR Syrian Kurds'),
    ("English", 'Turkey OR Türkiye OR "Northern Kurdistan" OR Bakur'),
    ("English", 'Iran OR "Eastern Kurdistan" OR Rojhelat'),
    ("English", '"United States" OR America OR US foreign policy'),
    ("English", '"United Nations" OR UN OR "European Union" OR EU'),
    ("English", 'Britain OR UK OR United Kingdom'),
    ("English", 'Lebanon OR Saudi Arabia OR UAE OR "United Arab Emirates" OR Gulf'),
    ("English", 'politics OR diplomacy OR "Middle East"'),
    ("English", '"Russia Ukraine war" OR Ukraine OR Russia conflict'),
    # High-impact world events: major attacks, disasters, crises, and unusual events.
    ("English", 'breaking world news major incident massacre attack explosion disaster'),
    ("English", '重大 OR unusual OR shocking world event major crisis global emergency'),
    ("Arabic", 'إقليم كوردستان OR كردستان العراق OR أربيل'),
    ("Arabic", 'العراق OR بغداد'),
    ("Arabic", 'غرب كوردستان OR روجآفا OR سوريا OR الكرد السوريون'),
    ("Arabic", 'تركيا OR كوردستان الشمالية OR باكور'),
    ("Arabic", 'إيران OR كوردستان الشرقية OR روجهلات'),
    ("Arabic", 'الولايات المتحدة OR أمريكا OR اميركا'),
    ("Arabic", 'الأمم المتحدة OR الاتحاد الأوروبي OR بريطانيا'),
    ("Arabic", 'لبنان OR السعودية OR الإمارات OR دول الخليج'),
    ("Arabic", 'سياسة OR الشرق الأوسط OR الدبلوماسية'),
    ("Arabic", 'حرب روسيا وأوكرانيا OR روسيا OR أوكرانيا'),
    ("Arabic", 'أخبار عاجلة OR حدث غريب OR حادث كبير OR هجوم OR مجزرة OR انفجار OR كارثة OR أزمة عالمية'),
]

SESSION = requests.Session()
SESSION.headers.update({"User-Agent": "WorldNewsMonitor/1.0 (personal RSS reader)"})


def load_seen():
    if not SEEN_FILE.exists():
        return set()
    try:
        data = json.loads(SEEN_FILE.read_text(encoding="utf-8"))
        return set(data if isinstance(data, list) else [])
    except (json.JSONDecodeError, OSError):
        return set()


def save_seen(seen):
    # Keep the newest 5,000 IDs to prevent the state file growing indefinitely.
    data = sorted(seen)[-5000:]
    SEEN_FILE.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def parse_pub_date_local(pub_date_str):
    if not pub_date_str:
        return None
    try:
        dt = parsedate_to_datetime(pub_date_str)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(LOCAL_TZ)
    except (TypeError, ValueError):
        return None


def feed_url(query, language):
    if language == "Arabic":
        params = {"q": query, "hl": "ar", "gl": "IQ", "ceid": "IQ:ar"}
    else:
        params = {"q": query, "hl": "en-US", "gl": "US", "ceid": "US:en"}
    return "https://news.google.com/rss/search?" + urlencode(params)


def fetch_feed(query, language):
    url = feed_url(query, language)
    response = SESSION.get(url, timeout=25)
    response.raise_for_status()
    root = ET.fromstring(response.content)
    items = []
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        guid = (item.findtext("guid") or link or title).strip()
        pub_date_raw = (item.findtext("pubDate") or "").strip()
        pub_dt_local = parse_pub_date_local(pub_date_raw)

        source_node = item.find("source")
        source = (source_node.text or "").strip() if source_node is not None else "Google News"
        if title and link and guid:
            items.append({
                "id": guid,
                "title": title,
                "link": link,
                "source": source or "Google News",
                "language": language,
                "pub_dt_local": pub_dt_local,
            })
    return items


def telegram_send(text):
    url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
    response = SESSION.post(
        url,
        json={"chat_id": CHAT_ID, "text": text, "disable_web_page_preview": True},
        timeout=25,
    )
    response.raise_for_status()
    payload = response.json()
    if not payload.get("ok"):
        raise RuntimeError(f"Telegram API error: {payload}")
    return payload


def main():
    seen = load_seen()
    first_run = not seen
    today_local = datetime.now(LOCAL_TZ).date()

    discovered = []
    errors = []

    for language, query in QUERIES:
        try:
            discovered.extend(fetch_feed(query, language))
        except Exception as exc:
            errors.append(f"{language} / {query}: {exc}")
        time.sleep(0.3)

    # De-duplicate items that appear in more than one search query.
    unique = {}
    for item in discovered:
        unique.setdefault(item["id"], item)

    # Filter to today's stories in Erbil/Baghdad local time (UTC+3).
    if ONLY_TODAY:
        filtered = {
            key: item
            for key, item in unique.items()
            if item["pub_dt_local"] is not None and item["pub_dt_local"].date() == today_local
        }
    else:
        filtered = unique

    new_items = [item for key, item in filtered.items() if key not in seen]

    if first_run and BOOTSTRAP:
        seen.update(filtered.keys())
        telegram_send(
            "✅ World News Monitor is connected.\n"
            f"Monitoring today's ({today_local.isoformat()}) English & Arabic news.\n"
            "I will send newly discovered headlines from the next check."
        )
        print(f"First run: marked {len(filtered)} of today's stories as seen.")
    else:
        new_items = new_items[:MAX_PER_RUN]
        for item in new_items:
            pub_label = (
                item["pub_dt_local"].strftime("%Y-%m-%d %H:%M")
                if item["pub_dt_local"]
                else "Unknown"
            )
            message = (
                f"📰 {item['title']}\n\n"
                f"Source: {item['source']}\n"
                f"Language: {item['language']}\n"
                f"🕒 {pub_label} (UTC+3)\n"
                f"🔗 {item['link']}"
            )
            telegram_send(message)
            seen.add(item["id"])
            print(f"Sent: {item['title']}")
            time.sleep(1)

    save_seen(seen)

    if errors:
        print("Some feeds failed:")
        for error in errors:
            print(error)

    print(
        f"Checked {len(QUERIES)} searches; found {len(unique)} unique items, "
        f"{len(filtered)} from today ({today_local.isoformat()})."
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Fatal error: {exc}", file=sys.stderr)
        raise
