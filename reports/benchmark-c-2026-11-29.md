# perf/replay-train-every (219ba48): acceptance, test suites, benchmark (2026-11-29, after F2)

Nothing here enters any rung. Not merged, not re-pinned. Drift SAME before and after.

**Acceptance (branch code):** `logs/regress-dc888a7.json` reproduced byte-identical; B-mixed-s1 74.0%
(93.5 / 65.0 / 44.0), maze for maze identical over 400 mazes.
**Full test suites:** branch 530 passed, pinned dc888a7 510 passed, feat/verify-run (c2463df) 534 passed.

**Benchmark:** r3, sizes 11-41, seed 1, 300 tries, nice 0, about 651 steps per try. Base = dc888a7.
Same venv for all arms; code chosen with PYTHONPATH (checked in each arm's log). 10 runs, all exit 0.

| Arm | Alone: ms/step | Alone: tries/min | 6 at once: ms/step | 6 at once: tries/min |
|---|---|---|---|---|
| base | 1.986 | 46.4 | 3.112 / 3.100 / 3.079 | 29.6 / 29.7 / 29.9 |
| new buffer, train_every 1 | 1.888 | 48.8 | 2.959 | 31.2 |
| train_every 2 | 0.961 | 96.0 | 1.620 | 56.9 |
| train_every 4 | 0.486 | 189.9 | 0.832 | 110.7 |

- Buffer: about 5% less time per step, alone (one run each) and 6 at once (base spread about 1%).
- train_every 1 vs base: metrics.jsonl, brain.onnx and config.json byte-identical in all runs. About
  195,000 steps, so the 50,000-row buffer wrapped more than three times.
- train_every 2 and 4: about 2.1x and 4.1x faster alone, 1.9x and 3.7x with 6 at once. They change
  learning; no arm finished a training maze by try 300, so this says nothing about learning.
- Limits: the solo arms are single runs; in the 6-at-once batch k4 and k2 ended early, so the slower
  arms ran with less contention towards the end.
- Max RSS 495-498 MB (base) vs 463-464 MB (branch). Min MemAvailable 6,897 MB.

Raw data, scripts: `runs/bench-c/`; configs: `configs/bench-c/`.
