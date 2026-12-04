# Undervisited Radar: Rank the Next Roblox Breakout

A small forecasting program (Python 3.13, standard library only) that reads
one snapshot of Roblox game records and ranks the undervisited games — those
under 25,000 total visits — most likely to pass 100,000 visits within the
next 30 days.

## How it ranks games

For every eligible game it forecasts visits over the next 30 days and ranks
games by how much of the gap to 100,000 that forecast covers:

- **Level.** The mean of the game's last three non-zero daily visit counts,
  with each day capped at three times the game's median daily count, so a
  single viral day cannot masquerade as a lasting audience.
- **Sustained growth.** The slope of a log-linear fit to the last ten
  non-zero daily counts. Growth is projected forward for up to 15 days and
  then held flat for the rest of the 30 days — a game has to keep growing,
  not just have grown once.
- **Spike veto.** If the most recent day is under half the biggest day of
  the last week, the game is fading after a spike, so its growth is capped
  at zero however steep the longer trend looks.
- **New launches.** Games with four or fewer days of history get their
  growth slope shrunk, because a three-day launch ramp says little about
  the next month.
- **Staying power.** The forecast is tilted up a little for games with a
  favourites share above 5% and an average session above 12 minutes — the
  noisy signs that growth will stick.

The program also reads the week itself: it measures platform drift from the
established games (25,000 visits or more). When drift is below -7% the week
is one where nothing is genuinely rising, so it answers with an empty list
instead of guessing. Otherwise it caps the list by kind — at most 4 picks in
a quiet week, 7 in a normal week, 10 in a viral week — with a coverage
threshold for each kind.

## How to run it

The grader runs it once per test case with the snapshot mounted at
`/input/<id>.in`; the program writes its answer to `/output/<id>.out`:

```sh
python3 main.py
```

For a local check, pass the paths explicitly:

```sh
python3 main.py examples/input/p01.in /tmp/p01.out
```

The answer is JSON, `{"ranked": ["g123", "g45", ...]}`, at most 10 ids,
likeliest first, or an empty list. The run is deterministic — the same
snapshot always produces the same bytes — and finishes in well under a
second on a snapshot of a few hundred games.
