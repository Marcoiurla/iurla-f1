"""Long runs of a practice session: consecutive laps at a race-like pace.

A run is a series of laps of the same stint, slower than a qualifying lap and all close to each other.
In-laps, out-laps, fast laps and laps spoiled by traffic are left out."""
import numpy as np

MIN_LAPS = 5
SLOWER = (1.015, 1.12)     # race pace, compared with the best lap of the session
CLOSE = 0.018              # laps of the same run, compared with their median


def runs_of(numbers, times, best):
    """Series of laps with a steady race-like pace: lists of positions in `times`."""
    slow = [t is not None and SLOWER[0] * best < t < SLOWER[1] * best for t in times]
    series, now, missed = [], [], 0
    for i, ok in enumerate(slow):
        if now and numbers[i] - numbers[now[-1]] > 1 + missed:      # a lap is not in the data
            series.append(now)
            now, missed = [], 0
        if ok:
            now.append(i)
            missed = 0
        elif now:
            missed += 1
            if missed > 1:         # one lap of traffic does not end the run, two do
                series.append(now)
                now, missed = [], 0
    out = []
    for s in series + [now]:
        while len(s) >= MIN_LAPS:
            middle = np.median([times[i] for i in s])
            kept = [i for i in s if abs(times[i] / middle - 1) < CLOSE]
            if len(kept) == len(s):
                break
            s = kept
        if len(s) >= MIN_LAPS and len(s) >= 0.7 * (numbers[s[-1]] - numbers[s[0]] + 1):
            out.append(s)
    return out


def trend(x, y):
    """Seconds gained or lost per lap, and the standard error."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    dx = x - x.mean()
    slope = float((dx * y).sum() / (dx * dx).sum())
    rest = y - y.mean() - slope * dx
    return slope, float(np.sqrt((rest ** 2).sum() / (len(x) - 2) / (dx * dx).sum()))


def build(summary):
    laps, codes = summary["laps"], [d["code"] for d in summary["drivers"]]
    best = min((r["best"] for r in summary["ranking"]), default=None)
    if best is None:
        return []
    stints = {}
    for k, d in enumerate(laps["d"]):
        if laps["stint"][k] is not None:
            stints.setdefault((codes[d], laps["stint"][k]), []).append(k)
    out = []
    for (code, _), rows in stints.items():
        rows.sort(key=lambda k: laps["n"][k])
        numbers, times = [laps["n"][k] for k in rows], [laps["t"][k] for k in rows]
        for run in runs_of(numbers, times, best):
            y = [times[i] for i in run]
            slope, error = trend([numbers[i] for i in run], y)
            out.append({"code": code, "c": laps["c"][rows[run[0]]], "life": laps["life"][rows[run[0]]],
                        "from": numbers[run[0]], "to": numbers[run[-1]], "n": len(run),
                        "mean": round(float(np.mean(y)), 3), "slope": round(slope, 3), "error": round(error, 3),
                        "laps": [[numbers[i] - numbers[run[0]] + 1, times[i]] for i in run]})
    return sorted(out, key=lambda r: r["mean"])
