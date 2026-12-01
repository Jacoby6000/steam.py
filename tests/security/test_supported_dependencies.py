import unittest
from types import SimpleNamespace

from steam.manifest import ManifestPathIO


class SupportedDependencies(unittest.IsolatedAsyncioTestCase):
    async def test_public_async_iteration_does_not_depend_on_aiohttp_internals(self):
        stream = ManifestPathIO(SimpleNamespace(chunks=[]), b"", _buffer=bytearray(b"a\nlast"))
        self.assertEqual([line async for line in stream], [b"a\n", b"last"])
        self.assertEqual(await stream.read1(), b"")

    async def test_chunk_iteration_and_eof(self):
        stream = ManifestPathIO(SimpleNamespace(chunks=[]), b"", _buffer=bytearray(b"abc"))
        self.assertEqual([chunk async for chunk in stream.iter_chunked(2)], [b"ab", b"c"])
        self.assertEqual([chunk async for chunk in stream.iter_any()], [])
        self.assertEqual([chunk async for chunk in stream.iter_chunks()], [])
        with self.assertRaises(ValueError):
            stream.iter_chunked(0)

    async def test_read1_consumes_the_complete_final_buffer(self):
        stream = ManifestPathIO(SimpleNamespace(chunks=[]), b"", _buffer=bytearray(b"abc"))
        self.assertEqual(await stream.read1(), b"abc")
        self.assertEqual(await stream.read1(), b"")
