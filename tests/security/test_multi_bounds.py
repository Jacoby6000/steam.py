import gzip
import struct
import unittest
from types import SimpleNamespace

from steam.gateway import MAX_MULTI_BYTES, MAX_MULTI_MESSAGES, unpack_multi, unpack_multi_frames
from steam.protobufs.base import CMsgMulti
from steam.state import ConnectionState


class MultiBounds(unittest.TestCase):
    def test_nested_dispatch_cannot_bypass_limits(self):
        state = object.__new__(ConnectionState)
        calls = []
        msg = CMsgMulti(message_body=struct.pack("<I", 4) + b"abcd")

        def receive(frame):
            calls.append(frame)
            ConnectionState.handle_multi(state, msg)

        state.ws = SimpleNamespace(receive=receive)
        ConnectionState.handle_multi(state, msg)
        self.assertEqual(calls, [b"abcd"])
        self.assertFalse(state._handling_multi)

    def test_valid_gzip_and_exact_bound(self):
        data = b"A" * MAX_MULTI_BYTES
        self.assertEqual(unpack_multi(CMsgMulti(size_unzipped=len(data), message_body=gzip.compress(data))), data)

    def test_expansion_and_declared_size_are_bounded(self):
        self.assertIsNone(unpack_multi(CMsgMulti(size_unzipped=1, message_body=gzip.compress(b"A" * 2000000))))
        self.assertIsNone(unpack_multi(CMsgMulti(size_unzipped=MAX_MULTI_BYTES + 1, message_body=b"")))

    def test_corruption_truncation_and_trailing_members_are_rejected(self):
        data = gzip.compress(b"hello")
        for invalid in (b"", b"bad", data[:-1], data + b"x", data + data):
            self.assertIsNone(unpack_multi(CMsgMulti(size_unzipped=5, message_body=invalid)))

    def test_frames_are_validated_before_dispatch(self):
        frame = struct.pack("<I", 4) + b"abcd"
        self.assertEqual(unpack_multi_frames(CMsgMulti(message_body=frame)), (b"abcd",))
        self.assertIsNone(unpack_multi_frames(CMsgMulti(message_body=struct.pack("<I", 1) + b"x")))
        self.assertIsNone(unpack_multi_frames(CMsgMulti(message_body=frame + b"x")))
        self.assertIsNone(unpack_multi_frames(CMsgMulti(message_body=b"\0\0\0\0")))
        self.assertIsNone(unpack_multi_frames(CMsgMulti(message_body=frame * (MAX_MULTI_MESSAGES + 1))))
