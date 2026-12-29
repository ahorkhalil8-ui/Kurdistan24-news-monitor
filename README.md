# Breaking News Intelligence Monitor

A Telegram alert bot that monitors configured **primary/original-source feeds** and sends items whose headline or feed summary contains urgent/breaking indicators. It does not use Google News or general news aggregators.

## Important editorial limitation

The bot cannot prove that nobody else has published a story. It can only alert when an item appears in a source you monitor. “Original source” means the feed publisher is the issuing institution/account or the newsroom publishing its own reporting. Check the linked item before treating it as exclusive or confirmed.

## Included starter feeds

`feeds.json` includes starter feeds for UN News, European Commission Press Corner, UK Government announcements, US Department of Defense, and the Council of the EU. Feed availability and update frequency are controlled by each publisher; verify them periodically. Add official sources relevant to your coverage (Iraqi/Kurdistan/Syrian/Turkish/Iranian institutions, official spokespersons, emergency agencies, etc.) in `feeds.json`.

Each feed object:

```json
{
  "name": "Source name",
  "url": "https://example.gov/feed.xml",
  "type": "official",
  "language": "English",
  "enabled": true
}
```

Allowed `type` labels are descriptive, e.g. `official`, `eyewitness`, `newsroom_original`. They are labels you assign; the program does not independently authenticate a publisher.

## Setup

1. Create a Telegram bot with @BotFather and start it in a private chat.
2. Obtain your chat ID using the Bot API `getUpdates` method. Keep your token private.
3. Upload all project files to a GitHub repository. Keep `.github/workflows/breaking-news.yml` at exactly that path.
4. In GitHub: Settings → Secrets and variables → Actions, add:
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`
5. Enable Actions and run **Breaking News Intelligence Monitor** manually once.
6. First run sends a connection message and establishes a baseline, avoiding a burst of old alerts. Later runs send newly detected urgent feed items.

## Add more primary sources

Find the RSS/Atom feed link on the official institution's own website, then add it to `feeds.json`. Prefer press releases, statements, alerts, and newsroom feeds over aggregator feeds. Do not label a third-party news aggregator as `official`.

### Telegram channels

A Telegram bot does not have universal access to every public channel. It receives channel posts only from channels where it has been added (typically as an administrator). Telegram's Bot API is not a public-channel search API. For public channels, an RSS bridge such as a self-hosted RSSHub instance may expose a feed, but public shared bridges can be unreliable and have their own access/terms limitations. Add such a feed URL to `feeds.json` only after testing it.

### X (formerly Twitter)

Do not expect free, unrestricted monitoring of X. X's current official API uses pay-per-use pricing; post reads are charged. This project deliberately does not scrape X pages or bypass access controls. If you later obtain an authorized API plan, a dedicated X connector can be added using your own credentials.

### Mastodon and other open social networks

Some Mastodon servers expose public timelines or account RSS feeds without payment, but access can be disabled by the server and rate limits apply. Add a specific public RSS feed URL to `feeds.json` after confirming that it works. This is not global coverage.

### Bluesky

Bluesky's public AT Protocol endpoints can be queried without an X-style paid read plan in many cases, but reliable monitoring of selected accounts requires adding a separate connector and handling rate limits. It is not included in this RSS-only starter build.

## How the alert filter works

The program checks title and summary text for English and Arabic urgency terms. This is a simple keyword filter: it can miss urgent stories that use unusual wording and can flag routine stories that contain urgent words. Tune `URGENT_TERMS` in `main.py` for your editorial needs.

## Timing

GitHub Actions uses a five-minute schedule. GitHub may delay scheduled runs during busy periods; this is not guaranteed real-time monitoring. RSS publishers also control when their feeds update. The alert latency is therefore the combined delay of the publisher, feed, GitHub scheduler, and Telegram delivery.

## Security

Never commit Telegram tokens or passwords. Store secrets only in GitHub Actions Secrets. Revoke and replace any token that is exposed.
