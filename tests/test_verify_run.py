"""`minotaurus verify-run`: bundles and shared mazes of a finished run."""

import json
import shutil
from pathlib import Path

import pytest
from typer.testing import CliRunner

from minotaurus.bundle import build_bundle
from minotaurus.cli import app
from minotaurus.engine.generate import generate_maze
from minotaurus.engine.pools import walls
from minotaurus.run_check import check_run, seed_folders
from minotaurus.trainer.config import ConfigFile
from minotaurus.trainer.train import train
from tests.test_trainer import small_qtable_config

runner = CliRunner()


def run_config() -> dict:
    data = small_qtable_config(episodes=2)
    data["levels"] = {
        "generated": {"size": 9, "maze_seed": 1, "train": 4, "validation": 2, "test": 2}
    }
    data["eval_every"] = 0
    return data


@pytest.fixture(scope="module")
def trained(tmp_path_factory) -> Path:
    """One seed folder with its bundle, made once (a few tries of a Q-table)."""
    config = ConfigFile.model_validate(run_config())
    folder = train(config, config.resolve_levels(), tmp_path_factory.mktemp("trained"))
    build_bundle(folder, folder / "bundle.tar")
    return folder


@pytest.fixture
def run_dir(trained, tmp_path) -> Path:
    """A run with two seed folders that a test may change."""
    base = tmp_path / "run"
    for seed in (1, 2):
        shutil.copytree(trained, base / "20260101-000000" / f"seed-{seed}")
    return base


@pytest.fixture
def config_file(tmp_path) -> Path:
    path = tmp_path / "config.json"
    path.write_text(json.dumps(run_config()))
    return path


def write_set(path: Path, levels) -> Path:
    mazes: dict[str, list] = {}
    for level in levels:
        item = {"id": level.id, "grid": list(level.grid), "score": "never read"}
        mazes.setdefault(str(level.width), []).append(item)
    path.write_text(json.dumps(mazes))
    return path


@pytest.fixture
def clean_set(tmp_path) -> Path:
    """Two mazes that are in no pool of the config."""
    pools = ConfigFile.model_validate(run_config()).resolve_pools()
    used = set()
    for level in pools.train + pools.validation + pools.test:
        used.add(walls(level))
    levels = []
    seed = 9_100_000
    while len(levels) < 2:
        level = generate_maze(seed, 9)
        seed += 1
        if walls(level) not in used:
            levels.append(level)
    return write_set(tmp_path / "clean.json", levels)


def verify(*args):
    words = ["verify-run"]
    for arg in args:
        words.append(str(arg))
    return runner.invoke(app, words)


def last_line(result) -> str:
    return result.output.strip().splitlines()[-1]


# ---- bundles ----


def test_a_good_run_passes(run_dir):
    result = verify(run_dir, "--expect-unsigned")
    assert result.exit_code == 0, result.output
    assert last_line(result) == "OK"
    assert "seed-1" in result.output and "seed-2" in result.output


def test_a_changed_brain_on_disk_fails(run_dir):
    brain = run_dir / "20260101-000000" / "seed-2" / "brain.onnx"
    brain.write_bytes(brain.read_bytes() + b"x")
    result = verify(run_dir)
    assert result.exit_code == 1
    assert last_line(result) == "FAILED: 1 problems"
    assert "not the one on disk" in result.output


def test_a_changed_bundle_fails(run_dir):
    tar = run_dir / "20260101-000000" / "seed-1" / "bundle.tar"
    data = bytearray(tar.read_bytes())
    data[data.index(b'"brain_id": "') + 13] ^= 1
    tar.write_bytes(bytes(data))
    assert verify(run_dir).exit_code == 1


def test_a_file_that_is_not_a_tar_fails(run_dir):
    (run_dir / "20260101-000000" / "seed-1" / "bundle.tar").write_bytes(b"not a tar")
    assert verify(run_dir).exit_code == 1


@pytest.mark.parametrize("name", ["bundle.tar", "brain.onnx"])
def test_a_missing_file_fails(run_dir, name):
    (run_dir / "20260101-000000" / "seed-1" / name).unlink()
    result = verify(run_dir)
    assert result.exit_code == 1
    assert "seed-1" in result.output


def test_a_signed_bundle_fails_only_with_expect_unsigned(run_dir, monkeypatch):
    from minotaurus import run_check

    real = run_check.read_bundle

    def signed(data):  # a checked signature, without making a key
        bundle = real(data)
        bundle.signer = "0123456789abcdef"
        return bundle

    monkeypatch.setattr(run_check, "read_bundle", signed)
    assert verify(run_dir).exit_code == 0
    result = verify(run_dir, "--expect-unsigned")
    assert result.exit_code == 1
    assert "is signed by 0123456789abcdef" in result.output


