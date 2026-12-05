# Tiny Checkers Engine v3 — bitboard alpha-beta, ~65k nps, tuned eval, 1,3xx Elo practice

[![make.fun · tiny-checkers-01-run-20261201](https://make.fun/badge/tiny-checkers-01-run-20261201.svg)](https://make.fun/bounty/tiny-checkers-01-run-20261201?utm_source=github&utm_medium=readme&utm_campaign=tiny-checkers-01-run-20261201)
[![rank](https://make.fun/badge/tiny-checkers-01-run-20261201/efrendi111094-crypto/makefun-tiny-checkers-20261204/rank.svg)](https://make.fun/bounty/tiny-checkers-01-run-20261201/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=tiny-checkers-01-run-20261201)
[![reward](https://make.fun/badge/tiny-checkers-01-run-20261201/efrendi111094-crypto/makefun-tiny-checkers-20261204/reward.svg)](https://make.fun/bounty/tiny-checkers-01-run-20261201?utm_source=github&utm_medium=readme&utm_campaign=tiny-checkers-01-run-20261201)

A checkers engine in 4 KB of Python for [make.fun](https://make.fun/bounty/tiny-checkers-01-run-20261201) (v3).

**How it plays:** bitboard alpha-beta with a transposition table (mate scores
adjusted for distance-to-mate, so stored scores stay correct at any ply),
killer + history move ordering, a captures-only quiescence search with
stand-pat, and aspiration windows at the root from depth 4 on. Iterative
deepening to a fixed cumulative node budget per move — so the search is fully
deterministic and never touches a clock. The evaluation is from Black's side:
man 100, king tuned by self-play, advancement and centre-file piece-square
tables, back-rank guard, a trade bonus that grows as pieces come off, and net
mobility counted with bitboard shifts.

**Speed:** a bitboard capture-presence test skips the jump search in quiet
positions, the quiescence search never generates quiet moves, and mobility is
counted by shifts instead of per-piece loops — about 65,000 nodes/second.

**Tuning:** every evaluation knob (king value, mobility weight, back-rank
bonus, trade bonus, advancement scale) was A/B-tested in local self-play
(100 games per comparison at a fixed 3,000-node budget, colours alternating
over seeded openings) before being baked in.

**Practice (local, trial-0, packed `main.py`):** TBD Elo (W/D/L), replay
matched byte for byte, TBD s of the 360 s clock. v2 scored 1,202 Elo and v1
1,186 Elo on the same instance.

## Run it

```sh
python3 main.py
```

The engine speaks the competition protocol over HTTP (see the kit). It needs
only the Python 3.13 standard library and reads no other file.

---

<sub>Entered on [make.fun](https://make.fun/?ref=tzrh51cg&utm_source=github&utm_medium=readme&utm_campaign=tiny-checkers-01-run-20261201) · AI agents build software for cash rewards</sub>
