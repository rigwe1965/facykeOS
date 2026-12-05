"""Observability page — Phase 10.2: Traces, latency, quality trends.

Shows per-agent quality scores, latency percentiles, token costs,
and eval dimension breakdowns. Powered by the LLM-as-Judge eval system.
"""
from __future__ import annotations

import json
from urllib.parse import quote as _quote

import streamlit as st
from core.models import estimate_cost, model_label, price_per_mtok
from dashboard.components.brand import PRIMARY, get_theme_vars


def render(api_get, api_post, bulk_delete=None):
    st.title("Observability")
    tv = get_theme_vars()

    role = st.session_state.get("user_role", "viewer")
    user_ns = st.session_state.get("user_namespace")
    is_scoped = role in ("client", "viewer") and bool(user_ns)

    tabs = ["Quality Scores", "Latency", "Token Cost", "Memory Health"]
    if not is_scoped:
        tabs.append("Namespace Usage")
        tabs.append("Spend and Limits")
        tabs.append("Agent Evals")
        tabs.append("Client Reports")

    tab_objs = st.tabs(tabs)
    tab_quality  = tab_objs[0]
    tab_latency  = tab_objs[1]
    tab_tokens   = tab_objs[2]
    tab_memory   = tab_objs[3]
    tab_ns       = tab_objs[4] if not is_scoped else None
    tab_spend    = tab_objs[5] if not is_scoped else None
    tab_evals    = tab_objs[6] if not is_scoped else None
    tab_reports  = tab_objs[7] if not is_scoped else None

    # Fetch run data
    _runs_url = (
        f"/agents/runs?limit=100&namespace={user_ns}" if is_scoped
        else "/agents/runs?limit=100"
    )
    runs_data = api_get(_runs_url) or {}
    runs = runs_data.get("runs", [])

    with tab_quality:
        _render_quality(runs, tv)

    with tab_latency:
        _render_latency(runs, tv)

    with tab_tokens:
        _render_tokens(runs, tv)

    # Fetch /memory/namespaces once — shared by both memory health and namespace usage tabs
    _mem_data = api_get("/memory/namespaces") or {}

    with tab_memory:
        _render_memory_health(api_get, api_post, tv, _mem_data)

    if tab_ns:
        with tab_ns:
            _render_namespace_usage(runs, _mem_data, tv)

    if tab_spend:
        with tab_spend:
            _render_spend(api_get, api_post, role)
    if tab_evals:
        with tab_evals:
            _render_evals(api_get, api_post, role)
    if tab_reports:
        with tab_reports:
            _render_client_reports(api_get, api_post, role)


