"""Lambda entry point for ZKTeco devices (Lambda Function URL, payload v2.0).

Request path:  device --HTTP--> CloudFront --HTTPS + secret header--> Function URL --> here

The Function URL is public by necessity (devices cannot sign requests), so
CloudFront adds a secret header and we refuse any request without it. That
keeps the only real entry point behind CloudFront.
"""

from __future__ import annotations

import base64
import hmac
import json
import os
import time
from email.utils import formatdate

from . import protocol as p
from .store import Store

MAX_BODY_BYTES = 1_000_000
UNREGISTERED_DELAY = 300  # unknown devices are asked to poll slowly

_store: Store | None = None


def _get_store() -> Store:
    global _store
    if _store is None:
        _store = Store()
    return _store


def _log(**fields) -> None:
    # Structured log line. Never logs request bodies: they carry employee data.
    print(json.dumps(fields, ensure_ascii=False, default=str))


def _resp(status: int, body: str) -> dict:
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "text/plain; charset=utf-8",
            # Some firmwares read the clock from this header.
            "Date": formatdate(usegmt=True),
            "Cache-Control": "no-store",
        },
        "body": body,
    }


def _body_bytes(event: dict) -> bytes:
    raw = event.get("body") or ""
    if event.get("isBase64Encoded"):
        return base64.b64decode(raw)
    return raw.encode("utf-8")


def _origin_ok(event: dict) -> bool:
    expected = os.environ.get("ORIGIN_SECRET", "")
    if not expected:
        return True  # local tests / simulator against the raw handler
    got = (event.get("headers") or {}).get("x-origin-verify", "")
    return hmac.compare_digest(got, expected)


def handler(event, context=None):
    started = time.time()
    method = event.get("requestContext", {}).get("http", {}).get("method", "GET").upper()
    path = (event.get("rawPath") or "/").rstrip("/").lower()
    qs = event.get("queryStringParameters") or {}
    sn = qs.get("SN") or qs.get("sn") or ""
    ip = event.get("headers", {}).get("x-forwarded-for", "").split(",")[0].strip()

    if not _origin_ok(event):
        return _resp(403, "Forbidden")
    if path in ("", "/", "/health"):
        return _resp(200, "zk-attendance: OK")
    if not path.startswith("/iclock/"):
        return _resp(404, "Not Found")
    if path == "/iclock/ping":
        return _resp(200, "OK")
    if not p.valid_sn(sn):
        return _resp(400, "Bad SN")

    body = _body_bytes(event) if method == "POST" else b""
    if len(body) > MAX_BODY_BYTES:
        return _resp(413, "Too Large")

    store = _get_store()
    device = store.get_device(sn)
    known = device is not None and device.active
    store.touch_device(sn, ip=ip, pushver=qs.get("pushver", ""), seen_unknown=not known)

    route = path.removeprefix("/iclock/")
    try:
        if route == "cdata" and method == "GET":
            result = _handshake(sn, device, known)
        elif route == "cdata" and method == "POST":
            result = _upload(store, sn, device, known, qs, body)
        elif route == "getrequest":
            result = _resp(200, p.format_commands(store.take_pending_commands(sn) if known else []))
        elif route == "devicecmd" and method == "POST":
            result = _device_cmd(store, sn, known, body)
        elif route == "registry":
            result = _resp(200, "RegistryCode=None" if not known else f"RegistryCode={sn}")
        elif route == "rtdata":
            result = _resp(200, f"DateTime={int(time.time())},ServerTZ=+0{device.timezone_hours if known else 3}00")
        else:
            result = _resp(200, "OK")  # unknown but harmless endpoints: never make a device retry-loop
    except Exception as exc:  # noqa: BLE001 - device must get an answer; details go to logs
        _log(level="error", sn=sn, route=route, error=repr(exc))
        result = _resp(500, "ERROR")

    _log(
        level="info",
        sn=sn,
        tenant=device.tenant_id if known else None,
        route=route,
        method=method,
        table=qs.get("table"),
        status=result["statusCode"],
        ms=int((time.time() - started) * 1000),
    )
    return result


def _handshake(sn, device, known):
    if not known:
        # Talk to it (so it shows up as "waiting to be claimed") but keep it quiet.
        return _resp(200, p.handshake_response(sn, delay=UNREGISTERED_DELAY))
    return _resp(
        200,
        p.handshake_response(sn, attlog_stamp=device.attlog_stamp, tz_hours=device.timezone_hours),
    )


def _upload(store, sn, device, known, qs, body):
    table = (qs.get("table") or "").upper()
    if table in p.BIOMETRIC_TABLES:
        # Biometrics are refused unread. Answer OK so the device stops sending them.
        _log(level="warn", sn=sn, event="biometric_upload_dropped", table=table, bytes=len(body))
        return _resp(200, "OK")
    if not known:
        # Not OK on purpose: the device keeps its logs and re-sends them once claimed.
        return _resp(403, "UNREGISTERED")

    text = p.decode_body(body)
    if table == "ATTLOG":
        punches, rejected = p.parse_attlog(text)
        new, dup = store.put_punches(device.tenant_id, sn, punches)
        store.set_attlog_stamp(sn, qs.get("Stamp") or qs.get("stamp") or "")
        _log(level="info", sn=sn, event="attlog", new=new, duplicate=dup, rejected=rejected)
        return _resp(200, f"OK: {len(punches)}")
    if table == "OPERLOG":
        res = p.parse_operlog(text)
        store.upsert_users(device.tenant_id, sn, res.users)
        if res.dropped_biometric:
            _log(level="warn", sn=sn, event="biometric_lines_dropped", count=res.dropped_biometric)
        return _resp(200, f"OK: {len(res.users) + res.dropped_biometric + res.other}")
    return _resp(200, "OK")


def _device_cmd(store, sn, known, body):
    if not known:
        return _resp(200, "OK")
    results = p.parse_devicecmd(p.decode_body(body))
    for r in results:
        store.complete_command(sn, r.command_id, r.return_code)
    return _resp(200, "OK")
