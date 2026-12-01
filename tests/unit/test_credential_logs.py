import logging
from unittest.mock import AsyncMock, MagicMock

import pytest
from yarl import URL

from steam import Client
from steam.gateway import SteamWebSocket
from steam.protobufs import auth


def test_auth_response_and_malformed_packet_are_redacted(caplog: pytest.LogCaptureFixture) -> None:
    message = auth.PollAuthSessionStatusResponse(refresh_token="PRIVATE_REFRESH", access_token="PRIVATE_ACCESS")
    ws = MagicMock(spec=SteamWebSocket)
    ws._state = MagicMock(parsers={})
    ws.listeners = []

    with caplog.at_level(logging.DEBUG, logger="steam.gateway"):
        SteamWebSocket.receive(ws, bytes(message))
        SteamWebSocket.receive(ws, bytes(message) + b"\xff" * 11)

    assert "PRIVATE_REFRESH" not in caplog.text
    assert "PRIVATE_ACCESS" not in caplog.text
    assert "Failed to deserialize" in caplog.text


@pytest.mark.asyncio
async def test_http_url_body_and_payload_are_redacted(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    http = Client().http
    response = MagicMock(
        status=200,
        headers={"Content-Type": "application/json"},
        url=URL("https://api.steampowered.com/?access_token=PRIVATE_URL"),
    )
    response.text = AsyncMock(return_value='{"refresh_token":"PRIVATE_BODY"}')
    session = MagicMock()
    session.request.return_value.__aenter__.return_value = response
    monkeypatch.setattr(http, "_session", session)

    with caplog.at_level(logging.DEBUG, logger="steam.http"):
        await http.request("POST", response.url, api_needs_auth=False, data={"password": "PRIVATE_PAYLOAD"})

    assert "PRIVATE_" not in caplog.text
