# Undervisited Radar

Entry for the make.fun bounty **Undervisited Radar: Rank the Next Roblox
Breakout**. The program reads one Roblox snapshot (JSON) and writes a ranked
shortlist of at most 10 game ids under 25,000 total visits that are most
likely to pass 100,000 visits within the next 30 days.

## How it works

For each eligible game the program:

1. Fits a robust log-linear trend to its daily visits (spike days above 3x
   the window median are excluded), giving a current level and a daily
   growth rate.
2. Projects the next 30 days: growth continues (capped at 1.25x/day) for a
   horizon of ~11 days — longer for games with high favorite-rate and long
   sessions (staying power) — then stays flat. Score = projected / needed.
3. Penalises one-day spike jumps (>2.5x from an established baseline) and
   games whose last 3 days fall below the 3 days before them: spikes fade.
4. Treats new launches (≤ 4 days of history) with an assumed growth rate,
   discounted by half — they break out often but noisily.
5. Estimates the kind of week from the platform-wide median weekly growth
   and sizes the list accordingly: viral weeks get 10 picks, quiet weeks
   get few, and weeks with no strong candidate get an empty list (the only
   passing answer when nothing breaks out).

## Run

```sh
python3 main.py            # reads /input/*.in, writes /output/*.out
python3 main.py in/ out/   # explicit directories (for local testing)
```

Python 3.13, standard library only. No network, no randomness, fully
deterministic: the same input always produces byte-identical output.

## Local validation

Against the 12 public practice snapshots in the kit the program passes
12/12 at the 0.4 bar (mean checker score ≈ 0.72), including all three
no-breakout weeks with an empty list, and scores 1.0 on the brief example.
