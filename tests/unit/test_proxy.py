import io
import sys
from pathlib import Path

from clangd_nav.lsp import encode, read_message
from clangd_nav.proxy import serve

FAKE_SERVER = [sys.executable, str(Path(__file__).with_name("fake_lsp_server.py"))]


def run(*messages):
    """Send messages through the proxy to the fake server; return (replies, exit status)."""
    client_in = io.BytesIO(b"".join(encode(m) for m in messages))
    client_out = io.BytesIO()
    status = serve(FAKE_SERVER, client_in, client_out)
    client_out.seek(0)
    replies = []
    while (item := read_message(client_out)) is not None:
        replies.append(item[1])
    return replies, status


def request(id_, method, params=None):
    return {"jsonrpc": "2.0", "id": id_, "method": method, "params": params or {}}


def did_open():
    doc = {"uri": "file:///a.cpp", "languageId": "cpp", "version": 1, "text": ""}
    return {"jsonrpc": "2.0", "method": "textDocument/didOpen", "params": {"textDocument": doc}}


def test_initialize_loses_diagnostic_provider_only():
    (reply,), _ = run(request(1, "initialize"))
    assert reply["id"] == 1
    assert reply["result"]["capabilities"] == {"definitionProvider": True}


def test_push_diagnostics_dropped_other_notifications_kept():
    replies, _ = run(did_open())
    assert [r["method"] for r in replies] == ["window/logMessage"]


def test_pull_diagnostics_answered_empty_without_clangd():
    replies, _ = run(request(1, "textDocument/diagnostic"), request(2, "workspace/diagnostic"))
    by_id = {r["id"]: r["result"] for r in replies}
    assert by_id == {1: {"kind": "full", "items": []}, 2: {"items": []}}


def test_other_requests_forwarded():
    (reply,), _ = run(request(7, "textDocument/definition"))
    assert reply == {"jsonrpc": "2.0", "id": 7, "result": {"echo": "textDocument/definition"}}


def test_exit_status_is_clangds():
    _, status = run()
    assert status == 3
