"""
Global settings routes (/settings).
"""
from flask import Blueprint, flash, redirect, render_template, request, url_for

import database as db
from notifications import is_valid_telegram_chat_id, is_valid_telegram_token
from web.helpers import get_default_upcoming_days, parse_upcoming_days
from web.security import csrf_protect, login_required

settings_bp = Blueprint('settings', __name__)


def _parse_interval_minutes(raw_value: str, default: int = 5) -> int:
    """Parse and clamp interval_minutes to the allowed range."""
    try:
        minutes = int(raw_value)
    except (TypeError, ValueError):
        minutes = default
    return max(db.MIN_INTERVAL_MINUTES, min(db.MAX_INTERVAL_MINUTES, minutes))


@settings_bp.route('/settings', methods=['GET', 'POST'])
@login_required
@csrf_protect
def settings():
    if request.method == 'POST':
        # Only pass the token if the user actually typed a new one (H-4)
        new_token = request.form.get('telegram_bot_token', '').strip()
        chat_id = request.form.get('telegram_chat_id', '').strip()
        current = db.get_settings()
        # Shown again on errors so no input is lost (except the token, which is never echoed)
        submitted = {
            **current,
            'telegram_chat_id': chat_id,
            'upcoming_days':    request.form.get('upcoming_days', current.get('upcoming_days')),
            'interval_minutes': request.form.get('interval_minutes', current.get('interval_minutes')),
        }

        if new_token and not is_valid_telegram_token(new_token):
            flash('Ungültiges Telegram-Bot-Token-Format.', 'error')
            return render_template('settings.html', settings=submitted), 400

        if chat_id and not is_valid_telegram_chat_id(chat_id):
            flash('Ungültige Telegram-Chat-ID (Zahl, optional mit führendem Minus, oder @kanalname).', 'error')
            if new_token:
                flash('Bitte den neuen Bot-Token erneut eingeben – er wurde nicht gespeichert.', 'error')
            return render_template('settings.html', settings=submitted), 400

        token_to_save = new_token if new_token else current.get('telegram_bot_token', '')

        current_days = get_default_upcoming_days(current)
        upcoming_days = parse_upcoming_days(request.form, default=current_days)
        current_interval = _parse_interval_minutes(current.get('interval_minutes', '5'))
        interval_minutes = _parse_interval_minutes(
            request.form.get('interval_minutes', str(current_interval)).strip(),
            default=current_interval,
        )

        db.save_settings({
            'telegram_bot_token': token_to_save,
            'telegram_chat_id':   chat_id,
            'upcoming_days':      str(upcoming_days),
            'interval_minutes':   str(interval_minutes),
        })
        flash('Einstellungen gespeichert', 'success')
        return redirect(url_for('settings.settings'))

    current = db.get_settings()
    return render_template('settings.html', settings=current)
