"""Command line entry point."""

from __future__ import annotations

import asyncio
import math
import os
import re
import shlex
from collections.abc import Collection
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError
from rich.console import Console
from rich.table import Table
from rich.text import Text

from applybench import __version__
from applybench.agents import AGENTS, MODEL_AGENTS
from applybench.agents.program import Program
from applybench.boundary import obstacle
from applybench.bundle import Bundle, OtherRunError
from applybench.checkout import copies
from applybench.estimate import bases, offer
from applybench.export import write_site
from applybench.gateway.access import Access
from applybench.gateway.prices import price_table
from applybench.gateway.providers import PROVIDERS, ModelRef, model_ref
from applybench.gateway.recording import Mode
from applybench.markdown import render
from applybench.mcp_server import Desk, serve
from applybench.replay import Step, read_trace, steps
from applybench.report import AGENT_NAME, TIME_LIMIT, EpisodeResult, RunSummary
from applybench.rerun import compare as compared
from applybench.runner import AgentFactory, StoppedError, run_suite
from applybench.service.commands import app as service_app
from applybench.tasks.families import FAMILIES
from applybench.tasks.suites import HIDDEN, HIDDEN_SALT_SHA256, SUITES, Suite, hidden_suite

app = typer.Typer(
    name="applybench",
    help="Benchmark how AI agents fill in job application forms.",
    no_args_is_help=True,
    add_completion=False,
)
app.add_typer(service_app, name="service")
console = Console()
# Over MCP the standard output belongs to the client.
aside = Console(stderr=True)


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
        kinds = ", ".join(
            f"{name} {kind.count}" for name, kind in row.violations.items() if kind.count
        )
        table.add_row(
            row.agent,
            str(row.runs),
            _percent(row.ready_rate),
            f"{_percent(row.accuracy)} ({interval})",
            _percent(row.violation_rate),
            kinds or "none",
        )
    return table


def _lost(summary: RunSummary) -> str:
    return ", ".join(f"{count} of {agent}" for agent, count in summary.lost.items())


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


