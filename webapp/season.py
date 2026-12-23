"""Season statistics, from the results published by Jolpica-F1 (no F1 account needed)."""
import time

import pandas as pd
from fastf1.ergast import Ergast
from fastf1.exceptions import ErgastInvalidRequestError

_saved = {}
# by Jolpica constructor id
TEAM_COLORS = {"red_bull": "#4781D7", "mclaren": "#F47600", "mercedes": "#00D7B6", "ferrari": "#ED1131",
               "rb": "#6C98FF", "alpine": "#00A1E8", "haas": "#9C9FA2", "williams": "#1868DB", "audi": "#F50537",
               "aston_martin": "#229971", "cadillac": "#909090", "sauber": "#52E252", "alfa": "#C92D4B",
               "alphatauri": "#5E8FAA"}


def color(team_id):
    return TEAM_COLORS.get(team_id, "#9c9c9c")
PAGE = 100


def ask(fetch, **what):
    """A request to Jolpica, which refuses more than a few of them per second."""
    for pause in (2, 3, 5, 10, 20, None):
        try:
            return fetch(limit=PAGE, **what)
        except ErgastInvalidRequestError as e:
            if pause is None or "Too Many" not in str(e):
                raise
            time.sleep(pause)


def _all_rounds(fetch, year=None, **what):
    """All the pages of a request, joined in one table."""
    if year:
        what["season"] = year
    tables, offset = [], 0
    while True:
        r = ask(fetch, offset=offset, **what)
        for (_, race), rows in zip(r.description.iterrows(), r.content):
            tables.append(rows.assign(year=int(race["season"]), round=int(race["round"]), race=race["raceName"]))
        offset += PAGE
        time.sleep(0.3)
        if offset >= r.total_results or offset > 3000:
            break
    return pd.concat(tables, ignore_index=True) if tables else pd.DataFrame()


def build(year):
    saved = _saved.get(year)
    if saved and time.time() - saved[0] < 3600:
        return saved[1]
    api = Ergast()
    races = _all_rounds(api.get_race_results, year)
    if races.empty:
        return None
    quali = _all_rounds(api.get_qualifying_results, year)
    sprints = _all_rounds(api.get_sprint_results, year)
    code = lambda t: t["driverCode"].where(t["driverCode"].notna(), t["familyName"].str[:3].str.upper())
    for t in (races, quali, sprints):
        if not t.empty:
            t["code"] = code(t)
    rounds = sorted(int(r) for r in races["round"].unique())
    points = pd.concat([t[["code", "round", "points", "constructorName"]] for t in (races, sprints) if not t.empty])

    drivers = []
    for c, mine in races.groupby("code"):
        q = quali[quali["code"] == c] if not quali.empty else quali
        per_round = points[points["code"] == c].groupby("round")["points"].sum()
        finished = mine[mine["positionText"].astype(str).str.isdigit()]
        started = finished[finished["grid"] > 0]
        last = mine.sort_values("round").iloc[-1]
        drivers.append({
            "code": c, "name": f"{last['givenName']} {last['familyName']}", "team": last["constructorName"],
            "color": color(last["constructorId"]),
            "points": float(per_round.sum()), "wins": int((mine["position"] == 1).sum()),
            "podiums": int((mine["position"] <= 3).sum()),
            "poles": int((q["position"] == 1).sum()) if len(q) else 0,
            "quali": round(float(q["position"].mean()), 1) if len(q) else None,
            "race": round(float(finished["position"].mean()), 1) if len(finished) else None,
            "gained": int((started["grid"] - started["position"]).sum()), "out": int(len(mine) - len(finished)),
            "races": int(len(mine)),
            "form": [int(p) if str(t).isdigit() else None for p, t in
                     mine.sort_values("round")[["position", "positionText"]].tail(5).itertuples(index=False)],
            "progress": per_round.reindex(rounds, fill_value=0).cumsum().tolist()})
    # equal points: the best results count
    drivers.sort(key=lambda d: (-d["points"], -d["wins"], -d["podiums"], d["race"] or 99))

    ids = dict(zip(races["constructorName"], races["constructorId"]))
    teams = [{"team": t, "color": color(ids.get(t)), "points": float(g["points"].sum()),
              "progress": g.groupby("round")["points"].sum().reindex(rounds, fill_value=0).cumsum().tolist()}
             for t, g in points.groupby("constructorName")]
    teams.sort(key=lambda t: -t["points"])

    result = {"year": year, "rounds": [{"n": r, "race": races.loc[races["round"] == r, "race"].iloc[0]
                                        .replace(" Grand Prix", "")} for r in rounds],
              "drivers": drivers, "teams": teams, "duels": _duels(races, quali)}
    _saved[year] = (time.time(), result)
    return result


def _duels(races, quali):
    """Team-mates head to head, in the events that both took part in."""
    out = []
    for team, g in races.groupby("constructorName"):
        pair = g["code"].value_counts().index[:2].tolist()
        if len(pair) < 2:
            continue
        a, b = sorted(pair)
        row = {"team": team, "a": a, "b": b, "color": color(g["constructorId"].iloc[0])}
        for key, table in (("race", races), ("quali", quali)):
            wins = [0, 0]
            if not table.empty:
                t = table[(table["constructorName"] == team) & table["code"].isin([a, b])]
                if key == "race":   # only when both are classified
                    t = t[t["positionText"].astype(str).str.isdigit()]
                both = t.pivot_table(index="round", columns="code", values="position").reindex(columns=[a, b]).dropna()
                wins = [int((both[a] < both[b]).sum()), int((both[b] < both[a]).sum())]
            row[key] = wins
        out.append(row)
    return out
