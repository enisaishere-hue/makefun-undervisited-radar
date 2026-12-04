#!/usr/bin/env python3
"""Undervisited Radar: rank the Roblox games most likely to pass 100,000 visits.

Reads one snapshot (or every snapshot) from /input/*.in and writes a ranked
list of at most 10 eligible game ids (< 25,000 visits) to /output/*.out.

Method (fitted on the 12 public practice snapshots):
  * For each game, fit a robust log-linear trend to its daily visits (spike
    days above 3x the window median are excluded from the fit). The fit gives
    a current level and a daily growth rate.
  * Project the next 30 days: grow at the fitted rate (capped at 1.25/day)
    for a horizon of ~11 days, longer for games with high favorite-rate and
    long sessions (staying power), then flat. Score = projected / needed.
  * Penalise one-day spike jumps (>2.5x from an established baseline) and
    games whose last 3 days fall below the 3 days before them: spikes fade.
  * New launches (<= 4 days of history) get an assumed growth rate instead
    of a fitted one, discounted by half: they break out often but noisily.
  * Estimate the kind of week from the platform-wide median weekly growth
    and cap the list length / gate accordingly: viral weeks get 10 picks,
    quiet weeks get few, and weeks with no strong candidate get an empty
    list (the only passing answer when nothing breaks out).

Stdlib only, no network, no randomness, fully deterministic.
"""

import json
import math
import os
import sys

INPUT_DIR = "/input"
OUTPUT_DIR = "/output"

TARGET_VISITS = 100000
ELIGIBLE_MAX = 25000
DAYS_AHEAD = 30

FIT_WINDOW = 14        # days used for the log-linear trend fit
GROWTH_HORIZON = 11.0  # days the fitted growth is assumed to continue
GROWTH_CAP = 1.25      # max daily growth multiplier
NEW_GAME_RATE = 1.08   # assumed daily growth for launches with <= 4 days
NEW_GAME_DISCOUNT = 0.5
SPIKE_FACTOR = 0.1     # score multiplier for one-day spike games
FAV_WEIGHT = 0.5       # horizon days per 0.01 favorite-rate above 0.05
SESS_WEIGHT = 0.25     # horizon days per session minute above 13

# (drift threshold, max picks, minimum score) per week kind, viral first.
WEEK_BANDS = (
    (1.30, 10, 0.5),
    (1.15, 7, 1.0),
    (1.05, 5, 1.2),
    (0.0, 4, 1.2),
)


def median(values):
    vals = sorted(values)
    n = len(vals)
    if n == 0:
        return 0.0
    mid = n // 2
    if n % 2:
        return float(vals[mid])
    return (vals[mid - 1] + vals[mid]) / 2.0


def fit_level_rate(daily, window):
    """Robust log-linear fit on the last `window` days.

    Days above 3x the window median are treated as spikes and excluded.
    Returns (level at the last day, daily growth multiplier).
    """
    win = daily[-window:]
    med = median(win)
    pts = []
    for i, v in enumerate(win):
        if v > 0 and (med == 0 or v <= 3.0 * med):
            pts.append((i, math.log(v)))
    if len(pts) < 3:
        nz = [v for v in win if v > 0]
        return (median(nz) if nz else 0.0), 1.0
    mx = sum(p[0] for p in pts) / len(pts)
    my = sum(p[1] for p in pts) / len(pts)
    den = sum((p[0] - mx) ** 2 for p in pts)
    slope = 0.0
    if den > 0:
        slope = sum((p[0] - mx) * (p[1] - my) for p in pts) / den
    level = math.exp(my + slope * ((len(win) - 1) - mx))
    return level, math.exp(slope)


