"""Deterministic, realistic punches.

Each (employee, date) gets its own seeded random generator, so any run of
the simulator produces the same day for the same person. That lets a
stateless Lambda send "whatever happened in the last few minutes" every
5 minutes, and lets the server's idempotent keys absorb overlaps.

Patterns modelled (what real attendance data looks like):
  * most people arrive a few minutes early or on time
  * some are late, a few very late; each person has their own punctuality
  * absences, forgotten check-outs, accidental double punches
  * early leaves and overtime
  * overnight shifts whose check-out falls on the next calendar day
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from .company import Employee

CHECK_IN, CHECK_OUT = 0, 1
VERIFY_FINGER, VERIFY_FACE, VERIFY_CARD = 1, 15, 4


@dataclass(frozen=True)
class SimPunch:
    pin: str
    device_sn: str
    at: datetime  # local, naive
    state: int
    verify: int

    def attlog_line(self) -> str:
        return f"{self.pin}\t{self.at:%Y-%m-%d %H:%M:%S}\t{self.state}\t{self.verify}\t0\t0\t0"


def _rng(emp: Employee, day: date) -> random.Random:
    seed = hashlib.sha256(f"{emp.pin}|{emp.device_sn}|{day.isoformat()}".encode()).hexdigest()
    return random.Random(int(seed[:16], 16))


def _verify_for(device_model_hint: str, rng: random.Random) -> int:
    if "Face" in device_model_hint:
        return VERIFY_FACE if rng.random() < 0.95 else VERIFY_CARD
    return VERIFY_FINGER if rng.random() < 0.93 else VERIFY_CARD


def day_punches(emp: Employee, day: date, device_model: str = "") -> list[SimPunch]:
    """All punches of one shift that *starts* on `day`."""
    if day.weekday() in emp.days_off:
        return []
    rng = _rng(emp, day)
    if rng.random() < emp.absence:
        return []

    start = datetime.combine(day, emp.shift.start)
    end = datetime.combine(day + timedelta(days=1) if emp.shift.overnight else day, emp.shift.end)

    # Arrival
    if rng.random() < emp.punctuality:
        arrive = start + timedelta(minutes=rng.uniform(-15, 4))
    elif rng.random() < 0.8:
        arrive = start + timedelta(minutes=rng.uniform(6, 25))  # late
    else:
        arrive = start + timedelta(minutes=rng.uniform(30, 95))  # very late

    # Departure
    roll = rng.random()
    if roll < 0.06:
        leave = end - timedelta(minutes=rng.uniform(20, 120))  # early leave
    elif roll < 0.16:
        leave = end + timedelta(minutes=rng.uniform(30, 150))  # overtime
    else:
        leave = end + timedelta(minutes=rng.uniform(-3, 20))

    arrive = arrive.replace(microsecond=0) + timedelta(seconds=rng.randint(0, 59))
    leave = leave.replace(microsecond=0) + timedelta(seconds=rng.randint(0, 59))

    punches = [SimPunch(emp.pin, emp.device_sn, arrive, CHECK_IN, _verify_for(device_model, rng))]
    if rng.random() < 0.03:  # nervous double tap a few seconds later
        punches.append(
            SimPunch(emp.pin, emp.device_sn, arrive + timedelta(seconds=rng.randint(3, 40)), CHECK_IN,
                     punches[0].verify)
        )
    if rng.random() >= emp.forgets_checkout:
        punches.append(SimPunch(emp.pin, emp.device_sn, leave, CHECK_OUT, _verify_for(device_model, rng)))
    return punches


def punches_between(employees: list[Employee], start: datetime, end: datetime, device_model: str = "") -> list[SimPunch]:
    """Punches with start < at <= end (local time). Looks back one day for overnight shifts."""
    out: list[SimPunch] = []
    day = (start - timedelta(days=1)).date()
    while day <= end.date():
        for emp in employees:
            for p in day_punches(emp, day, device_model):
                if start < p.at <= end:
                    out.append(p)
        day += timedelta(days=1)
    return sorted(out, key=lambda p: p.at)
