"""Remote MCP connectors (MCP_CONNECTORS_REMOTE): off by default, https only, declared sign-in only."""
import json
import os
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from core.tools import call_tool, connectors, get_definitions

STUB = str(Path(__file__).parent / "fixtures" / "stub_mcp_http.py")


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    for var in ("MCP_CONNECTORS_ENABLED", "MCP_CONNECTORS_FILE", "MCP_CALL_TIMEOUT_S", "MCP_CONNECTORS_REMOTE"):
        monkeypatch.delenv(var, raising=False)
    connectors.reset_cache()
    yield
    connectors.reset_cache()


def _entry(**over):
    spec = {"url": "https://mcp.example.com/mcp", "namespaces": ["acme"], "tools": {"echo": "read"}}
    spec.update(over)
    return {"servers": {"psa": spec}}


def _enable(monkeypatch, tmp_path, config):
    path = tmp_path / "connectors.json"
    path.write_text(json.dumps(config), encoding="utf-8")
    monkeypatch.setenv("MCP_CONNECTORS_ENABLED", "true")
    monkeypatch.setenv("MCP_CONNECTORS_REMOTE", "true")
    monkeypatch.setenv("MCP_CONNECTORS_FILE", str(path))
    connectors.reset_cache()


def test_remote_is_refused_unless_switched_on():
    with pytest.raises(connectors.ConnectorConfigError) as err:
        connectors.parse_config(_entry())
    assert "MCP_CONNECTORS_REMOTE" in str(err.value)


OAUTH = {"issuer": "https://login.example.com", "client_id": "${ID}", "client_secret": "${SECRET}"}


@pytest.mark.parametrize("over, fragment", [
    ({"url": "http://mcp.example.com/mcp"}, "https"),
    ({"url": "http://localhost.example.com/mcp"}, "https"),
    ({"url": "https://user:pw@mcp.example.com/mcp"}, "full address"),
    ({"url": "https://mcp.example.com/${KEY}"}, "full address"),
    ({"url": "file:///etc/passwd"}, "full address"),
    ({"command": "x"}, "not both"),
    ({"headers": {"X-Key": "a\r\nb"}}, "'headers'"),
    ({"headers": {"X-Key": "${ANTHROPIC_API_KEY}"}}, "belongs to FacykeOS"),
    ({"oauth": {**OAUTH, "client_secret": "${CLAUDEOS_SECRET_KEY}"}}, "belongs to FacykeOS"),
    ({"oauth": {"client_id": "a", "client_secret": "b"}}, "'issuer'"),
    ({"oauth": {**OAUTH, "issuer": "http://login.example.com"}}, "https"),
    ({"oauth": OAUTH, "headers": {"Authorization": "Bearer x"}}, "cannot be used together"),
])
def test_unsafe_remote_entries_are_rejected(monkeypatch, over, fragment):
    monkeypatch.setenv("MCP_CONNECTORS_REMOTE", "true")
    with pytest.raises(connectors.ConnectorConfigError) as err:
        connectors.parse_config(_entry(**over))
    assert fragment in str(err.value)


@pytest.fixture(scope="module")
def stub(tmp_path_factory):
    pytest.importorskip("mcp.client.auth.extensions.client_credentials")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    log = tmp_path_factory.mktemp("stub") / "requests.log"
    process = subprocess.Popen([sys.executable, STUB, str(port), str(log)])
    try:
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.2)
        yield f"http://127.0.0.1:{port}", log
    finally:
        process.terminate()
        process.wait(10)


def test_key_header_sign_in(stub, monkeypatch, tmp_path):
    base, _ = stub
    _enable(monkeypatch, tmp_path, _entry(url=f"{base}/mcp", headers={"X-Api-Key": "${PSA_KEY}"}))
    monkeypatch.setenv("PSA_KEY", "good-key")
    assert [d["name"] for d in get_definitions(["mcp_psa_echo"])] == ["mcp_psa_echo"]
    out = call_tool("mcp_psa_echo", {"text": "hi"}, namespace="acme")
    assert "echo:hi" in out and "data from outside FacykeOS" in out


