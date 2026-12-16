import html
import json
import os
import random
import re
import time
from pathlib import Path
from urllib.parse import urlencode

import requests
from bs4 import BeautifulSoup


# ==================================================
# EINSTELLUNGEN
# ==================================================

BASE_URL = "https://www.willhaben.at"

# Diese Werte kannst du anpassen
MIN_PRICE = 0
MAX_PRICE = 50000
KEYWORD = ""

# Datei, in der bereits bekannte Inserate gespeichert werden
SEEN_FILE = Path("seen_ads.json")

# Telegram-Daten werden aus GitHub Secrets geladen
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_TOKEN", "")
TELEGRAM_CHAT_ID = os.environ.get("TELEGRAM_CHAT_ID", "")

# HTTP-Kopfzeilen
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 "
        "(KHTML, like Gecko) "
        "Chrome/131.0 Safari/537.36"
    ),
    "Accept-Language": "de-DE,de;q=0.9,en;q=0.8",
}


# ==================================================
# EINSTELLUNGEN PRÜFEN
# ==================================================

def validate_config():
    if not TELEGRAM_TOKEN:
        raise RuntimeError(
            "TELEGRAM_TOKEN wurde nicht gesetzt."
        )

    if not TELEGRAM_CHAT_ID:
        raise RuntimeError(
            "TELEGRAM_CHAT_ID wurde nicht gesetzt."
        )


# ==================================================
# WILLHABEN-SUCHURL ERSTELLEN
# ==================================================

def build_search_url():
    params = {
        "rows": 30,
        "PRICE_FROM": MIN_PRICE,
        "PRICE_TO": MAX_PRICE,
    }

    if KEYWORD.strip():
        params["keyword"] = KEYWORD.strip()

    query = urlencode(params)

    return (
        f"{BASE_URL}/iad/gebrauchtwagen/"
        f"auto/gebrauchtwagenboerse?"
        f"{query}"
    )


# ==================================================
# BEREITS BEKANNTE INSERATE LADEN
# ==================================================

def load_seen_ads():
    if not SEEN_FILE.exists():
        return set()

    try:
        with SEEN_FILE.open(
            "r",
            encoding="utf-8"
        ) as file:
            data = json.load(file)

        if not isinstance(data, list):
            return set()

        return set(str(item) for item in data)

    except (
        OSError,
        json.JSONDecodeError
    ):
        print(
            "Warnung: seen_ads.json konnte "
            "nicht gelesen werden."
        )
        return set()


def save_seen_ads(seen_ads):
    temporary_file = SEEN_FILE.with_suffix(".tmp")

    with temporary_file.open(
        "w",
        encoding="utf-8"
    ) as file:
        json.dump(
            sorted(seen_ads),
            file,
            ensure_ascii=False,
            indent=2
        )

    temporary_file.replace(SEEN_FILE)


# ==================================================
# TELEGRAM-NACHRICHT SENDEN
# ==================================================

def send_telegram(message):
    telegram_url = (
        f"https://api.telegram.org/bot"
        f"{TELEGRAM_TOKEN}/sendMessage"
    )

    payload = {
        "chat_id": TELEGRAM_CHAT_ID,
        "text": message,
        "parse_mode": "HTML",
        "disable_web_page_preview": False,
    }

    try:
        response = requests.post(
            telegram_url,
            data=payload,
            timeout=20
        )

        response.raise_for_status()

        result = response.json()

        if not result.get("ok"):
            print(
                f"Telegram-Fehler: {result}"
            )
            return False

        return True

    except requests.RequestException as error:
        print(
            f"Telegram-Netzwerkfehler: {error}"
        )
        return False


# ==================================================
# TELEFONNUMMER AUS INSERAT SUCHEN
# ==================================================

def extract_phone_number(ad_url):
    try:
        response = requests.get(
            ad_url,
            headers=HEADERS,
            timeout=20
        )

        response.raise_for_status()

        page_text = response.text

        patterns = [
            (
                r"\+43[\s./-]?\d{1,4}"
                r"[\s./-]?\d{3,}"
                r"[\s./-]?\d{2,}"
            ),
            (
                r"0\d{1,4}[\s./-]?\d{3,}"
                r"[\s./-]?\d{2,}"
            ),
        ]

        for pattern in patterns:
            match = re.search(
                pattern,
                page_text
            )

            if match:
                phone = match.group(0)

                phone = re.sub(
                    r"\s+",
                    " ",
                    phone
                )

                return phone.strip()

    except requests.RequestException as error:
        print(
            "Detailseite konnte nicht geladen werden: "
            f"{error}"
        )

    return None


