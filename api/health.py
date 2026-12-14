from api._base import JsonEndpoint
from lib.handlers import handle_health


class handler(JsonEndpoint):
    def do_GET(self):
        status, payload = handle_health()
        self._send_json(status, payload)
