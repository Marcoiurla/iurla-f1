"""What a circuit asks of car and tyres, from 1 to 5, and the weather forecast of the weekend.

The marks compare the circuits with each other. They are measured: braking, traction, power and corners on the
best qualifying laps, overtaking and safety cars on the races since 2022, tyres half on the lap (energy) and half
on the races (wear). They are saved in circuits.json. For a circuit that is not there, the ones of the lap are measured on the session itself."""
import json
import logging
import os
import time
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np
import requests

from . import analysis, data

logger = logging.getLogger("iurla_f1")

TABLE = json.loads((Path(__file__).resolve().parent / "circuits.json").read_text(encoding="utf-8"))
LAPS = 3                   # fastest drivers whose best lap is measured
HOLD = 1800                # s: how long a forecast is kept
FORECAST = "https://api.open-meteo.com/v1/forecast"
PAST_FORECAST = "https://historical-forecast-api.open-meteo.com/v1/forecast"      # only with a simulated NOW
_forecasts = {}


def place_of(event):
    return data.SAME_PLACE.get(event["location"], event["location"])


def measure(summary, telemetry):
    """Raw values of a circuit, from the best laps of the first drivers."""
    index = {k: i for i, k in enumerate(telemetry["keys"].tolist())}
    u, length, rows = np.linspace(0, 1, analysis.GRID), summary["meta"]["length"], []
    for r in summary["ranking"]:
        i = index.get(f"{r['code']}:{r['lap']}")
        if i is None or len(rows) == LAPS:
            continue
        t = {c: telemetry[c][i].astype(float) for c in ("time", "speed", "throttle", "brake", "x", "y")}
        lon, lat = analysis.acceleration(u, t["time"], t["speed"], t["x"], t["y"], length)
        dt, v = np.gradient(t["time"]), t["speed"] / 3.6
        lap, full = dt.sum(), t["throttle"] >= 98
        corner, straight = (dt * (np.abs(lat) > 1.5)).sum(), (dt * (full & (t["speed"] > 270))).sum()
        rows.append({"downforce": corner / (corner + straight),
                     "braking": (dt * -lon * 9.81 * ((lon < -1) & (t["brake"] > 0))).sum() / lap,
                     "traction": (dt * lon * 9.81 * ((lon > .3) & (t["speed"] < 200))).sum() / lap,
                     "tyres": (dt * np.hypot(lat, lon) * v).sum() / lap,
                     "power": 100 * (dt * full).sum() / lap})
    return {k: float(np.mean([r[k] for r in rows])) for k in rows[0]} if rows else None


def mark(value, scale):
    """From 1 to 5, on the scale of all the circuits."""
    low, high = scale
    return int(np.clip(round(1 + 4 * (value - low) / (high - low)), 1, 5))


def ratings(event, session=None):
    """Marks of a circuit. `session`: (summary, telemetry) to measure one that is not in the table."""
    known = TABLE["circuits"].get(place_of(event))
    if known:
        return {k: known[k] for k in ("marks", "power", "races", "sc", "passes") if k in known}
    raw = measure(*session) if session else None
    return raw and {"marks": {k: mark(v, TABLE["scales"][k]) for k, v in raw.items()}, "power": round(raw["power"])}


def position(year, event):
    """Latitude and longitude, or None."""
    known = TABLE["circuits"].get(place_of(event))
    if known:
        return known["at"]
    try:
        from fastf1.ergast import Ergast

        from . import season
        t = season.ask(Ergast().get_race_schedule, season=year)
        row = t[t["round"] == event["round"]].iloc[0]
        return [float(row["lat"]), float(row["long"])]
    except Exception as e:
        logger.warning("Position of %s not found: %s", event["location"], e)
        return None


def weather(year, event):
    """Forecast for the sessions still to come, from the Monday of the race week. Before: the day it arrives."""
    at = data.now()
    coming = [s for s in event["sessions"][::-1] if data.expected_end(s) > at]
    if not coming:
        return None
    last = datetime.fromisoformat(event["sessions"][0]["date"])
    first = datetime.fromisoformat(event["sessions"][-1]["date"])
    # tests can last from one week to the next: the Monday of the first day
    monday = datetime.combine((first if event["round"] > data.TEST else last).date(), datetime.min.time())
    monday -= timedelta(days=monday.weekday())
    if at < monday:
        return {"from": monday.isoformat()}
    key = (year, event["round"])
    saved = _forecasts.get(key)
    if not saved or time.time() - saved[0] > HOLD:
        where = position(year, event)
        try:
            simulated = bool(os.environ.get("NOW"))
            r = requests.get(PAST_FORECAST if simulated else FORECAST, timeout=10, params={
                "latitude": where[0], "longitude": where[1], "timezone": "GMT", "start_date": first.date().isoformat(),
                "end_date": (last + timedelta(days=1)).date().isoformat(),
                "hourly": "temperature_2m,precipitation_probability,precipitation,wind_speed_10m,weather_code"})
            r.raise_for_status()
            saved = (time.time(), r.json()["hourly"])
        except Exception as e:
            logger.warning("Forecast not available: %s", e)
            # do not insist: the old forecast, if any, is better than nothing
            saved = (time.time() - HOLD + 300, saved[1] if saved else None)
        _forecasts[key] = saved
    hours, rows = saved[1], []
    for s in coming if hours else []:
        start, end = datetime.fromisoformat(s["date"]), data.expected_end(s)
        inside = [i for i, h in enumerate(hours["time"]) if start - timedelta(minutes=59) <= datetime.fromisoformat(h) <= end]
        values = {k: [hours[k][i] for i in inside if hours[k][i] is not None] for k in hours if k != "time"}
        if values["temperature_2m"]:
            rows.append({"code": s["code"], "name": s["name"], "date": s["date"],
                         "temp": round(float(np.mean(values["temperature_2m"]))),
                         "rain": max(values["precipitation_probability"], default=None),
                         "mm": round(sum(values["precipitation"]), 1), "wind": round(max(values["wind_speed_10m"], default=0)),
                         "sky": max(values["weather_code"], default=0)})
    return {"rows": rows} if rows else None
