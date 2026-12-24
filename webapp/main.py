"""IURLA GP web server.

A session is analysed once, in the background, and saved in DATA_DIR. From then on every
request only reads the saved files.

    python -m uvicorn webapp.main:app --port 8080
    python -m webapp.main 2026 23          (prepares all the sessions of an event in advance)
"""
import gc
import gzip
import json
import logging
import os
import re
import sys
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from . import analysis, circuits, data, engineer, longruns, preview, season

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
logger = logging.getLogger("iurla_f1")

VERSION = 3    # increase it when the format of the saved data changes
HERE = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DATA_DIR", data.ROOT / "data")) / f"v{VERSION}"
IMAGES = data.ROOT / "iurla_f1" / "images"
RETRY_AFTER = 300

# one session at a time: loading one takes hundreds of MB
_worker = ThreadPoolExecutor(max_workers=1)
_lock = threading.Lock()
_jobs = {}                      # key -> "building" or (time, error message)
_memory = OrderedDict()         # key -> (summary, telemetry, lap index)
_answers = OrderedDict()        # (key, ...) -> comparisons and battery charts already calculated
_previews = {}                  # key -> (time, preview)


def key_of(year, round_number, code):
    return f"{year}_{round_number:02d}_{code}"


def build(year, round_number, code, fresh=False):
    key = key_of(year, round_number, code)
    try:
        found = data.find_session(year, round_number, code)
        if not found or found[1].get("upcoming"):
            raise data.DataUnavailable("This session does not exist or has not started yet.")
        event, info = found
        started = time.time()
        session = data.load(year, round_number, info["name"], fresh)
        summary, telemetry = analysis.build(session, event, info)
        summary["insights"] = engineer.race(summary) if summary["meta"]["race"] else engineer.timed(summary)
        if code.startswith("FP"):
            summary["runs"] = longruns.build(summary)
        folder = DATA_DIR / key
        folder.mkdir(parents=True, exist_ok=True)
        if telemetry is not None:
            with open(folder / "telemetry.tmp", "wb") as f:
                np.savez_compressed(f, **telemetry)
            os.replace(folder / "telemetry.tmp", folder / "telemetry.npz")
        # the summary is written last: when it exists, the session is complete
        write_summary(folder, summary)
        with _lock:
            _memory.pop(key, None)
            _answers.clear()
        data.forget_raw(session)
        logger.info("%s ready in %.0fs", key, time.time() - started)
        _jobs.pop(key, None)
    except data.DataUnavailable as e:
        _jobs[key] = (time.time(), str(e))
    except Exception:
        logger.exception("%s failed", key)
        _jobs[key] = (time.time(), "The analysis of this session failed.")
    finally:
        gc.collect()


def write_summary(folder, summary):
    body = json.dumps(summary, separators=(",", ":"), allow_nan=False).encode()
    (folder / "summary.tmp").write_bytes(gzip.compress(body, 6))
    os.replace(folder / "summary.tmp", folder / "summary.json.gz")


def add_runs(path):
    """Long runs for the practice sessions analysed before this feature existed."""
    summary = json.loads(gzip.decompress(path.read_bytes()))
    if "runs" not in summary:
        when = path.stat()
        summary["runs"] = longruns.build(summary)
        write_summary(path.parent, summary)
        os.utime(path, (when.st_atime, when.st_mtime))      # `watch` reads the time of the analysis


def saved(year, round_number, code):
    """Summary of a session already analysed, or None."""
    path = DATA_DIR / key_of(year, round_number, code) / "summary.json.gz"
    return json.loads(gzip.decompress(path.read_bytes())) if path.exists() else None


def request_build(year, round_number, code, fresh=False):
    """Queue a session. Return its state."""
    key = key_of(year, round_number, code)
    with _lock:
        job = _jobs.get(key)
        if isinstance(job, tuple) and time.time() - job[0] < RETRY_AFTER:
            return {"status": "error", "message": job[1]}
        if job != "building":
            _jobs[key] = "building"
            _worker.submit(build, year, round_number, code, fresh)
    return {"status": "building"}


