"""A fictional company used by the demo. All names and serial numbers are invented."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import time

TENANT_ID = "demo-alwaha"
COMPANY_NAME = "Al Waha Bakeries (fictional)"
TIMEZONE = "Asia/Riyadh"


@dataclass(frozen=True)
class Shift:
    name: str
    start: time
    end: time  # if end <= start the shift ends the next day

    @property
    def overnight(self) -> bool:
        return self.end <= self.start


MORNING = Shift("morning", time(7, 0), time(15, 0))
EVENING = Shift("evening", time(15, 0), time(23, 0))
NIGHT = Shift("night", time(23, 0), time(7, 0))
OFFICE = Shift("office", time(9, 0), time(17, 0))


@dataclass(frozen=True)
class Device:
    sn: str
    model: str
    site: str


@dataclass(frozen=True)
class Employee:
    pin: str
    name: str
    device_sn: str
    shift: Shift
    days_off: tuple[int, ...]  # Python weekday(): Mon=0 ... Fri=4, Sat=5, Sun=6
    # Personal habits make the data look like real people, not noise.
    punctuality: float = 0.85  # chance of arriving within tolerance
    forgets_checkout: float = 0.03
    absence: float = 0.03


DEVICES = [
    Device("SIMZK0OLAYA1", "MB160", "Olaya branch"),
    Device("SIMZK0MALQA2", "SpeedFace-V5L", "Al Malqa branch"),
    Device("SIMZK0BAKE03", "uFace 800", "Central bakery"),
]

_OLAYA, _MALQA, _BAKERY = (d.sn for d in DEVICES)

EMPLOYEES = [
    # Olaya branch: two shifts, one rotating day off each
    Employee("101", "Ahmed Saleh", _OLAYA, MORNING, (4,), 0.92),
    Employee("102", "Rakib Hossain", _OLAYA, MORNING, (5,), 0.88),
    Employee("103", "Imran Sheikh", _OLAYA, MORNING, (6,), 0.80, forgets_checkout=0.06),
    Employee("104", "Joseph Mathew", _OLAYA, EVENING, (0,), 0.90),
    Employee("105", "Sami Al-Otaibi", _OLAYA, EVENING, (1,), 0.70, absence=0.06),
    Employee("106", "Arjun Nair", _OLAYA, EVENING, (2,), 0.86),
    Employee("107", "Mahmoud Fathy", _OLAYA, EVENING, (3,), 0.84),
    # Al Malqa branch
    Employee("201", "Faisal Al-Harbi", _MALQA, MORNING, (4,), 0.95),
    Employee("202", "Shafiqul Islam", _MALQA, MORNING, (0,), 0.83),
    Employee("203", "Ramesh Kumar", _MALQA, MORNING, (2,), 0.87, forgets_checkout=0.08),
    Employee("204", "Omar Khaled", _MALQA, EVENING, (5,), 0.78),
    Employee("205", "Nurul Amin", _MALQA, EVENING, (6,), 0.89),
    Employee("206", "Abdullah Al-Qahtani", _MALQA, EVENING, (1,), 0.65, absence=0.08),
    # Central bakery: night production + office staff
    Employee("301", "Hany Mostafa", _BAKERY, NIGHT, (4,), 0.90),
    Employee("302", "Kamal Uddin", _BAKERY, NIGHT, (5,), 0.85),
    Employee("303", "Suresh Babu", _BAKERY, NIGHT, (6,), 0.82),
    Employee("304", "Yousef Al-Shammari", _BAKERY, NIGHT, (0,), 0.75, forgets_checkout=0.05),
    Employee("305", "Anwar Hossain", _BAKERY, MORNING, (3,), 0.88),
    Employee("306", "Ravi Shankar", _BAKERY, MORNING, (4,), 0.91),
    Employee("401", "Noura Al-Dosari", _BAKERY, OFFICE, (4, 5), 0.93),
    Employee("402", "Khalid Al-Mutairi", _BAKERY, OFFICE, (4, 5), 0.80),
    Employee("403", "Reem Al-Zahrani", _BAKERY, OFFICE, (4, 5), 0.96),
]


def employees_on(sn: str) -> list[Employee]:
    return [e for e in EMPLOYEES if e.device_sn == sn]
