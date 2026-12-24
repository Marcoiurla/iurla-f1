"""Access to FastF1: sign-in, calendar and session loading."""
import io
import logging
import os
import shutil
import sys
import threading
import time
import tomllib
from datetime import datetime, timedelta, timezone
from pathlib import Path

import fastf1
import pandas as pd

logger = logging.getLogger("iurla_f1")

ROOT = Path(__file__).resolve().parent.parent
FASTF1_CACHE = Path(os.environ.get("FASTF1_CACHE", ROOT / "cache"))
FIRST_YEAR = 2022
TEST = 90                  # the pre-season tests are the "rounds" 91, 92...

GP_LABELS = {
    "Emilia Romagna Grand Prix": "Imola", "British Grand Prix": "Silverstone",
    "Italian Grand Prix": "Monza", "São Paulo Grand Prix": "Brazil",
    "Mexico City Grand Prix": "Mexico", "Australian Grand Prix": "Australia",
    "Chinese Grand Prix": "China", "Japanese Grand Prix": "Japan",
    "Saudi Arabian Grand Prix": "Saudi Arabia", "Canadian Grand Prix": "Canada",
    "Austrian Grand Prix": "Austria", "Belgian Grand Prix": "Belgium",
    "Hungarian Grand Prix": "Hungary", "Dutch Grand Prix": "Netherlands",
    "French Grand Prix": "France", "Spanish Grand Prix": "Spain",
}
# FastF1 session name -> short code used in the URLs
SESSION_CODES = {
    "Practice 1": "FP1", "Practice 2": "FP2", "Practice 3": "FP3", "Qualifying": "Q",
    "Race": "R", "Sprint": "S", "Sprint Qualifying": "SQ", "Sprint Shootout": "SQ",
}


class DataUnavailable(Exception):
    """The timing data could not be downloaded. The message is shown to the user."""


def setup():
    FASTF1_CACHE.mkdir(parents=True, exist_ok=True)
    fastf1.Cache.configure(cache_dir=str(FASTF1_CACHE))
    fastf1.set_log_level("WARNING")
    # when Jolpica refuses a request the saved answer is used: no need for a long error in the log
    logging.getLogger("requests_cache").setLevel(logging.CRITICAL)
    # Without credentials FastF1 would ask for them in the server's terminal and block
    sys.stdin = io.StringIO()


# ------------------------------------------------------------------ sign-in

_sign_in_lock = threading.Lock()
_sign_in_failed_at = 0.0


def _credentials():
    user, password = os.environ.get("F1_USERNAME"), os.environ.get("F1_PASSWORD")
    if user and password:
        return user, password
    secrets = ROOT / ".streamlit" / "secrets.toml"
    if secrets.exists():
        values = tomllib.loads(secrets.read_text(encoding="utf-8"))
        return values.get("F1_USERNAME"), values.get("F1_PASSWORD")
    return None, None


def sign_in():
    """Sign in to the F1 account if there is no valid token. Return an error or None."""
    global _sign_in_failed_at
    from fastf1.exceptions import F1AuthError
    from fastf1.internals.f1account import login, token_manager

    with _sign_in_lock:
        token = token_manager.get_stored()
        if token is not None and token.is_valid():
            return None
        user, password = _credentials()
        if not user or not password:
            return "F1 account credentials are not configured."
        # do not insist after a failure, or the account could be locked
        if time.time() - _sign_in_failed_at < 1800:
            return "The F1 account sign-in failed."
        try:
            token_manager.get(auth_func=lambda: login.login(user, password))
            return None
        except F1AuthError as e:
            _sign_in_failed_at = time.time()
            logger.error("F1 sign-in failed: %s", e)
            return "The F1 account sign-in failed."


# ------------------------------------------------------------------ calendar

_schedule = {}                 # year -> (time, events)
_no_schedule = {}              # year -> (time, error)
_schedule_lock = threading.Lock()
# expected length in minutes: after this time the server starts looking for the data
MINUTES = {"R": 120, "S": 60, "Q": 60, "SQ": 45}
TEST_MINUTES = 570
# the same circuit changed name in the schedules
SAME_PLACE = {"Miami Gardens": "Miami", "Monte Carlo": "Monaco", "Yas Marina": "Yas Island", "Bahrain": "Sakhir"}


def now():
    """UTC time. The variable NOW simulates another moment, to test the site between two races."""
    fake = os.environ.get("NOW")
    return datetime.fromisoformat(fake) if fake else datetime.now(timezone.utc).replace(tzinfo=None)


def schedule(year):
    """Events of a year. One download at a time: meanwhile the others get the previous answer, if any."""
    saved = _schedule.get(year)
    if saved and time.time() - saved[0] < 1800:
        return saved[1]
    if not _schedule_lock.acquire(blocking=saved is None):
        return saved[1]
    try:
        again, failed = _schedule.get(year), _no_schedule.get(year)
        if again and time.time() - again[0] < 1800:
            return again[1]
        if failed and time.time() - failed[0] < 600:
            if saved:
                return saved[1]
            raise failed[1]
        try:
            return _download_schedule(year)
        except Exception as e:
            _no_schedule[year] = (time.time(), e)
            if saved:
                return saved[1]
            raise
    finally:
        _schedule_lock.release()