def in_memory(key):
    """Summary and telemetry of a saved session; the last ones used stay in memory."""
    with _lock:
        if key in _memory:
            _memory.move_to_end(key)
            return _memory[key]
    folder = DATA_DIR / key
    if not (folder / "telemetry.npz").exists():
        return None
    summary = json.loads(gzip.decompress((folder / "summary.json.gz").read_bytes()))
    with np.load(folder / "telemetry.npz") as f:
        telemetry = {k: f[k] for k in f.files}
    entry = (summary, telemetry, {k: i for i, k in enumerate(telemetry["keys"].tolist())})
    with _lock:
        _memory[key] = entry
        while len(_memory) > 6:
            _memory.popitem(last=False)
    return entry


def remembered(question, calculate):
    """The answer to a question; the last ones stay in memory, already compressed."""
    with _lock:
        body = _answers.get(question)
        if body:
            _answers.move_to_end(question)
    if not body:
        body = gzip.compress(json.dumps(calculate(), separators=(",", ":"), allow_nan=False).encode(), 5)
        with _lock:
            _answers[question] = body
            while len(_answers) > 200:
                _answers.popitem(last=False)
    # a new response every time: the server changes its headers while sending it
    return Response(body, media_type="application/json",
                    headers={"Content-Encoding": "gzip", "Cache-Control": "no-cache"})


def latest_event():
    """Year and event of the last session that has started."""
    year = data.now().year
    for y in (year, year - 1):
        for event in data.calendar(y):
            if any(not s.get("upcoming") for s in event["sessions"]):
                return y, event
    raise LookupError("No event")


def watch():
    """From the expected end of a session, look every minute for its data and analyse them at once.

    The official results can change after the session: everything is analysed again 14 hours later."""
    asked = {}
    while True:
        try:
            at = data.now()
            for year in {at.year, (at - timedelta(days=4)).year}:
                for event in data.calendar(year):
                    for s in event["sessions"]:
                        late = (at - data.expected_end(s)).total_seconds() / 3600
                        if s.get("upcoming") or not 0 <= late < 96:
                            continue
                        key = key_of(year, event["round"], s["code"])
                        # every minute for three hours, then less and less often
                        pause = 55 if late < 3 else 600 if late < 24 else 3600
                        if time.time() - asked.get(key, 0) < pause:
                            continue
                        path = DATA_DIR / key / "summary.json.gz"
                        if path.exists():
                            done = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).replace(tzinfo=None)
                            if late > 14 and done < data.expected_end(s) + timedelta(hours=13):
                                asked[key] = time.time() + 7200
                                request_build(year, event["round"], s["code"], fresh=True)
                            continue
                        asked[key] = time.time()
                        if data.archive_ready(year, event["round"], s["name"]):
                            logger.info("%s: the data are available", key)
                            _jobs.pop(key, None) if isinstance(_jobs.get(key), tuple) else None
                            request_build(year, event["round"], s["code"])
        except Exception:
            logger.exception("Watch")
        time.sleep(20)


def prepare_latest():
    """Have the main sessions of the last event ready before anybody asks for them."""
    try:
        year, event = latest_event()
        for s in event["sessions"]:
            if s["code"] in ("R", "Q") and not s.get("upcoming") and not (DATA_DIR / key_of(year, event["round"], s["code"]) / "summary.json.gz").exists():
                request_build(year, event["round"], s["code"])
    except Exception:
        logger.exception("Latest event not prepared")


def keep_season():
    """Statistics of every season always ready, those of the current one never older than an hour or so."""
    while True:
        try:
            year = data.now().year
            for y in range(year, data.FIRST_YEAR - 1, -1):      # the past ones are downloaded only the first time
                season.get(y, DATA_DIR, year)
        except Exception as e:
            logger.warning("Season not ready: %s", e)
        time.sleep(1800)


@asynccontextmanager
async def lifespan(_):
    data.setup()
    if os.environ.get("PREPARE_LATEST", "1") == "1":
        threading.Thread(target=prepare_latest, daemon=True).start()
    if os.environ.get("WATCH", "1") == "1":
        threading.Thread(target=watch, daemon=True).start()
        threading.Thread(target=keep_season, daemon=True).start()
    yield


app = FastAPI(title="IURLA GP", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=5)


