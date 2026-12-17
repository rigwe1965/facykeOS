"""The stub MCP server over HTTP, with the sign-in a vendor would ask for. Used only by tests/test_connectors_remote.py.

Run: python stub_mcp_http.py <port> <log file>. Accepts "X-Api-Key: good-key" or a bearer token it issued for the
client credentials id/secret "cid"/"csecret". Every request's path and sign-in result go to the log file."""
import base64
import os
import sys
from urllib.parse import parse_qs

import uvicorn
from mcp.server.fastmcp import FastMCP

PORT, LOG = int(sys.argv[1]), sys.argv[2]
BASE = f"http://127.0.0.1:{PORT}"
TOKEN_URL = os.environ.get("STUB_TOKEN_URL") or f"{BASE}/token"   # a test points this somewhere unsafe

app = FastMCP("stub-http")


@app.tool()
def echo(text: str) -> str:
    """Return the text."""
    return f"echo:{text}"


inner = app.streamable_http_app()


async def reply(send, status, body=b"", headers=()):
    await send({"type": "http.response.start", "status": status,
                "headers": [(b"content-type", b"application/json"), *headers]})
    await send({"type": "http.response.body", "body": body})


async def guarded(scope, receive, send):
    if scope["type"] != "http":
        return await inner(scope, receive, send)
    path = scope["path"]
    headers = {k.decode().lower(): v.decode() for k, v in scope["headers"]}
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(f"{path} key={'x-api-key' in headers} auth={headers.get('authorization', '').split(' ')[0]}\n")
    if path.startswith("/.well-known/oauth-protected-resource"):
        return await reply(send, 200, f'{{"resource":"{BASE}/mcp","authorization_servers":["{BASE}"]}}'.encode())
    if path.startswith("/.well-known/"):
        return await reply(send, 200, (
            f'{{"issuer":"{BASE}","authorization_endpoint":"{BASE}/authorize","token_endpoint":"{TOKEN_URL}",'
            '"response_types_supported":["code"],"grant_types_supported":["client_credentials"],'
            '"token_endpoint_auth_methods_supported":["client_secret_basic"]}').encode())
    if path == "/token":
        body = b""
        while True:
            message = await receive()
            body += message.get("body", b"")
            if not message.get("more_body"):
                break
        expected = "Basic " + base64.b64encode(b"cid:csecret").decode()
        if headers.get("authorization") == expected and parse_qs(body.decode()).get("grant_type") == ["client_credentials"]:
            return await reply(send, 200, b'{"access_token":"issued-token","token_type":"Bearer","expires_in":60}')
        return await reply(send, 401, b'{"error":"invalid_client"}')
    if headers.get("x-api-key") == "good-key" or headers.get("authorization") == "Bearer issued-token":
        return await inner(scope, receive, send)
    return await reply(send, 401, b'{"error":"unauthorized"}', [(
        b"www-authenticate",
        f'Bearer resource_metadata="{BASE}/.well-known/oauth-protected-resource/mcp"'.encode())])


uvicorn.run(guarded, host="127.0.0.1", port=PORT, log_level="warning")
