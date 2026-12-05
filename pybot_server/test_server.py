"""The PyBot server against the real PyBot checkout (set PYBOT_DIR to run)."""
import json
import os
import sys
import threading
import urllib.error
import urllib.request

import pytest

PYBOT_DIR = os.environ.get("PYBOT_DIR")
pytestmark = pytest.mark.skipif(not PYBOT_DIR, reason="needs a PyBot checkout in PYBOT_DIR")

sys.path.insert(0, os.path.dirname(__file__))


@pytest.fixture(scope="module")
def server():
    import server as srv
    from http.server import ThreadingHTTPServer

    bot = srv.Bot(PYBOT_DIR)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), srv.make_handler(bot, "s3cret", "test"))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()


def call(url, path, payload=None, token="s3cret"):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(url + path, data=data, method="POST" if data else "GET")
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.loads(resp.read())


def test_health(server):
    assert call(server, "/health")["modules"] > 50


def test_known_answer(server):
    r = call(server, "/turn", {"text": "what's the capital of Australia", "conversation_id": "a"})
    assert "Canberra" in r["reply"] and r["fallback"] is False


def test_fallback_flag(server):
    r = call(server, "/turn", {"text": "what is a quasar", "conversation_id": "b"})
    assert r["fallback"] is True


def test_auth_and_validation(server):
    with pytest.raises(urllib.error.HTTPError) as err:
        call(server, "/turn", {"text": "hi"}, token="wrong")
    assert err.value.code == 401
    with pytest.raises(urllib.error.HTTPError) as err:
        call(server, "/turn", {"text": ""})
    assert err.value.code == 400
    assert call(server, "/reset", {"conversation_id": "a"}) == {"ok": True}
