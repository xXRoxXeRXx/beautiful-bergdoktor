"""
Run-log viewing and clearing routes (/logs, /logs/clear).
"""
from flask import Blueprint, flash, redirect, render_template, request, url_for

import database as db
from web.security import csrf_protect, login_required

logs_bp = Blueprint('logs', __name__)


@logs_bp.route('/logs')
@login_required
def logs():
    per_page = 50
    try:
        page = max(1, int(request.args.get('page', '1')))
    except ValueError:
        page = 1

    selected_doctor = request.args.get('doctor', '').strip()
    raw_status = request.args.get('status', '').strip()
    selected_status = raw_status if raw_status in ('success', 'error') else ''

    total = db.count_logs(
        doctor_name=selected_doctor or None,
        status=selected_status or None,
    )
    total_pages = max(1, (total + per_page - 1) // per_page)
    page = min(page, total_pages)
    offset = (page - 1) * per_page

    all_logs = db.get_logs(
        limit=per_page,
        offset=offset,
        doctor_name=selected_doctor or None,
        status=selected_status or None,
    )
    doctor_names = db.get_log_doctor_names()
    return render_template(
        'logs.html',
        logs=all_logs,
        page=page,
        total_pages=total_pages,
        total=total,
        per_page=per_page,
        doctor_names=doctor_names,
        selected_doctor=selected_doctor,
        selected_status=selected_status,
    )


@logs_bp.route('/logs/clear', methods=['POST'])
@login_required
@csrf_protect
def clear_logs():
    db.clear_logs()
    flash('Logs wurden geleert', 'success')
    return redirect(url_for('logs.logs'))
