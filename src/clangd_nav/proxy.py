"""The diagnostics filter between the client and clangd.

Removed on the way out of clangd:
  * textDocument/publishDiagnostics notifications (push diagnostics);
  * diagnosticProvider from the initialize result (pull diagnostics).
Answered here, never forwarded to clangd:
  * textDocument/diagnostic and workspace/diagnostic requests, with an empty report.
Everything else passes byte for byte.
"""

from __future__ import annotations

import subprocess
import threading
from collections.abc import Sequence
from typing import BinaryIO

from .lsp import Message, encode, read_message

EMPTY_REPORTS: dict[str, Message] = {
    "textDocument/diagnostic": {"kind": "full", "items": []},
    "workspace/diagnostic": {"items": []},
}


def answer_locally(msg: Message) -> Message | None:
    """The reply the proxy gives itself to a client message, or None to forward it."""
    empty = EMPTY_REPORTS.get(msg.get("method"))
    if empty is not None and "id" in msg:
        return {"jsonrpc": "2.0", "id": msg["id"], "result": empty}
    return None


def filter_server_message(msg: Message) -> tuple[bool, bool]:
    """(keep, rewritten) for a message from clangd. Rewriting edits msg in place."""
    if msg.get("method") == "textDocument/publishDiagnostics":
        return False, False
    result = msg.get("result")
    caps = result.get("capabilities") if isinstance(result, dict) else None
    if isinstance(caps, dict) and "diagnosticProvider" in caps:
        del caps["diagnosticProvider"]
        return True, True
    return True, False


def serve(cmd: Sequence[str], client_in: BinaryIO, client_out: BinaryIO) -> int:
    """Run clangd as cmd and proxy between it and the client. Returns clangd's exit status."""
    server = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    assert server.stdin is not None and server.stdout is not None
    out_lock = threading.Lock()

    def send(data: bytes) -> None:
        with out_lock:
            client_out.write(data)
            client_out.flush()

    def client_to_server() -> None:
        while (item := read_message(client_in)) is not None:
            raw, msg = item
            reply = answer_locally(msg)
            if reply is not None:
                send(encode(reply))
                continue
            server.stdin.write(raw)
            server.stdin.flush()
        server.stdin.close()

    threading.Thread(target=client_to_server, daemon=True).start()

    while (item := read_message(server.stdout)) is not None:
        raw, msg = item
        keep, rewritten = filter_server_message(msg)
        if keep:
            send(encode(msg) if rewritten else raw)
    return server.wait()
