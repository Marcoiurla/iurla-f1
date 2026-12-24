"""Turns a FastF1 session into compact data, computed once and then served as it is."""
import logging

import numpy as np
import pandas as pd

from . import energy
from .align import Track

logger = logging.getLogger("iurla_f1")

GRID = 600                 # telemetry samples per lap, equally spaced along the track
CHICANE = 150              # m: corners closer than this are analysed together
FUEL_EFFECT = 0.055        # s/lap gained as fuel burns off: an assumption, shown in the app
CHANNELS = ("time", "speed", "throttle", "brake", "gear", "rpm", "x", "y", "z")


def sec(series):
    return series.dt.total_seconds().to_numpy(dtype=float)


def num(v, digits=3):
    """A JSON-safe number."""
    if v is None or pd.isna(v) or not np.isfinite(v):
        return None
    return round(float(v), digits)


def nums(values, digits=3):
    return [num(v, digits) for v in values]


# ------------------------------------------------------------------ telemetry

def read_laps(session, laps):
    """Raw data of every timed lap: times, first estimate of the position, sectors."""
    out = []
    for number, group in laps.groupby("DriverNumber"):
        if number not in session.car_data or number not in session.pos_data:
            continue
        car, pos = session.car_data[number], session.pos_data[number]
        t = sec(car["SessionTime"])
        if len(t) < 10 or len(pos) < 10:
            continue
        speed = car["Speed"].to_numpy(dtype=float)
        source = {
            "t": t, "speed": speed, "throttle": np.clip(car["Throttle"].to_numpy(dtype=float), 0, 100),
            "rpm": car["RPM"].to_numpy(dtype=float), "brake": car["Brake"].to_numpy(dtype=float) * 100,
            "gear": car["nGear"].to_numpy(dtype=float), "tp": sec(pos["SessionTime"]),
            "xyz": pos[["X", "Y", "Z"]].to_numpy(dtype=float),
            "dist": np.concatenate([[0], np.cumsum(np.diff(t) * (speed[1:] + speed[:-1]) / 7.2)])}
        for _, lap in group.iterrows():
            if pd.isna(lap["LapTime"]) or pd.isna(lap["Time"]):
                continue
            t1 = lap["Time"].total_seconds()
            t0 = t1 - lap["LapTime"].total_seconds()
            inside = (t > t0) & (t < t1)
            if inside.sum() < 100:
                continue
            times = np.concatenate([[t0], t[inside], [t1]])
            d = np.interp(times, t, source["dist"])
            length = d[-1] - d[0]
            if length < 1000:
                continue
            sectors = None
            if pd.notna(lap["Sector1Time"]) and pd.notna(lap["Sector2Time"]):
                s1 = lap["Sector1Time"].total_seconds()
                sectors = (s1, s1 + lap["Sector2Time"].total_seconds())
            out.append({"key": f"{lap['Driver']}:{int(lap['LapNumber'])}", "src": source, "times": times,
                        "u": (d - d[0]) / length, "length": length, "sectors": sectors,
                        "time": t1 - t0, "ok": bool(lap["IsAccurate"])})
    return out


def align_laps(raw, use=(0, 1)):
    """Improve the position of the laps with the GPS and the sector times (see align.py)."""
    good = sorted((r for r in raw if r["ok"] and r["sectors"]), key=lambda r: r["time"])
    track = None
    for r in good[:5]:
        s = r["src"]
        near = (s["tp"] > r["times"][0] - 2) & (s["tp"] < r["times"][-1] + 2)
        if near.sum() > 100:
            track = Track(r["times"], r["u"], s["tp"][near], s["xyz"][near, :2])
            if track.valid:
                break
    if track is None or not track.valid:
        return None
    for r in raw:
        s = r["src"]
        near = slice(*np.searchsorted(s["tp"], [r["times"][0], r["times"][-1]]))
        r["raw"], r["u"] = r["u"], track.correct(r["times"], r["u"], s["tp"][near], s["xyz"][near, :2])

    def lines(r, u):
        return np.array([np.interp(r["times"][0] + q, r["times"], u) for q in r["sectors"]])

    track.set_lines([lines(r, r["u"]) for r in good])
    if track.lines is not None and use:
        # the GPS of a car is sometimes wrong: the official sector times tell when to ignore it
        for r in raw:
            if r["sectors"]:
                far = [np.abs(lines(r, u) - track.lines)[list(use)].max() for u in (r["u"], r["raw"])]
                if far[1] < far[0]:
                    r["u"] = r["raw"]
    for r in raw:
        r["u"] = track.anchor(r["times"], r["u"], r["sectors"], use)
    return track


