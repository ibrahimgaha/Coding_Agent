from __future__ import annotations

import difflib
import os
from dataclasses import asdict
from pathlib import Path

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from agent_app.controller import run_task
from agent_app.storage import load_tasks

load_dotenv()
st.set_page_config(page_title="Agent Lab", page_icon="◈", layout="wide")
st.markdown("""<style>
.stApp{background:radial-gradient(ellipse at 15% 0%,#1a2d4b 0%,#0b1020 46%);color:#edf2ff}
.block-container{padding:2rem 2.2rem 4rem;max-width:1500px}
[data-testid="stMetric"]{background:linear-gradient(145deg,#17233b,#111a2d);border:1px solid #293b59;padding:18px 20px;border-radius:16px;box-shadow:0 10px 28px #050a1640}
[data-testid="stMetricLabel"]{color:#9eb0cf}[data-testid="stMetricValue"]{color:#f4f7ff}
.hero{position:relative;overflow:hidden;padding:30px 34px;background:linear-gradient(115deg,#182b49 0%,#17213a 55%,#17162f 100%);border:1px solid #334665;border-radius:22px;margin-bottom:28px;box-shadow:0 20px 60px #03071166}
.hero:after{content:"";position:absolute;width:280px;height:280px;right:-50px;top:-160px;border-radius:50%;background:#4ee6c533;filter:blur(8px)}
.hero h1{font-size:2.2rem;margin:0 0 7px;letter-spacing:-.04em}.muted{color:#aab8d2}
h2,h3{letter-spacing:-.02em}.stTabs [data-baseweb="tab-list"]{gap:8px}.stTabs [data-baseweb="tab"]{background:#131d31;border-radius:11px 11px 0 0;padding:10px 16px}
[data-testid="stForm"]{background:#111a2a;border:1px solid #283751;border-radius:18px;padding:22px}
.stButton>button[kind="primary"],button[kind="primary"]{background:linear-gradient(100deg,#36d6bc,#62a8ff);border:0;color:#07111f;font-weight:700}
hr{border-color:#25344d}
</style>""", unsafe_allow_html=True)

st.markdown('<div class="hero"><h1>◈ Agent Lab</h1><span class="muted">Autonomous code generation · independent review · evidence based approval</span><div class="muted" style="margin-top:18px">Every run is traceable. Token and cost charts update from actual provider usage.</div></div>', unsafe_allow_html=True)
tasks = load_tasks()
completed = [t for t in tasks if t.get("status") in ("successful", "failed", "error")]
successful = [t for t in completed if t.get("verdict") == "TRUE"]
costs_known = bool(tasks) and all(t.get("cost_usd") is not None for t in tasks)
cost = sum(float(t["cost_usd"]) for t in tasks) if costs_known else None
input_tokens = sum(int(it.get("usage", {}).get("input_tokens", 0) or 0) for t in tasks for it in t.get("iterations", []))
output_tokens = sum(int(it.get("usage", {}).get("output_tokens", 0) or 0) for t in tasks for it in t.get("iterations", []))
avg_iter = sum(len(t.get("iterations", [])) for t in completed) / len(completed) if completed else None
success_rate = len(successful) / len(completed) * 100 if completed else None

st.subheader("Workspace overview")
cols = st.columns(7)
for col, label, value in zip(cols, ["Tasks", "Successful", "Failed", "Success rate", "Avg iterations", "Tokens used", "API spend"],
    [len(completed), len(successful), len([t for t in completed if t.get("verdict") != "TRUE"]),
     f"{success_rate:.1f}%" if success_rate is not None else "N/A", f"{avg_iter:.2f}" if avg_iter is not None else "N/A",
     f"{input_tokens + output_tokens:,}", f"${cost:.4f}" if cost is not None else "N/A"]):
    col.metric(label, value)

