"""What to expect from a session that has not started yet.

Last year's result, the best drivers at the circuit, a forecast of qualifying and race and the
best strategies. The forecast is deliberately simple: recent form of driver and car, the free
practice of the weekend and, once it is known, the grid. Its real accuracy, measured on past
seasons using only what was known before each session, is in ACCURACY and is shown on the page."""
import logging
import time

import numpy as np
import pandas as pd
from fastf1.ergast import Ergast

from . import season

logger = logging.getLogger("iurla_f1")

HALF_LIFE = 4.0          # rounds: how fast the past is forgotten
NEW_SEASON = 4.0         # rounds "lost" between two seasons
OWN = 0.7                # weight of the driver against the car, in the form
PRACTICE = 0.4           # weight of the practice of the weekend in the qualifying forecast
GRID = 0.6               # weight of the grid against the race form
CURVE = 0.25             # positions are compared as p ** CURVE: at the front they are harder to change
QUALI_NOISE = 0.35       # % of the lap time
RACE_NOISE = 0.3         # in p ** CURVE
RETIRE = 0.12
MAX_GAP = 4.0            # %: more is a mistake or a problem, not the pace
RUNS = 20000
FIRST_YEAR = 2022        # first season with the data of the sessions
USUAL_LOSS = 22.0        # s lost with a stop, when it cannot be measured
ACCURACY = {"season": 2026, "rounds": 23,          # measured with only the data known at the time
            "quali": {"error": 2.4, "naive": 3.1, "first": 3, "top3": 1.4},      # naive: like the last round
            "race": {"error": 2.2, "naive": 2.4, "first": 15, "top3": 1.8},      # grid known; naive: as the grid
            "strategy": {"ok": 4, "n": 8}}

_tables = {}


def seconds(t):
    return pd.to_timedelta(t, errors="coerce").dt.total_seconds()


def results(year, max_age=3600):
    """Qualifying and race results of a season, one row per driver."""
    saved = _tables.get(year)
    if saved and time.time() - saved[0] < (max_age if year >= pd.Timestamp.now().year else 1e9):
        return saved[1], saved[2]
    api = Ergast()
    race, quali = season._all_rounds(api.get_race_results, year), season._all_rounds(api.get_qualifying_results, year)
    for t in (race, quali):
        if not t.empty:
            t["code"] = t["driverCode"].where(t["driverCode"].notna(), t["familyName"].str[:3].str.upper())
            t["team"] = t["constructorId"]
    if not quali.empty:
        q = pd.concat([seconds(quali[c]) for c in ("Q1", "Q2", "Q3") if c in quali], axis=1).min(axis=1)
        quali["gap"] = (100 * (q / q.groupby(quali["round"]).transform("min") - 1)).clip(upper=MAX_GAP)
    if not race.empty:
        race["done"] = race["positionText"].astype(str).str.isdigit()
    _tables[year] = (time.time(), quali, race)
    return quali, race


def history(year, round_number):
    """Everything that was known before a round, with the age of every result in rounds."""
    out = []
    for k in (0, 1):
        tables, age = [], 0
        for y in (year, year - 1):
            t = results(y)[k]
            if t.empty:
                continue
            last = round_number if y == year else int(t["round"].max()) + 1
            t = t[t["round"] < last]
            rounds = sorted(t["round"].unique())
            tables.append(t.assign(age=age + len(rounds) - 1 - t["round"].map({r: i for i, r in enumerate(rounds)})))
            age += len(rounds) + NEW_SEASON
        out.append(pd.concat(tables) if tables else pd.DataFrame())
    return out


