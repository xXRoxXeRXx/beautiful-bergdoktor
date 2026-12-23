"""
Shared domain models used across the database, checker, notifier, and web UI.
"""
from dataclasses import dataclass, field
from datetime import date
from typing import Optional


@dataclass
class Doctor:
    """Configured Doctolib doctor profile."""
    name: str
    availabilities_url: str
    booking_url: str = 'https://www.doctolib.de/'
    upcoming_days: int = 15
    active: bool = True
    id: Optional[int] = None
    created_at: Optional[str] = None
    updated_at: Optional[str] = None

    @property
    def dedup_key(self) -> str:
        """Stable identifier used for slot deduplication."""
        return str(self.id if self.id is not None else self.name)

    @classmethod
    def from_row(cls, row) -> 'Doctor':
        """Construct a Doctor from a sqlite3.Row."""
        raw_days = row['upcoming_days']
        return cls(
            id=row['id'],
            name=row['name'],
            availabilities_url=row['availabilities_url'],
            booking_url=row['booking_url'],
            upcoming_days=int(raw_days) if raw_days is not None else 15,
            active=bool(row['active']),
            created_at=row['created_at'],
            updated_at=row['updated_at'],
        )


@dataclass
class CheckResult:
    """Outcome of a Doctolib availability check for a single doctor."""
    doctor: Doctor
    success: bool
    upcoming_days: int = 15
    slot_entries: list[tuple[str, str]] = field(default_factory=list)
    earliest_slot: Optional[date] = None
    error: str = ''
    # Set when only part of the window could be fetched; slot_entries is then partial
    incomplete_reason: str = ''

    @property
    def slots_total(self) -> int:
        return len(self.slot_entries)

    @property
    def slots_exist(self) -> bool:
        return len(self.slot_entries) > 0
