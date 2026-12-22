"""
Global settings routes (/settings).
"""
from flask import Blueprint, flash, redirect, render_template, request, url_for

import database as db
from web.helpers import get_default_upcoming_days, parse_upcoming_days
from web.security import csrf_protect, login_required

settings_bp = Blueprint('settings', __name__)


@settings_bp.route('/settings', methods=['GET', 'POST'])
@login_required
@csrf_protect
def settings():
    if request.method == 'POST':
        # Only pass the token if the user actually typed a new one (H-4)
        new_token = request.form.get('telegram_bot_token', '').strip()
        current = db.get_settings()
        token_to_save = new_token if new_token else current.get('telegram_bot_token', '')

        current_days = get_default_upcoming_days(current)
        upcoming_days = parse_upcoming_days(request.form, default=current_days)

        db.save_settings({
            'telegram_bot_token': token_to_save,
            'telegram_chat_id':   request.form.get('telegram_chat_id', '').strip(),
            'upcoming_days':      str(upcoming_days),
            'interval_minutes':   request.form.get('interval_minutes', '5').strip(),
        })
        flash('Einstellungen gespeichert', 'success')
        return redirect(url_for('settings.settings'))

    current = db.get_settings()
    return render_template('settings.html', settings=current)
