"""Interactive CLI for the NovaCare QnA agent."""

from __future__ import annotations

import argparse
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from dotenv import load_dotenv
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel

load_dotenv(ROOT / ".env")

from fmcg_agent.graph import ask  # noqa: E402
from fmcg_agent.progress import set_console_callback  # noqa: E402
from fmcg_agent.semantic.layer import is_agent_ready  # noqa: E402
from fmcg_agent.telemetry import read_events  # noqa: E402

console = Console()


def main() -> None:
    parser = argparse.ArgumentParser(description="NovaCare FMCG QnA CLI")
    parser.add_argument("--thread", default=None, help="Resume thread id")
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Hide live progress lines (still written to runs/process.log)",
    )
    args = parser.parse_args()
    thread_id = args.thread or str(uuid.uuid4())[:8]
    log_path = ROOT / "runs" / "process.log"

    if not args.quiet:
        set_console_callback(
            lambda msg: console.print(f"[dim yellow]… {msg}[/dim yellow]")
        )

    ready_note = ""
    if not is_agent_ready():
        ready_note = (
            "\n[yellow]Semantic manifest is pending review — "
            "run [bold]make ingest-accept[/bold] after checking "
            "data/semantic/manifest.yaml[/yellow]"
        )

    console.print(
        Panel(
            f"NovaCare QnA agent — thread [bold]{thread_id}[/bold]\n"
            "Type a question, `/new` for a fresh thread, `/exit` to quit.\n"
            f"Live progress on; full trace → [bold]{log_path}[/bold]"
            f"{ready_note}",
            title="fmcg-qna-agent",
        )
    )

    while True:
        try:
            q = console.input("[bold cyan]you>[/bold cyan] ").strip()
        except (EOFError, KeyboardInterrupt):
            console.print("\nbye")
            break
        if not q:
            continue
        if q in {"/exit", "/quit"}:
            break
        if q == "/new":
            thread_id = str(uuid.uuid4())[:8]
            console.print(f"[dim]new thread {thread_id}[/dim]")
            continue
        if q in {"/log", "/logs"}:
            console.print(f"[dim]Process log: {log_path}[/dim]")
            if log_path.exists():
                tail = log_path.read_text().splitlines()[-40:]
                console.print("\n".join(tail) or "(empty)")
            continue

        t0 = time.perf_counter()
        before = len(read_events())
        console.print("[dim]Working…[/dim]")
        try:
            result = ask(q, thread_id=thread_id)
        except Exception as e:  # noqa: BLE001
            console.print(f"[red]Error:[/red] {e}")
            console.print(f"[dim]See trace in {log_path}[/dim]")
            continue
        latency = int((time.perf_counter() - t0) * 1000)
        answer = result.get("final_answer") or "(no answer)"
        console.print(Markdown(answer))

        events = read_events()[before:]
        cost = sum(float(e.get("cost_usd") or 0) for e in events)
        console.print(
            f"[dim]latency={latency}ms  est_cost=${cost:.4f}  "
            f"llm_calls={len(events)}  assumptions={result.get('assumptions')}\n"
            f"trace → {log_path}[/dim]"
        )


if __name__ == "__main__":
    main()
