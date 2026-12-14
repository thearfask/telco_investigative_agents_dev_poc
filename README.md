# Telco local investigation experiment

Derived from the synthetic fixtures and investigation algorithms in
thearfask/telco_investigative_agents_dev_poc at commit 339db9a. This is a
standalone CLI experiment, with all investigator code in app.py.

## Setup

From this directory, with uv installed:

    uv python install 3.12
    uv sync --locked
    uv run --locked app.py --mode baseline

uv creates a fresh project-local .venv. There is no need to activate it or find
the original project's environment. Run these commands from the extracted folder.

For model-backed execution, copy .env.example to .env beside app.py and
fill in OPENAI_API_KEY in that file. Then run:

    uv run --locked app.py --mode compare --case known
    uv run --locked app.py --mode compare --case all

The script executes locally. Model calls use the existing repo's OpenAI
ChatOpenAI integration and default gpt-5.4-nano model. It sends compact synthetic
ticket and evidence payloads to OpenAI and may incur API charges. The baseline
makes zero API calls. The app loads .env for model-backed runs, and the key is excluded from logs.

## Read a result

Each run writes one JSON file under runs/ with fields for the candidate link,
confidence, impact, route recommendation, cited evidence, tool calls, checks,
stop reason, elapsed time and reported model token usage. Null token totals mean
at least one attempted call lacked usage metadata. Failed evaluations and
degraded model runs produce a nonzero exit code after writing their reports.
A normal no_snapshot status is expected for the unrelated ticket.

The baseline checks recent changes and telemetry for the top-ranked link.
The transport specialist proposes a lead. The telemetry specialist can inspect
up to two links. The moderator chooses a next check and writes the handoff.
Run with --case all to include both competing-link scenarios and the unrelated
ticket. The baseline intentionally checks only one link, so it misses some
checks on the competing-link cases.

This is one synthetic topology and its controlled variants. The unrelated case
checks the explicit no-snapshot path. The current alarm counts approximate
observed disruption in the fixture, and modeled customer counts can overlap.
A route recommendation is for engineer review. The experiment does not measure
incident resolution time or production accuracy.

For a rough API cost estimate, multiply reported input and output tokens by
your model's respective per-million-token prices and divide by one million.
Provider billing can handle cached and reasoning tokens differently. Compare
equal scenarios and inspect individual tool choices before drawing conclusions.

## LangGraph investigation

The graph runs scope, transport, telemetry, deterministic verification, and
moderator nodes. The scope node can end the run immediately if the ticket has no
snapshot. Transport passes a lead link and change evidence. Telemetry tests that
lead and may check one other candidate. Verification owns the structured
diagnosis, impact, and allowed next checks. The moderator writes the cited brief.

The shared state is InvestigationState. Nodes return updates. The handoffs list
uses Annotated with operator.add to append each stage record. An in-memory
checkpointer uses a fresh thread ID per invocation. Checkpoints are scoped to
that invocation in this CLI. The JSON report persists independently. The model
client and DataFrames are execution inputs and are outside checkpointed state.

## From fixtures to larger sources

Start with an incident ID, event window, affected service or site IDs, and
inventory identifiers. Use those to query normalized alarm, topology and
telemetry views. Group recurring alarms and return a compact list of suspected
links with evidence references. Fetch telemetry and changes per candidate.
Keep raw events in the source for drill-down. If scope is missing, ask for it.
Record the data window and snapshot version so the evidence can be reproduced.

The CSVs include one labeled incident, inventory and topology, alarms, telemetry,
changes, service paths, and candidate routes. Additional useful fixtures are
independent tickets with their own timestamps and affected entities, a small
runbook, and per-ticket evidence snapshots. The checked-in answer fixture is read
only by the evaluator.

## Streamlit learning lab

    uv sync --locked
    uv run --locked streamlit run dashboard.py

Choose one of the five tickets. Use Live agents with your .env API key or
Deterministic baseline to inspect the graph without model calls. Event Timeline
shows node inputs and outputs, tool requests and evidence, and structured model
requests and responses. The Shared memory tab reads actual LangGraph
checkpoints. Start another investigation and use Session investigations to
reopen the prior thread. The checkpointer is session-local and in memory. It
survives widget reruns within the session and is lost when that session ends.

Read dashboard.py for the controls and stream loop, then app.py for
InvestigationState, build_investigation_graph, transport_agent, telemetry_agent,
and review_evidence. The list reducer appends handoff records while node updates
pass the latest investigation state. Tool and model events describe observable
actions and returned data.

This graph uses synchronous streaming because its stages depend on one another.
Async I/O becomes useful when tool endpoints are async or independent calls can
overlap. For example, a known link's scoped change records and telemetry could
be fetched concurrently if neither lookup needs the other's result.

## Incident queue and local MCP

Start Streamlit with `uv run --locked streamlit run dashboard.py`. Open an
incident tile with **Details** and run an investigation. Return to the queue
to see the suggested next step on the tile. Reports are scoped to the current
Streamlit session. The details page includes the report, evidence walkthrough,
shared memory, and technical trace.

The original five fixtures are joined by two realistic synthetic tickets:
a routing-maintenance incident inspired by Cloudflare's June 21, 2022 public
postmortem, and a recovered uplink. The topology and measurements are synthetic.
The configuration change is a clue to review, not a confirmed cause.

`telemetry_mcp.py` exposes a single read-only `get_link_telemetry` tool.
The investigator starts the server using the same Python environment,
initializes an MCP client over standard input/output, and uses the structured
tool result as graph evidence. Each lookup owns its local subprocess and bounded
timeout. No network listener or external telemetry credentials are needed.
Change and topology lookups use the existing Python functions. The trace
labels the tool interface, and the deterministic mode can exercise MCP without
an OpenAI key.
