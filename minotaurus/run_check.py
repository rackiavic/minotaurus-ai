"""Check a finished training run: its bundles, and that its mazes are not in a held-out set.

Reads files only. Never trains, plays a maze, or changes anything. Used by `minotaurus verify-run`.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, RootModel, ValidationError

from minotaurus.bundle import BRAIN_NAME, BundleError, bundle_file_name, read_bundle
from minotaurus.engine.generate import generated_level_from_id
from minotaurus.engine.levels import LevelError
from minotaurus.engine.pools import walls
from minotaurus.trainer.config import ConfigFile

Layout = tuple[str, ...]


class RunCheckError(ValueError):
    """The check cannot be made (a missing or unreadable file). The message says why."""


class HeldOutMaze(BaseModel):
    # Other fields in the file (scores, for example) are ignored, never read.
    model_config = ConfigDict(extra="ignore")

    id: str
    grid: list[str]


class HeldOutFile(RootModel[dict[str, list[HeldOutMaze]]]):
    """A held-out maze set: {"<size>": [{"id": ..., "grid": [...]}, ...]}."""


class BundleCheck(BaseModel):
    """One bundle of the run, or a seed folder that has none (`bundle` is None)."""

    seed_dir: str
    bundle: str | None = None
    bundle_sha256: str | None = None
    sha256_in_tar: str | None = None
    sha256_in_manifest: str | None = None  # the manifest's brain_id
    sha256_on_disk: str | None = None
    signer: str | None = None
    problems: list[str] = Field(default_factory=list)


class PoolCheck(BaseModel):
    """One pool of the config: how many mazes per size, and how many are in each held-out set."""

    pool: str
    mazes: int
    per_size: dict[int, int]
    shared: dict[str, int]  # held-out file -> mazes of this pool with the same walls


class RunReport(BaseModel):
    run_dir: str
    bundles: list[BundleCheck]
    pools: list[PoolCheck] = Field(default_factory=list)
    problems: list[str] = Field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems


def _sha(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def _read(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError as exc:
        raise RunCheckError(f"cannot read {path}: {exc}") from exc


# ---- bundles ----


def seed_folders(run_dir: Path) -> list[Path]:
    """Every seed-N folder of the run, by seed number."""
    found = []
    for path in run_dir.rglob("seed-*"):
        number = path.name.removeprefix("seed-")
        if path.is_dir() and number.isdigit():
            found.append((int(number), str(path), path))
    found.sort()
    folders = []
    for _, _, path in found:
        folders.append(path)
    return folders


def check_seed(
    seed_dir: Path, settings: dict | None = None, expect_unsigned: bool = False
) -> list[BundleCheck]:
    """Check every bundle of one seed folder (a folder can have an unsigned and a signed one).

    With `settings` (a config's maze settings) the bundle's own config must have the same ones.
    """
    checks = []
    for signed in (False, True):
        path = seed_dir / bundle_file_name(signed)
        if path.is_file():
            checks.append(_check_bundle(path, seed_dir, settings, expect_unsigned))
    if not checks:
        missing = BundleCheck(seed_dir=str(seed_dir))
        missing.problems.append(f"{seed_dir}: no bundle")
        checks.append(missing)
    return checks


def _check_bundle(
    path: Path, seed_dir: Path, settings: dict | None, expect_unsigned: bool
) -> BundleCheck:
    data = _read(path)
    check = BundleCheck(seed_dir=str(seed_dir), bundle=str(path), bundle_sha256=_sha(data))
    try:
        bundle = read_bundle(data)  # the same checks the server makes
    except BundleError as exc:
        check.problems.append(f"{path}: {exc}")
        return check
    check.signer = bundle.signer
    check.sha256_in_tar = _sha(bundle.files[BRAIN_NAME])
    check.sha256_in_manifest = bundle.manifest.brain_id
    brain_file = seed_dir / BRAIN_NAME
    if not brain_file.is_file():
        check.problems.append(f"{seed_dir}: no {BRAIN_NAME}")
    else:
        check.sha256_on_disk = _sha(_read(brain_file))
        if check.sha256_on_disk != check.sha256_in_tar:
            check.problems.append(f"{path}: {BRAIN_NAME} in the bundle is not the one on disk")
    # read_bundle makes the next two checks too; they are repeated so a change there cannot hide
    if check.sha256_in_tar != check.sha256_in_manifest:
        check.problems.append(f"{path}: brain_id is not the sha256 of {BRAIN_NAME}")
    for entry in bundle.manifest.files:
        if entry.name == BRAIN_NAME and entry.sha256 != check.sha256_in_tar:
            check.problems.append(f"{path}: the manifest lists another sha256 for {BRAIN_NAME}")
    if expect_unsigned and bundle.signer is not None:
        check.problems.append(f"{path}: the bundle is signed by {bundle.signer}")
    if settings is not None and bundle.config.pool_settings() != settings:
        check.problems.append(f"{path}: trained on other mazes than the config names")
    return check


# ---- shared mazes ----


def load_config(path: Path) -> ConfigFile:
    try:
        config = ConfigFile.model_validate_json(_read(path))
    except ValidationError as exc:
        raise RunCheckError(f"{path} is not a valid config: {exc}") from exc
    if config.pool_settings() is None:
        raise RunCheckError(f"{path} has no generated mazes, so there is nothing to compare")
    return config


def held_out_layouts(path: Path) -> set[Layout]:
    """The wall layouts of a held-out set, each maze rebuilt from its id and compared with its grid."""
    try:
        sizes = HeldOutFile.model_validate_json(_read(path)).root
    except ValidationError as exc:
        raise RunCheckError(f"{path} is not a maze set: {exc}") from exc
    layouts = set()
    for mazes in sizes.values():
        for maze in mazes:
            try:
                level = generated_level_from_id(maze.id)
            except LevelError as exc:
                raise RunCheckError(f"{path}: {maze.id}: {exc}") from exc
            if level is None:
                raise RunCheckError(f"{path}: {maze.id!r} is not the id of a generated maze")
            if list(level.grid) != maze.grid:
                raise RunCheckError(f"{path}: {maze.id} is not the maze this version generates")
            layouts.add(walls(level))
    if not layouts:
        raise RunCheckError(f"{path} has no mazes")
    return layouts


def check_pools(config: ConfigFile, held_out: dict[str, set[Layout]]) -> list[PoolCheck]:
    """The practice, check and test pools (and any curriculum stages) against every held-out set."""
    try:
        pools = config.resolve_pools()
        stages = config.resolve_stages(pools)
    except LevelError as exc:
        raise RunCheckError(f"cannot make the mazes of the config: {exc}") from exc
    named = [("practice", pools.train), ("check", pools.validation), ("test", pools.test)]
    if stages is not None:
        for number, levels in enumerate(
            stages[:-1], start=1
        ):  # the last stage is the practice pool
            named.append((f"stage {number}", levels))
    checks = []
    for name, levels in named:
        per_size: dict[int, int] = {}
        shared: dict[str, int] = {}
        for set_name in held_out:
            shared[set_name] = 0
        for level in levels:
            per_size[level.width] = per_size.get(level.width, 0) + 1
            layout = walls(level)
            for set_name, layouts in held_out.items():
                if layout in layouts:
                    shared[set_name] += 1
        checks.append(PoolCheck(pool=name, mazes=len(levels), per_size=per_size, shared=shared))
    return checks


# ---- the whole run ----


def check_run(
    run_dir: Path,
    config_path: Path | None = None,
    against: list[Path] | None = None,
    expect_unsigned: bool = False,
) -> RunReport:
    """Every check. Raises RunCheckError when a check cannot be made; problems are in the report."""
    folders = seed_folders(run_dir)
    if not folders:
        raise RunCheckError(f"{run_dir} has no seed-N folders")
    against = against or []
    if (config_path is None) != (not against):
        raise RunCheckError("the config and at least one held-out set are needed together")
    config = None
    settings = None
    held_out: dict[str, set[Layout]] = {}
    if config_path is not None:
        config = load_config(config_path)
        settings = config.pool_settings()
        for path in against:
            held_out[str(path)] = held_out_layouts(path)

    report = RunReport(run_dir=str(run_dir), bundles=[])
    for folder in folders:
        for check in check_seed(folder, settings, expect_unsigned):
            report.bundles.append(check)
            report.problems.extend(check.problems)
    if config is not None:
        report.pools = check_pools(config, held_out)
        for pool in report.pools:
            for set_name, count in pool.shared.items():
                if count > 0:
                    report.problems.append(f"{pool.pool} pool: {count} mazes are in {set_name}")
    return report


def _short(value: str | None) -> str:
    if value is None:
        return "-"
    return value[:12]


def report_text(report: RunReport) -> str:
    """The report as Markdown tables; the last line is OK or FAILED: <n> problems."""
    lines = [
        "| bundle | brain in tar | manifest | brain on disk | signer | ok |",
        "|---|---|---|---|---|---|",
    ]
    for check in report.bundles:
        ok = "no" if check.problems else "yes"
        lines.append(
            f"| {check.bundle or check.seed_dir} | {_short(check.sha256_in_tar)} | "
            f"{_short(check.sha256_in_manifest)} | {_short(check.sha256_on_disk)} | "
            f"{check.signer or '-'} | {ok} |"
        )
    if report.pools:
        lines.append("")
        lines.append("| pool | mazes | per size | shared |")
        lines.append("|---|---|---|---|")
        for pool in report.pools:
            sizes = []
            for size, count in sorted(pool.per_size.items()):
                sizes.append(f"{size}: {count}")
            shared = []
            for set_name, count in pool.shared.items():
                shared.append(f"{set_name}: {count}")
            lines.append(
                f"| {pool.pool} | {pool.mazes} | {', '.join(sizes)} | {', '.join(shared)} |"
            )
    lines.append("")
    for problem in report.problems:
        lines.append(f"- {problem}")
    if report.ok:
        lines.append("OK")
    else:
        lines.append(f"FAILED: {len(report.problems)} problems")
    return "\n".join(lines)


def report_json(report: RunReport) -> str:
    data = report.model_dump()
    data["ok"] = report.ok
    return json.dumps(data, indent=2) + "\n"