def form(table, column, drivers):
    """Recent average of driver and car. `drivers`: {code: team}."""
    t = table.dropna(subset=[column])
    weight = 0.5 ** (t["age"] / HALF_LIFE)
    value = t[column] * weight

    def average(by):
        total = weight.groupby(t[by]).sum()
        return value.groupby(t[by]).sum() / total, total
    (own, own_weight), (car, _) = average("code"), average("team")
    worst = float(np.nanpercentile(t[column], 85)) if len(t) else np.nan
    out = {}
    for code, team in drivers.items():
        c = car.get(team, worst)
        # a driver with few races counts less than the car
        w = OWN * min(1, own_weight.get(code, 0) / 2)
        out[code] = w * own.get(code, c) + (1 - w) * c
    return out


def quali_score(year, round_number, drivers, practice=None):
    """Expected gap from pole, in % of the lap time."""
    score = form(history(year, round_number)[0], "gap", drivers)
    if practice:
        low = min(practice.values())
        gaps = {c: min(MAX_GAP, 100 * (t / low - 1)) for c, t in practice.items()}
        score = {c: (1 - PRACTICE) * s + PRACTICE * gaps[c] if c in gaps else s for c, s in score.items()}
    return score


def race_score(year, round_number, drivers, grid):
    """Expected result: the lower the better. `grid`: {code: position}, known or expected."""
    race = history(year, round_number)[1]
    pace = form(race[race["done"]], "position", drivers)
    return {c: GRID * grid.get(c, len(drivers)) ** CURVE + (1 - GRID) * pace[c] ** CURVE for c in drivers}


def simulate(score, noise, retire=0.0, seed=1):
    """Chances of every driver, from many simulated sessions."""
    rng = np.random.default_rng(seed)
    codes = list(score)
    x = np.array([score[c] for c in codes]) + rng.normal(0, noise, (RUNS, len(codes)))
    if retire:
        x[rng.random(x.shape) < retire] += 1000
    place = x.argsort(1).argsort(1) + 1
    rows = [{"code": c, "win": round(100 * float((place[:, i] == 1).mean())),
             "top3": round(100 * float((place[:, i] <= 3).mean())),
             "top10": round(100 * float((place[:, i] <= 10).mean())), "exp": float(score[c])}
            for i, c in enumerate(codes)]
    return sorted(rows, key=lambda r: r["exp"])


# ------------------------------------------------------------------ circuit

def at_circuit(circuit, before, drivers):
    """Record at a circuit of the drivers of today, and the last race held there."""
    key = ("circuit", circuit, before)
    saved = _tables.get(key)
    if saved and time.time() - saved[0] < 86400:
        races = saved[1]
    else:
        races = season._all_rounds(Ergast().get_race_results, circuit=circuit)
        _tables[key] = (time.time(), races)
    if races.empty:
        return [], None
    races = races[races["year"] < before]
    if races.empty:
        return [], None
    races = races.assign(code=races["driverCode"].where(races["driverCode"].notna(), ""),
                         done=races["positionText"].astype(str).str.isdigit())
    rows = []
    for code in drivers:
        t = races[races["code"] == code]
        if t.empty:
            continue
        done = t[t["done"]]
        rows.append({"code": code, "name": f"{t.iloc[-1]['givenName']} {t.iloc[-1]['familyName']}",
                     "races": int(len(t)), "wins": int((t["position"] == 1).sum()),
                     "podiums": int((t["position"] <= 3).sum()), "poles": int((t["grid"] == 1).sum()),
                     "best": int(done["position"].min()) if len(done) else None,
                     "avg": round(float(done["position"].mean()), 1) if len(done) else None})
    rows.sort(key=lambda r: (-r["wins"], -r["podiums"], r["avg"] or 99))
    last = races[races["year"] == races["year"].max()].sort_values(["round", "position"])
    last = last[last["round"] == last["round"].max()]
    return rows, {"year": int(last["year"].iloc[0]), "round": int(last["round"].iloc[0]),
                  "rows": [{"code": r["code"], "name": f"{r['givenName']} {r['familyName']}",
                            "team": r["constructorName"], "teamId": r["constructorId"], "pos": int(r["position"]),
                            "grid": int(r["grid"]), "status": r["positionText"]} for _, r in last.head(10).iterrows()]}


