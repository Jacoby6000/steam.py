import io
import logging
import unittest
from types import SimpleNamespace

from steam.gateway import SteamWebSocket
from steam.http import HTTPClient
from steam.protobufs import auth


class CredentialLogs(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.logs = io.StringIO()
        self.saved = []
        for name in ("steam.gateway", "steam.http"):
            logger = logging.getLogger(name)
            self.saved.append((logger, logger.handlers[:], logger.level, logger.propagate))
            logger.handlers = [logging.StreamHandler(self.logs)]
            logger.setLevel(logging.DEBUG)
            logger.propagate = False

    def tearDown(self):
        for logger, handlers, level, propagate in self.saved:
            logger.handlers, logger.level, logger.propagate = handlers, level, propagate

    def test_auth_response_and_malformed_packet_are_redacted(self):
        msg = auth.PollAuthSessionStatusResponse(refresh_token="PRIVATE_REFRESH", access_token="PRIVATE_ACCESS")
        ws = SimpleNamespace(_state=SimpleNamespace(parsers={}), listeners=[])
        SteamWebSocket.receive(ws, bytes(msg))
        SteamWebSocket.receive(ws, bytes(msg) + b"\xff" * 11)
        self.assertNotIn("PRIVATE_REFRESH", self.logs.getvalue())
        self.assertNotIn("PRIVATE_ACCESS", self.logs.getvalue())
        self.assertIn("Failed to deserialize", self.logs.getvalue())

    async def test_http_url_body_and_payload_are_redacted(self):
        from yarl import URL

        class Response:
            status = 200
            headers = {"Content-Type": "application/json"}
            url = URL("https://api.steampowered.com/?access_token=PRIVATE_URL")

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                pass

            async def text(self):
                return '{"refresh_token":"PRIVATE_BODY"}'

        http = object.__new__(HTTPClient)
        http.user_agent = "security-test"
        http.proxy = http.proxy_auth = http.ssl = None
        http._session = SimpleNamespace(request=lambda *args, **kwargs: Response())
        await http.request("POST", Response.url, api_needs_auth=False, data={"password": "PRIVATE_PAYLOAD"})
        self.assertNotIn("PRIVATE_", self.logs.getvalue())
