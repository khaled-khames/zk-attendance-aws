"""Seed the fictional demo company: tenant record, employee shifts and the public demo login.

Idempotent; run by scripts/deploy.sh after `terraform apply`.
    python scripts/seed_demo.py --table zk-attendance --pool <user-pool-id>
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "src"))

from adms.store import Store  # noqa: E402
from simulator.company import COMPANY_NAME, EMPLOYEES, TENANT_ID  # noqa: E402



def seed(table: str, pool: str | None, user: str, password: str) -> None:
    store = Store(table)
    try:
        store.put_tenant(TENANT_ID, COMPANY_NAME)
        print("tenant created")
    except ClientError as e:
        if e.response["Error"]["Code"] != "ConditionalCheckFailedException":
            raise
    for e in EMPLOYEES:
        store.update_employee(TENANT_ID, e.pin, {
            "name": e.name,
            "shift_start": e.shift.start.strftime("%H:%M"),
            "shift_end": e.shift.end.strftime("%H:%M"),
            "days_off": list(e.days_off),
            "grace_minutes": 10,
        })
    print(f"{len(EMPLOYEES)} employee shifts set")

    if not pool:
        return
    idp = boto3.client("cognito-idp")
    try:
        idp.admin_create_user(
            UserPoolId=pool,
            Username=user,
            MessageAction="SUPPRESS",
            UserAttributes=[
                {"Name": "email", "Value": user},
                {"Name": "email_verified", "Value": "true"},
                {"Name": "custom:tenant_id", "Value": TENANT_ID},
                {"Name": "custom:company", "Value": COMPANY_NAME},
            ],
        )
        print("demo user created")
    except idp.exceptions.UsernameExistsException:
        pass
    idp.admin_set_user_password(UserPoolId=pool, Username=user, Password=password, Permanent=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--table", required=True)
    ap.add_argument("--pool")
    ap.add_argument("--demo-user", default="demo@attendance.demo")
    ap.add_argument("--demo-password", default="Demo-Attendance-2026")  # public on purpose
    a = ap.parse_args()
    seed(a.table, a.pool, a.demo_user, a.demo_password)