def test_a_run_without_seed_folders_is_never_ok(tmp_path):
    result = verify(tmp_path)
    assert result.exit_code == 2
    assert "seed-N" in result.output


def test_seed_folders_are_in_number_order(tmp_path):
    for name in ["seed-10", "seed-2", "seed-x"]:
        (tmp_path / name).mkdir()
    names = []
    for folder in seed_folders(tmp_path):
        names.append(folder.name)
    assert names == ["seed-2", "seed-10"]


# ---- shared mazes ----


def test_a_set_with_no_shared_maze_passes(run_dir, config_file, clean_set):
    result = verify(run_dir, "--config", config_file, "--against", clean_set)
    assert result.exit_code == 0, result.output
    report = check_run(run_dir, config_file, [clean_set])
    sizes = []
    for pool in report.pools:
        sizes.append((pool.pool, pool.mazes, pool.per_size))
        assert pool.shared == {str(clean_set): 0}
    assert sizes == [("practice", 4, {9: 4}), ("check", 2, {9: 2}), ("test", 2, {9: 2})]


@pytest.mark.parametrize("pool", ["train", "validation", "test"])
def test_a_shared_maze_in_any_pool_fails(run_dir, config_file, clean_set, tmp_path, pool):
    pools = ConfigFile.model_validate(run_config()).resolve_pools()
    shared = write_set(tmp_path / "shared.json", getattr(pools, pool)[:1])
    result = verify(run_dir, "--config", config_file, "--against", clean_set, "--against", shared)
    assert result.exit_code == 1
    assert last_line(result) == "FAILED: 1 problems"


def test_the_same_walls_with_another_exit_are_shared(run_dir, config_file, tmp_path):
    pools = ConfigFile.model_validate(run_config()).resolve_pools()
    number = int(pools.train[0].id.split("-")[2])
    same_walls = generate_maze(number, 9, border_exit=True)
    assert same_walls.grid != pools.train[0].grid
    shared = write_set(tmp_path / "shared.json", [same_walls])
    assert verify(run_dir, "--config", config_file, "--against", shared).exit_code == 1


def test_a_config_with_other_mazes_than_the_run_fails(run_dir, tmp_path, clean_set):
    data = run_config()
    data["levels"]["generated"]["maze_seed"] = 2
    other = tmp_path / "other.json"
    other.write_text(json.dumps(data))
    result = verify(run_dir, "--config", other, "--against", clean_set)
    assert result.exit_code == 1
    assert "trained on other mazes" in result.output


def test_seeds_and_parallel_in_the_config_do_not_matter(run_dir, tmp_path, clean_set):
    data = run_config()
    data["seeds"] = [1, 2]
    data["parallel"] = 2
    path = tmp_path / "seeds.json"
    path.write_text(json.dumps(data))
    assert verify(run_dir, "--config", path, "--against", clean_set).exit_code == 0


# ---- bad arguments and files: exit code 2 ----


def test_config_and_against_go_together(run_dir, config_file, clean_set):
    assert verify(run_dir, "--config", config_file).exit_code == 2
    assert verify(run_dir, "--against", clean_set).exit_code == 2


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "[]",
        "{}",
        '{"9": [{"id": "easy-01", "grid": []}]}',
        '{"9": [{"id": "gen-9-1", "grid": ["wrong"]}]}',
    ],
)
def test_a_bad_maze_set_is_refused(run_dir, config_file, tmp_path, text):
    bad = tmp_path / "bad.json"
    bad.write_text(text)
    assert verify(run_dir, "--config", config_file, "--against", bad).exit_code == 2


def test_a_missing_or_handmade_config_is_refused(run_dir, tmp_path, clean_set):
    missing = tmp_path / "missing.json"
    assert verify(run_dir, "--config", missing, "--against", clean_set).exit_code == 2
    handmade = tmp_path / "handmade.json"
    handmade.write_text(json.dumps(small_qtable_config()))
    assert verify(run_dir, "--config", handmade, "--against", clean_set).exit_code == 2


# ---- reads only ----


def test_it_writes_only_the_json_it_is_asked_for(run_dir, config_file, clean_set, tmp_path):
    def snapshot():
        files = {}
        for path in sorted(run_dir.rglob("*")):
            if path.is_file():
                files[str(path)] = path.read_bytes()
        return files

    before = snapshot()
    out = tmp_path / "out.json"
    result = verify(run_dir, "--config", config_file, "--against", clean_set, "--json", out)
    assert result.exit_code == 0
    assert snapshot() == before
    data = json.loads(out.read_text())
    assert data["ok"] is True and data["problems"] == []
    assert len(data["bundles"]) == 2 and len(data["pools"]) == 3
