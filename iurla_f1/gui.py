import base64
import io
import logging
import os
import sys
import threading
from datetime import datetime, timezone

import fastf1
import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

import f1_analysis

logger = logging.getLogger("iurla_f1")

FIRST_YEAR = 2022
CACHE_DIR = os.environ.get("FASTF1_CACHE", "cache")

# Event names of the FastF1 schedule -> names used in the app and in f1_analysis
GP_LABELS = {
    "Emilia Romagna Grand Prix": "IMOLA",
    "British Grand Prix": "SILVERSTONE",
    "Italian Grand Prix": "MONZA",
    "São Paulo Grand Prix": "BRAZIL",
    "Mexico City Grand Prix": "MEXICO",
    "Australian Grand Prix": "AUSTRALIA",
    "Chinese Grand Prix": "CHINA",
    "Japanese Grand Prix": "JAPAN",
    "Saudi Arabian Grand Prix": "SAUDI ARABIA",
    "Canadian Grand Prix": "CANADA",
    "Austrian Grand Prix": "AUSTRIA",
    "Belgian Grand Prix": "BELGIUM",
    "Hungarian Grand Prix": "HUNGARY",
    "Dutch Grand Prix": "NETHERLANDS",
    "French Grand Prix": "FRANCE",
    "Spanish Grand Prix": "SPAIN",
}

SESSION_LABELS = {
    "Practice 1": "FP1",
    "Practice 2": "FP2",
    "Practice 3": "FP3",
    "Sprint Shootout": "SHOOTOUT",
}


class SessionDataUnavailable(Exception):
    """The session exists, but its timing data could not be downloaded."""


# --------------------------------------------------------------------------- setup

@st.cache_resource(show_spinner=False)
def setup_fastf1():
    os.makedirs(CACHE_DIR, exist_ok=True)
    fastf1.Cache.configure(cache_dir=CACHE_DIR)
    # Without credentials FastF1 would ask for them in the server's terminal and block the app
    sys.stdin = io.StringIO()
    return True


@st.cache_resource(show_spinner=False)
def plot_lock():
    # pyplot is not thread-safe and Streamlit runs every visitor in a separate thread
    return threading.Lock()


def read_secret(name):
    value = os.environ.get(name)
    if value:
        return value
    try:
        return st.secrets.get(name)
    except Exception:  # no secrets.toml file
        return None


@st.cache_resource(show_spinner=False, ttl=6 * 3600)
def sign_in():
    """Sign in to F1 TV once. Return None if it worked, otherwise the reason."""
    from fastf1.exceptions import F1AuthError
    from fastf1.internals.f1account import get_token, token_manager

    stored = token_manager.get_stored()
    if stored is not None and stored.is_valid():
        return None

    username, password = read_secret("F1_USERNAME"), read_secret("F1_PASSWORD")
    if not username or not password:
        return "F1 TV credentials are not configured"

    os.environ["F1_USERNAME"], os.environ["F1_PASSWORD"] = username, password
    try:
        get_token()
        return None
    except F1AuthError as e:
        # FastF1 would retry the sign-in for every file: avoid locking the account
        os.environ.pop("F1_USERNAME", None)
        os.environ.pop("F1_PASSWORD", None)
        logger.error("F1 TV sign-in failed: %s", e)
        return "F1 TV sign-in failed"


# --------------------------------------------------------------------------- data

def session_label(name):
    return SESSION_LABELS.get(name, name.upper())


def gp_label(event):
    if event["EventName"] == "Spanish Grand Prix" and event["Location"] == "Madrid":
        return "MADRID"
    return GP_LABELS.get(event["EventName"],
                         event["EventName"].replace(" Grand Prix", "").upper())


def has_started(date):
    now = datetime.now(timezone.utc).replace(tzinfo=None)
    return not pd.isna(date) and date < now


@st.cache_data(show_spinner=False, ttl=3600)
def load_events(year):
    """Events that have already started, latest first: {label: (round, [session names])}"""
    events = {}
    schedule = fastf1.get_event_schedule(year, include_testing=False)
    for _, event in schedule.iloc[::-1].iterrows():
        sessions = [event[f"Session{i}"] for i in range(5, 0, -1)
                    if has_started(event[f"Session{i}DateUtc"])]
        if sessions:
            events[gp_label(event)] = (int(event["RoundNumber"]), sessions)
    return events


