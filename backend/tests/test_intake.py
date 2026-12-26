import hmac
import time

import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from backend.intake import Source, verify
from backend.main import create_app

KEY = b"a" * 32
BODY = b'{"event_type":"payment.confirmed","data":{"amount":49}}'
URL = "/v1/events/src_test"


def signed(body=BODY, event_id="order_7", offset=0):
    stamp = str(int(time.time()) + offset)
    signature = hmac.digest(KEY, f"{stamp}.{event_id}.".encode() + body, "sha256").hex()
    return {
        "Content-Type": "application/json",
        "X-PB-Event-ID": event_id,
        "X-PB-Timestamp": stamp,
        "X-PB-Signature": signature,
    }


@pytest.fixture
def client():
    app = create_app(use_mongo=False)
    with TestClient(app) as c:
        app.state.sources = {
            "src_test": Source(
                "org", "proj", "src_test", KEY, Fernet(Fernet.generate_key())
            )
        }
        yield c


@pytest.mark.parametrize(
    "header", ["X-PB-Event-ID", "X-PB-Timestamp", "X-PB-Signature"]
)
def test_required_headers(client, header):
    headers = signed()
    del headers[header]
    r = client.post(URL, content=BODY, headers=headers)
    assert r.status_code == 401
    assert r.json()["error"]["request_id"] == r.headers["X-Request-ID"]


@pytest.mark.parametrize(
    "body,make_headers,status",
    [
        (BODY + b" ", lambda: signed(), 401),
        (BODY, lambda: signed(offset=-301), 401),
        (BODY, lambda: signed(offset=360), 401),
        (BODY, lambda: signed(event_id="bad.id"), 401),
        (BODY, lambda: {**signed(), "X-PB-Signature": "0" * 64}, 401),
        (b"{", lambda: signed(b"{"), 400),
        (b"[]", lambda: signed(b"[]"), 400),
        (b"{}", lambda: signed(b"{}"), 400),
        (b'{"event_type":1.2}', lambda: signed(b'{"event_type":1.2}'), 400),
        (BODY, lambda: {**signed(), "Content-Type": "text/plain"}, 415),
        pytest.param(b"x" * 262145, lambda: signed(), 413, id="oversized"),
    ],
)
def test_reject_before_storage(client, body, make_headers, status):
    # Sign at request time so a slow suite cannot move future timestamps into the valid window.
    headers = make_headers()
    assert client.post(URL, content=body, headers=headers).status_code == status


def test_valid_but_no_database_must_not_ack(client):
    assert verify(signed(), BODY, KEY) == "order_7"
    assert client.post(URL, content=BODY, headers=signed()).status_code == 503
    assert (
        client.post("/v1/events/other", content=BODY, headers=signed()).status_code
        == 401
    )


def test_chunked_body_limit_and_ambiguous_headers(client):
    response = client.post(URL, headers=signed(), content=iter([b"x" * 262144, b"x"]))
    assert response.status_code == 413
    headers = list(signed().items()) + [("X-PB-Event-ID", "other")]
    assert client.post(URL, headers=headers, content=BODY).status_code == 401


def test_duplicate_json_key_and_conflicting_signatures(client):
    raw = b'{"event_type":"a","event_type":"b"}'
    assert client.post(URL, headers=signed(raw), content=raw).status_code == 400
    assert (
        client.post(
            URL, headers={**signed(), "X-PB-Event-ID": "other"}, content=BODY
        ).status_code
        == 401
    )


@pytest.mark.parametrize("extra,status", [
    (("Content-Type", "text/plain"), 415),
    (("Content-Encoding", "gzip"), 415),
    (("Content-Length", "1"), 400),
    (("X-PB-Signature", "0" * 64), 401),
])
def test_reject_ambiguous_request(client, extra, status):
    headers = [*signed().items(), extra]
    assert client.post(URL, headers=headers, content=BODY).status_code == status


def test_sample_sender_contract(monkeypatch):
    from backend.sender import signed_body

    monkeypatch.setattr(time, "time", lambda: 1800000000)
    body = BODY
    headers = signed_body("payment_42", KEY.decode(), body)
    for delta in (-300, 300):
        monkeypatch.setattr(time, "time", lambda: 1800000000 + delta)
        assert verify(headers, body, KEY) == "payment_42"


def test_unconfigured_api_has_no_sample_signer(client):
    assert client.post("/local/sample/order_7").status_code == 404


def test_offline_sender_uses_input_file(monkeypatch, capsys, tmp_path):
    from backend import sender

    path = tmp_path / "input.json"
    path.write_bytes(BODY)
    monkeypatch.setattr("sys.argv", ["sender", "--check", "--event-id", "check_7", "--file", str(path)])
    monkeypatch.setenv("PB_SOURCE_ID", "test_source")
    monkeypatch.setenv("PB_SIGNING_SECRET", KEY.decode())
    monkeypatch.setattr(sender, "load_dotenv", lambda *a, **kw: None)
    monkeypatch.setattr(sender.httpx, "post", lambda *a, **kw: pytest.fail("sent"))
    sender.main()
    assert "Signature verified for check_7" in capsys.readouterr().out
