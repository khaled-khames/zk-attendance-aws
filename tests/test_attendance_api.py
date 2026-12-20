import json
from datetime import date, datetime, time, timedelta

import pytest

from attendance.calc import Shift, compute_day
from tests.conftest import make_event

D = date(2026, 12, 14)  # Monday
MORNING = Shift(time(7, 0), time(15, 0), days_off=(4,), grace_minutes=10)
NIGHT = Shift(time(23, 0), time(7, 0))


def t(h, m, day=D):
    return datetime.combine(day, time(h, m))


def test_on_time_within_grace():
    r = compute_day("1", "A", D, MORNING, [t(7, 8), t(15, 5)])
    assert r.status == "present" and r.late_minutes == 0 and r.worked_minutes == 477


def test_late_beyond_grace_counts_full_minutes():
    r = compute_day("1", "A", D, MORNING, [t(7, 25), t(15, 0)])
    assert r.status == "late" and r.late_minutes == 25


def test_absent_vs_off_vs_not_yet():
    assert compute_day("1", "A", D, MORNING, []).status == "absent"
    friday = D + timedelta(days=4)
    assert compute_day("1", "A", friday, MORNING, []).status == "off"
    assert compute_day("1", "A", friday, MORNING, [t(8, 0, friday), t(12, 0, friday)]).status == "worked_day_off"
    assert compute_day("1", "A", D, MORNING, [], now=t(9, 0)).status == "not_yet"


def test_missing_checkout_and_in_progress():
    assert compute_day("1", "A", D, MORNING, [t(7, 0)]).status == "missing_checkout"
    r = compute_day("1", "A", D, MORNING, [t(7, 0)], now=t(12, 0))
    assert r.status == "present" and "in_progress" in r.flags


def test_overnight_shift_checkout_next_day():
    r = compute_day("1", "A", D, NIGHT, [t(22, 55), t(7, 40, D + timedelta(days=1))])
    assert r.status == "present" and r.check_out == "07:40" and r.overtime_minutes == 40


def test_double_tap_does_not_become_checkout():
    r = compute_day("1", "A", D, MORNING, [t(7, 0), t(7, 0) + timedelta(seconds=20)])
    assert r.status == "missing_checkout"


# ------------------------------------------------------------------ API


def api(method, path, tenant="acme", body=None, qs=None):
    from api.handler import handler

    ev = make_event(method, path, qs or {}, json.dumps(body).encode() if body is not None else b"")
    ev["requestContext"]["authorizer"] = {"jwt": {"claims": {"custom:tenant_id": tenant, "email": "x@y.z"}}} if tenant else {}
    r = handler(ev)
    return r["statusCode"], json.loads(r["body"])


@pytest.fixture
def api_store(store, monkeypatch):
    from api import handler as h

    monkeypatch.setattr(h, "_store", store)
    store.put_tenant("acme", "Acme")
    return store


def test_tenant_required(api_store):
    assert api("GET", "/api/me", tenant=None)[0] == 403


def test_claim_only_seen_devices_and_no_stealing(api_store):
    assert api("POST", "/api/devices", body={"sn": "NEWDEV01"})[1]["error"] == "device_never_connected"
    api_store.touch_device("NEWDEV01", seen_unknown=True)
    assert api("POST", "/api/devices", body={"sn": "newdev01", "name": "Door"})[0] == 200
    code, body = api("POST", "/api/devices", tenant="other", body={"sn": "NEWDEV01"})
    assert code == 409
    assert [d["sn"] for d in api("GET", "/api/devices")[1]["devices"]] == ["NEWDEV01"]
    assert api("GET", "/api/devices", tenant="other")[1]["devices"] == []


def test_cannot_command_other_tenants_device(api_store):
    api_store.register_device("THEIRS001", "other")
    code, body = api("POST", "/api/devices/THEIRS001/commands", body={"type": "reboot"})
    assert code == 404 and body["error"] == "device_not_found"


def test_commands_are_whitelisted(api_store):
    api_store.register_device("MINE0001", "acme")
    assert api("POST", "/api/devices/MINE0001/commands", body={"type": "CLEAR DATA"})[0] == 400
    assert api("POST", "/api/devices/MINE0001/commands", body={"type": "add_user", "pin": "1;x"})[0] == 400
    code, body = api("POST", "/api/devices/MINE0001/commands", body={"type": "add_user", "pin": "77", "name": "Sara"})
    assert code == 200
    cmds = api("GET", "/api/devices/MINE0001/commands")[1]["commands"]
    assert cmds[0]["command"].startswith("DATA UPDATE USERINFO PIN=77")


def test_demo_tenant_cannot_claim(api_store):
    api_store.touch_device("ANYDEV01", seen_unknown=True)
    assert api("POST", "/api/devices", tenant="demo-alwaha", body={"sn": "ANYDEV01"})[1]["error"] == "demo_read_only"


def test_employee_shift_validation_and_attendance(api_store):
    assert api("PUT", "/api/employees/5", body={"shift_start": "25:00"})[0] == 400
    assert api("PUT", "/api/employees/5", body={"days_off": [9]})[0] == 400
    assert api("PUT", "/api/employees/5", body={"name": "Mona", "shift_start": "07:00", "shift_end": "15:00",
                                                  "days_off": [4], "grace_minutes": 10})[0] == 200
    from adms.protocol import Punch

    api_store.register_device("DEV00001", "acme")
    api_store.put_punches("acme", "DEV00001", [Punch("5", t(7, 30), 0, 1), Punch("5", t(15, 2), 1, 1)])
    code, rep = api("GET", "/api/attendance", qs={"date": D.isoformat()})
    assert code == 200
    row = next(r for r in rep["rows"] if r["pin"] == "5")
    assert row["status"] == "late" and row["late_minutes"] == 30 and row["name"] == "Mona"
    # Another tenant sees nothing of it.
    assert api("GET", "/api/attendance", tenant="other", qs={"date": D.isoformat()})[1]["rows"] == []


def test_device_sync_keeps_dashboard_shift(api_store):
    from adms.protocol import UserRecord

    api("PUT", "/api/employees/9", body={"name": "Dashboard Name", "shift_start": "09:00", "shift_end": "17:00"})
    api_store.upsert_users("acme", "DEV1", [UserRecord("9", "DEVICE NAME")])
    emp = api_store.get_employee("acme", "9")
    assert emp["shift_start"] == "09:00" and emp["name"] == "Dashboard Name" and emp["seen_on"] == "DEV1"


def test_nightly_job_stores_results(api_store, monkeypatch):
    from adms.protocol import Punch
    from attendance import job

    monkeypatch.setattr(job, "Store", lambda: api_store)
    api("PUT", "/api/employees/5", body={"shift_start": "07:00", "shift_end": "15:00"})
    api_store.put_punches("acme", "D1", [Punch("5", t(7, 0), 0, 1), Punch("5", t(15, 0), 1, 1)])
    out = job.handler({"day": D.isoformat()})
    assert out["acme"] == {"present": 1}
    assert api_store.get_day_results("acme", D.isoformat())[0]["status"] == "present"
