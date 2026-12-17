# Connectors: use external MCP servers from your agents

FacykeOS agents can call tools that live in other programs (a files server, Gmail, Slack, a CRM) through the Model Context
Protocol (MCP). You do not need a built-in catalogue: pick an existing MCP server, allow-list the few tools you trust, and
say which client (namespace) may use it.

**Off by default.** Nothing below happens until you set `MCP_CONNECTORS_ENABLED=true`.

**Not to be confused with the MCP *server*.** FacykeOS has two separate MCP features that point in opposite directions. The MCP server (`claudeos_mcp`, port 5100, `scripts/start_mcp.ps1`) lets *other tools call your agents*. Connectors (this page) let *your agents call other tools*. They do not depend on each other.

For a plain-language summary to give a customer, see [CONNECTORS_EXPLAINER.md](CONNECTORS_EXPLAINER.md).

## Set up (5 steps)

1. Install the MCP SDK once: `pip install "mcp>=1.30,<2"` (older versions can leak OAuth secrets, CVE-2026-115563).
2. Write `data/connectors.json` (this file is not committed; it may name paths and variables of your client):

```json
{
  "servers": {
    "files": {
      "command": "python",
      "args": ["-m", "my_files_server"],
      "env": { "FILES_ROOT": "${ACME_FILES_ROOT}" },
      "namespaces": ["acme"],
      "tools": { "list_files": "read", "read_file": "read" }
    }
  }
}
```

3. Put the real value in `.env` (not in the JSON): `ACME_FILES_ROOT=D:\clients\acme\files`.
4. Switch it on in `.env`: `MCP_CONNECTORS_ENABLED=true`.
5. Check it: `python scripts/check_connectors.py` starts each server once and prints which tools would be offered. Then name
   the tools in the agent's YAML, for example `tools: [search_outputs, mcp_files_read_file]`.
6. Load the change into the database. Agent YAML files are loaded into the database only by `python scripts/seed_agents.py` (and by Docker on its first start), not when the app restarts. On an existing install, editing the YAML changes nothing until the stored agent is updated, and the agent will say it has no such tool. `seed_agents.py` rewrites **every** agent from its YAML, so it also discards any changes made to agents in the dashboard: back up `data/claudeos.db` first.

## The rules (enforced in code, tested)

| Rule | What it means for you |
|---|---|
| Allow-list only | A tool the server has but your file does not list is never shown to an agent. |
| Read only unless you turn writes on | Access is `"read"` by default. `"write"` is rejected at load unless `MCP_CONNECTOR_WRITES=true`, and even then an agent's write never runs by itself: see "Writes and approvals" below. |
| Per namespace | `namespaces` is required and has no wildcard. Any other client's agents are refused at call time. |
| Agent opt-in | An agent only gets a connector tool if its YAML names it (`mcp_<server>_<tool>`). |
| Minimal environment | The server is started with only the variables you declare in `env` (plus a small safe default set). `ANTHROPIC_API_KEY` and `CLAUDEOS_SECRET_KEY` are never passed on. |
| Results are data | Output is capped at 20,000 characters and labelled as external data, so text inside it is not treated as an instruction. This lowers prompt-injection risk; it cannot remove it, which is why a write always waits for a person. |
| Logged | Each call logs server, tool, namespace, success and time. Inputs and outputs are not logged. |
| Never crashes a run | A broken file, a missing SDK, a server that will not start or a timeout (`MCP_CALL_TIMEOUT_S`, default 30 s) becomes a plain "Tool error" the agent can read. A broken file disables all connectors. |

## Remote servers (over HTTPS)

Some products host their MCP server themselves instead of giving you a program to run. **Off by default:** set `MCP_CONNECTORS_REMOTE=true` as well as `MCP_CONNECTORS_ENABLED=true`.

A remote entry has `url` instead of `command`, and signs in with a key header, or with OAuth client credentials:

```json
"psa": {
  "url": "https://mcp.example.com/mcp",
  "headers": { "X-Api-Key": "${ACME_PSA_KEY}" },
  "namespaces": ["acme"],
  "tools": { "search_tickets": "read" }
},
"rmm": {
  "url": "https://rmm.example.com/mcp",
  "oauth": { "issuer": "https://login.example.com", "client_id": "${RMM_CLIENT_ID}",
             "client_secret": "${RMM_CLIENT_SECRET}", "scopes": "monitoring" },
  "namespaces": ["acme"],
  "tools": { "list_devices": "read" }
}
```

The names of the headers, the `issuer` and the scopes come from the vendor's documentation. Then run `python scripts/check_connectors.py`.