# ------------------------------------------------------------------ strategy

FUEL = 0.055                                               # s per lap, as in analysis.py
WEAR = {"SOFT": 0.095, "MEDIUM": 0.065, "HARD": 0.045}      # s per lap of tyre age, without other data
OFFSET = {"SOFT": 0.0, "MEDIUM": 0.45, "HARD": 0.9}         # s per lap of a new tyre, assumed
LONGEST = {"SOFT": 0.38, "MEDIUM": 0.55, "HARD": 0.7}       # part of the race a set can last, assumed
TRAFFIC = 3.0                                              # s lost in traffic after a stop, assumed


def wear(practice, last_race):
    """Degradation of every compound: practice long runs and last year's race, both pulled towards
    the usual values when they are based on few laps. Each input: rows {c, slope, laps}."""
    out = {}
    for c, usual in WEAR.items():
        total, value, laps = 150.0, 150.0 * usual, 0
        for rows, fuel, trust in ((practice, FUEL, 0.6), (last_race, 0, 1.0)):
            for r in rows or []:
                if r["c"] == c:
                    n = trust * min(r["laps"], 250)
                    total, value, laps = total + n, value + n * min(0.3, max(0.0, r["slope"] + fuel)), laps + r["laps"]
        out[c] = {"wear": round(value / total, 3), "laps": laps}
    return out


def strategies(laps, pit_loss, tyres):
    """Fastest way to split the race, for every number of stops."""
    best = {}

    def cost(c, n):
        return n * OFFSET[c] + tyres[c]["wear"] * n * (n - 1) / 2

    def add(plan):
        plan = tuple(plan)
        kinds = tuple(sorted(c for c, _ in plan))
        time_ = sum(cost(c, n) for c, n in plan) + (len(plan) - 1) * (pit_loss + TRAFFIC)
        if kinds not in best or time_ < best[kinds][0]:
            best[kinds] = (time_, plan)
    limit = {c: int(laps * LONGEST[c]) for c in OFFSET}
    for a in OFFSET:
        for b in OFFSET:
            for n in range(6, laps - 5):
                if a != b and n <= limit[a] and laps - n <= limit[b]:
                    add([(a, n), (b, laps - n)])
                for c in OFFSET:
                    # more than one new set of softs is rarely left for the race
                    if len({a, b, c}) < 2 or (a, b, c).count("SOFT") > 1 or n > limit[a]:
                        continue
                    for m in range(6, laps - n - 5):
                        if m <= limit[b] and laps - n - m <= limit[c]:
                            add([(a, n), (b, m), (c, laps - n - m)])
    rows = sorted(best.values())
    # the faster compound first: it gives a better start
    order = {"SOFT": 0, "MEDIUM": 1, "HARD": 2}
    out = []
    for time_, plan in rows[:4]:
        plan = sorted(plan, key=lambda p: order[p[0]])
        out.append({"plan": [[c, n] for c, n in plan], "gap": round(float(time_ - rows[0][0]), 1), "stops": len(plan) - 1})
    return out


def pit_loss(summary):
    """Time lost with a stop under green flag, from the laps of a race."""
    laps, out = summary["laps"], []
    neutral = {n for p in summary.get("neutral", []) for n in range(p["from"], p["to"] + 1)}
    medians = {p["code"]: p["box"][2] for p in summary["pace"]}
    codes = [d["code"] for d in summary["drivers"]]
    times = {(codes[d], n): t for d, n, t in zip(laps["d"], laps["n"], laps["t"])}
    for p in summary.get("pits", []):
        a, b = times.get((p["code"], p["lap"])), times.get((p["code"], p["lap"] + 1))
        if a and b and p["code"] in medians and p["lap"] > 3 and not {p["lap"], p["lap"] + 1} & neutral:
            out.append(a + b - 2 * medians[p["code"]])
    return round(float(np.median(out)), 1) if len(out) >= 4 else None


