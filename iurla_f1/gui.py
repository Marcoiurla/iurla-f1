import streamlit as st
import f1_analysis
import fastf1
import io
import base64
from datetime import datetime, timezone

from fastf1 import get_session
from fastf1._api import driver_info
if 'driver_cache' not in st.session_state:
    st.session_state.driver_cache = {}

fastf1.Cache.enable_cache("cache")
#@st.cache_data(show_spinner=False)
def get_driver_abbreviations_fast(year, grand_prix, session_type):
    # Accesso abbreviato al cache
    cache = st.session_state.driver_cache

    # Check se già in cache
    if year in cache and grand_prix in cache[year] and session_type in cache[year][grand_prix]:
        return cache[year][grand_prix][session_type]

    #try:
        session = get_session(year, grand_prix, session_type)
        session._load_session_info()  # carica solo info base come api_path

        drv_info = driver_info(session.api_path)

        # Estrai solo i piloti che hanno una Tla (abbreviazione)
        drivers = [
            v['Tla'] for v in drv_info.values()
            if isinstance(v, dict) and 'Tla' in v
        ]
        if drivers:
            # Inserisci nel cache
            if year not in cache:
                cache[year] = {}
            if grand_prix not in cache[year]:
                cache[year][grand_prix] = {}

            cache[year][grand_prix][session_type] = sorted(set(drivers))

            return cache[year][grand_prix][session_type]


    #except Exception as e:
     #   st.error(f"⚠️ {e}")
      #  return []

import threading

#@st.cache_resource(show_spinner=False)
def load_session_async(year, grand_prix, session_type):
    key = f"{year}_{grand_prix}_{session_type}"
    if key not in st.session_state:
        try:
            session = fastf1.get_session(year, grand_prix, session_type)
            session.load()
            st.session_state[key] = session
        except Exception as e:
            st.session_state[key] = None
            st.error(f"⚠️ Error loading session: {e}")

# Funzione per caricare e memorizzare la sessione se non già caricata
def get_cached_session(year, grand_prix, session_type):
        key = f"{year}_{grand_prix}_{session_type}"
        if key not in st.session_state:
            try:
                session = fastf1.get_session(year, grand_prix, session_type)
                session.load()
                st.session_state[key] = session
            except Exception as e:
                st.error(f"⚠️ Error loading session: {e}")
                return 
        return st.session_state[key]

