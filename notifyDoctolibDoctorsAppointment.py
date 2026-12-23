"""
BergdoktorBot – Main bot runner.
Reads configuration from SQLite DB (managed via web interface).
Falls back to environment variables if DB has no doctors configured.
"""
from datetime import datetime
import os
import re
import sys

# Allow running from /app directory in Docker
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from checker import check_and_log_doctor
from models import Doctor
from notifications import build_availability_messages, send_telegram_message
import database as db


def log(message):
    """Print a timestamped log message."""
    print(f"[{datetime.now()}] {message}")


def get_doctors_from_env(default_days: int = 15) -> list[Doctor]:
    """Fallback: read doctor configs from environment variables."""
    doctors = []
    doctor_numbers = set()
    for key in os.environ:
        match = re.match(r'DOCTOR_(\d+)_', key)
        if match:
            doctor_numbers.add(int(match.group(1)))
    for num in sorted(doctor_numbers):
        prefix = f'DOCTOR_{num}_'
        url = os.getenv(f'{prefix}AVAILABILITIES_URL', '')
        if url:
            doctors.append(Doctor(
                name=os.getenv(f'{prefix}NAME', f'Doctor {num}'),
                availabilities_url=url,
                booking_url=os.getenv(f'{prefix}BOOKING_URL', 'https://www.doctolib.de/'),
                upcoming_days=default_days,
            ))
    # Legacy single-doctor fallback
    if not doctors:
        legacy_url = os.getenv('AVAILABILITIES_URL', '')
        if legacy_url:
            doctors.append(Doctor(
                name=os.getenv('APPOINTMENT_NAME') or 'Legacy Doctor',
                availabilities_url=legacy_url,
                booking_url=os.getenv('BOOKING_URL', 'https://www.doctolib.de/'),
                upcoming_days=default_days,
            ))
    return doctors


def main():
    log("BergdoktorBot starting...")

    # ── Load config (DB preferred, env fallback) ──────────────────────────────
    db.init_db()
    settings = db.get_settings()

    telegram_token = settings.get('telegram_bot_token') or os.getenv('TELEGRAM_BOT_TOKEN', '')
    telegram_chat_id = settings.get('telegram_chat_id') or os.getenv('TELEGRAM_CHAT_ID', '')

    try:
        default_days = int(settings.get('upcoming_days', '15'))
        if default_days < 0:
            default_days = 15
    except ValueError:
        default_days = 15

    doctors = db.get_active_doctors()
    if not doctors:
        log("No doctors in DB – falling back to environment variables")
        doctors = get_doctors_from_env(default_days)

    if not (telegram_token and telegram_chat_id):
        log("Configuration error – TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID required")
        return

    if not doctors:
        log("Configuration error – no doctors configured")
        return

    # ── Check all doctors ─────────────────────────────────────────────────────
    log(f"Checking {len(doctors)} doctor(s)...")
    results = []
    for doctor in doctors:
        log(f"Checking {doctor.name}...")
        result = check_and_log_doctor(doctor, default_days, db.add_log)
        results.append(result)

        if result.success:
            log(f"{doctor.name}: Found {result.slots_total} slots")
            if result.incomplete_reason:
                log(f"{doctor.name}: Window only partly checked – {result.incomplete_reason}")
            else:
                # Slots that are gone may be announced again if they reopen
                db.forget_missing_slots(
                    doctor.dedup_key, {key for key, _ in result.slot_entries}
                )
        else:
            log(f"{doctor.name}: Error – {result.error}")

    # ── Notify only when slots are available ──────────────────────────────────
    available_doctors = [r for r in results if r.success and r.slots_exist]
    if not available_doctors:
        total_slots = sum(r.slots_total for r in results if r.success)
        log(f"No slots found (total checked: {total_slots}) – no notification sent")
        return

    # ── Deduplication: only notify about slots we haven't notified before ─────
    notify_only_new = (settings.get('notify_only_new', 'true').strip().lower()
                       not in ('false', '0', 'no'))
    db.cleanup_expired_slots()

    doctors_to_notify = []
    for result in available_doctors:
        current_keys = {key for key, _ in result.slot_entries}
        if notify_only_new:
            known = db.get_notified_slot_keys(result.doctor.dedup_key)
            new_keys = current_keys - known
        else:
            new_keys = current_keys
        if new_keys:
            doctors_to_notify.append(result)

    if not doctors_to_notify:
        log("Slots vorhanden, aber nichts Neues seit der letzten Meldung – übersprungen")
        return

    log(f"{len(doctors_to_notify)} Arzt/Aerzte mit neuen Slots – Benachrichtigung wird vorbereitet...")

    # ── Send, remembering slots only after a successful send (so failures retry) ──
    messages = build_availability_messages(
        doctors_to_notify, default_upcoming_days=default_days
    )
    for number, (message, covered_results) in enumerate(messages, start=1):
        log(f"Sending Telegram message {number}/{len(messages)}: {message[:80]}...")
        sent, error = send_telegram_message(telegram_token, telegram_chat_id, message)
        if not sent:
            log(f"Error sending message: {error}")
            log("Versand fehlgeschlagen – Slots NICHT gemerkt, naechster Lauf versucht es erneut")
            continue
        log("Message sent successfully!")
        for result in covered_results:
            db.add_notified_slots(result.doctor.dedup_key, result.slot_entries)


if __name__ == '__main__':
    main()