st.subheader("Usage & spend")
if tasks:
    chart_rows = []
    for task_row in reversed(tasks):
        its = task_row.get("iterations", [])
        chart_rows.append({
            "Task": task_row.get("task_id", "")[:8],
            "Input tokens": sum(int(it.get("usage", {}).get("input_tokens", 0) or 0) for it in its),
            "Output tokens": sum(int(it.get("usage", {}).get("output_tokens", 0) or 0) for it in its),
            "API cost (USD)": task_row.get("cost_usd")})
    left, right = st.columns([1.4, 1])
    with left:
        st.markdown("**Tokens per task**")
        st.line_chart(pd.DataFrame(chart_rows), x="Task", y=["Input tokens", "Output tokens"], height=280,
                      color=["#42d9bd", "#7b9cff"])
    with right:
        st.markdown("**API cost per task**")
        cost_rows = [r for r in chart_rows if r["API cost (USD)"] is not None]
        if cost_rows:
            st.bar_chart(pd.DataFrame(cost_rows), x="Task", y="API cost (USD)", height=280,
                         color="#b18cff")
        else:
            st.info("Cost chart will appear after token pricing is configured and a task runs.")
else:
    st.info("Charts will populate from actual token usage and API costs after your first run.")

with st.expander("Agent performance metrics and measurement limits"):
    metric_cols = st.columns(6)
    metric_cols[0].metric("Task success rate", f"{success_rate:.1f}%" if success_rate is not None else "N/A")
    metric_cols[1].metric("Cost per task", f"${cost/len(completed):.4f}" if completed and cost is not None else "N/A")
    metric_cols[2].metric("Tool selection", "N/A")
    metric_cols[3].metric("Factual accuracy", "N/A")
    metric_cols[4].metric("Avg latency", f"{sum(float(t.get('total_duration',0)) for t in completed)/len(completed):.2f}s" if completed else "N/A")
    metric_cols[5].metric("Hallucination rate", "N/A")
    st.caption("Success and latency use persisted task outcomes and timestamps. Token counts come from provider usage. API cost uses reported tokens and configured rates; it is N/A until rates are configured. Tool selection is unavailable because this workflow has no tool-selection labels. Factual accuracy and hallucination rate are N/A because claims are not independently fact checked. Execution cost excludes local compute and container image pulls.")

st.subheader("New generation task")
with st.form("task_form"):
    use_case = st.text_area("Use case", placeholder="Describe what the Python program should do", height=90)
    goal_lines = st.text_area("Mandatory goals (one per line)", placeholder="Parse a CSV file\nReport invalid rows", height=110)
    existing_code = st.text_area("Existing Python code (optional)", height=150)
    extra = st.text_area("Additional feedback or constraints", height=80)
    submitted = st.form_submit_button("Start agent run", type="primary", width="stretch")

