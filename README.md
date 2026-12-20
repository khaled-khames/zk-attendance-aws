# zk-attendance-aws

**Free, serverless cloud integration for ZKTeco attendance devices — no BioTime, no office PC, no static IP.**

The device pushes every punch to AWS over ZKTeco's own ADMS (PUSH SDK) protocol, in real time, and picks up commands
(add employee, remove employee, reboot) from the server. Fingerprint and face templates never leave the device.

> Status: step 3 of 4 — device protocol, AWS ingestion, 24/7 simulator and the company dashboard are live.
> **Live demo:** https://d2ya8e16yapwsp.cloudfront.net (press *Open the demo*, no sign-up needed).

[العربية ↓](#بالعربية)

---

## Why

In Saudi Arabia most companies that want their ZKTeco attendance data in an HR system pay twice: a BioTime licence
(or BioTime Cloud subscription) plus the HR platform, because the popular HR platforms read attendance *through*
BioTime. Most ZKTeco terminals sold today can talk to a cloud server directly. This project is that server.

## Architecture

```mermaid
flowchart LR
  D1[ZKTeco device<br/>old firmware, HTTP] -->|ADMS over HTTP| CF
  D2[ZKTeco device<br/>new firmware, HTTPS] -->|ADMS over HTTPS| CF
  SIM[Simulator Lambda<br/>every 5 min] -->|ADMS over HTTP| CF
  CF[CloudFront<br/>no cache, adds secret header] -->|HTTPS| URL[Lambda Function URL]
  URL --> L[Ingest Lambda<br/>Python 3.13, arm64]
  L --> DB[(DynamoDB<br/>single table, per-tenant keys)]
```

| Decision | Why |
|---|---|
| CloudFront in front | Older terminals only speak plain HTTP; CloudFront accepts HTTP at the edge and always uses HTTPS to AWS. |
| Lambda Function URL, not API Gateway | Devices poll for commands every 30 s, so request count — not compute — is the cost driver. CloudFront's always-free tier covers 10 M requests/month; a Function URL adds no per-request charge. |
| Secret origin header | Devices can't sign requests, so the URL must be public. CloudFront injects a secret header and the Lambda rejects anything without it. |
| Single-table DynamoDB, on-demand | Zero cost when idle. A device is found by serial number; every other key starts with the tenant. |
| Idempotent punch keys | Devices re-send a batch when they miss the reply. `(day, time, pin, device)` + conditional put = no duplicates. |
| Unknown devices → `PENDING` | A new device appears in the dashboard to be claimed, and gets `403` on upload so it **keeps** its logs and re-sends them after it is claimed. |
| Simulator talks HTTP to CloudFront | It exercises the exact path a real old device uses, and has no AWS data permissions at all. |

## The dashboard

Each company signs up and gets its own isolated tenant. The tenant ID lives in a Cognito attribute the user cannot
write; the API reads it only from the verified token, never from the request.

| Page | What it does |
|---|---|
| Today | Live punches, who is present / late / not in yet, device status (refreshes every 30 s) |
| Attendance | Per-day table: check-in/out, late, early leave, overtime, worked hours, status; CSV export |
| Employees | Shift, days off and grace period per employee; push or remove an employee on a device |
| Devices | Connect a device by serial number, reboot / sync remotely, command history |

```mermaid
flowchart LR
  B[Browser<br/>static SPA on S3 + CloudFront] -->|sign in| C[Cognito user pool]
  B -->|JWT| A[API Gateway HTTP API<br/>JWT authorizer]
  A --> F[API Lambda] --> DB[(DynamoDB)]
  C -->|post-confirmation| P[Lambda: create tenant]
  E[EventBridge 00:30 Riyadh] --> N[Nightly attendance Lambda] --> DB
```

Attendance rules: a shift's window runs from 4 h before start to 6 h after end (overnight shifts end the next day);
lateness counts only beyond the grace period; a check-out needs at least 30 minutes after check-in, so a double tap
is not mistaken for leaving.

## Privacy by design (Saudi PDPL)

Biometric data is sensitive personal data, so this system never handles it:

1. **The device is told not to send it.** The handshake's `TransFlag` lists only `AttLog` and `OpLog`.
2. **It is dropped on arrival anyway.** Biometric tables (`BIODATA`, `ATTPHOTO`, …) and template lines in `OPERLOG`
   (`FP`, `FACE`, …) are discarded unread; only a counter is logged.
3. **Card numbers are not stored**, only whether a card is set.
4. **Request bodies are never logged.**

What is stored: employee number, name, punch time, punch state, verification method (finger/face/card).

The trade-off: templates don't sync between devices, so an employee enrols on each device they use.

## Supported devices

Linux-based ZKTeco terminals with the **ADMS / Cloud Server Setting** menu, e.g. iClock, MB (MB160, MB360-ADMS),
uFace (602, 800), SpeedFace (V4L, V5L), ProFace X, and eSSL devices built on the same platform. Check the device:
`COMM → Cloud Server Setting`. If that menu is missing, the device only supports the older TCP/4370 SDK.

> The protocol implementation is built from ZKTeco's PUSH SDK documentation and verified against the simulator.
> It has not yet been tested against physical hardware.

## Repository layout

```
src/adms/        protocol.py (pure parsing), store.py (DynamoDB), handler.py (Lambda)
simulator/       fictional company, realistic behaviour, ADMS device, runner (CLI + Lambda)
infra/           Terraform: DynamoDB, Lambda, Function URL, CloudFront, schedule
infra/bootstrap/ one-time: state bucket + GitHub OIDC deploy role
tests/           unit + end-to-end (simulator → handler → DynamoDB, via moto)
docs/            protocol notes
```

## The simulated company

*Al Waha Bakeries* (fictional): 3 sites, 3 device models, 22 employees on morning, evening, overnight and office shifts.
Each person has their own punctuality; the data includes late arrivals, absences, forgotten check-outs, double taps,
overtime and overnight shifts that end the next day. Generation is deterministic per (employee, day), so a stateless
Lambda can send "the last 6 minutes" every 5 minutes and the server's idempotent keys absorb the overlap.

## Run it

```bash
pip install -r requirements-dev.txt
python -m pytest -q
```

Deploy (from AWS CloudShell):

```bash
bash scripts/deploy.sh bootstrap   # once: Terraform state bucket + GitHub OIDC role
bash scripts/deploy.sh             # build everything
bash scripts/deploy.sh backfill 14 # optional: 14 days of history for the demo
```

After that, pushes to `main` deploy through GitHub Actions (set repo variable `AWS_DEPLOY_ROLE_ARN`).

Point a real device at it: `COMM → Cloud Server Setting`, server address = the `device_server_address` output,
port 80, HTTPS off (or 443 / on for newer firmware). Register its serial number to a tenant before it uploads.

## Cost

Within the AWS always-free allowances for a demo of 3 devices: Lambda (1 M requests), DynamoDB on-demand,
CloudFront (10 M requests, 1 TB). The simulator generates about 60 k requests/month.

---

## بالعربية

**ربط سحابي مجاني لأجهزة البصمة ZKTeco دون الحاجة إلى برنامج BioTime أو جهاز حاسوب في المكتب أو عنوان IP ثابت.**

يرسل الجهاز كل بصمة لحظياً إلى خدمات AWS عبر بروتوكول ADMS الخاص بشركة ZKTeco، ويستقبل من الخادم أوامر مثل إضافة موظف أو حذفه أو إعادة التشغيل.

**حماية البيانات الشخصية:** لا تغادر قوالب البصمة أو الوجه الجهاز إطلاقاً. يُطلب من الجهاز عدم إرسالها، وإن أرسلها
بعض الإصدارات القديمة فإنها تُحذف فور وصولها دون قراءة. ولا يُحفظ سوى رقم الموظف واسمه ووقت البصمة وطريقة التحقق.

**الشركة التجريبية:** «مخابز الواحة» شركة وهمية لها ثلاثة مواقع وثلاثة أجهزة و22 موظفاً بورديات صباحية ومسائية
وليلية ومكتبية، وتتضمن بياناتها حالات تأخير وغياب ونسيان بصمة الخروج وعمل إضافي، ويعمل المحاكي على مدار الساعة.

**المرحلة الحالية:** الثانية من أربع مراحل (البروتوكول، واستقبال البصمات على AWS، والمحاكي). المرحلة التالية لوحة التحكم الخاصة بالشركات.
