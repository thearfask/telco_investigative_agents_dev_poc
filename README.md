# Telecom AI Incident Investigation

A local proof of concept for telecom network operations center (NOC) triage. Given a sample outage ticket, the workflow uses alarms, topology, recent changes, and link telemetry to build an evidence-backed handoff for an engineer. The handoff identifies a likely fault when the evidence supports one, estimates affected services, and recommends what to check next.

The idea is to reduce the manual work of collecting and correlating evidence across tools. The demo uses synthetic network data and leaves restoration decisions to the engineer.

## What the lab includes

- **Incident queue** with seven demo tickets. Each tile shows the reported issue and displays the suggested next step after an investigation.
- **Investigation detail page** with the report, supporting evidence, and a plain-language walkthrough of each handoff.
- **Technical trace** with node inputs and outputs, structured model responses, and tool calls.
- **Shared memory** with LangGraph checkpoints under a thread ID. Earlier investigations can be reopened within the same Streamlit session.
- **Two execution modes.** Run a deterministic baseline without an API key, or use the OpenAI-backed agents to select and interpret evidence.

## Run locally

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run these commands from a terminal:

```bash
git clone https://github.com/thearfask/telco_investigative_agents_dev_poc.git
cd telco_investigative_agents_dev_poc
uv python install 3.12
uv sync --locked
uv run --locked streamlit run dashboard.py
```

Open the local URL printed by Streamlit. Choose an incident, click **Details**, select **Deterministic baseline**, and click **Run investigation**. The app launches its local MCP subprocess automatically. **Known outage** is a good first run. Look for `L-006`, the affected services, and `PATH-C` as a candidate for engineer review.

To try **Live agents**, create a file named `.env` in the repository root:

```dotenv
OPENAI_API_KEY=your_api_key_here
```

The default model is `gpt-5.4-nano`. Live mode sends synthetic ticket and evidence summaries to OpenAI and requires API access for that model. API usage may incur charges. The repository ignores `.env`.

## How an investigation works

```mermaid
flowchart TD
    A["Scope the ticket"] -->|"Evidence available"| B["Transport specialist"]
    A -->|"No snapshot"| X["Request the incident snapshot"]
    B -->|"Lead link and recent changes"| C["Telemetry specialist"]
    C -->|"Get scoped link measurements"| M["Local MCP telemetry tool"]
    M -->|"Measurements and coverage"| C
    C --> D["Verify fault and calculate impact"]
    D --> E["Moderator writes engineer handoff"]
```

| Stage | Responsibility |
| --- | --- |
| **Scope** | Resolve the selected ticket to its fixture and rank candidate links using alarms and topology. End early when there is no evidence snapshot. |
| **Transport specialist** | Nominate a lead link and collect recent changes at its endpoints. A change is a clue to investigate. |
| **Telemetry specialist** | Check the nominated link through MCP. In agent mode, it can choose a second candidate based on the first result. It distinguishes missing samples for one link from an empty incident window. |
| **Deterministic verification** | Apply corroboration rules to alarms and telemetry. Calculate modeled service impact and rank restoration candidates when a unique probable fault is supported. |
| **Moderator** | Turn the verified evidence into a short conclusion, cite evidence IDs, and select an allowed next check. The structured diagnosis remains controlled by verification. |

LangGraph passes a typed investigation state between stages. Handoff records accumulate through a list reducer, and the in-memory checkpointer tracks progress by thread. Pydantic validates model decisions and MCP responses. Streamlit groups events into a readable walkthrough and preserves the exact payloads for inspection.

## Why MCP?

Telemetry is a natural tool boundary because specialists need measurements for a specific incident and link. The investigation workflow decides **what to check**, and the server owns **how to retrieve the measurements**. That gives the agent a stable input and response contract that can be reused if the evidence backend later moves from CSVs to a database or telemetry service.

[`telemetry_mcp.py`](telemetry_mcp.py) contains a local FastMCP server and client. The client starts a subprocess using the same Python environment and connects over standard input/output. The read-only tool, `get_link_telemetry(incident_id, link_id)`, validates the inputs and returns a sample count, recent measurements, latest link status, and coverage. Both execution modes use it, so you can inspect a real MCP call without making a model request. Alarm, topology, and change lookups use local Python functions.

## Demo scenarios

| Ticket | What to look for |
| --- | --- |
| **001 · Known outage** | Direct alarms and link-down samples corroborate `L-006`. The report includes modeled impact and a restoration candidate. |
| **002 · Missing telemetry** | The report marks the diagnosis unresolved and asks for link-state and optical evidence. |
| **003 · Conflicting evidence** | The first suspect, `L-027`, shows up in its latest sample. A follow-up can find `L-006` down and change the leading hypothesis. |
| **004 · Multiple links down** | Measurements can corroborate two links down while leaving the originating fault unresolved. |
| **005 · No snapshot** | The workflow asks for the incident evidence and exits before model or telemetry calls. |
| **006 · Traffic loss after maintenance** | A recent routing change and healthy optics make change review useful. The ticket is synthetic and inspired by a [public Cloudflare postmortem](https://blog.cloudflare.com/cloudflare-outage-on-june-21-2022/). |
| **007 · Recovered uplink** | Earlier down samples and a newer up sample support monitoring for recurrence before considering a reroute. |

## Run and evaluate from the CLI

```bash
uv run --locked app.py --mode baseline --case known
uv run --locked app.py --mode agent --case conflicting-evidence
uv run --locked app.py --mode compare --case all
```

The CLI saves JSON reports in `runs/` with evidence, tool calls, evaluation checks, latency, and model token usage when available. The deterministic baseline checks at most one link, so it can intentionally miss checks on the competing-link scenarios. Failed checks or degraded runs produce a nonzero exit code. Compare the trace and handoff alongside the checks to see which evidence changed the outcome.

The seven tickets use variants of one synthetic topology. They demonstrate workflow behavior and do not measure production diagnosis accuracy or operator time savings. Restoration options are candidates for human review. Streamlit history is session-local, while CLI reports are written to disk.

## Repository map

| Path | Purpose |
| --- | --- |
| [`app.py`](app.py) | LangGraph state, specialists, verification, moderator, and CLI evaluation. |
| [`dashboard.py`](dashboard.py) | Streamlit incident queue, detail pages, and trace viewer. |
| [`telemetry_mcp.py`](telemetry_mcp.py) | Local MCP server, client, and telemetry response schema. |
| [`data/`](data/) | Synthetic alarms, telemetry, changes, topology, services, service paths, and restoration candidates. The ground-truth CSV is used by evaluation. |
| [`pyproject.toml`](pyproject.toml) and [`uv.lock`](uv.lock) | Python 3.12 project dependencies and locked environment. |
| [`src/`](src/) | Earlier DuckDB and Plotly prototype kept for reference. Use the root-level entry points for the current lab. |

## Next direction

A Databricks extension could ingest alarms and telemetry into Delta tables, curate incident-scoped evidence with Spark, and keep the same MCP tool contract for the investigator. This repository demonstrates the local workflow and synthetic evidence layer.
