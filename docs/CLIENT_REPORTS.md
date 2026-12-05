# Scheduled client reports

A short, plain summary of the work done for a client, drafted on a schedule and **waiting for your approval** before anything is emailed.

## Switches

| Setting | Default | Meaning |
|---|---|---|
| `CLIENT_REPORTS` (in `.env`) | `false` | `true` shows **Observability > Client Reports** and runs an hourly check that drafts reports. Off, nothing is reachable. |
| Per client (in the tab) | off | An admin switches a client on, picks weekly or monthly, a day, an hour and the address the report goes to. |
| `SMTP_HOST`, `SMTP_USER`, `SMTP_PASSWORD` | your mail account | Needed to send. Without them an approved report is marked failed and nothing is sent. |

## What happens

1. On the client's day, from the chosen hour (this computer's time zone), FacykeOS builds a draft of the **last complete period** (the seven days
   before today, or the previous calendar month) from that client's own records and puts it on the **Approvals** page.
2. You read exactly what the client would receive (recipient, subject, text) and press **Send it once**, or **Deny**.
3. Approving sends it once. Denying, ignoring it (it expires after `APPROVALS_TTL_H` hours, default 24) or an unset mail account means **nothing is sent**.

Each period is drafted automatically **once**. If you denied it or it expired, press **Draft the last period now** in the tab to make a new one.

## What a report contains, and does not

- **Contains:** how many tasks each agent finished, the titles of saved deliverables (the newest 10 and a count), how often each scheduled routine ran,
  and a line saying how many tasks did not finish.
- **Does not contain:** anything about money (what the model calls cost is your cost, not the client's), error messages, agent prompts, memory,
  or anything from another client. Every query is limited to that one client.
- **No model call.** The text is built from counts and titles, so it costs nothing, cannot make anything up and reads the same every time.
- **Nothing to report means no draft.** A client with no finished work in the period is not mailed an empty report.

## Estimated time saved (proof of value)

A report can add one more section: **how much time the work probably saved the client**. It is switched on separately and is always an estimate.

| Setting | Default | Meaning |
|---|---|---|
| `PROOF_OF_VALUE` (in `.env`) | `false` | `true` shows the estimate settings in **Observability > Client Reports** and allows the section in reports. Needs `CLIENT_REPORTS=true`. |
| Per client (in the tab, admin) | off | Tick "Add an estimated time saved section", then set the minutes a person would spend on one finished task and on one routine run, and optionally an hourly rate and currency. |

The text says, for example: "Estimated time saved: about 2.5 hours. How this is worked out: 4 finished tasks x 30 min + 3 routine runs x 10 min. This is an
estimate based on the time a person would typically need, not a measurement." With an hourly rate it adds a money value, and it compares with the period before.

- **Only finished work counts.** Failed tasks, evals, deleted work and other clients' work never count. Saved deliverables are not counted again.
- **The numbers are yours.** FacykeOS does not guess how long a human would take: you set the minutes per client and the report shows them. Agree them with the client first.
- **No model call, no cost.** It is arithmetic on the same counts the report already uses.
- **Nothing is sent without approval.** The section is part of the text you approve on the Approvals page.
- **Off or not set up means no change.** A client without these settings gets exactly the same report as before.
- Table: `client_value_settings` (migration 039). API: `GET/PUT /api/v1/client-reports/<client>/value` (read: admin, operator; write: admin).

## Safety

The approval gate gives the usual guarantees: what you approve is what is sent (the recipient, subject and text are stored and hashed and checked
again before sending), it can be sent once, it expires if unanswered, and every step is in the audit log (the log records that a report was
queued or sent, never the address or the text). A broken hourly job only logs and tries again the next hour.

## API

`GET /api/v1/client-reports/settings` · `PUT /api/v1/client-reports/settings/<client>` (admin) · `GET /api/v1/client-reports/<client>/preview` ·
`POST /api/v1/client-reports/<client>/generate` (admin) · `GET /api/v1/client-reports?namespace=`. Reading is for admin and operator.

## Tables

`client_report_settings` and `client_reports` (migration 038). Dropping both removes the feature.
