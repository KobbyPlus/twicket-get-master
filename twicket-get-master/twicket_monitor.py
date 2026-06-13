"""
Twickets Monitor

Monitors Twickets event or artist pages and sends alerts when new listings
match user-configured filters. This is monitor-only and does NOT attempt to
purchase, hold, or bypass any protections. It respects polite intervals and
stores seen listings locally to avoid duplicate alerts.

Run: python twicket_monitor.py --config config.json
"""
import argparse
import json
import logging
import random
import sqlite3
import sys
import time
from datetime import datetime
from typing import Dict, List, Optional

import requests
from bs4 import BeautifulSoup

# Constants
DB_FILE = 'seen_listings.db'


def load_config(path: str) -> Dict:
    with open(path, 'r', encoding='utf-8') as f:
        return json.load(f)


def setup_db(db_path: str = DB_FILE):
    conn = sqlite3.connect(db_path)
    cur = conn.cursor()
    cur.execute('''
    CREATE TABLE IF NOT EXISTS listings (
        id TEXT PRIMARY KEY,
        event_id TEXT,
        price REAL,
        qty INTEGER,
        status TEXT,
        last_seen TEXT,
        alerted INTEGER DEFAULT 0
    )
    ''')
    conn.commit()
    return conn


def seen_listing(conn: sqlite3.Connection, listing_id: str) -> Optional[Dict]:
    cur = conn.cursor()
    cur.execute('SELECT id,price,qty,status,alerted,last_seen FROM listings WHERE id=?', (listing_id,))
    row = cur.fetchone()
    if row:
        return {'id': row[0], 'price': row[1], 'qty': row[2], 'status': row[3], 'alerted': bool(row[4]), 'last_seen': row[5]}
    return None


def save_listing(conn: sqlite3.Connection, listing: Dict):
    cur = conn.cursor()
    cur.execute('REPLACE INTO listings (id,event_id,price,qty,status,last_seen,alerted) VALUES (?,?,?,?,?,?,?)', (
        listing['id'], listing.get('event_id'), listing.get('price'), listing.get('qty'), listing.get('status'), listing.get('last_seen'), int(listing.get('alerted', False))
    ))
    conn.commit()


def send_discord(webhook: str, message: str) -> bool:
    try:
        payload = {'content': message}
        r = requests.post(webhook, json=payload, timeout=10)
        return r.status_code in (200, 204)
    except Exception:
        logging.exception('Discord alert failed')
        return False


def send_email(smtp_cfg: Dict, subject: str, body: str) -> bool:
    import smtplib
    from email.message import EmailMessage

    try:
        msg = EmailMessage()
        msg['From'] = smtp_cfg['from']
        msg['To'] = smtp_cfg['to']
        msg['Subject'] = subject
        msg.set_content(body)

        server = smtplib.SMTP(smtp_cfg.get('host', 'localhost'), smtp_cfg.get('port', 25), timeout=15)
        if smtp_cfg.get('starttls'):
            server.starttls()
        if smtp_cfg.get('username'):
            server.login(smtp_cfg['username'], smtp_cfg.get('password', ''))
        server.send_message(msg)
        server.quit()
        return True
    except Exception:
        logging.exception('Email alert failed')
        return False


def send_telegram(bot_token: str, chat_id: str, message: str) -> bool:
    try:
        url = f'https://api.telegram.org/bot{bot_token}/sendMessage'
        payload = {'chat_id': chat_id, 'text': message}
        r = requests.post(url, data=payload, timeout=10)
        return r.ok
    except Exception:
        logging.exception('Telegram alert failed')
        return False


def parse_event_id_from_url(url: str) -> Optional[str]:
    # Accept either full Twickets event URLs or raw numeric id
    try:
        if url.isdigit():
            return url
        if 'twickets.live/event/' in url:
            return url.rstrip('/').split('/')[-1]
    except Exception:
        pass
    return None


def fetch_event_listings(event_id: str, session: requests.Session, api_key: Optional[str] = None) -> List[Dict]:
    """Use Twickets public inventory listing endpoint. Returns list of simple listing dicts."""
    base = f'https://www.twickets.live/services/g2/inventory/listings/{event_id}'
    url = base + (f'?api_key={api_key}' if api_key else '')
    tries = 0
    while tries < 3:
        try:
            r = session.get(url, timeout=15)
            r.raise_for_status()
            data = r.json()
            out = []
            for item in data.get('responseData', []):
                listing_id = str(item.get('id'))
                # create a compact id
                out.append({
                    'id': listing_id,
                    'event_id': event_id,
                    'price': item.get('pricing', {}).get('prices', [{}])[0].get('netSellingPrice', 0) / 100.0 if item.get('pricing') else None,
                    'qty': int(item.get('splits', [0])[0]) if item.get('splits') else 1,
                    'status': item.get('type'),
                    'section': item.get('section'),
                    'raw': item
                })
            return out
        except requests.exceptions.RequestException:
            tries += 1
            backoff = 1 + tries * 2
            logging.warning('Fetch failed, retrying in %s seconds', backoff)
            time.sleep(backoff)
    logging.error('Failed to fetch listings for event %s after retries', event_id)
    return []