def used_strategies(summary):
    """Stops made by the first ten, and tyres of the winner."""
    top = [d["code"] for d in summary["drivers"][:10]]
    stops = {}
    for s in summary["stints"]:
        if s["code"] in top:
            stops[s["code"]] = stops.get(s["code"], 0) + 1
    count = pd.Series(list(stops.values())).value_counts()
    return {"stops": {str(int(k) - 1): int(v) for k, v in count.sort_index().items()},
            "winner": [[s["c"], s["to"] - s["from"] + 1] for s in summary["stints"] if s["code"] == top[0]]}


def build(year, event, info, saved, ask):
    """Everything for the page of a session to come. `saved` reads an analysed session, `ask` queues one."""
    round_number, pending = event["round"], False
    quali, race = history(year, round_number)
    last_round = race[race["age"] == race["age"].min()].sort_values("position")
    drivers = dict(zip(last_round["code"], last_round["team"]))
    who = {r["code"]: {"name": f"{r['givenName']} {r['familyName']}", "team": r["constructorName"],
                       "color": season.color(r["team"])} for _, r in last_round.iterrows()}

    places = season.ask(Ergast().get_race_schedule, season=year)
    circuit = places.loc[places["round"] == round_number, "circuitId"]
    record, last = at_circuit(circuit.iloc[0], year, list(drivers)) if len(circuit) else ([], None)
    for r in last["rows"] if last else []:
        r["color"] = season.color(r.pop("teamId"))

    started = {s["code"]: s for s in event["sessions"] if not s.get("upcoming")}
    practice, runs = {}, []
    for code in ("FP1", "FP2", "FP3"):
        if code in started:
            summary = saved(year, round_number, code)
            if summary is None:
                pending = ask(year, round_number, code)["status"] == "building" or pending
                continue
            runs += summary["degradation"]
            for r in summary["ranking"]:
                practice[r["code"]] = min(practice.get(r["code"], 1e9), r["best"])

    grid = {}
    if "Q" in started:
        table = results(year, 300)[0]
        table = table[table["round"] == round_number] if not table.empty else table
        grid = {c: int(p) for c, p in zip(table["code"], table["position"])} if len(table) else {}
        if not grid and (summary := saved(year, round_number, "Q")):
            grid = {d["code"]: int(d["pos"]) for d in summary["drivers"] if d["pos"]}

    score = quali_score(year, round_number, drivers, practice if len(practice) >= 10 else None)
    out = {"year": year, "event": event["event"], "gp": event["gp"], "location": event["location"],
           "session": info["name"], "code": info["code"], "date": info["date"], "sessions": event["sessions"][::-1],
           "drivers": who, "record": record[:8], "last": last, "practice": len(practice) >= 10,
           "quali": None if grid else simulate(score, QUALI_NOISE), "grid": bool(grid), "accuracy": ACCURACY}
    expected = grid or {c: i + 1 for i, c in enumerate(sorted(score, key=score.get))}
    out["race"] = simulate(race_score(year, round_number, drivers, expected), RACE_NOISE, RETIRE)

    old = None
    if last and last["year"] >= FIRST_YEAR:
        old = saved(last["year"], last["round"], "R")
        if old is None:
            pending = ask(last["year"], last["round"], "R")["status"] == "building" or pending
    laps = old["meta"]["laps"] if old else None
    if laps:
        tyres, loss = wear(runs, old["degradation"]), pit_loss(old)
        out["strategy"] = {"laps": laps, "loss": loss or USUAL_LOSS, "measured": loss is not None, "tyres": tyres,
                           "practice": bool(runs), "plans": strategies(laps, loss or USUAL_LOSS, tyres),
                           "used": {"year": last["year"], **used_strategies(old)}}
    out["pending"] = pending
    return out
