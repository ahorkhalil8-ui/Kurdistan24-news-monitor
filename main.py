import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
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
SIMILARITY_THRESHOLD = float(os.getenv("SIMILARITY_THRESHOLD", "0.80"))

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


def normalize_title(title, source=""):
    text = title.strip()
    if source and text.endswith(f" - {source}"):
        text = text[: -(len(source) + 3)]
    elif " - " in text:
        # Google News usually appends " - Source Name" at the end.
        text = text.rsplit(" - ", 1)[0]
    text = text.lower()
    text = re.sub(r"[^\w\s\u0600-\u06FF]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def is_similar_to_any(norm_title, seen_titles, threshold=SIMILARITY_THRESHOLD):
    if not norm_title:
        return False
    for existing in seen_titles:
        if norm_title == existing:
            return True
        if SequenceMatcher(None, norm_title, existing).ratio() >= threshold:
            return True
    return False


def load_seen():
    if not SEEN_FILE.exists():
        return set(), []
    try:
        data = json.loads(SEEN_FILE.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            ids = set(data.get("ids", []))
            titles = list(data.get("titles", []))
            return ids, titles
        if isinstance(data, list):
            # Backward compatibility with older seen.json format
            return set(data), []
    except (json.JSONDecodeError, OSError):
        pass
    return set(), []


def save_seen(seen_ids, seen_titles):
    payload = {
        "ids": sorted(seen_ids)[-5000:],
        "titles": seen_titles[-1500:],
    }
    SEEN_FILE.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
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
            norm_title = normalize_title(title, source)
            items.append({
                "id": guid,
                "title": title,
                "norm_title": norm_title,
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
    seen_ids, seen_titles = load_seen()
    first_run = not seen_ids and not seen_titles
    today_local = datetime.now(LOCAL_TZ).date()

    discovered = []
    errors = []

    for language, query in QUERIES:
        try:
            discovered.extend(fetch_feed(query, language))
        except Exception as exc:
            errors.append(f"{language} / {query}: {exc}")
        time.sleep(0.3)

    # Filter to today's stories in Erbil/Baghdad local time (UTC+3).
    if ONLY_TODAY:
        candidates = [
            item
            for item in discovered
            if item["pub_dt_local"] is not None and item["pub_dt_local"].date() == today_local
        ]
    else:
        candidates = discovered

    # De-duplicate within the current run by ID and similar normalized title.
    unique_items = []
    batch_ids = set()
    batch_titles = []
    for item in candidates:
        if item["id"] in batch_ids:
            continue
        if is_similar_to_any(item["norm_title"], batch_titles):
            continue
        batch_ids.add(item["id"])
        batch_titles.append(item["norm_title"])
        unique_items.append(item)

    # Filter out items already seen in previous runs (by ID or title similarity).
    new_items = []
    for item in unique_items:
        if item["id"] in seen_ids:
            continue
        if is_similar_to_any(item["norm_title"], seen_titles):
            continue
        new_items.append(item)

    if first_run and BOOTSTRAP:
        for item in unique_items:
            seen_ids.add(item["id"])
            if item["norm_title"]:
                seen_titles.append(item["norm_title"])
        telegram_send(
            "✅ World News Monitor is connected.\n"
            f"Monitoring today's ({today_local.isoformat()}) English & Arabic news.\n"
            "I will send newly discovered headlines from the next check."
        )
        print(f"First run: marked {len(unique_items)} of today's stories as seen.")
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
            seen_ids.add(item["id"])
            if item["norm_title"]:
                seen_titles.append(item["norm_title"])
            print(f"Sent: {item['title']}")
            time.sleep(1)

    save_seen(seen_ids, seen_titles)

    if errors:
        print("Some feeds failed:")
        for error in errors:
            print(error)

    print(
        f"Checked {len(QUERIES)} searches; found {len(discovered)} raw items, "
        f"{len(unique_items)} unique from today ({today_local.isoformat()}), "
        f"sent {0 if (first_run and BOOTSTRAP) else len(new_items)} new."
    )


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        print(f"Fatal error: {exc}", file=sys.stderr)
        raise