def game_features(game):
    daily = game.get("daily_visits") or []
    n = len(daily)
    nz = sum(1 for v in daily if v > 0)
    level, rate = fit_level_rate(daily, min(FIT_WINDOW, n)) if n else (0.0, 1.0)
    if n >= 14:
        first, last = daily[:7], daily[-7:]
    elif n >= 2:
        half = max(1, n // 2)
        first, last = daily[:half], daily[-half:]
    else:
        first, last = daily, daily
    m1 = median(first)
    m2 = median(last)
    weekly = (m2 / m1) if m1 > 0 and m2 > 0 else 1.0
    spike = False
    for i in range(1, n):
        if daily[i - 1] >= 50 and daily[i] > 2.5 * daily[i - 1]:
            spike = True
            break
    if n >= 6 and median(daily[-6:-3]) > 0:
        trend = median(daily[-3:]) / median(daily[-6:-3])
    else:
        trend = 1.0
    visits = game.get("visits") or 0
    fav = (game.get("favorites") or 0) / visits if visits > 0 else 0.0
    return {
        "level": level,
        "rate": rate,
        "weekly": weekly,
        "spike": spike,
        "trend": trend,
        "fav": fav,
        "sess": game.get("avg_session_min") or 0.0,
        "need": TARGET_VISITS - visits,
        "nz": nz,
    }


def projected_visits(f):
    """Projected visits over the next 30 days."""
    if f["nz"] <= 4:
        growth = NEW_GAME_RATE
        level = f["level"]
        horizon = GROWTH_HORIZON
    else:
        growth = min(max(f["rate"], 1.0), GROWTH_CAP)
        level = f["level"]
        horizon = GROWTH_HORIZON
        horizon += FAV_WEIGHT * (f["fav"] - 0.05) * 100.0
        horizon += SESS_WEIGHT * (f["sess"] - 13.0)
        horizon = min(max(horizon, 3.0), 30.0)
    total = 0.0
    full = int(horizon)
    for t in range(1, full + 1):
        total += level * (growth ** t)
    frac = horizon - full
    if frac > 0:
        total += level * (growth ** (full + 1)) * frac
    total += level * (growth ** horizon) * (DAYS_AHEAD - horizon)
    return total


def rank_snapshot(snapshot):
    games = snapshot.get("games") or []
    features = {}
    ratios = []
    for game in games:
        f = game_features(game)
        features[game["id"]] = f
        if f["nz"] > 4:
            ratios.append(f["weekly"])
    drift = median(ratios) if ratios else 1.0
    for threshold, max_picks, gate in WEEK_BANDS:
        if drift >= threshold:
            break
    scored = []
    for game in games:
        if (game.get("visits") or 0) >= ELIGIBLE_MAX:
            continue
        f = features[game["id"]]
        need = f["need"]
        if need <= 0:
            continue
        value = projected_visits(f) / need
        if f["spike"]:
            value *= SPIKE_FACTOR
        if f["trend"] < 1.0:
            value *= f["trend"]
        if f["nz"] <= 4:
            value *= NEW_GAME_DISCOUNT
        scored.append((value, game["id"]))
    scored.sort(key=lambda item: (-item[0], item[1]))
    return [gid for value, gid in scored[:max_picks] if value >= gate]


def process_file(in_path, out_path):
    try:
        with open(in_path, "r", encoding="utf-8") as fh:
            snapshot = json.load(fh)
        ranked = rank_snapshot(snapshot)
    except Exception:
        ranked = []
    with open(out_path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps({"ranked": ranked}) + "\n")


def main(argv):
    os.umask(0o022)
    input_dir = argv[1] if len(argv) > 1 else INPUT_DIR
    output_dir = argv[2] if len(argv) > 2 else OUTPUT_DIR
    os.makedirs(output_dir, exist_ok=True)
    try:
        names = sorted(os.listdir(input_dir))
    except OSError:
        return 0
    for name in names:
        if not name.endswith(".in"):
            continue
        stem = name[:-3]
        process_file(
            os.path.join(input_dir, name),
            os.path.join(output_dir, stem + ".out"),
        )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
