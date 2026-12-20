# ADMS (PUSH SDK) — what this server implements

All traffic is HTTP initiated by the device. The device identifies itself only by `SN` (serial number) in the query
string; there is no other authentication in the protocol. That is why serials must be registered to a tenant
before any data is accepted.

## 1. Handshake

```
GET /iclock/cdata?SN=CKJF203760123&options=all&pushver=2.4.1
```

Response (`text/plain`):

```
GET OPTION FROM: CKJF203760123
ATTLOGStamp=None          # last stamp we stored; None = send everything
OPERLOGStamp=9999
ATTPHOTOStamp=None
ErrorDelay=60             # seconds to wait after an error
Delay=30                  # seconds between polls of /iclock/getrequest
TransTimes=00:00;14:05
TransInterval=1
TransFlag=TransData AttLog	OpLog   # what the device may upload: NO templates, NO photos
TimeZone=3
Realtime=1                # push each punch immediately
Encrypt=None
```

Unregistered devices get the same reply with `Delay=300` so they poll slowly while waiting to be claimed.

## 2. Punches

```
POST /iclock/cdata?SN=...&table=ATTLOG&Stamp=...
101	2026-12-20 07:58:12	0	1	0	0	0
```

Fields: PIN, local time, state (0 in, 1 out, 2/3 break, 4/5 overtime), verify (1 finger, 15 face, 4 card, 0 password),
work code, reserved. Reply `OK: <n>`. Any other reply makes the device keep the records and retry.

## 3. Users and operation log

```
POST /iclock/cdata?SN=...&table=OPERLOG
USER PIN=101	Name=Ahmed Saleh	Pri=0	Passwd=	Card=	Grp=1	TZ=0000000100000000
FP PIN=101	FID=6	Size=1184	Valid=1	TMP=...      <- dropped unread
```

## 4. Commands

The device polls `GET /iclock/getrequest?SN=...`. Reply `OK` when there is nothing to do, otherwise one command per line:

```
C:1734681234567:DATA UPDATE USERINFO PIN=50	Name=New Hire	Pri=0	Passwd=	Card=	Grp=1	TZ=0000000100000000
C:1734681234568:DATA DELETE USERINFO PIN=12
C:1734681234569:REBOOT
```

The device reports results with `POST /iclock/devicecmd?SN=...`:

```
ID=1734681234567&Return=0&CMD=DATA
```

`Return=0` is success; negative values are errors (e.g. `-1002`). A command that was sent but never answered is
re-sent after 5 minutes. A device can only complete its own commands.

Command text is built only from fixed templates; tabs and newlines are stripped from every value, so an employee
name cannot inject extra fields or extra commands.

## 5. Time

Responses carry an HTTP `Date` header, and the handshake sets `TimeZone`. `GET /iclock/rtdata?type=time` returns
the server time for firmware that asks for it explicitly.

## Not implemented (by design)

Template upload/download (`ENROLL_FP`, `BIODATA`), attendance photos, door control.
