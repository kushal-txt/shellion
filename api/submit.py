from api._base import JsonEndpoint
from lib.handlers import handle_submit


class handler(JsonEndpoint):
    def do_POST(self):
        body = self._read_json()
        if body is None:
            return self._send_json(400, {"error": "Invalid JSON body"})
        status, payload = handle_submit(body, client_ip=self._client_ip())
        self._send_json(status, payload)
