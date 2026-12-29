"""
Shared availability checking logic used by both the bot and the web interface.
"""
from datetime import date, datetime, timedelta
import html
import json
import logging
import os
import time
import urllib.error
import urllib.parse
import urllib.request

from models import CheckResult, Doctor

logger = logging.getLogger(__name__)

# Doctolib's bot protection is more likely to refuse outdated browser versions,
# so refresh this from time to time.
_DEFAULT_USER_AGENT = (
    'Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
    'AppleWebKit/537.36 (KHTML, like Gecko) '
    'Chrome/159.0.0.0 Safari/537.36'
)
USER_AGENT = os.getenv('USER_AGENT', '').strip() or _DEFAULT_USER_AGENT

# Doctolib API hard limit (days returned per request)
DOCTOLIB_MAX_LIMIT = 15

# Pause between consecutive requests for one doctor, to avoid tripping rate limits
_BLOCK_PAUSE_SECS = 0.5

# Longest look-ahead window selectable per doctor
MAX_UPCOMING_DAYS = 365

# URL constraints (H-1 / SSRF)
_ALLOWED_SCHEMES   = {'https'}
_ALLOWED_HOSTNAMES = {'.doctolib.de', '.doctolib.fr', '.doctolib.it'}
_MAX_URL_LENGTH    = 2048


def validate_doctolib_url(url: str, field: str = 'URL') -> None:
    """Raise ValueError if *url* is not a safe, Doctolib-owned HTTPS URL."""
    if len(url) > _MAX_URL_LENGTH:
        raise ValueError(f"{field} exceeds maximum length of {_MAX_URL_LENGTH} characters")
    parsed = urllib.parse.urlparse(url)
    if parsed.scheme not in _ALLOWED_SCHEMES:
        raise ValueError(f"{field} must use HTTPS (got '{parsed.scheme}')")
    hostname = (parsed.hostname or '').lower()
    if not any(hostname == h.lstrip('.') or hostname.endswith(h)
               for h in _ALLOWED_HOSTNAMES):
        raise ValueError(f"{field} hostname '{hostname}' is not an allowed Doctolib domain")


def sanitize_booking_url(url: str) -> str:
    """Return an HTML-safe, validated booking URL; falls back to doctolib.de root."""
    try:
        validate_doctolib_url(url, 'booking_url')
        return html.escape(url, quote=True)
    except ValueError:
        return 'https://www.doctolib.de/'


class _DoctolibRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Ensure every HTTP redirect target still points to an allowed Doctolib HTTPS URL."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_doctolib_url(newurl, 'redirect_url')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_http_opener = urllib.request.build_opener(_DoctolibRedirectHandler())