# A session takes hundreds of MB: keep only a few of them, shared between all the visitors
@st.cache_resource(show_spinner=False, max_entries=3, ttl=6 * 3600)
def load_session(year, round_number, session_name):
    session = fastf1.get_session(year, round_number, session_name)
    session.load()
    try:
        empty = session.laps.empty
    except fastf1.exceptions.DataNotLoadedError:
        empty = True
    if empty:
        # an exception is not cached, so the next attempt downloads the data again
        raise SessionDataUnavailable(f"{year} {round_number} {session_name}")
    return session


# --------------------------------------------------------------------------- charts

def get_fig_bytes(fig):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", bbox_inches="tight")
    return buf.getvalue()


def show_fig_with_download(title, fig, filename):
    fig_bytes = get_fig_bytes(fig)
    plt.close(fig)
    b64 = base64.b64encode(fig_bytes).decode()

    _, col, _ = st.columns([1, 5.5, 1])
    with col:
        st.markdown(f"""
            <div style="display: flex; align-items: center; justify-content: space-between; margin-top: 36px; margin-bottom: 6px;">
                <h3 style="margin: 0; font-weight: 700; letter-spacing: 0.8px;">{title.upper()}</h3>
                <a href="data:image/png;base64,{b64}" download="{filename}.png"
                style="
                    background-color: black;
                    padding: 4px 12px;
                    border: 0.5px solid #666666;
                    border-radius: 8px;
                    text-decoration: none;
                    font-size: 15px;
                    font-weight: 600;
                    color: white;
                " title="DOWNLOAD CHART">
                    ⬇️ SAVE CHART
                </a>
            </div>
        """, unsafe_allow_html=True)
        st.image(fig_bytes)


def show_telemetry_comments(comments):
    with st.expander("🧠 AI TELEMETRY ANALYSIS", expanded=False):
        for comment in comments:
            st.markdown(f"{comment}")


def show_race_comments(comments):
    with st.expander("🧠 AI RACE ANALYSIS", expanded=False):
        for stint in comments:
            for i, comment in enumerate(stint):
                if comment != "":
                    st.markdown(f"- {comment}" if i == 0 else f"  {comment}")


def show_chart(title, filename, function, *args, show_comments=None, draws_itself=False):
    """Draw one chart. A chart that fails is reported and does not stop the others."""
    try:
        with plot_lock():
            result = function(*args)
            fig, comments = result if isinstance(result, tuple) else (result, None)
            if fig is not None:
                show_fig_with_download(title, fig, filename)
        if fig is not None:
            if comments and show_comments:
                show_comments(comments)
            return True
    except Exception:
        logger.exception("Chart failed: %s", title)
        plt.close("all")
    if not draws_itself:
        st.warning(f"⚠️ **{title}** is not available for this session.")
    return False


