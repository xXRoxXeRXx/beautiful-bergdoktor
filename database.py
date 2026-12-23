import sqlite3
import os
import pathlib
from datetime import datetime
from typing import Optional

from checker import MAX_UPCOMING_DAYS
from models import Doctor

_raw_db_path = os.getenv('DB_PATH', '/data/bergdoktorbot.db')
_db_resolved  = pathlib.Path(_raw_db_path).resolve()
_db_allowed   = pathlib.Path('/data').resolve()
if not _db_resolved.is_relative_to(_db_allowed):
    raise RuntimeError(
        f"DB_PATH '{_raw_db_path}' resolves outside the allowed directory '{_db_allowed}'"
    )
DB_PATH = str(_db_resolved)

# Allowed keys for the settings table – prevents arbitrary key injection
_ALLOWED_SETTINGS = frozenset({
    'telegram_bot_token',
    'telegram_chat_id',
    'upcoming_days',
    'interval_minutes',
    'notify_only_new',
})


MIN_INTERVAL_MINUTES = 1
MAX_INTERVAL_MINUTES = 60


def _env_int(name: str, default: int, minimum: int, maximum: int) -> str:
    """Read an integer setting from the environment, clamped to the allowed range."""
    try:
        value = int(os.getenv(name, ''))
    except ValueError:
        value = default
    return str(max(minimum, min(maximum, value)))


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Create tables if they don't exist and seed default settings."""
    conn = get_connection()
    c = conn.cursor()

    c.executescript('''
        CREATE TABLE IF NOT EXISTS doctors (
            id                 INTEGER PRIMARY KEY AUTOINCREMENT,
            name               TEXT    NOT NULL,
            availabilities_url TEXT    NOT NULL,
            booking_url        TEXT    NOT NULL DEFAULT 'https://www.doctolib.de/',
            upcoming_days      INTEGER NOT NULL DEFAULT 15,
            active             INTEGER NOT NULL DEFAULT 1,
            created_at         TEXT    NOT NULL DEFAULT (datetime('now')),
            updated_at         TEXT    NOT NULL DEFAULT (datetime('now'))
        );

        CREATE TABLE IF NOT EXISTS run_logs (
            id          INTEGER PRIMARY KEY AUTOINCREMENT,
            timestamp   TEXT    NOT NULL DEFAULT (datetime('now')),
            doctor_name TEXT    NOT NULL,
            slots_found INTEGER NOT NULL DEFAULT 0,
            status      TEXT    NOT NULL,
            message     TEXT
        );

        CREATE TABLE IF NOT EXISTS settings (
            key        TEXT PRIMARY KEY,
            value      TEXT NOT NULL DEFAULT '',
            updated_at TEXT NOT NULL DEFAULT (datetime('now'))
        );
        CREATE TABLE IF NOT EXISTS notified_slots (
            doctor_key TEXT NOT NULL,
            slot_key   TEXT NOT NULL,
            slot_date  TEXT,
            first_seen TEXT NOT NULL DEFAULT (datetime('now')),
            PRIMARY KEY (doctor_key, slot_key)
        );
    ''')

    # Seed default settings, preferring the environment (won't overwrite existing values)
    defaults = {
        'telegram_bot_token': '',
        'telegram_chat_id':   '',
        'upcoming_days':      _env_int('UPCOMING_DAYS', 15, 0, MAX_UPCOMING_DAYS),
        'interval_minutes':   _env_int('INTERVAL_MINUTES', 5,
                                       MIN_INTERVAL_MINUTES, MAX_INTERVAL_MINUTES),
        'notify_only_new':    'true',
    }
    for key, value in defaults.items():
        c.execute(
            'INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)',
            (key, value)
        )

    # Migration: remove deprecated notify_hourly setting if present
    c.execute("DELETE FROM settings WHERE key = 'notify_hourly'")

    conn.commit()

    # Migration: add upcoming_days column / drop unused move_booking_url column
    existing_cols = [row[1] for row in c.execute('PRAGMA table_info(doctors)').fetchall()]
    if 'upcoming_days' not in existing_cols:
        c.execute('ALTER TABLE doctors ADD COLUMN upcoming_days INTEGER NOT NULL DEFAULT 15')
        conn.commit()
    if 'move_booking_url' in existing_cols:
        c.execute('ALTER TABLE doctors DROP COLUMN move_booking_url')
        conn.commit()

    conn.close()


# ── Doctors ──────────────────────────────────────────────────────────────────

def get_all_doctors() -> list[Doctor]:
    conn = get_connection()
    rows = conn.execute('SELECT * FROM doctors ORDER BY id').fetchall()
    conn.close()
    return [Doctor.from_row(r) for r in rows]


def get_active_doctors() -> list[Doctor]:
    conn = get_connection()
    rows = conn.execute(
        'SELECT * FROM doctors WHERE active = 1 ORDER BY id'
    ).fetchall()
    conn.close()
    return [Doctor.from_row(r) for r in rows]


def get_doctor(doctor_id: int) -> Optional[Doctor]:
    conn = get_connection()
    row = conn.execute(
        'SELECT * FROM doctors WHERE id = ?', (doctor_id,)
    ).fetchone()
    conn.close()
    return Doctor.from_row(row) if row else None


def add_doctor(doctor: Doctor) -> None:
    conn = get_connection()
    conn.execute(
        '''INSERT INTO doctors (name, availabilities_url, booking_url, upcoming_days)
           VALUES (?, ?, ?, ?)''',
        (doctor.name, doctor.availabilities_url, doctor.booking_url, doctor.upcoming_days)
    )
    conn.commit()
    conn.close()


