# F2 report (2026-11-29): F2 = F5 + loop_stop + loop_escape, judged against F5

**Decision (pre-registered rule, `567ac70`): DROP.** mean(d) = +0.00 points, SE 1.38, 2·SE 2.75; the
rule needs mean(d) >= 2·SE and >= 3 points. **F5 stays the retained base.**

**Labels:** provisional base, departure from rule (F5 is built on S1; the S1 re-test vs R0 on fresh
seeds 7-12 is still owed). Non-potential-based reward (the loop_stop penalty).

- Ran 11:05:23-13:02:20 UTC (1 h 57 min): exit 0, unsigned, drift SAME, 6 / 6 bundles match, 82
  inputs on every seed, max RSS 517 MB, no alert, no RAM-guard stop.
- d per seed: -6.8, +1.7, +1.0, +1.8, +2.0, +0.2. Five of six seeds gained; seed 1 lost 6.8, against
  F5's best seed (96.8). No drop above 10 points. Collapse 0 of 6; no patience stop.
- Secondary (not deciding): arena-check-2 overall 91.2 -> 91.2 (SD 3.0 -> 1.8); bands 11-17 99.2 ->
  98.6, 21-25 92.3 -> 90.7, 31-41 74.2 -> 77.0; check 97.8 -> 96.0.
- The score includes loop_escape's seeded random moves inside a loop, as pre-registered; loop_stop and
  loop_escape were judged together.
- The loop_escape-off diagnostic was **not run**: the owner asked for it if F2 is KEEP or close, and
  "close" was fixed before the result as DROP with a positive mean(d) that meets one of the two
  conditions. F2 meets neither.

Table: `reports/F2-table.md`. Confirmation and the final test were not started. Not yet in the
protocol file; that waits for the owner.
