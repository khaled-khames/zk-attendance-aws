"""Daily attendance from raw punches.

Pure logic (no AWS) so it can be tested in isolation and reused by both the
nightly job and the API (which computes "today" on demand).

Rules, per employee and per shift that STARTS on the given day:
  * window: 4 h before shift start ... 6 h after shift end (end may be next day)
  * first punch in window = check-in; last punch = check-out if >= 30 min later
  * late = minutes after start, counted only when beyond the grace period
  * early leave = minutes before end; overtime = minutes after end beyond 15 min
  * day off with no punches = "off"; with punches = "worked_day_off"
  * no punches on a working day = "absent" (or "not_yet" if the shift hasn't ended)
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import date, datetime, time, timedelta

WINDOW_BEFORE = timedelta(hours=4)
WINDOW_AFTER = timedelta(hours=6)
MIN_SHIFT_FOR_CHECKOUT = timedelta(minutes=30)
OVERTIME_THRESHOLD = timedelta(minutes=15)


@dataclass(frozen=True)
class Shift:
    start: time
    end: time
    days_off: tuple[int, ...] = ()  # Python weekday(): Mon=0 .. Sun=6 (Fri=4, Sat=5)
    grace_minutes: int = 10

    @property
    def overnight(self) -> bool:
        return self.end <= self.start

    @classmethod
    def from_item(cls, item: dict) -> "Shift | None":
        try:
            s = datetime.strptime(item["shift_start"], "%H:%M").time()
            e = datetime.strptime(item["shift_end"], "%H:%M").time()
        except (KeyError, ValueError, TypeError):
            return None
        off = tuple(int(x) for x in (item.get("days_off") or []))
        return cls(s, e, off, int(item.get("grace_minutes", 10)))


@dataclass
class DayResult:
    pin: str
    name: str
    day: str
    status: str  # present | late | absent | off | worked_day_off | missing_checkout | not_yet | no_shift
    check_in: str | None = None
    check_out: str | None = None
    late_minutes: int = 0
    early_leave_minutes: int = 0
    overtime_minutes: int = 0
    worked_minutes: int = 0
    punches: int = 0
    flags: list[str] = field(default_factory=list)

    def to_item(self) -> dict:
        return {k: v for k, v in asdict(self).items() if v not in (None, [], "")}


def _minutes(td: timedelta) -> int:
    return max(0, int(td.total_seconds() // 60))


def compute_day(
    pin: str,
    name: str,
    day: date,
    shift: Shift | None,
    punch_times: list[datetime],
    now: datetime | None = None,
) -> DayResult:
    """punch_times: all of this employee's punches on `day` and `day + 1` (local, naive)."""
    res = DayResult(pin=pin, name=name, day=day.isoformat(), status="absent")

    if shift is None:
        todays = sorted(t for t in punch_times if t.date() == day)
        res.status = "no_shift"
        res.punches = len(todays)
        if todays:
            res.check_in = todays[0].strftime("%H:%M")
            if len(todays) > 1:
                res.check_out = todays[-1].strftime("%H:%M")
        return res

    start = datetime.combine(day, shift.start)
    end = datetime.combine(day + timedelta(days=1) if shift.overnight else day, shift.end)
    window = sorted(t for t in punch_times if start - WINDOW_BEFORE <= t <= end + WINDOW_AFTER)
    res.punches = len(window)
    day_off = day.weekday() in shift.days_off

    if not window:
        if day_off:
            res.status = "off"
        elif now is not None and now < end:
            res.status = "not_yet" if now >= start else "upcoming"
        else:
            res.status = "absent"
        return res

    first = window[0]
    res.check_in = first.strftime("%H:%M")
    late = first - start
    if late > timedelta(minutes=shift.grace_minutes):
        res.late_minutes = _minutes(late)

    last = window[-1]
    if last - first >= MIN_SHIFT_FOR_CHECKOUT:
        res.check_out = last.strftime("%H:%M")
        res.worked_minutes = _minutes(last - first)
        if last < end:
            res.early_leave_minutes = _minutes(end - last)
        elif last - end > OVERTIME_THRESHOLD:
            res.overtime_minutes = _minutes(last - end)
    elif now is not None and now < end + WINDOW_AFTER:
        res.flags.append("in_progress")
    else:
        res.flags.append("missing_checkout")

    if day_off:
        res.status = "worked_day_off"
    elif "missing_checkout" in res.flags:
        res.status = "missing_checkout"
    elif res.late_minutes:
        res.status = "late"
    else:
        res.status = "present"
    if len(window) > 2:
        res.flags.append("extra_punches")
    return res


def summarize(results: list[DayResult]) -> dict:
    counts: dict[str, int] = {}
    for r in results:
        counts[r.status] = counts.get(r.status, 0) + 1
    return {
        "counts": counts,
        "late_minutes": sum(r.late_minutes for r in results),
        "overtime_minutes": sum(r.overtime_minutes for r in results),
        "employees": len(results),
    }
