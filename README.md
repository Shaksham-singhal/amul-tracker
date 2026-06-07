# Amul Protein Tracker 🥛

Track Amul protein products and get notified the moment they're back in stock — via **Telegram message** and **email**. Runs completely free using GitHub Actions.

---

## How it works

```
GitHub Actions (every 15 min)
        │
        ▼
   scraper.py  ──── fetches shop.amul.com/en/browse/protein
        │
        ▼
   tracker.db  ──── SQLite database (committed to repo)
        │
        ▼
  Notify users ──── Telegram message + Email (if product just restocked)
```

The **Telegram bot** (`bot.py`) runs on your local machine or a free Render.com instance. It lets users pick which products to track. The **scraper** runs every 15 minutes on GitHub's free servers.

---

## Setup (one-time, ~15 minutes)

### Step 1 — Create a Telegram bot

1. Open Telegram, search for `@BotFather`
2. Send `/newbot` and follow the prompts
3. Copy the **API token** (looks like `7123456789:AAFxxx...`)

### Step 2 — Get a Gmail App Password

You need this so the bot can send emails without using your real password.

1. Go to [myaccount.google.com](https://myaccount.google.com) → Security
2. Enable **2-Step Verification** (if not already on)
3. Search for "App passwords" → create one for "Mail"
4. Copy the 16-character password (e.g. `abcd efgh ijkl mnop`)

### Step 3 — Fork this repo on GitHub

1. Click **Fork** (top right on GitHub)
2. Your fork will be at `github.com/YOUR_USERNAME/amul-tracker`

### Step 4 — Add secrets to GitHub

In your forked repo → **Settings** → **Secrets and variables** → **Actions** → **New repository secret**:

| Secret name  | Value                          |
|--------------|-------------------------------|
| `BOT_TOKEN`  | Your Telegram bot token       |
| `GMAIL_USER` | Your Gmail address            |
| `GMAIL_PASS` | Your Gmail App Password       |

### Step 5 — Enable GitHub Actions

1. Go to the **Actions** tab in your forked repo
2. Click **"I understand my workflows, go ahead and enable them"**
3. The scraper will now run every 15 minutes automatically ✅

### Step 6 — Run the bot locally (for setup)

```bash
# Clone your fork
git clone https://github.com/YOUR_USERNAME/amul-tracker
cd amul-tracker

# Install dependencies
pip install -r requirements.txt
playwright install chromium

# Set your bot token
export BOT_TOKEN="your_token_here"
export GMAIL_USER="you@gmail.com"
export GMAIL_PASS="your_app_password"

# Run the bot
python bot.py
```

Open Telegram, find your bot, send `/start` and configure your watchlist.

---

## Running the bot always-on (free) via Render.com

The bot only needs to run when you're configuring your watchlist — alerts come from the scraper. But if you want it always on:

1. Go to [render.com](https://render.com) → New → **Web Service**
2. Connect your GitHub repo
3. Set:
   - **Build command:** `pip install -r requirements.txt && playwright install chromium`
   - **Start command:** `python bot.py`
   - **Environment variables:** `BOT_TOKEN`, `GMAIL_USER`, `GMAIL_PASS`
4. Choose the **Free** plan

> ⚠️ Render free tier spins down after 15 min of inactivity — fine for a bot since Telegram's webhook will wake it up.

---

## File structure

```
amul-tracker/
├── bot.py           — Telegram bot (commands, watchlist UI)
├── scraper.py       — Scrapes Amul site, sends alerts
├── database.py      — SQLite helper
├── requirements.txt
├── tracker.db       — Created automatically on first run
└── .github/
    └── workflows/
        ├── scrape.yml  — Runs scraper every 15 min (FREE)
        └── bot.yml     — Manual bot runner (for testing)
```

---

## Telegram commands

| Command    | What it does                              |
|------------|-------------------------------------------|
| `/start`   | Welcome message                           |
| `/track`   | Pick products to watch (tap to toggle)    |
| `/list`    | See your watchlist + current stock status |
| `/remove`  | Remove a product from tracking            |
| `/email`   | Set your alert email                      |
| `/pincode` | Set your delivery pincode                 |
| `/help`    | Show this menu                            |

---

## Notes

- **Pincode:** Amul's availability varies by area. Set your pincode with `/pincode` so the scraper checks for your location.
- **First run:** Run `python scraper.py` once locally to populate the product list before using `/track`.
- **Playwright vs requests:** The scraper tries Playwright (full JS render) first. If not installed, it falls back to `requests` which may miss some stock statuses.
- **Rate limiting:** The scraper waits 15 minutes between runs. Don't reduce this or Amul may block your IP.