def build_telemetry(session, laps):
    """Resample every timed lap on the same grid. Return (arrays, track length)."""
    raw = read_laps(session, laps)
    if not raw:
        return None, None
    align_laps(raw)
    grid = np.linspace(0, 1, GRID)
    out = {c: [] for c in CHANNELS}
    for r in raw:
        s, times = r["src"], r["times"]
        # a tiny slope keeps the positions increasing, so that the time can be read back
        at = np.interp(grid, r["u"] + np.linspace(0, 1e-7, len(times)), times)
        at[0], at[-1] = times[0], times[-1]
        out["time"].append(at - times[0])
        for name in ("speed", "throttle", "rpm"):
            out[name].append(np.interp(at, s["t"], s[name]))
        nearest = np.clip(np.searchsorted(s["t"], at), 0, len(s["t"]) - 1)
        out["brake"].append(s["brake"][nearest])
        out["gear"].append(s["gear"][nearest])
        for k, name in enumerate("xyz"):
            out[name].append(np.interp(at, s["tp"], s["xyz"][:, k]))
    kinds = {"time": np.float32, "speed": np.float32, "throttle": np.uint8, "brake": np.uint8,
             "gear": np.uint8, "rpm": np.uint16, "x": np.int32, "y": np.int32, "z": np.int32}
    arrays = {c: np.asarray(out[c]).astype(kinds[c]) for c in CHANNELS}
    arrays["keys"] = np.asarray([r["key"] for r in raw])
    lengths = [r["length"] for r in raw if r["ok"]]
    return arrays, float(np.median(lengths)) if lengths else None


def estimate_corners(telemetry, ranking):
    """Slow points of the fastest lap, for the circuits whose corners are not published yet.
    They get letters, because the official numbers are not known."""
    keys = telemetry["keys"].tolist()
    best = next((keys.index(k) for k in (f"{r['code']}:{r['lap']}" for r in ranking) if k in keys), None)
    if best is None:
        return []
    speed, x, y = (telemetry[c][best].astype(float) for c in ("speed", "x", "y"))
    corners, reach = [], GRID // 40
    for i in range(reach, GRID - reach):
        window = speed[i - reach:i + reach + 1]
        if speed[i] == window.min() and window[0] - speed[i] > 8 and window[-1] - speed[i] > 8 \
                and (not corners or i - corners[-1] > reach):
            corners.append(i)
    # the label goes on the outside of the corner
    out = []
    for k, i in enumerate(corners[:26]):
        dx = 2 * x[i] - x[i - reach] - x[i + reach]
        dy = 2 * y[i] - y[i - reach] - y[i + reach]
        out.append({"n": chr(65 + k), "u": round(i / (GRID - 1), 4), "x": num(x[i], 0), "y": num(y[i], 0),
                    "angle": num(np.degrees(np.arctan2(dy, dx)), 1)})
    return out


def build_corners(session, length):
    try:
        info = session.get_circuit_info()
        return {"rotation": float(info.rotation), "corners": [
            {"n": f"{int(c['Number'])}{c['Letter'] or ''}", "u": round(float(c["Distance"]) / length, 4),
             "x": num(c["X"], 0), "y": num(c["Y"], 0), "angle": num(c["Angle"], 1)}
            for _, c in info.corners.iterrows() if 0 < c["Distance"] < length]}
    except Exception as e:
        logger.warning("Corners not available: %s", e)
        return {"rotation": 0.0, "corners": []}


# ------------------------------------------------------------------ session

def build_drivers(session):
    results, drivers = session.results, []
    with_laps = set(session.laps["Driver"].dropna())
    for _, r in results.iterrows():
        if r["Abbreviation"] not in with_laps:
            continue
        color = str(r.get("TeamColor") or "").strip()
        drivers.append({
            "code": r["Abbreviation"], "num": str(r["DriverNumber"]),
            "name": r.get("FullName") or r["Abbreviation"], "team": r["TeamName"],
            "color": f"#{color}" if len(color) == 6 else "#9c9c9c",
            "pos": num(r["Position"], 0), "cls": str(r.get("ClassifiedPosition") or ""),
            "grid": num(r.get("GridPosition"), 0), "points": num(r.get("Points"), 1),
            "status": str(r.get("Status") or "")})
    return drivers


