import gzip
import struct
from unittest.mock import MagicMock

import pytest

from steam import Client
from steam.gateway import MAX_MULTI_BYTES, MAX_MULTI_MESSAGES, unpack_multi, unpack_multi_frames
from steam.protobufs.base import CMsgMulti


def test_nested_dispatch_cannot_bypass_limits() -> None:
    client = Client()
    client.ws = MagicMock()
    state = client._state
    message = CMsgMulti(message_body=struct.pack("<I", 4) + b"abcd")
    client.ws.receive.side_effect = lambda frame: state.handle_multi(message)

    state.handle_multi(message)

    client.ws.receive.assert_called_once_with(b"abcd")
    assert not state._handling_multi


def test_valid_gzip_and_exact_bound() -> None:
    data = b"A" * MAX_MULTI_BYTES
    assert unpack_multi(CMsgMulti(size_unzipped=len(data), message_body=gzip.compress(data))) == data


@pytest.mark.parametrize(
    "size, data",
    [(1, gzip.compress(b"A" * 2000000)), (MAX_MULTI_BYTES + 1, b"")],
)
def test_expansion_and_declared_size_are_bounded(size: int, data: bytes) -> None:
    assert unpack_multi(CMsgMulti(size_unzipped=size, message_body=data)) is None


@pytest.mark.parametrize(
    "data",
    [b"", b"bad", gzip.compress(b"hello")[:-1], gzip.compress(b"hello") + b"x", gzip.compress(b"hello") * 2],
)
def test_corruption_truncation_and_trailing_members_are_rejected(data: bytes) -> None:
    assert unpack_multi(CMsgMulti(size_unzipped=5, message_body=data)) is None


def test_valid_multi_frames() -> None:
    frame = struct.pack("<I", 4) + b"abcd"
    assert unpack_multi_frames(CMsgMulti(message_body=frame)) == (b"abcd",)


@pytest.mark.parametrize(
    "data",
    [
        struct.pack("<I", 1) + b"x",
        struct.pack("<I", 4) + b"abcd" + b"x",
        b"\0\0\0\0",
        (struct.pack("<I", 4) + b"abcd") * (MAX_MULTI_MESSAGES + 1),
    ],
)
def test_invalid_frames_are_rejected_before_dispatch(data: bytes) -> None:
    assert unpack_multi_frames(CMsgMulti(message_body=data)) is None
