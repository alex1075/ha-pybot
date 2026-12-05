#!/usr/bin/env python3
"""A tiny HTTP front for Hugging Face's PyBot, so Home Assistant can keep it warm.

PyBot takes several seconds to import, so it runs here once and answers over HTTP.

    POST /turn   {"text": "...", "conversation_id": "abc"}
             ->  {"reply": "...", "module": "answers", "priority": 0, "fallback": false, "ms": 640}
    POST /reset  {"conversation_id": "abc"}
    GET  /health ->  {"ok": true, "modules": 110, "commit": "..."}

Standard library only, like PyBot itself.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOG = logging.getLogger("pybot_server")

# A reply from a module at or below this PRIORITY is PyBot's "I don't know" floor
# (the catch-all greeting module sits at -1000). The HA side may then try a web lookup.
FALLBACK_PRIORITY = -990
MAX_TEXT = 1000
MAX_BODY = 16 * 1024


class Conversations:
    """Per-conversation PyBot memory, expiring after a period of silence."""

    def __init__(self, ttl: float = 900.0, cap: int = 200) -> None:
        self.ttl, self.cap = ttl, cap
        self._items: dict[str, tuple[float, dict]] = {}

    def get(self, conversation_id: str) -> dict:
        now = time.monotonic()
        self._items = {k: v for k, v in self._items.items() if now - v[0] < self.ttl}
        if conversation_id not in self._items and len(self._items) >= self.cap:
            oldest = min(self._items, key=lambda k: self._items[k][0])
            del self._items[oldest]
        _, memory = self._items.get(conversation_id, (now, {}))
        self._items[conversation_id] = (now, memory)
        return memory

    def reset(self, conversation_id: str) -> None:
        self._items.pop(conversation_id, None)


class Bot:
    """PyBot's runtime behind a lock: its modules are not written to be re-entrant."""

    def __init__(self, pybot_dir: str, ttl: float = 900.0) -> None:
        if pybot_dir not in sys.path:
            sys.path.insert(0, pybot_dir)
        start = time.perf_counter()
        from bot import runtime  # noqa: PLC0415 - imported once, at start-up

        self.runtime = runtime
        self.priorities = {name: prio for name, prio, _ in runtime._MODULES}  # noqa: SLF001
        self.lock = threading.Lock()
        self.conversations = Conversations(ttl=ttl)
        LOG.info("PyBot loaded %d modules in %.1fs", len(self.priorities), time.perf_counter() - start)

    def turn(self, text: str, conversation_id: str) -> dict:
        start = time.perf_counter()
        with self.lock:
            memory = self.conversations.get(conversation_id)
            try:
                result = self.runtime.turn(text, memory)
                reply = " ".join(str(result["reply"]).split())
                module = result.get("module")
            except Exception:  # noqa: BLE001 - a turn never fails, as in PyBot's own CLI
                LOG.exception("PyBot turn failed")
                reply, module = "", None
        priority = self.priorities.get(module) if module else None
        fallback = module is None or not reply or (priority is not None and priority <= FALLBACK_PRIORITY)
        return {
            "reply": reply or "Sorry, I didn't catch that.",
            "module": module,
            "priority": priority,
            "fallback": fallback,
            "ms": round((time.perf_counter() - start) * 1000),
        }

    def reset(self, conversation_id: str) -> None:
        with self.lock:
            self.conversations.reset(conversation_id)


def make_handler(bot: Bot, token: str | None, commit: str):
    class Handler(BaseHTTPRequestHandler):
        server_version = "pybot-server/1"

        def log_message(self, fmt, *args):  # route http.server's chatter to logging
            LOG.debug("%s " + fmt, self.address_string(), *args)

        def _send(self, code: int, payload: dict) -> None:
            body = json.dumps(payload).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _authorised(self) -> bool:
            if not token:
                return True
            if self.headers.get("Authorization") == f"Bearer {token}":
                return True
            self._send(401, {"error": "unauthorised"})
            return False

        def _json(self) -> dict | None:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = -1
            if not 0 < length <= MAX_BODY:
                self._send(400, {"error": "body missing or too large"})
                return None
            try:
                data = json.loads(self.rfile.read(length))
            except (ValueError, UnicodeDecodeError):
                self._send(400, {"error": "invalid JSON"})
                return None
            if not isinstance(data, dict):
                self._send(400, {"error": "expected a JSON object"})
                return None
            return data

        def do_GET(self):  # noqa: N802
            if self.path == "/health":
                self._send(200, {"ok": True, "modules": len(bot.priorities), "commit": commit})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):  # noqa: N802
            if self.path not in ("/turn", "/reset"):
                self._send(404, {"error": "not found"})
                return
            if not self._authorised():
                return
            data = self._json()
            if data is None:
                return
            conversation_id = str(data.get("conversation_id") or "default")[:128]
            if self.path == "/reset":
                bot.reset(conversation_id)
                self._send(200, {"ok": True})
                return
            text = data.get("text")
            if not isinstance(text, str) or not text.strip():
                self._send(400, {"error": "text is required"})
                return
            self._send(200, bot.turn(text.strip()[:MAX_TEXT], conversation_id))

    return Handler


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--host", default=os.environ.get("PYBOT_HOST", "0.0.0.0"))  # noqa: S104
    parser.add_argument("--port", type=int, default=int(os.environ.get("PYBOT_PORT", "8765")))
    parser.add_argument("--pybot-dir", default=os.environ.get("PYBOT_DIR", "/opt/pybot"))
    parser.add_argument("--token", default=os.environ.get("PYBOT_TOKEN") or None)
    parser.add_argument("--ttl", type=float, default=float(os.environ.get("PYBOT_TTL", "900")))
    parser.add_argument("--log-level", default=os.environ.get("PYBOT_LOG_LEVEL", "info"))
    parser.add_argument("--options", default=os.environ.get("PYBOT_OPTIONS", "/data/options.json"),
                        help="HA App options file; its token/log_level override the flags")
    args = parser.parse_args(argv)
    try:
        with open(args.options, encoding="utf-8") as handle:
            options = json.load(handle)
        args.token = options.get("token") or args.token
        args.log_level = options.get("log_level") or args.log_level
    except (OSError, ValueError):
        pass  # not running as an HA App
    logging.basicConfig(level=args.log_level.upper(), format="%(asctime)s %(levelname)s %(message)s")
    commit = os.environ.get("PYBOT_COMMIT", "unknown")
    bot = Bot(args.pybot_dir, ttl=args.ttl)
    server = ThreadingHTTPServer((args.host, args.port), make_handler(bot, args.token, commit))
    LOG.info("Listening on %s:%d (auth %s)", args.host, args.port, "on" if args.token else "off")
    server.serve_forever()


if __name__ == "__main__":
    main()