def clean_laps(laps):
    """Laps that say something about the pace: green flag, no pit stop, no big mistakes."""
    ok = laps[laps["IsAccurate"].astype(bool) & (laps["TrackStatus"].astype(str) == "1")
              & laps["PitInTime"].isna() & laps["PitOutTime"].isna() & laps["LapTime"].notna()]
    if ok.empty:
        return ok.assign(sec=[])
    ok = ok.assign(sec=ok["LapTime"].dt.total_seconds())
    return ok[ok["sec"] < ok.groupby("Driver")["sec"].transform("median") * 1.04]


def lap_table(laps, codes, clean_index):
    index = {c: i for i, c in enumerate(codes)}
    laps = laps[laps["Driver"].isin(index)]
    return {
        "d": [index[d] for d in laps["Driver"]], "n": [int(n) for n in laps["LapNumber"]],
        "t": nums(sec(laps["LapTime"])), "s1": nums(sec(laps["Sector1Time"])),
        "s2": nums(sec(laps["Sector2Time"])), "s3": nums(sec(laps["Sector3Time"])),
        "st": nums(laps["SpeedST"], 0), "c": [c if isinstance(c, str) else "UNKNOWN" for c in laps["Compound"]],
        "life": nums(laps["TyreLife"], 0), "stint": nums(laps["Stint"], 0), "pos": nums(laps["Position"], 0),
        "end": nums(sec(laps["Time"])), "ok": [int(i in clean_index) for i in laps.index]}


def build_ranking(laps, codes):
    """Best lap, ideal lap, best sectors and top speed of every driver."""
    valid = laps[laps["Deleted"].fillna(False).astype(bool) == False]  # noqa: E712
    rows = []
    for code in codes:
        mine = valid[valid["Driver"] == code]
        best = mine["LapTime"].min()
        if pd.isna(best):
            continue
        fastest = mine.loc[mine["LapTime"].idxmin()]
        sectors = [mine[f"Sector{i}Time"].dt.total_seconds().min() for i in (1, 2, 3)]
        speed = laps.loc[laps["Driver"] == code, ["SpeedST", "SpeedI1", "SpeedI2", "SpeedFL"]].max().max()
        rows.append({"code": code, "best": num(best.total_seconds()), "lap": int(fastest["LapNumber"]),
                     "compound": fastest["Compound"] if isinstance(fastest["Compound"], str) else "UNKNOWN",
                     "ideal": num(sum(sectors)), "sectors": nums(sectors),
                     "lapSectors": nums(fastest[f"Sector{i}Time"].total_seconds() for i in (1, 2, 3)),
                     "speed": num(speed, 0), "laps": int(len(laps[laps["Driver"] == code]))})
    return sorted(rows, key=lambda r: r["best"])


def build_stints(laps, codes):
    rows = []
    for (code, stint), g in laps.groupby(["Driver", "Stint"]):
        if code in codes:
            compound = g["Compound"].dropna()
            rows.append({"code": code, "stint": int(stint), "from": int(g["LapNumber"].min()),
                         "to": int(g["LapNumber"].max()), "c": compound.iloc[0] if len(compound) else "UNKNOWN",
                         "life": num(g["TyreLife"].max(), 0)})
    return rows


def build_pits(laps, codes):
    pits = []
    for code in codes:
        mine = laps[laps["Driver"] == code].sort_values("LapNumber")
        for (_, a), (_, b) in zip(mine.iterrows(), list(mine.iterrows())[1:]):
            if pd.notna(a["PitInTime"]) and pd.notna(b["PitOutTime"]):
                lane = (b["PitOutTime"] - a["PitInTime"]).total_seconds()
                if 0 < lane < 120:   # longer: the race was stopped
                    pits.append({"code": code, "lap": int(a["LapNumber"]), "lane": num(lane, 1)})
    return pits