def update_doctor(doctor: Doctor) -> None:
    conn = get_connection()
    # Slots reported for a previous URL say nothing about the new one
    conn.execute(
        '''DELETE FROM notified_slots
           WHERE doctor_key = ? AND EXISTS (
               SELECT 1 FROM doctors WHERE id = ? AND availabilities_url <> ?
           )''',
        (doctor.dedup_key, doctor.id, doctor.availabilities_url)
    )
    conn.execute(
        '''UPDATE doctors
           SET name = ?, availabilities_url = ?, booking_url = ?,
               active = ?, upcoming_days = ?, updated_at = ?
           WHERE id = ?''',
        (doctor.name, doctor.availabilities_url, doctor.booking_url,
         1 if doctor.active else 0, doctor.upcoming_days,
         datetime.now().isoformat(), doctor.id)
    )
    conn.commit()
    conn.close()


def delete_doctor(doctor_id):
    conn = get_connection()
    conn.execute('DELETE FROM doctors WHERE id = ?', (doctor_id,))
    conn.commit()
    conn.close()


# ── Run Logs ─────────────────────────────────────────────────────────────────

def add_log(doctor_name, slots_found, status, message=''):
    conn = get_connection()
    conn.execute(
        '''INSERT INTO run_logs (doctor_name, slots_found, status, message)
           VALUES (?, ?, ?, ?)''',
        (doctor_name, slots_found, status, message)
    )
    conn.commit()
    conn.close()


def _build_log_where(doctor_name=None, status=None):
    clauses = []
    params = []
    if doctor_name:
        clauses.append('doctor_name = ?')
        params.append(doctor_name)
    if status:
        clauses.append('status = ?')
        params.append(status)
    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ''
    return where_sql, params


def get_logs(limit=200, offset=0, doctor_name=None, status=None):
    conn = get_connection()
    where_sql, params = _build_log_where(doctor_name=doctor_name, status=status)
    logs = conn.execute(
        # Stored in UTC, returned in the container's local time for display
        f'''SELECT id, datetime(timestamp, 'localtime') AS timestamp,
                   doctor_name, slots_found, status, message
            FROM run_logs {where_sql} ORDER BY id DESC LIMIT ? OFFSET ?''',
        (*params, limit, offset)
    ).fetchall()
    conn.close()
    return [dict(l) for l in logs]


def count_logs(doctor_name=None, status=None):
    conn = get_connection()
    where_sql, params = _build_log_where(doctor_name=doctor_name, status=status)
    row = conn.execute(
        f'SELECT COUNT(*) AS cnt FROM run_logs {where_sql}',
        params
    ).fetchone()
    conn.close()
    return row['cnt'] if row else 0


def get_log_doctor_names():
    conn = get_connection()
    rows = conn.execute(
        'SELECT DISTINCT doctor_name FROM run_logs ORDER BY doctor_name'
    ).fetchall()
    conn.close()
    return [r['doctor_name'] for r in rows]


def clear_logs():
    conn = get_connection()
    conn.execute('DELETE FROM run_logs')
    conn.commit()
    conn.close()


# ── Settings ─────────────────────────────────────────────────────────────────

def get_settings():
    conn = get_connection()
    rows = conn.execute('SELECT key, value FROM settings').fetchall()
    conn.close()
    return {r['key']: r['value'] for r in rows}


def save_settings(data: dict):
    conn = get_connection()
    for key, value in data.items():
        if key not in _ALLOWED_SETTINGS:
            continue  # silently drop unknown keys (L-2)
        conn.execute(
            '''INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)
               ON CONFLICT(key) DO UPDATE SET value = excluded.value,
               updated_at = excluded.updated_at''',
            (key, value, datetime.now().isoformat())
        )
    conn.commit()
    conn.close()

# ── Notified Slots (Deduplizierung) ──────────────────────────────────────────

def get_notified_slot_keys(doctor_key):
    """Bereits gemeldete Slot-Schlüssel für einen Arzt zurückgeben."""
    conn = get_connection()
    rows = conn.execute(
        'SELECT slot_key FROM notified_slots WHERE doctor_key = ?',
        (str(doctor_key),)
    ).fetchall()
    conn.close()
    return {r['slot_key'] for r in rows}

def add_notified_slots(doctor_key, entries):
    """Slots als gemeldet markieren. entries: Iterable aus (slot_key, slot_date)."""
    conn = get_connection()
    conn.executemany(
        '''INSERT OR IGNORE INTO notified_slots (doctor_key, slot_key, slot_date)
           VALUES (?, ?, ?)''',
        [(str(doctor_key), key, sdate) for key, sdate in entries]
    )
    conn.commit()
    conn.close()

def forget_missing_slots(doctor_key, current_keys):
    """Gemeldete Slots vergessen, die nicht mehr frei sind, damit sie erneut gemeldet werden können."""
    missing = get_notified_slot_keys(doctor_key) - set(current_keys)
    if not missing:
        return
    conn = get_connection()
    conn.executemany(
        'DELETE FROM notified_slots WHERE doctor_key = ? AND slot_key = ?',
        [(str(doctor_key), key) for key in missing]
    )
    conn.commit()
    conn.close()

def cleanup_expired_slots():
    """Gemeldete Slots löschen, deren Datum in der Vergangenheit liegt."""
    today = datetime.now().date().isoformat()
    conn = get_connection()
    conn.execute('DELETE FROM notified_slots WHERE slot_date < ?', (today,))
    conn.commit()
    conn.close()

def clear_notified_slots():
    """Alle gemerkten Slots vergessen (z. B. zum Testen / Zurücksetzen)."""
    conn = get_connection()
    conn.execute('DELETE FROM notified_slots')
    conn.commit()
    conn.close()
