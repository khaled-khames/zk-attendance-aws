"""Dashboard API (API Gateway HTTP API + Cognito JWT authorizer -> this Lambda).

The tenant always comes from the verified token (custom:tenant_id), never from
the request, so one company can never read or command another's data.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from adms import protocol as p
from adms.store import Store
from attendance.job import day_report, local_now

DEMO_TENANT = "demo-alwaha"
ONLINE_SECONDS = 10 * 60
PIN_RE = re.compile(r"^[0-9]{1,9}$")
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

_store: Store | None = None


def _get_store() -> Store:
    global _store
    if _store is None:
        _store = Store()
    return _store


class ApiError(Exception):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status, self.code = status, code


def _json_default(o):
    if isinstance(o, Decimal):
        return int(o) if o == o.to_integral_value() else float(o)
    if isinstance(o, set):
        return sorted(o)
    raise TypeError(type(o))


def _resp(status: int, body) -> dict:
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store"},
        "body": json.dumps(body, default=_json_default, ensure_ascii=False),
    }


def _claims(event) -> dict:
    return event.get("requestContext", {}).get("authorizer", {}).get("jwt", {}).get("claims", {}) or {}


def _body(event) -> dict:
    raw = event.get("body") or "{}"
    if event.get("isBase64Encoded"):
        import base64

        raw = base64.b64decode(raw).decode()
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ApiError(400, "invalid_json") from e
    if not isinstance(data, dict):
        raise ApiError(400, "invalid_json")
    return data


def _date_param(qs: dict) -> date:
    raw = (qs or {}).get("date")
    if not raw:
        return local_now().date()
    try:
        d = date.fromisoformat(raw)
    except ValueError as e:
        raise ApiError(400, "invalid_date") from e
    if d > local_now().date() + timedelta(days=1) or d < date(2020, 1, 1):
        raise ApiError(400, "invalid_date")
    return d


def _device_view(item: dict) -> dict:
    last = item.get("last_seen")
    online = False
    if last:
        seen = datetime.strptime(last, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        online = (datetime.now(timezone.utc) - seen).total_seconds() < ONLINE_SECONDS
    return {
        "sn": item["PK"].removeprefix("DEVICE#"),
        "name": item.get("name", ""),
        "status": item.get("status"),
        "last_seen": last,
        "online": online,
        "push_version": item.get("push_version"),
    }


def _owned_device(store: Store, tenant: str, sn: str):
    dev = store.get_device(sn) if p.valid_sn(sn) else None
    if dev is None or dev.tenant_id != tenant:
        raise ApiError(404, "device_not_found")  # same answer whether it exists elsewhere or not
    return dev


# ------------------------------------------------------------------ routes


def get_me(store, tenant, claims, **_):
    t = store.get_tenant(tenant) or {}
    return {"tenant_id": tenant, "company": t.get("company", ""), "email": claims.get("email"), "demo": tenant == DEMO_TENANT}


def get_overview(store, tenant, **_):
    today = local_now().date()
    report = day_report(store, tenant, today)
    punches = sorted(store.punches_for_day(tenant, today.isoformat()), key=lambda x: x["local_time"], reverse=True)
    names = {e["pin"]: e.get("name", "") for e in store.list_employees(tenant)}
    devices = [_device_view(d) for d in store.list_tenant_devices(tenant)]
    return {
        "day": today.isoformat(),
        "summary": report["summary"],
        "devices": devices,
        "recent": [
            {"pin": x["pin"], "name": names.get(x["pin"], ""), "time": x["local_time"], "state": x.get("state"),
             "verify": x.get("verify"), "device": x.get("device_sn")}
            for x in punches[:15]
        ],
    }


def get_attendance(store, tenant, qs, **_):
    return day_report(store, tenant, _date_param(qs))


def get_punches(store, tenant, qs, **_):
    d = _date_param(qs)
    items = sorted(store.punches_for_day(tenant, d.isoformat()), key=lambda x: x["local_time"])
    return {"day": d.isoformat(), "punches": [
        {k: x.get(k) for k in ("pin", "local_time", "state", "verify", "device_sn")} for x in items
    ]}


def get_devices(store, tenant, **_):
    return {"devices": [_device_view(d) for d in store.list_tenant_devices(tenant)]}


def post_devices(store, tenant, body, **_):
    if tenant == DEMO_TENANT:
        raise ApiError(403, "demo_read_only")
    sn = str(body.get("sn", "")).strip().upper()
    name = str(body.get("name", "")).strip()[:60]
    if not p.valid_sn(sn):
        raise ApiError(400, "invalid_sn")
    dev = store.get_device(sn)
    # Only a device that has already contacted the server can be claimed.
    if dev is None:
        raise ApiError(404, "device_never_connected")
    try:
        store.register_device(sn, tenant, name or sn)
    except PermissionError as e:
        raise ApiError(409, "device_owned_by_another_company") from e
    return {"ok": True, "sn": sn}


def get_device_commands(store, tenant, sn, **_):
    _owned_device(store, tenant, sn)
    return {"commands": [
        {k: c.get(k) for k in ("command_id", "command", "status", "created_at", "completed_at", "return_code")}
        for c in store.list_commands(sn)
    ]}


def post_device_command(store, tenant, sn, body, **_):
    _owned_device(store, tenant, sn)
    kind = body.get("type")
    if kind in p.SIMPLE_COMMANDS:
        cmd = p.SIMPLE_COMMANDS[kind]
    elif kind in ("add_user", "delete_user"):
        pin = str(body.get("pin", ""))
        if not PIN_RE.match(pin):
            raise ApiError(400, "invalid_pin")
        cmd = p.cmd_update_user(pin, str(body.get("name", ""))[:24]) if kind == "add_user" else p.cmd_delete_user(pin)
    else:
        raise ApiError(400, "unknown_command")
    cid = store.enqueue_command(sn, cmd, tenant)
    return {"ok": True, "command_id": cid}


def get_employees(store, tenant, **_):
    emps = sorted(store.list_employees(tenant), key=lambda e: int(e["pin"]) if e["pin"].isdigit() else 0)
    keep = ("pin", "name", "shift_start", "shift_end", "days_off", "grace_minutes", "seen_on", "card_set")
    return {"employees": [{k: e.get(k) for k in keep if k in e} for e in emps]}


def put_employee(store, tenant, pin, body, **_):
    if not PIN_RE.match(pin):
        raise ApiError(400, "invalid_pin")
    fields = {}
    if "name" in body:
        fields["name"] = str(body["name"]).strip()[:60]
    for k in ("shift_start", "shift_end"):
        if k in body:
            if not TIME_RE.match(str(body[k])):
                raise ApiError(400, f"invalid_{k}")
            fields[k] = body[k]
    if "days_off" in body:
        days = body["days_off"]
        if not isinstance(days, list) or not all(isinstance(d, int) and 0 <= d <= 6 for d in days):
            raise ApiError(400, "invalid_days_off")
        fields["days_off"] = sorted(set(days))
    if "grace_minutes" in body:
        g = body["grace_minutes"]
        if not isinstance(g, int) or not 0 <= g <= 120:
            raise ApiError(400, "invalid_grace")
        fields["grace_minutes"] = g
    store.update_employee(tenant, pin, fields)
    return {"ok": True}


ROUTES = [
    ("GET", re.compile(r"^/api/me$"), get_me),
    ("GET", re.compile(r"^/api/overview$"), get_overview),
    ("GET", re.compile(r"^/api/attendance$"), get_attendance),
    ("GET", re.compile(r"^/api/punches$"), get_punches),
    ("GET", re.compile(r"^/api/devices$"), get_devices),
    ("POST", re.compile(r"^/api/devices$"), post_devices),
    ("GET", re.compile(r"^/api/devices/(?P<sn>[A-Za-z0-9_-]+)/commands$"), get_device_commands),
    ("POST", re.compile(r"^/api/devices/(?P<sn>[A-Za-z0-9_-]+)/commands$"), post_device_command),
    ("GET", re.compile(r"^/api/employees$"), get_employees),
    ("PUT", re.compile(r"^/api/employees/(?P<pin>[^/]+)$"), put_employee),
]


def handler(event, context=None):
    method = event.get("requestContext", {}).get("http", {}).get("method", "GET")
    path = event.get("rawPath", "/")
    claims = _claims(event)
    tenant = claims.get("custom:tenant_id")
    if not tenant:
        return _resp(403, {"error": "no_tenant"})
    try:
        for m, rx, fn in ROUTES:
            match = rx.match(path)
            if m == method and match:
                body = _body(event) if method in ("POST", "PUT") else {}
                result = fn(_get_store(), tenant, claims=claims, qs=event.get("queryStringParameters") or {},
                            body=body, **match.groupdict())
                return _resp(200, result)
        return _resp(404, {"error": "not_found"})
    except ApiError as e:
        return _resp(e.status, {"error": e.code})
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"level": "error", "path": path, "error": repr(exc)}))
        return _resp(500, {"error": "internal"})
