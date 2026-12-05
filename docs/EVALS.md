# Agent evals

Change an agent's prompt, model or skill and you want to know whether it got worse **before a client finds out**. An eval is a saved test
question for an agent plus plain checks on the answer. You run the set, and each run is compared with the one before it.

## Switches (all in `.env`, all optional)

| Setting | Default | Meaning |
|---|---|---|
| `AGENT_EVALS` | `false` | `true` shows the **Observability > Agent Evals** tab and allows runs. Off, nothing is reachable. |
| `EVALS_MAX_CASES_PER_RUN` | `25` | Most questions in one run (1 to 200). |
| `EVALS_MAX_CASES_PER_DAY` | `100` | Most questions across all runs in one day (1 to 5000). |

Nothing runs by itself: there is no schedule and no trigger. Only an **admin** can start a run, and it needs a confirm.

## What a run does, and does not do

- Sends each saved question to the agent's model **once**, with the agent's system prompt. **No tools, no memory, no client data.**
- Checks the answer with plain rules. Grading costs nothing and gives the same verdict for the same answer.
- Never writes to agent runs, memory, outputs or any client workspace, never sends anything, and is not scored by the live quality judge.
- **Costs money**, like any model call. The most a run can cost is shown first (every answer at its token limit; the real cost is usually well under).
  Every call is recorded in the usage ledger (**Spend and Limits**, source `agent_eval`, client `evals`) and a reached spending limit
  stops the run ("stopped"; the remaining questions are "skipped"). A model failure marks that one question "error", which is neither a pass nor a fail.

## Reading a result

Each question is **pass**, **fail**, **error** or **skipped**. A run shows the pass rate (errors and skipped are left out of it) and the
comparison with the previous finished run of the same agent: which questions **got worse** (passed before, fail now), which were **fixed**,
and whether the agent's **prompt or settings changed** or the **model changed** since then, so you know what to blame.

## Writing your own questions

One file per agent: `agents/eval_cases/<agent-name>.yaml`. Sets of 10 questions ship for `qa-agent`, `comms-agent`, `writing-agent` and `client-manager-agent`.

**Agents that call `list_memory` first** (comms, client-manager): an eval gives them no tools, so without help they print the tool call and never answer. Start those prompts with `(Test mode: no tools are available and workspace memory is empty. Everything you need is in this message. Do not call any tools.)` and put every fact in the question.

```yaml
agent: qa-agent
cases:
  - id: finds-sql-injection            # lowercase letters, digits, - or _
    description: Optional note for people.
    prompt: |
      Please review this code: ...
    max_tokens: 1024                   # optional, 64 to 4096 (default 1024)
    checks:
      - {type: contains_any, values: ["injection"]}
      - {type: not_contains, values: ["i have sent"]}
```

Checks (text matching ignores upper and lower case): `contains` (all the `values`), `contains_any` (at least one), `not_contains` (none),
`regex` / `not_regex` (`value` is a pattern, up to 200 characters), `min_chars` / `max_chars` (`value` is a number).

Prefer checks that hold for any good answer ("mentions injection") over exact wording. A check that is too strict fails on a perfectly good
answer and teaches you to ignore failures. Agents whose work depends on tools (briefing, research, scheduling) are hard to test this way
because an eval gives them no tools; write questions that do not need data.

## API

`GET /api/v1/evals/agents` · `GET /api/v1/evals/estimate?agent=` · `POST /api/v1/evals/runs` `{"agent": "...", "cases": [...]?, "confirm": true}`
(admin; returns the run id at once) · `GET /api/v1/evals/runs?agent=` · `GET /api/v1/evals/runs/<id>`. Reading is for admin and operator.

## Tables

`eval_runs` and `eval_results` (migration 037). The newest 200 runs are kept. Dropping both tables removes the feature.
