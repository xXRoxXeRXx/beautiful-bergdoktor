"""
Dashboard and quick-test routes (/, /run-test).
"""
from datetime import datetime
from flask import Blueprint, jsonify, render_template

import database as db
from checker import check_and_log_doctor
from web.helpers import build_and_send_telegram, get_default_upcoming_days
from web.security import csrf_protect, login_required

dashboard_bp = Blueprint('dashboard', __name__)


@dashboard_bp.route('/')
@login_required
def dashboard():
    doctors = db.get_all_doctors()
    logs = db.get_logs(limit=10)
    settings = db.get_settings()
    return render_template('dashboard.html',
                           doctors=doctors, logs=logs, settings=settings)


@dashboard_bp.route('/run-test', methods=['POST'])
@login_required
@csrf_protect
def run_test():
    """Trigger a full check run, log results and send Telegram if slots found."""
    default_days = get_default_upcoming_days()

    doctors = db.get_active_doctors()
    results = [check_and_log_doctor(doctor, default_days, db.add_log) for doctor in doctors]

    tg_sent, tg_error = build_and_send_telegram(results, default_days)

    return jsonify({
        'results': [{
            'name':          r['doctor']['name'],
            'slots':         r.get('slots_total', 0),
            'success':       r['success'],
            'earlier_slots': r.get('earlier_slots', False),
            'error':         r.get('error', ''),
        } for r in results],
        'telegram_sent':  tg_sent,
        'telegram_error': tg_error,
        'timestamp':      datetime.now().isoformat(),
    })