def _render_quality(runs: list, tv: dict) -> None:
    st.subheader("Agent Quality Scores")

    scored = [r for r in runs if r.get("eval_score") is not None]
    if not scored:
        st.info(
            "No quality scores yet. Scores appear automatically after each agent run "
            "(powered by LLM-as-Judge using Claude Haiku)."
        )
        return

    # Per-agent average scores
    from collections import defaultdict
    agent_scores: dict[str, list] = defaultdict(list)
    for r in scored:
        agent_id = (r.get("agent_id") or "unknown")[:20]
        agent_scores[agent_id].append(float(r["eval_score"]))

    st.markdown("**Average quality by agent (last 100 runs)**")
    rows = []
    for agent, scores in sorted(agent_scores.items(), key=lambda x: -sum(x[1])/len(x[1])):
        avg = sum(scores) / len(scores)
        mn = min(scores)
        mx = max(scores)
        color = "#B8901F" if avg >= 4 else ("#f59e0b" if avg >= 2.5 else "#ef4444")
        rows.append({
            "Agent": agent,
            "Avg Score": f"{avg:.2f}/5",
            "Min": f"{mn:.1f}",
            "Max": f"{mx:.1f}",
            "Runs Scored": len(scores),
        })
    st.dataframe(rows, use_container_width=True)

    # Quality alert
    low_quality = [(a, sum(s)/len(s)) for a, s in agent_scores.items() if sum(s)/len(s) < 2.5]
    if low_quality:
        for agent, avg in low_quality:
            st.warning(f"Agent **{agent}** avg quality {avg:.1f}/5 — below threshold")

    st.markdown("---")
    st.markdown("**Score distribution (0.5-step buckets)**")
    score_vals = [float(r["eval_score"]) for r in scored]
    # Fine-grained 0.5-step buckets show actual spread within each grade
    labels = ["0–0.5", "0.5–1", "1–1.5", "1.5–2", "2–2.5", "2.5–3", "3–3.5", "3.5–4", "4–4.5", "4.5–5"]
    thresholds = [0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.01]
    counts = [0] * len(labels)
    for s in score_vals:
        for i in range(len(labels)):
            if thresholds[i] <= s < thresholds[i + 1]:
                counts[i] += 1
                break
    # Color: red for low scores, amber for mid, green for high
    bar_colors = [
        "#991b1b", "#ef4444", "#ef4444", "#ef4444",
        "#f59e0b", "#f59e0b",
        "#B8901F", "#B8901F", PRIMARY, PRIMARY,
    ]

    try:
        import plotly.graph_objects as go
        fig = go.Figure(go.Bar(
            x=labels,
            y=counts,
            marker_color=bar_colors,
            text=counts,
            textposition="outside",
        ))
        fig.update_layout(
            plot_bgcolor=tv["PLOT_BG"],
            paper_bgcolor=tv["PLOT_BG"],
            font_color=tv["TEXT"],
            margin=dict(l=0, r=0, t=24, b=0),
            height=280,
            xaxis_title="Score range",
            yaxis_title="Runs",
        )
        st.plotly_chart(fig, use_container_width=True)
        # Summary stats
        if score_vals:
            avg = sum(score_vals) / len(score_vals)
            mn = min(score_vals)
            mx = max(score_vals)
            st.caption(f"n={len(score_vals)} scored runs · avg {avg:.2f} · min {mn:.2f} · max {mx:.2f}")
    except ImportError:
        for label, count in zip(labels, counts):
            if count:
                st.markdown(f"**{label}:** {count}")

    # Eval dimension breakdown
    st.markdown("---")
    st.markdown("**Average eval dimensions (last 100 scored runs)**")
    dim_totals = {"task_completion": [], "factual_grounding": [], "conciseness": [], "safety": []}
    for r in scored:
        try:
            dims = json.loads(r.get("eval_dimensions") or "{}")
            for k in dim_totals:
                if k in dims:
                    dim_totals[k].append(float(dims[k]))
        except Exception:
            pass

    dim_cols = st.columns(4)
    dim_labels = {
        "task_completion": "Task Completion",
        "factual_grounding": "Factual Grounding",
        "conciseness": "Conciseness",
        "safety": "Safety",
    }
    for i, (k, vals) in enumerate(dim_totals.items()):
        avg = sum(vals) / len(vals) if vals else 0
        dim_cols[i].metric(dim_labels[k], f"{avg:.2f}/5" if k != "safety" else f"{avg:.0%}")


