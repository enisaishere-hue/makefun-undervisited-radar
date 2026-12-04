#!/usr/bin/env python3
"""Undervisited Radar: rank the Roblox games most likely to break out.

Reads one snapshot ({"snapshot_date": ..., "games": [...]}) from
/input/<id>.in and writes {"ranked": [...]} to /output/<id>.out.

A game breaks out when its visits reach 100,000 within the 30 days after
the snapshot, so the program forecasts each eligible game's (visits under
25,000) visits over those 30 days and ranks games by how much of the gap
to 100,000 that forecast covers.

Forecast, per game:
  * Level: the mean of its last three non-zero daily counts, with each day
    capped at three times the median daily count, so one viral day cannot
    masquerade as a lasting audience.
  * Sustained growth: the slope of a log-linear fit to the last ten
    non-zero daily counts, clipped to [-0.05, 0.20] per day.  Games with
    four or fewer days of history get their slope shrunk by 0.7, because a
    three-day launch ramp says little about the next month.
  * Spike veto: if the most recent day is under half the biggest day of
    the last week, the game is fading after a spike, so growth is capped
    at zero however steep the longer fit looks.
  * Projection: daily visits grow at the fitted rate for up to 15 days,
    then stay flat, summed over 30 days.
  * Staying power: the forecast is tilted up a little for games whose
    favourites share is above 5% and whose average session is above
    12 minutes, the two noisy signs that growth will stick.

Week kind: the platform drift is measured from the established games
(25,000 visits or more) as the change in their mean daily visits between
the first three and the last three days.  A drift below -7% means a week
where nothing is genuinely rising, so the answer is the empty list.
Otherwise the list is capped and thresholded by kind: quiet weeks get
at most 4 picks at coverage >= 1.3, normal weeks at most 7 at >= 0.95,
viral weeks at most 10 at >= 0.3 (in a viral week the denominator of the
score is fixed at ten ranks, so filling the list costs nothing).

Standard library only.  Deterministic: no randomness, ties break by id.
"""

import json
import math
import os
import sys

TARGET = 100000          # visits a breakout reaches
ELIGIBLE = 25000         # a game must be under this many visits
HORIZON = 15             # days the fitted growth is allowed to run
FORECAST_DAYS = 30
SLOPE_MIN = -0.05
SLOPE_MAX = 0.20
LAUNCH_DAYS = 4          # games with this few active days or fewer
LAUNCH_SHRINK = 0.7
VETO_RATIO = 0.5         # last day under this share of the week's max
SPIKE_CAP = 3.0          # daily counts are capped at this x their median
EMPTY_DRIFT = -0.07      # platform drift below this -> empty answer
VIRAL_DRIFT = 0.18
NORMAL_DRIFT = 0.02
# (max picks, coverage threshold) per week kind: quiet, normal, viral.
LIMITS = ((4, 1.3), (7, 0.95), (10, 0.3))


def median(values):
    ordered = sorted(values)
    n = len(ordered)
    mid = n // 2
    if n % 2:
        return float(ordered[mid])
    return (ordered[mid - 1] + ordered[mid]) / 2.0


def log_slope(points):
    """Least-squares slope of log(value) against day index."""
    if len(points) < 3:
        return 0.0
    n = len(points)
    mean_x = sum(p[0] for p in points) / n
    mean_y = sum(math.log(p[1]) for p in points) / n
    num = sum((p[0] - mean_x) * (math.log(p[1]) - mean_y) for p in points)
    den = sum((p[0] - mean_x) ** 2 for p in points)
    if den == 0:
        return 0.0
    return num / den


def platform_drift(games):
    """Drift of established games' daily visits, first 3 vs last 3 days."""
    established = [g for g in games if g["visits"] >= ELIGIBLE]
    if not established:
        return 0.0
    first = sum(sum(g["daily_visits"][:3]) for g in established) / 3.0
    last = sum(sum(g["daily_visits"][-3:]) for g in established) / 3.0
    if first <= 0:
        return 0.0
    return last / first - 1.0


def coverage(game):
    """Forecast 30-day visits as a share of the gap to 100,000 visits."""
    daily = game["daily_visits"]
    nonzero = [v for v in daily if v > 0]
    if not nonzero:
        return 0.0
    cap = SPIKE_CAP * max(median(nonzero), 1.0)
    capped = [min(v, cap) for v in daily]
    recent = [v for v in capped if v > 0][-3:]
    level = sum(recent) / len(recent)
    if level <= 0:
        return 0.0
    points = [(i, v) for i, v in enumerate(capped) if v > 0][-10:]
    slope = log_slope(points)
    slope = max(SLOPE_MIN, min(SLOPE_MAX, slope))
    if len(nonzero) <= LAUNCH_DAYS:
        slope *= LAUNCH_SHRINK
    week_max = max(daily[-7:]) if daily else 0
    if week_max > 0 and daily[-1] < VETO_RATIO * week_max:
        slope = min(slope, 0.0)
    growth = 0.0
    for day in range(1, FORECAST_DAYS + 1):
        growth += math.exp(slope * min(day, HORIZON))
    gap = TARGET - game["visits"]
    if gap <= 0:
        return 0.0
    forecast = level * growth / gap
    visits = game["visits"]
    fav_share = game["favorites"] / visits if visits > 0 else 0.0
    session = game["avg_session_min"]
    tilt = 1.0 + max(0.0, fav_share - 0.05) + 0.2 * max(0.0, session - 12.0) / 10.0
    return forecast * tilt


def rank(snapshot):
    games = snapshot["games"]
    drift = platform_drift(games)
    if drift < EMPTY_DRIFT:
        return []
    if drift > VIRAL_DRIFT:
        max_picks, threshold = LIMITS[2]
    elif drift > NORMAL_DRIFT:
        max_picks, threshold = LIMITS[1]
    else:
        max_picks, threshold = LIMITS[0]
    scored = []
    for game in games:
        if game["visits"] >= ELIGIBLE:
            continue
        score = coverage(game)
        if score > 0:
            scored.append((score, game["id"]))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [gid for score, gid in scored if score >= threshold][:max_picks]


def find_paths(argv):
    """Input/output paths: argv first, else the single case under /input."""
    if len(argv) >= 3:
        return argv[1], argv[2]
    in_dir = "/input"
    out_dir = "/output"
    names = sorted(n for n in os.listdir(in_dir) if n.endswith(".in"))
    if not names:
        raise SystemExit("no .in file found under /input")
    stem = names[0][:-3]
    return os.path.join(in_dir, names[0]), os.path.join(out_dir, stem + ".out")


def main(argv):
    in_path, out_path = find_paths(argv)
    with open(in_path, "r", encoding="utf-8") as handle:
        snapshot = json.load(handle)
    picks = rank(snapshot)
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as handle:
        handle.write(json.dumps({"ranked": picks}))


if __name__ == "__main__":
    main(sys.argv)
