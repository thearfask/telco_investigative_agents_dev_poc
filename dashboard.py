"""Streamlit viewer for LangGraph investigations and their session checkpoints."""

import os
from pathlib import Path
from uuid import uuid4

import streamlit as st

from app import (
    MODEL, TICKETS, ChatOpenAI, InMemorySaver, build_investigation_graph,
    investigation_inputs, load_dotenv,
)

st.set_page_config(page_title="Telco Investigation Lab", layout="wide")
st.title("Telco Investigation Lab")
st.caption("Follow two specialists and a moderator as they investigate synthetic network tickets.")

if "checkpointer" not in st.session_state:
    st.session_state.checkpointer = InMemorySaver()
    st.session_state.threads = {}

CASE_NAMES = {
    "known": "Known outage", "missing-telemetry": "Missing telemetry",
    "conflicting-evidence": "Conflicting evidence", "multiple-faults": "Multiple links down",
    "unrelated": "No evidence snapshot",
    "post-change": "Traffic loss after maintenance",
    "recovered-link": "Recovered uplink",
}
STAGES = {
    "scope": ("Find the evidence", "Match the ticket to an evidence snapshot and shortlist possible links."),
    "transport": ("Form a hypothesis", "Use alarm and topology clues to pick a lead and look for recent changes."),
    "telemetry": ("Test the hypothesis", "Check link measurements and follow up on a competing link when needed."),
    "verify": ("Verify the findings", "Use Python rules to check which conclusions the evidence supports."),
    "moderator": ("Write the handoff", "Summarize the findings and choose the engineer’s next check."),
}

threads = st.session_state.threads
if "incident_page" not in st.session_state:
    st.markdown("### Incident queue")
    for offset in range(0, len(TICKETS), 3):
        columns = st.columns(3)
        for column, tile_case in zip(columns, list(TICKETS)[offset:offset + 3]):
            with column, st.container(border=True):
                incident_id, issue = TICKETS[tile_case]
                st.caption(incident_id)
                st.markdown(f"#### {CASE_NAMES[tile_case]}")
                st.write(issue)
                matching = [entry for entry in reversed(list(threads.values())) if entry["case"] == tile_case]
                for candidate in matching:
                    report = candidate.get("report")
                    if report:
                        st.markdown("**Suggested next step**")
                        st.write(report["next_check"])
                        st.caption(candidate["mode"])
                        break
                else:
                    st.caption("Run an investigation to get a suggested next step.")
                if st.button("Details", key=f"details-{tile_case}"):
                    st.session_state.incident_page = tile_case
                    st.rerun()
    st.stop()

case = st.session_state.incident_page
if st.button("← Incident queue"):
    del st.session_state.incident_page
    st.rerun()
st.markdown(f"### {CASE_NAMES[case]}")
st.caption(TICKETS[case][0])
st.write(TICKETS[case][1])
if case == "post-change":
    st.caption("Synthetic scenario adapted from a published network configuration outage.")
    st.markdown("[Read the public postmortem](https://blog.cloudflare.com/cloudflare-outage-on-june-21-2022/)")
mode = st.radio("Investigation mode", ["Live agents", "Deterministic baseline"], horizontal=True)


def show_event(event, index):
    with st.expander(f"{index:02d} · {event['role'].title()} · {event['step']}"):
        st.json(event["data"], expanded=False)


def show_finding(data):
    label = f"**{data['evidence_id']} · {data['link_id']}**"
    if data.get("interface") == "local MCP":
        label += " · Local MCP"
    if data["source"] == "changes":
        changes = data["changes"]
        details = "; ".join(f"{row['change_id']} ({row['change_type']})" for row in changes)
        st.markdown(f"{label} — Recent changes: {details or 'none found'}")
    elif data["coverage"] == "window_empty":
        st.markdown(f"{label} — Telemetry was unavailable for the entire incident window.")
    elif not data["sample_count"]:
        st.markdown(f"{label} — No samples were available for this link.")
    else:
        latest = data["recent_samples"][-1]
        st.markdown(f"{label} — Latest state **{latest['oper_state']}** · "
                    f"{data['sample_count']} samples · {latest['event_time']}")


def show_stage(role, events):
    title, purpose = STAGES[role]
    incoming = next(event["data"] for event in events if event["step"] == "Node input")
    outgoing = next((event["data"] for event in events if event["step"] == "Node output"), {})
    handoff = next(iter(outgoing.get("handoffs", [])), {})
    old_evidence = incoming.get("result", {}).get("evidence", {})
    with st.container(border=True):
        st.markdown(f"#### {title}")
        st.caption(purpose)
        if role == "scope":
            st.write("**Received** · Incident ticket")
            if handoff.get("status") == "no_snapshot":
                st.write("**Outcome** · No evidence snapshot matched this ticket.")
            elif "candidate_count" in handoff:
                st.write(f"**Passed on** · {handoff['candidate_count']} candidate links")
        elif role == "transport":
            candidates = incoming.get("candidates", [])
            st.write("**Received** · Candidate links from alarms and topology")
            if candidates:
                st.caption(", ".join(row["link_id"] for row in candidates))
            if handoff.get("lead_link"):
                st.write(f"**Passed on** · Lead link {handoff['lead_link']}")
        elif role == "telemetry":
            st.write(f"**Received** · Lead link {incoming.get('lead', 'unresolved')}")
        else:
            st.write("**Received** · " + (", ".join(old_evidence) or "No evidence"))
            result = outgoing.get("result", {})
            report = result.get("report", {})
            if role == "verify" and report:
                st.write("**Passed on** · " + (
                    f"Probable fault on {report['cause_link']}" if report["cause_link"]
                    else "Originating fault remains unresolved"
                ))
            elif role == "moderator" and report:
                st.write("**Passed on** · " + report["next_check"])

        for event in events:
            if event["step"] == "Tool response":
                show_finding(event["data"])
        if role == "telemetry" and len([
            event for event in events if event["step"] == "Tool response"
        ]) > 1:
            st.caption("The specialist checked another candidate after its first lookup.")
        failures = [
            event["data"]["metrics"]["status"] for event in events
            if event["step"] == "Model response" and event["data"]["metrics"]["status"] != "ok"
        ]
        if failures:
            st.caption("Model request did not return a usable decision.")


