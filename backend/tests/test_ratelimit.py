"""Rate limiting: proxy-safe client IP, per-IP + per-user chat limits, pruning."""

import logging

from starlette.requests import Request

from app.deps import RateLimiter, _client_ip
from tests.conftest import HEADERS_A, HEADERS_B

SOCKET_IP = "10.0.0.1"


def _request(xff: str | None) -> Request:
    headers = [(b"x-forwarded-for", xff.encode())] if xff is not None else []
    return Request({"type": "http", "headers": headers, "client": (SOCKET_IP, 1234)})


def _user(n: int) -> dict:
    return {"X-User-Id": f"{n:08d}-0000-4000-8000-000000000000"}


def _chat(client, headers, xff=None):
    h = dict(headers)
    if xff is not None:
        h["X-Forwarded-For"] = xff
    return client.post("/api/chat", json={"message": "hi"}, headers=h)


# --- _client_ip -----------------------------------------------------------

def test_hops_zero_ignores_forwarded_for():
    assert _client_ip(_request("1.1.1.1, 2.2.2.2"), 0) == SOCKET_IP
    assert _client_ip(_request(None), 0) == SOCKET_IP


def test_hops_pick_nth_entry_from_the_right():
    req = _request("6.6.6.6, 1.1.1.1, 2.2.2.2")
    assert _client_ip(req, 1) == "2.2.2.2"
    assert _client_ip(req, 2) == "1.1.1.1"


def test_fewer_entries_than_hops_or_no_header_falls_back_to_socket_ip():
    assert _client_ip(_request("1.1.1.1"), 2) == SOCKET_IP
    assert _client_ip(_request(None), 1) == SOCKET_IP
    assert _client_ip(_request(" , "), 1) == SOCKET_IP


# --- chat limits ----------------------------------------------------------

def test_spoofed_leftmost_forwarded_for_does_not_bypass_ip_limit(make_client):
    client, *_ = make_client(chat_rate_limit=2, trusted_proxy_hops=1)
    # Attacker rotates the leftmost value and the user id; the proxy-appended
    # last entry is the real client and stays the same.
    codes = [_chat(client, _user(i), xff=f"9.9.9.{i}, 7.7.7.7").status_code
             for i in range(1, 4)]
    assert codes == [200, 200, 429]


def test_hops_zero_means_forwarded_for_is_not_trusted(make_client):
    client, *_ = make_client(chat_rate_limit=2)
    codes = [_chat(client, _user(i), xff=f"9.9.9.{i}").status_code
             for i in range(1, 4)]
    assert codes == [200, 200, 429]


def test_same_user_id_from_different_ips_is_limited(make_client):
    client, *_ = make_client(chat_rate_limit=2, trusted_proxy_hops=1)
    codes = [_chat(client, HEADERS_A, xff=f"x{i}, 7.7.7.{i}").status_code
             for i in range(1, 4)]
    assert codes == [200, 200, 429]


def test_other_user_on_other_ip_is_unaffected(make_client):
    client, *_ = make_client(chat_rate_limit=2, trusted_proxy_hops=1)
    for i in range(1, 4):
        _chat(client, HEADERS_A, xff=f"x{i}, 7.7.7.{i}")
    assert _chat(client, HEADERS_B, xff="x9, 8.8.8.8").status_code == 200


def test_invalid_user_id_gets_400_and_creates_no_user_bucket(make_client):
    client, *_ = make_client()
    resp = _chat(client, {"X-User-Id": "not-a-uuid"})
    assert resp.status_code == 400
    assert not any(k.startswith("chat:user:")
                   for k in client.app.state.rate_limiter._hits)


def test_stream_endpoint_shares_the_user_limit(make_client):
    client, *_ = make_client(chat_rate_limit=1, trusted_proxy_hops=1)
    assert _chat(client, HEADERS_A, xff="x1, 7.7.7.1").status_code == 200
    resp = client.post("/api/chat/stream", json={"message": "hi"},
                       headers={**HEADERS_A, "X-Forwarded-For": "x2, 7.7.7.2"})
    assert resp.status_code == 429


# --- limiter internals ----------------------------------------------------

def test_limiter_prunes_expired_buckets():
    now = {"t": 1000.0}
    limiter = RateLimiter(clock=lambda: now["t"])
    assert limiter.check("a", limit=1, window_seconds=10)
    assert not limiter.check("a", limit=1, window_seconds=10)
    now["t"] += 500  # far past the window and the sweep interval
    assert limiter.check("b", limit=1, window_seconds=10)
    assert set(limiter._hits) == {"b"}


# --- one-time X-Forwarded-For log ----------------------------------------

def test_forwarded_for_logged_once_at_info(make_client, caplog):
    client, *_ = make_client(trusted_proxy_hops=1)
    with caplog.at_level(logging.INFO, logger="medibot"):
        _chat(client, HEADERS_A, xff="1.1.1.1, 2.2.2.2")
        _chat(client, HEADERS_A, xff="3.3.3.3, 4.4.4.4")
    lines = [r.getMessage() for r in caplog.records if "X-Forwarded-For" in r.getMessage()]
    assert len(lines) == 1
    assert "1.1.1.1, 2.2.2.2" in lines[0]
    assert "trusted_proxy_hops=1" in lines[0]
