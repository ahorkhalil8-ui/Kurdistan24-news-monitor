# World News Monitor (Telegram)

A free personal Telegram news bot. It checks Google News RSS search feeds in English and Arabic and sends new headlines, source names, and links.

## What it does
- Monitors the Kurdistan Region, Iraq, Rojava/Western Kurdistan, Syria, Turkey/Bakur, Iran/Rojhelat, the US, UN, EU, Britain, Lebanon, Saudi Arabia, UAE/Gulf states, Middle East politics, the Russia-Ukraine war, and major unusual, violent, tragic, or otherwise high-impact world events.
- Checks on a five-minute GitHub Actions schedule.
- Avoids resending stories using `seen.json`.
- Sends headlines only (no AI summaries or paid API required).

## 1. Create your Telegram bot
1. Open [@BotFather](https://t.me/BotFather) in Telegram.
2. Send `/newbot`, follow the prompts, and copy the bot token.
3. Open your new bot and press **Start** (or send `/start`).

Keep the token private. Never paste it into `main.py` or a public GitHub file.

## 2. Get your Telegram chat ID
1. Replace `YOUR_TOKEN` in this address with your BotFather token:
   `https://api.telegram.org/botYOUR_TOKEN/getUpdates`
2. Open that address in your browser after sending `/start` to your bot.
3. In the JSON response, find `message` then `chat` then `id`. That number is your chat ID.
4. If the result is empty, send another message to the bot and refresh.

## 3. Create a GitHub repository
1. Sign in at [GitHub](https://github.com/) and create a new repository named `world-news-monitor`.
2. For the simplest free five-minute schedule, make it **Public**. Do not upload secrets or tokens to the repository.
3. Upload the files from this project, keeping the folder structure:
   - `main.py`
   - `requirements.txt`
   - `seen.json`
   - `.gitignore`
   - `.github/workflows/news.yml`

You can upload files through GitHub's web interface. Create `.github` and inside it `workflows`, then add `news.yml`.

## 4. Add secrets
In the repository, open **Settings → Secrets and variables → Actions → New repository secret**.
Create these two secrets:
- `TELEGRAM_BOT_TOKEN` = token from BotFather
- `TELEGRAM_CHAT_ID` = chat ID from getUpdates

Do not put either value in the code.

## 5. Enable and test
1. Open **Actions** in the repository.
2. If GitHub asks, enable workflows.
3. Select **World News Monitor**.
4. Choose **Run workflow** to test it.
5. On the first run, it sends a connection confirmation and marks currently listed stories as already seen. This prevents a flood of old headlines.
6. New stories found on later checks will be sent to Telegram.

## Schedule notes
The workflow uses `2/5 * * * *`, meaning every five minutes starting at minute 2. GitHub says five minutes is the shortest supported scheduled interval. Scheduled jobs can be delayed during high load, so this is not a guaranteed real-time alert system. The schedule runs on the repository's default branch.

For a private repository, GitHub Actions usage is subject to the account's included minutes and storage limits. A public repository is the practical choice for frequent free scheduled runs, but the source code is visible to everyone. Secrets remain stored separately in GitHub Actions Secrets.

## Customize searches
Edit `QUERIES` in `main.py`. Each pair is `(language, search phrase)`. Google News RSS search results depend on its indexing, region, and query matching; they are not exhaustive coverage of the entire web.

## Troubleshooting
- **No message:** confirm you pressed Start, and verify both GitHub secrets.
- **`chat not found`:** check the chat ID and make sure you started the bot first.
- **No news after first run:** this is expected until Google News RSS returns items not in `seen.json`.
- **Workflow not running:** confirm the workflow file is on the default branch and Actions is enabled.
- **Token exposed:** revoke it immediately with BotFather and update the GitHub secret.

## Security
Never commit your bot token, chat ID, `.env` file, or personal credentials. The repository contains only the program and its configuration.
