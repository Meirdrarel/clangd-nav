"""LSP base-protocol framing over byte streams."""

from __future__ import annotations

import json
from typing import Any, BinaryIO

Message = dict[str, Any]


def read_message(stream: BinaryIO) -> tuple[bytes, Message] | None:
    """One LSP message as (raw bytes, parsed body), or None at end of stream."""
    head = b""
    while not head.endswith(b"\r\n\r\n"):
        byte = stream.read(1)
        if not byte:
            return None
        head += byte
    length = next(
        int(line.split(b":", 1)[1])
        for line in head.split(b"\r\n")
        if line.lower().startswith(b"content-length:")
    )
    body = stream.read(length)
    return head + body, json.loads(body)


def encode(msg: Message) -> bytes:
    body = json.dumps(msg, separators=(",", ":")).encode()
    return b"Content-Length: %d\r\n\r\n" % len(body) + body