#@st.cache_data
def on_load_session(year, grand_prix, session_type, driver1, driver2, drivers, show_plots, laps):

    if not driver1 or not driver2:
        st.error("⚠️ Please enter both driver names.")
        return
    
    # Show loading spinner while loading the session and generating plots
    key = f"{year}_{grand_prix}_{session_type}"
    with st.spinner("⏳Generating graphs..."):
        
        if key in st.session_state:
            session = st.session_state[key]
        else:
            st.warning("Session is still loading. Please wait a few seconds and try again.")

        if session:
            if 'Qualifying'.upper() in session_type or 'Shootout'.upper() in session_type:
                try:
                    fig, comments_all = f1_analysis.plot_lap_comparison(session, driver1, driver2, drivers, grand_prix, int(year), session_type)
                    if fig is not None:
                        show_fig_with_download('📈 TELEMETRY COMPARISON - FASTEST LAP', fig, f'TELEMETRY_COMPARISON_{driver1}-{driver2}_{session_type}')
                        with st.expander("🧠 AI TELEMETRY ANALYSIS", expanded=False):
                            for comment in comments_all:
                                st.markdown(f"{comment}")
                except: pass

                try:
                    fig = f1_analysis.plot_track_dominance(session, driver1, driver2, grand_prix, int(year), session_type)
                    if fig is not None:
                        show_fig_with_download('🏁 MINI-SECTOR DOMINANCE MAP', fig, f'TRACK_DOMINANCE_{driver1}-{driver2}_{session_type}')
                except: pass

                if show_plots:
                    try:
                        fig = f1_analysis.plot_g_force(session, drivers, grand_prix, int(year))
                        if fig is not None:
                            show_fig_with_download('🌀 G-FORCE INSIGHTS', fig, f'G-FORCE_{driver1}-{driver2}_{session_type}')
                    except: pass
                    try:
                        fig = f1_analysis.plot_best_laps(session, grand_prix, int(year))
                        if fig is not None:
                            show_fig_with_download('📊 BEST LAP DELTA', fig, f'BEST_LAP_DELTA_{session_type}')
                    except: pass
                    try:
                        fig = f1_analysis.plot_ideal_lap(session, grand_prix, int(year))
                        if fig is not None:
                            show_fig_with_download('🔍 IDEAL LAP TIME - THEORETICAL BEST', fig, f'IDEAL_LAP_TIME_{session_type}')
                    except: pass
                    try:
                        fig = f1_analysis.plot_best_sectors(session, grand_prix, int(year))
                        if fig is not None:
                            show_fig_with_download('⏱️ BEST SECTORS - DRIVER BY DRIVER', fig, f'BEST_SECTORS_{session_type}')
                    except: pass
                    try:
                        fig = f1_analysis.plot_top_speeds(session, grand_prix, int(year))
                        if fig is not None:
                            show_fig_with_download('💨 TOP SPEED CHART', fig, f'TOP_SPEED_{session_type}')
                    except: pass
                    try:
                        fig = f1_analysis.plot_efficiency(session, grand_prix, int(year))
                        if fig is not None:
                            show_fig_with_download('⚙️ AERO + POWER UNIT EFFICIENCY', fig, f'EFFICIENCY_{session_type}')
                    except: pass
                    try:
                        fig = f1_analysis.plot_weather_lines(session, grand_prix, int(year), session_type)
                        if fig is not None:
                            show_fig_with_download('☀️ TREND TEMPERATURE', fig, f'TREND_TEMPERATURE_{session_type}')
                    except: pass
            elif "Race".upper() in session_type:
                try:
                    fig = f1_analysis.plot_stint_comparison2(session, [driver1, driver2], grand_prix, int(year))
                    if fig is not None:
                        show_fig_with_download(f'📉 RACE PACE {driver1}-{driver2} OVERVIEW', fig, f'RACE_PACE_{driver1}-{driver2}_{session_type}')
                except: pass
                try:
                    fig, comments_stint = f1_analysis.plot_stint_comparison(session, [driver1, driver2], grand_prix, int(year))
                    if fig is not None:
                        show_fig_with_download(f'📉 RACE PACE {driver1}-{driver2} GRAPH', fig, f'RACE_PACE_{driver1}-{driver2}_{session_type}')
                        with st.expander("🧠 AI RACE ANALYSIS", expanded=False):
                                for stint in comments_stint:
                                    for comment in stint:
                                        if comment != "":
                                            if comment == stint[0]:
                                                st.markdown(f"- {comment}")
                                            else:
                                                st.markdown(f"  {comment}")
                except: pass
                try:
                    if laps[0] == 'FASTEST LAP' or laps[1] == 'FASTEST LAP':
                        fig, comments_all = f1_analysis.plot_lap_comparison(session, driver1, driver2, drivers, grand_prix, int(year), session_type)
                        if fig is not None:
                            show_fig_with_download('📈 TELEMETRY COMPARISON - FASTEST LAP', fig, f'TELEMETRY_COMPARISON_{driver1}-{driver2}_{session_type}')
                            with st.expander("🧠 AI TELEMETRY ANALYSIS", expanded=False):
                                for comment in comments_all:
                                    st.markdown(f"{comment}")
                    elif laps [0] == "" or laps[1] == "":
                        pass
                    else:
                        lap1 = int(laps[0])
                        lap2 = int(laps[1])
                        laps = [lap1,lap2]
                        fig = f1_analysis.plot_lap_comparison_race(session, driver1, driver2, drivers, grand_prix, int(year), session_type, laps)
                        if fig is not None:
                            show_fig_with_download(f'📈 TELEMETRY COMPARISON - LAPS {lap1}-{lap2}', fig, f'TELEMETRY_COMPARISON_{driver1}-{driver2}_L{lap1}-L{lap2}_{session_type}')
                except: pass
                if show_plots:
                    try:
                        fig = f1_analysis.plot_lap_time_distribution(session, grand_prix, int(year))
                        if fig is not None:
                            show_fig_with_download('🔍 LAP TIME DISTRIBUTION - TOP 10', fig, f'LAP_TIME_DISTRIBUTION_{session_type}')
                    except: pass
                    try:
                        fig = f1_analysis.plot_race_pace_top10(session, grand_prix, int(year))
                        if fig is not None:
                            show_fig_with_download('📊 MEAN RACE PACE - TOP 10', fig, f'MEAN_RACE_PACE_{session_type}')
                    except: pass
                    try:
                        fig = f1_analysis.plot_top_speeds(session, grand_prix, int(year))
                        if fig is not None:
                            show_fig_with_download('💨 TOP SPEED CHART', fig, f'TOP_SPEED_{session_type}')
                    except: pass
                    try:
                        fig = f1_analysis.plot_weather_lines(session, grand_prix, int(year), session_type)
                        if fig is not None:
                            show_fig_with_download('☀️ TREND TEMPERATURE', fig, f'TREND_TEMPERATURE_{session_type}')
                    except: pass
            elif session_type == "Sprint".upper():
                try:
                    fig = f1_analysis.plot_stint_comparison2(session, [driver1, driver2], grand_prix, int(year))
                    if fig is not None:
                        show_fig_with_download(f'📉 RACE PACE {driver1}-{driver2} OVERVIEW', fig, f'RACE_PACE_{driver1}-{driver2}_{session_type}')
                except: pass
                try:
                    if laps[0] == 'FASTEST LAP' or laps[1] == 'FASTEST LAP':
                        fig, comments_all = f1_analysis.plot_lap_comparison(session, driver1, driver2, drivers, grand_prix, int(year), session_type)
                        if fig is not None:
                            show_fig_with_download('📈 TELEMETRY COMPARISON - FASTEST LAP', fig, f'TELEMETRY_COMPARISON_{driver1}-{driver2}_{session_type}')
                            with st.expander("🧠 AI TELEMETRY ANALYSIS", expanded=False):
                                for comment in comments_all:
                                    st.markdown(f"{comment}")
                    elif laps [0] == "" or laps[1] == "":
                        pass
                    else:
                        lap1 = int(laps[0])
                        lap2 = int(laps[1])
                        laps = [lap1,lap2]
                        fig = f1_analysis.plot_lap_comparison_race(session, driver1, driver2, drivers, grand_prix, int(year), session_type, laps)
                        if fig is not None:
                            show_fig_with_download(f'📈 TELEMETRY COMPARISON - LAPS {lap1}-{lap2}', fig, f'TELEMETRY_COMPARISON_{driver1}-{driver2}_L{lap1}-L{lap2}_{session_type}')
                except: pass
                try:
                    fig = f1_analysis.plot_stint_comparison(session, [driver1, driver2], grand_prix, int(year))
                    if fig is not None:
                        show_fig_with_download(f'📉 RACE PACE {driver1}-{driver2} GRAPH', fig, f'RACE_PACE_{driver1}-{driver2}_{session_type}')
                except: pass
                if show_plots:
                    try:
                        fig = f1_analysis.plot_lap_time_distribution(session, grand_prix, int(year))
                        if fig is not None:
                            show_fig_with_download('🔍 LAP TIME DISTRIBUTION - TOP 10', fig, f'LAP_TIME_DISTRIBUTION_{session_type}')
                    except: pass
                    try:
                        fig = f1_analysis.plot_race_pace_top10(session, grand_prix, int(year))
                        if fig is not None:
                            show_fig_with_download('📊 MEAN RACE PACE - TOP 10', fig, f'MEAN_RACE_PACE_{session_type}')
                    except: pass
                    try:
                        fig = f1_analysis.plot_top_speeds(session, grand_prix, int(year))
                        if fig is not None:
                            show_fig_with_download('💨 TOP SPEED CHART', fig, f'TOP_SPEED_{session_type}')
                    except: pass
                    try:
                        fig = f1_analysis.plot_weather_lines(session, grand_prix, int(year), session_type)
                        if fig is not None:
                            show_fig_with_download('☀️ TREND TEMPERATURE', fig, f'TREND_TEMPERATURE_{session_type}')
                    except: pass
            elif session_type in ["FP1", "FP2", "FP3"]:
                try:
                    fig, comments_all = f1_analysis.plot_lap_comparison(session, driver1, driver2, drivers, grand_prix, int(year), session_type)
                    if fig is not None:
                        show_fig_with_download('📈 TELEMETRY COMPARISON - FASTEST LAP', fig, f'TELEMETRY_COMPARISON_{driver1}-{driver2}_{session_type}')
                        with st.expander("🧠 AI TELEMETRY ANALYSIS", expanded=False):
                            for comment in comments_all:
                                st.markdown(f"{comment}")
                except: pass
                try:
                    fig = f1_analysis.plot_track_dominance(session, driver1, driver2, grand_prix, int(year), session_type)
                    if fig is not None:
                        show_fig_with_download('🏁 MINI-SECTOR DOMINANCE MAP', fig, f'TRACK_DOMINANCE_{driver1}-{driver2}_{session_type}')
                except: pass
                if show_plots:
                    try:
                        fig = f1_analysis.plot_g_force(session, drivers, grand_prix, int(year))
                        if fig is not None:
                            show_fig_with_download('🌀 G-FORCE INSIGHTS', fig, f'G-FORCE_{driver1}-{driver2}_{session_type}')
                    except: pass
                    try:
                        fig = f1_analysis.plot_fp_race_pace(session, [driver1, driver2], grand_prix, int(year), session_type)
                        if fig is not None:
                            show_fig_with_download(f'📉 RACE PACE {driver1}-{driver2} OVERVIEW', fig, f'RACE_PACE_{driver1}-{driver2}_{session_type}')
                    except: pass
                    try:
                        fig = f1_analysis.plot_best_laps(session, grand_prix, int(year))
                        if fig is not None:
                            show_fig_with_download('📊 BEST LAP DELTA', fig, f'BEST_LAP_DELTA_{session_type}')  
                    except: pass
                    try:
                        fig = f1_analysis.plot_ideal_lap(session, grand_prix, int(year))
                        if fig is not None:
                            show_fig_with_download('🔍 IDEAL LAP TIME - THEORETICAL BEST', fig, f'IDEAL_LAP_TIME_{session_type}')
                    except: pass
                    try:
                        fig = f1_analysis.plot_best_sectors(session, grand_prix, int(year))
                        if fig is not None:
                            show_fig_with_download('⏱️ BEST SECTORS - DRIVER BY DRIVER', fig, f'BEST_SECTORS_{session_type}')  
                    except: pass
                    try:
                        fig = f1_analysis.plot_top_speeds(session, grand_prix, int(year))
                        if fig is not None:
                            show_fig_with_download('💨 TOP SPEED CHART', fig, f'TOP_SPEED_{session_type}')
                    except: pass
                    try:
                        fig = f1_analysis.plot_efficiency(session, grand_prix, int(year))
                        if fig is not None:
                            show_fig_with_download('⚙️ AERO + POWER UNIT EFFICIENCY', fig, f'EFFICIENCY_{session_type}')  
                    except: pass
                    try:
                        fig = f1_analysis.plot_weather_lines(session, grand_prix, int(year), session_type)
                        if fig is not None:
                            show_fig_with_download('☀️ TREND TEMPERATURE', fig, f'TREND_TEMPERATURE_{session_type}')
                    except: pass
                
                

        st.success("✅ ANALYSIS COMPLETED — READY TO RACE! 🏎️🔥")

