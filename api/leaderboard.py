from api._base import JsonEndpoint
from lib.leaderboard import handle_get_leaderboard, handle_post_leaderboard


class handler(JsonEndpoint):
    def do_GET(self):
        status, payload = handle_get_leaderboard()
        self._send_json(status, payload)

    def do_POST(self):
        body = self._read_json()
        if body is None:
            return self._send_json(400, {"error": "Invalid JSON body"})
        status, payload = handle_post_leaderboard(body, client_ip=self._client_ip())
        self._send_json(status, payload)
