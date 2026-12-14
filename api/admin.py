from api._base import JsonEndpoint
from lib.admin import handle_admin_get, handle_admin_post


class handler(JsonEndpoint):
    def _is_https(self) -> bool:
        return self.headers.get("X-Forwarded-Proto", "").lower() == "https"

    def do_GET(self):
        status, html_text, hdrs = handle_admin_get(self.headers.get("Cookie", ""))
        body = html_text.encode("utf-8")
        self.send_response(status)
        for k, v in hdrs.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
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