def _fetch_availabilities(avail_url: str, start_date: date, doctor_name: str):
    """Fetch one block of days from Doctolib. Returns (availabilities, error_message)."""
    url_parts = urllib.parse.urlparse(avail_url)
    query = dict(urllib.parse.parse_qsl(url_parts.query))
    query.update({
        'limit': DOCTOLIB_MAX_LIMIT,
        'start_date': start_date,
    })
    url = url_parts._replace(query=urllib.parse.urlencode(query)).geturl()

    req = urllib.request.Request(url)
    req.add_header('User-Agent', USER_AGENT)
    req.add_header('Accept', 'application/json, text/javascript, */*; q=0.01')
    req.add_header('Accept-Language', 'de-DE,de;q=0.9,en;q=0.8')
    req.add_header('Referer', 'https://www.doctolib.de/')
    req.add_header('X-Requested-With', 'XMLHttpRequest')

    try:
        raw = _http_opener.open(req, timeout=10).read()
    except urllib.error.HTTPError as http_err:
        raw = http_err.read()
        body_preview = raw[:200].decode('utf-8', errors='replace')
        logger.error(
            "run_check HTTP %s for doctor '%s' (server=%s, cf-ray=%s, cf-mitigated=%s, "
            "content-type=%s). Response preview: %s",
            http_err.code, doctor_name,
            http_err.headers.get('Server'), http_err.headers.get('CF-RAY'),
            http_err.headers.get('cf-mitigated'), http_err.headers.get('Content-Type'),
            body_preview,
        )
        if http_err.code == 403 and _is_cloudflare_block(http_err.headers):
            return None, ('Von Cloudflare blockiert (HTTP 403) – Bot-Schutz von Doctolib, '
                          'die Arzt-URL ist wahrscheinlich nicht die Ursache')
        return None, _http_error_to_user_message(http_err.code)
    except OSError as net_err:
        logger.error("run_check network error for doctor '%s': %s", doctor_name, net_err)
        return None, f'Doctolib nicht erreichbar ({type(net_err).__name__})'

    response_text = raw.decode('utf-8')

    if not response_text.strip():
        logger.error("run_check: empty response for doctor '%s'", doctor_name)
        return None, 'Leere Antwort von Doctolib (möglicherweise blockiert)'

    try:
        data = json.loads(response_text)
    except json.JSONDecodeError as json_err:
        preview = response_text[:300]
        logger.error(
            "run_check: invalid JSON for doctor '%s'. Error: %s. Preview: %s",
            doctor_name, json_err, preview,
        )
        # Detect common non-JSON responses
        if '<html' in preview.lower() or '<!doctype' in preview.lower():
            return None, 'Doctolib hat eine HTML-Seite zurückgegeben (Rate-Limit oder veraltete URL)'
        return None, 'Ungültige Antwort von Doctolib (kein JSON)'

    if not isinstance(data, dict) or not isinstance(data.get('availabilities'), list):
        logger.error("run_check: no availabilities list for doctor '%s'", doctor_name)
        return None, 'Unerwartete Antwort von Doctolib (keine Verfügbarkeiten enthalten)'
    return data, None


def _next_slot_date(availabilities: dict):
    """Return the date of Doctolib's `next_slot` hint, or None if absent or malformed."""
    try:
        return date.fromisoformat(availabilities['next_slot'][:10])
    except (KeyError, TypeError, ValueError):
        return None


def _day_date(day: dict):
    """Return the date of one availabilities entry, or None if absent or malformed."""
    try:
        return datetime.fromisoformat(day['date']).date()
    except (KeyError, TypeError, ValueError):
        return None


def _next_block_start(block: dict, start: date):
    """Return where the block after *block* begins, or None if no later slots exist."""
    days = block['availabilities']
    if not any(day.get('slots') for day in days):
        # Doctolib names the next free slot when a block is empty
        next_date = _next_slot_date(block)
        if next_date is None:
            return None
        if next_date > start:
            return next_date
    last_day = max((d for d in map(_day_date, days) if d), default=None)
    if last_day and last_day >= start:
        return last_day + timedelta(days=1)
    return start + timedelta(days=DOCTOLIB_MAX_LIMIT)


def compute_cutoff_date(upcoming_days: int, today: date = None) -> date:
    """Return the last date (inclusive) within *upcoming_days* from *today*."""
    base = today or date.today()
    return base if upcoming_days == 0 else base + timedelta(days=upcoming_days)


def extract_slot_entries(availabilities: dict, upcoming_days: int,
                         today: date = None) -> list:
    """Return (slot_key, slot_date_iso) pairs for all slots within *upcoming_days*."""
    cutoff = compute_cutoff_date(upcoming_days, today=today)
    entries = []
    for day in (availabilities or {}).get('availabilities', []):
        slots = day.get('slots') or []
        if not slots:
            continue
        slot_date = _day_date(day)
        if slot_date is None or slot_date > cutoff:
            continue
        date_str = slot_date.isoformat()
        for slot in slots:
            if isinstance(slot, str):
                key = slot
            elif isinstance(slot, dict):
                key = slot.get('start_date') or json.dumps(slot, sort_keys=True)
            else:
                key = str(slot)
            entries.append((key, date_str))
    return entries


def resolve_upcoming_days(doctor: Doctor, default_days: int = 15) -> int:
    """Return the effective upcoming_days for *doctor*, falling back to *default_days*."""
    return int(doctor.upcoming_days) if doctor.upcoming_days is not None else default_days


