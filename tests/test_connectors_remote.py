"""Remote MCP connectors (MCP_CONNECTORS_REMOTE): off by default, https only, declared sign-in only."""
import json
import socket
import subprocess
import sys
import time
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
