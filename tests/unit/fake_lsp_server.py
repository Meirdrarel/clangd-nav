"""A stand-in for clangd: answers initialize with a diagnosticProvider, pushes a
diagnostic after didOpen, echoes any other request's method and params back."""

import json
import sys


def read():
    head = b""
    while not head.endswith(b"\r\n\r\n"):
        byte = sys.stdin.buffer.read(1)
        if not byte:
            return None
        head += byte
    length = int(head.split(b"Content-Length:")[1].split(b"\r\n")[0])
    return json.loads(sys.stdin.buffer.read(length))


def write(msg):
    body = json.dumps(msg).encode()
    sys.stdout.buffer.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
    sys.stdout.buffer.flush()


while (msg := read()) is not None:
    method = msg.get("method")
    if method == "initialize":
        caps = {"definitionProvider": True, "diagnosticProvider": {"interFileDependencies": True}}
        write({"jsonrpc": "2.0", "id": msg["id"], "result": {"capabilities": caps}})
    elif method == "textDocument/didOpen":
        uri = msg["params"]["textDocument"]["uri"]
        diag = {"message": "boom", "severity": 1, "range": {}}
        params = {"uri": uri, "diagnostics": [diag]}
        write({"jsonrpc": "2.0", "method": "textDocument/publishDiagnostics", "params": params})
        write({"jsonrpc": "2.0", "method": "window/logMessage", "params": {"message": "opened"}})
    elif "id" in msg:
        write({"jsonrpc": "2.0", "id": msg["id"], "result": {"echo": method}})
sys.exit(3)