def test_oauth_client_credentials_sign_in(stub, monkeypatch, tmp_path):
    base, log = stub
    _enable(monkeypatch, tmp_path, _entry(url=f"{base}/mcp", oauth={**OAUTH, "issuer": base}))
    monkeypatch.setenv("ID", "cid")
    monkeypatch.setenv("SECRET", "csecret")
    assert "echo:hi" in call_tool("mcp_psa_echo", {"text": "hi"}, namespace="acme")
    assert "/token" in log.read_text(encoding="utf-8")


def test_wrong_secret_is_an_error_string_without_the_secret(stub, monkeypatch, tmp_path):
    base, _ = stub
    _enable(monkeypatch, tmp_path, _entry(url=f"{base}/mcp", oauth={**OAUTH, "issuer": base}))
    monkeypatch.setenv("ID", "cid")
    monkeypatch.setenv("SECRET", "very-wrong-secret-value")
    out = call_tool("mcp_psa_echo", {"text": "hi"}, namespace="acme")
    assert out.startswith("Tool error") and "very-wrong-secret-value" not in out


def test_issuer_that_does_not_match_gets_no_secret(stub, monkeypatch, tmp_path):
    base, log = stub
    log.write_text("", encoding="utf-8")
    _enable(monkeypatch, tmp_path, _entry(url=f"{base}/mcp", oauth={**OAUTH, "issuer": "https://login.example.com"}))
    monkeypatch.setenv("ID", "cid")
    monkeypatch.setenv("SECRET", "csecret")
    assert call_tool("mcp_psa_echo", {"text": "hi"}, namespace="acme").startswith("Tool error")
    assert "/token" not in log.read_text(encoding="utf-8")


def test_unset_variable_means_nothing_is_sent(stub, monkeypatch, tmp_path):
    base, log = stub
    log.write_text("", encoding="utf-8")
    monkeypatch.delenv("PSA_KEY", raising=False)
    _enable(monkeypatch, tmp_path, _entry(url=f"{base}/mcp", headers={"X-Api-Key": "${PSA_KEY}"}))
    out = call_tool("mcp_psa_echo", {"text": "hi"}, namespace="acme")
    assert out.startswith("Tool error") and "PSA_KEY is not set" in out
    assert log.read_text(encoding="utf-8") == ""


def test_other_namespace_is_refused(stub, monkeypatch, tmp_path):
    base, log = stub
    log.write_text("", encoding="utf-8")
    _enable(monkeypatch, tmp_path, _entry(url=f"{base}/mcp"))
    assert "not available" in call_tool("mcp_psa_echo", {"text": "hi"}, namespace="other")
    assert log.read_text(encoding="utf-8") == ""


# ── Credentials stay where they belong ───────────────────────────────────────

def test_every_secret_setting_is_refused_in_a_connector():
    from core.config import Settings
    secret = {n for n in Settings.model_fields if any(w in n for w in ("KEY", "SECRET", "PASSWORD", "TOKEN"))}
    assert secret <= connectors._OWN_SECRETS, f"add to _OWN_SECRETS: {sorted(secret - connectors._OWN_SECRETS)}"


@pytest.mark.parametrize("value", ["FAKE-SECRET\n", "FAKE-SECRET ", "FAKE\r\nSECRET", "FAKE-SECRÉT"])
def test_a_value_that_cannot_be_sent_is_refused_without_being_shown(monkeypatch, value):
    monkeypatch.setenv("VENDOR_KEY", value)
    with pytest.raises(RuntimeError) as err:
        connectors._fill("psa", "${VENDOR_KEY}")
    assert "VENDOR_KEY" in str(err.value) and "FAKE" not in str(err.value)


def test_a_sign_in_server_cannot_send_the_secret_over_plain_http(monkeypatch, tmp_path, caplog):
    pytest.importorskip("mcp.client.auth.extensions.client_credentials")
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    log = tmp_path / "requests.log"
    process = subprocess.Popen([sys.executable, STUB, str(port), str(log)],
                               env={**os.environ, "STUB_TOKEN_URL": "http://tokens.example.invalid/token"})
    try:
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.2)
        monkeypatch.setenv("VENDOR_ID", "cid")
        monkeypatch.setenv("VENDOR_SECRET", "csecret")
        base = f"http://127.0.0.1:{port}"
        _enable(monkeypatch, tmp_path, _entry(url=f"{base}/mcp", oauth={
            "issuer": base, "client_id": "${VENDOR_ID}", "client_secret": "${VENDOR_SECRET}"}))
        assert get_definitions(["mcp_psa_echo"]) == []
        assert "tokens.example.invalid: the address is not https" in caplog.text
        assert "csecret" not in caplog.text
    finally:
        process.terminate()
        process.wait(10)