def trigger_manual_assist(listing: Dict, cfg: Dict):
    """Open the listing in a browser and play a local sound to help manual checkout.

    This function does NOT perform any automated checkout or submit payments.
    It simply helps the user reach the official listing quickly so they can
    complete checkout themselves.
    """
    url = listing.get('url') or f"https://www.twickets.live/block/{listing.get('id')}"
    # Open browser (user's default) which will use any existing logged-in session
    try:
        import webbrowser
        webbrowser.open(url, new=2)
        logging.info('Opened browser to %s', url)
    except Exception:
        logging.exception('Failed to open browser')

    # Play a loud local sound on Windows (winsound) or fallback to beep
    if cfg.get('play_sound'):
        try:
            import platform
            if platform.system() == 'Windows':
                import winsound
                sound_file = cfg.get('sound_file')
                if sound_file:
                    winsound.PlaySound(sound_file, winsound.SND_FILENAME | winsound.SND_ASYNC)
                else:
                    # burst of beeps
                    for _ in range(3):
                        winsound.Beep(1500, 400)
                        time.sleep(0.1)
            else:
                # simple terminal bell fallback
                print('\a')
        except Exception:
            logging.exception('Failed to play sound')


def alert_if_match(conn: sqlite3.Connection, cfg: Dict, listing: Dict):
    # Basic filter checks
    max_price = cfg.get('max_price')
    min_qty = cfg.get('min_quantity', 1)
    if listing.get('price') is None:
        return False
    if max_price and listing['price'] > max_price:
        return False
    if listing.get('qty', 1) < min_qty:
        return False

    # check seen
    seen = seen_listing(conn, listing['id'])
    now = datetime.utcnow().isoformat()
    listing_record = {
        'id': listing['id'],
        'event_id': listing.get('event_id'),
        'price': listing.get('price'),
        'qty': listing.get('qty'),
        'status': listing.get('status'),
        'last_seen': now,
        'alerted': seen.get('alerted') if seen else False
    }

    # If not seen before, or price/qty/status changed, and not already alerted, send alert
    changed = False
    if not seen:
        changed = True
    else:
        if listing['price'] != seen['price'] or listing['qty'] != seen['qty'] or listing['status'] != seen['status']:
            changed = True

    # Avoid duplicate alerts: if already alerted for this exact listing, skip
    if seen and seen.get('alerted'):
        changed = False

    if changed:
        ts = datetime.utcnow().isoformat()
        listing_url = listing.get('url') or f"https://www.twickets.live/block/{listing.get('id')}"
        event_display = listing.get('event_name') or listing.get('event_id')
        message = (
            f"Twickets alert: event={event_display} "
            f"price={listing.get('price')} qty={listing.get('qty')} section={listing.get('section')} "
            f"url={listing_url} timestamp={ts}"
        )
        # Provide an explicit 'Buy manually here' link text for message bodies
        buy_text = cfg.get('buy_button_text', 'Buy manually here')
        message_with_link = message + f" ({buy_text}: {listing_url})"
        sent_any = False
        methods = cfg.get('alert_methods', [])
        if 'discord' in methods and cfg.get('discord_webhook'):
            sent_any = send_discord(cfg['discord_webhook'], message_with_link) or sent_any
        if 'email' in methods and cfg.get('smtp'):
            sent_any = send_email(cfg['smtp'], 'Twickets Alert', message_with_link) or sent_any
        if 'telegram' in methods and cfg.get('telegram'):
            sent_any = send_telegram(cfg['telegram']['bot_token'], cfg['telegram']['chat_id'], message_with_link) or sent_any

        # mark alerted if any sent
        listing_record['alerted'] = bool(sent_any)
        save_listing(conn, listing_record)
        logging.info('Alert sent=%s for listing %s', sent_any, listing['id'])
        # Fast manual checkout assist: open browser and play sound
        if cfg.get('fast_manual_assist'):
            try:
                trigger_manual_assist(listing, cfg)
            except Exception:
                logging.exception('Manual assist failed')
        return sent_any
    else:
        # update last_seen timestamp
        save_listing(conn, listing_record)
    return False


