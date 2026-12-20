from collections import Counter
from datetime import date, datetime, timedelta

from adms import protocol as p
from simulator.behavior import day_punches, punches_between
from simulator.company import DEVICES, EMPLOYEES, TENANT_ID, employees_on
from simulator.device import SimDevice
from simulator.run import run_window


def test_behaviour_is_deterministic_and_realistic():
    start, end = date(2026, 11, 1), date(2026, 11, 30)
    days = [start + timedelta(d) for d in range((end - start).days + 1)]
    all_p = [x for e in EMPLOYEES for d in days for x in day_punches(e, d, "MB160")]
    assert all_p == [x for e in EMPLOYEES for d in days for x in day_punches(e, d, "MB160")]

    ins = [x for x in all_p if x.state == 0]
    outs = [x for x in all_p if x.state == 1]
    assert 0.85 < len(outs) / len(ins) < 1.0  # some forgotten check-outs (and a few double taps)
    # Night shift check-outs land on the next day.
    night = [x for x in all_p if x.pin == "301" and x.state == 1]
    assert night and all(x.at.hour < 12 for x in night)


def test_days_off_respected():
    office = next(e for e in EMPLOYEES if e.pin == "401")
    friday = date(2026, 12, 18)
    assert friday.weekday() == 4
    assert day_punches(office, friday) == []


def test_windows_partition_without_gaps():
    staff = employees_on(DEVICES[0].sn)
    t0 = datetime(2026, 12, 1, 0, 0)
    whole = punches_between(staff, t0, t0 + timedelta(days=2))
    pieces = []
    t = t0
    while t < t0 + timedelta(days=2):
        pieces += punches_between(staff, t, t + timedelta(minutes=5))
        t += timedelta(minutes=5)
    assert whole == pieces


def test_end_to_end_simulator_to_dynamodb(store, local_transport):
    for d in DEVICES:
        store.register_device(d.sn, TENANT_ID, d.site)
    start = datetime(2026, 12, 14, 0, 0)
    end = datetime(2026, 12, 17, 0, 0)
    summary = run_window(local_transport, start, end, sync_users=True, log=lambda *_: None)
    sent = sum(v["uploaded"] for v in summary["devices"].values())
    stored = sum(
        len(store.punches_for_day(TENANT_ID, (start + timedelta(days=i)).strftime("%Y-%m-%d")))
        for i in range(3)
    )
    assert sent > 0 and stored == sent

    # Re-running the same window (a retry) adds nothing.
    run_window(local_transport, start, end, sync_users=False, log=lambda *_: None)
    again = sum(
        len(store.punches_for_day(TENANT_ID, (start + timedelta(days=i)).strftime("%Y-%m-%d")))
        for i in range(3)
    )
    assert again == stored

    emps = [i for i in store.table.scan()["Items"] if i["SK"].startswith("EMP#")]
    assert len(emps) == len(EMPLOYEES)


def test_simulated_device_executes_queued_commands(store, local_transport):
    sn = DEVICES[1].sn
    store.register_device(sn, TENANT_ID)
    dev = SimDevice(sn, "SpeedFace-V5L", local_transport, log=lambda *_: None)
    dev.handshake()
    store.enqueue_command(sn, p.cmd_update_user("900", "Trainee"), TENANT_ID)
    store.enqueue_command(sn, p.cmd_delete_user("does-not-exist"), TENANT_ID)
    ran = dev.poll_commands()
    assert [code for _, code, _ in ran] == [0, -1002]
    assert dev.users["900"] == "Trainee"
    statuses = Counter(
        i["status"] for i in store.table.scan()["Items"] if i["SK"].startswith("CMD#")
    )
    assert statuses == {"DONE": 1, "FAILED": 1}
