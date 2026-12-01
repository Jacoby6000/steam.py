from unittest.mock import MagicMock

import pytest

from steam.manifest import ManifestPathIO


@pytest.mark.asyncio
async def test_public_async_iteration_does_not_depend_on_aiohttp_internals() -> None:
    stream = ManifestPathIO(MagicMock(chunks=[]), b"", _buffer=bytearray(b"a\nlast"))
    assert [line async for line in stream] == [b"a\n", b"last"]
    assert await stream.read1() == b""


@pytest.mark.asyncio
async def test_chunk_iteration_and_eof() -> None:
    stream = ManifestPathIO(MagicMock(chunks=[]), b"", _buffer=bytearray(b"abc"))
    assert [chunk async for chunk in stream.iter_chunked(2)] == [b"ab", b"c"]
    assert [chunk async for chunk in stream.iter_any()] == []
    assert [chunk async for chunk in stream.iter_chunks()] == []
    with pytest.raises(ValueError):
        stream.iter_chunked(0)


@pytest.mark.asyncio
async def test_read1_consumes_the_complete_final_buffer() -> None:
    stream = ManifestPathIO(MagicMock(chunks=[]), b"", _buffer=bytearray(b"abc"))
    assert await stream.read1() == b"abc"
    assert await stream.read1() == b""
