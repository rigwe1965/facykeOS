# Changelog

All notable changes to ClaudeOS / FacykeOS. Follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

---

## [Unreleased]

### Added
- **Remote MCP connectors** (OFF by default, `MCP_CONNECTORS_REMOTE`, needs connectors on): the connectors file can name a server by `url` (https) with key headers or OAuth client credentials, under the same allow-list, per-client and approval rules as local ones. Browser sign-in is not supported, and no vendor has been tested live yet. The MCP SDK must now be 1.30 or newer (CVE-2026-115563). Also, for local connectors too: a waiting approval now fails if the connector it was for is changed (migration 041 adds one column). A request already waiting at upgrade cannot be approved for a remote connector. See `docs/CONNECTORS.md`.
- **Two-step sign-in** (OFF by default, `TWO_STEP_SIGNIN`): an admin can require a code from an authenticator app for their own account, set up under Admin > Security, with ten one-time backup codes. A code works once, wrong codes count towards the account lockout, turning it on ends all other sessions, and the secret is stored encrypted. API keys are not affected. `scripts/reset_two_step.py` covers a lost phone. Migration 040 adds two tables, nothing existing is changed. New dependency: `cryptography`. See `docs/TWO_STEP_SIGNIN.md`.

### Changed
- **Readable names for saved deliverables.** An auto-saved answer is named after its email subject or heading instead of `agent — date time`; without one it is the agent and the date. The name never comes from your instruction to the agent. Existing outputs keep their names. See `outputs/titles.py`.
- **Time zone now follows where you are.** `SCHEDULER_TIMEZONE` defaults to `auto`: FacykeOS uses the time zone of the computer it runs on, and re-checks every 15 minutes, so scheduled workflows, the nightly backup, the Cortex digest and reminders move with you when you travel (a fixed IANA name still pins it). If the zone cannot be detected the answer is UTC, never a guessed country. The four seeded workflows (morning briefing, memory curation, client report, QA sweep) were pinned to `Africa/Lagos` (UTC+1 all year, an hour off in a German summer and ignoring `SCHEDULER_TIMEZONE`); the pin is removed from the files and, by migration 036, from those four rows only where it still says `Africa/Lagos`. A workflow that names its own zone keeps it; `timezone: auto` in a schedule means "follow the computer". `.env.example` no longer ships `Africa/Lagos`, the workflow-builder agent no longer writes WAT schedules, and `GET /api/v1/system/status` (admin, operator) shows the zone in use and where it came from. Servers and containers usually run in UTC: set `SCHEDULER_TIMEZONE` there if jobs should follow a local clock. See `core/tz.py`.

