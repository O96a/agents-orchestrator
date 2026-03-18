"""
channels/cli_adapter.py — Agents Orchestrator CLI using Typer + Rich.
Task 8.7

Commands:
    agents list          — table of all agents
    agents spawn         — create agent from template
    agents stop          — stop a running agent
    pipelines list       — list recent pipelines
    pipelines create     — start a pipeline with a prompt
    templates list       — show available agent templates
    orchestrator chat    — interactive chat loop
    metrics watch        — live metric stream (Ctrl-C to exit)

Run: python -m channels.cli_adapter --help
     or install as an entry-point and call `agents-orchestrator --help`
"""

from __future__ import annotations

import asyncio
import json
import os
import sys

import httpx
import typer
from rich.console import Console
from rich.live import Live
from rich.table import Table

console = Console()
app = typer.Typer(
    name="agents-orchestrator",
    help="Agents Orchestrator CLI — manage agents, pipelines, and orchestrator.",
    no_args_is_help=True,
)

agents_app = typer.Typer(help="Agent operations.", no_args_is_help=True)
pipelines_app = typer.Typer(help="Pipeline operations.", no_args_is_help=True)
templates_app = typer.Typer(help="Template operations.", no_args_is_help=True)
orchestrator_app = typer.Typer(help="Orchestrator chat.", no_args_is_help=True)
metrics_app = typer.Typer(help="Live metrics.", no_args_is_help=True)

app.add_typer(agents_app, name="agents")
app.add_typer(pipelines_app, name="pipelines")
app.add_typer(templates_app, name="templates")
app.add_typer(orchestrator_app, name="orchestrator")
app.add_typer(metrics_app, name="metrics")

# ── Configuration ─────────────────────────────────────────────────────────────

_DEFAULT_API_URL = os.environ.get("AGENTIC_API_URL", "http://localhost:8000")
_DEFAULT_TOKEN = os.environ.get("AGENTIC_API_TOKEN", "")


def _api_url() -> str:
    return _DEFAULT_API_URL.rstrip("/")


def _headers() -> dict[str, str]:
    token = _DEFAULT_TOKEN
    if not token:
        console.print("[yellow]Warning:[/] AGENTIC_API_TOKEN not set.")
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


def _client() -> httpx.Client:
    return httpx.Client(base_url=_api_url(), headers=_headers(), timeout=30)


# ── agents list ───────────────────────────────────────────────────────────────


@agents_app.command("list")
def agents_list(
    status: str = typer.Option("", help="Filter by status (running/stopped/…)"),
) -> None:
    """Display all agents in a rich table."""
    with _client() as client:
        params = {}
        if status:
            params["status"] = status
        resp = client.get("/agents/", params=params)
        resp.raise_for_status()
        data = resp.json()

    table = Table(title="Agents", show_lines=True)
    table.add_column("Name", style="cyan")
    table.add_column("Template")
    table.add_column("Status", style="green")
    table.add_column("Mode")
    table.add_column("ID", style="dim")

    for agent in data.get("items", data if isinstance(data, list) else []):
        table.add_row(
            agent.get("name", ""),
            agent.get("template_name", ""),
            agent.get("status", ""),
            agent.get("mode", ""),
            str(agent.get("id", ""))[:8],
        )
    console.print(table)


# ── agents spawn ──────────────────────────────────────────────────────────────


@agents_app.command("spawn")
def agents_spawn(
    template: str = typer.Argument(..., help="Template name (e.g. researcher)"),
    name: str = typer.Option("", help="Agent name (auto-generated if blank)"),
    mode: str = typer.Option("isolated", help="Network mode: isolated | collaborative"),
) -> None:
    """Spawn a new agent from a template."""
    payload: dict = {"template_name": template, "mode": mode}
    if name:
        payload["name"] = name

    with _client() as client:
        resp = client.post("/agents/", json=payload)
        resp.raise_for_status()
        agent = resp.json()

    console.print(f"[green]✓[/] Agent [cyan]{agent['name']}[/] spawned — ID: {agent['id']}")


# ── agents stop ───────────────────────────────────────────────────────────────


@agents_app.command("stop")
def agents_stop(
    agent_id: str = typer.Argument(..., help="Agent UUID"),
) -> None:
    """Stop a running agent."""
    with _client() as client:
        resp = client.post(f"/agents/{agent_id}/stop")
        resp.raise_for_status()

    console.print(f"[green]✓[/] Agent {agent_id} stopped.")


# ── pipelines list ────────────────────────────────────────────────────────────


@pipelines_app.command("list")
def pipelines_list(
    limit: int = typer.Option(20, help="Number of pipelines to show"),
) -> None:
    """List recent pipelines."""
    with _client() as client:
        resp = client.get("/pipelines/", params={"limit": limit})
        resp.raise_for_status()
        data = resp.json()

    table = Table(title="Pipelines", show_lines=True)
    table.add_column("Name", style="cyan")
    table.add_column("Status", style="green")
    table.add_column("Channel")
    table.add_column("ID", style="dim")

    for p in data.get("items", data if isinstance(data, list) else []):
        table.add_row(
            p.get("name", ""),
            p.get("status", ""),
            p.get("channel", ""),
            str(p.get("id", ""))[:8],
        )
    console.print(table)


