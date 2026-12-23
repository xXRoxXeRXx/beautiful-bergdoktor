"""
Shared Telegram notification formatting and sending used by both the bot and the web interface.
"""
from datetime import date, datetime
import html
import json
import logging
import re
import urllib.error
import urllib.request

from checker import sanitize_booking_url
from models import CheckResult

logger = logging.getLogger(__name__)

# How far away the earliest slot may be for each urgency label in notifications
SHORT_TERM_DAYS = 14
MEDIUM_TERM_DAYS = 60

# Telegram rejects longer texts. It counts after stripping the HTML, so measuring the
# raw message stays on the safe side.
TELEGRAM_MAX_LENGTH = 4096

_TELEGRAM_TOKEN_RE = re.compile(r'^\d+:[A-Za-z0-9_-]{20,}$')
_TELEGRAM_CHAT_ID_RE = re.compile(r'^(?:-?\d{1,20}|@[A-Za-z][A-Za-z0-9_]{4,})$')


def is_valid_telegram_token(token: str) -> bool:
    """Return True if *token* matches the expected Telegram Bot API token format."""
    return bool(token and _TELEGRAM_TOKEN_RE.match(token))


def is_valid_telegram_chat_id(chat_id: str) -> bool:
    """Return True if *chat_id* is a numeric Telegram chat ID or an @channelname."""
    return bool(chat_id and _TELEGRAM_CHAT_ID_RE.match(str(chat_id)))


def send_telegram_message(token: str, chat_id: str, message: str) -> tuple:
    """Send a Telegram message via HTTP POST. Returns (sent, error)."""
    if not is_valid_telegram_token(token):
        return False, 'Ungültiges Telegram-Bot-Token-Format'
    if not is_valid_telegram_chat_id(chat_id):
        return False, 'Ungültige Telegram-Chat-ID'

    payload = json.dumps({
        'chat_id':                  chat_id,
        'text':                     message,
        'parse_mode':               'HTML',
        'disable_web_page_preview': True,
    }).encode('utf-8')
    req = urllib.request.Request(
        f'https://api.telegram.org/bot{token}/sendMessage',
        data=payload,
        headers={'Content-Type': 'application/json'},
        method='POST',
    )
    try:
        urllib.request.urlopen(req, timeout=10)
        return True, None
    except urllib.error.HTTPError as e:
        logger.error("Telegram API HTTP error: %s", e.code)
        return False, f'Telegram-API-Fehler (HTTP {e.code})'
    except urllib.error.URLError as e:
        logger.error("Telegram API network error: %s", type(e.reason).__name__)
        return False, 'Telegram-API nicht erreichbar'
    except Exception as e:
        logger.error("Telegram unexpected error: %s", type(e).__name__)
        return False, f'Telegram-Versand fehlgeschlagen ({type(e).__name__})'


def describe_earliest_slot(earliest_slot: date) -> tuple:
    """Return (urgency label, date text) for a notification about *earliest_slot*."""
    days_away = (earliest_slot - date.today()).days
    if days_away <= SHORT_TERM_DAYS:
        label = '🔴 Kurzfristig'
    elif days_away <= MEDIUM_TERM_DAYS:
        label = '🟡 Mittelfristig'
    else:
        label = '🟢 Langfristig'

    if days_away <= 0:
        relative = 'heute'
    elif days_away == 1:
        relative = 'morgen'
    else:
        relative = f'in {days_away} Tagen'
    return label, f'{earliest_slot.strftime("%d.%m.%Y")} ({relative})'


def format_availability_message(results: list[CheckResult], default_upcoming_days: int = 15,
                                now: datetime = None) -> str:
    """Build the HTML Telegram notification body for available doctor results."""
    timestamp = now or datetime.now()
    date_str = timestamp.strftime('%d.%m.%Y %H:%M')
    divider = '─' * 28
    message = (
        '🏥 <b>Arzttermin verfügbar!</b>\n'
        f'<i>{date_str} Uhr</i>\n'
        f'{divider}\n\n'
    )

    for result in results:
        doctor = result.doctor
        slots = result.slots_total
        days = result.upcoming_days if result.upcoming_days is not None else default_upcoming_days
        urgency, earliest_text = describe_earliest_slot(result.earliest_slot)
        slot_word = f'{slots} freier Termin' if slots == 1 else f'{slots} freie Termine'
        # M-4: sanitize booking_url and escape doctor.name before embedding in Telegram HTML
        safe_url = sanitize_booking_url(doctor.booking_url)
        safe_name = html.escape(doctor.name)
        message += (
            f'{urgency} · <b>{safe_name}</b>\n'
            f'📅 {slot_word} in den nächsten {days} Tagen\n'
            f'🗓 Nächster Termin: {earliest_text}\n'
            f'👉 <a href="{safe_url}">Jetzt buchen</a>\n\n'
        )

    message += f'{divider}\n🤖 <i>Der BergdoktorBot</i>'
    return message


def build_availability_messages(results: list[CheckResult], default_upcoming_days: int = 15,
                                now: datetime = None) -> list[tuple[str, list[CheckResult]]]:
    """Split *results* into Telegram-sized messages, each paired with the results it covers."""
    now = now or datetime.now()
    messages = []
    for result in results:
        if messages:
            batch = messages[-1][1] + [result]
            text = format_availability_message(batch, default_upcoming_days, now)
            if len(text) <= TELEGRAM_MAX_LENGTH:
                messages[-1] = (text, batch)
                continue
        messages.append(
            (format_availability_message([result], default_upcoming_days, now), [result])
        )
    return messages