# ==================================================
# INSERATE VON WILLHABEN AUSLESEN
# ==================================================

def find_ads():
    search_url = build_search_url()

    print("Prüfe Willhaben:")
    print(search_url)

    response = requests.get(
        search_url,
        headers=HEADERS,
        timeout=20
    )

    response.raise_for_status()

    soup = BeautifulSoup(
        response.text,
        "html.parser"
    )

    ads = {}

    for link in soup.find_all(
        "a",
        href=True
    ):
        href = link.get("href", "")

        if "/iad/gebrauchtwagen/d/auto/" not in href:
            continue

        clean_href = href.split("?")[0]

        # Inserat-ID am Ende der URL finden
        match = re.search(
            r"-(\d+)/?$",
            clean_href
        )

        if not match:
            continue

        ad_id = match.group(1)

        title = link.get_text(
            " ",
            strip=True
        )

        if len(title) < 3:
            continue

        if clean_href.startswith("http"):
            full_url = clean_href
        else:
            full_url = BASE_URL + clean_href

        ads[ad_id] = {
            "id": ad_id,
            "title": title,
            "url": full_url,
        }

    return list(ads.values())


# ==================================================
# TELEGRAM-TEXT ERSTELLEN
# ==================================================

def create_message(ad, phone):
    safe_title = html.escape(
        ad["title"],
        quote=False
    )

    safe_url = html.escape(
        ad["url"],
        quote=True
    )

    message = (
        "🚗 <b>Neues Willhaben-Inserat</b>\n\n"
        f"<b>{safe_title}</b>\n"
    )

    if phone:
        safe_phone = html.escape(
            phone,
            quote=False
        )

        message += (
            f"📞 <b>Telefon:</b> "
            f"<code>{safe_phone}</code>\n"
        )
    else:
        message += (
            "📞 <i>Keine Telefonnummer gefunden</i>\n"
        )

    message += (
        f'\n🔗 <a href="{safe_url}">'
        "Inserat öffnen</a>"
    )

    return message


# ==================================================
# EINMALIGER BOT-LAUF
# ==================================================

def check_once():
    seen_ads = load_seen_ads()

    try:
        current_ads = find_ads()

    except requests.RequestException as error:
        print(
            f"Willhaben-Netzwerkfehler: {error}"
        )
        return

    except Exception as error:
        print(
            f"Fehler beim Lesen von Willhaben: {error}"
        )
        return

    print(
        f"{len(current_ads)} Inserate gefunden."
    )

    if not current_ads:
        print(
            "Keine Inserate gefunden."
        )
        return

    # Nur Inserate auswählen,
    # die noch nicht bekannt sind
    new_ads = [
        ad
        for ad in current_ads
        if ad["id"] not in seen_ads
    ]

    # Beim allerersten Lauf werden die aktuell
    # vorhandenen Inserate nur gespeichert
    if not SEEN_FILE.exists():
        for ad in current_ads:
            seen_ads.add(ad["id"])

        save_seen_ads(seen_ads)

        print(
            "Erster Lauf abgeschlossen."
        )
        print(
            "Vorhandene Inserate wurden gespeichert."
        )
        print(
            "Es wurden noch keine Nachrichten gesendet."
        )

        return

    if not new_ads:
        print(
            "Keine neuen Inserate gefunden."
        )
        return

    print(
        f"{len(new_ads)} neue Inserate gefunden."
    )

    for ad in reversed(new_ads):
        print(
            f"Verarbeite: {ad['title']}"
        )

        phone = extract_phone_number(
            ad["url"]
        )

        message = create_message(
            ad,
            phone
        )

        sent = send_telegram(message)

        if sent:
            seen_ads.add(ad["id"])
            save_seen_ads(seen_ads)

            print(
                "Telegram-Nachricht gesendet."
            )
        else:
            print(
                "Telegram-Nachricht konnte "
                "nicht gesendet werden."
            )

        # Kurze Pause zwischen Nachrichten
        time.sleep(
            random.uniform(1, 2)
        )

    print(
        "Einmaliger Lauf beendet."
    )


# ==================================================
# PROGRAMMSTART
# ==================================================

if __name__ == "__main__":
    try:
        validate_config()
        check_once()

    except KeyboardInterrupt:
        print(
            "Programm manuell beendet."
        )

    except Exception as error:
        print(
            f"Programmfehler: {error}"
        )
        raise
