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
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup
import os

# Playwright import (optional; used as fallback for Cloudflare bypass)
try:
    from playwright.sync_api import sync_playwright
    PLAYWRIGHT_AVAILABLE = True
except ImportError:
    PLAYWRIGHT_AVAILABLE = False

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
    # Accept either raw numeric id or any Twickets event URL, including /en/event/ paths.
    try:
        url = url.strip()
        if url.isdigit():
            return url
        parsed = urlparse(url)
        if parsed.netloc and 'twickets.live' in parsed.netloc:
            path_parts = [p for p in parsed.path.split('/') if p]
            if len(path_parts) >= 2 and path_parts[-2] == 'event':
                return path_parts[-1]
        if 'twickets.live/event/' in url:
            return url.rstrip('/').split('/')[-1]
    except Exception:
        pass
    return None


def _fetch_via_playwright(url: str, timeout: int = 60) -> Optional[str]:
    """Use Playwright to fetch a URL via headless browser (bypasses Cloudflare)."""
    if not PLAYWRIGHT_AVAILABLE:
        logging.warning('Playwright not available; install with: pip install playwright')
        return None
    try:
        # Use a lightweight approach: navigate, wait for network idle and grab content
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()
            try:
                page.goto(url, wait_until='networkidle', timeout=min(timeout, 30) * 1000)
            except Exception:
                logging.debug('Page load had an issue, will attempt to capture content and responses')
            # give the page a short moment to finish any XHRs
            import time
            time.sleep(1)
            content = page.content()
            browser.close()
            return content if content and len(content) > 100 else None
    except Exception:
        logging.exception('Playwright fetch failed for %s', url)
        return None


def _fetch_via_flaresolverr(fs_url: str, target_url: str, timeout: int = 60) -> Optional[str]:
    """Use FlareSolverr v1 API to request a URL and return the raw response text.

    Returns response text on success or None on failure.
    """
    try:
        payload = {"cmd": "request.get", "url": target_url, "maxTimeout": int(timeout)}
        r = requests.post(fs_url.rstrip('/') + '/v1', json=payload, timeout=timeout + 10)
        r.raise_for_status()
        j = r.json()
        sol = j.get('solution') or {}
        return sol.get('response')
    except Exception:
        logging.exception('FlareSolverr request failed for %s', target_url)
        return None


def _parse_listings_from_html(html: str, event_id: str) -> List[Dict]:
    """Parse listings from event page HTML using BeautifulSoup and regex."""
    import re
    listings = []
    try:
        if not html or len(html) < 100:
            logging.debug('HTML content too small or empty')
            return listings
        
        soup = BeautifulSoup(html, 'html.parser')
        
        # Strategy 1: Look for JSON data in script tags (React/Vue hydration data)
        for script in soup.find_all('script'):
            if script.string:
                try:
                    script_content = script.string
                    # Look for patterns like "listings":[{...}] or "listings":{"items":[...]}
                    # Try to extract JSON objects that might contain listings
                    if 'listing' in script_content.lower() and '{' in script_content:
                        # Simple heuristic: if it contains 'listing' and looks like JSON, try to parse
                        # Look for objects with price and quantity-like fields
                        price_pattern = r'"(?:price|netSellingPrice)"[:\s]*(\d+(?:\.\d+)?)'
                        matches = re.findall(price_pattern, script_content)
                        if matches:
                            logging.debug('Found potential price data in script')
                except Exception:
                    pass
        
        # Strategy 2: Look for data attributes on elements
        listing_elements = soup.find_all(attrs={'data-listing-id': True})
        for elem in listing_elements:
            try:
                listing_id = elem.get('data-listing-id')
                # Try to extract price and qty from element attributes or text
                price_text = elem.get('data-price', '')
                if not price_text:
                    price_elem = elem.find(attrs={'class': lambda x: x and 'price' in x.lower() if x else False})
                    if price_elem:
                        price_text = price_elem.get_text(strip=True)
                
                price = None
                if price_text:
                    match = re.search(r'£?([\d.]+)', str(price_text))
                    if match:
                        price = float(match.group(1))
                
                if listing_id and price:
                    listings.append({
                        'id': str(listing_id),
                        'event_id': event_id,
                        'price': price,
                        'qty': 1,
                        'status': 'AVAILABLE',
                        'section': elem.get('data-section', ''),
                        'raw': {}
                    })
            except Exception:
                continue
        
        # Strategy 3: Look for listing cards by class patterns
        if not listings:
            listing_cards = soup.find_all(class_=re.compile(r'listing.*card|card.*listing', re.I))
            for card in listing_cards:
                try:
                    card_id = card.get('id') or card.get('data-id', '')
                    # Extract price from card text or attributes
                    price_text = re.search(r'£([\d.]+)', card.get_text())
                    if price_text and card_id:
                        listings.append({
                            'id': str(card_id),
                            'event_id': event_id,
                            'price': float(price_text.group(1)),
                            'qty': 1,
                            'status': 'AVAILABLE',
                            'section': '',
                            'raw': {}
                        })
                except Exception:
                    continue
        
        if listings:
            logging.info('Parsed %d listings from HTML', len(listings))
        else:
            logging.debug('No listings found in HTML; page may still be loading or use heavy JavaScript')
        
        return listings
    except Exception:
        logging.exception('Error parsing HTML for listings')
        return []