# ── pipelines create ──────────────────────────────────────────────────────────


@pipelines_app.command("create")
def pipelines_create(
    prompt: str = typer.Argument(..., help="User prompt / task description"),
    template_id: str = typer.Option("", help="Pipeline template UUID (optional)"),
) -> None:
    """Create and run a pipeline."""
    payload: dict = {"user_input": prompt, "channel": "cli", "channel_user_id": "cli"}
    if template_id:
        payload["template_id"] = template_id

    with _client() as client:
        resp = client.post("/pipelines/", json=payload)
        resp.raise_for_status()
        pipeline = resp.json()

    console.print(
        f"[green]✓[/] Pipeline created — ID: [cyan]{pipeline['id']}[/], "
        f"status: {pipeline.get('status', 'pending')}"
    )


# ── templates list ────────────────────────────────────────────────────────────


@templates_app.command("list")
def templates_list() -> None:
    """List available agent templates."""
    with _client() as client:
        resp = client.get("/templates/")
        resp.raise_for_status()
        data = resp.json()

    table = Table(title="Agent Templates", show_lines=True)
    table.add_column("Name", style="cyan")
    table.add_column("Version")
    table.add_column("Model")
    table.add_column("Network")

    templates = data if isinstance(data, list) else data.get("templates", [])
    for t in templates:
        spec = t.get("spec", {})
        table.add_row(
            t.get("name", t.get("metadata", {}).get("name", "")),
            t.get("version", t.get("metadata", {}).get("version", "")),
            spec.get("model", ""),
            spec.get("network", {}).get("mode", ""),
        )
    console.print(table)


# ── orchestrator chat ─────────────────────────────────────────────────────────


@orchestrator_app.command("chat")
def orchestrator_chat(
    session_id: str = typer.Option("", help="Existing session UUID (or blank to create)"),
) -> None:
    """Interactive orchestrator chat loop (type 'exit' to quit)."""
    console.print("[bold cyan]Agents Orchestrator Orchestrator Chat[/]")
    console.print("Type your message and press Enter. Type [yellow]exit[/] to quit.\n")

    _session_id = session_id or None

    with _client() as client:
        while True:
            try:
                user_input = console.input("[bold]You:[/] ").strip()
            except (EOFError, KeyboardInterrupt):
                break

            if user_input.lower() in {"exit", "quit", "q"}:
                break
            if not user_input:
                continue

            payload: dict = {"message": user_input}
            if _session_id:
                payload["session_id"] = _session_id

            try:
                resp = client.post("/orchestrator/chat", json=payload)
                resp.raise_for_status()
                result = resp.json()
            except httpx.HTTPStatusError as exc:
                console.print(f"[red]Error:[/] {exc.response.status_code} — {exc.response.text}")
                continue

            _session_id = result.get("session_id", _session_id)
            reply = result.get("reply", result.get("response", "(no response)"))
            console.print(f"[bold green]Agent:[/] {reply}\n")


# ── metrics watch ─────────────────────────────────────────────────────────────


@metrics_app.command("watch")
def metrics_watch(
    interval: float = typer.Option(2.0, help="Refresh interval in seconds"),
) -> None:
    """Stream live system metrics (press Ctrl-C to exit)."""

    async def _stream() -> None:
        import websockets

        ws_url = _api_url().replace("http://", "ws://").replace("https://", "wss://")
        ws_endpoint = f"{ws_url}/metrics/stream"
        token = _DEFAULT_TOKEN

        console.print(f"Connecting to [cyan]{ws_endpoint}[/]…\n")

        try:
            async with websockets.connect(
                ws_endpoint,
                additional_headers={"Authorization": f"Bearer {token}"},
            ) as ws:
                with Live(console=console, refresh_per_second=4) as live:
                    async for raw in ws:
                        try:
                            frame = json.loads(raw)
                        except json.JSONDecodeError:
                            continue

                        table = Table(title="Live Metrics", show_header=True)
                        table.add_column("Metric")
                        table.add_column("Value")

                        server = frame.get("server", {})
                        table.add_row("CPU %", str(server.get("cpu_pct", "—")))
                        table.add_row(
                            "RAM used (GB)", str(server.get("ram_used_gb", "—"))
                        )
                        table.add_row(
                            "Disk free (GB)", str(server.get("disk_free_gb", "—"))
                        )
                        table.add_row(
                            "Agents running",
                            str(frame.get("agents_running", "—")),
                        )

                        live.update(table)
                        await asyncio.sleep(interval)

        except KeyboardInterrupt:
            pass
        except Exception as exc:  # noqa: BLE001
            console.print(f"[red]WebSocket error:[/] {exc}")

    asyncio.run(_stream())


# ── Entry point ───────────────────────────────────────────────────────────────


def main() -> None:
    app()


if __name__ == "__main__":
    main()
