"""Compare the values a user actually reviewed under the existing write lock.

These fingerprints are preconditions, not credentials. The seat count is checked
separately so two students can still take different seats in a group.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone

from app.core.errors import Conflict
from app.models import Lecture, Slot


def _digest(values) -> str:
    return hashlib.sha256(json.dumps(values, separators=(",", ":")).encode()).hexdigest()


def note_revision(note: str) -> str:
    return _digest(note)


def lecture_revision(row: Lecture) -> str:
    return _digest([row.id, row.title, row.location, row.start_at.astimezone(timezone.utc).isoformat(),
                    row.end_at.astimezone(timezone.utc).isoformat(), row.series_id, row.status])


def slot_revision(slot: Slot) -> str:
    return _digest([slot.id, slot.start_at.astimezone(timezone.utc).isoformat(),
                    slot.end_at.astimezone(timezone.utc).isoformat(),
                    slot.kind, slot.capacity, slot.location, slot.note, slot.status])


def check_slot(slot: Slot, expected: str | None) -> None:
    if expected is not None and slot_revision(slot) != expected:
        raise Conflict("상담 시간이나 안내가 변경되었습니다. 최신 일정을 확인한 뒤 다시 선택해 주세요.",
                       code="slot_changed")


def plan_revision(blocks: list[tuple[datetime, datetime]], conflicts: list[Slot], *,
                  kind: str, capacity: int, location: str, note: str) -> str:
    return _digest([[(s.isoformat(), e.isoformat()) for s, e in blocks],
                    [slot_revision(slot) for slot in conflicts], kind, capacity, location, note])