# Start Streamlit App
def run_streamlit_app():
    st.set_page_config(page_title="IURLA F1", layout="wide", page_icon="🏁")
    
    #🏎️
    # Sidebar for How to Use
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



    # Main title
    st.markdown(
        """
        <style>
            body {
                background-color: #2e2e2e;
                color: #fff;
            }
            .title {
                font-size: 42px;
                font-weight: 800;
                color: #FF4B4B;
                margin-bottom: 5px;
            }
            .subtitle {
                font-size: 20px;
                font-style: italic;
                
                margin-bottom: 18px;
            }
            .details{
                font-size: 35px;
                font-weight: 650;
                color: #dbd9d9;
                margin-bottom: 5px;
            }
            .stSelectbox>div>div {
                font-size: 16px;
                font-weight: 600;
                border-radius: 10px;
                padding: 1px;
            }
            .stCheckbox>div>div {
                font-weight: bold;
                font-size: 16px;
                color: #fff;
                margin-top: 8px; /* Aggiunta per spostare il checkbox verso il basso */
            }
            hr {
                margin-top: 10px;
                margin-bottom: 10px;
            }
            .stFormButton>button {
            background-color: #FF4B4B;
            color: #fff;
            font-size: 16px;
            font-weight: bold;
            padding: 10px;
            border-radius: 8px;
            width: 100%;
        }
        .stFormButton>button:hover {
            background-color: #FF2A2A;
        }
        
        </style>
        <div class="title">🏁 IURLA F1® — Race Data Explorer</div>
        <div class="subtitle">Think like a Performance Engineer, guided by a unique AI AGENT — decode F1 telemetry, uncover insights, and capture every driving finesse with exportable HD graphs!</div>
        <hr>
        """,
        unsafe_allow_html=True
    )


    # Centered form layout
    #st.markdown('<div class="details">SELECT SESSION DETAILS</div>', unsafe_allow_html=True)
    t = True
    if t:
        col1, col2, col3, col4, col5, col6 = st.columns([0.5, 0.5, 0.5, 0.4, 0.4, 0.6])

        with col1:
            st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">📆 SELECT YEAR</p>', unsafe_allow_html=True)
            year = st.selectbox(".", ["2026"] + ["2025", "2024", "2023", "2022"], index=0, label_visibility="hidden") #, "2021", "2020", "2019", "2018" 

        if year:
            with col2:
                if int(year) == 2026:
                    gp_list = ["AUSTRALIA", "CHINA", "JAPAN", "BAHRAIN", "SAUDI ARABIA", "MIAMI", "CANADA",
                                "MONACO", "BARCELONA", "AUSTRIA", "SILVERSTONE", "BELGIUM", "HUNGARY",
                                "NETHERLANDS", "MONZA", "MADRID", "AZERBAIJAN", "SINGAPORE", "UNITED STATES", "MEXICO",
                                "BRAZIL", "LAS VEGAS", "QATAR", "ABU DHABI"]
                    gp_list2 = []
                    for gp in gp_list[::-1]:
                        event = fastf1.get_event(int(year), gp)
                        gp_datetime = event['Session1DateUtc'].replace(tzinfo=timezone.utc).to_pydatetime()
                        now = datetime.now(timezone.utc)
                        if now > gp_datetime:
                            gp_list2.append(gp)
                            
                    st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">🌍 SELECT GP</p>', unsafe_allow_html=True)
                    grand_prix = st.selectbox(".", [""] + gp_list2, index=0, label_visibility="hidden")

                    if grand_prix:
                        event = fastf1.get_event(int(year), grand_prix)
                        session_names = {'conventional': ["FP1", "FP2", "FP3", "QUALIFYING", "RACE"],
                                         'sprint': ["FP1", "SPRINT QUALIFYING", "SPRINT", "QUALIFYING", "RACE"]}

                        # Determina il formato dell’evento
                        if event.EventFormat == 'conventional':
                            session_order = session_names['conventional']
                        else:
                            session_order = session_names['sprint']

                        # Filtra solo sessioni già iniziate
                        available_sessions = []
                        for i in [5,4,3,2,1]:
                            try:
                                sess_time = event[f'Session{i}DateUtc'].replace(tzinfo=timezone.utc).to_pydatetime()
                                if now > sess_time:
                                    available_sessions.append(session_order[i-1])
                            except Exception:
                                continue

                        if not available_sessions:
                            with col3:
                                st.error(f"🚧 {grand_prix} GP **HAS NOT YET BEEN HELD**. Please try again after the first session.")
                                return

                        with col3:
                            st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">🕒 SELECT SESSION</p>', unsafe_allow_html=True)
                            session_type = st.selectbox(".", [""] + available_sessions, index=0, label_visibility="hidden")
                            
                        if session_type:   
                            try:
                                #with st.spinner("⏳Loading drivers who partecipated..."):
                                    drivers = get_driver_abbreviations_fast(int(year), grand_prix, session_type)
                                    if drivers:
                                        with col4:
                                            st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">👤 DRIVER 1</p>', unsafe_allow_html=True)
                                            driver1 = st.selectbox(".", [""] + list(drivers), index=0, label_visibility="hidden")
                                        with col5:
                                            st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">👤 DRIVER 2</p>', unsafe_allow_html=True)
                                            driver2 = st.selectbox(" .", [""] + list(drivers), index=0, label_visibility="hidden")
                                        
                                        if session_type == 'RACE' or session_type == 'SPRINT':
                                            with col4:
                                                lap1 = st.selectbox("LAP 1", ["", "FASTEST LAP"] + list(range(1, 76)), index=0)
                                            with col5:
                                                lap2 = st.selectbox("LAP 2", ["", "FASTEST LAP"] + list(range(1, 76)), index=0)
                                            
                                            laps = [lap1,lap2]
                                        else: 
                                            laps = []
    
                                        with col6:
                                            st.markdown("""
                                                <style>
                                                    .big-checkbox label {
                                                        font-weight: 800;
                                                        font-size: 25px;
                                                    }
                                                    .big-checkbox {
                                                        margin-top: 25px;
                                                    }
                                                </style>
                                                <div class="big-checkbox">
                                            """, unsafe_allow_html=True)
                                            st.markdown('<div class="big-checkbox">', unsafe_allow_html=True)
                                            show_plots = st.checkbox('📊 SHOW EXTRA GRAPHS', value=True)
                                            st.markdown("</div>", unsafe_allow_html=True)
                                            
                                            with col3:
                                                with st.spinner("⏳Loading session data..."):
                                                    load_session_async(int(year), grand_prix, session_type)
                                            
                                        if driver1 and driver2:
                                            driverss = [driver1, driver2]
                                #load_session_async(int(year), grand_prix, session_type)
                            except:
                                st.error(f"⚠️ {grand_prix} GP **HAS NOT YET BEEN HELD**.")
                                return
                            
                if int(year) == 2025:
                    gp_list = ["AUSTRALIA", "CHINA", "JAPAN", "BAHRAIN", "SAUDI ARABIA", "MIAMI", "IMOLA",
                                "MONACO", "SPAIN", "CANADA", "AUSTRIA", "SILVERSTONE", "BELGIUM", "HUNGARY",
                                "NETHERLANDS", "MONZA", "AZERBAIJAN", "SINGAPORE", "UNITED STATES", "MEXICO",
                                "BRAZIL", "LAS VEGAS", "QATAR", "ABU DHABI"]
                    gp_list2 = []
                    for gp in gp_list[::-1]:
                        event = fastf1.get_event(int(year), gp)
                        gp_datetime = event['Session1DateUtc'].replace(tzinfo=timezone.utc).to_pydatetime()
                        now = datetime.now(timezone.utc)
                        if now > gp_datetime:
                            gp_list2.append(gp)
                            
                    st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">🌍 SELECT GP</p>', unsafe_allow_html=True)
                    grand_prix = st.selectbox(".", [""] + gp_list2, index=0, label_visibility="hidden")

                    if grand_prix:
                        event = fastf1.get_event(int(year), grand_prix)
                        session_names = {'conventional': ["FP1", "FP2", "FP3", "QUALIFYING", "RACE"],
                                         'sprint': ["FP1", "SPRINT QUALIFYING", "SPRINT", "QUALIFYING", "RACE"]}

                        # Determina il formato dell’evento
                        if event.EventFormat == 'conventional':
                            session_order = session_names['conventional']
                        else:
                            session_order = session_names['sprint']

                        # Filtra solo sessioni già iniziate
                        available_sessions = []
                        for i in [5,4,3,2,1]:
                            try:
                                sess_time = event[f'Session{i}DateUtc'].replace(tzinfo=timezone.utc).to_pydatetime()
                                if now > sess_time:
                                    available_sessions.append(session_order[i-1])
                            except Exception:
                                continue

                        if not available_sessions:
                            with col3:
                                st.error(f"🚧 {grand_prix} GP **HAS NOT YET BEEN HELD**. Please try again after the first session.")
                                return

                        with col3:
                            st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">🕒 SELECT SESSION</p>', unsafe_allow_html=True)
                            session_type = st.selectbox(".", [""] + available_sessions, index=0, label_visibility="hidden")
                            
                        if session_type:   
                            try:
                                #with st.spinner("⏳Loading drivers who partecipated..."):
                                    drivers = get_driver_abbreviations_fast(int(year), grand_prix, session_type)
                                    if drivers:
                                        with col4:
                                            st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">👤 DRIVER 1</p>', unsafe_allow_html=True)
                                            driver1 = st.selectbox(".", [""] + list(drivers), index=0, label_visibility="hidden")
                                        with col5:
                                            st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">👤 DRIVER 2</p>', unsafe_allow_html=True)
                                            driver2 = st.selectbox(" .", [""] + list(drivers), index=0, label_visibility="hidden")
                                        
                                        if session_type == 'RACE' or session_type == 'SPRINT':
                                            with col4:
                                                lap1 = st.selectbox("LAP 1", ["", "FASTEST LAP"] + list(range(1, 76)), index=0)
                                            with col5:
                                                lap2 = st.selectbox("LAP 2", ["", "FASTEST LAP"] + list(range(1, 76)), index=0)
                                            
                                            laps = [lap1,lap2]
                                        else: 
                                            laps = []
    
                                        with col6:
                                            st.markdown("""
                                                <style>
                                                    .big-checkbox label {
                                                        font-weight: 800;
                                                        font-size: 25px;
                                                    }
                                                    .big-checkbox {
                                                        margin-top: 25px;
                                                    }
                                                </style>
                                                <div class="big-checkbox">
                                            """, unsafe_allow_html=True)
                                            st.markdown('<div class="big-checkbox">', unsafe_allow_html=True)
                                            show_plots = st.checkbox('📊 SHOW EXTRA GRAPHS', value=True)
                                            st.markdown("</div>", unsafe_allow_html=True)
                                            
                                            with col3:
                                                with st.spinner("⏳Loading session data..."):
                                                    load_session_async(int(year), grand_prix, session_type)
                                            
                                        if driver1 and driver2:
                                            driverss = [driver1, driver2]
                                #load_session_async(int(year), grand_prix, session_type)
                            except:
                                st.error(f"⚠️ {grand_prix} GP **HAS NOT YET BEEN HELD**.")
                                return


                elif int(year) == 2024:
                    gp_list=["BAHRAIN", "SAUDI ARABIA", "AUSTRALIA", "JAPAN", "CHINA", "MIAMI", "IMOLA",
                                                        "MONACO", "CANADA", "SPAIN", "AUSTRIA", "SILVERSTONE", "HUNGARY", "BELGIUM",
                                                        "NETHERLANDS", "MONZA", "AZERBAIJAN", "SINGAPORE", "UNITED STATES", "MEXICO",
                                                        "BRAZIL", "LAS VEGAS", "QATAR", "ABU DHABI"]
                    gp_list=gp_list[::-1]
                    st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">🌍 SELECT GP</p>', unsafe_allow_html=True)
                    grand_prix = st.selectbox(".", [""] + gp_list, index=0, label_visibility="hidden")
                    
                    if grand_prix:
                        event = fastf1.get_event(int(year), grand_prix)
                        if event.EventFormat == 'conventional':
                            with col3:
                                st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">🕒 SELECT SESSION</p>', unsafe_allow_html=True)
                                session_type = st.selectbox(".", [""] + ["RACE", "QUALIFYING", "FP3", "FP2", "FP1"], index=0, label_visibility="hidden")
                        else:
                            with col3:
                                st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">🕒 SELECT SESSION</p>', unsafe_allow_html=True)
                                session_type = st.selectbox(".", [""] + ["RACE", "QUALIFYING", "SPRINT", "SPRINT QUALIFYING", "FP1"], index=0, label_visibility="hidden")

                        if session_type:    
                            try:
                                #with st.spinner("⏳Loading drivers who partecipated..."):
                                    drivers = get_driver_abbreviations_fast(int(year), grand_prix, session_type)
                                    if drivers:
                                        with col4:
                                            st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">👤 DRIVER 1</p>', unsafe_allow_html=True)
                                            driver1 = st.selectbox(".", [""] + list(drivers), index=0, label_visibility="hidden")
                                        with col5:
                                            st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">👤 DRIVER 2</p>', unsafe_allow_html=True)
                                            driver2 = st.selectbox(" .", [""] + list(drivers), index=0, label_visibility="hidden")

                                        if session_type == 'RACE' or session_type == 'SPRINT':
                                            with col4:
                                                lap1 = st.selectbox("LAP 1", ["", "FASTEST LAP"] + list(range(1, 76)), index=0)
                                            with col5:
                                                lap2 = st.selectbox("LAP 2", ["", "FASTEST LAP"] + list(range(1, 76)), index=0)
                                            
                                            laps = [lap1,lap2]
                                        else: 
                                            laps = []
                                        
                                        with col6:
                                            st.markdown("""
                                                <style>
                                                    .big-checkbox label {
                                                        font-weight: 800;
                                                        font-size: 25px;
                                                    }
                                                    .big-checkbox {
                                                        margin-top: 25px;
                                                    }
                                                </style>
                                                <div class="big-checkbox">
                                            """, unsafe_allow_html=True)
                                            st.markdown('<div class="big-checkbox">', unsafe_allow_html=True)
                                            show_plots = st.checkbox('📊 SHOW EXTRA GRAPHS', value=True)
                                            st.markdown("</div>", unsafe_allow_html=True)
                                            with col3:
                                                with st.spinner("⏳Loading session data..."):
                                                    load_session_async(int(year), grand_prix, session_type)

                                        if driver1 and driver2:
                                            driverss = [driver1, driver2]
                            except:
                                st.error(f"{grand_prix} GP **HAS NOT YET BEEN HELD**.")
                                return
                
                elif int(year) == 2023:
                    gp_list=["BAHRAIN", "SAUDI ARABIA", "AUSTRALIA", "AZERBAIJAN", "MIAMI",
                                                        "MONACO", "SPAIN", "CANADA", "AUSTRIA", "SILVERSTONE", "HUNGARY", "BELGIUM",
                                                        "NETHERLANDS", "MONZA", "SINGAPORE", "JAPAN", "QATAR", "UNITED STATES", "MEXICO",
                                                        "BRAZIL", "LAS VEGAS", "ABU DHABI"]
                    gp_list=gp_list[::-1]
                    st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">🌍 SELECT GP</p>', unsafe_allow_html=True)
                    grand_prix = st.selectbox(".", [""] + gp_list, index=0, label_visibility="hidden")

                    if grand_prix:
                        event = fastf1.get_event(int(year), grand_prix)
                        with col3:
                            if event.EventFormat == 'conventional':
                                st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">🕒 SELECT SESSION</p>', unsafe_allow_html=True)
                                session_type = st.selectbox(".", [""] + ["RACE", "QUALIFYING", "FP3", "FP2", "FP1"], index=0, label_visibility="hidden")
                            else:
                                st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">🕒 SELECT SESSION</p>', unsafe_allow_html=True)
                                session_type = st.selectbox(".", [""] + ["RACE", "SPRINT", "SHOOTOUT", "QUALIFYING", "FP1"], index=0, label_visibility="hidden")

                        if session_type:  
                            try:
                                with st.spinner("⏳Loading drivers who partecipated..."):
                                    drivers = get_driver_abbreviations_fast(int(year), grand_prix, session_type)
                                    
                                    #race = get_cached_session(int(year), grand_prix, session_type)
                                    #drivers = race.results['Abbreviation'][:20]
                                    with col4:
                                        st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">👤 DRIVER 1</p>', unsafe_allow_html=True)
                                        driver1 = st.selectbox(".", [""] + list(drivers), index=0, label_visibility="hidden")
                                    with col5:
                                        st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">👤 DRIVER 2</p>', unsafe_allow_html=True)
                                        driver2 = st.selectbox(" .", [""] + list(drivers), index=0, label_visibility="hidden")

                                    if session_type == 'RACE' or 'SPRINT' in session_type:
                                        with col4:
                                            lap1 = st.selectbox("LAP 1", ["", "FASTEST LAP"] + list(range(1, 76)), index=0)
                                        with col5:
                                            lap2 = st.selectbox("LAP 2", ["", "FASTEST LAP"] + list(range(1, 76)), index=0)
                                        
                                        laps = [lap1,lap2]
                                    else: 
                                        laps = []

                                    with col6:
                                        st.markdown("""
                                            <style>
                                                .big-checkbox label {
                                                    font-weight: 800;
                                                    font-size: 20px;
                                                }
                                                .big-checkbox {
                                                    margin-top: 25px !important;
                                                }
                                            </style>
                                            <div class="big-checkbox">
                                        """, unsafe_allow_html=True)
                                        st.markdown('<div class="big-checkbox">', unsafe_allow_html=True)
                                        show_plots = st.checkbox('📊 SHOW EXTRA GRAPHS', value=True)
                                        st.markdown("</div>", unsafe_allow_html=True)

                                        with col3:
                                            with st.spinner("⏳Loading session data..."):
                                                load_session_async(int(year), grand_prix, session_type)
                                    
                                    if driver1 and driver2:
                                        driverss = [driver1, driver2]
                            except:
                                st.error(f"{grand_prix} GP **HAS NOT YET BEEN HELD**.")
                                return
                    
                elif int(year) == 2022:
                    gp_list=["BAHRAIN", "SAUDI ARABIA", "AUSTRALIA", "IMOLA", "MIAMI", "SPAIN",
                                                        "MONACO", "AZERBAIJAN", "CANADA", "SILVERSTONE", "AUSTRIA", "FRANCE", "HUNGARY", "BELGIUM",
                                                        "NETHERLANDS", "MONZA", "SINGAPORE", "JAPAN", "UNITED STATES", "MEXICO",
                                                        "BRAZIL", "ABU DHABI"]
                    gp_list=gp_list[::-1]
                    st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">🌍 SELECT GP</p>', unsafe_allow_html=True)
                    grand_prix = st.selectbox(".", [""] + gp_list, index=0, label_visibility="hidden")
                    
                    if grand_prix:
                        event = fastf1.get_event(int(year), grand_prix)
                        with col3:
                            if event.EventFormat == 'conventional':
                                st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">🕒 SELECT SESSION</p>', unsafe_allow_html=True)
                                session_type = st.selectbox(".", [""] + ["RACE", "QUALIFYING", "FP3", "FP2", "FP1"], index=0, label_visibility="hidden")
                            else:
                                st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">🕒 SELECT SESSION</p>', unsafe_allow_html=True)
                                session_type = st.selectbox(".", [""] + ["RACE", "SPRINT", "FP2", "QUALIFYING", "FP1"], index=0, label_visibility="hidden")

                        if session_type:    
                            try:
                                with st.spinner("⏳Loading drivers who partecipated..."):
                                    drivers = get_driver_abbreviations_fast(int(year), grand_prix, session_type)
                                    
                                    #race = get_cached_session(int(year), grand_prix, session_type)
                                    #drivers = race.results['Abbreviation'][:20]
                                    with col4:
                                        st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">👤 DRIVER 1</p>', unsafe_allow_html=True)
                                        driver1 = st.selectbox(".", [""] + list(drivers), index=0, label_visibility="hidden")
                                    with col5:
                                        st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">👤 DRIVER 2</p>', unsafe_allow_html=True)
                                        driver2 = st.selectbox(". ", [""] + list(drivers), index=0, label_visibility="hidden")

                                    if session_type == 'RACE' or 'SPRINT' in session_type:
                                        with col4:
                                            lap1 = st.selectbox("LAP 1", ["", "FASTEST LAP"] + list(range(1, 76)), index=0)
                                        with col5:
                                            lap2 = st.selectbox("LAP 2", ["", "FASTEST LAP"] + list(range(1, 76)), index=0)
                                        
                                        laps = [lap1,lap2]
                                    else: 
                                        laps = []

                                    with col6:
                                        st.markdown("""
                                            <style>
                                                .big-checkbox label {
                                                    font-weight: 800;
                                                    font-size: 20px;
                                                }
                                                .big-checkbox {
                                                    margin-top: 25px !important;
                                                }
                                            </style>
                                            <div class="big-checkbox">
                                        """, unsafe_allow_html=True)
                                        st.markdown('<div class="big-checkbox">', unsafe_allow_html=True)
                                        show_plots = st.checkbox('📊 SHOW EXTRA GRAPHS', value=True)
                                        st.markdown("</div>", unsafe_allow_html=True)

                                        with col3:
                                            with st.spinner("⏳Loading session data..."):
                                                load_session_async(int(year), grand_prix, session_type)
                                    
                                    if driver1 and driver2:
                                        driverss = [driver1, driver2]
                            except:
                                st.error(f"{grand_prix} GP **HAS NOT YET BEEN HELD**.")
                                return
                
                elif int(year) == 2021:
                    gp_list=["BAHRAIN", "IMOLA", "PORTUGAL", "SPAIN", "MONACO", "AZERBAIJAN", "FRANCE",
                                                        "STYRIA", "AUSTRIA", "SILVERSTONE", "HUNGARY", "BELGIUM",
                                                        "NETHERLANDS", "MONZA", "RUSSIA", "TURKEY", "UNITED STATES", "MEXICO",
                                                        "BRAZIL", "QATAR", "SAUDI ARABIA", "ABU DHABI"]
                    gp_list=gp_list[::-1]
                    st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">🌍 SELECT GP</p>', unsafe_allow_html=True)
                    grand_prix = st.selectbox(".", [""] + gp_list, index=0, label_visibility="hidden")
                    
                    if grand_prix:
                        event = fastf1.get_event(int(year), grand_prix)
                        with col3:
                            if event.EventFormat == 'conventional':
                                st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">🕒 SELECT SESSION</p>', unsafe_allow_html=True)
                                session_type = st.selectbox(".", [""] + ["FP1", "FP2", "FP3", "QUALIFYING", "RACE"], index=0, label_visibility="hidden")
                            else:
                                st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">🕒 SELECT SESSION</p>', unsafe_allow_html=True)
                                session_type = st.selectbox(".", [""] + ["FP1", "QUALIFYING", "FP2", "SPRINT", "RACE"], index=0, label_visibility="hidden")

                        if session_type:    
                            try:
                                with st.spinner("⏳Loading drivers who partecipated..."):
                                    drivers = get_driver_abbreviations_fast(int(year), grand_prix, session_type)
                                    
                                    #race = get_cached_session(int(year), grand_prix, session_type)
                                    #drivers = race.results['Abbreviation'][:20]
                                    with col4:
                                        st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">👤 DRIVER 1</p>', unsafe_allow_html=True)
                                        driver1 = st.selectbox(".", [""] + list(drivers), index=0, label_visibility="hidden")
                                    with col5:
                                        st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">👤 DRIVER 2</p>', unsafe_allow_html=True)
                                        driver2 = st.selectbox(" .", [""] + list(drivers), index=0, label_visibility="hidden")

                                    if session_type == 'RACE' or 'SPRINT' in session_type:
                                        with col4:
                                            lap1 = st.selectbox("LAP 1", ["FASTEST LAP"] + list(range(1, 76)), index=0)
                                        with col5:
                                            lap2 = st.selectbox("LAP 2", ["FASTEST LAP"] + list(range(1, 76)), index=0)
                                        
                                        laps = [lap1,lap2]
                                    else: 
                                        laps = []

                                    with col6:
                                        st.markdown("""
                                            <style>
                                                .big-checkbox label {
                                                    font-weight: 800;
                                                    font-size: 20px;
                                                }
                                                .big-checkbox {
                                                    margin-top: 25px !important;
                                                }
                                            </style>
                                            <div class="big-checkbox">
                                        """, unsafe_allow_html=True)
                                        st.markdown('<div class="big-checkbox">', unsafe_allow_html=True)
                                        show_plots = st.checkbox('📊 SHOW EXTRA GRAPHS', value=True)
                                        st.markdown("</div>", unsafe_allow_html=True)

                                        with col3:
                                            with st.spinner("⏳Loading session data..."):
                                                load_session_async(int(year), grand_prix, session_type)
                                    
                                    if driver1 and driver2:
                                        driverss = [driver1, driver2]
                            except:
                                st.error(f"{grand_prix} GP **HAS NOT YET BEEN HELD**.")
                                return
                
                elif int(year) == 2020:
                    gp_list=["AUSTRIA", "STYRIA", "HUNGARY", "SILVERSTONE", "SPAIN", "BELGIUM", "MONZA",
                                                        "TUSCANY", "RUSSIA", "EIFEL", "PORTUGAL", "IMOLA",
                                                        "TURKEY", "BAHRAIN", "SAKHIR", "ABU DHABI"]
                    gp_list=gp_list[::-1]
                    st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">🌍 SELECT GP</p>', unsafe_allow_html=True)
                    grand_prix = st.selectbox(".", [""] + gp_list, index=0, label_visibility="hidden")
                    
                    if grand_prix:
                        with col3:
                            st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">🕒 SELECT SESSION</p>', unsafe_allow_html=True)
                            session_type = st.selectbox(".", [""] + ["FP1", "FP2", "FP3", "QUALIFYING", "RACE"], index=0, label_visibility="hidden")

                        if session_type:    
                            try:
                                with st.spinner("⏳Loading drivers who partecipated..."):
                                    drivers = get_driver_abbreviations_fast(int(year), grand_prix, session_type)
                                    
                                    #race = get_cached_session(int(year), grand_prix, session_type)
                                    #drivers = race.results['Abbreviation'][:20]
                                    with col4:
                                        st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">👤 DRIVER 1</p>', unsafe_allow_html=True)
                                        driver1 = st.selectbox(".", [""] + list(drivers), index=0, label_visibility="hidden")
                                    with col5:
                                        st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">👤 DRIVER 2</p>', unsafe_allow_html=True)
                                        driver2 = st.selectbox(" .", [""] + list(drivers), index=0, label_visibility="hidden")

                                    if session_type == 'RACE' or 'SPRINT' in session_type:
                                        with col4:
                                            lap1 = st.selectbox("LAP 1", ["FASTEST LAP"] + list(range(1, 76)), index=0)
                                        with col5:
                                            lap2 = st.selectbox("LAP 2", ["FASTEST LAP"] + list(range(1, 76)), index=0)
                                        
                                        laps = [lap1,lap2]
                                    else: 
                                        laps = []

                                    with col6:
                                        st.markdown("""
                                            <style>
                                                .big-checkbox label {
                                                    font-weight: 800;
                                                    font-size: 20px;
                                                }
                                                .big-checkbox {
                                                    margin-top: 25px !important;
                                                }
                                            </style>
                                            <div class="big-checkbox">
                                        """, unsafe_allow_html=True)
                                        st.markdown('<div class="big-checkbox">', unsafe_allow_html=True)
                                        show_plots = st.checkbox('📊 SHOW EXTRA GRAPHS', value=True)
                                        st.markdown("</div>", unsafe_allow_html=True)

                                        with col3:
                                            with st.spinner("⏳Loading session data..."):
                                                load_session_async(int(year), grand_prix, session_type)
                                    
                                    if driver1 and driver2:
                                        driverss = [driver1, driver2]
                            except:
                                st.error(f"{grand_prix} GP **HAS NOT YET BEEN HELD**.")
                                return
                    
                elif int(year) == 2019:
                    gp_list=["AUSTRALIA", "BAHRAIN", "CHINA", "AZERBAIJAN", "SPAIN", "MONACO", "CANADA", "FRANCE",
                                                        "AUSTRIA", "SILVERSTONE", "GERMANY", "HUNGARY", "BELGIUM",
                                                        "MONZA", "SINGAPORE", "RUSSIA", "JAPAN", "MEXICO", "UNITED STATES",
                                                        "BRAZIL", "ABU DHABI"]
                    gp_list=gp_list[::-1]
                    st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">🌍 SELECT GP</p>', unsafe_allow_html=True)
                    grand_prix = st.selectbox(".", [""] + gp_list, index=0, label_visibility="hidden")
                    
                    if grand_prix:
                        with col3:
                            st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">🕒 SELECT SESSION</p>', unsafe_allow_html=True)
                            session_type = st.selectbox(".", [""] + ["FP1", "FP2", "FP3", "QUALIFYING", "RACE"], index=0, label_visibility="hidden")

                        if session_type:    
                            try:
                                with st.spinner("⏳Loading drivers who partecipated..."):
                                    drivers = get_driver_abbreviations_fast(int(year), grand_prix, session_type)
                                    
                                    #race = get_cached_session(int(year), grand_prix, session_type)
                                    #drivers = race.results['Abbreviation'][:20]
                                    with col4:
                                        st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">👤 DRIVER 1</p>', unsafe_allow_html=True)
                                        driver1 = st.selectbox(".", [""] + list(drivers), index=0, label_visibility="hidden")
                                    with col5:
                                        st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">👤 DRIVER 2</p>', unsafe_allow_html=True)
                                        driver2 = st.selectbox(" .", [""] + list(drivers), index=0, label_visibility="hidden")

                                    if session_type == 'RACE' or 'SPRINT' in session_type:
                                        with col4:
                                            lap1 = st.selectbox("LAP 1", ["FASTEST LAP"] + list(range(1, 76)), index=0)
                                        with col5:
                                            lap2 = st.selectbox("LAP 2", ["FASTEST LAP"] + list(range(1, 76)), index=0)
                                        
                                        laps = [lap1,lap2]
                                    else: 
                                        laps = []

                                    with col6:
                                        st.markdown("""
                                            <style>
                                                .big-checkbox label {
                                                    font-weight: 800;
                                                    font-size: 20px;
                                                }
                                                .big-checkbox {
                                                    margin-top: 25px !important;
                                                }
                                            </style>
                                            <div class="big-checkbox">
                                        """, unsafe_allow_html=True)
                                        st.markdown('<div class="big-checkbox">', unsafe_allow_html=True)
                                        show_plots = st.checkbox('📊 SHOW EXTRA GRAPHS', value=True)
                                        st.markdown("</div>", unsafe_allow_html=True)

                                        with col3:
                                            with st.spinner("⏳Loading session data..."):
                                                load_session_async(int(year), grand_prix, session_type)
                                    
                                    if driver1 and driver2:
                                        driverss = [driver1, driver2]
                            except:
                                st.error(f"{grand_prix} GP **HAS NOT YET BEEN HELD**.")
                                return

                elif int(year) == 2018:
                    gp_list=["AUSTRALIA", "BAHRAIN", "CHINA", "AZERBAIJAN", "SPAIN", "MONACO", "CANADA", "FRANCE",
                                                        "AUSTRIA", "SILVERSTONE", "GERMANY", "HUNGARY", "BELGIUM",
                                                        "MONZA", "SINGAPORE", "RUSSIA", "JAPAN", "UNITED STATES", "MEXICO",
                                                        "BRAZIL", "ABU DHABI"]
                    gp_list=gp_list[::-1]
                    st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">🌍 SELECT GP</p>', unsafe_allow_html=True)
                    grand_prix = st.selectbox(".", [""] + gp_list, index=0, label_visibility="hidden")
                    
                    if grand_prix:
                        with col3:
                            st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">🕒 SELECT SESSION</p>', unsafe_allow_html=True)
                            session_type = st.selectbox(".", [""] + ["FP1", "FP2", "FP3", "QUALIFYING", "RACE"], index=0, label_visibility="hidden")

                        if session_type:    
                            try:
                                with st.spinner("⏳Loading drivers who partecipated..."):
                                    drivers = get_driver_abbreviations_fast(int(year), grand_prix, session_type)
                                    
                                    #race = get_cached_session(int(year), grand_prix, session_type)
                                    #drivers = race.results['Abbreviation'][:20]
                                    with col4:
                                        st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">👤 DRIVER 1</p>', unsafe_allow_html=True)
                                        driver1 = st.selectbox(".", [""] + list(drivers), index=0, label_visibility="hidden")
                                    with col5:
                                        st.markdown('<p style="font-size:17px; font-weight:600; margin-bottom:-70px;">👤 DRIVER 2</p>', unsafe_allow_html=True)
                                        driver2 = st.selectbox(". ", [""] + list(drivers), index=0, label_visibility="hidden")

                                    if session_type == 'RACE' or 'SPRINT' in session_type:
                                        with col4:
                                            lap1 = st.selectbox("LAP 1", ["FASTEST LAP"] + list(range(1, 76)), index=0)
                                        with col5:
                                            lap2 = st.selectbox("LAP 2", ["FASTEST LAP"] + list(range(1, 76)), index=0)
                                        
                                        laps = [lap1,lap2]
                                    else: 
                                        laps = []
                                        
                                    with col6:
                                        st.markdown("""
                                            <style>
                                                .big-checkbox label {
                                                    font-weight: 800;
                                                    font-size: 20px;
                                                }
                                                .big-checkbox {
                                                    margin-top: 25px !important;
                                                }
                                            </style>
                                            <div class="big-checkbox">
                                        """, unsafe_allow_html=True)
                                        st.markdown('<div class="big-checkbox">', unsafe_allow_html=True)
                                        show_plots = st.checkbox('📊 SHOW EXTRA GRAPHS', value=True)
                                        st.markdown("</div>", unsafe_allow_html=True)

                                        with col3:
                                            with st.spinner("⏳Loading session data..."):
                                                load_session_async(int(year), grand_prix, session_type)
                                    
                                    if driver1 and driver2:
                                        driverss = [driver1, driver2]
                            except:
                                st.error(f"{grand_prix} GP **HAS NOT YET BEEN HELD**.")
                                return

        #_, center_col, _ = st.columns([1, 1, 1])
        #with center_col:
        with st.form("session_form"):
            submitted = st.form_submit_button("🏎️ START ANALYSIS", use_container_width=True)
        
    if submitted:
        try:
            on_load_session(int(year), grand_prix, session_type, driver1, driver2, driverss, show_plots, laps)
        except:
            st.error(f"**⚠️ ENTER ALL THE DATA.**")

