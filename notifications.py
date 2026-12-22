"""
Shared Telegram notification formatting and sending used by both the bot and the web interface.
"""
from datetime import date, datetime
import json
import urllib.request

from checker import sanitize_booking_url
from models import CheckResult

# How far away the earliest slot may be for each urgency label in notifications
SHORT_TERM_DAYS = 14
MEDIUM_TERM_DAYS = 60


def send_telegram_message(token: str, chat_id: str, message: str) -> tuple:
    """Send a Telegram message via HTTP POST. Returns (sent, error)."""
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
    except Exception as e:
        return False, str(e)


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
        # M-4: sanitize booking_url before embedding in Telegram HTML
        safe_url = sanitize_booking_url(doctor.booking_url)
        message += (
            f'{urgency} · <b>{doctor.name}</b>\n'
            f'📅 {slot_word} in den nächsten {days} Tagen\n'
            f'🗓 Nächster Termin: {earliest_text}\n'
            f'👉 <a href="{safe_url}">Jetzt buchen</a>\n\n'
        )

    message += f'{divider}\n🤖 <i>Der BergdoktorBot</i>'
    return message
