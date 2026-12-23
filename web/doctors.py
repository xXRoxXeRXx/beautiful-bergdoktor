"""
Doctor management routes (/doctors/*) and doctor form validation.
"""
from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for

import database as db
from checker import check_and_log_doctor, validate_doctolib_url
from models import Doctor
from web.helpers import (
    build_and_send_telegram,
    get_default_upcoming_days,
    parse_upcoming_days,
)
from web.security import csrf_protect, login_required

doctors_bp = Blueprint('doctors', __name__)

# ── URL validation helper (H-1 / M-3) ────────────────────────────────────────

_MAX_NAME_LEN = 200
_MAX_URL_LEN = 2048


def _validate_doctor_form(name, availabilities_url, booking_url):
    """Return an error string, or None if all fields are valid."""
    if not name:
        return 'Name ist ein Pflichtfeld'
    if len(name) > _MAX_NAME_LEN:
        return f'Name zu lang (max. {_MAX_NAME_LEN} Zeichen)'
    if not availabilities_url:
        return 'Availabilities-URL ist ein Pflichtfeld'
    if len(availabilities_url) > _MAX_URL_LEN:
        return f'Availabilities-URL zu lang (max. {_MAX_URL_LEN} Zeichen)'
    try:
        validate_doctolib_url(availabilities_url, 'Availabilities-URL')
    except ValueError as exc:
        return str(exc)
    if booking_url:
        if len(booking_url) > _MAX_URL_LEN:
            return f'Booking-URL zu lang (max. {_MAX_URL_LEN} Zeichen)'
        try:
            validate_doctolib_url(booking_url, 'Booking-URL')
        except ValueError as exc:
            return str(exc)
    return None


@doctors_bp.route('/doctors')
@login_required
def doctors():
    all_doctors = db.get_all_doctors()
    return render_template('doctors.html', doctors=all_doctors)


@doctors_bp.route('/doctors/add', methods=['GET', 'POST'])
@login_required
@csrf_protect
def add_doctor():
    default_days = get_default_upcoming_days()
    doctor = None

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        availabilities_url = request.form.get('availabilities_url', '').strip()
        booking_url = request.form.get('booking_url', '').strip()
        upcoming_days = parse_upcoming_days(request.form, default=default_days)
        # On errors the form is rendered again with the submitted values
        doctor = Doctor(
            name=name,
            availabilities_url=availabilities_url,
            booking_url=booking_url,
            upcoming_days=upcoming_days,
        )

        err = _validate_doctor_form(name, availabilities_url, booking_url)
        if err:
            flash(err, 'error')
        else:
            db.add_doctor(doctor)
            flash(f'Arzt "{name}" wurde hinzugefügt', 'success')
            return redirect(url_for('doctors.doctors'))

    return render_template('doctor_form.html', doctor=doctor, action='add',
                           default_upcoming_days=default_days)


@doctors_bp.route('/doctors/<int:doctor_id>/edit', methods=['GET', 'POST'])
@login_required
@csrf_protect
def edit_doctor(doctor_id):
    doctor = db.get_doctor(doctor_id)
    if not doctor:
        flash('Arzt nicht gefunden', 'error')
        return redirect(url_for('doctors.doctors'))

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        availabilities_url = request.form.get('availabilities_url', '').strip()
        booking_url = request.form.get('booking_url', '').strip()
        active = request.form.get('active') == 'on'
        upcoming_days = parse_upcoming_days(request.form)
        # On errors the form is rendered again with the submitted values
        doctor = Doctor(
            id=doctor_id,
            name=name,
            availabilities_url=availabilities_url,
            booking_url=booking_url,
            active=active,
            upcoming_days=upcoming_days,
        )

        err = _validate_doctor_form(name, availabilities_url, booking_url)
        if err:
            flash(err, 'error')
        else:
            db.update_doctor(doctor)
            flash(f'Arzt "{name}" wurde aktualisiert', 'success')
            return redirect(url_for('doctors.doctors'))

    return render_template('doctor_form.html', doctor=doctor, action='edit')


@doctors_bp.route('/doctors/<int:doctor_id>/delete', methods=['POST'])
@login_required
@csrf_protect
def delete_doctor(doctor_id):
    doctor = db.get_doctor(doctor_id)
    if doctor:
        db.delete_doctor(doctor_id)
        flash(f'Arzt "{doctor.name}" wurde gelöscht', 'success')
    return redirect(url_for('doctors.doctors'))


@doctors_bp.route('/doctors/<int:doctor_id>/toggle', methods=['POST'])
@login_required
@csrf_protect
def toggle_doctor(doctor_id):
    doctor = db.get_doctor(doctor_id)
    if not doctor:
        return jsonify({'error': 'Arzt nicht gefunden'}), 404
    doctor.active = not doctor.active
    db.update_doctor(doctor)
    return jsonify({'active': doctor.active})


@doctors_bp.route('/doctors/<int:doctor_id>/test', methods=['POST'])
@login_required
@csrf_protect
def test_doctor(doctor_id):
    doctor = db.get_doctor(doctor_id)
    if not doctor:
        return jsonify({'error': 'Arzt nicht gefunden'}), 404

    default_days = get_default_upcoming_days()
    result = check_and_log_doctor(doctor, default_days, db.add_log)
    tg_sent, tg_error = build_and_send_telegram([result], result.upcoming_days)

    # H-2: strip internal slot details and doctor config from API response
    return jsonify({
        'success':        result.success,
        'slots_total':    result.slots_total,
        'slots_exist':    result.slots_exist,
        'error':          result.error,
        'telegram_sent':  tg_sent,
        'telegram_error': tg_error,
    })
