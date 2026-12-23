"""
Flask web application factory and startup configuration.
"""
import os
import sys
from datetime import timedelta
from flask import Flask, request

# Shared modules live in the repo root (parent of web/)
_ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

import database as db
from web.auth import auth_bp
from web.dashboard import dashboard_bp
from web.doctors import doctors_bp
from web.logs import logs_bp
from web.security import generate_csrf_token
from web.settings import settings_bp


# Values published in .env.example or the README at some point – never valid secrets
_PUBLISHED_PLACEHOLDERS = frozenset({
    'changeme',
    'changeme_with_a_strong_password',
    'yourname',
    'a_strong_password',
    'replace_with_a_random_64_hex_character_string',
    '76f34caf50ba0ddcc5ee123c443eafe71ab031953d7898b96e6132f2d28d3bf0',
})
_MIN_SECRET_KEY_LEN = 32
_MIN_PASSWORD_LEN = 8


def _reject_weak_value(name: str, value: str, min_length: int = 1) -> None:
    """Raise RuntimeError if *value* is a published placeholder or too short."""
    if value.strip() in _PUBLISHED_PLACEHOLDERS:
        raise RuntimeError(f"{name} still has a publicly known example value. Please change it.")
    if len(value) < min_length:
        raise RuntimeError(f"{name} must be at least {min_length} characters long.")


def create_app() -> Flask:
    """Create and configure the Flask web application."""
    flask_app = Flask(__name__)

    # C-3: require a stable secret from the environment – refuse to start if unset
    secret = os.getenv('FLASK_SECRET_KEY', '').strip()
    if not secret:
        raise RuntimeError(
            "FLASK_SECRET_KEY environment variable must be set. "
            "Generate one with: python -c \"import secrets; print(secrets.token_hex(32))\""
        )
    _reject_weak_value('FLASK_SECRET_KEY', secret, _MIN_SECRET_KEY_LEN)
    flask_app.secret_key = secret

    # L-1 & session cookie hardening
    flask_app.permanent_session_lifetime = timedelta(hours=8)
    flask_app.config['SESSION_COOKIE_HTTPONLY'] = True
    flask_app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
    flask_app.config['SESSION_COOKIE_SECURE'] = (
        os.getenv('SESSION_COOKIE_SECURE', 'false').strip().lower() in ('true', '1', 'yes')
    )

    # Optional reverse-proxy support (e.g. TRUST_PROXY_COUNT=1 behind nginx/Caddy/Traefik)
    try:
        proxy_count = max(0, int(os.getenv('TRUST_PROXY_COUNT', '0')))
    except ValueError:
        proxy_count = 0
    flask_app.config['TRUST_PROXY_COUNT'] = proxy_count
    if proxy_count > 0:
        from werkzeug.middleware.proxy_fix import ProxyFix
        flask_app.wsgi_app = ProxyFix(
            flask_app.wsgi_app,
            x_for=proxy_count,
            x_proto=proxy_count,
            x_host=proxy_count,
        )

    # C-1: no default credentials – refuse to start if unset
    web_user = os.getenv('WEB_USER', '')
    web_pass = os.getenv('WEB_PASS', '')
    if not web_user or not web_pass:
        raise RuntimeError(
            "WEB_USER and WEB_PASS environment variables must be set. "
            "The web interface will not start with default or empty credentials."
        )
    _reject_weak_value('WEB_USER', web_user)
    _reject_weak_value('WEB_PASS', web_pass, _MIN_PASSWORD_LEN)
    flask_app.config['WEB_USER'] = web_user
    flask_app.config['WEB_PASS'] = web_pass

    db.init_db()

    # Expose CSRF token generator to Jinja2 templates
    flask_app.jinja_env.globals['csrf_token'] = generate_csrf_token

    @flask_app.after_request
    def set_security_headers(response):
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'same-origin'
        response.headers['Content-Security-Policy'] = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; "
            "font-src 'self'; "
            "connect-src 'self'; "
            "frame-ancestors 'none'; "
            "base-uri 'self'; "
            "form-action 'self'"
        )
        if not request.path.startswith('/static/'):
            response.headers['Cache-Control'] = 'no-store'
        return response

    # Register blueprints
    flask_app.register_blueprint(auth_bp)
    flask_app.register_blueprint(dashboard_bp)
    flask_app.register_blueprint(doctors_bp)
    flask_app.register_blueprint(logs_bp)
    flask_app.register_blueprint(settings_bp)

    return flask_app


app = create_app()


def run_server() -> None:
    """Serve the app via Waitress (blocking)."""
    from waitress import serve
    serve(
        app,
        host='0.0.0.0',
        port=int(os.getenv('WEB_PORT', '8080')),
        threads=4,
        ident='',
        # Waitress strips X-Forwarded-* by default; ProxyFix needs them behind a proxy
        clear_untrusted_proxy_headers=app.config['TRUST_PROXY_COUNT'] == 0,
    )


if __name__ == '__main__':
    run_server()
