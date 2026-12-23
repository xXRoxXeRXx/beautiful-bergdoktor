"""
Shared helper functions used across web blueprints.
"""
import os

import database as db
from checker import MAX_UPCOMING_DAYS
from models import CheckResult
from notifications import build_availability_messages, send_telegram_message


def get_default_upcoming_days(settings: dict | None = None) -> int:
    """Return the configured global upcoming_days, clamped to [0, MAX_UPCOMING_DAYS]."""
    if settings is None:
        settings = db.get_settings()
    try:
        days = int(settings.get('upcoming_days', '15'))
    except ValueError:
        days = 15
    return max(0, min(MAX_UPCOMING_DAYS, days))


def parse_upcoming_days(form, default: int = 15) -> int:
    """Parse and clamp `upcoming_days` from a submitted form."""
    try:
        upcoming_days = int(form.get('upcoming_days', str(default)))
    except ValueError:
        upcoming_days = default
    return max(0, min(MAX_UPCOMING_DAYS, upcoming_days))


def build_and_send_telegram(results: list[CheckResult], upcoming_days: int = 15):
    """Build a Telegram message from check results and send it. Returns (sent, error)."""
    settings = db.get_settings()
    token = settings.get('telegram_bot_token') or os.getenv('TELEGRAM_BOT_TOKEN', '')
    chat_id = settings.get('telegram_chat_id') or os.getenv('TELEGRAM_CHAT_ID', '')

    if not (token and chat_id):
        return False, 'Telegram-Token oder Chat-ID nicht konfiguriert'

    available = [r for r in results if r.success and r.slots_exist]
    if not available:
        return False, 'Keine Slots gefunden – keine Nachricht gesendet'

    messages = build_availability_messages(available, default_upcoming_days=upcoming_days)
    for already_sent, (message, _) in enumerate(messages):
        sent, error = send_telegram_message(token, chat_id, message)
        if not sent:
            if already_sent:
                error = f'{error} – nur {already_sent} von {len(messages)} Nachrichten gesendet'
            return False, error
    return True, None