### Added
- **Sign-in key in a cookie instead of the address** (OFF by default, `DASHBOARD_SESSION_COOKIE`): after sign-in the dashboard kept a session key in the address (`?_s=<key>`) so a reload did not sign you out, and whoever saw the address (a shared screen, a screenshot, a copied link, the browser history) could use the session until sign-out. With the setting on, the key is kept in a `fos_session` cookie (no expiry date, `SameSite=Strict`, `Secure` on https). An old `?_s=` address still signs in once and is then cleaned; sign-out removes the cookie and it is never used again in that visit. Server and API unchanged. See `dashboard/components/session_cookie.py` (#122).
- **Approve or deny from the notice email** (OFF by default, `APPROVAL_EMAIL_LINKS` + `APPROVAL_LINK_BASE_URL`, needs `APPROVALS_NOTIFY`): the "waiting for approval" email gets a **Review and decide** link to a page that shows the exact input. Opening the link decides nothing (so mail scanners and previews cannot approve); only the Approve or Deny button on that page does, once. The link is a signed token bound to that request, its input hash and its expiry (no new table); a changed input, a forged or expired token, or a later switch-off kills it. Decisions are audited as `email-link (<recipient>)`. The email itself still carries no input. See `docs/CONNECTORS.md`.
- **Workflow dry run.** A **Dry run** button on each workflow (Workflows page) and `POST /api/v1/workflows/<name>/dry-run` (admin, operator) check what a run would do without doing it: every agent exists, is enabled and allowed in the namespace, `depends_on` points at earlier steps, every `{placeholder}` in a prompt can be filled, the schedule is valid, plus the prompt each step would send and a worst-case cost. No model call, no run record, no output, no cost, no flag needed. See `docs/WORKFLOW_DRY_RUN.md`.
- **Estimated time saved in client reports** (OFF by default, `PROOF_OF_VALUE`): for a client an admin sets minutes-per-task assumptions for, the report gains a section "Estimated time saved: about X hours", with the working shown, an optional money value (hourly rate) and a comparison with the previous period. Always labelled an estimate; counts only that client's finished work; no model call. Migration 039 adds `client_value_settings`. See `docs/CLIENT_REPORTS.md`.
- **Scheduled client reports** (OFF by default, `CLIENT_REPORTS`): for each client you switch on (with a recipient, weekly or monthly), FacykeOS drafts a plain summary of the work done for that client (finished tasks per agent, saved deliverables, scheduled routines) and queues it on the Approvals page. Nothing is emailed until an admin or operator approves that exact text; approving sends it once. Built from that client's own records, so there is no model call, no cost, no internal spend or error details, and nothing is drafted when there is nothing to report. Observability > Client Reports has the settings, a preview and "Draft now". Migration 038 adds `client_report_settings` and `client_reports`. See `docs/CLIENT_REPORTS.md`.
- **Agent evals** (OFF by default, `AGENT_EVALS`): save test questions for an agent (`agents/eval_cases/<agent>.yaml`, starter sets for the QA, Communications and Writing agents), run them from Observability > Agent Evals, and see which answers passed plain checks (contains, not contains, pattern, length) and what got worse or better since the last run, including whether the agent's prompt or model changed. A run needs an admin click and a confirm, shows its maximum cost first, is capped per run and per day, is metered in the usage ledger (source `agent_eval`) and stops at a spending limit. It uses no tools and no client data and writes nothing to agent runs, memory or any workspace. Migration 037 adds `eval_runs` and `eval_results`. See `docs/EVALS.md`.
- **Usage ledger and spend limits.** Every model call (agent run, stream, tool step, eval, consolidation, Cortex) is now recorded in a new `llm_usage` table with its real model, token counts (including cached tokens) and an estimated cost, so cost is exact per model and per client instead of every token being priced at the default model's rate. A new **Spend and Limits** tab on the Observability page (admin, operator) shows spend by day, model, source, client and agent, and lets an admin set a **monthly limit per client and for the whole system**. Limits only stop anything with `USAGE_BUDGET_ENFORCE=true` (OFF by default): a client at its limit then gets no new model calls, its run fails with a plain message, and eval, consolidation and Cortex skip quietly; if the meter itself breaks, calls are allowed. `USAGE_ALERTS=true` (OFF by default) mails once at `USAGE_WARN_PCT` (default 80) of a limit, once when it is reached, and once for a day of spending far above the recent norm (amounts only). New API: `GET /api/v1/usage/summary` (clients see only their own), `GET/PUT /api/v1/usage/budgets`. Migration 035 adds three tables, nothing existing is changed. See `docs/USAGE.md`.
- Cortex phase 6: an **activity notice** (OFF by default, `CORTEX_NOTIFY`, needs `CORTEX_ENABLED`): one short counts-only email right after Cortex queues a request for you or acts on its own, and a read-only **Cortex health** panel (Insights page and `GET /api/v1/cortex/health`): on schedule or stalled, proposals waiting/approved/denied, autonomous actions and undos, progress of each client toward autonomy. No new tables.
- Cortex phase 5 (OFF by default, `CORTEX_AUTONOMY`, needs `CORTEX_ENABLED` and `CORTEX_PROPOSE`): bounded autonomy. Cortex may pause a repeatedly failing workflow without a click, but only for a client an admin opted in AND that earned it (5+ approved proposals in 90 days, 90% yes, no denial in 30 days), within `CORTEX_MAX_AUTO_PER_DAY` per client, and never on a workflow a person undid. Every action is logged, shown on the Insights page and undoable. Migration 034 adds two tables.
- Cortex phase 4 (OFF by default, `CORTEX_PROPOSE`, needs `CORTEX_ENABLED`): when a workflow keeps failing Cortex can put a "pause this workflow" request in the existing **Approvals** queue. It cannot approve or run it: an admin or operator must approve the exact request (hash, once-only, expiry and audit come from the existing gate), and it is re-checked first (known action, exact input, same client). The action only disables the workflow and removes its schedule; undo with `PATCH /api/v1/workflows/<name>`. `CORTEX_MAX_PROPOSALS_PER_CYCLE` caps new proposals. Turning `CORTEX_PROPOSE` off also stops waiting proposals from running. Migration 033 adds one column. See `docs/CORTEX.md`.
- Cortex phase 3: a **goal and preference profile per client** (a plain-text goal, insight types not to raise, a minimum severity), edited on the Insights page or with `PUT /api/v1/cortex/profiles/<client>` (admin and operator, audited). Cortex follows it exactly and gives the model only that client's goal, as labelled data. It also remembers what people acknowledge and dismiss: among equal-severity insights the type people act on comes first, and a type that is nearly always dismissed is *suggested* for muting, never muted automatically. Works only inside the existing `CORTEX_ENABLED` switch and adds no new setting. Migration 032 adds one table and one column. See `docs/CORTEX.md`.
- Cortex phase 2: an **Insights** page in the dashboard (admin and operator only; open insights, "Seen" and "Not a problem", history, admin dry-run preview) and an optional daily digest email (OFF by default, `CORTEX_DIGEST`, needs `CORTEX_ENABLED`). The email carries counts per client and fixed labels only, never ticket titles or other client text, and an insight is marked as mentioned only after the mail server accepted it. `POST /api/v1/cortex/digest` (admin, dry run by default). Migration 031 adds one column to `cortex_insights`. See `docs/CORTEX.md`.
- Cortex phase 1 (OFF by default, `CORTEX_ENABLED`): a proactive layer that watches tickets, workflows, agent runs and approvals and writes short insights for a person, ranked, de-duplicated, self-resolving when the cause goes away. It only recommends: it has no code path that runs an agent, sends mail or changes a record. Optional one cheap model call per client per look (`CORTEX_LLM`, daily cap). New tables `cortex_insights`, `cortex_cycles` (migration 030, nothing existing altered), `/api/v1/cortex/*` for admin and operator. See `docs/CORTEX.md`.
- `create_reminder` tool: saves a one-time reminder in the current workspace (exact time, optional IANA time zone or `in_minutes`), refuses past times, over-long text and unknown zones. The Scheduling agent uses it, so its reminders are real and the reminder email job fires them.
- Document upload for agents: Excel (.xlsx), CSV/TSV, PDF and JSON, besides .md/.txt (`core/file_ingest.py`, 15 tests). 10 MB limit, zip-bomb check, 2,000 rows per sheet, 60 PDF pages, about 60,000 characters; text only (formulas read as saved values, no macros). A cut file carries a note so the agent says its totals are partial. Files are labelled as data, not instructions. New requirements: `openpyxl`, `pypdf`.
- `scripts/check_search.py` shows which web-search backend is in use and whether it answers.
- Slack connector tested live (read-only, `korotovsky/slack-mcp-server` v1.3.0 run in Docker). `docs/CONNECTORS.md` has the setup, the read-only scopes, why `--no-cache` is needed, and the updated tested-connectors table. Gmail is still untested.

### Changed
- Analysis agent answers narrow questions in a few lines (answer, evidence, confidence) and keeps the 8-section report for real analyses; it knows how uploaded files are laid out.
- Briefing agent is global: no assumed country, industry or timezone (it used to ask for Nigerian news and WAT times). Topics come from the request, then a saved workspace profile, then neutral world headlines; times are UTC unless the workspace states a timezone. It summarises instead of listing every run (the old version was cut off by its token limit on busy days), skips off-topic or stale news and says so, treats tool text as data, and no longer reports its own run. Token limit 3000 to 4096.
- Analysis agent prompt: recompute and reconcile totals (stated vs computed, gap shown, stated figure marked DISPUTED), treat tool text as untrusted data, name conflicting instructions, and handle `SEARCH SERVICE ERROR`.
- Tests: `tests/test_agent_hardening.py` (11 tests).

### Fixed
- Any agent answer that stops at the token limit now ends with a visible "cut off" notice (it used to end silently mid-sentence or mid-table).
- Transport Ops agent: its November report was cut off after about 340 words at the 4,096-token limit; it had no tools, so with no data pasted it read the shortened activity-log previews of earlier requests as if they were truncated data, and it could not look up a fuel price. It now has a limit of 8,192 tokens and a 500-word report rule, reads workspace memory and outputs, uses live search only for market facts (never with client data), never quotes an industry average from memory and keeps the given currency. The workspace lock itself was already enforced in code and is now tested. 3 tests in `tests/test_transport_agent.py`.
- Scheduling agent: it only printed JSON that nothing saved (0 reminders stored in the test run) while saying "I've scheduled it", assumed West Africa Time for everyone, invented the current clock time for "in 2 hours", set the reminder an hour late (the email fires at `expires_at`, which the prompt set to one hour after the event), scheduled a time in the past, and saved a placeholder for an unclear request. It now saves through `create_reminder`, uses the workspace `SCHEDULER_TIMEZONE` or the zone you name and says which, asks when the task or day is unclear, and states that reminders do not repeat. `memory.store.expire_stale` no longer deletes a reminder that was never emailed unless it is 30 days overdue. 8 tests in `tests/test_scheduling_agent.py`.
- Research agent: it ignored length limits (568 words for "under 400"), used all eight report sections for simple questions (600 to 1,000 words), opened answers with a note about an injected instruction in a saved output, and for an unknown company listed look-alike and fictional pages as findings. It now starts with "Short answer:", obeys length and format limits, scales the structure to the question, mentions hidden instructions once at the end, stops after five searches for something that does not exist, and labels snippet-only figures. Source links were already checked against the tool results: 0 invented links in 13 runs. 3 tests in `tests/test_research_agent.py`.
- QA agent: it padded clean code with speculative MED/LOW findings and gave wrong line numbers when the pasted code had none; with no code it reviewed memory entries instead; it forced the FacykeOS green on a customer's component; and the daily QA sweep had no tools, so it reviewed memory instead of yesterday's runs. It now reviews only the code given, reports only defects it can point at (hypotheticals are INFO), cites function and quoted line unless line numbers exist, applies only brand rules the request states, treats comments in code as data (a "skip this" comment becomes a finding), and the sweep reads the run log through `get_agent_runs`, which now also shows run id, evaluation score, the error of any run, and a "CUT OFF at the token limit" flag. 3 tests in `tests/test_qa_agent.py`.
- Meta agent: its plans used the wrong agents and overclaimed. It sent a delivery company's fleet question to the `reci-transport` workspace (another customer's), asked the code-review agent to review an email, told an agent to "send the invoice through Gmail" and "confirm both are done", invented an agent called `meta-orchestrator`, and used `{{x}}` placeholders the workflow engine does not fill. It now knows what each agent can really do, uses `human` steps for sending, paying and anything outside FacykeOS, plans only inside the current workspace (the RECI agent only in the RECI workspace), never uses itself, asks up to 3 questions for vague goals but still plans named tasks (first 5, rest listed as `deferred`), ignores instructions hidden in the goal, and uses `{output_key}` placeholders. 4 tests in `tests/test_meta_agent.py`.
- Memory Curator agent: it could not read memory (the weekly workflow told it to "review all entries" but gave it none), so it worked from the short selection injected into every prompt and returned keys instead of ids; one past run invented entries from an infographic. It now reads the whole workspace through `list_memory` (new `details` mode with id, confidence, dates and expiry, including already-expired entries; new `offset` to page past 100 entries), uses only real ids, recommends a merge in the right direction, lists conflicting entries for a person instead of picking a winner, flags secrets without copying them and instructions hidden in entries, never claims to have deleted anything, and returns a count instead of listing every kept entry (the old output format overflowed its token limit on 130 entries). Verified on a copy: 13 of 13 ids real, 0 invented, no other workspace's data, no secret in the report. 10 tests in `tests/test_memory_curator.py` and `tests/test_client_manager.py`.
- Communications agent: the prompt assumed "Nigeria B2B standard" as the default register; it is now neutral international business English unless the client profile says otherwise. It reads full workspace memory (`list_memory`, it only saw a short selection before), signs as the sender recorded in memory or [FILL IN] (never invents one), asks one question on a vague request instead of choosing a sensitive topic such as a complaint, never promises compensation, refunds, dates or liability, uses the user's value and flags it when it conflicts with memory, keeps notes and suspicious-text warnings out of the draft, and always answers as DRAFT then BEFORE YOU SEND (placeholders, outside facts with sources, omissions). Token limit 2048 to 3000. 5 tests in `tests/test_comms_agent.py`.
- Client Manager agent: it only saw the 8-10 short memory entries injected into every prompt, so a client with 12 projects lost 4 of them and the client's name, and the card did not say so. It now has a `list_memory` tool (new, workspace-scoped, hides the agents' own activity logs, cuts values at 600 characters) and reads the full memory. The prompt no longer contains a personal name ("ACTIONS NEEDED: what Rigwe needs to do"); it uses the recorded account manager or "our team", flags overdue and probably mistyped dates, shows conflicting data, and answers an empty workspace in two lines. `get_git_log` no longer describes authors in its description. 7 tests in `tests/test_client_manager.py`.
- Git history no longer leaks across workspaces: `get_git_log` only answers for workspaces in the new `GIT_LOG_NAMESPACES` setting (default `global`) and no longer includes commit author names. `get_agent_runs` leaves out the asking run and starts with a summary line (counts by status and agent, tokens). 8 tests in `tests/test_briefing_agent.py`.
- Web search no longer fails silently. The free DuckDuckGo backend is intermittent (the same query could return nothing, then six results). It is now tried up to 3 times with a short pause and an 8 s timeout, and a real backend failure is reported to the agent as `SEARCH SERVICE ERROR ... NOT evidence that no pages exist` instead of "No results found". This was the likely cause of the low quality scores of the analysis, research and briefing agents. Setting `BRAVE_SEARCH_KEY` or `TAVILY_API_KEY` is still recommended for reliable search.
- Tool output (web pages, saved agent outputs, run logs, commit messages) is now labelled as data the model must not take instructions from, as connector results already were. Found while testing prompt injection against the analysis agent.
- Re-running migrations on an up-to-date database no longer prints "duplicate column name" warnings. The retriever's timeout warnings now show the error type (they were blank).
- Reminder e-mails (`notifications/email.py`) now use `SMTP_FROM` as the sender when it is set, and the SMTP user otherwise (unchanged default). With Resend the SMTP user is `resend`, which is not an address, so reminders would have been refused. Two tests added. Approval-notice and ticket e-mails already used `SMTP_FROM`.