# ── An approval is for one destination ───────────────────────────────────────

@pytest.mark.parametrize("change", ["url", "header", "variable", None])
def test_an_approval_does_not_follow_a_changed_connector(monkeypatch, tmp_path, change):
    ran = []
    monkeypatch.setattr(connectors, "_execute", lambda *a: (ran.append(a) or (True, "done")))
    monkeypatch.setenv("MCP_CONNECTOR_WRITES", "true")
    monkeypatch.setenv("VENDOR_KEY", "first-account")
    entry = {"url": "https://mcp.example.com/mcp", "headers": {"X-Api-Key": "${VENDOR_KEY}"}}
    _enable(monkeypatch, tmp_path, _entry(**entry, tools={"echo": "write"}))
    server = connectors._load()["psa"]
    at_request = connectors.destination(server)
    if change == "url":
        entry["url"] = "https://other.example.com/mcp"
    elif change == "header":
        entry["headers"] = {"X-Api-Key": "${VENDOR_KEY}", "X-Tenant": "another"}
    elif change == "variable":
        monkeypatch.setenv("VENDOR_KEY", "second-account")
    _enable(monkeypatch, tmp_path, _entry(**entry, tools={"echo": "write"}))
    ok, text = connectors.run_approved("mcp_psa_echo", {"text": "x"}, "acme", requested_for=at_request)
    assert (ok, bool(ran)) == ((True, True) if change is None else (False, False)), text


def test_the_queue_stores_the_destination_and_decide_checks_it(monkeypatch, tmp_path, app):
    from core import approvals
    ran = []
    monkeypatch.setattr(connectors, "_execute", lambda *a: (ran.append(a) or (True, "done")))
    monkeypatch.setenv("MCP_CONNECTOR_WRITES", "true")
    _enable(monkeypatch, tmp_path, _entry(tools={"echo": "write"}))
    assert "approval" in call_tool("mcp_psa_echo", {"text": "x"}, "acme")
    waiting = approvals.list_approvals(status="pending", namespace="acme")[0]
    assert waiting["destination"] == connectors.destination(connectors._load()["psa"])
    _enable(monkeypatch, tmp_path, _entry(url="https://other.example.com/mcp", tools={"echo": "write"}))
    done = approvals.decide(waiting["id"], True, "admin", seen_hash=waiting["input_hash"])
    assert done["status"] == "failed" and "changed after" in done["result_text"] and not ran


def test_a_request_with_no_recorded_destination_is_refused_for_a_remote_server(monkeypatch, tmp_path):
    ran = []
    monkeypatch.setattr(connectors, "_execute", lambda *a: (ran.append(a) or (True, "done")))
    monkeypatch.setenv("MCP_CONNECTOR_WRITES", "true")
    _enable(monkeypatch, tmp_path, _entry(tools={"echo": "write"}))
    ok, text = connectors.run_approved("mcp_psa_echo", {"text": "x"}, "acme")
    assert not ok and "does not record" in text and not ran


# ── A call reported as failed does not start later ───────────────────────────

@pytest.mark.parametrize("cancelled_in_queue", [True, False])
def test_a_call_that_waited_too_long_never_runs(monkeypatch, cancelled_in_queue):
    pool = ThreadPoolExecutor(max_workers=1)
    monkeypatch.setattr(connectors, "_pool", pool)
    release, ran = threading.Event(), []
    pool.submit(release.wait, 10)          # the only worker is busy

    async def write():
        ran.append(1)

    if cancelled_in_queue:                 # the caller gives up while the call is still queued
        with pytest.raises(TimeoutError, match="not run"):
            connectors._run_async(write(), -4.9)
        release.set()
    else:                                  # a worker picks it up only after the limit has passed
        threading.Timer(0.3, release.set).start()
        with pytest.raises(TimeoutError, match="not run"):
            connectors._run_async(write(), 0.1)
    pool.shutdown(wait=True)
    assert not ran