def build_degradation(clean, israce):
    """Seconds lost per lap of tyre age, once the fuel effect is removed.

    Every stint is compared with its own average, so that the pace of the car does not matter."""
    rows = []
    if clean.empty:
        return rows
    corrected = clean.assign(y=clean["sec"] + (FUEL_EFFECT * clean["LapNumber"] if israce else 0),
                             x=clean["TyreLife"]).dropna(subset=["x", "y"])
    for compound, g in corrected[corrected["Compound"] != "UNKNOWN"].groupby("Compound"):
        stints = g.groupby(["Driver", "Stint"])
        g = g[stints["x"].transform("size") >= 6]
        stints = g.groupby(["Driver", "Stint"])
        if len(g) < 25 or stints.ngroups < 4:
            continue
        x, y = g["x"] - stints["x"].transform("mean"), g["y"] - stints["y"].transform("mean")
        slope = float((x * y).sum() / (x * x).sum())
        curve = (g["y"] - stints["y"].transform("mean") + slope * (stints["x"].transform("mean") - g["x"].min()))
        by_age = curve.groupby(g["x"]).agg(["median", "size"])
        by_age = by_age[by_age["size"] >= 3]
        rows.append({"c": compound, "slope": num(slope), "laps": int(len(g)),
                     "stints": int(stints.ngroups),
                     "curve": [[int(a), num(m)] for a, m in by_age["median"].items()]})
    return sorted(rows, key=lambda r: r["slope"])


def build_pace(clean, codes):
    rows = []
    for code in codes:
        s = clean.loc[clean["Driver"] == code, "sec"]
        if len(s) >= 5:
            q = s.quantile([0.05, 0.25, 0.5, 0.75, 0.95])
            rows.append({"code": code, "box": nums(q), "mean": num(s.mean()),
                         "std": num(s.std()), "n": int(len(s))})
    return sorted(rows, key=lambda r: r["box"][2])


def build_neutral(laps):
    """Laps under safety car (4), virtual safety car (6, 7) or red flag (5)."""
    periods = []
    status = laps.groupby("LapNumber")["TrackStatus"].agg(lambda s: "".join(set("".join(s.astype(str)))))
    for lap, codes in status.items():
        kind = "RED" if "5" in codes else "SC" if "4" in codes else "VSC" if set(codes) & {"6", "7"} else None
        if not kind:
            continue
        if periods and periods[-1]["kind"] == kind and periods[-1]["to"] == lap - 1:
            periods[-1]["to"] = int(lap)
        else:
            periods.append({"kind": kind, "from": int(lap), "to": int(lap)})
    return periods