- Every rule below applies unchanged: allow-list, namespaces, approvals for writes, results treated as data.
- `https` only (`http` only for a server on this computer), for the sign-in requests too. The address may not contain a password or `${...}`.
- FacykeOS's own keys and passwords cannot be named in an entry. A variable with a line break or a space at an end is refused.
- A waiting approval is tied to where it would go. If you change the connector's address, program, sign-in or a variable it uses, approving it fails: ask for the action again. A request that was already waiting when you upgraded cannot be approved for a remote connector.
- **A failed write may still have happened.** If the vendor makes the change and the reply is lost, FacykeOS shows "Failed". Check in the vendor's product before asking again, or it may be done twice.
- Only the headers you declare are sent. A `${NAME}` that is not set stops the call: nothing is sent empty. FacykeOS's own secrets are refused.
- **What leaves your computer:** the tool's input goes to that server.
- **Not supported:** signing in through a browser (OAuth authorization code). A vendor that only offers that cannot be connected yet.
- No remote vendor has been tested live yet; the tests use a local stand-in.

## Writes and approvals

To let an agent *change* something outside FacykeOS (update a CRM contact, send a message, create a ticket), list that tool with
`"write"` and switch writes on in `.env`: `MCP_CONNECTOR_WRITES=true`.

```json
"tools": { "search_contacts": "read", "update_contact": "write" }
```

What happens when an agent calls a write tool:

1. **It does not run.** FacykeOS stores the request and tells the agent "waiting for a person's approval" (the agent is told
   not to try another way).
2. **A person decides.** Open the **Approvals** page (admin and operator only), or `GET /api/v1/approvals`. Each request shows
   the client, the agent, the tool and the exact input that would run.
3. **Approve = it runs once, exactly as shown.** The page sends the hash of the input you reviewed; if it does not match the stored
   input, nothing runs. A second approval, a double click or two people at once cannot run it twice. **Deny** records the refusal.
4. **Requests expire** after `APPROVALS_TTL_H` hours (default 24). Each client may have at most `APPROVALS_MAX_PENDING` open
   requests (default 25), so a looping agent cannot flood the queue.
5. **Everything is audited:** requested, approved, denied, executed and failed are in the audit log (Admin page).
6. **Email notice (optional, off by default).** Set `APPROVALS_NOTIFY=true` and FacykeOS emails the owner when an agent's action starts waiting: `APPROVALS_NOTIFY_EMAIL` (default: `NOTIFY_EMAIL`), through the SMTP settings that already send ticket emails. The email names the agent, tool and client and says how many are waiting, but never contains the action's input or an approve button. By default you approve only inside FacykeOS, where the exact input is shown (see 6b for an optional link). It sends at most one email per client every 10 minutes, so a looping agent cannot fill an inbox. If SMTP is not set up, nothing is sent and nothing breaks.

6b. **Approve from the email (optional, off by default).** Set `APPROVAL_EMAIL_LINKS=true` and `APPROVAL_LINK_BASE_URL` (https, or `http://localhost` for your own computer; it must reach the API). The notice then has a **Review and decide** link to a page that lists the exact input. Opening the link decides nothing, so mail scanners and link previews cannot approve; only the **Approve and run once** or **Deny** button on that page does, and only once. The link is a signed token tied to that request, the hash of its input and its expiry: a changed input, a forged or expired link, or switching the flag off makes it dead. Decisions show in the audit log as `email-link (<recipient>)`. Anyone who holds the email can use the link, so do not forward it; leave the flag off if that is not acceptable. Only the latest request in each 10-minute window gets an email and link; the rest are on the Approvals page.

Rules that still apply at approval time: the connector must still be on, the tool must still be listed as `"write"`, and the client
must still be allowed. If you changed the file after the request was made, the change wins and the request fails with "Refused".

The agent only learns the outcome on a later run (read the result on the Approvals page). Clients, viewers and staff cannot see or
decide requests; letting a client sign off its own actions is a possible later step.

## Tested connectors (retest of 2026-12-03, version 17.5.0)

| Connector | Status | What was checked |
|---|---|---|
| Files (`@modelcontextprotocol/server-filesystem`, pinned) | Tested live | List and read inside the allowed folder work. A path outside it, a `..` traversal, another client's namespace and a tool not on the allow-list are all refused. |
| GitHub (`github/github-mcp-server` v2.3.0, issues toolset) | Tested live | `list_issues` reads real data. `issue_write` is queued on the Approvals page, the agent is told it was **not** run, and nothing appears on GitHub until a person approves. |
| Approval notice e-mail | Tested live (2026-12-03) | One real notice was delivered through Resend SMTP (`smtp.resend.com`, user `resend`, sender `alerts@facyke.com`). It failed earlier through Gmail (login refused) and with a revoked Resend key (535). |
| Slack (`korotovsky/slack-mcp-server` v1.3.0, in Docker) | Tested live, read-only | Three read tools are offered (`channels_list`, `conversations_history`, `conversations_replies`). A read of a channel the bot had joined returned the message table (the test channel was still empty). A post attempt is refused: the tool is not on the allow-list and the bot token has no write scope. Before the bot joined the channel the read returned `not_in_channel`. |
| Gmail | **Not tested** | There is no official stdio Gmail MCP server, and it needs Google credentials. Add one the same way as the examples here, read-only first, and run `python scripts/check_connectors.py` before using it. |

