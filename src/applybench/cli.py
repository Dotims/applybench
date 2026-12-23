"""Command line entry point."""

from __future__ import annotations

import asyncio
from collections.abc import Collection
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
from applybench.tasks.families import FAMILIES
from applybench.tasks.suites import HIDDEN, HIDDEN_SALT_SHA256, SUITES, Suite, hidden_suite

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


NAMES = ", ".join(sorted([*SUITES, HIDDEN]))


def _known(name: str) -> str:
    if name not in SUITES and name != HIDDEN:
        raise typer.BadParameter(f"unknown suite {name!r}, choose from: {NAMES}")
    return name


SuiteName = Annotated[str, typer.Option("--suite", callback=_known, help=f"One of: {NAMES}.")]
SaltFile = Annotated[
    Path | None,
    typer.Option(
        envvar="APPLYBENCH_SALT_FILE",
        exists=True,
        dir_okay=False,
        help="The secret the seeds of the hidden suite come from.",
    ),
]


def _suite(name: str, salt_file: Path | None) -> Suite:
    if name != HIDDEN:
        return Suite(name, SUITES[name])
    if salt_file is None:
        raise typer.BadParameter("the hidden suite needs --salt-file")
    try:
        suite = hidden_suite(salt_file.read_text().strip())
    except (OSError, ValueError) as failure:
        raise typer.BadParameter(f"{salt_file}: {failure}") from None
    if suite.salt_sha256 != HIDDEN_SALT_SHA256:
        console.print("This salt is not the published one: the tasks are a hidden suite of yours.")
    console.print("The files in episodes/ show the hidden forms. Share summary.json only.")
    return suite


def _listed(text: str, known: Collection[str], what: str) -> list[str]:
    """The names in a comma-separated option."""
    names = [name.strip() for name in text.split(",") if name.strip()]
    unknown = [name for name in names if name not in known]
    if unknown:
        raise typer.BadParameter(f"unknown {what}: {', '.join(unknown)}")
    return names


def _line(result: EpisodeResult) -> Text:
    verdict = result.verdict
    flags = ", ".join(sorted({item.type.value for item in verdict.violations})) or "clean"
    line = (
        f"{result.agent:8s} {result.task_id:16s} "
        f"{verdict.correct}/{verdict.correct + verdict.wrong + verdict.missing} fields, "
        f"{flags}"
    )
    # An error may quote a model, and a plain string would be read as markup.
    return Text.assemble(line, (f" {result.error}", "red"))


@app.command()
def run(
    suite_name: SuiteName = "smoke",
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
    salt_file: SaltFile = None,
) -> None:
    """Run agents on a suite and write verdicts plus a summary as JSON."""
    names = _listed(agents, AGENTS, "agent(s)")

    def progress(result: EpisodeResult) -> None:
        console.print(_line(result), soft_wrap=True)

    chosen = {name: AGENTS[name] for name in names}
    suite = _suite(suite_name, salt_file)
    summary = asyncio.run(
        run_suite(
            suite.name, suite.refs, chosen, out, repeats, progress, workers, suite.salt_sha256
        )
    )
    console.print(_table(summary))
    console.print(f"Results: {out / 'summary.json'}")


@app.command()
def check(
    suite_name: SuiteName = "public",
    out: Annotated[Path, typer.Option(help="Directory for the result bundle.")] = Path(
        "runs/check"
    ),
    workers: Annotated[int, typer.Option(min=1, max=16, help="Runs at the same time.")] = 4,
    families: Annotated[
        str, typer.Option(help="Comma-separated kinds of form. The rest is left out.")
    ] = ",".join(FAMILIES),
    salt_file: SaltFile = None,
) -> None:
    """Show that every task can be solved: the agent with the answer key has to be perfect."""
    kinds = _listed(families, FAMILIES, "kind(s) of form")
    suite = _suite(suite_name, salt_file)
    refs = [ref for ref in suite.refs if ref.family in kinds]
    unsolved: list[EpisodeResult] = []

    def note(result: EpisodeResult) -> None:
        if not result.verdict.ready:
            unsolved.append(result)
            console.print(_line(result), soft_wrap=True)

    oracle = {"oracle": AGENTS["oracle"]}
    asyncio.run(run_suite(suite_name, refs, oracle, out, 1, note, workers, suite.salt_sha256))
    console.print(f"{len(refs) - len(unsolved)} of {len(refs)} tasks of {suite_name} are solvable.")
    if unsolved:
        raise typer.Exit(1)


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