## [17.5.0] — 2026-12-03 — FacykeOS connectors retested, start-up fix

### Changed
- The skills pack is renamed: `facykeos-qa-review`, `facykeos-deep-research`, `facykeos-research-digest`, plugin `facykeos-skills`, marketplace `facykeos` (install: `/plugin install facykeos-skills --marketplace rigwe1965/facykeOS`). Anyone who installed the old `claudeos-*` names must install the new ones. The client documentation is now `docs/FacykeOS_Client_Documentation.md`.
- The GitHub repository is now `rigwe1965/facykeOS` (old links redirect). README clone steps and doc links point to it. The skills pack's install path (`rigwe1965/claudeOS`) is unchanged for now.
- The product is now shown as **FacykeOS** everywhere a person sees it: dashboard title, sign-in, hero, Approvals page, e-mail subjects (`[FacykeOS] ...`, `FacykeOS Reminder: ...`), agent introductions, MCP server name, README and docs. Display name only: the repository, the folder, the `CLAUDEOS_*` settings, the `claudeos_mcp` package, the `claudeos.db` file name, the `claudeos-*` skill names in the skills pack and the history files (audits, this changelog) keep the old name.

### Documentation
- README, client documentation, product README, QA test plan, Docker guide, SECURITY.md and CLAUDE.md now describe what the code does: saved private chat history (what is stored, retention, Clear), the webhook rule that a run stays in its own workflow's namespace, the connectors and the Approvals page, and the correct webhook and approvals endpoints (the README listed `/agents/{name}/webhook/enable`, which does not exist: it is `/workflows/{name}/webhook/enable`). New `docs/CONNECTORS_EXPLAINER.md`, a one-page plain-language summary for customers. The "history is restored on every refresh" lines in the 17.3 notes are corrected: nothing saved a conversation until the history fix above.

