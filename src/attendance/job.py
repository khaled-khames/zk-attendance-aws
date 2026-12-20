"""Builds daily attendance for a tenant, and the nightly Lambda that runs it for all tenants."""

from __future__ import annotations

import json
import os
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from adms.store import Store

from .calc import DayResult, Shift, compute_day, summarize

TZ = ZoneInfo(os.environ.get("TENANT_TZ", "Asia/Riyadh"))


def local_now() -> datetime:
    return datetime.now(TZ).replace(tzinfo=None, microsecond=0)


def build_day(store: Store, tenant_id: str, day: date, now: datetime | None = None) -> list[DayResult]:
    employees = store.list_employees(tenant_id)
    punches: dict[str, list[datetime]] = {}
    for d in (day, day + timedelta(days=1)):
        for p in store.punches_for_day(tenant_id, d.isoformat()):
            punches.setdefault(p["pin"], []).append(datetime.fromisoformat(p["local_time"]))
    known = {e["pin"] for e in employees}
    results = [
        compute_day(e["pin"], e.get("name", ""), day, Shift.from_item(e), punches.get(e["pin"], []), now)
        for e in employees
    ]
    # Punches from PINs not (yet) known as employees still show up.
    for pin in sorted(set(punches) - known):
        results.append(compute_day(pin, "", day, None, punches[pin], now))
    return sorted(results, key=lambda r: (r.status, r.pin))


def day_report(store: Store, tenant_id: str, day: date) -> dict:
    """Stored result for past days; live computation for today/yesterday-not-yet-stored."""
    now = local_now()
    stored = store.get_day_results(tenant_id, day.isoformat()) if day < now.date() else []
    if stored:
        rows = stored
        computed = False
    else:
        rows = [r.to_item() for r in build_day(store, tenant_id, day, now)]
        computed = True
    results = [DayResult(**{k: v for k, v in r.items() if k in DayResult.__dataclass_fields__}) for r in rows]
    return {"day": day.isoformat(), "live": computed, "summary": summarize(results), "rows": [r.to_item() for r in results]}


def handler(event, context=None):
    """EventBridge, nightly at 00:30 local: finalise yesterday for every tenant."""
    store = Store()
    day = date.fromisoformat(event["day"]) if event and event.get("day") else local_now().date() - timedelta(days=1)
    done = {}
    for tenant in store.list_tenants():
        rows = build_day(store, tenant, day)
        store.save_day_results(tenant, day.isoformat(), [r.to_item() for r in rows])
        done[tenant] = summarize(rows)["counts"]
    _reset_demo_password()
    print(json.dumps({"day": day.isoformat(), "tenants": done}))
    return done


def _reset_demo_password() -> None:
    """The demo login is public; restore its password daily in case a visitor changed it."""
    pool, user, pwd = (os.environ.get(k) for k in ("USER_POOL_ID", "DEMO_USERNAME", "DEMO_PASSWORD"))
    if not (pool and user and pwd):
        return
    import boto3

    boto3.client("cognito-idp").admin_set_user_password(UserPoolId=pool, Username=user, Password=pwd, Permanent=True)
