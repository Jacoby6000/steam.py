import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest
from betterproto import Message

from steam import utils
from steam.manifest import ManifestPathIO
from steam.protobufs.base import CMsgAuthTicket
from steam.protobufs.content_server import GetServersForSteamPipeResponse, ServerInfo


@pytest.mark.parametrize(
    "message, wire",
    [
        (ServerInfo(load=7, host="x", allowed_app_ids=[1, 2]), b"\x20\x07\x42\x01x\x6a\x02\x01\x02"),
        (CMsgAuthTicket(estate=1, steamid=2, ticket=b"abc"), b"\x08\x01\x19\x02\0\0\0\0\0\0\0\x3a\x03abc"),
    ],
)
def test_generated_protobuf_wire_compatibility(message: Message, wire: bytes) -> None:
    assert bytes(message) == wire
    parsed = type(message)().parse(wire)
    assert parsed.to_dict() == message.to_dict()
    assert bytes(parsed) == wire


def test_nested_server_info_preserves_load_field() -> None:
    wire = b"\x0a\x05\x20\x07\x42\x01x"
    response = GetServersForSteamPipeResponse().parse(wire)
    assert response.servers[0].load == 7
    assert response.servers[0].host == "x"
    assert Message.__bytes__(response) == wire


@pytest.mark.asyncio
async def test_public_async_iteration_does_not_depend_on_aiohttp_internals() -> None:
    stream = ManifestPathIO(MagicMock(chunks=[]), b"", _buffer=bytearray(b"a\nlast"))
    assert [line async for line in stream] == [b"a\n", b"last"]
    assert await stream.read1() == b""


@pytest.mark.parametrize(
    "method, args, expected",
    [
        ("iter_chunked", (2,), [b"ab", b"c"]),
        ("iter_any", (), [b"abc"]),
        ("iter_chunks", (), [(b"abc", True)]),
    ],
)
@pytest.mark.asyncio
async def test_chunk_iteration_and_eof(
    method: str, args: tuple[int, ...], expected: list[bytes] | list[tuple[bytes, bool]]
) -> None:
    stream = ManifestPathIO(MagicMock(chunks=[]), b"", _buffer=bytearray(b"abc"))
    iterate = getattr(stream, method)
    assert [chunk async for chunk in iterate(*args)] == expected
    assert [chunk async for chunk in iterate(*args)] == []


@pytest.mark.parametrize("size", [0, -1])
def test_iter_chunked_requires_a_positive_size(size: int) -> None:
    stream = ManifestPathIO(MagicMock(chunks=[]), b"")
    with pytest.raises(ValueError):
        stream.iter_chunked(size)


@pytest.mark.parametrize("method", ["read", "read1"])
@pytest.mark.asyncio
async def test_reads_consume_the_final_buffer(method: str) -> None:
    stream = ManifestPathIO(MagicMock(chunks=[]), b"", _buffer=bytearray(b"abc"))
    read = getattr(stream, method)
    assert await read(2) == b"ab"
    assert await read() == b"c"
    assert await read() == b""


@pytest.mark.parametrize(
    "size, expected, remaining",
    [(-1, b"abc", b""), (0, b"", b"abc"), (2, b"ab", b"c"), (8, b"abc", b"")],
)
def test_read_nowait_consumes_only_returned_bytes(size: int, expected: bytes, remaining: bytes) -> None:
    stream = ManifestPathIO(MagicMock(chunks=[]), b"", _buffer=bytearray(b"abc"))
    assert stream.read_nowait(size) == expected
    assert stream.read_nowait() == remaining
    assert stream.read_nowait() == b""


@pytest.mark.asyncio
async def test_reads_across_chunks(monkeypatch: pytest.MonkeyPatch) -> None:
    path = MagicMock(chunks=[MagicMock(sha=b"a"), MagicMock(sha=b"b")])
    fetch = path._manifest.server.get = AsyncMock(side_effect=[b"a\nb", b"cd"])
    monkeypatch.setattr(utils, "symmetric_decrypt", lambda data, key: data)
    stream = ManifestPathIO(path, b"")

    assert await stream.read(0) == b""
    assert await stream.read1(0) == b""
    fetch.assert_not_awaited()
    assert await stream.read(2) == b"a\n"
    assert await stream.read1(2) == b"bc"
    assert await stream.readuntil() == b"d"
    assert await stream.read1() == b""
    assert fetch.await_count == 2


@pytest.mark.asyncio
async def test_read_all_fetches_remaining_chunks_concurrently(monkeypatch: pytest.MonkeyPatch) -> None:
    path = MagicMock(chunks=[MagicMock(sha=b"a"), MagicMock(sha=b"b")])
    started = []
    ready = asyncio.Event()

    async def fetch(url: str) -> bytes:
        started.append(url)
        if len(started) == 2:
            ready.set()
        await asyncio.wait_for(ready.wait(), 1)
        return b"a" if url.endswith("/61") else b"b"

    path._manifest.server.get = AsyncMock(side_effect=fetch)
    monkeypatch.setattr(utils, "symmetric_decrypt", lambda data, key: data)
    stream = ManifestPathIO(path, b"", _buffer=bytearray(b"prefix"))

    assert await stream.read() == b"prefixab"
    assert await stream.read1() == b""
    assert path._manifest.server.get.await_count == 2


@pytest.mark.asyncio
async def test_failed_fetch_can_be_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    path = MagicMock(chunks=[MagicMock(sha=b"a")])
    fetch = path._manifest.server.get = AsyncMock(side_effect=[OSError("fetch failed"), b"abc"])
    monkeypatch.setattr(utils, "symmetric_decrypt", lambda data, key: data)
    stream = ManifestPathIO(path, b"")

    with pytest.raises(OSError):
        await stream.read1()
    assert await stream.read1() == b"abc"
    assert await stream.read1() == b""
    assert fetch.await_count == 2