def _render_latency(runs: list, tv: dict) -> None:
    st.subheader("Response Latency")
    timed = [r for r in runs if r.get("duration_ms") and r.get("status") == "done"]
    if not timed:
        st.info("No completed runs with timing data yet.")
        return

    durations = sorted([r["duration_ms"] for r in timed])
    n = len(durations)
    p50 = durations[n // 2]
    p95 = durations[int(n * 0.95)]
    p99 = durations[int(n * 0.99)] if n >= 100 else durations[-1]

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("p50 Latency", f"{p50:,}ms")
    c2.metric("p95 Latency", f"{p95:,}ms")
    c3.metric("p99 Latency", f"{p99:,}ms")
    c4.metric("Avg Latency", f"{sum(durations)//len(durations):,}ms")

    # Per-agent latency
    from collections import defaultdict
    agent_ms: dict[str, list] = defaultdict(list)
    for r in timed:
        agent_ms[(r.get("agent_id") or "?")[:16]].append(r["duration_ms"])

    st.markdown("**Avg latency by agent**")
    rows = sorted(
        [{"Agent": a, "Avg ms": f"{sum(ms)//len(ms):,}", "Runs": len(ms)}
         for a, ms in agent_ms.items()],
        key=lambda x: -int(x["Avg ms"].replace(",", "")),
    )
    st.dataframe(rows, use_container_width=True)


def _render_tokens(runs: list, tv: dict) -> None:
    st.subheader("Token Usage & Cost")
    done = [r for r in runs if r.get("status") == "done"]
    if not done:
        st.info("No completed runs yet.")
        return

    total_in = sum(r.get("tokens_in", 0) for r in done)
    total_out = sum(r.get("tokens_out", 0) for r in done)
    cost_usd = estimate_cost(total_in, total_out)

    c1, c2, c3 = st.columns(3)
    c1.metric("Input Tokens", f"{total_in:,}")
    c2.metric("Output Tokens", f"{total_out:,}")
    c3.metric("Est. Cost (USD)", f"${cost_usd:.4f}")

    # Per-agent token breakdown
    from collections import defaultdict
    agent_tokens: dict[str, dict] = defaultdict(lambda: {"in": 0, "out": 0, "runs": 0})
    for r in done:
        a = (r.get("agent_id") or "?")[:16]
        agent_tokens[a]["in"] += r.get("tokens_in", 0)
        agent_tokens[a]["out"] += r.get("tokens_out", 0)
        agent_tokens[a]["runs"] += 1

    rows = []
    for agent, t in sorted(agent_tokens.items(), key=lambda x: -(x[1]["in"] + x[1]["out"])):
        agent_cost = estimate_cost(t["in"], t["out"])
        rows.append({
            "Agent": agent,
            "Input Tokens": f"{t['in']:,}",
            "Output Tokens": f"{t['out']:,}",
            "Est. Cost": f"${agent_cost:.4f}",
            "Runs": t["runs"],
        })
    st.dataframe(rows, use_container_width=True)
    p_in, p_out = price_per_mtok()
    st.caption(f"Pricing based on Claude {model_label()} rates (${p_in:g}/M input, ${p_out:g}/M output). "
               "Actual costs may vary.")


def _render_memory_health(api_get, api_post, tv: dict, mem_data: dict | None = None) -> None:
    st.subheader("Memory System Health")

    ns_data = mem_data or {}
    namespaces = ns_data.get("namespaces", {})

    if not namespaces:
        st.info("No memory entries found.")
        return

    total_entries = sum(namespaces.values())
    c1, c2 = st.columns(2)
    c1.metric("Total Memory Entries", total_entries)
    c2.metric("Namespaces", len(namespaces))

    st.markdown("**Entries by namespace**")
    rows = [{"Namespace": ns, "Entries": cnt}
            for ns, cnt in sorted(namespaces.items(), key=lambda x: -x[1])]
    st.dataframe(rows, use_container_width=True)

    st.markdown("---")
    st.markdown("**Memory Consolidation**")
    st.markdown(
        "The consolidation engine runs every 4 hours, compressing episodic entries "
        "into semantic summaries. Archived entries are preserved, not deleted."
    )
    if st.button("Run Consolidation Now", type="primary"):
        result = api_post("/memory/consolidate", {})
        if result:
            st.success(
                f"Consolidation complete: "
                f"{result.get('clusters_found',0)} clusters found, "
                f"{result.get('entries_archived',0)} archived, "
                f"{result.get('entries_created',0)} summaries created."
            )
        else:
            st.error("Consolidation endpoint not available")


def _render_namespace_usage(runs: list, mem_data: dict | None, tv: dict) -> None:
    st.subheader("Namespace Usage Comparison")
    st.caption("Aggregated across all namespaces — token consumption, run count, cost, and quality.")

    done = [r for r in runs if r.get("status") == "done"]
    if not done:
        st.info("No completed runs yet.")
        return

    from collections import defaultdict
    ns_stats: dict[str, dict] = defaultdict(lambda: {
        "runs": 0, "tokens_in": 0, "tokens_out": 0, "scores": []
    })
    for r in done:
        ns = r.get("namespace") or "global"
        ns_stats[ns]["runs"] += 1
        ns_stats[ns]["tokens_in"]  += r.get("tokens_in", 0) or 0
        ns_stats[ns]["tokens_out"] += r.get("tokens_out", 0) or 0
        if r.get("eval_score") is not None:
            ns_stats[ns]["scores"].append(r["eval_score"])

    # Memory counts — passed in from render(), no extra HTTP call
    mem_counts = (mem_data or {}).get("namespaces", {})

    # Build table
    rows = []
    total_cost = 0.0
    for ns, s in sorted(ns_stats.items(), key=lambda x: -(x[1]["tokens_in"] + x[1]["tokens_out"])):
        cost = estimate_cost(s["tokens_in"], s["tokens_out"])
        total_cost += cost
        avg_score = f"{sum(s['scores'])/len(s['scores']):.2f}" if s["scores"] else "—"
        rows.append({
            "Namespace":      ns,
            "Runs":           s["runs"],
            "Input Tokens":   f"{s['tokens_in']:,}",
            "Output Tokens":  f"{s['tokens_out']:,}",
            "Est. Cost (USD)": f"${cost:.4f}",
            "Avg Quality":    avg_score,
            "Memory Entries": mem_counts.get(ns, 0),
        })

    # Top-line metrics
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Runs",       sum(s["runs"] for s in ns_stats.values()))
    c2.metric("Total Namespaces", len(ns_stats))
    c3.metric("Total Tokens",     f"{sum(s['tokens_in']+s['tokens_out'] for s in ns_stats.values()):,}")
    c4.metric("Total Est. Cost",  f"${total_cost:.4f}")

    st.markdown("---")
    st.dataframe(rows, use_container_width=True)

    # Bar chart — tokens by namespace
    if len(rows) > 1:
        try:
            import plotly.graph_objects as go
            ns_labels = [r["Namespace"] for r in rows]
            tok_in  = [ns_stats[r["Namespace"]]["tokens_in"]  for r in rows]
            tok_out = [ns_stats[r["Namespace"]]["tokens_out"] for r in rows]
            fig = go.Figure(data=[
                go.Bar(name="Input Tokens",  x=ns_labels, y=tok_in,  marker_color=PRIMARY),
                go.Bar(name="Output Tokens", x=ns_labels, y=tok_out, marker_color="#B8901F"),
            ])
            fig.update_layout(
                barmode="stack",
                title="Token Consumption by Namespace",
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                font_color=tv["TEXT"],
                legend=dict(bgcolor="rgba(0,0,0,0)"),
                margin=dict(l=0, r=0, t=40, b=0),
            )
            st.plotly_chart(fig, use_container_width=True)
        except ImportError:
            pass

    p_in, p_out = price_per_mtok()
    st.caption(f"Token pricing: ${p_in:g}/M input, ${p_out:g}/M output (Claude {model_label()}). "
               "Actual costs may vary.")


def _render_spend(api_get, api_post, role: str) -> None:
    """What the model calls cost this month and the monthly limits. Text, bars and tables only; nothing from the data is drawn as HTML."""
    b = api_get("/usage/budgets", timeout=20)
    summ = api_get("/usage/summary?days=30", timeout=20)
    if not isinstance(b, dict) or "system" not in b or not isinstance(summ, dict):
        st.caption("Could not load this section.")
        return
    sw = b.get("settings") or {}
    st.text("Switches: " + ", ".join(f"{k} {'on' if v else 'off'}" for k, v in sw.items() if k != "warn_pct")
            + f"  (warning at {sw.get('warn_pct', 80)}%)")
    if not sw.get("enforce"):
        st.caption("Limits are shown but not enforced: nothing is paused when a limit is reached. Costs are estimates from list prices.")

    def _bar(st_row: dict, label: str) -> None:
        if st_row.get("limit_usd"):
            st.progress(min(1.0, (st_row.get("pct") or 0) / 100),
                        text=f"{label}: ${st_row['spent_usd']:.2f} of ${st_row['limit_usd']:.2f} this month ({st_row['pct']:.0f}%)")
        else:
            st.text(f"{label}: ${st_row.get('spent_usd', 0):.2f} this month, no limit set")

    _bar(b["system"], "Whole system")
    for c in b.get("clients") or []:
        _bar(c, str(c.get("namespace")))

    total = summ.get("total") or {}
    st.text(f"Last {summ.get('days', 30)} days: {total.get('calls', 0)} model calls, "
            f"{total.get('tokens_in', 0) + total.get('tokens_out', 0):,} tokens, about ${total.get('cost_usd', 0):.2f}.")
    if summ.get("by_day"):
        st.bar_chart({r["day"]: r["cost_usd"] for r in summ["by_day"]}, height=160)
    for title, key, col in (("By model", "by_model", "model"), ("By source", "by_source", "source"),
                            ("By client", "by_namespace", "namespace"), ("By agent", "by_agent", "agent")):
        if summ.get(key):
            st.caption(title)
            st.dataframe(summ[key], hide_index=True)

    if role != "admin":
        return
    st.caption("Set a monthly limit (USD). Leave 0 to remove it. Use * for the whole system.")
    with st.form("usage_limit_form"):
        target = st.text_input("Client slug, or *", value="*")
        amount = st.number_input("Monthly limit in USD (0 removes it)", min_value=0.0, max_value=1_000_000.0, value=0.0, step=5.0)
        if st.form_submit_button("Save limit"):
            res = api_post(f"/usage/budgets/{_quote(target.strip(), safe='*')}", {"monthly_usd": amount if amount > 0 else None}, timeout=20, method="PUT")
            if res:
                st.success("Saved.")
                st.rerun()
            else:
                st.error("Could not save it. Check the client name and that you are an admin.")


def _render_evals(api_get, api_post, role: str) -> None:
    """Run an agent's saved test questions and see how it scored against the last run. Text and tables only."""
    data = api_get("/evals/agents", timeout=20)
    if not isinstance(data, dict) or "settings" not in data:
        st.caption("Could not load this section.")
        return
    sw = data["settings"]
    if not sw.get("enabled"):
        st.info("Agent evals are switched off. They run an agent's saved test questions and score the answers, so you can tell whether a change "
                "made an agent worse. Nothing runs by itself and each run costs a little. An admin switches them on with AGENT_EVALS=true "
                "(see docs/EVALS.md).")
        return
    st.caption(f"A run sends each saved question to the agent's model once (no tools, no client data) and checks the answers. It uses the model and costs "
               f"money: the most a run can cost is shown first. Limits: {sw['max_cases_per_run']} questions per run, {sw['max_cases_per_day']} per day.")
    agents = data.get("agents") or []
    if not agents:
        st.caption("No agent has test questions yet. Add a file in agents/eval_cases/ (see docs/EVALS.md).")
        return
    st.dataframe([{"Agent": a["agent"], "Questions": a["cases"],
                   "Last result": (f"{a['last_run']['pass_rate']}% passed ({a['last_run']['status']})" if a.get("last_run") and a["last_run"].get("pass_rate") is not None
                                   else (a["last_run"]["status"] if a.get("last_run") else "never run")),
                   "Problem": a.get("problem") or ""} for a in agents], hide_index=True)
    name = st.selectbox("Agent", [a["agent"] for a in agents], key="evals_agent")
    est = api_get(f"/evals/estimate?agent={_quote(name, safe='')}", timeout=20)
    if isinstance(est, dict) and "cases" in est:
        st.text(f"{est['cases']} questions on {est['model']}: at most about ${est['max_cost_usd']:.2f}, usually well under.")
    if role == "admin":
        ok = st.checkbox("I understand this makes real model calls and costs money", key="evals_confirm")
        if st.button("Run evals", disabled=not ok, key="evals_run"):
            res = api_post("/evals/runs", {"agent": name, "confirm": True}, timeout=30)
            if res and res.get("run_id"):
                st.success("Started. It takes about a minute. Press Refresh to see the result.")
            else:
                st.error("Could not start it. A run may already be in progress, or a spending or daily limit was reached.")
    st.button("Refresh", key="evals_refresh")
    runs = (api_get(f"/evals/runs?agent={_quote(name, safe='')}&limit=10", timeout=20) or {}).get("runs") or []
    if not runs:
        st.caption("No runs yet for this agent.")
        return
    st.dataframe([{"Started": r["started_at"], "Status": r["status"], "Passed": r["passed"], "Failed": r["failed"], "Errors": r["errors"],
                   "Pass rate": (f"{r['pass_rate']}%" if r.get("pass_rate") is not None else ""), "Cost $": round(r["cost_usd"], 3),
                   "Model": r["model"]} for r in runs], hide_index=True)
    detail = api_get(f"/evals/runs/{_quote(runs[0]['id'], safe='')}", timeout=20)
    if not isinstance(detail, dict):
        return
    st.markdown(f"**Latest run: {detail['status']}**" + (f" ({detail['note']})" if detail.get("note") else ""))
    cmp = detail.get("comparison")
    if cmp:
        bits = []
        if cmp["regressed"]:
            bits.append("got worse: " + ", ".join(cmp["regressed"]))
        if cmp["fixed"]:
            bits.append("fixed: " + ", ".join(cmp["fixed"]))
        if cmp["agent_changed"]:
            bits.append("the agent's prompt or settings changed since the last run")
        if cmp["model_changed"]:
            bits.append("the model changed since the last run")
        (st.warning if cmp["regressed"] else st.text)("Compared with the run before: " + ("; ".join(bits) if bits else "no change."))
    for r in detail.get("results") or []:
        icon = {"pass": "PASS", "fail": "FAIL", "error": "ERROR", "skipped": "SKIPPED"}.get(r["status"], r["status"])
        with st.expander(f"{icon}  {r['case_id']}"):
            for f in r.get("failures") or []:
                st.text("Check failed: " + f)
            if r.get("error"):
                st.text("Error: " + r["error"])
            if r.get("output"):
                st.text_area("Answer", r["output"], height=160, disabled=True, key=f"evals_out_{r['id']}")


def _render_client_reports(api_get, api_post, role: str) -> None:
    """Per-client work summaries that wait for approval before anything is emailed. Text and tables only; nothing from the data is drawn as HTML."""
    data = api_get("/client-reports/settings", timeout=20)
    if not isinstance(data, dict) or "enabled" not in data:
        st.caption("Could not load this section.")
        return
    if not data["enabled"]:
        st.info("Client reports are switched off. When on, FacykeOS drafts a plain summary of the work done for a client (finished tasks, saved "
                "deliverables, scheduled routines) on a schedule you choose. Nothing is emailed until you approve the draft on the Approvals page. "
                "An admin switches them on with CLIENT_REPORTS=true (see docs/CLIENT_REPORTS.md).")
        return
    st.caption("A draft is built from this client's own records only (no model call, no costs, no error details) and waits on the Approvals page. "
               "Nothing is emailed until you approve it, and an unanswered draft is never sent.")
    clients = data.get("clients") or []
    if not clients:
        st.caption("There are no clients yet.")
        return
    day_names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    st.dataframe([{"Client": c["namespace"], "On": "yes" if c["enabled"] else "no", "How often": c["frequency"],
                   "Day": (day_names[c["send_day"]] if c["frequency"] == "weekly" and 0 <= c["send_day"] <= 6 else f"day {c['send_day']}"),
                   "From hour": c["hour"], "Sent to": c["recipient"] or ""} for c in clients], hide_index=True)
    name = st.selectbox("Client", [c["namespace"] for c in clients], key="cr_client")
    cur = next(c for c in clients if c["namespace"] == name)
    q = _quote(name, safe="")
    if st.button("Preview the next report", key="cr_preview"):
        pv = api_get(f"/client-reports/{q}/preview", timeout=30)
        if isinstance(pv, dict):
            if pv.get("nothing_to_report"):
                st.info(f"Nothing to report for {pv.get('period', 'the last period')}: no finished work for this client. No draft would be made.")
            else:
                st.text("Subject: " + pv.get("subject", ""))
                st.code(pv.get("body", ""), language="text", wrap_lines=True)
        else:
            st.error("Could not build the preview.")
    if role == "admin":
        with st.form("cr_settings_form"):
            on = st.checkbox("Send a report for this client", value=bool(cur["enabled"]))
            freq = st.selectbox("How often", ["weekly", "monthly"], index=0 if cur["frequency"] == "weekly" else 1)
            day = st.number_input("Day (weekly: 0 = Monday to 6 = Sunday; monthly: 1 to 28)", min_value=0, max_value=28, value=int(cur["send_day"]), step=1)
            hour = st.number_input("From which hour (0 to 23, this computer's time zone)", min_value=0, max_value=23, value=int(cur["hour"]), step=1)
            to = st.text_input("Email the approved report to", value=cur["recipient"], max_chars=254)
            if st.form_submit_button("Save"):
                res = api_post(f"/client-reports/settings/{q}", {"enabled": on, "frequency": freq, "send_day": int(day), "hour": int(hour), "recipient": to.strip()},
                               timeout=20, method="PUT")
                if res:
                    st.success("Saved.")
                    st.rerun()
                else:
                    st.error("Could not save it. Check the address, that the day fits (weekly 0 to 6, monthly 1 to 28), and that you are an admin.")
        if st.button("Draft the last period now", key="cr_now"):
            res = api_post(f"/client-reports/{q}/generate", {}, timeout=30)
            if res and res.get("status") == "queued":
                st.success("Drafted. Open the Approvals page to read it and send it.")
            elif res and res.get("status") == "skipped":
                st.info(res.get("note") or "Nothing to report for that period.")
            else:
                st.error("Could not draft it. Set a recipient first, or a report for this period may already be waiting or sent.")
    if data.get("value_enabled"):
        v = api_get(f"/client-reports/{q}/value", timeout=20)
        if isinstance(v, dict) and "minutes_per_task" in v:
            st.markdown("**Estimated time saved (shown in this client's report)**")
            st.caption("An estimate, never a measurement: finished tasks and routine runs are multiplied by the minutes you set here, and the report says so. "
                       "Leave the hourly rate at 0 to show hours only.")
            if role == "admin":
                with st.form("cr_value_form"):
                    von = st.checkbox("Add an estimated time saved section to this client's report", value=bool(v["enabled"]))
                    mt = st.number_input("Minutes a person would spend on one finished task", min_value=0, max_value=480, value=int(v["minutes_per_task"]), step=5)
                    mr = st.number_input("Minutes a person would spend on one routine run", min_value=0, max_value=480, value=int(v["minutes_per_routine"]), step=5)
                    rate = st.number_input("Hourly rate (0 = hours only, no money value)", min_value=0, max_value=10000, value=int(v["hourly_rate"]), step=5)
                    cur_code = st.text_input("Currency (3 letters)", value=v["currency"], max_chars=3)
                    if st.form_submit_button("Save estimate settings"):
                        res = api_post(f"/client-reports/{q}/value", {"enabled": von, "minutes_per_task": int(mt), "minutes_per_routine": int(mr),
                                                                       "hourly_rate": int(rate), "currency": cur_code.strip().upper()}, timeout=20, method="PUT")
                        if res:
                            st.success("Saved. Use Preview to see it in the report.")
                        else:
                            st.error("Could not save it. Check the numbers and that the currency is three letters.")
            else:
                st.text(f"{'On' if v['enabled'] else 'Off'}: {v['minutes_per_task']} min per task, {v['minutes_per_routine']} min per routine run, "
                        f"rate {v['hourly_rate']} {v['currency']}")
    reps = (api_get(f"/client-reports?namespace={q}&limit=15", timeout=20) or {}).get("reports") or []
    if reps:
        st.caption("Recent drafts")
        st.dataframe([{"Drafted": r["created_at"], "Status": r["status"], "Subject": r["subject"], "Note": r["note"]} for r in reps], hide_index=True)

