"""
Security helpers for the web interface: login rate limiting, CSRF protection,
and session authentication guard.
"""
import hmac
import secrets
import threading
import time
from functools import wraps
from flask import flash, redirect, request, session, url_for

# ── Simple in-process login-attempt rate limiter (H-3) ───────────────────────

_login_lock = threading.Lock()
_login_attempts: dict[str, list[float]] = {}   # ip -> [timestamps]
_MAX_ATTEMPTS = 5
_WINDOW_SECS = 60


def is_rate_limited(ip: str) -> bool:
    now = time.monotonic()
    with _login_lock:
        attempts = [t for t in _login_attempts.get(ip, []) if now - t < _WINDOW_SECS]
        _login_attempts[ip] = attempts
        return len(attempts) >= _MAX_ATTEMPTS


def record_attempt(ip: str) -> None:
    now = time.monotonic()
    with _login_lock:
        bucket = [t for t in _login_attempts.get(ip, []) if now - t < _WINDOW_SECS]
        bucket.append(now)
        _login_attempts[ip] = bucket


# ── CSRF helpers (M-1) ───────────────────────────────────────────────────────

def generate_csrf_token() -> str:
    if 'csrf_token' not in session:
        session['csrf_token'] = secrets.token_hex(32)
    return session['csrf_token']


def validate_csrf() -> bool:
    token = request.form.get('csrf_token', '')
    expected = session.get('csrf_token', '')
    return bool(token and expected and hmac.compare_digest(token, expected))


def csrf_protect(f):
    """Decorator: validate CSRF token on every state-changing POST."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if request.method == 'POST':
            if not validate_csrf():
                flash('Ungültiger CSRF-Token. Bitte Seite neu laden.', 'error')
                return redirect(request.referrer or url_for('dashboard.dashboard'))
        return f(*args, **kwargs)
    return decorated


# ── Session authentication guard ─────────────────────────────────────────────

def login_required(f):
    @wraps(f)
    def decorated(*args, **kwargs):
        if not session.get('logged_in'):
            return redirect(url_for('auth.login'))
        return f(*args, **kwargs)
    return decorated
