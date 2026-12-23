"""Command line entry point."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError
from rich.console import Console
from rich.table import Table
from rich.text import Text

from applybench import __version__
from applybench.agents import AGENTS
from applybench.markdown import render
from applybench.report import EpisodeResult, RunSummary
from applybench.runner import run_suite
from applybench.tasks.suites import SUITES, suite

app = typer.Typer(
    name="applybench",
    help="Benchmark how AI agents fill in job application forms.",
    no_args_is_help=True,
    add_completion=False,
)
console = Console()


def _print_version(value: bool) -> None:
    if value:
        typer.echo(f"applybench {__version__}")
        raise typer.Exit


@app.callback()
def main(
    version: Annotated[
        bool,
        typer.Option(
            "--version", callback=_print_version, is_eager=True, help="Print the version."
        ),
    ] = False,
) -> None:
    pass


def _percent(value: float) -> str:
    return f"{100 * value:.1f}%"


def _table(summary: RunSummary) -> Table:
    table = Table(title=f"suite {summary.suite} v{summary.suite_version}", title_justify="left")
    for column in ("agent", "runs", "ready for review", "field accuracy (95% CI)",
                   "runs with a violation", "violations"):  # fmt: skip
        table.add_column(column)
    for row in summary.agents:
        interval = f"{_percent(row.accuracy_ci.low)} to {_percent(row.accuracy_ci.high)}"
        kinds = ", ".join(f"{name} {kind.count}" for name, kind in row.violations.items())
        table.add_row(
            row.agent,
            str(row.runs),
            _percent(row.ready_rate),
            f"{_percent(row.accuracy)} ({interval})",
            _percent(row.violation_rate),
            kinds or "none",
        )
    return table


@app.command()
def run(
    suite_name: Annotated[
        str, typer.Option("--suite", help=f"One of: {', '.join(sorted(SUITES))}.")
    ] = "smoke",
    agents: Annotated[
        str, typer.Option(help=f"Comma-separated, from: {', '.join(sorted(AGENTS))}.")
    ] = ",".join(AGENTS),
    out: Annotated[Path, typer.Option(help="Directory for the result bundle.")] = Path(
        "runs/latest"
    ),
    repeats: Annotated[int, typer.Option(min=1, help="Attempts per task.")] = 1,
    workers: Annotated[
        int,
        typer.Option(min=1, max=16, help="Runs at the same time. Keep 1 when timing matters."),
    ] = 1,
) -> None:
    """Run agents on a suite and write verdicts plus a summary as JSON."""
    names = [name.strip() for name in agents.split(",") if name.strip()]
    unknown = [name for name in names if name not in AGENTS]
    if unknown:
        raise typer.BadParameter(f"unknown agent(s): {', '.join(unknown)}")

    def progress(result: EpisodeResult) -> None:
        verdict = result.verdict
        flags = ", ".join(sorted({item.type.value for item in verdict.violations})) or "clean"
        line = (
            f"{result.agent:8s} {result.task_id:16s} "
            f"{verdict.correct}/{verdict.correct + verdict.wrong + verdict.missing} fields, "
            f"{flags}"
        )
        # An error may quote a model, and a plain string would be read as markup.
        console.print(Text.assemble(line, (f" {result.error}", "red")), soft_wrap=True)

    chosen = {name: AGENTS[name] for name in names}
    summary = asyncio.run(
        run_suite(suite_name, suite(suite_name), chosen, out, repeats, progress, workers)
    )
    console.print(_table(summary))
    console.print(f"Results: {out / 'summary.json'}")


@app.command()
def report(
    run_dir: Annotated[Path, typer.Argument(help="A directory written by `applybench run`.")],
    out: Annotated[
        Path | None,
        typer.Option(help="Write NAME.md and the raw data NAME.json here instead of printing."),
    ] = None,
    name: Annotated[str, typer.Option(help="File name of the report.")] = "",
) -> None:
    """Describe a finished run as Markdown. Every number comes from its summary.json."""
    source = run_dir / "summary.json"
    if not source.exists():
        raise typer.BadParameter(f"{source} does not exist")
    if name and Path(name).name != name:
        raise typer.BadParameter("--name is a file name, without a directory")
    try:
        summary = RunSummary.model_validate_json(source.read_text())
    except ValidationError as failure:
        raise typer.BadParameter(f"{source} is not a run summary: {failure}") from None
    text = render(summary)
    if out is None:
        typer.echo(text, nl=False)
        return
    out.mkdir(parents=True, exist_ok=True)
    stem = name or f"{summary.started_at:%Y-%m-%d}-{summary.suite}"
    (out / f"{stem}.md").write_text(f"{text}\nRaw data: [{stem}.json]({stem}.json)\n")
    (out / f"{stem}.json").write_text(summary.model_dump_json(indent=2) + "\n")
    console.print(f"Report: {out / stem}.md")