if st.button("Run investigation", type="primary"):
    model = None
    if mode == "Live agents":
        load_dotenv(Path(__file__).with_name(".env"), override=True)
        if not os.environ.get("OPENAI_API_KEY", "").strip():
            st.error("Add OPENAI_API_KEY to .env, or choose Deterministic baseline.")
            st.stop()
        model = ChatOpenAI(
            model=MODEL, reasoning_effort="low", max_completion_tokens=1000,
            timeout=30, max_retries=0,
        )
    frames, initial = investigation_inputs(case)
    graph = build_investigation_graph(st.session_state.checkpointer)
    thread_id = uuid4().hex
    config = {"configurable": {"thread_id": thread_id}}
    entry = {"graph": graph, "config": config, "case": case, "mode": mode, "events": []}
    st.session_state.threads[thread_id] = entry
    st.session_state[f"selected_thread_{case}"] = thread_id
    live_status = st.empty()
    try:
        for kind, event in graph.stream(
            initial, config, context={"case": case, "frames": frames, "model": model},
            stream_mode=["tasks", "custom"],
        ):
            if kind == "tasks":
                role = event["name"]
                if "input" in event:
                    event = {"role": role, "step": "Node input", "data": event["input"]}
                elif event.get("error"):
                    event = {"role": role, "step": "Node error", "data": event["error"]}
                else:
                    event = {"role": role, "step": "Node output", "data": event["result"]}
            entry["events"].append(event)
            title, _ = STAGES[event["role"]]
            live_status.info(f"{title} · {event['step']}")
    except Exception as error:
        entry["error"] = type(error).__name__
    checkpoint = graph.get_state(config)
    entry["report"] = checkpoint.values.get("result", {}).get("report")
    st.rerun()

case_threads = [key for key in reversed(threads) if threads[key]["case"] == case]
if case_threads:
    thread = st.selectbox(
        "Investigation history", case_threads, key=f"selected_thread_{case}",
        format_func=lambda key: f"{CASE_NAMES[threads[key]['case']]} · {threads[key]['mode']} · {key[:8]}",
    )
    entry = threads[thread]
    st.caption(f"Thread {thread[:8]} · {entry['mode']}")
    if entry.get("error"):
        st.warning(f"Investigation interrupted ({entry['error']}). Available checkpoints are shown below.")
    snapshot = entry["graph"].get_state(entry["config"])
    state = snapshot.values
    result = state.get("result", {})
    report = result.get("report")
    if report:
        st.subheader("Investigation report")
        if result["status"] == "degraded":
            st.warning("Partial investigation. Review the event trace before relying on the brief.")
        st.markdown(report["conclusion"])
        st.write(f"**Confidence** · {report['confidence']}")
        st.write(f"**Next check** · {report['next_check']}")
        if report.get("impact"):
            st.write(f"**Modeled impact** · {report['impact']['modeled_service_count']} services")
        if report.get("restoration_candidate"):
            st.write(f"**Candidate route for review** · {report['restoration_candidate']}")
        citations = report.get("conclusion_evidence_ids") or report.get("evidence_ids", [])
        if citations:
            st.write("**Evidence** · " + ", ".join(citations))

    timeline, memory, technical = st.tabs(["Investigation walkthrough", "Shared memory", "Technical trace"])
    with timeline:
        for role in STAGES:
            events = [event for event in entry["events"] if event["role"] == role]
            if any(event["step"] == "Node input" for event in events):
                show_stage(role, events)
    with memory:
        st.caption("Each step writes to the same thread. The next step reads that updated state.")
        history = list(reversed(list(entry["graph"].get_state_history(entry["config"]))))
        rows = []
        previous_keys = set()
        for checkpoint in history:
            values = checkpoint.values
            handoffs = values.get("handoffs") or []
            if not handoffs:
                continue
            stage = handoffs[-1]["stage"]
            saved_result = values.get("result", {})
            keys = set(saved_result.get("evidence", {}))
            rows.append({
                "After": STAGES[stage][0],
                "New evidence": ", ".join(sorted(keys - previous_keys)) or "—",
                "Lead link": values.get("lead") or "—",
                "Next step": ", ".join(STAGES[node][0] for node in checkpoint.next) or "Complete",
            })
            previous_keys = keys
        if rows:
            st.table(rows)
        with st.expander("Full thread ID and raw checkpoints"):
            st.code(thread, language=None)
            for index, checkpoint in enumerate(history, 1):
                st.markdown(f"**Checkpoint {index}**")
                st.json(checkpoint.values, expanded=False)
    with technical:
        st.caption("Inspect the exact state, model requests and responses, and tool payloads.")
        for index, event in enumerate(entry["events"], 1):
            show_event(event, index)
