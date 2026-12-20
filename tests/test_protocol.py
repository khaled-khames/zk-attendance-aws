from datetime import datetime

from adms import protocol as p


def test_handshake_never_asks_for_biometrics():
    text = p.handshake_response("ABC1234")
    assert text.startswith("GET OPTION FROM: ABC1234\n")
    flag = next(l for l in text.splitlines() if l.startswith("TransFlag="))
    for forbidden in ("EnrollFP", "FPImag", "FACE", "UserPic", "BioPhoto", "FVEIN"):
        assert forbidden not in flag
    assert "AttLog" in flag


def test_parse_attlog_good_and_bad_lines():
    body = (
        "101\t2026-12-20 07:58:12\t0\t1\t0\t0\t0\n"
        "102\t2026-12-20 08:20:01\t0\t15\n"
        "garbage line\n"
        "103\tnot-a-date\t0\t1\n"
        "\n"
    )
    punches, rejected = p.parse_attlog(body)
    assert [x.pin for x in punches] == ["101", "102"]
    assert punches[0].timestamp == datetime(2026, 12, 20, 7, 58, 12)
    assert punches[1].verify_name == "face"
    assert rejected == 2


def test_operlog_drops_templates_and_keeps_users():
    body = (
        "USER PIN=101\tName=Ahmed\tPri=0\tPasswd=\tCard=12345\tGrp=1\n"
        "FP PIN=101\tFID=6\tSize=1184\tValid=1\tTMP=SECRETTEMPLATEDATA\n"
        "BIODATA Pin=101\tNo=0\tIndex=0\tTmp=SECRET\n"
        "OPLOG 4\t0\t2026-12-20 08:00:00\t0\t0\t0\t0\n"
    )
    r = p.parse_operlog(body)
    assert [u.pin for u in r.users] == ["101"]
    assert r.dropped_biometric == 2
    assert r.other == 1
    assert "SECRET" not in repr(r)


def test_devicecmd_parse():
    res = p.parse_devicecmd("ID=17&Return=0&CMD=DATA\nID=18&Return=-1002&CMD=DATA\n")
    assert [(r.command_id, r.return_code) for r in res] == [("17", 0), ("18", -1002)]


def test_commands_cannot_inject_fields_or_lines():
    cmd = p.cmd_update_user("5", "Eve\tPri=14\nC:1:REBOOT")
    assert "\n" not in cmd
    assert cmd.count("\t") == p.cmd_update_user("5", "x").count("\t")
    assert "Pri=0" in cmd


def test_sn_validation():
    assert p.valid_sn("CKJF203760123")
    assert not p.valid_sn("../../etc")
    assert not p.valid_sn("")
    assert not p.valid_sn("a" * 40)


def test_decode_arabic_cp1256():
    raw = "USER PIN=1\tName=خالد".encode("cp1256")
    assert "خالد" in p.decode_body(raw)