def run_monitor(cfg: Dict, panic_duration: Optional[int] = None, panic_multiplier: float = 1.0):
    session = requests.Session()
    session.headers.update({'User-Agent': cfg.get('user_agent', 'twicket-monitor/1.0')})
    # polite retry/backoff built into fetch_event_listings

    conn = setup_db(cfg.get('db_file', DB_FILE))

    events = cfg.get('events', [])
    interval = cfg.get('check_interval_seconds', 30)

    logging.info('Starting monitor: %d events, interval=%ss', len(events), interval)

    panic_end = time.time() + panic_duration if panic_duration and panic_duration > 0 else None

    while True:
        for e in events:
            event_id = parse_event_id_from_url(str(e.get('url') or e.get('id')))
            if not event_id:
                logging.warning('Could not parse event id from %s', e)
                continue
            listings = fetch_event_listings(event_id, session, cfg.get('api_key'))
            logging.info('Event %s: %d listings fetched', event_id, len(listings))
            for l in listings:
                # attach event metadata so alerts can include event name when available
                l['event_name'] = e.get('name') or e.get('title') or event_id
                try:
                    alert_if_match(conn, cfg, l)
                except Exception:
                    logging.exception('Error processing listing %s', l.get('id'))

            # random polite delay between events to avoid hammering
            time.sleep(random.uniform(0.5, 1.5))

        # Determine effective interval; panic mode temporarily speeds checks but enforces a safe minimum
        safe_min = cfg.get('min_interval_seconds', 1)
        effective_multiplier = 1.0
        now = time.time()
        if panic_end and now < panic_end:
            # apply panic multiplier (reduce wait) but keep above safe_min
            effective_multiplier = max(0.2, float(panic_multiplier))
        elif cfg.get('safe_mode'):
            effective_multiplier = random.uniform(2.0, 3.0)
        else:
            effective_multiplier = random.uniform(0.9, 1.2)

        next_wait = max(safe_min, interval * effective_multiplier)
        logging.info('Sleeping for %.1f seconds (multiplier=%.2f)', next_wait, effective_multiplier)
        time.sleep(next_wait)


def test_alerts(cfg: Dict, simulate_listing: bool = False):
    # Send a test alert via configured channels; optionally simulate a real listing
    conn = setup_db(cfg.get('db_file', DB_FILE))
    message = 'Test alert from twicket-monitor at ' + datetime.utcnow().isoformat()
    sent = []
    if cfg.get('discord_webhook'):
        sent.append(('discord', send_discord(cfg['discord_webhook'], message)))
    if cfg.get('smtp'):
        sent.append(('email', send_email(cfg['smtp'], 'Test Twickets Alert', message)))
    if cfg.get('telegram'):
        sent.append(('telegram', send_telegram(cfg['telegram']['bot_token'], cfg['telegram']['chat_id'], message)))
    for name, ok in sent:
        logging.info('Test alert %s: %s', name, ok)

    if simulate_listing:
        # Build a simulated listing that passes filters
        sim = {
            'id': 'SIM-TEST-1',
            'event_id': (cfg.get('events') or [{}])[0].get('id') or (cfg.get('events') or [{}])[0].get('url'),
            'price': cfg.get('max_price', 50.0) if cfg.get('max_price') else 20.0,
            'qty': cfg.get('min_quantity', 1) if cfg.get('min_quantity') else 1,
            'status': 'AVAILABLE',
            'section': 'Test Section',
            'url': (cfg.get('events') or [{}])[0].get('url') or ''
        }
        logging.info('Simulating listing: %s', sim)
        alert_if_match(conn, cfg, sim)


def main():
    parser = argparse.ArgumentParser(description='Twickets monitoring tool (alerts only).')
    parser.add_argument('--config', '-c', default='config.json', help='Path to JSON config file')
    parser.add_argument('--test-alert', action='store_true', help='Send test alerts then exit')
    parser.add_argument('--simulate-listing', action='store_true', help='When used with --test-alert, simulate a ticket listing')
    parser.add_argument('--panic-duration', type=int, default=0, help='Temporarily speed up checks for N seconds')
    parser.add_argument('--panic-multiplier', type=float, default=0.5, help='Multiplier applied to interval during panic (smaller=faster)')
    args = parser.parse_args()

    cfg = load_config(args.config)

    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s')

    if args.test_alert:
        test_alerts(cfg, simulate_listing=args.simulate_listing)
        return

    try:
        run_monitor(cfg, panic_duration=args.panic_duration, panic_multiplier=args.panic_multiplier)
    except KeyboardInterrupt:
        logging.info('Exiting by user request')


if __name__ == '__main__':
    main()