@app.get("/api/calendar")
def get_calendar(year: int | None = None):
    current = data.now().year
    try:
        coming = data.next_session()
        last = max(current, coming["year"]) if coming else current
        years = list(range(last, data.FIRST_YEAR - 1, -1))
        if year is not None and year not in years:
            raise HTTPException(404, "Year not available")
        if year is None:
            year = latest_event()[0]
        events = data.calendar(year)
    except HTTPException:
        raise
    except Exception:
        logger.exception("Calendar")
        raise HTTPException(503, "The calendar is not available right now.")
    return {"years": years, "year": year, "events": events, "next": coming}


@app.get("/api/session/{year}/{round_number}/{code}")
def get_session(year: int, round_number: int, code: str):
    if not re.fullmatch(r"FP[1-5]|S?Q|R|S", code) or not (1 <= round_number <= 30 or data.TEST < round_number < 100):
        raise HTTPException(404, "Unknown session")
    path = DATA_DIR / key_of(year, round_number, code) / "summary.json.gz"
    if path.exists():
        if code.startswith("FP"):
            add_runs(path)
        return Response(path.read_bytes(), media_type="application/json",
                        headers={"Content-Encoding": "gzip", "Cache-Control": "no-cache"})
    state = None
    try:
        found = data.find_session(year, round_number, code)
    except Exception:
        found = None
    if found and found[1].get("upcoming"):
        state = {"status": "upcoming"}
    elif found and data.now() - data.expected_end(found[1]) < timedelta(days=4) \
            and _jobs.get(key_of(year, round_number, code)) != "building":
        # right after a session the data are not published yet
        if data.now() < data.expected_end(found[1]) or not data.archive_ready(year, round_number, found[1]["name"]):
            state = {"status": "waiting", "end": data.expected_end(found[1]).isoformat()}
    state = state or request_build(year, round_number, code)
    return JSONResponse(state, status_code=503 if state["status"] == "error" else 202,
                        headers={"Cache-Control": "no-store"})


@app.get("/api/compare/{year}/{round_number}/{code}")
def get_compare(year: int, round_number: int, code: str, a: str, b: str, other: str | None = None):
    """Compare two laps, written as DRIVER:LAP (for example VER:12). `other` (YEAR:ROUND) takes the
    second lap from the same session of another year."""
    if not re.fullmatch(r"FP[1-5]|S?Q|R|S", code):
        raise HTTPException(404, "Unknown session")
    return remembered((year, round_number, code, a, b, other), lambda: compare_laps(year, round_number, code, a, b, other))


def compare_laps(year, round_number, code, a, b, other):
    entry = in_memory(key_of(year, round_number, code))
    if entry is None:
        raise HTTPException(404, "The telemetry of this session is not available.")
    entry_b = entry
    if other:
        if not re.fullmatch(r"\d{4}:\d{1,2}", other):
            raise HTTPException(404, "Unknown session")
        year_b, round_b = map(int, other.split(":"))
        entry_b = in_memory(key_of(year_b, round_b, code))
        if entry_b is None:
            raise HTTPException(404, "The telemetry of this session is not available.")
    laps = []
    for (summary, telemetry, index), lap in ((entry, a), (entry_b, b)):
        if lap not in index:
            raise HTTPException(404, "There is no telemetry for this lap.")
        laps.append((summary, telemetry, index[lap]))
    result = analysis.compare(*laps)
    code_a, code_b = a.split(":")[0], b.split(":")[0]
    if other:
        code_a, code_b = f"{code_a} {year}", f"{code_b} {year_b}"
    elif code_a == code_b:
        code_a, code_b = (f"{x.split(':')[0]} L{x.split(':')[1]}" for x in (a, b))
    result["insights"] = engineer.duel(code_a, code_b, result)
    return result


@app.get("/api/battery/{year}/{round_number}/{code}")
def get_battery(year: int, round_number: int, code: str):
    """Estimated charge of the battery along the best lap of every driver."""
    if not re.fullmatch(r"FP[1-5]|S?Q|R|S", code):
        raise HTTPException(404, "Unknown session")
    key = key_of(year, round_number, code)

    def calculate():
        entry = in_memory(key)
        result = entry and analysis.battery_levels(entry[0], entry[1])
        if not result:
            raise HTTPException(404, "The telemetry of this session is not available.")
        return result
    return remembered(("battery", key), calculate)


