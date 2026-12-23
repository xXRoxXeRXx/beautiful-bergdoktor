"""
Security helpers for the web interface: login rate limiting, CSRF protection,
and session authentication guard.
"""
import hmac
import logging
import secrets
import threading
import time
from functools import wraps
from urllib.parse import urlparse
from flask import flash, redirect, request, session, url_for

logger = logging.getLogger(__name__)

# ── Simple in-process login-attempt rate limiter (H-3) ───────────────────────

_login_lock = threading.Lock()
_login_attempts: dict[str, list[float]] = {}   # ip -> [timestamps]
_MAX_ATTEMPTS = 5
_WINDOW_SECS = 60
_MAX_TRACKED_IPS = 1000


def _prune_stale_ips(now: float) -> None:
    """Remove expired IP buckets to bound memory usage (caller holds _login_lock)."""
    expired = [
        ip for ip, timestamps in _login_attempts.items()
        if not any(now - t < _WINDOW_SECS for t in timestamps)
    ]
    for ip in expired:
        del _login_attempts[ip]


def is_rate_limited(ip: str) -> bool:
    now = time.monotonic()
    with _login_lock:
        attempts = [t for t in _login_attempts.get(ip, []) if now - t < _WINDOW_SECS]
        if attempts:
            _login_attempts[ip] = attempts
        else:
            _login_attempts.pop(ip, None)
        return len(attempts) >= _MAX_ATTEMPTS


def record_attempt(ip: str) -> None:
    now = time.monotonic()
    with _login_lock:
        if len(_login_attempts) >= _MAX_TRACKED_IPS:
            _prune_stale_ips(now)
        bucket = [t for t in _login_attempts.get(ip, []) if now - t < _WINDOW_SECS]
        bucket.append(now)
        _login_attempts[ip] = bucket


# ── CSRF helpers (M-1) ───────────────────────────────────────────────────────

def generate_csrf_token() -> str:
    if 'csrf_token' not in session:
        session['csrf_token'] = secrets.token_hex(32)
    return session['csrf_token']


def constant_time_equals(a: str, b: str) -> bool:
    """Timing-safe string comparison (compare_digest rejects non-ASCII str arguments)."""
    return hmac.compare_digest(a.encode('utf-8'), b.encode('utf-8'))


def validate_csrf() -> bool:
    token = request.form.get('csrf_token', '')
    expected = session.get('csrf_token', '')
    return bool(token and expected and constant_time_equals(token, expected))


def _safe_referrer_url() -> str:
    """Return request.referrer only if it matches the application's own origin."""
    fallback = url_for('dashboard.dashboard')
    ref = request.referrer or ''
    if not ref:
        return fallback
    ref_parsed = urlparse(ref)
    host_parsed = urlparse(request.host_url)
    if (ref_parsed.scheme in ('http', 'https')
            and ref_parsed.scheme == host_parsed.scheme
            and ref_parsed.netloc == host_parsed.netloc):
        return ref
    return fallback


def csrf_protect(f):
    """Decorator: validate CSRF token on every state-changing POST."""
    @wraps(f)
    def decorated(*args, **kwargs):
        if request.method == 'POST':
            if not validate_csrf():
                logger.warning(
                    "CSRF validation failed on %s %s from %s",
                    request.method, request.path, request.remote_addr,
                )
                flash('Ungültiger CSRF-Token. Bitte Seite neu laden.', 'error')
                return redirect(_safe_referrer_url())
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
