"""DynamoDB single-table access for devices, punches, users and commands.

Key design (one table, tenants never share a partition):

    PK                              SK                              item
    DEVICE#<sn>                     META                            device -> tenant, status, last_seen
    DEVICE#<sn>                     CMD#<id>                        queued command (PENDING/SENT/DONE/FAILED)
    TENANT#<t>                      EMP#<pin>                       employee as enrolled on devices
    TENANT#<t>#PUNCH#<yyyy-mm-dd>   <hh:mm:ss>#<pin>#<sn>           one punch (idempotent key)

GSI1 (GSI1PK, GSI1SK) lists a tenant's devices: TENANT#<t> / DEVICE#<sn>.

A device is looked up by serial number only, which is all the protocol gives us.
Unknown serials are kept as PENDING so the owner can claim them in the dashboard.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone

import boto3
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from .protocol import Punch, UserRecord

MAX_COMMANDS_PER_POLL = 10
SENT_RETRY_SECONDS = 300  # a SENT command with no result is re-sent after this


def _now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass
class Device:
    sn: str
    tenant_id: str | None
    status: str  # ACTIVE | PENDING | DISABLED
    attlog_stamp: str = "None"
    timezone_hours: int = 3

    @property
    def active(self) -> bool:
        return self.status == "ACTIVE" and bool(self.tenant_id)


class Store:
    def __init__(self, table_name: str | None = None, dynamodb=None):
        self.table_name = table_name or os.environ["TABLE_NAME"]
        self.ddb = dynamodb or boto3.resource("dynamodb")
        self.table = self.ddb.Table(self.table_name)

    # ---------- devices ----------

    def get_device(self, sn: str) -> Device | None:
        item = self.table.get_item(Key={"PK": f"DEVICE#{sn}", "SK": "META"}).get("Item")
        if not item:
            return None
        return Device(
            sn=sn,
            tenant_id=item.get("tenant_id"),
            status=item.get("status", "PENDING"),
            attlog_stamp=str(item.get("attlog_stamp", "None")),
            timezone_hours=int(item.get("timezone_hours", 3)),
        )

    def touch_device(self, sn: str, *, ip: str = "", pushver: str = "", seen_unknown: bool = False) -> None:
        """Record last contact. Unknown devices are created as PENDING (never ACTIVE)."""
        names = {"#ls": "last_seen", "#ip": "last_ip"}
        values = {":ls": _now_iso(), ":ip": ip or "-"}
        expr = "SET #ls = :ls, #ip = :ip"
        if pushver:
            names["#pv"] = "push_version"
            values[":pv"] = pushver
            expr += ", #pv = :pv"
        if seen_unknown:
            names["#st"] = "status"
            names["#fs"] = "first_seen"
            values[":pending"] = "PENDING"
            expr += ", #st = if_not_exists(#st, :pending), #fs = if_not_exists(#fs, :ls)"
            # Expire abandoned pending records after 30 days.
            names["#ttl"] = "ttl"
            values[":ttl"] = int(time.time()) + 30 * 86400
            expr += ", #ttl = :ttl"
        self.table.update_item(
            Key={"PK": f"DEVICE#{sn}", "SK": "META"},
            UpdateExpression=expr,
            ExpressionAttributeNames=names,
            ExpressionAttributeValues=values,
        )

    def register_device(self, sn: str, tenant_id: str, name: str = "", timezone_hours: int = 3) -> None:
        """Bind a serial to a tenant. Refuses to steal a device owned by another tenant."""
        try:
            self.table.update_item(
                Key={"PK": f"DEVICE#{sn}", "SK": "META"},
                UpdateExpression=(
                    "SET tenant_id = :t, #st = :a, #nm = :n, timezone_hours = :tz, "
                    "GSI1PK = :g1, GSI1SK = :g2 REMOVE #ttl"
                ),
                ConditionExpression="attribute_not_exists(tenant_id) OR tenant_id = :t",
                ExpressionAttributeNames={"#st": "status", "#nm": "name", "#ttl": "ttl"},
                ExpressionAttributeValues={
                    ":t": tenant_id,
                    ":a": "ACTIVE",
                    ":n": name or sn,
                    ":tz": timezone_hours,
                    ":g1": f"TENANT#{tenant_id}",
                    ":g2": f"DEVICE#{sn}",
                },
            )
        except ClientError as e:
            if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                raise PermissionError(f"device {sn} belongs to another tenant") from e
            raise

    def set_attlog_stamp(self, sn: str, stamp: str) -> None:
        if not stamp or not stamp.isdigit():
            return
        self.table.update_item(
            Key={"PK": f"DEVICE#{sn}", "SK": "META"},
            UpdateExpression="SET attlog_stamp = :s",
            ExpressionAttributeValues={":s": stamp},
        )

    def list_tenant_devices(self, tenant_id: str) -> list[dict]:
        resp = self.table.query(
            IndexName="GSI1",
            KeyConditionExpression=Key("GSI1PK").eq(f"TENANT#{tenant_id}") & Key("GSI1SK").begins_with("DEVICE#"),
        )
        return resp.get("Items", [])

    # ---------- punches ----------

    def put_punches(self, tenant_id: str, sn: str, punches: list[Punch]) -> tuple[int, int]:
        """Store punches idempotently. Returns (new, duplicates).

        Devices re-send a batch when they miss our reply, so every punch has a
        natural key (day, time, pin, device) and a conditional put.
        """
        new = dup = 0
        received = _now_iso()
        for p in punches:
            day = p.timestamp.strftime("%Y-%m-%d")
            item = {
                "PK": f"TENANT#{tenant_id}#PUNCH#{day}",
                "SK": f"{p.timestamp.strftime('%H:%M:%S')}#{p.pin}#{sn}",
                "tenant_id": tenant_id,
                "pin": p.pin,
                "device_sn": sn,
                "local_time": p.timestamp.strftime("%Y-%m-%dT%H:%M:%S"),
                "state": p.state,
                "verify": p.verify_name,
                "workcode": p.workcode,
                "received_at": received,
            }
            try:
                self.table.put_item(Item=item, ConditionExpression="attribute_not_exists(PK)")
                new += 1
            except ClientError as e:
                if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                    dup += 1
                else:
                    raise
        return new, dup

    def punches_for_day(self, tenant_id: str, day: str) -> list[dict]:
        items, kwargs = [], {"KeyConditionExpression": Key("PK").eq(f"TENANT#{tenant_id}#PUNCH#{day}")}
        while True:
            resp = self.table.query(**kwargs)
            items.extend(resp.get("Items", []))
            if "LastEvaluatedKey" not in resp:
                return items
            kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]

    # ---------- users ----------

    def upsert_users(self, tenant_id: str, sn: str, users: list[UserRecord]) -> int:
        """Users reported by a device. Never overwrites dashboard-owned fields (shift, name)."""
        for u in users:
            self.table.update_item(
                Key={"PK": f"TENANT#{tenant_id}", "SK": f"EMP#{u.pin}"},
                UpdateExpression=(
                    "SET pin = :p, #nm = if_not_exists(#nm, :n), privilege = :pr, "
                    "card_set = :c, seen_on = :s, updated_at = :u"
                ),
                ExpressionAttributeNames={"#nm": "name"},
                ExpressionAttributeValues={
                    ":p": u.pin,
                    ":n": u.name,
                    ":pr": u.privilege,
                    ":c": bool(u.card and u.card != "0"),  # never store the card number itself
                    ":s": sn,
                    ":u": _now_iso(),
                },
            )
        return len(users)

    # ---------- commands ----------

    def enqueue_command(self, sn: str, command: str, tenant_id: str) -> str:
        cid = str(time.time_ns() // 1_000_000)  # ms since epoch: unique, ordered
        self.table.put_item(
            Item={
                "PK": f"DEVICE#{sn}",
                "SK": f"CMD#{cid}",
                "command_id": cid,
                "command": command,
                "tenant_id": tenant_id,
                "status": "PENDING",
                "created_at": _now_iso(),
                "ttl": int(time.time()) + 30 * 86400,
            }
        )
        return cid

    def take_pending_commands(self, sn: str) -> list[tuple[str, str]]:
        resp = self.table.query(
            KeyConditionExpression=Key("PK").eq(f"DEVICE#{sn}") & Key("SK").begins_with("CMD#"),
        )
        now = time.time()
        out: list[tuple[str, str]] = []
        for item in resp.get("Items", []):
            status = item.get("status")
            due = status == "PENDING" or (
                status == "SENT" and now - float(item.get("sent_epoch", 0)) > SENT_RETRY_SECONDS
            )
            if not due:
                continue
            self.table.update_item(
                Key={"PK": item["PK"], "SK": item["SK"]},
                UpdateExpression="SET #st = :s, sent_epoch = :e, attempts = if_not_exists(attempts, :z) + :one",
                ExpressionAttributeNames={"#st": "status"},
                ExpressionAttributeValues={":s": "SENT", ":e": int(now), ":z": 0, ":one": 1},
            )
            out.append((item["command_id"], item["command"]))
            if len(out) >= MAX_COMMANDS_PER_POLL:
                break
        return out

    def complete_command(self, sn: str, command_id: str, return_code: int) -> bool:
        if not command_id.isdigit():
            return False
        try:
            self.table.update_item(
                Key={"PK": f"DEVICE#{sn}", "SK": f"CMD#{command_id}"},
                UpdateExpression="SET #st = :s, return_code = :r, completed_at = :c",
                ConditionExpression="attribute_exists(PK)",
                ExpressionAttributeNames={"#st": "status"},
                ExpressionAttributeValues={
                    ":s": "DONE" if return_code >= 0 else "FAILED",
                    ":r": return_code,
                    ":c": _now_iso(),
                },
            )
            return True
        except ClientError as e:
            if e.response["Error"]["Code"] == "ConditionalCheckFailedException":
                return False  # a device cannot complete another device's command
            raise

    # ---------- tenants (dashboard side) ----------

    def put_tenant(self, tenant_id: str, company: str) -> None:
        self.table.put_item(
            Item={
                "PK": f"TENANT#{tenant_id}",
                "SK": "META",
                "tenant_id": tenant_id,
                "company": company,
                "created_at": _now_iso(),
                "GSI1PK": "TENANTS",
                "GSI1SK": tenant_id,
            },
            ConditionExpression="attribute_not_exists(PK)",
        )

    def get_tenant(self, tenant_id: str) -> dict | None:
        return self.table.get_item(Key={"PK": f"TENANT#{tenant_id}", "SK": "META"}).get("Item")

    def list_tenants(self) -> list[str]:
        resp = self.table.query(IndexName="GSI1", KeyConditionExpression=Key("GSI1PK").eq("TENANTS"))
        return [i["tenant_id"] for i in resp.get("Items", [])]

    def list_employees(self, tenant_id: str) -> list[dict]:
        resp = self.table.query(
            KeyConditionExpression=Key("PK").eq(f"TENANT#{tenant_id}") & Key("SK").begins_with("EMP#"),
        )
        return resp.get("Items", [])

    def get_employee(self, tenant_id: str, pin: str) -> dict | None:
        return self.table.get_item(Key={"PK": f"TENANT#{tenant_id}", "SK": f"EMP#{pin}"}).get("Item")

    def update_employee(self, tenant_id: str, pin: str, fields: dict) -> None:
        """Dashboard-owned fields only (name, shift). Creates the employee if missing."""
        names = {f"#f{i}": k for i, k in enumerate(fields)}
        values = {f":v{i}": v for i, v in enumerate(fields.values())}
        values.update({":p": pin, ":u": _now_iso()})
        sets = ["pin = :p", "updated_at = :u"] + [f"#f{i} = :v{i}" for i in range(len(fields))]
        kwargs = {"ExpressionAttributeNames": names} if names else {}
        self.table.update_item(
            Key={"PK": f"TENANT#{tenant_id}", "SK": f"EMP#{pin}"},
            UpdateExpression="SET " + ", ".join(sets),
            ExpressionAttributeValues=values,
            **kwargs,
        )

    def delete_employee(self, tenant_id: str, pin: str) -> None:
        self.table.delete_item(Key={"PK": f"TENANT#{tenant_id}", "SK": f"EMP#{pin}"})

    def list_commands(self, sn: str, limit: int = 20) -> list[dict]:
        resp = self.table.query(
            KeyConditionExpression=Key("PK").eq(f"DEVICE#{sn}") & Key("SK").begins_with("CMD#"),
            ScanIndexForward=False,
            Limit=limit,
        )
        return resp.get("Items", [])

    def save_day_results(self, tenant_id: str, day: str, items: list[dict]) -> None:
        with self.table.batch_writer(overwrite_by_pkeys=["PK", "SK"]) as batch:
            for it in items:
                batch.put_item(Item={"PK": f"TENANT#{tenant_id}#DAY#{day}", "SK": f"EMP#{it['pin']}", **it})

    def get_day_results(self, tenant_id: str, day: str) -> list[dict]:
        resp = self.table.query(KeyConditionExpression=Key("PK").eq(f"TENANT#{tenant_id}#DAY#{day}"))
        return resp.get("Items", [])
