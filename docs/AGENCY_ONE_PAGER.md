# FacykeOS for agencies

**Run AI agents for several clients on your own server. Keep each client's data separate. Show what the agents did.**

Open source (MIT) · self-hosted · you bring your own Anthropic API key, no markup

---

## The problem
You deliver AI for more than one client. You need to keep one client's data and prompts away from another's, control who sees what, notice when an agent's output gets worse, and show clients what they got for their money.

## What FacykeOS does today
| | |
|---|---|
| **Separate clients** | Each client gets its own namespace: own memory, files, users, agents and branding. Enforced on the server and covered by automated tests. |
| **Roles** | Admin, operator, client, viewer and staff roles. Clients see only their own namespace. |
| **Agents and workflows** | 12 ready agent definitions (YAML, customisable) and 7 workflow pipelines, scheduled or triggered by webhook. |
| **Memory** | Long-term memory per client with keyword and semantic search; old notes are summarised, not deleted. |
| **Quality and cost tracking** | Every run is logged and scored by a second model; the dashboard shows quality trends, latency and cost per agent. |
| **Audit log** | Who did what, and when. |
| **Tickets and outputs** | Staff tickets and a library of saved outputs per client. |
| **Open standards** | MCP server and A2A agent cards, so other tools can call your agents. |
| **Your infrastructure** | Runs on a small Linux or Windows server (Docker image included). Data stays with you. |
| **Build playbook** | `SKILL.md` automates setting up a new branded client deployment. |

## Honest limits today
- Uses **Claude models only**. Other providers are on the list; tell us if you need one.
- Few built-in integrations. Connections to email, calendars, CRMs and chat tools are planned through MCP.
- **Client reports** exist (off by default): a weekly or monthly plain summary of the work done for each client, which a person approves before it is emailed. It lists work done (tasks, deliverables, routines), not money saved or hours won back: a true proof-of-value measure is not built, and design partners decide what it should show.
- The dashboard is built with Streamlit: functional, not yet a polished white-label portal.
- No customers or case studies yet. That is why we are looking for design partners.

## Pricing (proposal, to be tested)
| Plan | Price | For |
|---|---|---|
| Developer | **Free**, MIT code on GitHub | Technical teams who self-install; community support |
| Agency Partner | **€49/month**, includes 5 active clients, +€9 per extra active client (or €490/year) | Agencies: priority support, maintained build playbook, upgrade notes, agent packs |
| Business (done-for-you) | **€790** setup + optional €79/month support | A business that wants it running without touching a terminal |

The first 3 design partners join a six-week paid pilot (EUR 790 fixed, set up together on one real client, with Agency Partner included for the six weeks). Model API costs go straight to Anthropic.

## How to start
1. A 20-minute call: tell us how you run AI for clients today.
2. See a demo with sample data (never real client data).
3. Optional: become a design partner in a six-week paid pilot on one real client.

**Contact:** info@facyke.com · Source: https://github.com/rigwe1965/facykeOS