**GitHub example.** Use GitHub's own server, not the npm package `@modelcontextprotocol/server-github`: that one is archived and unmaintained. Download the release zip for your system from `github/github-mcp-server`, check its SHA-256 against the release's checksums file, unpack it into a folder that is not committed (for example `tools/github-mcp-server/`, which is in `.gitignore`), and add:

```json
"github": {
  "command": "C:/path/to/github-mcp-server.exe",
  "args": ["stdio", "--toolsets", "issues"],
  "env": { "GITHUB_PERSONAL_ACCESS_TOKEN": "${GITHUB_TOKEN_FOR_FACYKEOS}" },
  "namespaces": ["global"],
  "tools": { "list_issues": "read", "issue_read": "read", "issue_write": "write" }
}
```

Use a **fine-grained** token limited to the one repository and to Issues, with an expiry date, and put it only in `.env`. Because `issue_write` is a write, `MCP_CONNECTOR_WRITES=true` is needed; without it the whole file is refused at load and **every** connector is off (the error says so). Names inside the file are the server's own tool names; `check_connectors.py` lists them.

**Slack example (read-only).** Create a Slack app with a **bot token** and only the read scopes `channels:history`, `channels:read`, `groups:read`, `users:read`; do not add `chat:write`. Put the token in `.env` as `SLACK_BOT_TOKEN`, install the app, and invite it to each channel it should read (`/invite @your-app`); a bot sees only the channels it has joined. Do not use browser-session tokens (`xoxc`/`xoxd`). The community server `korotovsky/slack-mcp-server` is pinned by version and run in Docker, because Windows Application Control may block its unsigned `.exe` (WinError 4551). Docker Desktop must be running when FacykeOS uses it.

```json
"slack": {
  "command": "docker",
  "args": ["run", "-i", "--rm", "-e", "SLACK_MCP_XOXB_TOKEN", "-e", "SLACK_MCP_ENABLED_TOOLS",
           "ghcr.io/korotovsky/slack-mcp-server:v1.3.0", "--no-cache", "--transport", "stdio"],
  "env": { "SLACK_MCP_XOXB_TOKEN": "${SLACK_BOT_TOKEN}",
           "SLACK_MCP_ENABLED_TOOLS": "channels_list,conversations_history,conversations_replies" },
  "namespaces": ["global"],
  "tools": { "channels_list": "read", "conversations_history": "read", "conversations_replies": "read" }
}
```

`--no-cache` is needed with the read-only scopes above: without it the server lists every channel type at start-up, fails with `missing_scope` (it also wants `im:read` and `mpim:read`) and exits. The price is that channels are given by ID (`C0123...`), not `#name`. The server's own message-posting tool is off unless it is named in `SLACK_MCP_ENABLED_TOOLS` and the token can write; keep both off.

**E-mail.** The approval notice and ticket e-mails use `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` (and `SMTP_FROM` when sending from your own domain). If a send fails, `logs/api.log` shows `Email send failed ...`. "Connection unexpectedly closed" right after the login step usually means the provider rejected the password (for Gmail, a revoked or expired app password); "535" means a wrong or rotated key. Test with the Admin page's test e-mail before relying on alerts.

**Using Resend.** Create a key limited to sending (Resend, API Keys), then set `SMTP_HOST=smtp.resend.com`, `SMTP_PORT=587`, `SMTP_USER=resend`, `SMTP_PASSWORD=<the key>` and `SMTP_FROM=alerts@facyke.com` (a plain address on a domain verified in Resend). A send-only key is refused by Resend's other API calls ("restricted to only send emails"), which is expected. Reminder e-mails use `SMTP_FROM` as sender too (before this fix they used the SMTP user, which fails when that is `resend`).

## Limits of this version

- Remote servers: key headers and OAuth client credentials only, no browser sign-in.
- Approvals are decided by an admin or operator, not by the client. By default nobody is told when one is waiting: check the Approvals page, or switch on the email notice (step 6 above).
- A server starts for each call: simple and isolated, slower than a kept-open connection.
- FacykeOS cannot judge whether a third-party MCP server is safe. Use servers you trust, pin their versions, and keep the
  allow-list short. Unvetted community servers have been a real source of attacks.

## Settings

`MCP_CONNECTORS_ENABLED` (default `false`), `MCP_CONNECTORS_REMOTE` (default `false`), `MCP_CONNECTORS_FILE` (default `data/connectors.json`), `MCP_CALL_TIMEOUT_S`
(default `30`, 1 to 120), `MCP_CONNECTOR_WRITES` (default `false`), `APPROVALS_TTL_H` (default `24`), `APPROVALS_MAX_PENDING` (default `25`), `APPROVALS_NOTIFY` (default `false`), `APPROVALS_NOTIFY_EMAIL` (default `NOTIFY_EMAIL`), `APPROVAL_EMAIL_LINKS` (default `false`), `APPROVAL_LINK_BASE_URL` (empty).