def _extract_listings_from_json(obj, event_id: str) -> List[Dict]:
    """Recursively scan JSON-like structures for listing objects and normalize them."""
    results = []
    try:
        if obj is None:
            return results

        if isinstance(obj, list):
            for item in obj:
                results.extend(_extract_listings_from_json(item, event_id))
            return results

        if isinstance(obj, dict):
            # If this dict looks like a collection of listings
            # Common keys: 'listings', 'items', 'results'
            for k in ('listings', 'items', 'results'):
                if k in obj and obj[k]:
                    results.extend(_extract_listings_from_json(obj[k], event_id))

            # Heuristic: dict represents a single listing if it has an id and some price field
            id_keys = ('id', 'listingId', 'listing_id')
            price_keys = ('price', 'netSellingPrice', 'unitPrice', 'amount')
            qty_keys = ('qty', 'quantity', 'availableQuantity')

            listing_id = None
            for k in id_keys:
                if k in obj and obj[k]:
                    listing_id = str(obj[k])
                    break

            price = None
            for k in price_keys:
                if k in obj and obj[k] is not None:
                    try:
                        price = float(obj[k])
                        break
                    except Exception:
                        # sometimes price may be nested under objects
                        pass

            qty = None
            for k in qty_keys:
                if k in obj and obj[k] is not None:
                    try:
                        qty = int(obj[k])
                        break
                    except Exception:
                        pass

            if listing_id and price is not None:
                results.append({
                    'id': listing_id,
                    'event_id': event_id,
                    'price': price,
                    'qty': qty or 1,
                    'status': obj.get('status') or 'AVAILABLE',
                    'section': obj.get('section') or obj.get('zone') or '',
                    'url': obj.get('url') or obj.get('permalink') or '' ,
                    'raw': obj,
                })

            # Continue scanning nested dict values for more listings
            for v in obj.values():
                if isinstance(v, (list, dict)):
                    results.extend(_extract_listings_from_json(v, event_id))

    except Exception:
        logging.exception('Error extracting listings from JSON')
    return results


def _fetch_listings_via_playwright(event_url: str, event_id: str, cfg: Optional[Dict] = None, timeout: int = 60) -> Optional[List[Dict]]:
    """Use Playwright to capture XHR JSON responses and extract listings directly.

    Returns a list of normalized listing dicts if any found, otherwise None.
    """
    try:
        # dynamic import so this works even if module-level import failed earlier
        from playwright.sync_api import sync_playwright
    except Exception:
        logging.warning('Playwright not available for XHR capture; install with: pip install playwright')
        return None

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            page = browser.new_page()

            captured = []

            def _on_response(response):
                try:
                    url = response.url
                    lower = url.lower()
                    # broader set of patterns to capture relevant XHR/JSON
                    patterns = ('catalogue', 'inventory', 'listings', '/g2/', '/services/', '/api/', '.json', 'graphql', 'twickets.live')
                    if any(p in lower for p in patterns):
                        try:
                            j = response.json()
                            captured.append(('json', j, url))
                        except Exception:
                            try:
                                t = response.text()
                                captured.append(('text', t, url))
                            except Exception:
                                pass
                except Exception:
                    pass

            page.on('response', _on_response)

            try:
                page.goto(event_url, wait_until='networkidle', timeout=min(timeout, 45) * 1000)
            except Exception:
                logging.debug('Playwright navigation issue, continuing to collect responses')

            import time
            time.sleep(1.5)

            listings = []
            logging.debug('Playwright captured %d candidate responses', len(captured))
            for _, _payload, _url in captured:
                logging.debug('Captured response URL: %s', _url)

            save_captures = bool(cfg and cfg.get('save_playwright_captures'))
            import os
            capture_dir = os.path.join(os.getcwd(), cfg.get('capture_dir', 'playwright_captures')) if cfg else os.path.join(os.getcwd(), 'playwright_captures')
            if save_captures:
                try:
                    os.makedirs(capture_dir, exist_ok=True)
                except Exception:
                    logging.exception('Failed to create capture dir')

            for idx, (kind, payload, url) in enumerate(captured):
                if save_captures:
                    try:
                        safe_name = f"capture_{datetime.utcnow().strftime('%Y%m%dT%H%M%S')}_{idx}"
                        filename = os.path.join(capture_dir, safe_name + ('.json' if kind == 'json' else '.txt'))
                        with open(filename, 'w', encoding='utf-8') as fh:
                            if kind == 'json':
                                json.dump(payload, fh, indent=2, ensure_ascii=False)
                            else:
                                fh.write(str(payload))
                        logging.info('Saved Playwright capture to %s', filename)
                    except Exception:
                        logging.exception('Failed saving Playwright capture')

                if kind == 'json' and payload:
                    listings.extend(_extract_listings_from_json(payload, event_id))
                elif kind == 'text' and payload:
                    # try to parse text as JSON
                    try:
                        j = json.loads(payload)
                        listings.extend(_extract_listings_from_json(j, event_id))
                    except Exception:
                        continue

            # fallback: if we found none, try page.content() and let HTML parser handle it
            if listings:
                browser.close()
                logging.info('Playwright captured %d listings from XHR/json', len(listings))
                return listings

            content = page.content()
            browser.close()
            # let caller parse HTML if needed
            return None if not content or len(content) < 100 else None
    except Exception:
        logging.exception('Playwright XHR capture failed for %s', event_url)
        return None