if submitted:
    goals = [g.strip() for g in goal_lines.splitlines() if g.strip()]
    if not use_case.strip() or not goals:
        st.error("Enter a use case and at least one mandatory goal. No model request was sent.")
    else:
        progress = st.progress(0, text="Starting task…")
        live = st.empty()
        live_iterations = []
        def update(it):
            live_iterations.append(it)
            progress.progress(it.number / 5, text=f"Iteration {it.number}/5 · verdict {it.verdict}")
            with live.container():
                st.markdown(f"### Live run · iteration {it.number}/5 · {'✅ Approved' if it.verdict == 'TRUE' else '↻ Reviewing'}")
                total_input = sum(int(x.usage.get('input_tokens',0) or 0) for x in live_iterations)
                total_output = sum(int(x.usage.get('output_tokens',0) or 0) for x in live_iterations)
                prices_known = all(x.usage.get('cost_usd') is not None for x in live_iterations)
                run_cost = sum(float(x.usage.get('cost_usd') or 0) for x in live_iterations) if prices_known else None
                a,b,c,d,e,f=st.columns(6)
                a.metric("Goals satisfied", sum(x['satisfied'] for x in it.review.get('goals', [])))
                b.metric("Goals unmet", sum(not x['satisfied'] for x in it.review.get('goals', [])))
                c.metric("Duration", f"{it.duration_seconds:.2f}s")
                d.metric("Input tokens", f"{total_input:,}")
                e.metric("Output tokens", f"{total_output:,}")
                f.metric("Run cost", f"${run_cost:.5f}" if run_cost is not None else "N/A")
                live_chart = pd.DataFrame([{"Iteration": x.number,
                    "Cumulative tokens": sum(int(y.usage.get('input_tokens',0) or 0)+int(y.usage.get('output_tokens',0) or 0) for y in live_iterations[:i+1]),
                    "Cumulative API cost (USD)": sum(float(y.usage.get('cost_usd') or 0) for y in live_iterations[:i+1]) if prices_known else None}
                    for i,x in enumerate(live_iterations)])
                token_chart, cost_chart = st.columns(2)
                token_chart.line_chart(live_chart, x="Iteration", y="Cumulative tokens", height=210,
                                       color="#42d9bd")
                if prices_known:
                    cost_chart.line_chart(live_chart, x="Iteration", y="Cumulative API cost (USD)",
                                          height=210, color="#b18cff")
                else:
                    cost_chart.caption("Live cost appears when provider token prices are configured.")
                st.write(it.feedback)
        task = run_task(use_case.strip(), goals, existing_code, extra, update)
        st.session_state["last_task"] = asdict(task)
        st.rerun()

task = st.session_state.get("last_task")
if task:
    st.subheader("Final results")
    verdict = task["verdict"]
    if verdict == "TRUE":
        st.success("All required evidence passed. Approved file saved.")
    else:
        st.error(f"Task {task['status']}: approval was not granted.")
    its = task.get("iterations", [])
    a,b,c,d=st.columns(4)
    a.metric("Verdict", verdict); b.metric("Iterations", len(its)); c.metric("Total time", f"{task.get('total_duration',0):.2f}s"); d.metric("API cost", f"${task['cost_usd']:.4f}" if task.get('cost_usd') is not None else "N/A")
    if its:
        if task.get("status") == "error":
            st.warning(its[-1].get("feedback", "The task stopped because of an unexpected error."))
        tab_names=[f"Iteration {x['number']}" for x in its]
        tabs=st.tabs(tab_names)
        for idx,(tab,it) in enumerate(zip(tabs,its)):
            with tab:
                st.caption(f"Verdict {it['verdict']} · {it['duration_seconds']:.2f}s · {it['usage'].get('input_tokens',0)+it['usage'].get('output_tokens',0)} tokens")
                st.json(it["review"])
                st.write("Test results"); st.json(it["tests"])
                if idx:
                    old=its[idx-1]["code"].splitlines(keepends=True); new=it["code"].splitlines(keepends=True)
                    diff="".join(difflib.unified_diff(old,new,fromfile=f"iteration-{idx}",tofile=f"iteration-{idx+1}"))
                    st.markdown("**Changes from previous version**"); st.code(diff or "No code changes", language="diff")
                st.markdown("**Generated code**"); st.code(it["code"], language="python")
        if verdict == "TRUE" and task.get("final_path"):
            final=its[-1]["code"]
            st.download_button("Download approved Python file", final, file_name=Path(task['final_path']).name, mime="text/x-python", type="primary")
        else:
            st.info("Unapproved code is retained here for inspection and has not replaced any approved file.")

st.subheader("Execution history")
if tasks:
    rows=[{"Started":t.get("started_at"),"Status":t.get("status"),"Verdict":t.get("verdict"),"Iterations":len(t.get("iterations",[])),"Cost (USD)":t.get("cost_usd",0),"Model":t.get("model")} for t in tasks]
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
else:
    st.caption("No completed task data yet. Metrics remain N/A until evidence is recorded.")
