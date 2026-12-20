import base64
import os
import sys
import urllib.parse
from pathlib import Path

import boto3
import pytest
from moto import mock_aws

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

os.environ.setdefault("AWS_DEFAULT_REGION", "eu-north-1")
os.environ.setdefault("AWS_ACCESS_KEY_ID", "testing")
os.environ.setdefault("AWS_SECRET_ACCESS_KEY", "testing")

TABLE = "zk-attendance-test"


def create_table(ddb):
    ddb.create_table(
        TableName=TABLE,
        BillingMode="PAY_PER_REQUEST",
        KeySchema=[{"AttributeName": "PK", "KeyType": "HASH"}, {"AttributeName": "SK", "KeyType": "RANGE"}],
        AttributeDefinitions=[
            {"AttributeName": n, "AttributeType": "S"} for n in ("PK", "SK", "GSI1PK", "GSI1SK")
        ],
        GlobalSecondaryIndexes=[
            {
                "IndexName": "GSI1",
                "KeySchema": [
                    {"AttributeName": "GSI1PK", "KeyType": "HASH"},
                    {"AttributeName": "GSI1SK", "KeyType": "RANGE"},
                ],
                "Projection": {"ProjectionType": "ALL"},
            }
        ],
    )


@pytest.fixture
def store(monkeypatch):
    with mock_aws():
        ddb = boto3.resource("dynamodb")
        create_table(ddb)
        from adms import handler as h
        from adms.store import Store

        s = Store(TABLE, ddb)
        monkeypatch.setattr(h, "_store", s)
        monkeypatch.delenv("ORIGIN_SECRET", raising=False)
        yield s


def make_event(method, path, query, body=b"", headers=None):
    return {
        "rawPath": path,
        "rawQueryString": urllib.parse.urlencode(query),
        "queryStringParameters": {k: str(v) for k, v in query.items()},
        "headers": headers or {},
        "requestContext": {"http": {"method": method}},
        "body": base64.b64encode(body).decode() if body else "",
        "isBase64Encoded": bool(body),
    }


@pytest.fixture
def local_transport(store):
    """Simulator transport that calls the Lambda handler in-process."""
    from adms.handler import handler

    def send(method, path, query, body):
        r = handler(make_event(method, path, query, body))
        return r["statusCode"], r["body"]

    return send