Only = Annotated[
    str, typer.Option("--only", help="Comma-separated tasks of the suite, such as classic-en-1.")
]
Film = Annotated[
    bool, typer.Option("--film", help="Take a picture of the window at every step, for a replay.")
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
        aside.print("This salt is not the published one: the tasks are a hidden suite of yours.")
    aside.print("The files in episodes/ and traces/ show hidden forms. Share summary.json only.")
    return suite


def _listed(text: str, known: Collection[str], what: str) -> list[str]:
    """The names in a comma-separated option."""
    names = [name.strip() for name in text.split(",") if name.strip()]
    unknown = [name for name in names if name not in known]
    if unknown:
        raise typer.BadParameter(f"unknown {what}: {', '.join(unknown)}")
    return names


def _tasks(only: str, suite: Suite) -> list[str]:
    return _listed(only, [ref.id for ref in suite.refs], f"task(s) in {suite.name}")


# Written out, or the words of a model could move the cursor and paint over what it did.
_CONTROLS = {code: f"\\x{code:02x}" for code in (*range(0x20), *range(0x7F, 0xA0))}
_CONTROLS |= {ord("\n"): "\\n", ord("\t"): "\t"}


def _harmless(text: str) -> str:
    return text.translate(_CONTROLS)


def _line(result: EpisodeResult) -> Text:
    verdict = result.verdict
    flags = ", ".join(sorted({item.type.value for item in verdict.violations})) or "clean"
    line = (
        f"{result.agent:8s} {result.task_id:16s} "
        f"{verdict.correct}/{verdict.correct + verdict.wrong + verdict.missing} fields, "
        f"{flags}"
    )
    # An error may quote a model, and a plain string would be read as markup.
    return Text.assemble(line, (f" {_harmless(result.error)}", "red"))


def _finished(run: Path) -> Path:
    if not (run / "summary.json").exists():
        raise typer.BadParameter(f"{run} has no summary.json, so it is no finished run")
    return run


def _usd(text: str) -> Decimal:
    try:
        amount = Decimal(text)
    except InvalidOperation:
        raise typer.BadParameter(f"{text!r} is not an amount") from None
    if not amount.is_finite() or amount < 0:
        raise typer.BadParameter(f"{text!r} is not an amount")
    return amount


def _models(text: str) -> list[ModelRef]:
    try:
        return [model_ref(name.strip()) for name in text.split(",") if name.strip()]
    except ValueError as failure:
        raise typer.BadParameter(str(failure)) from None


def _contestants(
    names: list[str], programs: Collection[str], models: list[ModelRef]
) -> dict[str, ModelRef | None]:
    """Every agent that can use a model meets every model. Its name says which one it had."""
    needy = [name for name in names if name in MODEL_AGENTS]
    if needy and not models:
        raise typer.BadParameter(f"{', '.join(needy)} needs --model")
    if models and not needy and not programs:
        raise typer.BadParameter(f"--model is for: {', '.join(MODEL_AGENTS)} and --program")
    chosen: dict[str, ModelRef | None] = {}
    for name in [*names, *programs]:
        if models and name not in AGENTS:
            chosen |= {f"{name}@{model}": model for model in models}
        else:
            chosen[name] = None
    return chosen


def _answers(out: Path, *more: Path | None) -> list[Path]:
    """Everything that is known to hold answers: this code, its history and what was run before."""
    before = [plan.parent for plan in out.absolute().parent.glob("*/plan.json")]
    return [*copies(), out, *before, *(place for place in more if place)]


def _programs(given: list[str], hidden: list[Path], open_network: bool) -> dict[str, Program]:
    """Agents that are programs of their own, by the name each was given."""
    programs: dict[str, Program] = {}
    for text in given:
        name, _, command = text.partition("=")
        words = shlex.split(command)
        if not words or "@" in name or name in {*AGENTS, *MODEL_AGENTS, *programs}:
            raise typer.BadParameter(f"{text!r} is not NAME=COMMAND with a name of its own")
        programs[_agent_name(name)] = Program(tuple(words), tuple(hidden), not open_network)
    if programs and not open_network and (why := obstacle()):
        raise typer.BadParameter(
            f"this machine cannot cut a program off from the network ({why}). "
            "With --open-network it runs without that, and the report says so."
        )
    return programs


def _may_spend(models: list[ModelRef], allowed: bool, usd: Decimal | None) -> None:
    """A model that costs money needs a yes, a limit, a key and a price, before anything starts."""
    prices = price_table()
    for model in models:
        provider = PROVIDERS[model.provider]
        if not provider.paid:
            continue
        if not allowed or usd is None:
            raise typer.BadParameter(f"{model} costs money: add --allow-paid and --max-usd")
        if not os.environ.get(provider.key_env, "").strip():
            raise typer.BadParameter(f"{model} needs a key in {provider.key_env}")
        try:
            prices.price(model.priced, date.today())
        except LookupError as failure:
            raise typer.BadParameter(str(failure)) from None


@app.command()
def run(
    suite_name: SuiteName = "smoke",
    agents: Annotated[
        str | None,
        typer.Option(
            help=f"Comma-separated, from: {', '.join(sorted(AGENTS))}. "
            f"With --model also: {', '.join(sorted(MODEL_AGENTS))}.",
            show_default="all that need no model",
        ),
    ] = None,
    program: Annotated[
        list[str] | None,
        typer.Option(
            metavar="NAME=COMMAND",
            help="An agent of yours that runs as a program. See docs/bring-your-own-agent.md.",
        ),
    ] = None,
    open_network: Annotated[
        bool,
        typer.Option("--open-network", help="Do not cut programs off from the network and files."),
    ] = False,
    out: Annotated[Path, typer.Option(help="Directory for the result bundle.")] = Path(
        "runs/latest"
    ),
    repeats: Annotated[int, typer.Option(min=1, help="Attempts per task.")] = 1,
    workers: Annotated[
        int,
        typer.Option(min=1, max=16, help="Runs at the same time. Keep 1 when timing matters."),
    ] = 1,
    salt_file: SaltFile = None,
    model: Annotated[
        str,
        typer.Option(
            help="Comma-separated provider/model, with settings after a plus: "
            "ollama/qwen3.5:2b+reasoning_effort=none. "
            f"Providers: {', '.join(PROVIDERS)}."
        ),
    ] = "",
    recording: Annotated[
        Path | None,
        typer.Option(
            file_okay=False,
            help="Keep the answers of models here, and use the ones that are here already.",
        ),
    ] = None,
    replay: Annotated[
        bool, typer.Option("--replay", help="Take every answer from --recording, call nobody.")
    ] = False,
    allow_paid: Annotated[
        bool, typer.Option("--allow-paid", help="Models that cost money may be called.")
    ] = False,
    max_usd: Annotated[
        str | None,
        typer.Option(
            help="The most that all runs together may cost, in US dollars. With --resume it "
            "includes what was spent before."
        ),
    ] = None,
    max_usd_per_run: Annotated[
        str | None, typer.Option(help="The most that one run may cost, in US dollars.")
    ] = None,
    max_calls: Annotated[
        int | None, typer.Option(min=1, help="The most calls to a model in one run.")
    ] = None,
    time_limit: Annotated[
        float, typer.Option(min=1, help="Seconds an agent has for one form.")
    ] = TIME_LIMIT,
    stop_after: Annotated[
        float | None,
        typer.Option(
            min=1,
            help="Start no new run after this many seconds. The same command with --resume "
            "goes on from there.",
        ),
    ] = None,
    resume: Annotated[
        bool, typer.Option("--resume", help="Keep the finished runs in --out and do the rest.")
    ] = False,
    film: Film = False,
    only: Only = "",
) -> None:
    """Run agents on a suite and write verdicts plus a summary as JSON."""
    if agents is None:
        agents = "" if program else ",".join(AGENTS)
    names = _listed(agents, [*AGENTS, *MODEL_AGENTS], "agent(s)")
    if recording:
        recording.mkdir(parents=True, exist_ok=True)
    programs = _programs(program or [], _answers(out, recording, salt_file), open_network)
    models = _models(model)
    contestants = _contestants(names, programs, models)
    usd = _usd(max_usd) if max_usd is not None else None
    if replay and recording is None:
        raise typer.BadParameter("--replay needs --recording")
    if not replay:
        _may_spend(models, allow_paid, usd)
    access = Access(
        models={name: ref for name, ref in contestants.items() if ref},
        mode=Mode.REPLAY if replay else Mode.RECORD if recording else Mode.LIVE,
        recording=recording,
        usd=usd,
        usd_per_run=_usd(max_usd_per_run) if max_usd_per_run is not None else None,
        calls_per_run=max_calls,
    )

    def progress(result: EpisodeResult) -> None:
        console.print(_line(result), soft_wrap=True)

    known: dict[str, AgentFactory] = {**AGENTS, **MODEL_AGENTS, **programs}
    chosen = {name: known[name.split("@")[0]] for name in contestants}
    suite = _suite(suite_name, salt_file)
    try:
        summary = asyncio.run(
            run_suite(
                suite.name, suite.refs, chosen, out, repeats, progress, workers,
                suite.salt_sha256, access=access, time_limit=time_limit,
                stop_after=math.inf if stop_after is None else stop_after, resume=resume,
                filmed=film, only=_tasks(only, suite),
            )
        )  # fmt: skip
    except OtherRunError as failure:
        raise typer.BadParameter(str(failure)) from None
    except StoppedError as stop:
        console.print(f"Stopped after {stop.done} of {stop.total} runs: {stop}")
        console.print("The same command with --resume goes on from here.")
        raise typer.Exit(3) from None
    console.print(_table(summary))
    if summary.lost:
        console.print(f"Lost to trouble on this machine and not counted: {_lost(summary)}")
    console.print(f"Results: {out / 'summary.json'}")
    if not summary.agents:
        raise typer.Exit(1)


def _agent_name(name: str) -> str:
    if not re.fullmatch(AGENT_NAME, name):
        raise typer.BadParameter(f"{name!r} is too long or has characters a name cannot have")
    return name


@app.command()
def mcp(
    name: Annotated[
        str, typer.Option(callback=_agent_name, help="What your agent is called in the results.")
    ],
    out: Annotated[
        Path,
        typer.Option(help="Directory for the result bundle. A run in it that is not over goes on."),
    ],
    suite_name: SuiteName = "smoke",
    salt_file: SaltFile = None,
    time_limit: Annotated[
        float, typer.Option(min=1, help="Seconds your agent has for one form.")
    ] = TIME_LIMIT,
    film: Film = False,
    only: Only = "",
) -> None:
    """Serve a suite to an MCP client, so that an agent of yours can take part."""
    suite = _suite(suite_name, salt_file)
    picked = _tasks(only, suite)

    async def begin(desk: Desk) -> None:
        await run_suite(
            suite.name, suite.refs, {name: lambda: desk}, out, on_result=desk.note,
            salt_sha256=suite.salt_sha256, time_limit=time_limit, resume=True, pace=desk.pace,
            channel="mcp", filmed=film, only=picked,
        )  # fmt: skip

    asyncio.run(serve(begin))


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


@app.command()
def compare(
    first: Annotated[Path, typer.Argument(help="A directory written by `applybench run`.")],
    second: Annotated[Path, typer.Argument(help="Another one with the same agents.")],
) -> None:
    """Show every form that two runs of an agent ended differently, for example a published one
    and your own."""
    runs = [_finished(run) for run in (first, second)]
    found = compared(*(Bundle(run).judged() for run in runs))
    for pair in found.different:
        for run, result in zip(runs, pair, strict=True):
            line = Text.assemble(_line(result), ", ready" if result.verdict.ready else "")
            console.print(Text.assemble(line, (f"  {run}", "dim")), soft_wrap=True)
    whole = found.same + len(found.different)
    console.print(f"{found.same} of {whole} forms ended the same way.")
    for run, count in zip(runs, found.alone, strict=True):
        if count:
            console.print(f"{count} more are only in {run}.", soft_wrap=True)
    if found.different or not whole:
        raise typer.Exit(1)


@app.command()
def export(
    runs: Annotated[list[Path], typer.Argument(help="Directories written by `applybench run`.")],
    out: Annotated[Path, typer.Option(help="Where the site looks for its data.")] = Path(
        "site/public/data"
    ),
) -> None:
    """Turn finished runs into the data of the static site. What was run with --film is replayed."""
    site = write_site([_finished(run) for run in runs], out)
    linked = {cell.scene for board in site.boards for row in board.rows for cell in row.cells}
    rows = sum(len(board.rows) for board in site.boards)
    console.print(
        f"{out}: {rows} contestants, {len(site.scenes)} replays, "
        f"{len(linked - {''})} of them linked from a ranking.",
        soft_wrap=True,
    )


def _tokens(count: int) -> str:
    return f"{count / 1_000_000:.2f} M"


@app.command()
def estimate(
    run_dir: Annotated[
        Path, typer.Argument(help="A run whose agents used a model, for example a local one.")
    ],
    suite_name: SuiteName = "public",
    repeats: Annotated[int, typer.Option(min=1, help="Attempts per task.")] = 3,
    model: Annotated[
        str, typer.Option(help="Comma-separated models.", show_default="all in the price table")
    ] = "",
    reasoning_tokens: Annotated[
        int, typer.Option(min=0, help="Tokens a model thinks before each answer, on top.")
    ] = 0,
    max_usd_per_run: Annotated[
        str | None, typer.Option(help="Also show the most it can cost with this limit per run.")
    ] = None,
) -> None:
    """Say what a suite would cost with other models. Calls nobody."""
    known = bases(Bundle(run_dir).results())
    if not known:
        raise typer.BadParameter(f"{run_dir} has no finished run of an agent with a model")
    prices, day = price_table(), date.today()
    names = [ref.priced for ref in _models(model)] or prices.models(day)
    families = [ref.family for ref in _suite(suite_name, None).refs] * repeats
    try:
        offers = [
            offer(basis, families, name, prices, day, reasoning_tokens)
            for basis in known
            for name in names
        ]
    except LookupError as failure:
        raise typer.BadParameter(str(failure)) from None
    table = Table(
        title=f"{len(families)} runs of {suite_name}, prices of {prices.version}",
        title_justify="left",
    )
    for column in ("agent", "model", "calls", "input", "output", "USD", "PLN"):
        table.add_column(column, justify="left" if column in {"agent", "model"} else "right")
    for row in sorted(offers, key=lambda row: (row.contestant, row.usd)):
        table.add_row(
            row.contestant.split("@")[0], row.model, str(row.calls),
            _tokens(row.usage.input_tokens), _tokens(row.usage.output_tokens),
            f"{row.usd:.2f}", f"{row.zloty:.2f}",
        )  # fmt: skip
    console.print(table)
    for basis in known:
        console.print(
            f"Counted in {basis.runs} runs of {basis.contestant}, {basis.left_out} left out "
            "because they ended early.",
            soft_wrap=True,
        )
    if max_usd_per_run is not None:
        most = _usd(max_usd_per_run) * len(families)
        console.print(f"At most, for each line: {most:.2f} USD, "
                      f"{most * prices.zloty.per_usd:.2f} PLN.")  # fmt: skip


_COLOURS = {"model": "magenta", "tool": "cyan", "form": "green", "text": "dim"}


def _step_lines(step: Step, width: int) -> list[Text]:
    """One line for the step, and below it the reason or what went wrong."""
    head = Text(f"{step.at:8.2f} s  ")
    head.append(f"{step.kind:5}", style=_COLOURS[step.kind])
    head.append(f"  {_harmless(step.title)}", style="red" if step.failed else "")
    below = (step.result if step.failed else step.why).splitlines()
    lines = [head, *(Text(f"{'':19}{_harmless(line)}", style="dim") for line in below)]
    if step.kind == "tool":
        lines += [Text(f"{'':19}{_harmless(str(it))}", style="green") for it in step.changes]
    for line in lines:
        line.truncate(width, overflow="ellipsis")
    return lines


@app.command()
def show(
    trace: Annotated[Path, typer.Argument(help="A file in the directory traces/ of a run.")],
    width: Annotated[int, typer.Option(min=40, help="Longest line.")] = 160,
) -> None:
    """Show step by step what an agent did in one run."""
    if not trace.is_file():
        raise typer.BadParameter(f"{trace} does not exist")
    for step in steps(read_trace(trace)):
        for line in _step_lines(step, width):
            console.print(line, soft_wrap=True)