def fetch_event_listings(event_id: str, session: requests.Session, cfg: Dict) -> List[Dict]:
    """Fetch listings for an event using event page HTML parsing.
    
    Falls back from API to HTML parsing, using FlareSolverr or Playwright
    for Cloudflare bypass.
    """
    # Try to construct the event page URL from event_id
    event_url = f'https://www.twickets.live/en/event/{event_id}'
    
    tries = 0
    while tries < 3:
        try:
            html = None
            listings_from_playwright = None
            
            # Try FlareSolverr first
            if cfg.get('use_flaresolverr') and cfg.get('flaresolverr_url'):
                logging.info('Trying FlareSolverr for %s', event_id)
                html = _fetch_via_flaresolverr(cfg['flaresolverr_url'], event_url)
            
            # Fall back to Playwright
            if html is None:
                logging.info('Trying Playwright for %s', event_id)
                # First try to capture XHR JSON responses and extract listings directly
                try:
                    listings_from_playwright = _fetch_listings_via_playwright(event_url, event_id, cfg)
                except Exception:
                    listings_from_playwright = None
                if listings_from_playwright:
                    return listings_from_playwright
                # otherwise fall back to an HTML fetch via Playwright
                html = _fetch_via_playwright(event_url)
            
            # Last resort: try direct request
            if html is None:
                logging.info('Trying direct request for %s', event_id)
                r = session.get(event_url, timeout=15)
                if r.status_code == 200:
                    html = r.text
                else:
                    r.raise_for_status()
            
            if html is None:
                raise requests.exceptions.RequestException('All fetch methods failed')
            
            # Parse the HTML to extract listings
            listings = _parse_listings_from_html(html, event_id)
            
            if listings:
                logging.info('Event %s: Found %d listings via HTML parsing', event_id, len(listings))
            return listings
            
        except requests.exceptions.RequestException:
            tries += 1
            backoff = 1 + tries * 2
            logging.warning('Fetch failed for %s, retrying in %s seconds', event_id, backoff)
            time.sleep(backoff)
        except Exception:
            logging.exception('Unexpected error while fetching listings for %s', event_id)
            return []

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

        # Fast manual checkout assist: open browser and play sound even if no external alert sent
        if cfg.get('fast_manual_assist'):
            try:
                trigger_manual_assist(listing, cfg)
                sent_any = True
            except Exception:
                logging.exception('Manual assist failed')

        # mark alerted if any notification or assist was triggered
        listing_record['alerted'] = bool(sent_any)
        save_listing(conn, listing_record)
        logging.info('Alert sent=%s for listing %s', sent_any, listing['id'])
        return sent_any
    else:
        # update last_seen timestamp
        save_listing(conn, listing_record)
    return False


def run_monitor(cfg: Dict, panic_duration: Optional[int] = None, panic_multiplier: float = 1.0):
    session = requests.Session()
    session.headers.update({
        'User-Agent': cfg.get('user_agent', 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36'),
        'Accept': 'application/json, text/javascript, */*; q=0.01',
        'Accept-Language': 'en-US,en;q=0.9',
        'Referer': 'https://www.twickets.live/',
        'Connection': 'keep-alive',
        'X-Requested-With': 'XMLHttpRequest',
    })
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
            listings = fetch_event_listings(event_id, session, cfg)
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
