"""Interactive CLI for the enterprise QnA agent."""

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

from fmcg_agent.domain import DomainContext, get_domain  # noqa: E402
from fmcg_agent.graph import ask  # noqa: E402
from fmcg_agent.progress import set_console_callback  # noqa: E402
from fmcg_agent.semantic.layer import get_capability_card, is_agent_ready  # noqa: E402
from fmcg_agent.telemetry import read_events  # noqa: E402

console = Console()


def _print_greeting(domain: DomainContext) -> None:
    """Warm startup greeting (no LLM call)."""
    name = domain.domain_name
    if domain.ingested:
        intro = (
            f"Hi — I'm the **FMCG analytics** assistant for **{name}**.\n\n"
            f"I can help with {domain.scope}."
        )
    else:
        intro = (
            f"Hi — I'm the **FMCG analytics** assistant ({name}).\n\n"
            "Ingest an FMCG dataset to specialize further:\n"
            "`make ingest DIR=./inbox/novacare_fmcg`"
        )
    card = (get_capability_card() or "").strip()
    if card:
        # Keep greeting short: first ~12 non-empty lines of the capability card
        lines = [ln for ln in card.splitlines() if ln.strip()][:12]
        card_block = "\n".join(lines)
        intro += f"\n\n### What I cover\n{card_block}"
    tips = list(domain.example_questions)[:3]
    if tips:
        intro += "\n\n**Try asking:**\n" + "\n".join(f"- {t}" for t in tips)
    intro += "\n\nType a question when ready (`/new` new thread, `/exit` quit)."
    console.print()
    console.print(Markdown(intro))
    console.print()


def main() -> None:
    parser = argparse.ArgumentParser(description="Enterprise analytics QnA CLI")
    parser.add_argument("--thread", default=None, help="Resume thread id")
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Hide live progress lines (still written to runs/process.log)",
    )
    args = parser.parse_args()
    thread_id = args.thread or str(uuid.uuid4())[:8]
    log_path = ROOT / "runs" / "process.log"
    domain = get_domain()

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
    mode = "ingested domain" if domain.ingested else "generic (no ingest yet)"

    console.print(
        Panel(
            f"[bold]{domain.domain_name}[/bold] QnA — thread [bold]{thread_id}[/bold]\n"
            f"Mode: {mode}\n"
            "Type a question, `/new` for a fresh thread, `/exit` to quit.\n"
            f"Live progress on; full trace → [bold]{log_path}[/bold]"
            f"{ready_note}",
            title="enterprise-qna-agent",
        )
    )
    _print_greeting(domain)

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
            _print_greeting(get_domain())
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
