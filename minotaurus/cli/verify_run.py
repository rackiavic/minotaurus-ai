"""`minotaurus verify-run <run folder>`: check a finished run's bundles and mazes."""

from pathlib import Path
from typing import Annotated

import typer


def run(
    run_dir: Annotated[
        Path,
        typer.Argument(help="A run folder with seed-N folders.", exists=True, file_okay=False),
    ],
    config: Annotated[
        Path | None, typer.Option(help="The run's config.json, to compare its mazes.")
    ] = None,
    against: Annotated[
        list[Path] | None,
        typer.Option(help="A held-out maze set the run must not share a maze with. Repeatable."),
    ] = None,
    expect_unsigned: Annotated[
        bool, typer.Option("--expect-unsigned", help="Fail if a bundle is signed.")
    ] = False,
    json_out: Annotated[
        Path | None, typer.Option("--json", help="Also write every check to this file.")
    ] = None,
) -> None:
    """Check every seed's bundle, and that no practice, check or test maze is in a held-out set.

    Reads files only. Exit code 0: all good. 1: a problem. 2: bad arguments or an unreadable file.
    """
    from minotaurus.run_check import RunCheckError, check_run, report_json, report_text

    try:
        report = check_run(run_dir, config, against, expect_unsigned)
    except RunCheckError as exc:
        typer.echo(f"minotaurus: cannot verify: {exc}", err=True)
        raise typer.Exit(2) from exc
    typer.echo(report_text(report))
    if json_out is not None:
        try:
            json_out.write_text(report_json(report))
        except OSError as exc:
            typer.echo(f"minotaurus: cannot write {json_out}: {exc}", err=True)
            raise typer.Exit(2) from exc
    if not report.ok:
        raise typer.Exit(1)
