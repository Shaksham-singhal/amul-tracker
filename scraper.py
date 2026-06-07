"""
Amul Protein Scraper
────────────────────
Fetches all products from shop.amul.com/en/browse/protein and updates the DB.
The site is JavaScript-rendered (StoreHippo), so we use Playwright for a
reliable render. Falls back to requests+BeautifulSoup if Playwright is missing.

Run manually:    python scraper.py
Run via GH Actions: triggered by .github/workflows/scrape.yml every 15 min.
"""

import os
import sys
import json
import logging
import smtplib
import asyncio
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime

import requests
from bs4 import BeautifulSoup

from database import Database

logging.basicConfig(
    format="%(asctime)s %(levelname)s %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

BASE_URL   = "https://shop.amul.com"
PROTEIN_URL = f"{BASE_URL}/en/browse/protein"

# Gmail credentials (set as env vars or in .env)
GMAIL_USER = os.environ.get("GMAIL_USER", "")
GMAIL_PASS = os.environ.get("GMAIL_PASS", "")   # Use an App Password, not your real password

# Telegram bot token (used to push messages from the scraper)
BOT_TOKEN = os.environ.get("BOT_TOKEN", "")


# ── Scraping ───────────────────────────────────────────────────────────────────

def scrape_with_requests() -> list[dict]:
    """Fallback scraper using requests. May miss JS-rendered stock badges."""
    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
        "Accept-Language": "en-IN,en;q=0.9",
    }
    resp = requests.get(PROTEIN_URL, headers=headers, timeout=30)
    resp.raise_for_status()
    return parse_html(resp.text)


