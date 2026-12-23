"""
Authentication routes (/login, /logout).
"""
import logging
from flask import Blueprint, current_app, flash, redirect, render_template, request, session, url_for

from web.security import (
    constant_time_equals,
    csrf_protect,
    is_rate_limited,
    login_required,
    record_attempt,
)

logger = logging.getLogger(__name__)

auth_bp = Blueprint('auth', __name__)


@auth_bp.route('/login', methods=['GET', 'POST'])
@csrf_protect
def login():
    if request.method == 'POST':
        ip = request.remote_addr or '0.0.0.0'

        # H-3: rate limiting
        if is_rate_limited(ip):
            logger.warning("Login rate-limited for IP %s", ip)
            flash('Zu viele Anmeldeversuche. Bitte warte eine Minute.', 'error')
            return render_template('login.html'), 429

        record_attempt(ip)

        # C-2: timing-safe credential comparison
        user_ok = constant_time_equals(
            request.form.get('username', ''), current_app.config['WEB_USER']
        )
        pass_ok = constant_time_equals(
            request.form.get('password', ''), current_app.config['WEB_PASS']
        )
        if user_ok and pass_ok:
            logger.info("Successful login from IP %s", ip)
            session.clear()           # L-1: invalidate any prior session
            session.permanent = True  # L-1: apply the 8-hour lifetime
            session['logged_in'] = True
            return redirect(url_for('dashboard.dashboard'))

        logger.warning("Failed login attempt from IP %s", ip)
        flash('Falscher Benutzername oder Passwort', 'error')
    return render_template('login.html')


@auth_bp.route('/logout', methods=['POST'])
@login_required
@csrf_protect
def logout():
    logger.info("User logged out from IP %s", request.remote_addr or '0.0.0.0')
    session.clear()
    return redirect(url_for('auth.login'))