def on_load_session(session, year, gp, session_type, driver1, driver2, show_plots, laps):
    a = f1_analysis
    drivers = [driver1, driver2]
    pair = f"{driver1}-{driver2}"
    is_race = session_type in ("RACE", "SPRINT")
    is_practice = session_type.startswith("FP")

    def telemetry_comparison():
        show_chart("📈 TELEMETRY COMPARISON - FASTEST LAP", f"TELEMETRY_COMPARISON_{pair}_{session_type}",
                   a.plot_lap_comparison, session, driver1, driver2, drivers, gp, year, session_type,
                   show_comments=show_telemetry_comments)

    if is_race:
        # this one is an interactive chart that the function draws by itself
        show_chart(f"📉 RACE PACE {pair} OVERVIEW", f"RACE_PACE_{pair}_{session_type}",
                   a.plot_stint_comparison2, session, drivers, gp, year, draws_itself=True)
        show_chart(f"📉 RACE PACE {pair} GRAPH", f"RACE_PACE_{pair}_{session_type}",
                   a.plot_stint_comparison, session, drivers, gp, year, show_comments=show_race_comments)
        if "FASTEST LAP" in laps:
            telemetry_comparison()
        elif all(laps):
            lap1, lap2 = laps
            show_chart(f"📈 TELEMETRY COMPARISON - LAPS {lap1}-{lap2}",
                       f"TELEMETRY_COMPARISON_{pair}_L{lap1}-L{lap2}_{session_type}",
                       a.plot_lap_comparison_race, session, driver1, driver2, drivers, gp, year,
                       session_type, [lap1, lap2])
    else:
        telemetry_comparison()
        show_chart("🏁 MINI-SECTOR DOMINANCE MAP", f"TRACK_DOMINANCE_{pair}_{session_type}",
                   a.plot_track_dominance, session, driver1, driver2, gp, year, session_type)

    if show_plots:
        if is_race:
            show_chart("🔍 LAP TIME DISTRIBUTION - TOP 10", f"LAP_TIME_DISTRIBUTION_{session_type}",
                       a.plot_lap_time_distribution, session, gp, year)
            show_chart("📊 MEAN RACE PACE - TOP 10", f"MEAN_RACE_PACE_{session_type}",
                       a.plot_race_pace_top10, session, gp, year)
            show_chart("💨 TOP SPEED CHART", f"TOP_SPEED_{session_type}",
                       a.plot_top_speeds, session, gp, year)
        else:
            show_chart("🌀 G-FORCE INSIGHTS", f"G-FORCE_{pair}_{session_type}",
                       a.plot_g_force, session, drivers, gp, year)
            if is_practice:
                show_chart(f"📉 RACE PACE {pair} OVERVIEW", f"RACE_PACE_{pair}_{session_type}",
                           a.plot_fp_race_pace, session, drivers, gp, year, session_type)
            show_chart("📊 BEST LAP DELTA", f"BEST_LAP_DELTA_{session_type}",
                       a.plot_best_laps, session, gp, year)
            show_chart("🔍 IDEAL LAP TIME - THEORETICAL BEST", f"IDEAL_LAP_TIME_{session_type}",
                       a.plot_ideal_lap, session, gp, year)
            show_chart("⏱️ BEST SECTORS - DRIVER BY DRIVER", f"BEST_SECTORS_{session_type}",
                       a.plot_best_sectors, session, gp, year)
            show_chart("💨 TOP SPEED CHART", f"TOP_SPEED_{session_type}",
                       a.plot_top_speeds, session, gp, year)
            show_chart("⚙️ AERO + POWER UNIT EFFICIENCY", f"EFFICIENCY_{session_type}",
                       a.plot_efficiency, session, gp, year)
        show_chart("☀️ TREND TEMPERATURE", f"TREND_TEMPERATURE_{session_type}",
                   a.plot_weather_lines, session, gp, year, session_type)

    st.success("✅ ANALYSIS COMPLETED — READY TO RACE! 🏎️🔥")


# --------------------------------------------------------------------------- page

def show_sidebar():
    with st.sidebar:
        st.header("🧭 QUICK GUIDE")
        st.markdown(
            """
            - Pick the **YEAR**, **GP**, **SESSION** and your **DRIVERS**
            - Toggle **SHOW EXTRA GRAPHS** to deeper insights beyond telemetry.
            - Hit **🏎️ START ANALYSIS** to unlock all the visual analytics.
            """,
        )
        st.markdown("---")
        st.markdown("📬 Reach me out: **iurlandino.marco@gmail.com**", unsafe_allow_html=True)
        st.markdown(
            """
            <div style="display: flex; gap: 20px; align-items: center;">
                <a href="https://www.linkedin.com/in/marco-iurlandino-973964264/" target="_blank">
                    <img src="https://cdn-icons-png.flaticon.com/512/174/174857.png" alt="LinkedIn" width="35">
                </a>
                <a href="https://www.buymeacoffee.com/quantumf1" target="_blank">
                    <img src="https://cdn.buymeacoffee.com/buttons/bmc-new-btn-logo.svg" alt="Buy Me a Coffee" width="28">
                </a>
                <a href="https://www.instagram.com/marco_iurla/" target="_blank">
                    <img src="https://cdn-icons-png.flaticon.com/512/174/174855.png" alt="Instagram" width="35">
                </a>
            </div>
            """,
            unsafe_allow_html=True,
        )


