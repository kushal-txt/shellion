"""Unified Vercel serverless entrypoint routing /api/* and /ADMIN in one shared container."""

from __future__ import annotations

import json
import os
import sys
from urllib.parse import parse_qs, urlparse

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

from api._base import JsonEndpoint
from lib.admin import handle_admin_get, handle_admin_post
from lib.handlers import (
    handle_debrief,
    handle_get_puzzle,
    handle_health,
    handle_submit,
)
from lib.leaderboard import handle_get_leaderboard, handle_post_leaderboard


class handler(JsonEndpoint):
    def _is_https(self) -> bool:
        return self.headers.get("X-Forwarded-Proto", "").lower() == "https"

    def _route_path(self) -> str:
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)
        r = (qs.get("__r") or [""])[0]
        if r:
            return r
        return parsed.path

    def do_HEAD(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()

    def do_GET(self):
        path = self._route_path()

        if path in ("/ADMIN", "/api/admin"):
            status, html_text, hdrs = handle_admin_get(self.headers.get("Cookie", ""))
            body = html_text.encode("utf-8")
            self.send_response(status)
            for k, v in hdrs.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if path == "/api/today":
            status, payload = handle_get_puzzle(
                "daily",
                client_ip=self._client_ip(),
                user_agent=self.headers.get("User-Agent", ""),
            )
            return self._send_json(status, payload)

        if path == "/api/practice":
            status, payload = handle_get_puzzle(
                "practice",
                client_ip=self._client_ip(),
                user_agent=self.headers.get("User-Agent", ""),
            )
            return self._send_json(status, payload)

        if path == "/api/leaderboard":
            status, payload = handle_get_leaderboard()
            return self._send_json(status, payload)

        if path == "/api/health":
            status, payload = handle_health()
            return self._send_json(status, payload)

        self._send_json(404, {"error": "Endpoint not found"})

    def do_POST(self):
        path = self._route_path()

        if path in ("/ADMIN", "/api/admin"):
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            raw = self.rfile.read(min(max(length, 0), 65536)) if length > 0 else b""
            status, body, hdrs = handle_admin_post(
                raw,
                self.headers.get("Content-Type", ""),
                self.headers.get("Cookie", ""),
                client_ip=self._client_ip(),
                is_https=self._is_https(),
                csrf_header=self.headers.get("X-Admin-CSRF", ""),
                origin=self.headers.get("Origin", ""),
                referer=self.headers.get("Referer", ""),
                host=self.headers.get("Host", ""),
            )
            self.send_response(status)
            for k, v in hdrs.items():
                self.send_header(k, v)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            if body:
                self.wfile.write(body)
            return

        body = self._read_json()
        if body is None:
            return self._send_json(400, {"error": "Invalid JSON body"})

        if path == "/api/submit":
            status, payload = handle_submit(body, client_ip=self._client_ip())
            return self._send_json(status, payload)

        if path == "/api/debrief":
            status, payload = handle_debrief(body, client_ip=self._client_ip())
            return self._send_json(status, payload)

        if path == "/api/leaderboard":
            status, payload = handle_post_leaderboard(body, client_ip=self._client_ip())
            return self._send_json(status, payload)

        self._send_json(404, {"error": "Endpoint not found"})