def _download_schedule(year):
    events, table = [], fastf1.get_event_schedule(year)
    tests = table[table["EventFormat"] == "testing"]
    # a test without data still counts in the numbers of FastF1
    tests = [(i + 1, e) for i, (_, e) in enumerate(tests.iterrows()) if e["F1ApiSupport"]]
    for number, e in tests:
        days = [(f"FP{i}", f"Day {i}", e[f"Session{i}DateUtc"].to_pydatetime())
                for i in range(1, 6) if not pd.isna(e[f"Session{i}DateUtc"])]      # four from 2027
        if days:
            name = f"Test {number}" if len(tests) > 1 else "Test"
            events.append(({"round": TEST + number, "gp": name, "event": f"Pre-Season {name}",
                            "location": SAME_PLACE.get(e["Location"], e["Location"]), "country": e["Country"]}, days))
    for _, e in table[table["EventFormat"] != "testing"].iterrows():
        sessions = [(SESSION_CODES[e[f"Session{i}"]], e[f"Session{i}"], e[f"Session{i}DateUtc"].to_pydatetime())
                    for i in range(1, 6)
                    if e[f"Session{i}"] in SESSION_CODES and not pd.isna(e[f"Session{i}DateUtc"])]
        if sessions:
            madrid = e["EventName"] == "Spanish Grand Prix" and e["Location"] == "Madrid"
            label = "Madrid" if madrid else GP_LABELS.get(
                e["EventName"], e["EventName"].replace(" Grand Prix", ""))
            events.append(({"round": int(e["RoundNumber"]), "gp": label, "event": e["EventName"],
                            "location": e["Location"], "country": e["Country"]}, sessions))
    _schedule[year] = (time.time(), events)
    return events


def calendar(year):
    """Events and sessions, latest first. The ones that have not started are marked "upcoming"."""
    at = now()
    return [{**event, "sessions": [{"code": c, "name": n, "date": d.isoformat(), **({"upcoming": True} if d > at else {})}
                                   for c, n, d in sessions[::-1]]}
            for event, sessions in schedule(year)[::-1]]


def next_session():
    """The first session that has not started yet, or None."""
    for year in (now().year, now().year + 1):
        try:
            events = calendar(year)
        except Exception as e:
            logger.warning("Schedule %s not available: %s", year, e)
            continue
        for event in events[::-1]:
            for s in event["sessions"][::-1]:
                if s.get("upcoming"):
                    return {"year": year, "round": event["round"], "gp": event["gp"], **s}
    return None


def find_session(year, round_number, code):
    if not FIRST_YEAR <= year <= now().year + 1:
        return None
    for event in calendar(year):
        if event["round"] == round_number:
            for s in event["sessions"]:
                if s["code"] == code:
                    return event, s
    return None


def same_circuit(year, round_number, code):
    """The same session at the same circuit in the other years."""
    found = find_session(year, round_number, code)
    if not found:
        return []
    place = SAME_PLACE.get(found[0]["location"], found[0]["location"])
    out = []
    for y in range(now().year, FIRST_YEAR - 1, -1):
        for event in calendar(y) if y != year else []:
            if (event["round"] > TEST) == (round_number > TEST) and SAME_PLACE.get(event["location"], event["location"]) == place:
                out += [{"year": y, "round": event["round"], "gp": event["gp"]}
                        for s in event["sessions"] if s["code"] == code and not s.get("upcoming")]
    return out


def expected_end(info):
    minutes = TEST_MINUTES if info["name"].startswith("Day") else MINUTES.get(info["code"], 60)
    return datetime.fromisoformat(info["date"]) + timedelta(minutes=minutes)


def open_session(year, round_number, name):
    """The FastF1 session: a test is asked by number of the test and of the day ("Day 2")."""
    if round_number > TEST:
        return fastf1.get_testing_session(year, round_number - TEST, int(name[-1]))
    return fastf1.get_session(year, round_number, name)


_archive = {}


def archive_ready(year, round_number, name):
    """Has F1 published the complete data of a session? A tiny request, repeated at most once a minute."""
    from fastf1 import _api
    key = (year, round_number, name)
    saved = _archive.get(key)
    if saved and (saved[1] or time.time() - saved[0] < 45):
        return saved[1]
    ready = False
    try:
        sign_in()
        path = open_session(year, round_number, name).api_path
        with fastf1.Cache.disabled():
            r = fastf1.Cache.requests_get(_api.base_url + path + _api.pages["archive_status"], headers=_api.headers)
        ready = r.status_code == 200 and b"Complete" in r.content
    except Exception as e:
        logger.info("Archive of %s not reachable yet: %s", key, e)
    _archive[key] = (time.time(), ready)
    return ready


def load(year, round_number, name, fresh=False):
    """Download a session. `fresh`: ignore the files saved by FastF1."""
    error = sign_in()
    session = open_session(year, round_number, name)
    if fresh:
        with fastf1.Cache.disabled():
            session.load()
    else:
        session.load()
    try:
        empty = session.laps.empty
    except fastf1.exceptions.DataNotLoadedError:
        empty = True
    if empty:
        raise DataUnavailable(error or "The timing data of this session is not available yet.")
    return session


def forget_raw(session):
    """Delete the raw data of an analysed session, more than 100 MB for a race.

    Only where KEEP_RAW is 0: on a server with a small disk."""
    if os.environ.get("KEEP_RAW", "1") != "0":
        return
    try:
        # the path of FastF1 is "/static/<year>/<event>/<session>/"
        folder = (FASTF1_CACHE / session.api_path[8:]).resolve()
        if len(folder.relative_to(FASTF1_CACHE.resolve()).parts) == 3:
            shutil.rmtree(folder, ignore_errors=True)
        saved = fastf1.Cache._requests_session_cached.cache
        keys = [r.cache_key for r in saved.filter(valid=True, expired=True) if "livetiming.formula1.com" in r.url]
        if keys:
            saved.delete(*keys)
    except Exception:
        logger.exception("Raw data not deleted")