def show_header():
    st.markdown(
        """
        <style>
            .title { font-size: 42px; font-weight: 800; color: #FF4B4B; margin-bottom: 5px; }
            .subtitle { font-size: 20px; font-style: italic; margin-bottom: 18px; }
            .stSelectbox label p { font-size: 17px; font-weight: 600; }
            .stSelectbox>div>div { font-size: 16px; font-weight: 600; border-radius: 10px; padding: 1px; }
            hr { margin-top: 10px; margin-bottom: 10px; }
            .stButton>button { background-color: #FF4B4B; color: #fff; font-size: 16px; font-weight: bold;
                               padding: 10px; border-radius: 8px; }
            .stButton>button:hover { background-color: #FF2A2A; color: #fff; }
        </style>
        <div class="title">🏁 IURLA F1® — Race Data Explorer</div>
        <div class="subtitle">Think like a Performance Engineer, guided by a unique AI AGENT — decode F1 telemetry, uncover insights, and capture every driving finesse with exportable HD graphs!</div>
        <hr>
        """,
        unsafe_allow_html=True,
    )


def run_streamlit_app():
    st.set_page_config(page_title="IURLA F1", layout="wide", page_icon="🏁")
    setup_fastf1()
    show_sidebar()
    show_header()

    col1, col2, col3, col4, col5, col6 = st.columns([0.5, 0.5, 0.5, 0.4, 0.4, 0.6])

    current_year = datetime.now(timezone.utc).year
    year = col1.selectbox("📆 SELECT YEAR", list(range(current_year, FIRST_YEAR - 1, -1)))

    try:
        events = load_events(year)
    except Exception:
        logger.exception("Schedule %s not available", year)
        st.error(f"⚠️ The {year} calendar is not available right now. Please try again later.")
        return
    if not events:
        st.info(f"🚧 The {year} season has not started yet. Please select another year.")
        return

    gp = col2.selectbox("🌍 SELECT GP", [""] + list(events))
    if not gp:
        return
    round_number, session_names = events[gp]
    names = {session_label(name): name for name in session_names}
    session_type = col3.selectbox("🕒 SELECT SESSION", [""] + list(names))
    if not session_type:
        return

    sign_in_error = sign_in()
    try:
        with col3, st.spinner("⏳Loading session data..."):
            session = load_session(year, round_number, names[session_type])
    except Exception as e:
        logger.error("Session not loaded: %s: %s", type(e).__name__, e)
        reason = (f" ({sign_in_error}: Formula 1 now requires an F1 TV subscription to download timing data.)"
                  if sign_in_error else " It may not have been published yet: please try again later.")
        st.error(f"⚠️ The data of {gp} {year} - {session_type} is not available.{reason}")
        return

    with_laps = set(session.laps["Driver"].dropna().unique())
    drivers = sorted(with_laps)
    driver1 = col4.selectbox("👤 DRIVER 1", [""] + drivers)
    driver2 = col5.selectbox("👤 DRIVER 2", [""] + drivers)

    laps = []
    if session_type in ("RACE", "SPRINT"):
        options = ["", "FASTEST LAP"] + list(range(1, int(session.laps["LapNumber"].max()) + 1))
        laps = [col4.selectbox("LAP 1", options), col5.selectbox("LAP 2", options)]

    show_plots = col6.checkbox("📊 SHOW EXTRA GRAPHS", value=True)

    if st.button("🏎️ START ANALYSIS", width="stretch"):
        if not driver1 or not driver2:
            st.error("**⚠️ PLEASE SELECT BOTH DRIVERS.**")
        elif driver1 == driver2:
            st.error("**⚠️ PLEASE SELECT TWO DIFFERENT DRIVERS.**")
        else:
            with st.spinner("⏳Generating graphs..."):
                on_load_session(session, year, gp, session_type, driver1, driver2, show_plots, laps)


if __name__ == "__main__":
    run_streamlit_app()
