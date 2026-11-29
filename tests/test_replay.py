"""The replay buffer in fixed arrays, and train_every. The buffer must not change any run.

`ListBufferAgent` below is the buffer as it was before (a Python list of tuples), kept here only as
the reference: the same seed and the same moves must give the same batches, losses and weights.
"""

import copy
import json
import random

import numpy as np
import onnx
import pytest
import torch
from pydantic import ValidationError

from minotaurus.trainer import train as train_module
from minotaurus.trainer.config import ConfigFile
from minotaurus.trainer.dqn import DQNAgent
from minotaurus.trainer.train import make_agent, train
from tests.test_trainer import small_dqn_config, small_qtable_config

OBS_LENGTHS = [77, 82]


class ListBufferAgent(DQNAgent):
    """The old replay buffer: a list ring of tuples, sampled with rng.sample(list)."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.buffer = []

    def remember(self, obs, action, reward, next_obs, done):
        item = (
            np.array(obs, dtype=np.float32),
            action,
            reward,
            np.array(next_obs, dtype=np.float32),
            float(done),
        )
        if len(self.buffer) < self.replay_size:
            self.buffer.append(item)
        else:
            self.buffer[self.pos] = item
        self.pos = (self.pos + 1) % self.replay_size

    def learn(self, batch=None):
        if batch is None:
            if len(self.buffer) < self.batch_size:
                return None
            batch = self.rng.sample(self.buffer, self.batch_size)
        return super().learn(batch)


def new_agent(kind=DQNAgent, replay_size=50, obs_len=77, seed=3, **extra):
    return kind(
        hidden_layers=[16],
        learning_rate=0.01,
        batch_size=8,
        gamma=0.98,
        replay_size=replay_size,
        target_update=7,
        epsilon_start=1.0,
        epsilon_end=0.05,
        epsilon_decay=0.99,
        seed=seed,
        obs_len=obs_len,
        **extra,
    )


def made_up_moves(count: int, obs_len: int) -> list[tuple]:
    """Moves as the training loop gives them: float32 inputs, plain Python action and reward."""
    rng = np.random.default_rng(11)
    moves = []
    for _ in range(count):
        obs = rng.random(obs_len, dtype=np.float32)
        action = int(rng.integers(4))
        reward = float(rng.normal())  # a 64-bit number that does not fit 32 bits exactly
        next_obs = rng.random(obs_len, dtype=np.float32)
        done = bool(rng.random() < 0.1)
        moves.append((obs, action, reward, next_obs, done))
    return moves


# ---- the buffer ----


@pytest.mark.parametrize("obs_len", OBS_LENGTHS)
def test_the_same_seed_samples_the_same_batches_after_the_ring_wraps(obs_len):
    old = new_agent(ListBufferAgent, obs_len=obs_len)
    new = new_agent(obs_len=obs_len)
    for move in made_up_moves(3 * 50 + 13, obs_len):  # the ring wraps three times
        old.remember(*move)
        new.remember(*move)
    assert new.replay_count == len(old.buffer) == 50
    assert new.pos == old.pos
    old.rng = random.Random(5)
    new.rng = random.Random(5)
    for _ in range(200):
        batch = old.rng.sample(old.buffer, old.batch_size)
        rows = new.sample_rows()
        obs, action, reward, next_obs, done = zip(*batch, strict=True)
        assert np.array_equal(new.replay_obs[rows], np.array(obs))
        assert np.array_equal(new.replay_action[rows], np.array(action))
        # the old code rounded the reward to 32 bits when it made the tensor
        assert np.array_equal(new.replay_reward[rows], np.array(reward).astype(np.float32))
        assert np.array_equal(new.replay_next_obs[rows], np.array(next_obs))
        assert np.array_equal(new.replay_done[rows], np.array(done).astype(np.float32))
    assert old.rng.getstate() == new.rng.getstate()


@pytest.mark.parametrize("obs_len", OBS_LENGTHS)
@pytest.mark.parametrize("wall_mask", [False, True])
def test_the_same_seed_learns_exactly_the_same(obs_len, wall_mask):
    old = new_agent(ListBufferAgent, obs_len=obs_len, wall_mask=wall_mask)
    new = new_agent(obs_len=obs_len, wall_mask=wall_mask)
    for move in made_up_moves(170, obs_len):
        assert old.step(*move) == new.step(*move)  # the loss, to the last bit (or None for both)
        assert old.act(move[0]) == new.act(move[0])  # also uses the random source
    assert old.rng.getstate() == new.rng.getstate()
    for a, b in zip(old.net.parameters(), new.net.parameters(), strict=True):
        assert torch.equal(a, b)
    for a, b in zip(old.target.parameters(), new.target.parameters(), strict=True):
        assert torch.equal(a, b)


def test_no_learning_before_there_is_a_full_batch():
    agent = new_agent()
    moves = made_up_moves(8, 77)
    for move in moves[:7]:
        assert agent.step(*move) is None
    assert agent.step(*moves[7]) is not None


def test_the_buffer_keeps_copies_not_the_arrays_it_was_given():
    agent = new_agent()
    obs = np.ones(77, dtype=np.float32)
    agent.remember(obs, 1, 0.5, obs, False)
    obs[:] = 9.0
    assert np.all(agent.replay_obs[0] == 1.0) and np.all(agent.replay_next_obs[0] == 1.0)


# ---- train_every ----


def test_train_every_is_1_unless_set():
    config = ConfigFile.model_validate(small_dqn_config())
    assert config.dqn.train_every == 1
    assert make_agent(config).train_every == 1
    assert "train_every" not in config.training_options(None)
    data = small_dqn_config()
    data["dqn"]["train_every"] = 4
    config = ConfigFile.model_validate(data)
    assert make_agent(config).train_every == 4
    assert config.training_options(None)["train_every"] == 4


@pytest.mark.parametrize("bad", [0, -1, 1.5])
def test_train_every_must_be_a_whole_number_from_1(bad):
    data = small_dqn_config()
    data["dqn"]["train_every"] = bad
    with pytest.raises(ValidationError, match="train_every"):
        ConfigFile.model_validate(data)


def test_train_every_1_is_the_same_as_leaving_it_out():
    plain = new_agent()
    one = new_agent(train_every=1)
    for move in made_up_moves(120, 77):
        assert plain.step(*move) == one.step(*move)
    for a, b in zip(plain.net.parameters(), one.net.parameters(), strict=True):
        assert torch.equal(a, b)


def test_train_every_2_learns_on_every_second_move():
    agent = new_agent(train_every=2)
    losses = []
    for move in made_up_moves(40, 77):
        losses.append(agent.step(*move))
    for index, loss in enumerate(losses):
        move_number = index + 1
        learns = move_number % 2 == 0 and move_number >= agent.batch_size
        assert (loss is not None) == learns


def test_target_update_counts_moves_not_learning_steps(monkeypatch):
    agent = new_agent(train_every=3)  # target_update is 7
    copied_at = []
    real = agent.target.load_state_dict

    def note(state):
        copied_at.append(agent.steps)
        return real(state)

    monkeypatch.setattr(agent.target, "load_state_dict", note)
    for move in made_up_moves(30, 77):
        agent.step(*move)
    assert copied_at == [7, 14, 21, 28]


# ---- what a default run writes ----

# Written by the code before train_every existed (commit dc888a7), for small_dqn_config(2) and
# small_qtable_config(2). Do not regenerate these with newer code: they are the reference.
OLD_DQN_CONFIG = """\
{
  "name": "dqn-easy",
  "method": "dqn",
  "levels": [
    "easy-01"
  ],
  "episodes": 2,
  "seed": 1,
  "dqn": {
    "hidden_layers": [
      16
    ],
    "learning_rate": 0.001,
    "batch_size": 8,
    "gamma": 0.98,
    "replay_size": 20000,
    "target_update": 200,
    "epsilon_start": 1.0,
    "epsilon_end": 0.05,
    "epsilon_decay": 0.99,
    "shaping": false,
    "shaping_on_bump": true
  },
  "train_step_limit_factor": null,
  "stages": null,
  "eval_every": 0,
  "policy_epsilon": 0.0
}
"""
OLD_OPTIONS_END = (
    '"train_step_limit_factor": null, "stages": null, "eval_every": 0, "policy_epsilon": 0.0, '
    '"wall_mask": false, "patience": null, "obs_version": 1, "loop_stop": null, '
    '"loop_escape": false, "imitation": null, "exported_episode": null, '
    '"stopped_at_episode": null}'
)
OLD_DQN_META = [
    ("name", "dqn-easy"),
    ("method", "dqn"),
    ("obs_version", "1"),
    ("window", "5"),
    ("memory", "0"),
    ("levels", '["easy-01"]'),
    ("visited", "counts"),
    (
        "training",
        '{"shaping": false, "shaping_on_bump": true, "novelty_bonus": 0.0, '
        '"revisit_penalty": 0.0, ' + OLD_OPTIONS_END,
    ),
    ("parameters", "1316"),
]
OLD_QTABLE_TRAINING = (
    '{"shaping": false, "shaping_on_bump": null, "novelty_bonus": null, '
    '"revisit_penalty": null, ' + OLD_OPTIONS_END
)


def run_and_read(data: dict, folder) -> tuple[bytes, list[tuple[str, str]]]:
    """Train the config; returns the bytes of config.json and the .onnx metadata in file order."""
    config = ConfigFile.model_validate(data)
    run_dir = train(config, config.resolve_levels(), run_dir=folder)
    meta = []
    for entry in onnx.load(str(run_dir / "brain.onnx")).metadata_props:
        meta.append((entry.key, entry.value))
    return (run_dir / "config.json").read_bytes(), meta


@pytest.mark.parametrize("written", [False, True])
def test_a_default_dqn_run_writes_exactly_what_the_old_code_wrote(tmp_path, written):
    data = small_dqn_config(2)
    if written:
        data["dqn"]["train_every"] = 1  # the default, written in the config
    config_bytes, meta = run_and_read(data, tmp_path / "run")
    assert config_bytes == OLD_DQN_CONFIG.encode()
    assert meta == OLD_DQN_META


def test_a_qtable_run_writes_the_same_training_options_as_the_old_code(tmp_path):
    _, meta = run_and_read(small_qtable_config(2), tmp_path / "run")
    assert dict(meta)["training"] == OLD_QTABLE_TRAINING


def test_train_every_2_is_recorded(tmp_path):
    data = small_dqn_config(2)
    data["dqn"]["train_every"] = 2
    config_bytes, meta = run_and_read(data, tmp_path / "run")
    assert json.loads(config_bytes)["dqn"]["train_every"] == 2
    assert json.loads(dict(meta)["training"])["train_every"] == 2


# ---- a whole training run, old buffer against new ----


def test_a_training_run_is_the_same_with_the_old_and_the_new_buffer(tmp_path, monkeypatch):
    data = small_dqn_config(40)
    # the learning settings of data/examples/dqn-mixed-learning-brain.json, with a replay buffer
    # small enough to wrap
    data["levels"] = {
        "generated": {
            "size": 11,
            "sizes": [9, 11],
            "maze_seed": 1,
            "train": 20,
            "validation": 4,
            "test": 4,
        }
    }
    data["eval_every"] = 10
    data["dqn"].update(hidden_layers=[128, 128], batch_size=64, replay_size=1000)
    data["dqn"].update(epsilon_decay=0.997)
    config = ConfigFile.model_validate(data)
    pools = config.resolve_pools()
    last_weights = []
    real_restore = train_module._restore

    def note_last_weights(agent, state):
        last_weights.append(copy.deepcopy(agent.net.state_dict()))
        real_restore(agent, state)

    monkeypatch.setattr(train_module, "_restore", note_last_weights)
    folders = []
    for kind in (ListBufferAgent, DQNAgent):
        monkeypatch.setattr(train_module, "DQNAgent", kind)
        folder = tmp_path / kind.__name__
        train(config, config.resolve_levels(), run_dir=folder, pools=pools)
        folders.append(folder)
    for name in ("metrics.jsonl", "config.json", "scores.json", "brain.onnx"):
        assert (folders[0] / name).read_bytes() == (folders[1] / name).read_bytes(), name
    assert len(last_weights) == 2
    for key, value in last_weights[0].items():
        assert torch.equal(value, last_weights[1][key])
