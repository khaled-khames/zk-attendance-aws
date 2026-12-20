from adms import protocol as p
from adms.handler import handler
from tests.conftest import make_event

SN = "TESTSN0001"
TENANT = "acme"


def call(method, path, query, body=b"", headers=None):
    return handler(make_event(method, path, query, body, headers))


def test_unknown_device_is_pending_and_cannot_upload(store):
    r = call("GET", "/iclock/cdata", {"SN": SN, "options": "all"})
    assert r["statusCode"] == 200 and "Delay=300" in r["body"]

    r = call("POST", "/iclock/cdata", {"SN": SN, "table": "ATTLOG"}, b"1\t2026-12-20 08:00:00\t0\t1\n")
    assert r["statusCode"] == 403  # device keeps its logs and re-sends after it is claimed
    dev = store.get_device(SN)
    assert dev.status == "PENDING" and dev.tenant_id is None


def test_registered_device_full_flow(store):
    store.register_device(SN, TENANT, "Front door")
    r = call("GET", "/iclock/cdata", {"SN": SN, "options": "all"})
    assert "Delay=30" in r["body"]

    body = b"7\t2026-12-20 08:01:00\t0\t1\t0\n8\t2026-12-20 08:03:30\t0\t15\t0\n"
    r = call("POST", "/iclock/cdata", {"SN": SN, "table": "ATTLOG", "Stamp": "123"}, body)
    assert r["body"] == "OK: 2"
    # Same batch again (device missed our reply): no duplicates.
    call("POST", "/iclock/cdata", {"SN": SN, "table": "ATTLOG", "Stamp": "123"}, body)
    assert len(store.punches_for_day(TENANT, "2026-12-20")) == 2
    assert store.get_device(SN).attlog_stamp == "123"


def test_biometric_table_is_dropped(store):
    store.register_device(SN, TENANT)
    r = call("POST", "/iclock/cdata", {"SN": SN, "table": "BIODATA"}, b"BIODATA Pin=1\tTmp=SECRET\n")
    assert r["statusCode"] == 200
    scan = store.table.scan()["Items"]
    assert not any("SECRET" in str(i) for i in scan)


def test_operlog_stores_users_without_card_numbers(store):
    store.register_device(SN, TENANT)
    body = "USER PIN=9\tName=خالد\tPri=0\tCard=998877\tGrp=1\nFP PIN=9\tTMP=SECRET\n".encode()
    call("POST", "/iclock/cdata", {"SN": SN, "table": "OPERLOG"}, body)
    items = store.table.scan()["Items"]
    emp = next(i for i in items if i["SK"] == "EMP#9")
    assert emp["name"] == "خالد" and emp["card_set"] is True
    assert "998877" not in str(items) and "SECRET" not in str(items)


def test_commands_round_trip(store):
    store.register_device(SN, TENANT)
    cid = store.enqueue_command(SN, p.cmd_update_user("50", "New Hire"), TENANT)
    r = call("GET", "/iclock/getrequest", {"SN": SN})
    assert r["body"].startswith(f"C:{cid}:DATA UPDATE USERINFO PIN=50")
    # Not re-sent immediately while waiting for the result.
    assert call("GET", "/iclock/getrequest", {"SN": SN})["body"] == "OK"
    call("POST", "/iclock/devicecmd", {"SN": SN}, f"ID={cid}&Return=0&CMD=DATA\n".encode())
    item = store.table.get_item(Key={"PK": f"DEVICE#{SN}", "SK": f"CMD#{cid}"})["Item"]
    assert item["status"] == "DONE"


def test_device_cannot_complete_another_devices_command(store):
    store.register_device(SN, TENANT)
    store.register_device("OTHERSN99", "other-co")
    cid = store.enqueue_command("OTHERSN99", "REBOOT", "other-co")
    call("POST", "/iclock/devicecmd", {"SN": SN}, f"ID={cid}&Return=0&CMD=REBOOT\n".encode())
    item = store.table.get_item(Key={"PK": "DEVICE#OTHERSN99", "SK": f"CMD#{cid}"})["Item"]
    assert item["status"] == "PENDING"


def test_tenant_cannot_steal_device(store):
    store.register_device(SN, TENANT)
    import pytest

    with pytest.raises(PermissionError):
        store.register_device(SN, "attacker")


def test_origin_secret_enforced(store, monkeypatch):
    monkeypatch.setenv("ORIGIN_SECRET", "s3cret")
    assert call("GET", "/iclock/ping", {})["statusCode"] == 403
    assert call("GET", "/iclock/ping", {}, headers={"x-origin-verify": "s3cret"})["statusCode"] == 200


def test_bad_sn_rejected(store):
    assert call("GET", "/iclock/cdata", {"SN": "../x"})["statusCode"] == 400
