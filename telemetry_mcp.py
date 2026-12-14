"""Local MCP server and client for the lab's read-only telemetry tool."""

import asyncio
import sys
from datetime import timedelta
from pathlib import Path
from typing import Literal

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.server.fastmcp import FastMCP
from pydantic import BaseModel

server = FastMCP("Telco telemetry", log_level="WARNING")


class TelemetryEvidence(BaseModel):
    sample_count: int
    recent_samples: list[dict]
    latest_down: bool
    coverage: Literal["window_empty", "samples_found", "link_empty"]


@server.tool()
def get_link_telemetry(incident_id: str, link_id: str) -> TelemetryEvidence:
    """Return scoped telemetry evidence for an incident and inventory link."""
    from app import TICKETS, collect, load_evidence, pairs_file

    case = next((key for key, ticket in TICKETS.items() if ticket[0] == incident_id), None)
    if case is None or case == "unrelated":
        raise ValueError("No evidence snapshot for this incident.")
    frames = load_evidence(pairs_file("incident.csv")["opened_at"], case)
    if link_id not in set(frames["network_links"]["link_id"]):
        raise ValueError("Unknown link.")
    evidence = collect(frames, "telemetry", link_id)
    if frames["link_telemetry"].empty:
        evidence["coverage"] = "window_empty"
    else:
        evidence["coverage"] = "samples_found" if evidence["sample_count"] else "link_empty"
    return TelemetryEvidence(**evidence)


async def call_link_telemetry(incident_id: str, link_id: str) -> dict:
    params = StdioServerParameters(command=sys.executable, args=[str(Path(__file__).resolve())])
    async with asyncio.timeout(20):
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=10)) as session:
                await session.initialize()
                response = await session.call_tool(
                    "get_link_telemetry", {"incident_id": incident_id, "link_id": link_id}
                )
    if response.isError or not isinstance(response.structuredContent, dict):
        raise RuntimeError("The local MCP telemetry tool did not return evidence.")
    return response.structuredContent


if __name__ == "__main__":
    server.run(transport="stdio")
