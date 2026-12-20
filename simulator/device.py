"""A ZKTeco terminal that speaks ADMS, the way real firmware does.

It sends the same requests a real MB160 / SpeedFace would: handshake, ATTLOG
and OPERLOG uploads, command polling and command results. The transport is
pluggable so tests can call the Lambda handler directly with no network.
"""

from __future__ import annotations

import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Callable, Protocol

from .behavior import SimPunch
from .company import Employee

PUSH_VERSION = "2.4.1"


class Transport(Protocol):
    def __call__(self, method: str, path: str, query: dict, body: bytes) -> tuple[int, str]: ...


def http_transport(base_url: str, timeout: float = 15.0) -> Transport:
    base = base_url.rstrip("/")

    def send(method: str, path: str, query: dict, body: bytes) -> tuple[int, str]:
        url = f"{base}{path}?{urllib.parse.urlencode(query)}"
        req = urllib.request.Request(url, data=body if method == "POST" else None, method=method)
        # Real devices identify themselves like this; useful in CloudFront logs.
        req.add_header("User-Agent", "iClock Proxy/1.09")
        if method == "POST":
            req.add_header("Content-Type", "text/plain")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")

    return send


@dataclass
class SimDevice:
    sn: str
    model: str
    send: Transport
    users: dict[str, str] = field(default_factory=dict)  # pin -> name held "on the device"
    options: dict[str, str] = field(default_factory=dict)
    log: Callable[[str], None] = print

    def _q(self, **extra) -> dict:
        return {"SN": self.sn, **extra}

    def handshake(self) -> int:
        status, body = self.send("GET", "/iclock/cdata", self._q(options="all", pushver=PUSH_VERSION, language="69"), b"")
        for line in body.splitlines()[1:]:
            if "=" in line:
                k, v = line.split("=", 1)
                self.options[k.strip()] = v.strip()
        return status

    def upload_punches(self, punches: list[SimPunch]) -> tuple[int, str]:
        if not punches:
            return 200, "OK: 0"
        body = "\n".join(p.attlog_line() for p in punches) + "\n"
        stamp = str(int(max(p.at for p in punches).timestamp()))
        return self.send("POST", "/iclock/cdata", self._q(table="ATTLOG", Stamp=stamp), body.encode("utf-8"))

    def upload_users(self, employees: list[Employee]) -> tuple[int, str]:
        lines = []
        for e in employees:
            self.users[e.pin] = e.name
            lines.append(f"USER PIN={e.pin}\tName={e.name}\tPri=0\tPasswd=\tCard=\tGrp=1\tTZ=0000000100000000\tVerify=0")
        return self.send("POST", "/iclock/cdata", self._q(table="OPERLOG", Stamp="9999"), ("\n".join(lines) + "\n").encode())

    def poll_commands(self) -> list[tuple[str, int, str]]:
        """Fetch queued commands, 'execute' them, report results. Returns what ran."""
        status, body = self.send("GET", "/iclock/getrequest", self._q(INFO=f"Ver 8.0.4,{len(self.users)},0,0"), b"")
        if status != 200 or body.strip() == "OK":
            return []
        ran, replies = [], []
        for line in body.splitlines():
            if not line.startswith("C:"):
                continue
            _, cid, cmd = line.split(":", 2)
            code = self._execute(cmd)
            verb = cmd.split(" ", 1)[0]
            ran.append((cid, code, cmd))
            replies.append(f"ID={cid}&Return={code}&CMD={verb}")
        if replies:
            self.send("POST", "/iclock/devicecmd", self._q(), ("\n".join(replies) + "\n").encode())
        return ran

    def _execute(self, cmd: str) -> int:
        if cmd.startswith("DATA UPDATE USERINFO "):
            fields = dict(f.split("=", 1) for f in cmd[len("DATA UPDATE USERINFO "):].split("\t") if "=" in f)
            if not fields.get("PIN"):
                return -1
            self.users[fields["PIN"]] = fields.get("Name", "")
            return 0
        if cmd.startswith("DATA DELETE USERINFO "):
            pin = cmd.split("PIN=", 1)[-1].strip()
            return 0 if self.users.pop(pin, None) is not None else -1002
        if cmd in ("REBOOT", "INFO", "CHECK"):
            return 0
        return -1  # unsupported, like real firmware