# Faster byte conversion
def get_fig_bytes(_fig):
    buf = io.BytesIO()
    _fig.savefig(buf, format="png", bbox_inches="tight")
    buf.seek(0)
    return buf.read()

# Download button
def show_fig_with_download(title, fig, filename):
    fig_bytes = get_fig_bytes(fig)
    b64 = base64.b64encode(fig_bytes).decode()

    # background-color: #FF4B4B;
    # position: relative;
    col1, col2, col3 = st.columns([1, 5.5, 1])
    with col2:
        st.markdown(f"""
            <div style="display: flex; align-items: center; justify-content: space-between; margin-top: 36px; margin-bottom: 6px;">
                <h3 style="margin: 0; font-weight: 700; letter-spacing: 0.8px;">{title.upper()}</h3>
                <a href="data:file/png;base64,{b64}" download="{filename}.png" 
                style="
                    background-color: black;
                    padding: 4px 12px;
                    border: 0.5px solid #666666;
                    border-radius: 8px;
                    text-decoration: none;
                    font-size: 15px;
                    font-weight: 600;
                    color: white;
                    top: -2px;
                    transition: background-color 0.2s ease-in-out;
                " title="DOWNLOAD CHART">
                    ⬇️ SAVE CHART
                </a>
            </div>
        """, unsafe_allow_html=True)
    
        st.pyplot(fig, use_container_width=True)

if __name__ == "__main__":
    run_streamlit_app()