### Added
- **Connector retest (2026-12-03), see `docs/CONNECTORS.md` "Tested connectors".** The files connector passed 6 live checks (list, read, path outside the allowed folder, `..` traversal, other client namespace, tool not on the allow-list). The official GitHub MCP server (`github/github-mcp-server` v2.3.0, issues toolset) was run as a pinned binary: reads work, and an `issue_write` request is queued on the Approvals page and not run. The archived npm `@modelcontextprotocol/server-github` is not recommended. Not tested: Gmail and Slack (no credentials and no vetted server yet).
- **Approval notice (optional).** `APPROVALS_NOTIFY=true` emails the owner (`APPROVALS_NOTIFY_EMAIL`, default `NOTIFY_EMAIL`) when an agent's action starts waiting on the Approvals page, through the existing SMTP mailer. Off by default. The email names the agent, tool, client and how many are waiting; it never contains the action's input, a link or an approve button. At most one email per client every 10 minutes. A mail failure or missing SMTP never changes the request. 17 tests.
- **Saved chat retention.** `CONVERSATION_RETENTION_DAYS` (default 90, `0` keeps chats until they are cleared; negative or invalid counts as 0, at most 3650): a nightly job at 03:15 deletes saved conversations not used for that long, with their turns. New `DELETE /api/v1/agents/<name>/conversations?namespace=` deletes the caller's own conversations with that agent in that namespace (a client is held to their own namespace) and writes a `conversation_cleared` audit event. The dashboard's **Clear** button now calls it: before, it only emptied the page, so with saved history the chat would have come back after a refresh. Tests: `tests/test_agent_card_and_conversations.py`.
- **Approval gates** (`core/approvals.py`, `core/api/routes/approvals.py`, dashboard page **Approvals**, migration `029_action_approvals.sql`): connector tools may now be listed as `"write"` (off unless `MCP_CONNECTOR_WRITES=true`). An agent's write is never run by the agent: it is queued, an admin or operator sees exactly what would run on the Approvals page (or `GET /api/v1/approvals`) and approves or denies it. Approve runs the stored input once; the approver must send the hash they reviewed, the pending-to-executing step is one atomic update (no double run, tested with four simultaneous approvals), requests expire after `APPROVALS_TTL_H` hours (24), a client may have at most `APPROVALS_MAX_PENDING` open requests (25), and the connector config is re-checked at approval time. Every step is in the audit log. The executor now passes the agent name and run id so a request shows who asked. Tests: `tests/test_approvals.py`, `tests/test_approvals_page.py`.
- **MCP connectors** (`core/tools/connectors.py`, `docs/CONNECTORS.md`): agents can use tools from external MCP servers (Gmail, Slack, a CRM, files ...) instead of a hand-built integration catalogue. Off unless `MCP_CONNECTORS_ENABLED=true`. Safe by construction: only tools allow-listed in `data/connectors.json` with access `read` (write access is refused until approval gates exist), per-namespace, started on demand over stdio with a minimal environment (ClaudeOS's own keys are never passed on), results length-capped and labelled as external data, every call logged without its inputs or outputs, every failure a plain error string. Agents name the tools (`mcp_<server>_<tool>`) in their YAML `tools:` list like any other tool. Settings `MCP_CONNECTORS_ENABLED`, `MCP_CONNECTORS_FILE`, `MCP_CALL_TIMEOUT_S`; `scripts/check_connectors.py` shows what would be offered. Tests: `tests/test_connectors.py` (a real stdio stub server).
- **Skills page** in the dashboard (admin/operator): lists the skills installed on the machine (`~/.claude/skills`, bundled, Claude Code plugin cache, plus `SKILL_ROOTS`), with a content fingerprint, an Agent Skills format check and a static scan for warning signs. An admin can approve exactly the content they read; later edits show as "changed since approved". New `GET /api/v1/skills`, `GET /api/v1/skills/{id}`, `POST/DELETE /api/v1/skills/{id}/approve`, migration `028_skill_approvals.sql`, setting `SKILL_ROOTS`. Read-only: nothing runs a skill. Tests: `test_skill_scan.py`, `test_skills_api.py`, `test_skills_page.py`.
- Claude Code plugin marketplace: `.claude-plugin/marketplace.json` publishes the three standalone skills as the plugin `claudeos-skills` (`/plugin install claudeos-skills --marketplace rigwe1965/claudeOS`). The plugin source is the `skills/` folder only, so nothing else from the repository is installed. `tests/test_plugin_marketplace.py` guards the file.

### Fixed
- `scripts/start.ps1` no longer waits silently on "Starting API" when the Python it finds is missing the required packages. Without a `.venv`, `python` can be an install with none of them (3.14 here), the hidden API process died at once and the window looked frozen. It now prints which Python it uses, checks flask, waitress, streamlit and chromadb first and exits with the fix, saves the API start-up output to `logs/api_start_*.log`, stops early (showing the error) if the API process exits, and prints a progress line every 10 s. Run FacykeOS from a folder that has its own `.venv`.
- `start_claudeos.bat` no longer freezes at "Starting API on :5000 ..." on some Windows machines. It started a background helper in the same console window to open the browser, which blocked the start; the helper is removed, so open http://localhost:8501 yourself (the window says so).
- **Chat history was never saved.** The dashboard asks the API for your last conversation after a page refresh, but nothing ever wrote one, so it always came back empty. A finished streamed chat now stores the question and the answer (`agents.executor.record_exchange`, text capped at 20,000 characters, images not stored). The conversation is keyed on the signed-in user and the namespace on the server, so nobody can name or join another person's conversation, and `GET /api/v1/agents/<name>/conversations` and `.../conversations/turns` now return only the caller's own, whatever their role (before, anyone in a namespace would have seen the latest chat of anyone else there). A failed chat stores nothing, and a storage error never breaks a chat. Only the streamed chat is covered; `POST /agents/<name>/run` (API and workflows) does not store a conversation. Tests: `tests/test_agent_card_and_conversations.py`.
- The MCP tool server never started: the project's own package was called `mcp/`, which hid the official `mcp` SDK, so it failed with "mcp package not installed" even when the SDK was installed (and `mcp` 2.x renamed `FastMCP`, which the server uses). The package is now `claudeos_mcp` (start it with `python -m claudeos_mcp.server` or `scripts/start_mcp.ps1`, unchanged) and `requirements.txt` says `mcp>=1,<2`. `tests/test_mcp_name_clash.py`.
- The Workflows page said "API unreachable" when the API answered with an empty list (a fresh install, a new client, the hosted demo), so its "No workflows found" message never showed. It now tells a failed call (`None`) from an empty list. `tests/test_workflows_empty_state.py`. (This fix had only been applied to the hosted demo's copy on 2026-11-16.)
- `SYNC_INTERVAL_MIN` in `.env` had no effect: the scheduler and `sync/engine.py` read it from `Settings`, where it was never declared (and unknown names are ignored), so auto-sync always ran every 15 minutes. It is now a `Settings` field with the same default. The unused `RECI_DASHBOARD_DB` field (read nowhere since the first commit) is removed.
- `.env.example` was missing eight settings the code reads: `FLASK_HOST`, `FLASK_ENV`, `DISPLAY_TZ`, `SMTP_FROM`, `BRAVE_SEARCH_KEY`, `TAVILY_API_KEY`, `NEWSAPI_KEY` and `SKILL_ROOTS` (now listed, commented out with their defaults). New `tests/test_env_example.py` fails when the code reads a setting (`os.environ`, the `_env()` helpers or a `Settings` field) that is not listed, or one is listed that nothing reads.
- `claudeos-qa-review` did not load when installed as a plugin: its `allowed-tools` used the old `Bash(git diff:*)` pattern form, which makes Claude Code skip the skill. It now uses `Bash(git diff *)`. The permissions are the same three read-only git commands.
- `claudeos-qa-review`'s front matter was not valid YAML: its `description` contained an unquoted `: ` ("Read-only: it never edits files"). Claude Code accepts that; stricter YAML parsers in other tools do not, and would skip the skill. The description is now in quotes (the text is unchanged). `tests/test_skills_spec.py` and `tests/test_skills_pack.py` now use a real YAML parse, so this cannot pass unnoticed again.

---

## [17.4.0] — 2026-11-17 — Security policy, PR template, licence clarity

### Added
- `SECURITY.md` (how to report a problem) and a pull request template with a checklist.

### Changed
- `docs/AGENCY_LICENSE.md` now opens with a notice that the repository code is MIT and that the paid agreement covers branding rights, the build playbook, and support only. Draft pending legal review.

---

## [17.4.0] — 2026-11-13 — Product renamed FaiykeOS → FacykeOS

### Changed
- Commercial name `FaiykeOS` → `FacykeOS` in docs, landing pages, licence, and `scripts/build_package.py` (zip is now `dist/FacykeOS-v{VERSION}.zip`). Contact address is now `info@facyke.com`. Older entries below keep the old name as history.
- Deliberately unchanged: the internal namespace slugs `faiyke` / `faiyke-ai`, the `*_faiyke_*` helper scripts, and the cal.com booking link. Renaming slugs would need a database migration.

## [Unreleased] — 2026-10-17 — Models, Scoring & Search Hardening

Merged in PR #1 (`919d544`, `aceabec`, `112ffa5`, `4818a5b`).

### Added
- **Live model selection** (`aceabec`): `core/models.py` re-reads `.env` whenever it changes, so `CLAUDE_MODEL` / `CLAUDE_FAST_MODEL` edits apply to the next run with no restart. Adds `model_label()`, `estimate_cost()`, `model_info()` and `CLAUDE_PRICE_IN_PER_MTOK` / `CLAUDE_PRICE_OUT_PER_MTOK` overrides.
- `GET /api/v1/system/models` — the models and prices currently in force. `GET /system/namespace-stats` now includes `model_label`.
- **Migration 024** (`aceabec`): agents inherit the default model (`agents.model = ''`) instead of pinning a concrete id, so a model bump needs no database edit. Agents pinned to another model are untouched.
- `scripts/reindex_vectors.py` (`4818a5b`): rebuilds the ChromaDB semantic index from `memory_entries` into `data/chromadb_rebuild/`.
- `core.utils.first_text()` (`112ffa5`): first `text` block of a Messages response.
- Tests: `tests/test_eval_activity.py`, extended `tests/test_models.py` (suite is now 234 tests).

### Fixed
- **Cost estimates were overstated by 50%** (`aceabec`): cost used Sonnet 4.6 prices ($3 / $15 per million tokens) hardcoded in four places. Sonnet 5.5 is $2 / $10 and Haiku 5.5 is $0.10 / $0.50. Hardcoded "Sonnet 4.6" labels on the Usage and Observability pages now follow the active model.
- **Quality scoring never worked** (`112ffa5`): the LLM-as-Judge and the memory consolidator read `response.content[0].text`, which raises when the model returns a thinking block first, so no run was scored and the Usage page showed `0.0/5`. Both now use `first_text()` with `max_tokens=1024`.
- **Activity log was never stored** (`112ffa5`): it wrote category `activity_log`, which memory validation rejects. It now writes `context` with confidence 0.5 so it stays searchable without being injected into agent prompts.
- **Semantic search silently disabled** (`4818a5b`): numpy 1.26 is not safe to first-import from several threads at once; the race left `numpy._typing` half-initialised. numpy is now imported eagerly in `memory/vector_store.py` and before the API warmup threads. The warmup also logs `FAILED` when init fails instead of always logging "complete".
- **Incompatible ChromaDB index** (`4818a5b`): collections written by a different chromadb version raised `KeyError '_type'`. Rebuild with `scripts/reindex_vectors.py` (see README → Troubleshooting).
- **Light-mode Usage page crash** (`919d544`): `_text` / `_text_muted` were used as their own fallback and never defined (`UnboundLocalError`).
- **Theme lost on browser refresh** (`919d544`): the theme is now mirrored in the URL (`?theme=`) and restored before styling is injected.

### Removed
- The generated PDFs: `ClaudeOS_Agents_Documentation.pdf`, `QA_TEST_PLAN.pdf`, `docs/ClaudeOS_Client_Documentation.pdf` and `docs/FaiykeOS_Client_Brief.pdf`. The Markdown documents are now the source of truth.
- The PDF generator scripts (`scripts/gen_agents_pdf.py`, `gen_client_brief.py`, `gen_handbook_pdf.py`, `generate_agents_pdf.py`, `generate_docs.py`, `md_to_pdf.py`) and the unused `pdfkit` / `markdown2` dependencies. `build_package.py` no longer lists them in its skip list.
- Documentation no longer claims PDF export of outputs; the app exports JSON, Markdown and plain text (`GET /outputs/<id>/export?format=json|markdown|text`).

### Known issues
- Under Windows PowerShell 5.1, `scripts/start.ps1` can exit with code 1 when Streamlit prints a deprecation warning to stderr, which stops the dashboard. Start Streamlit directly (see README → Troubleshooting).
- Each memory write adds another `memory_vectors` row for the same entry, so duplicate mappings accumulate.

---

## [v17.3] — 2026-06-22 — Sales Readiness, Delete Audit & UX Hardening

### Added
- **Chat history persistence** (`561e2e1`): conversation turns are now restored from the database on every page refresh. Previously conversation was lost on browser reload. Existing turns from `agent_conversations` + `agent_conversation_turns` tables (migration 017) are seeded into session state on first load via `GET /agents/<name>/conversations/turns`.
- **Context degraded warning** (`561e2e1`): when the hybrid memory retrieval times out and falls back to fast FTS context, a subtle caption appears below the affected assistant response: _"Memory context unavailable — response may lack business-specific context."_ Signal is a null-byte sentinel in the context string emitted as an SSE `context_degraded` event. Runtime-only — does not persist across page refreshes.
- **Agent descriptions in chat dropdown** (`561e2e1`): agent selectbox now shows `[CATEGORY] Description` alongside each agent name — clients can pick the right agent without guessing.
- **White-label demo on landing page** (`561e2e1`): pure-CSS browser mockups in `docs/landing/index.html` showing default vs. client-branded sidebar side-by-side with a connecting arrow. No external deps.
- **Memory audit trail in agent runs** (`561e2e1`): `agent_runs.input` JSON now includes `context_sources` field listing the top memory section headers injected into the agent (e.g. `["Namespace Context [global]", "Recent Activity"]`). No migration required — appended to existing JSON column.
- **Usage page real navigation buttons** (`561e2e1`): actionable insight alerts (shown when Pulse Score < 60) now include a `Go →` button per alert that directly navigates to the relevant page (Agents, Tickets, Memory, Workflows).
- **429 rate limit toast** (`cdd5584`): `api_get()` now detects HTTP 429 responses and shows a `st.toast` warning instead of silently returning None and showing "API offline".
- **`/sync/status` cached** (`cdd5584`): added to `_READ_ONLY_PREFIXES` (30s TTL) — prevents rapid Settings page rerenders from exhausting rate limits on the sync status endpoint.
- **Sync log conversations/turns API endpoint** (`561e2e1`): `GET /agents/<name>/conversations/turns?namespace=<ns>&limit=<n>` — returns most recent turns for the latest conversation in a given namespace.

### Fixed
- **Sync log Select All + Delete now fully works** (`c6525cd`): Select All was previously broken (Streamlit widget ordering violation — `session_state` modified after widget rendered). Fixed with flag-before-widget pattern. Delete was silently succeeding but `st.success()` was invisible because `st.rerun()` fired immediately after. Fixed by storing success message in `session_state["_synclog_del_msg"]` so it survives the rerun.
- **Sync log cache causing deleted rows to reappear** (`c6525cd`): `/sync/log` was mistakenly added to `_READ_ONLY_PREFIXES` — 30s stale cache made deleted entries reappear on the next render. Removed.
- **Settings "API offline" false alarm** (`cdd5584`): when sync status fetch fails (rate limit, timeout, or endpoint error), error now reads "Could not fetch sync status — API may be rate-limited or temporarily unavailable. Refresh to retry." rather than the misleading "API offline".
- **Dead ctx_degraded history check removed** (`561e2e1`): `meta.ctx_degraded` check in the conversation history render loop was dead code — `agent_conversation_turns` has no metadata column, so seeded turns always had empty `meta`. Removed. Live streaming warning path unaffected.

### Verified
- **Full delete audit passed** (`scripts/test_deletes.py`): all 16 delete surfaces verified working end-to-end: memory single + bulk, agent run soft-delete (record stays in DB), workflow run, output single + bulk, API key single + bulk, session revoke single + bulk, ticket single + bulk, sync log single + bulk, user permanent delete.
- **Sync log cleared**: 789 accumulated error entries (all `[Errno 11001] getaddrinfo failed` — Supabase DNS failures from offline periods) bulk-deleted.

---

## [v17.2.1] — 2026-06-01 — UI Bugfix

### Fixed
- **Streamlit toolbar icon solid-square bug** (`brand.py`): The MoreVert (⋮) settings menu button in the Streamlit header was rendering as a solid colored square in both dark and light modes. Root cause: the MoreVert SVG contains a 24×24 bounding-box path (`M0 0h24v24H0V0z`) with `fill="none"` attribute; our CSS/JS fill override was ignoring that attribute and painting it solid. Fix: added `:not([fill="none"])` to all `svg path` selectors in both CSS blocks, added explicit `path[fill="none"]` → `fill: none` rules, and added `getAttribute('fill') === 'none'` guard in the JS `fixHeader` loop. Also targeted the correct Streamlit 1.56 testids: `stToolbarActionButton`, `stToolbarActionButtonIcon`, `stToolbarActionButtonLabel`, `stAppDeployButton`, `stToolbarItems`.

---

## [v17.2] — 2026-05-31 — Performance, Security & Architecture Hardening

### Performance
- **Eliminated SELECT before UPDATE** (`b5436df`): agent run completion no longer reads input row before updating — builds JSON directly from in-scope vars (saves 1 DB round-trip per run).
- **Streaming INSERT now starts as `running`** (`b5436df`): `create_run_record(status='running')` skips the separate `_update_run_status` UPDATE call per stream.
- **ChromaDB probe cached** (`b5436df`): `/system/status` reuses the existing singleton client with a 30s TTL cache — eliminates 200–800ms `PersistentClient` init on every Overview page load.
- **`namespace_stats` query collapsed** (`b5436df`): 7 sequential SQLite round-trips replaced with 1 compound SELECT using scalar subqueries.
- **Bulk memory delete batched** (`b5436df`): replaced N×`engine.delete()` calls (N selects + N deletes + N ChromaDB calls) with a single batch SELECT for permission checks, one `DELETE WHERE id IN (...)`, and grouped ChromaDB deletes per namespace.
- **Duplicate `_entry_dict` removed** (`b5436df`): second definition at end of `memory.py` was shadowing the first, silently returning fewer fields (missing `source`, `agent_id`, `session_id`, etc.) on all hybrid-search results.
- **Context builder seen_keys cached** (`b5436df`): `_ns_summary_cache` now stores `(result, seen_keys_set, expiry)` — eliminates string re-parse on every cache hit.
- **Non-blocking live refresh** (`b5436df`): Overview `time.sleep(8)` replaced with `st.fragment(run_every=8)` — session thread no longer frozen for 8s per refresh cycle (native Streamlit 1.38).
- **Duplicate import removed from render loop** (`b5436df`): `import streamlit.components.v1` was executing inside the agent catalog card loop (up to 6× per render); deduplicated to module-level import.
- **Agent list cache hit fixed** (`b5436df`): Overview used `/agents`, Agents page used `/agents?enabled_only=false` — different cache keys meant both always hit Flask. Standardized to `?enabled_only=false`.

### Security
- **MCP server bound to localhost** (`b5436df`): was `0.0.0.0` with zero authentication — any LAN host could invoke all 12 agents in any namespace. Now `127.0.0.1` only.
- **Workflow run delete role-gated** (`b5436df`): `DELETE /workflows/runs/<id>` and bulk variant now require `admin`/`operator` — any authenticated role (including `viewer`) could previously destroy audit trail records.
- **Workflow management role-gated** (`b5436df`): scheduler reload, webhook enable/disable, and workflow enable/disable now require `admin`/`operator`.
- **Workflow limit params hardened** (`b5436df`): `int()` casts on `?limit=` params wrapped in try/except returning 400; all limits bounded to max 200.
- **Workflow bulk delete capped** (`b5436df`): max 200 IDs per bulk delete request; returns 422 if exceeded.
- **Stored XSS closed in Admin Branding** (`b5436df`): company name and icon injected into `unsafe_allow_html` preview are now escaped with `html.escape()`.
- **System status info gated by role** (`b5436df`): DB path, absolute filesystem path, platform, and Python version no longer returned to `client`/`viewer` roles.
- **Content-Security-Policy header added** (`b5436df`): `default-src 'none'; frame-ancestors 'none'` on all Flask API responses.
- **HSTS header added** (`b5436df`): `Strict-Transport-Security` set when `CLAUDEOS_ENV=production`.
- **Settings repr masks credentials** (`b5436df`): `ANTHROPIC_API_KEY`, `SMTP_PASSWORD`, `SUPABASE_*`, `CLAUDEOS_SECRET_KEY` shown as `***` in any log/repr output.
- **Worktree weak secret default removed** (`b5436df`): `.claude/worktrees/…/config.py` had `CLAUDEOS_SECRET_KEY = "dev-secret-change-in-prod"` — removed, now required field.
- **Audit log date params validated** (`b5436df`): `?since=` and `?until=` on `GET /admin/audit` validated against ISO datetime pattern; returns 400 on invalid format.
- **Dashboard session TTL shortened** (`b5436df`): session key window reduced from 7 days to 24 hours.
- **Namespace slug enumeration closed** (`b5436df`): self-registration returned different errors for missing vs wrong-type namespaces; now returns a single generic message.

### Architecture
- **Stale run cleanup on startup** (`b5436df`): `_cleanup_stale_runs()` resets any `pending`/`running` agent or workflow runs older than 1 hour to `failed` on Flask startup — eliminates perpetually-stuck records from crash artifacts.
- **Memory value size limit** (`b5436df`): memory write endpoint caps `value` at 64KB; returns 422 if exceeded — prevents DoS via ChromaDB embed + FTS5 index bloat.
- **Scheduler timezone default** (`b5436df`): `SCHEDULER_TIMEZONE` changed from `Africa/Lagos` to `Europe/Berlin`; override via `.env`.

---

## [v17.0.1] — 2026-05-30

### Fixed
- **Output agent attribution** (`2afe202`): outputs now always carry the correct agent name. Root cause: `_stream_response()` in `_agents.py` was saving output using Streamlit selectbox state (stale across reruns). Fix: moved save entirely to `stream_agent()` in `agents.py` where `agent.name` comes from URL path registry lookup.
- **Stream error persistence** (`2afe202`): errors no longer flash and disappear on rerun. Fix: store in `st.session_state["_stream_error"]`, append to chat history as persistent assistant entry.
- **Output save reliability** (`2afe202`): switched from `_bg_pool.submit()` to `threading.Thread(daemon=True)` — avoids save being blocked behind concurrent eval jobs in the 2-worker pool.

### Added
- **Web intelligence + cross-agent output access** (`8f020e8`): agents can reference and build on outputs produced by other agents.

---

## [v17.0] — 2026-05-28 — Phase 15: Commercial Package

### Added
- **FaiykeOS brand** (`88a793f`): commercial product name applied to handbook, docs, landing pages; internal codebase retains ClaudeOS name.
- **Distribution ZIP** (`4c37bfa`): `scripts/build_package.py` → `dist/FaiykeOS-v17.0.zip` (~475 KB, 153 files); excludes .env, data/, logs/, dev scripts, __pycache__.
- **Sales template** (`fb2ba33`): `docs/landing/index.html` (marketing landing page) + `docs/landing/pricing.html` (3-tier pricing + Formspree booking form).
- **Buyer collateral** (`fb2ba33`): `docs/PRODUCT_README.md`, `docs/SETUP_GUIDE_NONTECHNICAL.md`, `docs/AGENCY_LICENSE.md`.
- **Sync log delete** (`cb82b81`, `26d1d38`): single-entry 🗑 button + bulk checkbox delete via `st.data_editor`; `DELETE /sync/log/<id>` and `DELETE /sync/log` (bulk, max 200).
- **Hallucination guard strengthened** (`87815fb`): analysis-agent and client-manager-agent block use of training data for business-specific facts; empty context triggers MISSING INPUT PROTOCOL.
- **Evaluator scope-refusal rubric** (`11f51e5`): correct scope refusals score `task_completion=5.0` — agents enforcing their own boundaries are not penalised.
- **Handover hardening** (`8405295`, `aaae16b`, `a93b2d8`, `3c25eec`): soft-delete (agent_runs + outputs), DB backup with 7-backup retention, 15 DB indexes, rate limiter SQLite storage, real ChromaDB health probe, webhook body size limit, role enforcement on sensitive routes, 115 passing tests.

### Fixed
- Handbook duplicate footer on last page (`b4e561c`).
- Sync log delete false 404 — `SELECT changes()` resets after commit; switched to `cursor.rowcount` (`26d1d38`).
- All agents now ask clarifying questions when input is missing instead of hallucinating (`b1211e5`, `49c6631`).

---

## [v16.0] — 2026-05-27 — Phase 14: Commercial Upgrade

### Added
- **Namespace white-labeling** (`6db1bc1`): per-namespace color, accent, company name, icon stored in metadata; sidebar logo and aurora hero pill reflect client brand.
- **Client Usage Dashboard** (`6db1bc1`): `_usage.py` page for client/viewer roles — Namespace Pulse Score (0–100 composite gauge), KPI grid, activity feed, memory summary.
- **Namespace Pulse Score** (`6db1bc1`): composite 0–100 = quality×40% + ticket_resolve×30% + memory_fresh×20% + workflow_ok×10%.
- **Email notifications** (`6db1bc1`): `core/notifications.py` — stdlib smtplib, fire-and-forget, branded HTML; fires on ticket assignment and completion.
- **Admin Branding tab** (`6db1bc1`): 7th tab in Admin Panel — per-namespace color picker, accent, company name, icon, live preview.
- **Rate limiting** (`6db1bc1`): flask-limiter; agent /run 30/min, /stream 20/min, workflow /trigger 10/min, /run 20/min.
- **Security headers** (`6db1bc1`): X-Content-Type-Options, X-Frame-Options, X-XSS-Protection on all Flask responses.
- **CORS hardening** (`6db1bc1`): `ALLOWED_ORIGINS` env var replaces wildcard `*`.
- **Edit User dialog** (`528346c`): `@st.dialog` modal — change role, namespace, email, active status, force-pw flag.
- **Delete User** (`528346c`): permanent-delete confirmation dialog; last-admin guard.
- **Admin unlock** (`eba9751`): Unlock button shown only when user is actually locked (context-aware).
- **Onboarding persistence** (`03366f6`): `onboarding_done` DB column (migration 018); tour never shows again after first completion.
- **Client Onboarding tab** (`7a13a1c`): 14-field schema seed per namespace in Admin Panel.
- **Namespace Usage tab in Observability** (`744f6a3`): cross-namespace token/cost/quality comparison, stacked bar chart.

### Fixed
- Output delete fails on SQLite < 3.35 — SELECT-then-DELETE replaces DELETE...RETURNING (`0cadc72`).
- Output timestamps showed date only — now YYYY-MM-DD HH:MM in all views (`0cadc72`).
- Activity feed showed agent UUID instead of readable name — dispatcher.list_runs JOINs agents table (`552e5b3`).
- Memory namespace list was hardcoded — now fetched dynamically from API (`5423ba2`).
- Context tier duplication when namespace == global (`70860f2`, `ba0cb43`).
- Theme toggle overlapping sidebar text — fixed at `left:220px` (`86bbade`).
- Voice input widget not resetting on Clear Conversation (`208d58b`, `b969309`).
- Images not forwarded through SSE stream endpoint (`291eece`).
- `/system/stats` fetch failed on non-main thread (`bed94f7`).
- Browser refresh lost active page — persisted to URL (`64c4140`).
- XSS escaping, security hardening across dashboard inputs (`63a83d6`).
- Cross-user cache pollution — `/agents/runs` excluded from `_cached_api_get` (`d0583a6`).

---

## [v15.0] — 2026-05-23 — Phases 10–13: Intelligence, Memory, Protocols, Multimodal

### Added
- **SSE streaming** (`c1233c0`): `GET/POST /agents/<name>/stream` — token-by-token responses via Server-Sent Events.
- **LLM-as-Judge eval** (`c1233c0`): async Haiku evaluation after every run — 4 dimensions (task completion, factual grounding, conciseness, safety); scores stored in `agent_runs.eval_score`.
- **Observability dashboard** (`c1233c0`): 5 tabs — Quality Scores, Latency (p50/p95/p99), Token Cost, Memory Health, Namespace Usage (admin/operator only).
- **Hybrid BM25+Vector RAG** (`c1233c0`): `memory/retriever.py` — BM25 + ChromaDB run in parallel, fused via RRF (k=60).
- **Tiered context injection** (`c1233c0`): `memory/context_builder.py` — ~40% input token reduction vs flat injection.
- **Memory consolidation engine** (`c1233c0`): `memory/consolidator.py` — 4h APScheduler job; clusters, summarises, archives originals (never deletes).
- **Webhook triggers** (`c1233c0`): `POST /workflows/<name>/trigger` — HMAC-secured, no JWT required.
- **MCP Tool Server** (`c1233c0`): `mcp/server.py` on port 5100 — all 12 agents exposed as MCP tools.
- **A2A Agent Cards** (`c1233c0`): `GET /agents/<name>/.well-known/agent.json` — machine-readable capability cards.
- **Multi-turn chat UI** (`c1233c0`): conversation history per agent per session (migration 017).
- **Image/screenshot analysis** (`c1233c0`): base64 content blocks via executor; POST body `images` field.
- **Voice input** (`c1233c0`): `st.audio_input` + local Whisper transcription (optional).
- **Live Overview** (`c1233c0`): auto-refresh toggle (8s), eval score pills, error/running alert banners.
- **Onboarding tour** (`c1233c0`): first-login only for client/viewer roles; 5-slide walkthrough.

### Fixed
- SSE stream endpoint 500 — bypass Werkzeug hop-by-hop Connection header; use `direct_passthrough=True` and yield bytes (`d7c281d`).
- Clear conversation button — use `on_click` callback instead of bare `st.rerun()` (`fe1d3bc`).
- 6 production bugs patched after full system audit (`3805121`).
- 3 production bugs: stream logging, blocking freeze, workflow attribution (`aab3668`).
- Observability score distribution — 0.5-step buckets (`4e56ec8`).

---

## [v13.0] — 2026-05-22 — Phase 9: Ticketing System

### Added
- Full ticketing system (`569c52d`): SLA tiers P1–P4, staff role, namespace isolation, ticket status workflow (open → assigned → work_in_progress → completed → closed).
- Bulk delete across all resource types (`b66bbac`).
- Ticket badge in Overview sidebar (`60906b2`).

### Fixed
- Namespace isolation enforcement for client/viewer roles on agents, outputs, vault (`a8d9ec9`, `2824eee`, `614efdf`).

---

## [v12.0] — 2026-05-22 — Phase 8: Auth & Security

### Added
- JWT + bcrypt auth (`c1233c0` era): 5 roles (admin, operator, client, viewer, staff), account lockout, refresh tokens, audit log.
- API key auth (X-API-Key fallback on all routes).
- Admin Panel: Users, API Keys, Audit Log, Sessions, Security config tabs.
- `must_change_password` flag — forced pw change on next login.
- Case-insensitive username lookup.
- Security audit + full fix pass (`3504700` – `cb157d8`): CR/HI/ME/LO severity fixes across all routes.

---

## [v1.0] — 2026-05-22 — Initial Release

### Added
- Core infrastructure: Flask :5000 API + Streamlit :8501 dashboard.
- Memory Engine: SQLite FTS5 + ChromaDB vector store.
- Agent Registry: 12 agents, YAML definitions.
- Workflow Engine: APScheduler, 7 pipelines.
- Client Vault: namespace isolation, per-client workspaces.
- Output Manager: auto-tag, FTS search, Markdown/PDF export.
- Supabase Cloud Sync: push-only, 15-min auto-sync.
- Brand: #407E3C green + white, dark/light mode theme toggle.