def scrape_with_playwright(pincode: str = "") -> list[dict]:
    """Primary scraper — uses a headless browser for full JS rendering."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
            locale="en-IN",
        )
        page = context.new_page()
        page.goto(PROTEIN_URL, wait_until="networkidle", timeout=60_000)

        # Set pincode if provided (Amul uses a modal / cookie for this)
        if pincode:
            try:
                # Try clicking the pincode selector
                page.click("text=Select Pincodes", timeout=3000)
                page.fill("input[placeholder*='pincode'], input[placeholder*='Pincode']", pincode)
                page.keyboard.press("Enter")
                page.wait_for_timeout(2000)
            except Exception:
                pass  # Continue without pincode — better than crashing

        # Wait for at least one product card
        page.wait_for_selector(".product-item, .product-card, [class*='product']", timeout=15_000)

        html = page.content()
        browser.close()

    return parse_html(html)


def parse_html(html: str) -> list[dict]:
    """Parse product cards from rendered HTML."""
    soup = BeautifulSoup(html, "html.parser")
    products = []

    # StoreHippo renders products in <li> or <div> with class containing "product"
    # We look for anchor tags that lead to /en/product/ paths
    seen_urls = set()
    for a_tag in soup.find_all("a", href=True):
        href = a_tag["href"]
        if "/en/product/" not in href:
            continue
        url = href if href.startswith("http") else BASE_URL + href
        if url in seen_urls:
            continue
        seen_urls.add(url)

        # Walk up to find the card container
        card = a_tag
        for _ in range(6):
            card = card.parent
            if card is None:
                break
            card_text = card.get_text(" ", strip=True)
            # A card usually has a price (₹) and the product name
            if "₹" in card_text or "MRP" in card_text:
                break

        if card is None:
            continue

        card_text = card.get_text(" ", strip=True)

        # Product name — usually the first meaningful text in the card
        name = ""
        for tag in card.find_all(["h2", "h3", "h4", "p", "div", "span"]):
            t = tag.get_text(strip=True)
            if len(t) > 10 and "₹" not in t and "MRP" not in t and "USP" not in t:
                name = t[:100]
                break

        if not name:
            # Fall back: use the URL slug
            name = href.split("/en/product/")[-1].replace("-", " ").replace("|", "").strip().title()

        # Price
        price = ""
        for tag in card.find_all(text=True):
            if "₹" in tag and any(c.isdigit() for c in tag):
                price = tag.strip()
                break

        # Stock status — "SOLD OUT" button means out of stock
        card_html = str(card).lower()
        in_stock = "sold out" not in card_html and "notify me" not in card_html

        products.append({
            "name": name,
            "url": url,
            "price": price,
            "in_stock": in_stock,
        })

    logger.info(f"Parsed {len(products)} products from HTML")
    return products


def fetch_products(pincode: str = "") -> list[dict]:
    """Try Playwright first, fall back to requests."""
    try:
        import playwright  # noqa: F401
        logger.info("Using Playwright (full JS render)")
        return scrape_with_playwright(pincode)
    except ImportError:
        logger.warning("Playwright not installed — using requests (may miss some stock statuses)")
        return scrape_with_requests()


# ── Notifications ──────────────────────────────────────────────────────────────

def send_email_alert(to_email: str, product_name: str, product_url: str):
    """Send a Gmail alert for a product that came back in stock."""
    if not GMAIL_USER or not GMAIL_PASS:
        logger.warning("Gmail credentials not set — skipping email")
        return

    msg = MIMEMultipart("alternative")
    msg["Subject"] = f"🛒 Back in stock: {product_name}"
    msg["From"]    = GMAIL_USER
    msg["To"]      = to_email

    html_body = f"""
    <html><body style="font-family:sans-serif;padding:20px">
      <h2 style="color:#2e7d32">✅ {product_name} is back in stock!</h2>
      <p>Your tracked Amul product is now available on their website.</p>
      <a href="{product_url}" style="
        display:inline-block;
        background:#2e7d32;
        color:white;
        padding:12px 24px;
        border-radius:6px;
        text-decoration:none;
        font-weight:bold;
        margin:16px 0
      ">Buy now on Amul →</a>
      <p style="color:#666;font-size:13px">
        This alert was sent by your Amul Protein Tracker bot.<br>
        To stop tracking this product, use /remove in the Telegram bot.
      </p>
    </body></html>
    """

    msg.attach(MIMEText(html_body, "html"))

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(GMAIL_USER, GMAIL_PASS)
            server.sendmail(GMAIL_USER, to_email, msg.as_string())
        logger.info(f"Email sent to {to_email} for: {product_name}")
    except Exception as e:
        logger.error(f"Failed to send email to {to_email}: {e}")


def send_telegram_alert(chat_id: int, product_name: str, product_url: str):
    """Send a Telegram message via HTTP (no bot library needed in scraper)."""
    if not BOT_TOKEN:
        return
    try:
        requests.post(
            f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
            json={
                "chat_id": chat_id,
                "text": (
                    f"🟢 *{product_name}* is back in stock!\n\n"
                    f"[Buy now on Amul]({product_url})"
                ),
                "parse_mode": "Markdown",
                "disable_web_page_preview": False,
            },
            timeout=10,
        )
        logger.info(f"Telegram alert sent to {chat_id} for: {product_name}")
    except Exception as e:
        logger.error(f"Telegram alert failed for {chat_id}: {e}")


# ── Main scrape loop ───────────────────────────────────────────────────────────

def run_scrape():
    db = Database()
    logger.info(f"Scrape started at {datetime.now().isoformat()}")

    # Gather unique pincodes from all users to scrape per-pincode if needed
    # For simplicity: use the most common pincode, or scrape without one
    users = db.get_all_users()
    pincodes = [u["pincode"] for u in users if u.get("pincode")]
    pincode = pincodes[0] if pincodes else ""  # Use first pincode found

    try:
        products = fetch_products(pincode)
    except Exception as e:
        logger.error(f"Scrape failed: {e}")
        db.close()
        return

    if not products:
        logger.warning("No products found — the site structure may have changed")
        db.close()
        return

    alerts_sent = 0

    for p in products:
        # Check previous status BEFORE updating
        prev_status = db.get_product_prev_status(p["url"])
        product_id  = db.upsert_product(p["name"], p["url"], p["price"], p["in_stock"])

        # Notify if: was OUT of stock before, now IN stock
        just_restocked = (prev_status is not None) and (not prev_status) and p["in_stock"]

        if just_restocked:
            logger.info(f"RESTOCKED: {p['name']}")
            watchers = db.get_watchers_for_product(product_id)
            for watcher in watchers:
                send_telegram_alert(watcher["chat_id"], p["name"], p["url"])
                if watcher.get("email"):
                    send_email_alert(watcher["email"], p["name"], p["url"])
                alerts_sent += 1

    logger.info(
        f"Scrape complete. {len(products)} products checked. "
        f"{alerts_sent} alert(s) sent."
    )
    db.close()


if __name__ == "__main__":
    run_scrape()