def check_and_log_doctor(doctor: Doctor, default_days: int, add_log_fn) -> CheckResult:
    """Run an availability check for *doctor* and record the result via *add_log_fn*."""
    upcoming_days = resolve_upcoming_days(doctor, default_days)
    result = run_check(doctor, upcoming_days)
    status = 'success' if result.success else 'error'
    slots = result.slots_total
    msg = f"Found {slots} slots" if result.success else result.error
    if result.incomplete_reason:
        msg += f" (Zeitraum unvollständig geprüft: {result.incomplete_reason})"
    add_log_fn(doctor.name, slots, status, msg)
    return result


def run_check(doctor: Doctor, upcoming_days: int) -> CheckResult:
    """Check appointment availability for a single doctor on Doctolib."""
    doctor_name = doctor.name

    try:
        avail_url = doctor.availabilities_url

        # H-1: validate URL is a safe Doctolib HTTPS endpoint before fetching
        validate_doctolib_url(avail_url, 'availabilities_url')

        today = date.today()
        # upcoming_days=0 means "today only"; otherwise slots up to N days from now qualify.
        cutoff_date = compute_cutoff_date(upcoming_days, today=today)

        # One request covers only DOCTOLIB_MAX_LIMIT days, so page through the window.
        slot_entries = []
        incomplete_reason = ''
        start = today
        while start is not None and start <= cutoff_date:
            if start != today:
                time.sleep(_BLOCK_PAUSE_SECS)
            block, error = _fetch_availabilities(avail_url, start, doctor_name)
            if error:
                if slot_entries:
                    # Still report what was found before the failing block
                    incomplete_reason = error
                    break
                return CheckResult(
                    doctor=doctor,
                    success=False,
                    upcoming_days=upcoming_days,
                    error=error,
                )
            slot_entries += extract_slot_entries(block, upcoming_days, today=today)
            start = _next_block_start(block, start)

        earliest_slot = (
            min(date.fromisoformat(d) for _, d in slot_entries)
            if slot_entries else None
        )

        return CheckResult(
            doctor=doctor,
            success=True,
            upcoming_days=upcoming_days,
            slot_entries=slot_entries,
            earliest_slot=earliest_slot,
            incomplete_reason=incomplete_reason,
        )

    except ValueError as e:
        # URL validation errors – safe to show as-is (no secrets)
        logger.error("run_check validation error for doctor '%s': %s", doctor_name, e)
        return CheckResult(
            doctor=doctor,
            success=False,
            upcoming_days=upcoming_days,
            error=str(e),
        )

    except Exception as e:
        # H-2: log full detail server-side only
        logger.error("run_check unexpected error for doctor '%s': %s", doctor_name, e, exc_info=True)
        return CheckResult(
            doctor=doctor,
            success=False,
            upcoming_days=upcoming_days,
            error=f'Unerwarteter Fehler: {type(e).__name__}',
        )


def _is_cloudflare_block(headers) -> bool:
    """Tell a refusal by Cloudflare itself from an error returned by Doctolib's API.

    All responses pass through Cloudflare, but Doctolib's API answers with JSON while
    Cloudflare's own block and challenge pages are HTML or plain text.
    """
    return ((headers.get('Server') or '').lower() == 'cloudflare'
            and 'json' not in (headers.get('Content-Type') or '').lower())


def _http_error_to_user_message(status_code: int) -> str:
    """Map HTTP status codes to human-readable German error messages."""
    messages = {
        403: 'Zugriff verweigert (HTTP 403) – URL möglicherweise veraltet oder IP blockiert',
        404: 'Arzt-URL nicht gefunden (HTTP 404) – bitte URL aus DevTools neu kopieren',
        406: 'Nicht akzeptabel (HTTP 406) – Doctolib lehnt die Anfrage ab; bitte URL aus DevTools neu kopieren',
        429: 'Zu viele Anfragen (HTTP 429) – Doctolib hat die IP vorübergehend blockiert',
        503: 'Doctolib nicht erreichbar (HTTP 503) – bitte später erneut versuchen',
    }
    return messages.get(status_code, f'HTTP-Fehler {status_code} von Doctolib')
