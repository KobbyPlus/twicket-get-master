<!--
Premium README for twicket-monitor
Designed to be beginner-friendly, professional, and easy to follow.
-->

# 🎟️ Twicket Monitor — Manual-Assist Ticket Alerts

> Get notified the moment a ticket matching your filters appears on Twickets —
> open the listing instantly and buy manually. No automation of purchases.

[![Status](https://img.shields.io/badge/status-stable-brightgreen.svg)](https://github.com/)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Last Updated](https://img.shields.io/badge/last%20updated-2026--06--12-orange.svg)]()
[![Platform](https://img.shields.io/badge/platform-Windows%20%7C%20macOS%20%7C%20Linux-lightgrey.svg)]()

---

<!-- TOC -->
## Table of Contents

- 🚀 Features
- 📸 Screenshots
- 🎯 What This Project Does
- ⚙️ How It Works
- 📦 Installation
- 🖥️ First-Time Setup
- 🔧 Configuration Guide
- 🔔 Alert Setup (Discord / Telegram / Email)
- 📊 Monitoring Logic
- 🛡️ Safety & Rate Limiting
- 📁 Project Structure
- 🧪 Testing
- 🐛 Troubleshooting (20+ fixes)
- ❓ FAQ (25+ Q&A)
- 📚 Technical Deep Dive
- 🔄 Updating The Project
- 🤝 Contributing
- 📜 License

<!-- /TOC -->

---

## 🚀 Features

Each feature below includes what it does, why it matters, and how it works.

### ✅ Fast Manual Checkout Assist
- What it does: Opens the matching listing in your browser and plays a loud alert.
- Why it matters: Lets you claim a ticket manually faster than refreshing pages.
- How it works: The monitor detects new listings and triggers your OS default
  browser (reusing your logged-in session) and plays a local sound using
  platform APIs.

### 🔔 Multi-Channel Alerts (Discord / Email / Telegram)
- What it does: Sends instant notifications via your preferred channel(s).
- Why it matters: Multiple channels increase the chance that you’ll see the alert.
- How it works: Small, provider-specific functions post messages (Discord webhook,
  SMTP for email, Telegram Bot API) with listing details and a manual 'Buy' link.

### 🗄️ Persistent Seen-Listing Store (SQLite)
- What it does: Keeps track of listings already alerted to avoid duplicates.
- Why it matters: Prevents repeated alerts for the same listing and reduces noise.
- How it works: A compact SQLite database stores listing id, price, qty, status,
  last-seen timestamp, and whether it was alerted.

### ⏱️ Polite Randomized Delays & Safe Mode
- What it does: Randomizes polling intervals and provides a `safe_mode` for low-frequency checks.
- Why it matters: Reduces risk of triggering rate limits and is ethically respectful.
- How it works: Interval ranges and `min_interval_seconds` are respected; panic
  mode can temporarily reduce interval but not below a configured minimum.

### 🧪 Test & Simulation Mode
- What it does: Simulate a listing and run the full alert path locally.
- Why it matters: Confirm your alerts and manual-assist work without waiting.
- How it works: `--test-alert --simulate-listing` triggers internal functions
  to behave as if a real listing arrived.

---

## 📸 Screenshots

> (Placeholders — replace with real screenshots in your repo)

![Alert Example](docs/screenshots/alert_example.png)
![Config Example](docs/screenshots/config_example.png)

---

## 🎯 What This Project Does

Twicket Monitor watches Twickets event pages or artist searches, detects
new ticket listings that match your filters (price, quantity), and quickly
alerts you via Discord, Email, or Telegram. The tool helps you open the
official listing in your browser immediately so you can manually complete the purchase.

This repository intentionally avoids automated purchasing, CAPTCHA bypasses,
or any actions that would circumvent Twickets' protections. It is an alerting
assistant only.

---

## ⚙️ How It Works

High-level workflow:

```mermaid
flowchart TB
  A[Start Bot] --> B[Load config.json]
  B --> C[For each event: fetch listings]
  C --> D{New listing?}
  D -- No --> C
  D -- Yes --> E[Compare to DB]
  E -- Seen/No match --> C
  E -- Match & New --> F[Send Alerts]
  F --> G[Open browser + Play sound]
  G --> H[User completes purchase manually]
```

Why this design?
- Simple, robust, and auditable — alerts are deterministic and human-driven.
- SQLite persistence avoids re-alerting and keeps the runtime memory footprint small.

---

## 📦 Installation (Beginner-friendly)

This section assumes you are using Windows (PowerShell), macOS (Terminal), or Linux.
Follow the steps exactly and copy-paste the commands.

### 1) Install Python (3.10+)

- Windows: Download and run the official installer from https://python.org
  - During install, check "Add Python to PATH".

- macOS: Use Homebrew (recommended):

```bash
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
brew install python
```

- Linux (Ubuntu/Debian):

```bash
sudo apt update
sudo apt install python3 python3-venv python3-pip -y
```

Verify Python:

```bash
python --version
# or
python3 --version
```

### 2) Install Visual Studio Code (optional but recommended)

- Download VS Code: https://code.visualstudio.com/
- Install the Python extension by Microsoft inside VS Code (Extensions pane).

### 3) Clone the project from GitHub (or download ZIP)

If you have never used Git, click **Code → Download ZIP** on the GitHub page
and extract the folder. If you have Git installed:

```bash
git clone https://github.com/yourusername/twicket-monitor.git
cd twicket-monitor
```

### 4) Create and activate a virtual environment

Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

macOS / Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 5) Install dependencies

```bash
pip install -r twicket-get-master/requirements.txt
```

### 6) Run the bot (first run)

```bash
python twicket-get-master/twicket_monitor.py --config twicket-get-master/config.example.json
```

Stop the bot any time with Ctrl+C.

---

## 🖥️ First-Time Setup (Beginner guide)

1. Copy `config.example.json` to `config.json` in the project folder.
   - Windows PowerShell:

```powershell
Copy-Item twicket-get-master/config.example.json twicket-get-master/config.json
```

2. Open `config.json` in Notepad or VS Code and fill in your alert credentials
   (Discord webhook or SMTP or Telegram). See the **🔔 Alert Setup** section below
   for provider-specific instructions.

3. Update your `events` list with Twickets event URLs (or numeric IDs).

4. Choose `max_price`, `min_quantity`, `check_interval_seconds`, and
   `safe_mode` as desired.

5. Run `--test-alert --simulate-listing` to verify alerts and manual-assist.

---

## 🔧 Configuration Guide (All options explained)

Open `config.example.json` and copy values into `config.json`. Below explains
every option you will see.

| Option | Purpose | Example | Recommended | Common mistakes |
|---|---:|---|---|---|
| `api_key` | Optional Twickets API key if you have one | `""` | Leave blank unless you have a key | Putting other keys here (not Twickets API) |
| `events` | List of event objects with `url` or `id` | `[{"url":"https://www.twickets.live/event/123"}]` | Add one per event you want to monitor | Using artist name in `url` field instead of event URL |
| `max_price` | Max price to alert on | `100.00` | Slightly above your budget | Leaving blank when you want price limits enforced
| `min_quantity` | Minimum ticket quantity to alert | `1` | `1` or 2 depending on group | Using string instead of integer
| `alert_methods` | Which alert channels to use | `["discord","email"]` | Use multiple channels for redundancy | Typo in channel name
| `discord_webhook` | Discord incoming webhook URL | `https://discord.com/api/...` | From your server's Integrations | Using a browser-paste that includes surrounding text
| `smtp` | SMTP config block for email alerts | See example in `config.example.json` | Use a dedicated app password | Using full account password when 2FA is enabled
| `telegram` | Telegram `bot_token` and `chat_id` | See example | Use BotFather token | Chat id confusion (use `getUpdates`) |
| `check_interval_seconds` | Base polling interval (seconds) | `30` | `20–60` for standard use | Setting below 1 causes high request rate
| `min_interval_seconds` | Safety minimum interval (seconds) | `1` | `1–3` | Setting to `0` or ignoring panic mode constraints
| `safe_mode` | When true, increases interval to be quieter | `true` | `true` for long runs | Turning off during long-term unattended runs
| `fast_manual_assist` | Open browser + play sound on alert | `true` | `true` if you are at the computer | Leaving enabled on headless servers
| `play_sound` | Play a local sound when alert triggers | `true` | `true` | Using invalid `sound_file` path
| `sound_file` | Path to WAV to play (Windows) | `"C:/alert.wav"` | Leave `null` to use beeps | Using MP3 (not supported by winsound)

Tip: Keep `safe_mode` enabled when running 24/7 on a single machine.

---

## 🔔 Alert Setup (Provider guides)

### Discord (Incoming Webhook)

1. Open your Discord server, go to Server Settings → Integrations → Webhooks.
2. Create a webhook, copy the webhook URL.
3. Paste it into `discord_webhook` in `config.json` and add `"discord"` to `alert_methods`.

Example config snippet:

```json
"alert_methods": ["discord"],
"discord_webhook": "https://discord.com/api/webhooks/...."
```

Troubleshooting:
- 403 errors: webhook was deleted or missing permissions.
- Message not appearing: try pasting webhook URL into browser; it should return helpful JSON.

### Telegram (Bot API)

1. Create a bot via BotFather and get the `bot_token`.
2. Message the bot and use `https://api.telegram.org/bot<token>/getUpdates`
   to find your `chat_id`, or use `@userinfobot`.
3. Fill `telegram.bot_token` and `telegram.chat_id` in config and include `telegram` in `alert_methods`.

Example config snippet:

```json
"alert_methods": ["telegram"],
"telegram": {"bot_token": "123:ABC", "chat_id": "-1001234567890"}
```

Troubleshooting:
- Bot not responding: Ensure user started a chat with your bot.
- Wrong chat_id: Use `getUpdates` after sending a message to the bot.

### Email (SMTP)

1. Obtain SMTP details from your email provider (host, port, username, app password).
2. Fill the `smtp` block: `host`, `port`, `starttls`, `username`, `password`, `from`, `to`.

Example config snippet:

```json
"smtp": {
  "host": "smtp.example.com",
  "port": 587,
  "starttls": true,
  "username": "you@example.com",
  "password": "app-password",
  "from": "you@example.com",
  "to": "me@example.com"
}
```

Troubleshooting:
- Authentication failures: Use an app password when 2FA is enabled.
- Connection refused: Wrong port or host; test with another SMTP client.

---

## 📊 Monitoring Logic (Detailed)

1. The monitor fetches listings from Twickets' public listing endpoint for each event.
2. It normalizes the response into a compact listing object containing `id`, `price`, `qty`, `status`, and optional `section`.
3. Each listing is compared with the SQLite database:
   - If the id is new and matches filters, alert and mark as alerted.
   - If seen before, update `last_seen` and do not re-alert unless changed.

Benefits of this approach:
- Deterministic alerts (no duplicates)
- Low memory usage (DB-backed)
- Easy human-in-the-loop experience

---

## 🛡️ Safety & Rate Limiting

Guiding principle: Be polite and legal. Do not bypass CAPTCHAs, queues, or
logins. Respect Twickets' terms. The tool uses:

- Randomized delays between requests
- `safe_mode` to increase intervals
- `min_interval_seconds` to prevent overly aggressive polling

If you need higher frequency at your own risk, `--panic-duration` temporarily
reduces wait times but never goes below `min_interval_seconds`.

---

## 📁 Project Structure

```
twicket-get-master/
├─ twicket_monitor.py       # Main monitor script
├─ main.py                  # Deprecated auto-purchase script (left for reference)
├─ config.example.json      # Example configuration
├─ requirements.txt         # Python dependencies
├─ README.md                # This file
└─ seen_listings.db         # (created) SQLite store
```

---

## 🧪 Testing

Run a quick test that sends alerts (remote providers):

```bash
python twicket-get-master/twicket_monitor.py --config twicket-get-master/config.json --test-alert
```

Simulate a full listing arrival (alert + browser open + sound):

```bash
python twicket-get-master/twicket_monitor.py --config twicket-get-master/config.json --test-alert --simulate-listing
```

Run the monitor interactively:

```bash
python twicket-get-master/twicket_monitor.py --config twicket-get-master/config.json
```

Use `--panic-duration` to temporarily speed checks (respecting `min_interval_seconds`):

```bash
python twicket-get-master/twicket_monitor.py --config twicket-get-master/config.json --panic-duration 120 --panic-multiplier 0.5
```

---

## 🐛 Troubleshooting (20 common problems & solutions)

1. Problem: "No alerts arriving"
   - Solution: Run `--test-alert` to verify remote channels; check logs for errors.

2. Problem: "Discord webhook 403"
   - Solution: The webhook may be deleted; recreate and paste the new URL.

3. Problem: "SMTP authentication failed"
   - Solution: Use an app password if your account uses 2FA; verify host/port.

4. Problem: "Telegram bot not sending"
   - Solution: Start a chat with your bot, send a message, use `getUpdates` to find chat_id.

5. Problem: "Python not found"
   - Solution: Ensure Python is installed and added to PATH; run `python --version`.

6. Problem: "Dependencies fail to install"
   - Solution: Activate venv; ensure pip is up-to-date (`pip install -U pip`).

7. Problem: "Browser won't open"
   - Solution: Ensure the environment has a GUI; headless servers cannot open local browsers.

8. Problem: "Event URL invalid"
   - Solution: Use the full Twickets event URL or the numeric id; check for typos.

9. Problem: "No DB file created"
   - Solution: Check file permissions; the script creates `seen_listings.db` in CWD.

10. Problem: "Duplicate alerts still happening"
	- Solution: The DB row might be missing `alerted=1`; inspect DB with `sqlite3` and verify ids.

11. Problem: "Script exits with JSON decode error"
	- Solution: Twickets changed API format; enable logging around `fetch_event_listings` and paste the JSON to troubleshoot.

12. Problem: "Script is too chatty"
	- Solution: Enable `safe_mode` or increase `check_interval_seconds`.

13. Problem: "Too many requests / rate limited"
	- Solution: Increase interval, enable safe mode, and avoid running multiple instances.

14. Problem: "Sound doesn't play on macOS"
	- Solution: macOS fallback prints bell; configure a macOS-compatible sound playback if needed.

15. Problem: "Winsound error on non-Windows"
	- Solution: Enable `play_sound` only on Windows, or add a cross-platform player.

16. Problem: "I want SMS alerts"
	- Solution: Add Twilio support (we can implement this; it requires account SID/token).

17. Problem: "I closed browser before checkout"
	- Solution: Reopen the listing URL from the alert message saved in your logs or Discord.

18. Problem: "I accidentally deleted the DB"
	- Solution: The script will recreate it; previously alerted listings will be re-alerted.

19. Problem: "I see unexpected characters in messages"
	- Solution: Ensure UTF-8 encoding; some providers may escape characters differently.

20. Problem: "I want the monitor to run at startup"
	- Solution: Configure OS-specific autorun (Task Scheduler on Windows, launchd on macOS, systemd on Linux). Keep safe_mode enabled for long-term runs.

---

## ❓ FAQ (25 common questions)

1. Q: How often should I check?
   A: Default `30s` is reasonable. Use `20–60s` for normal usage; enable `safe_mode` for long runs.

2. Q: Can I monitor multiple events?
   A: Yes — add multiple objects to the `events` array in `config.json`.

3. Q: Why didn't I receive an alert?
   A: Check `--test-alert`, verify provider settings, and ensure the listing matched filters.

4. Q: Will this buy tickets automatically?
   A: No. This tool intentionally avoids any automated purchasing.

5. Q: Can the bot keep my browser logged in?
   A: No — it opens your default browser which reuses your existing browser session and cookies if you are already logged in.

6. Q: Can I run this on a headless server?
   A: Yes, but `fast_manual_assist` (browser open and sound) will be limited; consider remote notifications only.

7. Q: How do I find the Twickets event id?
   A: The id is the last path segment of the event URL, e.g., `.../event/1535073546`.

8. Q: What if Twickets changes their API?
   A: The tool may need updates; check logs for JSON errors and update `fetch_event_listings` parsing accordingly.

9. Q: Can I use this with a VPN?
   A: Yes — requests go through your machine’s network. Be mindful of region restrictions.

10. Q: How do I stop the bot?
	A: Press Ctrl+C in the terminal where it’s running.

11. Q: How are duplicates prevented?
	A: The SQLite DB records alerted listing ids with an `alerted` flag.

12. Q: Can I export alert history?
	A: This is not built-in yet; you can query the SQLite file using `sqlite3` or I can add a `list-db` command.

13. Q: Are webhooks secure?
	A: Keep webhook URLs private; anyone with the URL can post to your channel.

14. Q: Can I get SMS alerts?
	A: Not yet; Twilio integration is a planned feature.

15. Q: What OSs are supported?
	A: Windows, macOS, and Linux (some features like winsound are Windows-only).

16. Q: Can I filter by section or row?
	A: The monitor includes `section` in alerts; you can extend the code to filter by `section`.

17. Q: Can multiple people receive alerts?
	A: Yes — use a shared Discord channel or multiple `to` emails.

18. Q: How do I update the project?
	A: Pull latest from GitHub and restart the monitor. See the Updating section.

19. Q: Is there a GUI?
	A: Not currently. The project is CLI-based.

20. Q: Will I be blocked by Twickets?
	A: If you run very aggressive checks, you risk rate limits. Use `safe_mode` and `min_interval_seconds`.

21. Q: Where are logs written?
	A: Currently logs go to console; you can redirect output to a file when starting the script.

22. Q: Can the monitor run on a Raspberry Pi?
	A: Yes; ensure Python 3.10+ and adjust sound playback for Linux.

23. Q: How do I test email alerts?
	A: Use `--test-alert` and check your inbox or spam folder.

24. Q: Is there a Docker image?
	A: Not yet. Dockerizing is possible but be careful with browser assist features.

25. Q: Who maintains this project?
	A: (Replace with your name or org). Contributions welcome — see the Contributing section.

---

## 📚 Technical Deep Dive

### Architecture

- `twicket_monitor.py` — main entrypoint. Responsibilities:
  - Load config
  - Manage requests and session headers
  - Fetch listings, normalize data
  - Compare with DB and trigger alerts

### Database (SQLite)
- Table `listings(id PRIMARY KEY, event_id, price, qty, status, last_seen, alerted)`
- Benefits: simple, file-based, portable, no external DB server.

### Notification System
- Small adapters for each provider (Discord, SMTP, Telegram).
- Messages include a `Buy manually here` link for quick manual checkout.

### Error Handling & Logging
- Network calls are wrapped with retries and exponential backoff.
- Exceptions are logged; the monitor continues to run and process other events.

### Performance Optimization
- DB writes are minimal and use `REPLACE` to update rows efficiently.
- Requests use a single `requests.Session()` to reuse connections.

---

## 🔄 Updating The Project

1. Pull the latest changes:

```bash
git pull origin main
```

2. Update dependencies (if `requirements.txt` changed):

```bash
pip install -r requirements.txt --upgrade
```

3. Restart the monitor.

---

## 🤝 Contributing

Contributions are welcome. Please follow typical GitHub flow:

1. Fork the repo
2. Create a feature branch
3. Make changes, run tests
4. Submit a pull request with a clear description

Guidelines:
- Keep the manual-assist safety rules: no auto-purchase code.
- Add tests and update docs when behavior changes.

---

## 📜 License

This project is provided under the MIT License. See `LICENSE`.

---

If anything is unclear, I can now:
- Add a `list-db` CLI for inspecting the SQLite database,
- Add Twilio SMS support,
- Create example screenshots and a small video demo (local only).

Thank you for building responsibly — this tool helps people react faster
without automating purchases or bypassing protections.


