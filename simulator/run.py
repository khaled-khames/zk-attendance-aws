"""Run the simulated devices.

Local:   python -m simulator.run --url http://attendance.example.com --backfill-days 14
Lambda:  simulator.run.lambda_handler (EventBridge every 5 minutes)

Each run sends the punches that "happened" since the previous run. Windows
overlap by a minute on purpose; the server ignores duplicates.
"""

from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from .behavior import punches_between
from .company import DEVICES, TIMEZONE, employees_on
from .device import SimDevice, Transport, http_transport

TZ = ZoneInfo(TIMEZONE)


def run_window(send: Transport, start: datetime, end: datetime, *, sync_users: bool, log=print) -> dict:
    summary = {"window": [start.isoformat(), end.isoformat()], "devices": {}}
    for d in DEVICES:
        dev = SimDevice(d.sn, d.model, send, log=log)
        staff = employees_on(d.sn)
        hs = dev.handshake()
        users = dev.upload_users(staff)[0] if sync_users else None
        punches = punches_between(staff, start, end, d.model)
        # Real devices upload in batches; keep requests small.
        uploaded = 0
        for i in range(0, len(punches), 200):
            status, body = dev.upload_punches(punches[i : i + 200])
            if status == 200:
                uploaded += len(punches[i : i + 200])
        ran = dev.poll_commands()
        summary["devices"][d.sn] = {
            "handshake": hs,
            "users_status": users,
            "punches": len(punches),
            "uploaded": uploaded,
            "commands_run": [c[0] for c in ran],
        }
    return summary


def lambda_handler(event, context=None):
    base = os.environ["SIM_TARGET_URL"]
    now = datetime.now(TZ).replace(tzinfo=None, microsecond=0)
    days = int((event or {}).get("backfill_days", 0))
    if days:
        start = (now - timedelta(days=days)).replace(hour=0, minute=0, second=0)
        sync = True
    else:
        minutes = int(os.environ.get("SIM_WINDOW_MINUTES", "6"))
        start = now - timedelta(minutes=minutes)
        sync = now.minute < 6 and now.hour == 0  # refresh user list once a day
    result = run_window(http_transport(base), start, now, sync_users=sync)
    print(json.dumps(result))
    return result


def main() -> None:
    ap = argparse.ArgumentParser(description="ZKTeco ADMS device simulator")
    ap.add_argument("--url", required=True, help="server base URL, e.g. http://attendance.example.com")
    ap.add_argument("--backfill-days", type=int, default=0, help="send history for N past days")
    ap.add_argument("--minutes", type=int, default=6, help="window size when not backfilling")
    args = ap.parse_args()

    now = datetime.now(TZ).replace(tzinfo=None, microsecond=0)
    if args.backfill_days:
        start = (now - timedelta(days=args.backfill_days)).replace(hour=0, minute=0, second=0)
    else:
        start = now - timedelta(minutes=args.minutes)
    print(json.dumps(run_window(http_transport(args.url), start, now, sync_users=True), indent=2))


if __name__ == "__main__":
    main()