@app.get("/api/years/{year}/{round_number}/{code}")
def get_years(year: int, round_number: int, code: str):
    """The same session at the same circuit in the other years."""
    try:
        return data.same_circuit(year, round_number, code)
    except Exception:
        logger.exception("Other years")
        return []


@app.get("/api/preview/{year}/{round_number}/{code}")
def get_preview(year: int, round_number: int, code: str):
    """What to expect from a session that has not started yet."""
    key = (year, round_number, code)
    if key in _previews and time.time() - _previews[key][0] < 300:
        return _previews[key][1]
    try:
        found = data.find_session(year, round_number, code)
        if not found:
            raise HTTPException(404, "Unknown session")
        if round_number > data.TEST:
            event, info = found
            return {"test": True, "event": event["event"], "location": event["location"]}
        result = preview.build(year, *found, saved, request_build)
    except HTTPException:
        raise
    except Exception:
        logger.exception("Preview %s", key)
        raise HTTPException(503, "The preview is not available right now.")
    if not result["pending"]:
        _previews[key] = (time.time(), result)
    return result


@app.get("/api/circuit/{year}/{round_number}")
def get_circuit(year: int, round_number: int):
    """Characteristics of the circuit and, from the Monday of the race week, the weather forecast."""
    try:
        event = next((e for e in data.calendar(year) if e["round"] == round_number), None) \
            if data.FIRST_YEAR <= year <= data.now().year + 1 else None
        if not event:
            raise HTTPException(404, "Unknown session")
        session = None
        if circuits.place_of(event) not in circuits.TABLE["circuits"]:
            session = next((e[:2] for c in ("Q", "FP3", "FP2", "FP1") if (e := in_memory(key_of(year, round_number, c)))), None)
        return {"marks": circuits.ratings(event, session), "weather": circuits.weather(year, event)}
    except HTTPException:
        raise
    except Exception:
        logger.exception("Circuit %s %s", year, round_number)
        raise HTTPException(503, "The server did not answer. Please try again.")


@app.get("/api/season/{year}")
def get_season(year: int):
    if not data.FIRST_YEAR <= year <= data.now().year + 1:
        raise HTTPException(404, "Year not available")
    try:
        result = season.get(year, DATA_DIR, data.now().year)
    except Exception:
        logger.exception("Season %s", year)
        raise HTTPException(503, "The season statistics are not available right now.")
    if result is None:
        raise HTTPException(404, "The season has not started yet.")
    return result


@app.get("/img/{name}.webp")
def get_image(name: str):
    """Driver pictures: small copies of the original images, made once."""
    source = IMAGES / f"{name}.png"
    if not re.fullmatch(r"[a-z]{3}", name) or not source.exists():
        raise HTTPException(404)
    small = DATA_DIR / "img" / f"{name}.webp"
    if not small.exists() or small.stat().st_mtime < source.stat().st_mtime:
        from PIL import Image
        small.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(source) as im:
            im = im.convert("RGBA")
            im.thumbnail((320, 320))
            im.save(small, "WEBP", quality=85)
    return FileResponse(small, headers={"Cache-Control": "public, max-age=604800"})


@app.get("/")
def index():
    return FileResponse(HERE / "static" / "index.html", headers={"Cache-Control": "no-cache"})


class Static(StaticFiles):
    """The browser asks every time if a file has changed: an update of the site is seen at once."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


app.mount("/static", Static(directory=HERE / "static"), name="static")


if __name__ == "__main__":
    data.setup()
    wanted_year, wanted_round = int(sys.argv[1]), int(sys.argv[2])
    for found_event in data.calendar(wanted_year):
        if found_event["round"] == wanted_round:
            for wanted in found_event["sessions"]:
                if not wanted.get("upcoming") and not (DATA_DIR / key_of(wanted_year, wanted_round, wanted["code"]) / "summary.json.gz").exists():
                    build(wanted_year, wanted_round, wanted["code"])
    for failed, reason in _jobs.items():
        print(failed, reason[1])
