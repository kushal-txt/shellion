from api._base import JsonEndpoint
from lib.handlers import handle_get_puzzle


class handler(JsonEndpoint):
    def do_GET(self):
        ip = self._client_ip()
        ua = self.headers.get("User-Agent", "")
        status, payload = handle_get_puzzle("practice", client_ip=ip, user_agent=ua)
        self._send_json(status, payload)
