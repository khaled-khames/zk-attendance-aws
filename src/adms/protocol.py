"""Pure helpers for the ZKTeco ADMS (PUSH SDK) attendance protocol.

Nothing here touches AWS, so it can be unit-tested and reused by the
simulator. The protocol is plain HTTP with tab-separated text bodies:

    GET  /iclock/cdata?SN=..&options=all   handshake -> "GET OPTION FROM: <SN>" + options
    POST /iclock/cdata?SN=..&table=ATTLOG  punches, one per line
    POST /iclock/cdata?SN=..&table=OPERLOG user records (and, if allowed, templates)
    GET  /iclock/getrequest?SN=..          device polls for queued commands
    POST /iclock/devicecmd?SN=..           device reports command results

Privacy rule (Saudi PDPL): biometric templates never leave the device.
We ask the device not to send them (TransFlag) and we also drop them on
arrival if a firmware ignores that request.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime

# Tables we accept. Anything biometric is refused by name.
BIOMETRIC_TABLES = {"BIODATA", "ATTPHOTO", "FINGERTMP", "FACE", "USERPIC", "BIOPHOTO"}
BIOMETRIC_OPERLOG_PREFIXES = ("FP ", "FACE ", "BIODATA ", "USERPIC ", "BIOPHOTO ", "FVEIN ")

# Only attendance logs and operation logs (user records). No EnrollFP, FPImag,
# FACE, UserPic, BioPhoto: the device is told not to upload biometrics at all.
TRANS_FLAG = "TransData AttLog\tOpLog"

SN_RE = re.compile(r"^[A-Za-z0-9\-_]{4,32}$")

VERIFY_MODES = {
    0: "password",
    1: "fingerprint",
    2: "card",
    3: "password",
    4: "card",
    15: "face",
    25: "palm",
}

PUNCH_STATES = {
    0: "check_in",
    1: "check_out",
    2: "break_out",
    3: "break_in",
    4: "overtime_in",
    5: "overtime_out",
    255: "unspecified",
}


@dataclass(frozen=True)
class Punch:
    pin: str
    timestamp: datetime  # device local time, naive
    state: int
    verify: int
    workcode: str = ""

    @property
    def state_name(self) -> str:
        return PUNCH_STATES.get(self.state, f"state_{self.state}")

    @property
    def verify_name(self) -> str:
        return VERIFY_MODES.get(self.verify, f"verify_{self.verify}")


@dataclass(frozen=True)
class UserRecord:
    pin: str
    name: str = ""
    privilege: int = 0
    card: str = ""
    group: str = ""


@dataclass
class OperlogResult:
    users: list[UserRecord] = field(default_factory=list)
    dropped_biometric: int = 0
    other: int = 0


@dataclass(frozen=True)
class CommandResult:
    command_id: str
    return_code: int
    cmd: str


def valid_sn(sn: str | None) -> bool:
    return bool(sn) and bool(SN_RE.match(sn))


def decode_body(raw: bytes) -> str:
    """Devices send UTF-8 on recent firmware; older ones use a local code page."""
    for enc in ("utf-8", "cp1256", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _parse_time(value: str) -> datetime | None:
    value = value.strip()
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S", "%Y/%m/%d %H:%M:%S"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return None


def _int(value: str, default: int = 0) -> int:
    try:
        return int(value.strip())
    except (ValueError, AttributeError):
        return default


def parse_attlog(body: str) -> tuple[list[Punch], int]:
    """Parse ATTLOG lines: PIN \\t time \\t state \\t verify \\t workcode \\t ...

    Returns (punches, rejected_line_count). Malformed lines are skipped, never fatal:
    a device that gets an error keeps re-sending the same batch forever.
    """
    punches: list[Punch] = []
    rejected = 0
    for line in body.splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 2:
            rejected += 1
            continue
        pin = parts[0].strip()
        ts = _parse_time(parts[1])
        if not pin or ts is None or len(pin) > 24:
            rejected += 1
            continue
        punches.append(
            Punch(
                pin=pin,
                timestamp=ts,
                state=_int(parts[2]) if len(parts) > 2 else 255,
                verify=_int(parts[3]) if len(parts) > 3 else 0,
                workcode=parts[4].strip() if len(parts) > 4 else "",
            )
        )
    return punches, rejected


def _kv_fields(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for chunk in text.split("\t"):
        if "=" in chunk:
            k, v = chunk.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def parse_operlog(body: str) -> OperlogResult:
    """Parse OPERLOG: keeps USER lines, drops every biometric line unread."""
    result = OperlogResult()
    for line in body.splitlines():
        if not line.strip():
            continue
        if line.startswith(BIOMETRIC_OPERLOG_PREFIXES):
            result.dropped_biometric += 1
            continue
        if line.startswith("USER "):
            f = _kv_fields(line[5:])
            pin = f.get("PIN", "")
            if not pin:
                result.other += 1
                continue
            result.users.append(
                UserRecord(
                    pin=pin,
                    name=f.get("Name", ""),
                    privilege=_int(f.get("Pri", "0")),
                    card=f.get("Card", ""),
                    group=f.get("Grp", ""),
                )
            )
        else:
            result.other += 1  # OPLOG admin events etc.: counted, not stored
    return result


def parse_devicecmd(body: str) -> list[CommandResult]:
    """Device replies look like: ID=12&Return=0&CMD=DATA (one per line)."""
    results = []
    for line in body.splitlines():
        line = line.strip()
        if not line:
            continue
        fields = dict(p.split("=", 1) for p in line.split("&") if "=" in p)
        if "ID" not in fields:
            continue
        results.append(
            CommandResult(
                command_id=fields["ID"],
                return_code=_int(fields.get("Return", "-1"), -1),
                cmd=fields.get("CMD", ""),
            )
        )
    return results


def handshake_response(
    sn: str,
    *,
    attlog_stamp: str = "None",
    tz_hours: int = 3,
    delay: int = 30,
    realtime: bool = True,
) -> str:
    """Options the device stores and follows. Delay = seconds between polls."""
    lines = [
        f"GET OPTION FROM: {sn}",
        f"ATTLOGStamp={attlog_stamp}",
        "OPERLOGStamp=9999",
        "ATTPHOTOStamp=None",
        "ErrorDelay=60",
        f"Delay={delay}",
        "TransTimes=00:00;14:05",
        "TransInterval=1",
        f"TransFlag={TRANS_FLAG}",
        f"TimeZone={tz_hours}",
        f"Realtime={1 if realtime else 0}",
        "Encrypt=None",
    ]
    return "\n".join(lines) + "\n"


def _sanitize(value: str) -> str:
    # Tabs/newlines would let one field inject extra protocol fields or commands.
    return re.sub(r"[\t\r\n]", " ", value or "").strip()


def cmd_update_user(pin: str, name: str = "", privilege: int = 0, card: str = "") -> str:
    return (
        f"DATA UPDATE USERINFO PIN={_sanitize(pin)}\tName={_sanitize(name)}"
        f"\tPri={int(privilege)}\tPasswd=\tCard={_sanitize(card)}\tGrp=1\tTZ=0000000100000000"
    )


def cmd_delete_user(pin: str) -> str:
    return f"DATA DELETE USERINFO PIN={_sanitize(pin)}"


# Commands the dashboard may queue. Arbitrary strings are never accepted.
SIMPLE_COMMANDS = {
    "reboot": "REBOOT",
    "info": "INFO",
    "check": "CHECK",  # ask device to re-check with server and upload new data
}


def format_commands(pending: list[tuple[str, str]]) -> str:
    """[(id, command)] -> body for getrequest. Empty queue -> 'OK'."""
    if not pending:
        return "OK"
    return "\n".join(f"C:{cid}:{cmd}" for cid, cmd in pending) + "\n"
