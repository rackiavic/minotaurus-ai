# F2: per-seed table (15,000 tries; check = validation of the kept brain; test numbers blinded)

| Seed | Check % | Practice % | Gap (pts) | Kept try | Last try | Collapse | Bundle | arena-check-2 % | 11-17 | 21-25 | 31-41 |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 96.2 | 96.6 | 0.4 | 14000 | 15000 | no | match | 90.0 | 98.0 | 87.0 | 77.0 |
| 2 | 95.6 | 96.5 | 0.9 | 13250 | 15000 | no | match | 89.8 | 98.5 | 87.0 | 75.0 |
| 3 | 94.4 | 96.9 | 2.5 | 14250 | 15000 | no | match | 91.8 | 100.0 | 96.0 | 71.0 |
| 4 | 97.5 | 97.0 | -0.5 | 15000 | 15000 | no | match | 93.5 | 98.0 | 92.0 | 86.0 |
| 5 | 96.2 | 97.4 | 1.1 | 13000 | 15000 | no | match | 93.0 | 99.0 | 92.0 | 82.0 |
| 6 | 96.2 | 96.8 | 0.5 | 12500 | 15000 | no | match | 89.2 | 98.0 | 90.0 | 71.0 |

| Column | Mean | SD | Worst seed | Best seed |
|---|---|---|---|---|
| check | 96.0 | 1.0 | 94.4 | 97.5 |
| practice | 96.9 | 0.3 | 96.5 | 97.4 |
| ac2 overall | 91.2 | 1.8 | 89.2 | 93.5 |
| band 11-17 | 98.6 | 0.8 | 98.0 | 100.0 |
| band 21-25 | 90.7 | 3.4 | 87.0 | 96.0 |
| band 31-41 | 77.0 | 6.0 | 71.0 | 86.0 |

Flags: none

## Decision vs F5 (pre-registered; arena-check-2 overall, paired by seed, n = 6)

| Seed | 1 | 2 | 3 | 4 | 5 | 6 |
|---|---|---|---|---|---|---|
| F5 overall % | 96.8 | 88.0 | 90.8 | 91.8 | 91.0 | 89.0 |
| F2 overall % | 90.0 | 89.8 | 91.8 | 93.5 | 93.0 | 89.2 |
| d (points) | -6.8 | +1.7 | +1.0 | +1.8 | +2.0 | +0.2 |
| F5 kept try | 13500 | 10250 | 10250 | 14750 | 14000 | 5750 |
| F2 kept try | 14000 | 13250 | 14250 | 15000 | 13000 | 12500 |

mean(d) = +0.00 points, SE = 1.38, 2*SE = 2.75. Collapse count: F2 0 of 6, F5 0 of 6.
Worst-seed drops > 10 points: none.

**Label: provisional base, departure from rule.** F5 is built on the PROVISIONAL BASE S1 (formally DROP vs R0; departure from the rule as written); the S1 re-test vs R0 on fresh seeds 7-12 is still owed.

**DROP F2** (rule: mean(d) >= 2*SE and >= 3 points). No later rung is started automatically.