def build_weather(session):
    try:
        w = session.weather_data
        step = max(1, len(w) // 150)
        w = w.iloc[::step]
        t = sec(w["Time"])
        return {"min": nums((t - t[0]) / 60, 1), "air": nums(w["AirTemp"], 1), "track": nums(w["TrackTemp"], 1),
                "hum": nums(w["Humidity"], 0), "wind": nums(w["WindSpeed"], 1),
                "rain": [int(r) for r in w["Rainfall"]]}
    except Exception as e:
        logger.warning("Weather not available: %s", e)
        return None


def build_energy(session, telemetry, clean, ranking, race):
    if telemetry is None or int(session.event.year) < energy.FIRST_YEAR:
        return None
    try:
        w = session.weather_data
        air = float(w["Pressure"].mean() * 100 / (287 * (273.15 + w["AirTemp"].mean())))
        wanted = [(d, int(n)) for d, n in zip(clean["Driver"], clean["LapNumber"])] if race \
            else [(r["code"], r["lap"]) for r in ranking]
        return energy.build(telemetry, wanted, air, int(session.laps["LapNumber"].max()), race,
                            int(session.event.year))
    except Exception as e:
        logger.warning("Energy not estimated: %s", e)
        return None


def build(session, event, info):
    """All the data of a session: (summary, telemetry arrays)."""
    laps = session.laps
    laps["Compound"] = laps["Compound"].replace("TEST_UNKNOWN", "UNKNOWN")
    is_race = info["code"] in ("R", "S")
    drivers = build_drivers(session)
    codes = [d["code"] for d in drivers]
    ranking = build_ranking(laps, codes)
    if not is_race and all(d["pos"] is None for d in drivers):
        order = {r["code"]: i + 1 for i, r in enumerate(ranking)}
        for d in drivers:
            d["pos"] = order.get(d["code"])
        drivers.sort(key=lambda d: d["pos"] or 99)
        codes = [d["code"] for d in drivers]
    telemetry, length = build_telemetry(session, laps)
    clean = clean_laps(laps)
    track = build_corners(session, length) if length else {"rotation": 0.0, "corners": []}
    if telemetry is not None and not track["corners"]:
        track.update(corners=estimate_corners(telemetry, ranking), estimated=True)
    summary = {
        "meta": {"year": int(session.event.year), "round": event["round"], "gp": event["gp"],
                 "event": event["event"], "location": event["location"], "session": info["name"],
                 "code": info["code"], "date": info["date"], "race": is_race, "built": pd.Timestamp.now("UTC").isoformat(),
                 "length": num(length, 0), "laps": int(laps["LapNumber"].max()), "fuel": FUEL_EFFECT},
        "drivers": drivers, "laps": lap_table(laps, codes, set(clean.index)), "ranking": ranking,
        "stints": build_stints(laps, codes), "pace": build_pace(clean, codes),
        "degradation": build_degradation(clean, is_race), "weather": build_weather(session),
        "track": track, "energy": build_energy(session, telemetry, clean, ranking, is_race),
        "telemetry": telemetry is not None}
    if is_race:
        summary["pits"] = build_pits(laps, codes)
        summary["neutral"] = build_neutral(laps)
    return summary, telemetry


# ------------------------------------------------------------------ comparison of two laps

def acceleration(u, time, speed, x, y, length):
    """Longitudinal and lateral g, from the speed and from the curvature of the line."""
    def smooth(v, k=9):
        return np.convolve(np.pad(v, k // 2, mode="edge"), np.ones(k) / k, mode="valid")
    v = smooth(speed.astype(float) / 3.6)
    s = u * length
    lon = v * np.gradient(v, s) / 9.81
    x, y = smooth(x / 10.0, 13), smooth(y / 10.0, 13)      # 1/10 m -> m
    dx, dy = np.gradient(x, s), np.gradient(y, s)
    curvature = (dx * np.gradient(dy, s) - dy * np.gradient(dx, s)) / np.maximum((dx**2 + dy**2) ** 1.5, 1e-6)
    lat = smooth(v**2 * curvature / 9.81)
    return np.clip(lon, -7, 4), np.clip(lat, -7, 7)


def braking_point(brake, lo, apex):
    """Start of the longest braking before the apex: a dab on the straight does not count."""
    on = np.concatenate([[0], (brake[lo:apex + 1] > 0).astype(int), [0]])
    starts, ends = np.where(np.diff(on) == 1)[0], np.where(np.diff(on) == -1)[0]
    if not len(starts):
        return None
    start = starts[np.argmax(ends - starts)]
    return lo + start if start > 0 else None


def corner_report(corners, u, a, b, delta, length):
    """What the two drivers do in every corner. The delta is positive when B is slower."""
    if not corners:
        return []
    # chicanes are one section: the telemetry is too coarse to split the time between their corners
    groups = [[corners[0]]]
    for c in corners[1:]:
        if (c["u"] - groups[-1][-1]["u"]) * length < CHICANE:
            groups[-1].append(c)
        else:
            groups.append([c])
    edges = [0] + [(g[-1]["u"] + h[0]["u"]) / 2 for g, h in zip(groups, groups[1:])] + [1]
    rows = []
    for i, group in enumerate(groups):
        first, last = group[0], group[-1]
        lo, hi = np.searchsorted(u, edges[i]), min(np.searchsorted(u, edges[i + 1]), GRID - 1)
        near = (u > first["u"] - 70 / length) & (u < last["u"] + 70 / length)
        near[:lo] = near[hi + 1:] = False
        if hi - lo < 4 or not near.any():
            continue
        row = {"n": first["n"] if first is last else f"{first['n']}-{last['n']}", "from": round(float(u[lo]), 4), "to": round(float(u[hi]), 4),
               "gain": num(delta[hi] - delta[lo])}
        for key, t in (("a", a), ("b", b)):
            apex = np.where(near)[0][np.argmin(t["speed"][near])]
            brake = braking_point(t["brake"], lo, apex)
            after = np.where(t["throttle"][apex:hi + 1] >= 95)[0]
            row[key] = {"entry": num(t["speed"][lo:apex + 1].max(), 0), "min": num(t["speed"][apex], 0), "gear": int(t["gear"][apex]),
                        "brake": num((first["u"] - u[brake]) * length, 0) if brake else None,
                        "full": num((u[apex + after[0]] - last["u"]) * length, 0) if len(after) and after[0] > 0 else None}
        rows.append(row)
    return rows


def sector_lines(summary, telemetry):
    """Position of the end of sectors 1 and 2, as a fraction of the lap."""
    index = {k: i for i, k in enumerate(telemetry["keys"].tolist())}
    u, found = np.linspace(0, 1, GRID), []
    for r in summary["ranking"]:
        i, s = index.get(f"{r['code']}:{r['lap']}"), r["lapSectors"]
        if i is not None and s[0] and s[1]:
            found.append(np.interp([s[0], s[0] + s[1]], telemetry["time"][i], u))
    return nums(np.median(found, axis=0), 4) if found else []


def battery_levels(summary, telemetry, points=200):
    """Charge of the battery along the best lap of every driver."""
    battery, meta = summary.get("energy"), summary["meta"]
    if not battery:
        return None
    index = {k: i for i, k in enumerate(telemetry["keys"].tolist())}
    u, rows = np.linspace(0, 1, points), []
    for r in summary["ranking"]:
        i = index.get(f"{r['code']}:{r['lap']}")
        if i is not None:
            lap = energy.make_lap(telemetry, i, battery["air"], energy.mass_at(r["lap"], meta["laps"], meta["race"]),
                                  meta["year"], meta["race"])
            rows.append({"code": r["code"], "lap": r["lap"],
                         "level": nums(np.interp(u, lap.u, energy.level(lap, battery["area"], meta["race"])), 2)})
    return {"capacity": energy.rules(meta["year"]).capacity, "dist": nums(u * meta["length"], 0),
            "sectors": sector_lines(summary, telemetry), "rows": rows}


def compare(first, second):
    """Two laps: (summary, telemetry, index of the lap) each. The second can come from another year:
    then both laps are laid on the corners of the first."""
    u = np.linspace(0, 1, GRID)
    summary, length = first[0], first[0]["meta"]["length"]
    a, b = ({c: telemetry[c][i] for c in CHANNELS} for _, telemetry, i in (first, second))
    delta = b["time"].astype(float) - a["time"].astype(float)
    corners = corner_report(summary["track"]["corners"], u, a, b, delta, length)
    out = {"lengths": [length, second[0]["meta"]["length"]], "dist": nums(u * length, 0), "delta": nums(delta), "corners": corners,
           "sectors": sector_lines(summary, first[1]), "capacity": max(energy.rules(x[0]["meta"]["year"]).capacity for x in (first, second))}
    for key, t, (own, telemetry, i) in (("a", a, first), ("b", b, second)):
        lon, lat = acceleration(u, t["time"], t["speed"], t["x"], t["y"], own["meta"]["length"])
        out[key] = {"time": nums(t["time"]), "speed": nums(t["speed"], 1), "throttle": t["throttle"].tolist(),
                    "brake": t["brake"].tolist(), "gear": t["gear"].tolist(), "rpm": t["rpm"].tolist(),
                    "x": t["x"].tolist(), "y": t["y"].tolist(), "lon": nums(lon, 2), "lat": nums(lat, 2),
                    "stats": {"top": num(t["speed"].max(), 0), "min": num(t["speed"].min(), 0),
                              "full": num(share(t["time"], t["throttle"] >= 98), 1),
                              "brake": num(share(t["time"], t["brake"] > 0), 1),
                              "coast": num(share(t["time"], (t["throttle"] < 5) & (t["brake"] == 0)), 1),
                              "shifts": int((np.diff(t["gear"].astype(int)) != 0).sum())}}
        battery, meta = own.get("energy"), own["meta"]
        if battery:
            number = int(str(telemetry["keys"][i]).split(":")[1])
            lap = energy.make_lap(telemetry, i, battery["air"],
                                  energy.mass_at(number, meta["laps"], meta["race"]), meta["year"], meta["race"])
            power = energy.battery(lap, battery["area"])
            out[key]["battery"] = nums(np.interp(t["time"].astype(float), lap.t, power), 0)
            out[key]["level"] = nums(np.interp(t["time"].astype(float), lap.t, energy.level(lap, battery["area"], meta["race"])), 2)
            out[key]["energy"] = energy.totals(lap, battery["area"])
    return out


def share(time, mask):
    """Percentage of the lap time spent in a given condition."""
    dt = np.gradient(time.astype(float))
    return 100 * dt[mask].sum() / dt.sum()
