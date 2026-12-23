import fastf1
import fastf1.plotting
import matplotlib
import matplotlib.pyplot as plt
from matplotlib.patches import Patch
from matplotlib.ticker import FuncFormatter, MaxNLocator, MultipleLocator
import matplotlib.ticker as ticker
from matplotlib.colors import ListedColormap
import matplotlib.patheffects as PathEffects
from matplotlib.lines import Line2D
from matplotlib.collections import LineCollection
import matplotlib.gridspec as gridspec
import matplotlib.image as mpimg
from matplotlib.offsetbox import OffsetImage, AnnotationBbox
from scipy.spatial import ConvexHull
from scipy.signal import savgol_filter
from timple.timedelta import strftimedelta
from datetime import timedelta
import statistics
import random
import altair as alt
import numpy as np
import itertools as it
import logging
import os
import plotly.graph_objects as go
import seaborn as sns
from fastf1.core import Laps
from scipy.interpolate import interp1d
import streamlit as st
import pandas as pd

LIST_LENGTH = {'AUSTRALIA': 5278,'CHINA': 5451,'JAPAN': 5807,'BAHRAIN': 5412,'SAUDI ARABIA': 6174,'MIAMI': 5412,'IMOLA': 4909,'MONACO': 3337,
               'BARCELONA': 4657,'SPAIN': 4657,'FRANCE': 5842,'CANADA': 4361,'AUSTRIA': 4318,'SILVERSTONE': 5891,'BELGIUM': 7004,'HUNGARY': 4381,'NETHERLANDS': 4259,'MONZA': 5793,
               'AZERBAIJAN': 6003,'SINGAPORE': 4940,'UNITED STATES': 5513,'MEXICO': 4304,'BRAZIL': 4309,'LAS VEGAS': 6201,'QATAR': 5419,'ABU DHABI': 5281}

logger = logging.getLogger("iurla_f1")
IMAGES_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "images")


class ColorMap(dict):
    """Driver colours; drivers that are not in the table (e.g. reserves) are drawn in grey."""
    def __missing__(self, driver):
        return ('-', '#AAAAAA')


def load_image(name):
    """Read an image from the images folder, or return a transparent one if it does not exist."""
    path = os.path.join(IMAGES_DIR, f"{name}.png")
    if os.path.exists(path):
        return mpimg.imread(path)
    logger.warning("Missing image: %s", path)
    return np.zeros((10, 10, 4))


def track_length(session, grand_prix):
    """Track length in metres. The telemetry distance is used when the circuit is not in
    LIST_LENGTH, or when the event was held on a different circuit than usual."""
    known = LIST_LENGTH.get(grand_prix)
    try:
        measured = float(session.laps.pick_fastest().get_car_data().add_distance()['Distance'].max())
    except Exception:
        measured = None
    if known is None and measured is None:
        raise ValueError(f"Unknown track length for {grand_prix}")
    if known is None or (measured is not None and abs(measured - known) / known > 0.03):
        return measured
    return known


def _delta_time(reference_lap, compare_lap):
    """Time gap along the lap (fastf1.utils.delta_time was removed in FastF1 3.10)."""
    ref = reference_lap.get_car_data(interpolate_edges=True).add_distance()
    comp = compare_lap.get_car_data(interpolate_edges=True).add_distance()
    # Distances are integrated from the speed and differ slightly between two laps of the same
    # track: align them, so that the final gap matches the difference between the lap times
    comp['Distance'] *= ref['Distance'].iloc[-1] / comp['Distance'].iloc[-1]

    def extend(stream):
        # extrapolate one sample on each side, so that the edges are interpolated too
        return np.concatenate([[2 * stream[0] - stream[1]], stream, [2 * stream[-1] - stream[-2]]])

    comp_time = extend(comp['Time'].dt.total_seconds().to_numpy())
    comp_distance = extend(comp['Distance'].to_numpy())
    lap_time = np.interp(ref['Distance'], comp_distance, comp_time)
    return lap_time - ref['Time'].dt.total_seconds(), ref, comp



def lighten_color(hex_color, percentage):
    new_colors=[]
    for color in hex_color:
        color = color.lstrip('#')
        # Converti il colore esadecimale in RGB
        r = int(color[0:2], 16)
        g = int(color[2:4], 16)
        b = int(color[4:6], 16)
        # Calcola l'incremento di luminosità
        r = int(r + (255 - r) * (percentage / 100))
        g = int(g + (255 - g) * (percentage / 100))
        b = int(b + (255 - b) * (percentage / 100))
        # Limita i valori al massimo di 255
        r = min(255, r)
        g = min(255, g)
        b = min(255, b)
        # Converti nuovamente in esadecimale
        new_colors.append('#{:02x}{:02x}{:02x}'.format(r, g, b))
    return new_colors


def rotate(xy, *, angle):
    rot_mat = np.array([[np.cos(angle), np.sin(angle)],
                        [-np.sin(angle), np.cos(angle)]])
    return np.matmul(xy, rot_mat)


def round_to_05(number):
    return round(number * 20) / 20 


'''RACE PLOTS'''
# Plot 1: Stint comparison between drivers
def plot_stint_comparison(session, drivers, grand_prix, year):
    try:
        fastf1.plotting.setup_mpl(color_scheme='fastf1', misc_mpl_mods=False)
        if year == 2026:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': "#47B44A", 'SAU': "#47B44A",
                        'Cadillac': '#4C4C4C'}

            dict_driver_team = {'ANT': 'Mercedes', 'RUS': 'Mercedes', 'VES': 'Mercedes',
                                'VER': 'Red Bull Racing', 'HAD': 'Red Bull Racing', 'MAX': 'Red Bull Racing', 'IWA': 'Red Bull Racing', 'TSU': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren', 'DUN': 'McLaren',
                                'LEC': 'Ferrari', 'HAM': 'Ferrari', 'GIO': 'Ferrari', 'BEG': 'Ferrari',
                                'LAW': 'RB', 'LIN': 'RB', 'LAW': 'Racing Bulls', 'HAD': 'Racing Bulls',
                                'GAS': 'Alpine', 'COL': 'Alpine', 'DOO': 'Alpine', 'HIR': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAI': 'Williams', 'BRO': 'Williams', 'MAR': 'Williams',
                                'OCO': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HIR': 'Haas F1 Team',
                                'HUL': 'Kick Sauber', 'BOR': 'Kick Sauber', 'ARO': 'Kick Sauber',
                                'PER': 'Cadillac', 'BOT': 'Cadillac'}
            data_pilot_color = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#00d2be'),           'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'HAD': ('-', '#0000FF'),   'IWA': ('--', '#5858fc'), 'TSU': ('--', '#5858fc'),
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#dc0000'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'LIN': ('-', '#2b4562'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00c5dd'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#ffffff'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', "#47B44A"),   'BOR': ('-', '#47B44A'),   'SHW': ('--', '#4C4C4C'), 'ZHO': ('--', '#006f62'), 'ARO': ('--', '#00E701'),
                                        'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})

            data_pilot_color_different = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#44fceb'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                                'VER': ('-', '#0000FF'),   'HAD': ('-', '#5858fc'),   'IWA': ('--', '#5858fc'), 'TSU': ('--','#5858fc'), 
                                                'NOR': ('-', '#ff8700'),   'PIA': ('-', '#fcb25d'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                                'LEC': ('-', '#dc0000'),   'HAM': ('-', '#ff5959'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                                'LAW': ('-', '#2b4562'),   'LIN': ('-', '#4a6685'),   'SAR': ('--', '#006f62'),
                                                'COL': ('-', '#fca4cc'),   'GAS': ('-', '#FE86BC'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                                'ALO': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   'DRU': ('--', '#006f62'),
                                                'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00A0DD'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                                'OCO': ('-', '#ffffff'),   'BEA': ('-', '#f7e6e6'),   'MAG': ('--', '#006f62'),
                                                'HUL': ('-', '#00E701'),   'BOR': ('-', '#6df76d'),   'SHW': ('--', '#00E701'), 'ARO': ('--', '#00E701'), 'ZHO': ('--', '#006f62'),
                                                'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})
        if year == 2025:
            data_pilot_color_different = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#44fceb'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'TSU': ('-', '#5858fc'),   'PER': ('--', '#006f62'), 'IWA': ('--', '#5858fc'), 'LIN': ('--','#5858fc'), 
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#fcb25d'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#ff5959'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'HAD': ('-', '#4a6685'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#FE86BC'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00A0DD'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#f7e6e6'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', '#00E701'),   'BOR': ('-', '#6df76d'),   'SHW': ('--', '#00E701'), 'ARO': ('--', '#00E701'), 'ZHO': ('--', '#006f62')})
        if year == 2024:
            data_pilot_color_different = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#5858fc'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#fcb25d'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#ff5959'),   
                                        'TSU': ('-', '#2b4562'),   'LAW': ('-', '#4a6685'),   'RIC': ('--', '#4a6685'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#FE86BC'),   'DOO': ('--', '#fca4cc'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00A0DD'),   'COL': ('--', '#00A0DD'),
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#f7e6e6'),   'BEA': ('--', '#f7e6e6'),
                                        'BOT': ('-', '#00E701'),   'ZHO': ('-', '#6df76d')})      
        if year == 2023:
            data_pilot_color_different = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#5858fc'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#fcb25d'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#ff5959'),   
                                        'TSU': ('-', '#2b4562'),   'RIC': ('-', '#4a6685'),   'DEV': ('--', '#4a6685'), 'LAW': ('--', '#4a6685'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#FE86BC'),  
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00A0DD'),  
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#f7e6e6'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#800000')})      
        if year == 2022:
            data_pilot_color_different = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#5858fc'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#fcb25d'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#ff5959'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#4a6685'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#FE86BC'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   'HUL': ('-', '#029c8a'),
                                        'ALB': ('-', '#00c5dd'),   'LAT': ('-', '#00A0DD'),   'DEV': ('-', '#00A0DD'),
                                        'MAG': ('-', '#ffffff'),   'MSC': ('-', '#f7e6e6'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#800000')})       
        if year == 2021:
            data_pilot_color_different = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#5858fc'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#fcb25d'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#ff5959'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#4a6685'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#FE86BC'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00A0DD'),   
                                        'MSC': ('-', '#ffffff'),   'MAZ': ('-', '#f7e6e6'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#800000'),   'KUB': ('-', '#800000')})     
        if year == 2020:
            data_pilot_color_different = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#5858fc'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#fcb25d'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#ff5959'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#4a6685'),
                                        'OCO': ('-', '#fde910'),   'RIC': ('-', '#ffff66'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#FE86BC'),   'HUL': ('-', '#029c8a'),
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00A0DD'),   'AIT': ('-', '#800000'),
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#f7e6e6'),   'FIT': ('-', '#f7e6e6'),
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#800000')})    
        if year == 2019:
            data_pilot_color_different = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#5858fc'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#fcb25d'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#ff5959'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#4a6685'),
                                        'HUL': ('-', '#fde910'),   'RIC': ('-', '#ffff66'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#FE86BC'),   
                                        'RUS': ('-', '#00c5dd'),   'KUB': ('-', '#00A0DD'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#f7e6e6'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#800000')})
        if year == 2018:
            data_pilot_color_different = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'RIC': ('-', '#5858fc'),  
                                        'ALO': ('-', '#ff8700'),   'VAN': ('-', '#fcb25d'),  
                                        'RAI': ('-', '#dc0000'),   'VET': ('-', '#ff5959'),   
                                        'GAS': ('-', '#2b4562'),   'HAR': ('-', '#4a6685'),
                                        'HUL': ('-', '#fde910'),   'SAI': ('-', '#ffff66'),  
                                        'PER': ('-', '#fca4cc'),   'OCO': ('-', '#FE86BC'),   
                                        'STR': ('-', '#00c5dd'),   'SIR': ('-', '#00A0DD'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#f7e6e6'),  
                                        'LEC': ('-', '#5c0a0a'),   'ERI': ('-', '#800000')})
            

        comments_stint = []
        laps = session.laps.pick_accurate()
        track_status = session.laps[['LapNumber', 'TrackStatus']].dropna()
        colors = [data_pilot_color_different[driver][1] for driver in drivers]
        laps_dict = {driver: laps.pick_drivers(driver) for driver in drivers}

        # Adjust LapNumber to RaceLapNumber
        for driver in drivers:
            laps_dict[driver]['RaceLapNumber'] = laps_dict[driver]['LapNumber'] - 1

        # Mapping tire compound to colors
        tire_color_map = {'SOFT': 'red','MEDIUM': 'yellow','HARD': 'white','INTERMEDIATE': 'green','WET': 'blue', 'nan': 'white'}

        # Add a column for tire color in the laps data
        for driver in drivers:
            laps_dict[driver]['TireColor'] = laps_dict[driver]['Compound'].map(tire_color_map)

        # Create a function to format the lap times
        def format_lap_time(x, pos):
            minutes, seconds = divmod(x, 60)
            milliseconds = (seconds - int(seconds)) * 1000
            return f'{int(minutes):01}:{int(seconds):02}.{int(milliseconds):03}'

        def format_lap_time2(x):
            minutes, seconds = divmod(x, 60)
            milliseconds = (seconds - int(seconds)) * 1000
            return f'{int(minutes):01}:{int(seconds):02}.{int(milliseconds):03}'

        # Apply the formatter to the LapTime column
        for driver in drivers:
            laps_dict[driver]['LapTime_sec'] = laps_dict[driver]['LapTime'].dt.total_seconds()

        mean_dict = {driver: format_lap_time2((laps_dict[driver]['LapTime_sec']).mean()) for driver in drivers}

        plt.rcParams['figure.figsize'] = [12, 6]
        fig, ax = plt.subplots(1)
        fig.suptitle(f"{session.name.upper()} PACE {drivers[0]} - {drivers[1]}", size=18, verticalalignment='top', fontname='Verdana Pro', fontweight='bold')

        fig.text(0.045, 0.955, f'{grand_prix} GP ANALYSIS', fontsize=12, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center')
        ax.set_title('Powered by Marco Iurlandino', loc='right', size=10, verticalalignment='top', color='#D9D9D9') 

        
        for i, driver in enumerate(drivers):
            ax.plot(laps_dict[driver]['RaceLapNumber'], laps_dict[driver]['LapTime_sec'], label=driver, color=colors[i])

        # Add scatter points for tire colors
        for i, driver in enumerate(drivers):
            ax.scatter(laps_dict[driver]['RaceLapNumber'], laps_dict[driver]['LapTime_sec'], color=laps_dict[driver]['TireColor'], edgecolor=colors[i], zorder=5, s=20)

        # Add sections of SC or VSC
        min_lap = min([laps_dict[driver]['RaceLapNumber'].min() for driver in drivers])
        max_lap = max([laps_dict[driver]['RaceLapNumber'].max() for driver in drivers])
        sc_periods = []
        current_start = None
        for i, row in track_status.iterrows():
            if int(row['TrackStatus']) <= max_lap:
                status = int(row['TrackStatus'])
                lap = row['LapNumber']
                
                if status != 1:
                    if current_start is None:
                        current_start = lap
                else:
                    if current_start is not None:
                        sc_periods.append((current_start, lap - 1))
                        current_start = None

        if current_start is not None:
            sc_periods.append((current_start, track_status['LapNumber'].max()))

        #for start, end in sc_periods:
         #   ax.axvspan(start - 0.5, end + 0.5, color='orange', alpha=0.08)

        ax.set(ylabel='LAP TIME', xlabel='LAPS')
        legend_elements = []
        dict_plot = []
        for i, driver in enumerate(drivers):
            legend_elements.append(plt.Line2D([0], [0], color=colors[i], lw=2, label=f"{driver} ({mean_dict[driver]})"))

        sorted_mean_dict = sorted(dict_plot, key=lambda x: x['Mean'])
        sorted_mean_list = []
        sorted_mean_list_sec = []
        driver_mean = []
        for x in sorted_mean_dict:
            sorted_mean_list.append(x['Mean'])
            sorted_mean_list_sec.append(x['Mean_sec'])
            driver_mean.append(x['Driver'])
        colors_mean = [data_pilot_color_different[driver][1] for driver in driver_mean]

        lighten_colors_mean = lighten_color(colors_mean,40)

        sorted_deg_dict = sorted(dict_plot, key=lambda x: x['Deg'])
        sorted_deg_list = []
        driver_deg = []
        for x in sorted_deg_dict:
            sorted_deg_list.append(x['Deg'])
            driver_deg.append(x['Driver'])
        colors_deg = [data_pilot_color_different[driver][1] for driver in driver_deg]
        lighten_colors_deg = lighten_color(colors_deg,40)
        ax.legend(handles=legend_elements, loc='lower left')

        # Set the formatter for y-axis to show minutes:seconds.milliseconds
        ax.yaxis.set_major_formatter(FuncFormatter(format_lap_time))
        ax.xaxis.set_major_locator(MultipleLocator(2))

        ax.set_xlim(left=1, right=max_lap)
        ax.yaxis.grid(True, which='major', linestyle='', color='black', zorder=-1000)
        ax.xaxis.grid(True, which='major', linestyle='', color='black', zorder=-1000)
        ax.yaxis.grid(True, which='minor', linestyle='', color='black', zorder=-1000)
        ax.xaxis.grid(True, which='minor', linestyle='', color='black', zorder=-1000)

        fig.text(0.5, 0.5, f'IURLA F1', fontsize=22, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center', ha='center', alpha=0.4)
    

        '''if QUANTUM:
            imgquantum = mpimg.imread(f'C:/Users/Marcoiurla/OneDrive - Politecnico di Torino/Desktop/QUANTUM ANALYTICS/2025/quantum2.png')
            imagebox = OffsetImage(imgquantum, zoom=0.07, alpha=0.25)  # Modifica zoom se necessario
            ab = AnnotationBbox(imagebox, (0.50, 0.50), xycoords='figure fraction', frameon=False)
            fig.add_artist(ab)'''

        for N_STINT in range(1,4):
            try:
                laps_dict = {driver: laps.pick_drivers(driver).loc[laps.pick_drivers(driver)['Stint'] == N_STINT] for driver in drivers}
                for driver in drivers:
                    laps_dict[driver]['RaceLapNumber'] = laps_dict[driver]['LapNumber'] - 1
                tire_color_map = {'SOFT': 'red','MEDIUM': 'yellow','HARD': 'white','INTERMEDIATE': 'green','WET': 'blue', 'nan': 'grey'}
                compound_tire_color = {'red': 'SOFT', 'yellow': 'MEDIUM', 'white': 'HARD', 'green': 'INTERMEDIATE', 'blue': 'WET', 'grey': 'nan'}

                # Add a column for tire color in the laps data
                for driver in drivers:
                    laps_dict[driver]['TireColor'] = laps_dict[driver]['Compound'].map(tire_color_map)

                pit_exit_laps = {}
                for driver in drivers:
                    laps_dict[driver]['LapTime_sec'] = laps_dict[driver]['LapTime'].dt.total_seconds()
                    pit_exit_laps[driver] = laps[laps["PitInTime"].notna()]["LapNumber"].values

                mean_dict = {driver: format_lap_time2((laps_dict[driver]['LapTime_sec']).mean()) for driver in drivers}
                compund_dict = {driver: laps_dict[driver]['Compound'].values[0] for driver in drivers}

                degs = []
                dict_degs = {}
                for i, driver in enumerate(drivers):
                    # Fit a line of best fit (linear regression)
                    coefficients = np.polyfit(laps_dict[driver]['RaceLapNumber'], laps_dict[driver]['LapTime_sec'], 1)
                    slope = coefficients[0]  # The first element of coefficients is the slope
                    degs.append(slope)
                    dict_degs[driver] = slope

                min_lap = min([laps_dict[driver]['RaceLapNumber'].min() for driver in drivers])
                max_lap = max([laps_dict[driver]['RaceLapNumber'].max() for driver in drivers])
                

                def format_lap_time3(x):
                    minutes = int(x[0])*60
                    seconds = float(x[2:])
                    return minutes+seconds

                dict_plot = []
                for i, driver in enumerate(drivers):
                    if N_STINT != 0:
                        dict_plot.append({'Driver': driver, 'Mean': (mean_dict[driver]), 'Deg': dict_degs[driver], 'Compound': compund_dict[driver], 'Mean_sec': format_lap_time3(mean_dict[driver])})

                sorted_mean_dict = sorted(dict_plot, key=lambda x: x['Mean'])
                sorted_deg_dict = sorted(dict_plot, key=lambda x: x['Deg'])
                fastest_driver = sorted_mean_dict[0]
                lowest_deg_driver = sorted_deg_dict[0]

                def compare_mean(driver1, driver2):
                    delta = driver2['Mean_sec'] - driver1['Mean_sec']
                    options = [
                            f"In the {N_STINT} stint on {driver1['Compound']} compound, {driver1['Driver']} was faster than {driver2['Driver']} by {delta:.3f}s per lap.",
                            f"{driver1['Driver']} completed the {N_STINT} stint on the {driver1['Compound']} with an average pace {delta:.3f}s/lap quicker than {driver2['Driver']}.",
                            f"Using the {driver1['Compound']} in the {N_STINT} stint, {driver1['Driver']} averaged {driver1['Mean']}, which was {delta:.3f}s/lap faster than {driver2['Driver']}.",
                            f"{driver1['Driver']} had the upper hand over {driver2['Driver']} in the {N_STINT} stint on {driver1['Compound']}, lapping {delta:.3f}s quicker per lap.",
                            f"{driver1['Driver']} completed the {N_STINT} stint on the {driver1['Compound']} with an average pace of {driver1['Mean']}, {delta:.3f}s/lap better than {driver2['Driver']}.",
                            f"In the {N_STINT} stint with the {driver1['Compound']} compound, {driver1['Driver']} lapped on average {delta:.3f}s faster than {driver2['Driver']}.",
                            f"In the {N_STINT} stint, {driver2['Driver']} posted a worse average pace by {delta:.3f}s/lap compared to {driver1['Driver']} on {driver1['Compound']}.",
                            f"{driver1['Driver']} was quicker in the {N_STINT} stint on the {driver1['Compound']}, pulling away from {driver2['Driver']} by {delta:.3f}s per lap.",
                        ]

                    return random.choice(options)

                def compare_deg(driver1, driver2):
                    delta = driver2['Deg'] - driver1['Deg']
                    options = [
                            f"{driver1['Driver']} managed tyre wear better in the {N_STINT} stint on the {driver1['Compound']} compound, suffering {delta:.3f}s/lap less degradation than {driver2['Driver']}.",
                            f"In the {N_STINT} stint on the {driver1['Compound']}, {driver1['Driver']} showed {delta:.3f}s/lap less degradation than {driver2['Driver']}.",
                            f"{driver1['Driver']} was more consistent during the {N_STINT} stint (compound: {driver1['Compound']}), managing degradation better than {driver2['Driver']}.",
                            f"{driver2['Driver']} suffered more degradation than {driver1['Driver']} in the {N_STINT} stint on {driver1['Compound']}, losing {driver2['Deg']:.3f}s per lap.",
                            f"Better tyre management for {driver1['Driver']} in the {N_STINT} stint on {driver1['Compound']}, with {delta:.3f}s/lap less degradation than {driver2['Driver']}.",
                            f"In the {N_STINT} stint (compound: {driver1['Compound']}), {driver2['Driver']} degraded more than {driver1['Driver']}, with a degradation of {driver2['Deg']:.3f}s/lap.",
                            f"{driver1['Driver']} contained tyre degradation in the {N_STINT} stint on the {driver1['Compound']}, gaining ground on {driver2['Driver']}.",
                            f"{driver1['Driver']} had superior tyre management in the {N_STINT} stint (compound: {driver1['Compound']}), degrading {delta:.3f}s/lap less than {driver2['Driver']}.",
                        ]

                    if delta > 0.04:
                        return random.choice(options)
                    else: return ""
                
                comments_mean = compare_mean(sorted_mean_dict[0], sorted_mean_dict[1])
                comments_deg = compare_deg(sorted_deg_dict[0], sorted_deg_dict[1])
                comments_stint.append([comments_mean,comments_deg])

            except: pass


        return fig, comments_stint

    except Exception:
        logger.exception("Chart error")
        return None, None

# Plot 2: Lap time distribution
def plot_lap_time_distribution(session, grand_prix, year):
    try:
        fastf1.plotting.setup_mpl(color_scheme='fastf1', misc_mpl_mods=False)
        if year == 2026:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': "#47B44A", 'SAU': "#47B44A",
                        'Cadillac': '#4C4C4C'}

            dict_driver_team = {'ANT': 'Mercedes', 'RUS': 'Mercedes', 'VES': 'Mercedes',
                                'VER': 'Red Bull Racing', 'HAD': 'Red Bull Racing', 'MAX': 'Red Bull Racing', 'IWA': 'Red Bull Racing', 'TSU': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren', 'DUN': 'McLaren',
                                'LEC': 'Ferrari', 'HAM': 'Ferrari', 'GIO': 'Ferrari', 'BEG': 'Ferrari',
                                'LAW': 'RB', 'LIN': 'RB', 'LAW': 'Racing Bulls', 'HAD': 'Racing Bulls',
                                'GAS': 'Alpine', 'COL': 'Alpine', 'DOO': 'Alpine', 'HIR': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAI': 'Williams', 'BRO': 'Williams', 'MAR': 'Williams',
                                'OCO': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HIR': 'Haas F1 Team',
                                'HUL': 'Kick Sauber', 'BOR': 'Kick Sauber', 'ARO': 'Kick Sauber',
                                'PER': 'Cadillac', 'BOT': 'Cadillac'}
            data_pilot_color = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#00d2be'),           'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'HAD': ('-', '#0000FF'),   'IWA': ('--', '#5858fc'), 'TSU': ('--', '#5858fc'),
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#dc0000'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'LIN': ('-', '#2b4562'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00c5dd'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#ffffff'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', "#47B44A"),   'BOR': ('-', '#47B44A'),   'SHW': ('--', '#4C4C4C'), 'ZHO': ('--', '#006f62'), 'ARO': ('--', '#00E701'),
                                        'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})

            data_pilot_color_different = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#44fceb'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                                'VER': ('-', '#0000FF'),   'HAD': ('-', '#5858fc'),   'IWA': ('--', '#5858fc'), 'TSU': ('--','#5858fc'), 
                                                'NOR': ('-', '#ff8700'),   'PIA': ('-', '#fcb25d'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                                'LEC': ('-', '#dc0000'),   'HAM': ('-', '#ff5959'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                                'LAW': ('-', '#2b4562'),   'LIN': ('-', '#4a6685'),   'SAR': ('--', '#006f62'),
                                                'COL': ('-', '#fca4cc'),   'GAS': ('-', '#FE86BC'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                                'ALO': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   'DRU': ('--', '#006f62'),
                                                'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00A0DD'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                                'OCO': ('-', '#ffffff'),   'BEA': ('-', '#f7e6e6'),   'MAG': ('--', '#006f62'),
                                                'HUL': ('-', '#00E701'),   'BOR': ('-', '#6df76d'),   'SHW': ('--', '#00E701'), 'ARO': ('--', '#00E701'), 'ZHO': ('--', '#006f62'),
                                                'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})
            
        if year == 2025:
            data_pilot_color = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#00d2be'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'TSU': ('-', '#0000FF'),   'PER': ('--', '#006f62'), 'IWA': ('--', '#5858fc'), 'LIN': ('--', '#5858fc'), 
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#dc0000'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'HAD': ('-', '#2b4562'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00c5dd'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#ffffff'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', '#00E701'),   'BOR': ('-', '#00E701'),   'SHW': ('--', '#00E701'), 'ARO': ('--', '#00E701'), 'ZHO': ('--', '#006f62')})
        if year == 2024:
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'LAW': ('-', '#2b4562'),   'RIC': ('--', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00c5dd'),   'COL': ('--', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#ffffff'),   'BEA': ('--', '#ffffff'),
                                        'BOT': ('-', '#00E701'),   'ZHO': ('-', '#00E701')})      
        if year == 2023:
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'RIC': ('-', '#2b4562'),   'DEV': ('--', '#2b4562'), 'LAW': ('--', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),  
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#ffffff'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#5c0a0a')})      
        if year == 2022:
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#fca4cc'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'HUL': ('-', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   'DEV': ('-', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'MSC': ('-', '#ffffff'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#5c0a0a')})       
        if year == 2021:
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#fca4cc'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#006f62'),   
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   
                                        'MSC': ('-', '#ffffff'),   'MAZ': ('-', '#ffffff'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a'),   'KUB': ('-', '#5c0a0a')})     
        if year == 2020:
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#2b4562'),
                                        'OCO': ('-', '#fde910'),   'RIC': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#fca4cc'),   'HUL': ('-', '#fca4cc'),
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   'AIT': ('-', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),   'FIT': ('-', '#ffffff'),
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a')})    
        if year == 2019:
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#2b4562'),
                                        'HUL': ('-', '#fde910'),   'RIC': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#fca4cc'),   
                                        'RUS': ('-', '#00c5dd'),   'KUB': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a')})
        if year == 2018:
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'RIC': ('-', '#0000FF'),  
                                        'ALO': ('-', '#ff8700'),   'VAN': ('-', '#ff8700'),  
                                        'RAI': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'HAR': ('-', '#2b4562'),
                                        'HUL': ('-', '#fde910'),   'SAI': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'OCO': ('-', '#fca4cc'),   
                                        'STR': ('-', '#00c5dd'),   'SIR': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),  
                                        'LEC': ('-', '#5c0a0a'),   'ERI': ('-', '#5c0a0a')})
            

        # Get all the laps for the point finishers only. Filter out slow laps (yellow flag, VSC, pitstops etc.) as they distort the graph axis.
        point_finishers = session.results['DriverNumber'][:12]
        driver_laps = session.laps.pick_drivers(point_finishers).pick_wo_box().pick_accurate()

        # To plot the drivers by finishing order, we need to get their three-letter abbreviations in the finishing order.
        transformed_laps = driver_laps.copy()
        transformed_laps.loc[:, "LapTime(s)"] = driver_laps["LapTime"].dt.total_seconds()

        # order the team from the fastest (lowest median lap time) tp slower
        order = (
            transformed_laps[["Driver", "LapTime(s)"]]
            .groupby("Driver")
            .mean()["LapTime(s)"]
            .sort_values()
            .index)

        transformed_laps["Driver"] = pd.Categorical(
            transformed_laps["Driver"],
            categories=order,
            ordered=True)

        ordered_transformed_laps = transformed_laps.sort_values("Driver")
        driver_colors = [data_pilot_color[driver][1] for driver in order]

        # First create the violin plots to show the distributions. Then use the swarm plot to show the actual laptimes.
        fig, ax = plt.subplots(figsize=(13, 7))
        driver_laps["LapTime(s)"] = driver_laps["LapTime"].dt.total_seconds()

        sns.violinplot(data=ordered_transformed_laps,
                    x="Driver",
                    y="LapTime(s)",
                    hue="Driver",
                    inner=None,
                    density_norm="area",
                    order=order,
                    palette=driver_colors)

        tire_color_map = {'SOFT': 'red','MEDIUM': 'yellow','HARD': 'white','INTERMEDIATE': 'green','WET': 'blue', 'nan': 'white'}

        sns.swarmplot(data=ordered_transformed_laps,
                    x="Driver",
                    y="LapTime(s)",
                    order=order,
                    hue="Compound",
                    palette=tire_color_map,
                    linewidth=0,
                    size=4.8)

        lighten_colors = lighten_color(driver_colors,40)
        def format_lap_time(x, pos):
            minutes, seconds = divmod(x, 60)
            milliseconds = (seconds - int(seconds)) * 1000
            return f'{int(minutes):01}:{int(seconds):02}.{int(milliseconds):03}'
        
        # Make the plot more aesthetic
        ax.set_ylabel("LAP TIME\n", fontsize=12, fontname='Verdana Pro', fontweight='semibold')
        ax.set_xlabel("")
        ax.set_xticklabels(order, rotation=-15, fontsize=11, ha='center')
        for xtick, color, edge_color in zip(ax.get_xticklabels(), driver_colors, lighten_colors):
            xtick.set_color(edge_color)
            xtick.set_path_effects([PathEffects.withStroke(linewidth=2, foreground=color)])

        ax.yaxis.set_major_formatter(FuncFormatter(format_lap_time))

        plt.suptitle(f"{session.name.upper()} PACE", size=22, verticalalignment='top', fontname='Verdana Pro', fontweight='bold')

        fig.text(0.05, 0.95, f'{grand_prix} GP ANALYSIS', fontsize=15, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center')

        sns.despine(left=True, bottom=True)
        fig.text(0.5, 0.5, f'IURLA F1', fontsize=28, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center', ha='center', alpha=0.4)

        '''if QUANTUM:
            imgquantum = mpimg.imread(f'C:/Users/Marcoiurla/OneDrive - Politecnico di Torino/Desktop/QUANTUM ANALYTICS/2025/quantum2.png')
            imagebox = OffsetImage(imgquantum, zoom=0.1, alpha=0.3)  # Modifica zoom se necessario
            ab = AnnotationBbox(imagebox, (0.5, 0.5), xycoords='figure fraction', frameon=False)
            fig.add_artist(ab)'''

        return fig 
    except Exception:
        logger.exception("Chart error")
        return None
# Plot 3: Top 10 race pace
def plot_race_pace_top10(session, grand_prix, year):
    try:
        fastf1.plotting.setup_mpl(color_scheme='fastf1', misc_mpl_mods=False)
        if year == 2026:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': "#47B44A", 'SAU': "#47B44A",
                        'Cadillac': '#4C4C4C'}

            dict_driver_team = {'ANT': 'Mercedes', 'RUS': 'Mercedes', 'VES': 'Mercedes',
                                'VER': 'Red Bull Racing', 'HAD': 'Red Bull Racing', 'MAX': 'Red Bull Racing', 'IWA': 'Red Bull Racing', 'TSU': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren', 'DUN': 'McLaren',
                                'LEC': 'Ferrari', 'HAM': 'Ferrari', 'GIO': 'Ferrari', 'BEG': 'Ferrari',
                                'LAW': 'RB', 'LIN': 'RB', 'LAW': 'Racing Bulls', 'HAD': 'Racing Bulls',
                                'GAS': 'Alpine', 'COL': 'Alpine', 'DOO': 'Alpine', 'HIR': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAI': 'Williams', 'BRO': 'Williams', 'MAR': 'Williams',
                                'OCO': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HIR': 'Haas F1 Team',
                                'HUL': 'Kick Sauber', 'BOR': 'Kick Sauber', 'ARO': 'Kick Sauber',
                                'PER': 'Cadillac', 'BOT': 'Cadillac'}
            data_pilot_color = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#00d2be'),           'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'HAD': ('-', '#0000FF'),   'IWA': ('--', '#5858fc'), 'TSU': ('--', '#5858fc'),
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#dc0000'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'LIN': ('-', '#2b4562'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00c5dd'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#ffffff'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', "#47B44A"),   'BOR': ('-', '#47B44A'),   'SHW': ('--', '#4C4C4C'), 'ZHO': ('--', '#006f62'), 'ARO': ('--', '#00E701'),
                                        'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})

            data_pilot_color_different = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#44fceb'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                                'VER': ('-', '#0000FF'),   'HAD': ('-', '#5858fc'),   'IWA': ('--', '#5858fc'), 'TSU': ('--','#5858fc'), 
                                                'NOR': ('-', '#ff8700'),   'PIA': ('-', '#fcb25d'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                                'LEC': ('-', '#dc0000'),   'HAM': ('-', '#ff5959'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                                'LAW': ('-', '#2b4562'),   'LIN': ('-', '#4a6685'),   'SAR': ('--', '#006f62'),
                                                'COL': ('-', '#fca4cc'),   'GAS': ('-', '#FE86BC'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                                'ALO': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   'DRU': ('--', '#006f62'),
                                                'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00A0DD'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                                'OCO': ('-', '#ffffff'),   'BEA': ('-', '#f7e6e6'),   'MAG': ('--', '#006f62'),
                                                'HUL': ('-', '#00E701'),   'BOR': ('-', '#6df76d'),   'SHW': ('--', '#00E701'), 'ARO': ('--', '#00E701'), 'ZHO': ('--', '#006f62'),
                                                'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})
            
        if year == 2025:
            data_pilot_color = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#00d2be'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'TSU': ('-', '#0000FF'),   'PER': ('--', '#006f62'), 'IWA': ('--', '#5858fc'), 'LIN': ('--', '#5858fc'), 
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#dc0000'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'HAD': ('-', '#2b4562'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00c5dd'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#ffffff'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', '#00E701'),   'BOR': ('-', '#00E701'),   'SHW': ('--', '#00E701'), 'ARO': ('--', '#00E701'), 'ZHO': ('--', '#006f62')})
        if year == 2024:
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'LAW': ('-', '#2b4562'),   'RIC': ('--', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00c5dd'),   'COL': ('--', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#ffffff'),   'BEA': ('--', '#ffffff'),
                                        'BOT': ('-', '#00E701'),   'ZHO': ('-', '#00E701')})      
        if year == 2023:
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'RIC': ('-', '#2b4562'),   'DEV': ('--', '#2b4562'), 'LAW': ('--', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),  
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#ffffff'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#5c0a0a')})      
        if year == 2022:
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#fca4cc'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'HUL': ('-', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   'DEV': ('-', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'MSC': ('-', '#ffffff'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#5c0a0a')})       
        if year == 2021:
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#fca4cc'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#006f62'),   
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   
                                        'MSC': ('-', '#ffffff'),   'MAZ': ('-', '#ffffff'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a'),   'KUB': ('-', '#5c0a0a')})     
        if year == 2020:
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#2b4562'),
                                        'OCO': ('-', '#fde910'),   'RIC': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#fca4cc'),   'HUL': ('-', '#fca4cc'),
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   'AIT': ('-', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),   'FIT': ('-', '#ffffff'),
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a')})    
        if year == 2019:
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#2b4562'),
                                        'HUL': ('-', '#fde910'),   'RIC': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#fca4cc'),   
                                        'RUS': ('-', '#00c5dd'),   'KUB': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a')})
        if year == 2018:
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'RIC': ('-', '#0000FF'),  
                                        'ALO': ('-', '#ff8700'),   'VAN': ('-', '#ff8700'),  
                                        'RAI': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'HAR': ('-', '#2b4562'),
                                        'HUL': ('-', '#fde910'),   'SAI': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'OCO': ('-', '#fca4cc'),   
                                        'STR': ('-', '#00c5dd'),   'SIR': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),  
                                        'LEC': ('-', '#5c0a0a'),   'ERI': ('-', '#5c0a0a')})
            

        # Get all the laps for the point finishers only. Filter out slow laps (yellow flag, VSC, pitstops etc.) as they distort the graph axis.
        point_finishers = session.drivers
        driver_laps = session.laps.pick_drivers(point_finishers).pick_wo_box().pick_accurate()

        # To plot the drivers by finishing order, we need to get their three-letter abbreviations in the finishing order.
        transformed_laps = driver_laps.copy()
        transformed_laps.loc[:, "LapTime(s)"] = driver_laps["LapTime"].dt.total_seconds()

        race_pace = {}
        for driver in transformed_laps.iterrows():
            if driver[1]['Driver'] not in race_pace.keys() :
                race_pace[driver[1]['Driver']] = [driver[1]['LapTime(s)']]
            else:
                race_pace[driver[1]['Driver']].append(driver[1]['LapTime(s)'])

        mean_list = []
        drivers=[]
        for driver,list in race_pace.items():
            mean = statistics.mean(list)
            mean_list.append(mean)
            drivers.append(driver)

        #let's order form min to max
        mean_dict = {}
        i=0
        while i<len(mean_list):
            if mean_list[i] == min(mean_list):
                mean_dict[drivers[i]] = [mean_list[i], data_pilot_color[drivers[i]][1]]
                mean_list.pop(i)
                drivers.pop(i)
                i=0
            else:
                i+=1

        driver_list = []
        mean_list = []
        driver_colors = []
        for k,v in mean_dict.items():
            driver_list.append(k)
            mean_list.append(v[0])
            driver_colors.append(v[1])

        fastest_time = mean_list[0]
        formatted_times = []
        deltas = []
        for lap_time in mean_list:
            minutes = int(lap_time // 60)
            seconds = lap_time % 60
            formatted_time = f"{minutes}:{seconds:06.3f}"
            formatted_times.append(formatted_time)
            delta = lap_time - fastest_time
            deltas.append(f"(+{delta:.3f}s)" if delta > 0 else "(Fastest)")

        lighten_colors = lighten_color(driver_colors, 40)  

        # Now, we can plot all the data
        fig, ax = plt.subplots(figsize=(13,7))
        bar_container = ax.bar(driver_list[:10], mean_list[:10], color=driver_colors[:10], edgecolor=lighten_colors[:10], linewidth=2.5)
        ax.set_ylim(min(mean_list[:10])-1, max(mean_list[:10])+2)
        for i, (bar, time_str, delta) in enumerate(zip(bar_container, formatted_times, deltas)):
            ax.text(bar.get_x(), bar.get_height()+0.155, f"{time_str}\n{delta}", va='center', fontsize=10.5, fontname='Verdana Pro')
        plt.suptitle(f"MEAN {session.name.upper()} PACE", size=22, verticalalignment='top', fontname='Verdana Pro', fontweight='bold')

        fig.text(0.045, 0.955, f'{grand_prix} GP ANALYSIS', fontsize=15, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center')

        ax.set_title('Powered by Marco Iurlandino', loc='right', size=12, verticalalignment='top', color='#D9D9D9') 
        ax.set_xticks(driver_list[:10], minor=True)
        ax.set_yticks([])
        for xtick, color, edge_color in zip(ax.get_xticklabels(), driver_colors[:10], lighten_colors[:10]):
            xtick.set_color(edge_color)
            xtick.set_path_effects([PathEffects.withStroke(linewidth=2, foreground=color)])
        plt.xticks(rotation=-15, ha='center', fontsize=13)  
        ax.yaxis.grid(True, which='minor', linestyle='', color='black', zorder=-1000)
        plt.grid(False)

        '''if QUANTUM:
            imgquantum = mpimg.imread(f'C:/Users/Marcoiurla/OneDrive - Politecnico di Torino/Desktop/QUANTUM ANALYTICS/2025/quantum2.png')
            imagebox = OffsetImage(imgquantum, zoom=0.09, alpha=0.25)  # Modifica zoom se necessario
            ab = AnnotationBbox(imagebox, (0.50, 0.65), xycoords='figure fraction', frameon=False)
            fig.add_artist(ab)'''


        fig.text(0.5, 0.65, f'IURLA F1', fontsize=28, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center', ha='center', alpha=0.4)

        return fig
    except Exception:
        logger.exception("Chart error")
        return None

'''--------------------------------------------------------------------'''

'''QUALIFYING PLOTS'''

# Plot 1: Best Lap per Team in Qualifying
def plot_best_laps(session, grand_prix, year):
    try:
        fastf1.plotting.setup_mpl(mpl_timedelta_support=True, misc_mpl_mods=False, color_scheme='fastf1')
        if year == 2026:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': "#47B44A", 'SAU': "#47B44A",
                        'Cadillac': '#4C4C4C'}

            dict_driver_team = {'ANT': 'Mercedes', 'RUS': 'Mercedes', 'VES': 'Mercedes',
                                'VER': 'Red Bull Racing', 'HAD': 'Red Bull Racing', 'MAX': 'Red Bull Racing', 'IWA': 'Red Bull Racing', 'TSU': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren', 'DUN': 'McLaren',
                                'LEC': 'Ferrari', 'HAM': 'Ferrari', 'GIO': 'Ferrari', 'BEG': 'Ferrari',
                                'LAW': 'RB', 'LIN': 'RB', 'LAW': 'Racing Bulls', 'HAD': 'Racing Bulls',
                                'GAS': 'Alpine', 'COL': 'Alpine', 'DOO': 'Alpine', 'HIR': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAI': 'Williams', 'BRO': 'Williams', 'MAR': 'Williams',
                                'OCO': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HIR': 'Haas F1 Team',
                                'HUL': 'Kick Sauber', 'BOR': 'Kick Sauber', 'ARO': 'Kick Sauber',
                                'PER': 'Cadillac', 'BOT': 'Cadillac'}
            data_pilot_color = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#00d2be'),           'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'HAD': ('-', '#0000FF'),   'IWA': ('--', '#5858fc'), 'TSU': ('--', '#5858fc'),
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#dc0000'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'LIN': ('-', '#2b4562'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00c5dd'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#ffffff'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', "#47B44A"),   'BOR': ('-', '#47B44A'),   'SHW': ('--', '#4C4C4C'), 'ZHO': ('--', '#006f62'), 'ARO': ('--', '#00E701'),
                                        'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})

            data_pilot_color_different = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#44fceb'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                                'VER': ('-', '#0000FF'),   'HAD': ('-', '#5858fc'),   'IWA': ('--', '#5858fc'), 'TSU': ('--','#5858fc'), 
                                                'NOR': ('-', '#ff8700'),   'PIA': ('-', '#fcb25d'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                                'LEC': ('-', '#dc0000'),   'HAM': ('-', '#ff5959'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                                'LAW': ('-', '#2b4562'),   'LIN': ('-', '#4a6685'),   'SAR': ('--', '#006f62'),
                                                'COL': ('-', '#fca4cc'),   'GAS': ('-', '#FE86BC'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                                'ALO': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   'DRU': ('--', '#006f62'),
                                                'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00A0DD'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                                'OCO': ('-', '#ffffff'),   'BEA': ('-', '#f7e6e6'),   'MAG': ('--', '#006f62'),
                                                'HUL': ('-', '#00E701'),   'BOR': ('-', '#6df76d'),   'SHW': ('--', '#00E701'), 'ARO': ('--', '#00E701'), 'ZHO': ('--', '#006f62'),
                                                'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})
            
        if year == 2025:
            data_pilot_color = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#00d2be'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'TSU': ('-', '#0000FF'),   'PER': ('--', '#006f62'), 'IWA': ('--', '#5858fc'), 'LIN': ('--', '#5858fc'), 
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#dc0000'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'HAD': ('-', '#2b4562'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00c5dd'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#ffffff'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', '#00E701'),   'BOR': ('-', '#00E701'),   'SHW': ('--', '#00E701'), 'ARO': ('--', '#00E701'), 'ZHO': ('--', '#006f62')})
        if year == 2024:
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'LAW': ('-', '#2b4562'),   'RIC': ('--', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00c5dd'),   'COL': ('--', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#ffffff'),   'BEA': ('--', '#ffffff'),
                                        'BOT': ('-', '#00E701'),   'ZHO': ('-', '#00E701')})      
        if year == 2023:
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'RIC': ('-', '#2b4562'),   'DEV': ('--', '#2b4562'), 'LAW': ('--', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),  
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#ffffff'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#5c0a0a')})      
        if year == 2022:
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#fca4cc'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'HUL': ('-', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   'DEV': ('-', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'MSC': ('-', '#ffffff'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#5c0a0a')})       
        if year == 2021:
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#fca4cc'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#006f62'),   
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   
                                        'MSC': ('-', '#ffffff'),   'MAZ': ('-', '#ffffff'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a'),   'KUB': ('-', '#5c0a0a')})     
        if year == 2020:
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#2b4562'),
                                        'OCO': ('-', '#fde910'),   'RIC': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#fca4cc'),   'HUL': ('-', '#fca4cc'),
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   'AIT': ('-', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),   'FIT': ('-', '#ffffff'),
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a')})    
        if year == 2019:
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#2b4562'),
                                        'HUL': ('-', '#fde910'),   'RIC': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#fca4cc'),   
                                        'RUS': ('-', '#00c5dd'),   'KUB': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a')})
        if year == 2018:
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'RIC': ('-', '#0000FF'),  
                                        'ALO': ('-', '#ff8700'),   'VAN': ('-', '#ff8700'),  
                                        'RAI': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'HAR': ('-', '#2b4562'),
                                        'HUL': ('-', '#fde910'),   'SAI': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'OCO': ('-', '#fca4cc'),   
                                        'STR': ('-', '#00c5dd'),   'SIR': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),  
                                        'LEC': ('-', '#5c0a0a'),   'ERI': ('-', '#5c0a0a')})
            

        drivers = session.drivers
        list_fastest_laps = list()
        for drv in drivers:
            drvs_fastest_lap = session.laps.pick_drivers(drv).pick_fastest()
            if drvs_fastest_lap is not None:
                list_fastest_laps.append(drvs_fastest_lap)
        fastest_laps = Laps(list_fastest_laps).sort_values(by='LapTime').reset_index(drop=True)
        pole_lap = fastest_laps.pick_fastest()
        fastest_laps["LapTime(s)"] = fastest_laps["LapTime"].dt.total_seconds()
        fastest_laps['LapTimeDelta'] = fastest_laps['LapTime'] - pole_lap['LapTime']

        drivers_list = list()
        deltas = list()
        formatted_times = list()
        max=0
        for index, lap in fastest_laps.iterlaps():
            drivers_list.append(lap['Driver'])
            if len(str(lap['LapTimeDelta'])) < 16:
                delta = 'FASTEST'
            else:
                delta = '+'+str(lap['LapTimeDelta'])[14:19]+'s'
                if float(str(lap['LapTimeDelta'])[14:19])>max:
                    max=float(str(lap['LapTimeDelta'])[14:19])
            try:
                minutes = int(lap['LapTime(s)'] // 60)
                seconds = lap['LapTime(s)'] % 60
                formatted_time = f"{minutes}:{seconds:06.3f}"
                formatted_times.append(formatted_time)
                deltas.append(delta)
            except: pass

        driver_colors = [data_pilot_color[driver][1] for driver in drivers_list]
        edge_colors = lighten_color(driver_colors,40)
        max = max+1.5
        
        fig, ax = plt.subplots(figsize=(9, 7.5))
        bars = ax.barh(fastest_laps.index, fastest_laps['LapTimeDelta'].dt.total_seconds(), color=driver_colors, edgecolor=edge_colors, linewidth=1.5)
        for i, (bar, time_str, delta) in enumerate(zip(bars, formatted_times, deltas)):
            ax.text(bar.get_width()+0.05, bar.get_y() + bar.get_height() / 2, f"{time_str}  ({delta})", va='center', ha='left', fontsize=10, fontname='Verdana Pro')

        ax.set_xticks([])
        ax.set_yticks(fastest_laps.index)
        ax.set_yticklabels(fastest_laps['Driver'])
        ax.set_xlim(0, max)
        # show fastest at the top
        ax.invert_yaxis()
        for ytick, color, edge_color in zip(ax.get_yticklabels(), driver_colors, edge_colors):
            ytick.set_color(edge_color)
            ytick.set_path_effects([PathEffects.withStroke(linewidth=1, foreground=color)])

        ##############################################################################
        plt.suptitle(f"LAP TIMES {session.name.upper()}", size=16, verticalalignment='top', fontname='Verdana Pro', fontweight='bold')

        fig.text(0.03, 0.955, f'{grand_prix} GP ANALYSIS', fontsize=12, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center')

        ax.set_title('Powered by Marco Iurlandino', loc='right', size=11, verticalalignment='top', color='#D9D9D9') 

        '''if QUANTUM:
            imgquantum = mpimg.imread(f'C:/Users/Marcoiurla/OneDrive - Politecnico di Torino/Desktop/QUANTUM ANALYTICS/2025/quantum2.png')
            imagebox = OffsetImage(imgquantum, zoom=0.07, alpha=0.25)  # Modifica zoom se necessario
            ab = AnnotationBbox(imagebox, (0.5, 0.5), xycoords='figure fraction', frameon=False)
            fig.add_artist(ab)'''
        fig.text(0.5, 0.65, f'IURLA F1', fontsize=28, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center', ha='center', alpha=0.4)

        return fig
    except Exception:
        logger.exception("Chart error")
        return None


# Plot 2: Lap Time Comparison
def plot_lap_comparison(session, driver1, driver2, drivers, grand_prix, year, session_type):
    #try:
        fastf1.plotting.setup_mpl(color_scheme='fastf1', misc_mpl_mods=False)

        LIST_LEFT = {'AUSTRALIA': 0, 'CHINA': -1000, 'JAPAN': -60000, 'BAHRAIN': -200, 'SAUDI ARABIA': 5000, 'MIAMI': -4500, 'IMOLA': -7000, 'MONACO': -6500, 
                    'SPAIN': -4000, 'CANADA': 5000, 'AUSTRIA': 0, 'SILVERSTONE': 1000, 'BELGIUM': -9000, 'HUNGARY': 2000, 'NETHERLANDS': 0,'MONZA': 2000,'AZERBAIJAN': -8000,
                    'SINGAPORE': -2000, 'UNITED STATES': 0, 'MEXICO': -5000, 'BRAZIL': -5500, 'LAS VEGAS': 4500, 'QATAR': 0, 'ABU DHABI': 0} 
        NSTRAIGHTS = 6 #5
        NCORNERS = 10 #12

        if year == 2026:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': "#47B44A", 'SAU': "#47B44A",
                        'Cadillac': '#4C4C4C'}

            dict_driver_team = {'ANT': 'Mercedes', 'RUS': 'Mercedes', 'VES': 'Mercedes',
                                'VER': 'Red Bull Racing', 'HAD': 'Red Bull Racing', 'MAX': 'Red Bull Racing', 'IWA': 'Red Bull Racing', 'TSU': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren', 'DUN': 'McLaren',
                                'LEC': 'Ferrari', 'HAM': 'Ferrari', 'GIO': 'Ferrari', 'BEG': 'Ferrari',
                                'LAW': 'RB', 'LIN': 'RB', 'LAW': 'Racing Bulls', 'HAD': 'Racing Bulls',
                                'GAS': 'Alpine', 'COL': 'Alpine', 'DOO': 'Alpine', 'HIR': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAI': 'Williams', 'BRO': 'Williams', 'MAR': 'Williams',
                                'OCO': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HIR': 'Haas F1 Team',
                                'HUL': 'Kick Sauber', 'BOR': 'Kick Sauber', 'ARO': 'Kick Sauber',
                                'PER': 'Cadillac', 'BOT': 'Cadillac'}
            data_pilot_color = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#00d2be'),           'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'HAD': ('-', '#0000FF'),   'IWA': ('--', '#5858fc'), 'TSU': ('--', '#5858fc'),
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#dc0000'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'LIN': ('-', '#2b4562'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00c5dd'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#ffffff'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', "#47B44A"),   'BOR': ('-', '#47B44A'),   'SHW': ('--', '#4C4C4C'), 'ZHO': ('--', '#006f62'), 'ARO': ('--', '#00E701'),
                                        'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})

            data_pilot_color_different = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#44fceb'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                                'VER': ('-', '#0000FF'),   'HAD': ('-', '#5858fc'),   'IWA': ('--', '#5858fc'), 'TSU': ('--','#5858fc'), 
                                                'NOR': ('-', '#ff8700'),   'PIA': ('-', '#fcb25d'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                                'LEC': ('-', '#dc0000'),   'HAM': ('-', '#ff5959'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                                'LAW': ('-', '#2b4562'),   'LIN': ('-', '#4a6685'),   'SAR': ('--', '#006f62'),
                                                'COL': ('-', '#fca4cc'),   'GAS': ('-', '#FE86BC'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                                'ALO': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   'DRU': ('--', '#006f62'),
                                                'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00A0DD'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                                'OCO': ('-', '#ffffff'),   'BEA': ('-', '#f7e6e6'),   'MAG': ('--', '#006f62'),
                                                'HUL': ('-', '#00E701'),   'BOR': ('-', '#6df76d'),   'SHW': ('--', '#00E701'), 'ARO': ('--', '#00E701'), 'ZHO': ('--', '#006f62'),
                                                'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})
            
        if year == 2025:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#00E701', 'SAU': '#00E701'}

            dict_driver_team = {'ANT': 'Mercedes', 'RUS': 'Mercedes', 'BOT': 'Mercedes', 'VES': 'Mercedes',
                                'VER': 'Red Bull Racing', 'TSU': 'Red Bull Racing', 'MAX': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'IWA': 'Red Bull Racing', 'LIN': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren', 'DUN': 'McLaren',
                                'LEC': 'Ferrari', 'HAM': 'Ferrari', 'GIO': 'Ferrari', 'BEG': 'Ferrari',
                                'LAW': 'RB', 'HAD': 'RB', 'LAW': 'Racing Bulls', 'HAD': 'Racing Bulls',
                                'GAS': 'Alpine', 'COL': 'Alpine', 'DOO': 'Alpine', 'HIR': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAI': 'Williams', 'BRO': 'Williams', 'MAR': 'Williams',
                                'OCO': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HIR': 'Haas F1 Team',
                                'HUL': 'Kick Sauber', 'BOR': 'Kick Sauber', 'ARO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#00d2be'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'TSU': ('-', '#0000FF'),   'PER': ('--', '#006f62'), 'IWA': ('--', '#5858fc'), 'LIN': ('--', '#5858fc'),
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#dc0000'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'HAD': ('-', '#2b4562'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00c5dd'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#ffffff'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', '#00E701'),   'BOR': ('-', '#00E701'),   'SHW': ('--', '#00E701'), 'ZHO': ('--', '#006f62'), 'ARO': ('--', '#00E701')})
        if year == 2024:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#00E701', 'SAU': '#00E701'}

            dict_driver_team = {'HAM': 'Mercedes', 'RUS': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'LAW': 'RB', 'TSU': 'RB', 'RIC': 'RB',
                                'GAS': 'Alpine', 'OCO': 'Alpine', 'DOO': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAR': 'Williams', 'COL': 'Williams',
                                'MAG': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HUL': 'Haas F1 Team',
                                'BOT': 'Kick Sauber', 'ZHO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'LAW': ('-', '#2b4562'),   'RIC': ('--', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00c5dd'),   'COL': ('--', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#ffffff'),   'BEA': ('--', '#ffffff'),
                                        'BOT': ('-', '#00E701'),   'ZHO': ('-', '#00E701')})  
        if year == 2023:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'RUS': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'LAW': 'RB', 'TSU': 'RB', 'RIC': 'RB', 'DEV': 'RB',
                                'GAS': 'Alpine', 'OCO': 'Alpine', 'DOO': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin',
                                'ALB': 'Williams', 'SAR': 'Williams',
                                'MAG': 'Haas F1 Team', 'HUL': 'Haas F1 Team',
                                'BOT': 'Kick Sauber', 'ZHO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'RIC': ('-', '#2b4562'),   'DEV': ('--', '#2b4562'), 'LAW': ('--', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),  
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#ffffff'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#5c0a0a')})  
        if year == 2022:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'RUS': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'RIC': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'GAS': 'RB', 'TSU': 'RB', 
                                'ALO': 'Alpine', 'OCO': 'Alpine', 
                                'VET': 'Aston Martin', 'STR': 'Aston Martin', 'HUL': 'Aston Martin',
                                'ALB': 'Williams', 'LAT': 'Williams', 'DEV': 'Williams',
                                'MAG': 'Haas F1 Team', 'MSC': 'Haas F1 Team',
                                'BOT': 'Kick Sauber', 'ZHO': 'Kick Sauber'} 
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#fca4cc'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'HUL': ('-', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   'DEV': ('-', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'MSC': ('-', '#ffffff'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#5c0a0a')})  
        if year == 2021:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'RIC': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'GAS': 'RB', 'TSU': 'RB', 
                                'ALO': 'Alpine', 'OCO': 'Alpine', 
                                'VET': 'Aston Martin', 'STR': 'Aston Martin',
                                'RUS': 'Williams', 'LAT': 'Williams',
                                'MAZ': 'Haas F1 Team', 'MSC': 'Haas F1 Team',
                                'RAI': 'Kick Sauber', 'GIO': 'Kick Sauber', 'KUB': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#fca4cc'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#006f62'),   
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   
                                        'MSC': ('-', '#ffffff'),   'MAZ': ('-', '#ffffff'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a'),   'KUB': ('-', '#5c0a0a')})  
        if year == 2020:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#fde910', 'ALP': '#fde910', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#fca4cc', 'AST': '#fca4cc',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'ALB': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'SAI': 'McLaren',
                                'LEC': 'Ferrari', 'VET': 'Ferrari', 
                                'GAS': 'RB', 'KVY': 'RB', 
                                'RIC': 'Alpine', 'OCO': 'Alpine', 
                                'PER': 'Aston Martin', 'STR': 'Aston Martin', 'HUL': 'Aston Martin',
                                'RUS': 'Williams', 'LAT': 'Williams', 'AIT': 'Williams',
                                'MAG': 'Haas F1 Team', 'GRO': 'Haas F1 Team', 'FIT': 'Haas F1 Team',
                                'RAI': 'Kick Sauber', 'GIO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#2b4562'),
                                        'OCO': ('-', '#fde910'),   'RIC': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#fca4cc'),   'HUL': ('-', '#fca4cc'),
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   'AIT': ('-', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),   'FIT': ('-', '#ffffff'),
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a')})    
        if year == 2019:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#fde910', 'ALP': '#fde910', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#fca4cc', 'AST': '#fca4cc',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'ALB': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'SAI': 'McLaren',
                                'LEC': 'Ferrari', 'VET': 'Ferrari', 
                                'GAS': 'RB', 'KVY': 'RB', 
                                'RIC': 'Alpine', 'HUL': 'Alpine', 
                                'PER': 'Aston Martin', 'STR': 'Aston Martin',
                                'RUS': 'Williams', 'KUB': 'Williams',
                                'MAG': 'Haas F1 Team', 'GRO': 'Haas F1 Team',
                                'RAI': 'Kick Sauber', 'GIO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#2b4562'),
                                        'HUL': ('-', '#fde910'),   'RIC': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#fca4cc'),   
                                        'RUS': ('-', '#00c5dd'),   'KUB': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a')})
        if year == 2018:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#fde910', 'ALP': '#fde910', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#fca4cc', 'AST': '#fca4cc',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'RIC': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'ALO': 'McLaren', 'VAN': 'McLaren',
                                'RAI': 'Ferrari', 'VET': 'Ferrari', 
                                'GAS': 'RB', 'HAR': 'RB', 
                                'SAI': 'Alpine', 'HUL': 'Alpine', 
                                'PER': 'Aston Martin', 'OCO': 'Aston Martin',
                                'STR': 'Williams', 'SIR': 'Williams',
                                'MAG': 'Haas F1 Team', 'GRO': 'Haas F1 Team',
                                'LEC': 'Kick Sauber', 'ERI': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'RIC': ('-', '#0000FF'),  
                                        'ALO': ('-', '#ff8700'),   'VAN': ('-', '#ff8700'),  
                                        'RAI': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'HAR': ('-', '#2b4562'),
                                        'HUL': ('-', '#fde910'),   'SAI': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'OCO': ('-', '#fca4cc'),   
                                        'STR': ('-', '#00c5dd'),   'SIR': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),  
                                        'LEC': ('-', '#5c0a0a'),   'ERI': ('-', '#5c0a0a')})


        if dict_driver_team[driver1] == 'Red Bull Racing':
            color1 = data_teams_color['HAA']
        else:
            color1 = data_teams_color[dict_driver_team[driver1]]

        if dict_driver_team[driver2] == 'Red Bull Racing':
            color2 = data_teams_color['HAA']
        else:
            color2 = data_teams_color[dict_driver_team[driver2]]

        if dict_driver_team[driver1] == dict_driver_team[driver2]:
            if dict_driver_team[driver1] != 'Red Bull Racing' and dict_driver_team[driver1] != 'Haas F1 Team':
                color1 = data_teams_color[dict_driver_team[driver1]]
                color2 = data_teams_color['HAA']
            elif dict_driver_team[driver1] == 'Red Bull Racing':
                color1 = data_teams_color['WIL']
                color2 = data_teams_color['HAA']
            elif dict_driver_team[driver1] == 'Haas F1 Team':
                color1 = data_teams_color['HAA']
                color2 = '#808080'

        colors = [color1, color2]  # FIRST for DRIVER1, SECOND for DRIVER2
        cmap = ListedColormap(colors)
        line_width = 1.5
        label_size = 15
        LEFT = LIST_LEFT.get(grand_prix, 0) #vegas: -4500 qatar/abudhabi:-400
        DIST_CORNERS = 500 #LIST_DIST_CORNERS[int(SAVE_CART[:2])-1] #vegas: 500 qatar: 600 
        SIZE_GAP = 9.5 #LIST_SIZE_GAP[int(SAVE_CART[:2])-1] # DEFAULT 9.5 #vegas:8 qatar:6

        #for all drivers get the data and telemetry
        list_telemetry=[]
        list_legend=[]
        lap_list_for_delta=[]#only used if compare 2 drivers
        list_compounds = []
        list_sectors=[]

        i=0
        for driver in drivers:
            laps = session.laps.pick_accurate()
            laps['RaceLapNumber'] = laps['LapNumber']
            #legend_tempo=str(driver)+' '+f'{YEARS[i]}'+'\n'
            # Get laps of the drivers
            tempo_driver_laps=laps.pick_drivers(driver)

            # Get telemetry from fastest laps
            tempo_selected_lap = tempo_driver_laps.pick_fastest()
            if tempo_selected_lap is None:
                st.error(f"No laps completed for **{driver}** in {session.name}. Cannot display lap comparison.")
                return
            if tempo_selected_lap['Compound'] == 'INTERMEDIATE':
                legend_tempo=(strftimedelta(tempo_selected_lap['LapTime'], '%m:%s.%ms'))[1:]
                list_compounds.append('INTER')
            else:
                legend_tempo=(strftimedelta(tempo_selected_lap['LapTime'], '%m:%s.%ms'))[1:]
                list_compounds.append(tempo_selected_lap['Compound'])

            sector1 = (str(tempo_selected_lap['Sector1Time'])[13:19])
            sector2 = (str(tempo_selected_lap['Sector2Time'])[13:19])
            sector3 = (str(tempo_selected_lap['Sector3Time'])[13:19])

            list_sectors.append([sector1,sector2,sector3])
            lap_list_for_delta.append(tempo_selected_lap)
            list_legend.append(legend_tempo)
            list_telemetry.append(tempo_selected_lap.get_car_data().add_distance())
            
            i+=1

        #Prepare plot
        if len(drivers)==2:
            fig = plt.figure(figsize=(16, 7.5), dpi=300)
            fig_shape=(11,4)
            ax=[0,0,0,0,0,0]
            ax[0] = plt.subplot2grid(fig_shape, (0,0), colspan=3, rowspan=5) # Speed
            ax[1] = plt.subplot2grid(fig_shape, (5,0), colspan=3, rowspan=2) # Throttle
            ax[2] = plt.subplot2grid(fig_shape, (7,0), colspan=3)            # Brake
            ax[3] = plt.subplot2grid(fig_shape, (8,0), colspan=3, rowspan=2) # RPM
            ax[4] = plt.subplot2grid(fig_shape, (10,0), colspan=3)           # Delta
            ax[5] = plt.subplot2grid(fig_shape, (0,3), colspan=1, rowspan=5) # Map

            #plot delta beetween the 2 drivers
            delta_time, ref_tel, compare_tel = _delta_time(lap_list_for_delta[0], lap_list_for_delta[1])
            sec12 = ref_tel['Distance'].iloc[np.argmin(abs(ref_tel['SessionTime'] - lap_list_for_delta[0]['Sector1SessionTime']))]
            sec23 = ref_tel['Distance'].iloc[np.argmin(abs(ref_tel['SessionTime'] - lap_list_for_delta[0]['Sector2SessionTime']))]
            for i in range(0,5):
                ax[i].axvline(x=sec12, linewidth=1, color='yellow', alpha = 1)
                ax[i].axvline(x=sec23, linewidth=1, color='yellow', alpha = 1)
            ax[4].plot(ref_tel['Distance'], delta_time, '-', color=colors[1], linewidth=line_width)
            ax[4].axhline(y=0, linestyle='-', color=colors[0], linewidth=line_width)
            ax[4].set_ylabel('DELTA', fontsize=12, fontname='Verdana Pro', fontweight='semibold')
            ax[4].set_xlim([-5,max(list_telemetry[0]['Distance'])+50])
            ax[4].xaxis.set_visible(False)
            
            fig.text(0.98, 0.955, 'Powered by Marco Iurlandino', fontsize=11.5, ha='right', color='#D9D9D9', verticalalignment='center')

        fig.suptitle(f"TELEMETRY COMPARISON {session.name.upper()} {driver1} vs {driver2}", fontsize=17, verticalalignment='top', fontname='Verdana Pro', fontweight='bold')


        v_min = 10000
        v_max = 0
        #Plot all telemetry data for each driver
        for i in range(len(drivers)):
            v_max = 0
            linestyle,color=data_pilot_color[drivers[i]]
            label=drivers[i]+" "+"insert time"
            ax[0].plot(list_telemetry[i]['Distance'], list_telemetry[i]['Speed'], linestyle=linestyle, color=colors[i], linewidth=line_width)
            ax[1].plot(list_telemetry[i]['Distance'], list_telemetry[i]['Throttle'], linestyle=linestyle, color=colors[i], linewidth=line_width)
            ax[2].plot(list_telemetry[i]['Distance'], list_telemetry[i]['Brake'],linestyle=linestyle, color=colors[i], linewidth=line_width)
            ax[3].plot(list_telemetry[i]['Distance'], list_telemetry[i]['RPM'],linestyle=linestyle, color=colors[i], linewidth=line_width)            
            if list_telemetry[i]['Speed'].min() < v_min:
                v_min = list_telemetry[i]['Speed'].min()
            if list_telemetry[i]['Speed'].max() > v_max:
                v_max = list_telemetry[i]['Speed'].max()
            list_legend[i] += f'\nTOP SPEED: {v_max:.0f} km/h'

        """
        Plot Map on ax[-1]
        """ 
        def generate_telemetry_for_map_plot_fastest_lap(drivers, laps):
            # Get rid of some pandas warnings that are not relevant for us at the moment
            pd.options.mode.chained_assignment = None
            telemetry = pd.DataFrame()
            # Telemetry can only be retrieved driver-by-driver
            i=0
            for driver in drivers:
                laps = session.laps.pick_accurate()
                driver_lap=laps.pick_drivers(driver).pick_fastest()
                driver_telemetry = driver_lap.get_telemetry().add_distance()
                driver_telemetry['Driver'] = driver
                #driver_telemetry['Lap'] = driver_lap['RaceLapNumber']
                driver_telemetry['Compound'] = driver_lap['Compound']
                telemetry = pd.concat([telemetry, driver_telemetry], ignore_index=True) 
                i+=1
            # Only keep required columns
            telemetry = telemetry[['Distance', 'Speed','Driver', 'X','Y']]
            num_minisectors = 25
            total_distance = max(telemetry['Distance'])
            # Generate equally sized mini-sectors 
            minisector_length = total_distance / num_minisectors
            minisectors = [0]
            for i in range(0, (num_minisectors - 1)):
                minisectors.append(minisector_length * (i + 1))  
            # Assign minisector to every row in the telemetry data
            telemetry['Minisector'] =  telemetry['Distance'].apply(lambda z: (minisectors.index(min(minisectors, key=lambda x: abs(x-z)))+1))
            # Calculate mean speed for each drivers by mini-sector
            average_speed = telemetry.groupby([ 'Minisector', 'Driver'])['Speed'].mean().reset_index()
            # Select the driver with the highest average speed
            fastest_drivers = average_speed.loc[average_speed.groupby([ 'Minisector'])['Speed'].idxmax()]
            # Get rid of the speed column and rename the driver column
            fastest_drivers = fastest_drivers[[ 'Minisector', 'Driver']].rename(columns={'Driver': 'Fastest_driver'})
            # Join the fastest driver per minisector with the full telemetry
            telemetry = telemetry.merge(fastest_drivers, on=['Minisector'])
            # Order the data by distance to make matploblib does not get confused
            telemetry = telemetry.sort_values(by=['Distance'])
            # Assign integer value to the driver because that's what matplotlib wants
            for i in range(len(drivers)):
                telemetry.loc[telemetry['Fastest_driver'] == drivers[i], 'Fastest_driver_int'] = i+1  
            return telemetry

        circuit_info = session.get_circuit_info()
        #plot the race with all the minisector     
        def generate_minisector_plot(ax, label_size, telemetry, details=True):
            y = np.array(telemetry['X'].values)
            x = np.array(telemetry['Y'].values)-LEFT

            points = np.array([x, y]).T.reshape(-1, 1, 2)
            segments = np.concatenate([points[:-1], points[1:]], axis=1)
            driver = telemetry['Fastest_driver_int'].to_numpy().astype(float)

            #need to change color_map_plt for cleaner look
            lc_comp = LineCollection(segments, norm=plt.Normalize(1, cmap.N+1), cmap=cmap)
            lc_comp.set_array(driver)
            lc_comp.set_linewidth(4)

            ax[-1] = plt.gca().add_collection(lc_comp)
            plt.axis('equal')
          
            # Ottieni i limiti attuali
            #x_min, x_max = plt.xlim()
            #y_min, y_max = plt.ylim()
            
            # Aggiungi margini (zoom out)
            #margin = 0.05  # 5% margine
            #x_range = x_max - x_min
            #y_range = y_max - y_min
            
            #plt.xlim(x_min - margin * x_range, x_max + margin * x_range)
            #plt.ylim(y_min - margin * y_range, y_max + margin * y_range)

            #plt.xlabel('\nLap fastest minisectors comparison', fontsize=25)
            plt.tick_params(labelleft=False, left=False, labelbottom=False, bottom=False)
            plt.gca().invert_yaxis()
            
            if details:
                # Find the coordinates of the start/finish line
                start_finish_line = telemetry.loc[telemetry['Distance'] == 0, ['X', 'Y']].iloc[0]
                for  _, corner in circuit_info.corners.iterrows():
                    if corner['Letter'] == '':
                        y_coord = corner['X']
                        x_coord = corner['Y']-LEFT
                        offset_vector = [DIST_CORNERS, 0]
                        offset_angle = corner['Angle'] / 180 * np.pi
                        # Rotate the offset vector so that it points sideways from the track.
                        offset_y, offset_x = rotate(offset_vector, angle=offset_angle)

                        corner_number = corner['Number']
                        plt.text(x_coord+offset_x, y_coord+offset_y, str(corner_number), fontsize=8.5, fontweight='semibold', color='white', ha='center', va='center', bbox=dict(facecolor='black', alpha=0))
                # Carica l'immagine della bandiera a scacchi
                flag_image = load_image('flag')

                # Aggiungi l'immagine della bandiera a scacchi alla mappa
                imagebox_flag = OffsetImage(flag_image, zoom=0.02)  # Regola il valore di zoom per adattare la dimensione dell'immagine
                ab_flag = AnnotationBbox(imagebox_flag, (start_finish_line['Y']-LEFT, start_finish_line['X']), frameon=False, zorder=10)
                plt.gca().add_artist(ab_flag)

        telemetry = generate_telemetry_for_map_plot_fastest_lap(drivers, laps)
        generate_minisector_plot(ax,label_size, telemetry, details=True)

        circuit_info = session.get_circuit_info()
        """
        Add legend, titles etc.
        """  
        # Set all labels
        ax[0].set_ylabel('SPEED', fontsize=12, fontname='Verdana Pro', fontweight='semibold')
        ax[0].set_ylim([v_min - 30, v_max + 20])
        for _, corner in circuit_info.corners.iterrows():
                    if corner['Letter'] == '':
                        txt = f"{corner['Number']}"
                        ax[0].text(corner['Distance'], v_min-17, txt,
                                va='center_baseline', ha='center', size=9.0, fontweight='semibold')
                        ax[0].axvline(x=corner['Distance'], linewidth=0.25, color='white', alpha = 0.9)
                        ax[1].axvline(x=corner['Distance'], linewidth=0.25, color='white', alpha = 0.9)
                        ax[2].axvline(x=corner['Distance'], linewidth=0.25, color='white', alpha = 0.9)
                        ax[3].axvline(x=corner['Distance'], linewidth=0.25, color='white', alpha = 0.9)
                        ax[4].axvline(x=corner['Distance'], linewidth=0.25, color='white', alpha = 0.9)
        ax[0].xaxis.grid(True, which='major', linestyle='', color='black', zorder=-1000)
        ax[0].xaxis.set_visible(False)

        ax[1].set_ylabel('THROTTLE %', fontsize=10, fontname='Verdana Pro', fontweight='semibold')
        ax[1].set_ylim([-1,101])
        ax[1].xaxis.grid(True, which='major', linestyle='', color='black', zorder=-1000)
        ax[1].xaxis.set_visible(False)

        ax[2].set_ylabel('BRAKE\n\n', fontsize=11, fontname='Verdana Pro', fontweight='semibold')
        ax[2].set_ylim([-0.1,1.1])
        ax[2].yaxis.grid(True, which='major', linestyle='', color='black', zorder=-1000)
        ax[2].xaxis.grid(True, which='major', linestyle='', color='black', zorder=-1000)
        ax[2].xaxis.set_visible(False)
        ax[2].set_yticks([])

        ax[3].set_ylabel('RPM\n\n', fontsize=12, fontname='Verdana Pro', fontweight='semibold')
        ax[3].xaxis.grid(True, which='major', linestyle='', color='black', zorder=-1000)
        ax[3].xaxis.set_visible(False)
        ax[3].set_yticks([])

        ax[4].set_xlabel('Distance [m]', fontsize=12.5)

        ax[0].set_xlim([-5,max(list_telemetry[0]['Distance'])+50])
        ax[1].set_xlim([-5,max(list_telemetry[0]['Distance'])+50])
        ax[2].set_xlim([-5,max(list_telemetry[0]['Distance'])+50])
        ax[3].set_xlim([-5,max(list_telemetry[0]['Distance'])+50])
        ax[4].set_xlim([-5,max(list_telemetry[0]['Distance'])+50])

        for i in ax[0:5]:
            i.grid()
            
        # Now we try to detect where straight are by reading the telemetry of all cars
        def find_straight(tel):
            straights = []
            tel.reset_index()
            straight_cnt = 1
            in_straight = False
            start, end = None, None

            for _, row in tel.iterrows():
                if (row['CurrentAction'] == 'Full Throttle') and not in_straight:
                    in_straight = True
                    s = int(row['Distance'])
                    if not start or start > s:
                        start = s

                if (row['CurrentAction'] == 'Cornering') and in_straight:
                    in_straight = False
                    straight_cnt += 1
                    if (int(row['Distance']) - start)>150:
                        straights.append((start, int(row['Distance'])))
                    start = None
            return straights

        straights_by_car = []
        # Decorate telemetry with driver action
        for tel in list_telemetry:
            tel.loc[tel['Brake'] > 0, 'CurrentAction'] = 'Cornering'
            tel.loc[tel['Throttle'] > 90, 'CurrentAction'] = 'Full Throttle'
            tel.loc[(tel['Brake'] == 0) & (tel['Throttle'] < 90), 'CurrentAction'] = 'Cornering'

            # find straights for lap
            straights_by_car.append(find_straight(tel))


        def overlap(og, straight):
            (start1, end1) = og
            (start2, end2) = straight
            return end1 >= start2 and end2 >= start1

        # different telemetries could have a different set of straights
        # we put them all together, remove duplicates and then extend a straight
        # if different cars create overlapping straights.
        def merge_straights(straights_by_car):
            c = sorted(set(it.chain(*straights_by_car)))
            newc = []
            singles = []

            i = 0
            while i < len(c):
                # somehow in saudi arabia this is needed to remove something bad from the data
                if c[i] == (612, 619):
                    i += 1
                    continue
                if singles == []:
                    singles.append(c[i])
                    i += 1
                    continue

                if any(overlap(s, c[i]) for s in singles):
                    singles.append(c[i])
                else:
                    corn = (min(s[0] for s in singles), max(s[1] for s in singles))
                    newc.append(corn)
                    singles = [c[i]]

                i += 1

            if singles:
                newc.append((min(s[0] for s in singles), max(s[1] for s in singles)))

            return newc

        straights = merge_straights(straights_by_car)

        # Now we try to detect where corners are by reading the telemetry of all cars
        def find_corners(tel):
            corners = []
            tel.reset_index()
            corner_cnt = 1
            in_corner = False
            start, end = None, None

            for _, row in tel.iterrows():
                if (row['CurrentAction'] == 'Cornering') and not in_corner:
                    in_corner = True
                    s = int(row['Distance'])
                    if not start or start > s:
                        start = s

                if (row['CurrentAction'] == 'Full Throttle') and in_corner:
                    in_corner = False
                    if int(row['Distance'])-start >=40:
                        corners.append((start, int(row['Distance'])))
                        corner_cnt += 1
                        start = None
                    else:
                        start = None
            return corners

        corners_by_car = []
        # Decorate telemetry with driver action
        for tel in list_telemetry:
            tel.loc[tel['Brake'] > 0, 'CurrentAction'] = 'Cornering'
            tel.loc[tel['Throttle'] > 90, 'CurrentAction'] = 'Full Throttle'
            tel.loc[(tel['Brake'] == 0) & (tel['Throttle'] < 90), 'CurrentAction'] = 'Cornering'

            # find corners for lap
            corners_by_car.append(find_corners(tel))


        def overlap(og, corner):
            (start1, end1) = og
            (start2, end2) = corner
            return end1 >= start2 and end2 >= start1

        # different telemetries could have a different set of corners
        # we put them all together, remove duplicates and then extend a corner
        # if different cars create overlapping corners.
        def merge_corners(corners_by_car):
            c2 = sorted(set(it.chain(*corners_by_car)))
            newc2 = []
            singles2 = []

            i = 0
            while i < len(c2):
                # somehow in saudi arabia this is needed to remove something bad from the data
                if c2[i] == (612, 619):
                    i += 1
                    continue
                if singles2 == []:
                    singles2.append(c2[i])
                    i += 1
                    continue

                if any(overlap(s, c2[i]) for s in singles2):
                    singles2.append(c2[i])
                else:
                    corn2 = (min(s[0] for s in singles2), max(s[1] for s in singles2))
                    newc2.append(corn2)
                    singles2 = [c2[i]]

                i += 1

            if singles2:
                newc2.append((min(s[0] for s in singles2), max(s[1] for s in singles2)))

            return newc2

        corners = merge_corners(corners_by_car)
        straights.append([corners[-1][1],track_length(session, grand_prix)-100])
        def mini_pro(stream):
            # Ensure that all samples are interpolated
            dstream_start = stream[1] - stream[0]
            dstream_end = stream[-1] - stream[-2]
            return np.concatenate([[stream[0] - dstream_start], stream, [stream[-1] + dstream_end]])

        all_tels = []
        for tel in list_telemetry:
            all_tels.extend(tel['Distance'].tolist())
        distances = np.array(sorted(set(all_tels)))
        fully_interpolated_laps = []
        for i, ref in enumerate(list_telemetry):
            ltime = mini_pro(ref['Time'].dt.total_seconds().to_numpy())
            ldistance = mini_pro(ref['Distance'].to_numpy())
            lap_time = np.interp(distances, ldistance, ltime)

            fully_interpolated_laps.append(lap_time)

        # Now calculate the speeds by straight as well as the pos of the straight
        # it also calculates the time, but that isn't displayed because it's broken
        speeds_by_straight = []
        straights_deltas = []
        for straight in straights:
            speed_by_driver = []
            time = 0
            try:
                for tel, interp_lap in zip(list_telemetry, fully_interpolated_laps):
                    straight_speeds = tel['Speed'].loc[
                            (tel['Distance'] >= straight[0]) & (tel['Distance'] <= straight[1])]
                    straight_time_min = interp_lap[distances.searchsorted(straight[0])]
                    straight_time_max = interp_lap[distances.searchsorted(straight[1])]
                    if (straight_time_max-straight_time_min)>time:
                        time = (straight_time_max-straight_time_min)-time
                    else:
                        time = (straight_time_max-straight_time_min)-time
                    speed_by_driver.append(straight_speeds.max())
                speeds_by_straight.append(speed_by_driver)
                straights_deltas.append(time)
            except: pass

        speeds_by_corner = []
        corners_deltas = []
        corners_new = []
        for corner in corners:
            try:
                speed_by_driver2 = []
                time = 0
                for tel, interp_lap in zip(list_telemetry, fully_interpolated_laps):
                    corner_speeds = tel['Speed'].loc[(tel['Distance'] >= corner[0]) & (tel['Distance'] <= corner[1])]

                    if not corner_speeds.empty:

                        min_speed_idx = corner_speeds.idxmin()  # indice della velocità minima
                        min_speed = corner_speeds.loc[min_speed_idx]
                        min_distance = tel['Distance'].loc[min_speed_idx]

                        distance_minus_200 = min_distance - 180
                        idx_minus_200 = (tel['Distance'] - distance_minus_200).abs().idxmin()
                        distance_plus_200 = min_distance + 155
                        idx_plus_200 = (tel['Distance'] - distance_plus_200).abs().idxmin()

                        time = delta_time[idx_plus_200] - delta_time[idx_minus_200]
                        speed_by_driver2.append(corner_speeds.min())
                    else: continue
                corners_new.append((min_distance-180,min_distance+155))
                speeds_by_corner.append(speed_by_driver2)
                corners_deltas.append(time)
            except:pass


        speeds_mean1= []
        for i in speeds_by_straight:
            try:
                speeds_mean1.append((i[0]+i[1])/2)
            except: pass
        speeds_mean1.sort(reverse=True)
        speeds_mean = speeds_mean1[:NSTRAIGHTS]

        corners_mean1=[]
        for x in speeds_by_corner:
            try:
                corners_mean1.append((x[0]+x[1])/2)
            except: pass
        corners_mean1.sort()
        corners_mean = corners_mean1[:NCORNERS]

        for straight, speed_by_driver in zip(straights, speeds_by_straight):
            try:
                if (speed_by_driver[0] + speed_by_driver[1]) / 2 in speeds_mean:
                    pos = straight[1]
                    sorted_data = sorted(zip(drivers, speed_by_driver, colors), key=lambda x: x[1], reverse=True)
                    max_speed = sorted_data[0][1] 
                    base_y = max_speed+16  
                    spacing = 14   
                    
                    for idx, (driver, driver_speed, color) in enumerate(sorted_data):
                        delta = max_speed - driver_speed
                        speed_text = "{:.0f}".format(driver_speed) if idx == 0 else ("+0" if delta == 0 else "-{:.0f}".format(delta))
                        ax[0].text(pos + 65, base_y - (idx * spacing), speed_text, 
                                fontsize=10, fontweight='semibold', color=color, 
                                verticalalignment='top', horizontalalignment='center')
            except: pass
                    

        for corner, speed_by_driver2 in zip(corners, speeds_by_corner):
            try:
                if (speed_by_driver2[0] + speed_by_driver2[1]) / 2 in corners_mean:
                    pos = (corner[0]+corner[1])/2
                    sorted_data = sorted(zip(drivers, speed_by_driver2, colors), key=lambda x: x[1], reverse=True)
                    max_speed = sorted_data[0][1]  # Velocità massima
                    base_y = max_speed +10  # Altezza fissa per il primo valore
                    spacing = 14   # Distanza fissa tra le scritte
                    
                    for idx, (driver, driver_speed, color) in enumerate(sorted_data):
                        delta = max_speed - driver_speed
                        speed_text = "{:.0f}".format(driver_speed) if idx == 0 else ("+0" if delta == 0 else "-{:.0f}".format(delta))
                        ax[0].text(pos - 100, base_y - (idx * spacing), speed_text, 
                                fontsize=10, fontweight='semibold', color=color, 
                                verticalalignment='top', horizontalalignment='center')
            except: pass

            #ax[4].axvspan(straight[0], straight[1], color=color, alpha=0.2)
        prev_corner=(-100,-100)
        used_corners = []
        for time_corner, corner in zip(corners_deltas, corners_new):
            if corner[0]-prev_corner[1] > 50:
                used_corners.append(corner)
                pos = statistics.mean(corner)
                if time_corner>0:
                    text = f' -{time_corner:.3f} '
                    color = colors[0]
                else:
                    text = f' {time_corner:.3f} '
                    color = colors[1]

                #ax[0].axvspan(corner[0], corner[1], color=color, alpha=ALPHA)
                ax[4].text(pos-100, min(delta_time)-0.03, text, fontsize=SIZE_GAP, fontweight= 'semibold', color=color, verticalalignment='top')
                '''ax[0].axvline(x=corner[0], linewidth=1, color='green', alpha = 1)
                ax[0].axvline(x=corner[1], linewidth=1, color='green', alpha = 1)
                ax[4].axvline(x=corner[0], linewidth=1, color='green', alpha = 1)
                ax[4].axvline(x=corner[1], linewidth=1, color='green', alpha = 1)'''
                prev_corner=corner
            #ax[4].axvspan(corner[0], corner[1], color=color, alpha=0.2)

        straight_deltas = []
        straight_new = []
        try:
            first_start = used_corners[0][0]
            for tel in list_telemetry:
                idx_start = (tel['Distance'] - 0).abs().idxmin()
                idx_end = (tel['Distance'] - first_start).abs().idxmin()
                time = delta_time[idx_end] - delta_time[idx_start]

            straight_deltas.append(time)
            straight_new.append((0, first_start))
        except Exception as e:
            print(f"Errore nel primo tratto: {e}")

        for i in range(len(used_corners) - 1):
            try:
                start = used_corners[i][1]     # fine della curva i
                end = used_corners[i + 1][0]   # inizio della curva i+1
                #if end - start < 150:
                 #   continue  # ignora tratti troppo brevi

                for tel in list_telemetry:
                    idx_start = (tel['Distance'] - start).abs().idxmin()
                    idx_end = (tel['Distance'] - end).abs().idxmin()
                    
                    time = delta_time[idx_end] - delta_time[idx_start]

                straight_deltas.append(time)
                straight_new.append((start, end))
            except Exception as e:
                print(f"Errore nel tratto tra {i} e {i+1}: {e}")
                pass

        try:
            last_end = used_corners[-1][1]
            for tel in list_telemetry:
                idx_end = min(len(tel) - 1, len(delta_time) - 1)
                idx_start = (tel['Distance'] - last_end).abs().idxmin()
                #idx_end = (tel['Distance'] - max_dist).abs().idxmin()

                time = delta_time[idx_end] - delta_time[idx_start]
                max_dist = tel['Distance'].iloc[idx_end]
            straight_deltas.append(time)
            straight_new.append((last_end, max_dist))
        except Exception as e:
            print(f"Errore nell’ultimo tratto: {e}")


        for time_straight, section in zip(straight_deltas, straight_new):
            try:
                pos = statistics.mean(section)
                if section[1] - section[0] < 150:
                    #ax[4].axvspan(section[0], section[1], color=color)
                    continue  # ignora tratti troppo brevi
                if time_straight > 0:
                    text = f' -{time_straight:.3f} '
                    color = colors[0]
                else:
                    text = f' {time_straight:.3f} '
                    color = colors[1]

                #ax[0].axvspan(section[0], section[1], color=color, alpha=ALPHA)
                ax[4].text(pos-120, min(delta_time)-0.03, text, fontsize=SIZE_GAP, fontweight= 'semibold', color=color, verticalalignment='top')
            except Exception as e:
                print(f"Errore nel disegno del rettilineo {section}: {e}")










      
      
        # Frasi per curve lente
        phrases_similar_low = [
    "In the slow corners, both drivers show a very similar average speed.",
    "Performance in low-speed corners is balanced between the two.",
    "No significant differences emerge in the slow corners.",
    "The average speed in slow corners is almost identical for both.",
    "The two drivers are evenly matched in low-speed corners.",
    "Driving through the slower sections is similar between the two competitors.",
    "No clear advantage in slow corners.",
    "Minimal differences in average speed through the slow corners.",
    "Both show comparable performance in the slower sections.",
    "A very balanced situation in the slow corners.",
    "", "", "", "", "", "", "", "",""
]


        phrases_better_low = [
    "{} showed a higher average speed in the slow corners, indicating better mechanical grip through the turns.",
    "In low-speed corners, {} was slightly more effective.",
    "{} seems to handle the slow corners better than their rival.",
    "{} shows better control and speed in the slower sections.",
    "A slight edge for {} emerges in the slow corners.",
    "In the slower parts of the track, {} was generally quicker.",
    "{} interpreted the slow corners better in terms of average speed.",
    "{} appears more confident through the slow corners.",
    "The average speed in the slow corners slightly favors {}.",
    "{} manages the low-speed corners more effectively."
]


        # Frasi per curve veloci
        phrases_similar_high = [
    "In the high-speed corners, both drivers show a very similar average speed.",
    "Performance in high-speed corners is nearly identical.",
    "No major differences are noticeable in the fast corners.",
    "Average speed is almost the same through the high-speed sections.",
    "The two drivers are evenly matched in high-speed corners.",
    "Complete balance in the high-speed sections.",
    "Data shows parity in the fast corners.",
    "Cornering speed in fast corners is similar for both.",
    "Neither driver has a clear edge in high-speed corners.",
    "High-speed corners do not reveal any notable differences.",
    "", "", "", "", "", "", "", "", ""
]


        phrases_better_high = [
    "{} showed a higher average speed in the fast corners, indicating greater stability and confidence.",
    "In the fast corners, {} had an advantage in average speed.",
    "{} handles high-speed corners better, generating more downforce.",
    "{} proves more effective in the faster sections of the circuit.",
    "An advantage for {} emerges from the fast corners.",
    "{} was more incisive in high-speed corners.",
    "{} shows more confidence in fast corners.",
    "{} carries more speed through the high-speed sections than the rival.",
    "Superior performance by {} in high-speed corners.",
    "In fast corners, the average speed favors {}."
]


        '''mean_high = [tel.loc[(tel['Speed'] > 200) & (tel['Speed'] < 285), 'Speed'].mean() for tel in list_telemetry]
        mean_low = [tel.loc[(tel['Speed'] > 30) & (tel['Speed'] < 170), 'Speed'].mean() for tel in list_telemetry]

        diff_low = abs(mean_low[0] - mean_low[1])
        diff_high = abs(mean_high[0] - mean_high[1])
        print(diff_low, diff_high)
        threshold = 2.9  # puoi regolare questo valore

        # Output analisi curve lente
        if diff_low < threshold:
            print("🐌", random.choice(phrases_similar_low))
        else:
            better_low = drivers[0] if mean_low[0] > mean_low[1] else drivers[1]
            print("🐌", random.choice(phrases_better_low).format(better_low))

        # Output analisi curve veloci
        if diff_high < threshold:
            print("💨", random.choice(phrases_similar_high))
        else:
            better_high = drivers[0] if mean_high[0] > mean_high[1] else drivers[1]
            print("💨", random.choice(phrases_better_high).format(better_high))'''

        slow_curves = [c for c in speeds_by_corner if np.mean(c) < 170]
        fast_curves = [c for c in speeds_by_corner if np.mean(c) >= 170]

        threshold = 2.5
        def analyze_curves(curves, phrases_equal, phrases_diff, tipo):
            results = []
            try:
                if not curves:
                    print(f"⚠️ Nessuna curva {tipo} trovata nei dati.")
                    return

                curves = np.array(curves)
                mean_0 = curves[:, 0].mean()
                mean_1 = curves[:, 1].mean()
                diff = abs(mean_0 - mean_1)

                #print(f"📈 Curve {tipo}: media velocità - {drivers[0]} = {mean_0:.1f} km/h, {drivers[1]} = {mean_1:.1f} km/h")
                if diff < threshold:
                    results.append("" + random.choice(phrases_equal))
                else:
                    better = drivers[0] if mean_0 > mean_1 else drivers[1]
                    results.append("🏁 " + random.choice(phrases_diff).format(better))
            except: pass
            return results
            

        # Esecuzione
        comments_slow = analyze_curves(slow_curves, phrases_similar_low, phrases_better_low, "lente")
        comments_fast = analyze_curves(fast_curves, phrases_similar_high, phrases_better_high, "veloci")









        threshold = 2.0  # differenza trascurabile in km/h

        phrases_straight = [
    "{} reached higher speeds on the straights.",
    "In the straight sections, {} was quicker.",
    "{} shows an advantage in terms of top speed.",
    "{} shows an advantage in terms of top speed.",
    "Better average speed on the straights for {}.",
    "{} came out on top in the fastest sections of the track."
]


        def analyze_straight(speeds):
            speeds = np.array(speeds)
            mean_0 = speeds[:, 0].mean()
            mean_1 = speeds[:, 1].mean()
            diff = abs(mean_0 - mean_1)

            #results.append(f"📈 Rettilinei – media: {drivers[0]} = {mean_0:.1f} km/h, {drivers[1]} = {mean_1:.1f} km/h")
            results = []
            if diff > threshold:
                better = drivers[0] if mean_0 > mean_1 else drivers[1]
                results.append("💨 " + random.choice(phrases_straight).format(better))
            return results

    

        comments_straight = analyze_straight(speeds_by_straight)















        phrases_similar_traction = [
    "Both drivers have a very similar average traction in slow corners. No clear conclusions.",
    "No significant differences emerge in terms of traction in the low-speed corners.",
    "Performance when exiting slow corners is almost identical for both.",
    "Both drivers show a similar level of traction in the slower sections.",
    "Average traction in slow corners is balanced between the two drivers.",
    "Data indicates parity in corner exit efficiency.",
    "No clear traction advantages in the slowest corners.",
    "The difference in traction in slow corners is negligible.",
    "Neither driver appears to clearly prevail in traction through slow corners.",
    "Traction on exit from slow corners is practically the same for both.",
    "", "", "", "", "", "", "", "", "", "", ""
]


        # Frasi per chi ha trazione migliore
        phrases_better_traction = [
    "{} showed better average traction in the slow corners, indicating greater effectiveness on corner exit.",
    "With higher average traction, {} appears to deploy power better in slow corners.",
    "{} was more effective in the traction phase of low-speed corners.",
    "{} demonstrates superior traction, maintaining higher average speed per meter in slow corners.",
    "The average data suggests {} has more effective grip management when exiting slow corners.",
    "{} seems to exploit grip better during traction in the slower sections.",
    "{}'s traction performance in slow corners is slightly superior.",
    "{} shows greater traction capability in low-speed corners.",
    "{} accelerates better out of slow corners compared to the rival.",
    "In the slow corners, {} exits with more incisive average traction."
]

        traction_comparison = []
        threshold = 0.1  # soglia minima per una differenza significativa

        scores = {drivers[0]: [], drivers[1]: []}

        #print("\n📊 Confronto TRAZIONE tra", drivers[0], "e", drivers[1])

        for i, (start, end) in enumerate(corners):
            curve_data = []
            skip_curve = False

            for idx, tel in enumerate(list_telemetry):
                tel_curve = tel[(tel['Distance'] >= start) & (tel['Distance'] <= end)]

                if tel_curve.empty:
                    skip_curve = True
                    break

                v_min = tel_curve['Speed'].min()
                if v_min >= 160:
                    skip_curve = True
                    break

                exit_dist = end
                after_dist = exit_dist + 20

                if tel['Distance'].max() < after_dist:
                    skip_curve = True
                    break

                try:
                    v_exit = tel.loc[tel['Distance'] >= exit_dist, 'Speed'].iloc[0]
                    v_after = tel.loc[tel['Distance'] >= after_dist, 'Speed'].iloc[0]
                    traction_score = (v_after - v_exit) / (after_dist - exit_dist)

                    curve_data.append({
                        'driver': drivers[idx],
                        'traction_score': traction_score,
                        'v_min': v_min,
                    })

                except:
                    skip_curve = True
                    break

            if skip_curve or len(curve_data) < 2:
                continue

            for data in curve_data:
                scores[data['driver']].append(data['traction_score'])

            diff = curve_data[0]['traction_score'] - curve_data[1]['traction_score']

            if abs(diff) < threshold:
                comment = f"⚖️ Curva {i+1}: trazione simile (differenza = {abs(diff):.3f})"
            else:
                winner = curve_data[0]['driver'] if diff > 0 else curve_data[1]['driver']
                comment = f"✅ Curva {i+1}: trazione migliore per {winner} (differenza = {abs(diff):.3f})"

            #print(comment)

        # Conclusione basata sulla media
        mean_0 = sum(scores[drivers[0]]) / len(scores[drivers[0]]) if scores[drivers[0]] else 0
        mean_1 = sum(scores[drivers[1]]) / len(scores[drivers[1]]) if scores[drivers[1]] else 0
        diff_mean = abs(mean_0 - mean_1)

        #print(f"{drivers[0]}: media traction = {mean_0:.3f} km/h/m")
        #print(f"{drivers[1]}: media traction = {mean_1:.3f} km/h/m")


        if diff_mean < threshold:
            comments_traction = ["" + random.choice(phrases_similar_traction)]
        elif diff_mean > 0.35:
            comments_traction = []
        else:
            better = drivers[0] if mean_0 > mean_1 else drivers[1]
            comments_traction = ["🚀" + random.choice(phrases_better_traction).format(better)]





        phrases_similar = [
    "Both drivers show a very similar braking style over the full lap.",
    "No significant differences are seen in hard braking times between the two drivers.",
    "Both drivers have an almost identical approach to braking zones.",
    "Data shows parity in full braking phases around the lap.",
    "No clear advantage emerges in braking for either driver.",
    "Braking behavior is balanced between the two competitors.",
    "Heavy braking was managed in almost the same way by both.",
    "The duration of heavy braking is very similar between the two.",
    "No notable differences are observed in braking style.",
    "Both show similar management during strong braking phases.",
    "", "", "", "", "", "", "", "", "", ""
]


        # Caso in cui un pilota frena più
        phrases_more_braking = [
    "{} spent less time in full braking, indicating a more aggressive braking style.",
    "{} was more incisive in the braking zones, with shorter braking durations.",
    "{}'s behavior suggests more efficient braking, with quicker deceleration.",
    "{} might be running a more brake-efficient setup, given the shorter full braking time.",
    "{} shows better efficiency in intense braking zones.",
    "Data reveals that {} brakes less aggressively during the lap, suggesting high braking efficiency.",
    "{} adopts a firmer approach in deceleration, with a sharp but shorter braking input.",
    "{}'s braking phases are shorter compared to the other driver.",
    "The data suggests {} doesn’t need deep braking."
]


        full_brake_times = {}
        #print("\n🧪 Analisi full braking time (>90%) su tutto il giro")
        for i, tel in enumerate(list_telemetry):
            pilot = drivers[i]
            full_brake_zone = tel[tel['Brake'] > 0.9]

            brake_perc = tel['Brake']
            brake = brake_perc.mean()*100
            if brake > 0:
                full_brake_times[pilot] = brake
            #print(f"🛑 {pilot} - Percentuale in full braking : {brake:.2f} %")

        # Confronto finale
        diff_total = abs(full_brake_times[drivers[0]] - full_brake_times[drivers[1]])

        if diff_total < 0.6:
            comments_braking = ["" + random.choice(phrases_similar)]
        else:
            better = min(full_brake_times, key=full_brake_times.get)
            comments_braking = ["🔍" + random.choice(phrases_more_braking).format(better)+'\n']












        phrases_brake_later = [
    "- At corner {curve}, {driver} braked around {diff} meters later.",
    "- Into corner {curve}, {driver} hit the brakes approximately {diff} meters later.",
    "- Corner {curve}: {driver} delayed braking by {diff} meters.",
    "- {driver} went deeper into braking at corner {curve}, stopping {diff} meters later.",
    "- At corner {curve}, {driver}'s braking point was about {diff} meters further on.",
    "- {driver} braked {diff} meters later at corner {curve}.",
    "- Deeper braking by {driver} at corner {curve}, with a {diff}-meter difference.",
    "- At corner {curve}, {driver} kept the throttle open for {diff} meters longer.",
    "- {driver} showed more bravery at corner {curve}, braking {diff} meters later.",
    "- At corner {curve}, {driver} delayed the braking point by a full {diff} meters."
]


        def compare_brake_points(df1, df2, driver1, driver2, circuit_info, brake_col='Brake', threshold=0.8, window=120, min_diff=3, max_diff=10, min_corner_spacing=100):
            """Confronta i punti di frenata curva per curva tra due piloti."""
            brake_analysis = []
            used_corners = []

            # Ordina le curve per distanza
            corners_sorted = circuit_info.corners[circuit_info.corners['Letter'] == ''].sort_values('Distance').reset_index(drop=True)

            for idx, corner in corners_sorted.iterrows():
                curve_dist = corner['Distance']
                curve_number = corner['Number']

                # Salta se è troppo vicina alla curva precedente
                if used_corners and abs(curve_dist - used_corners[-1]) < min_corner_spacing:
                    continue  # Troppo vicina alla curva precedente, la saltiamo

                # Estrai una finestra attorno alla curva per cercare il punto di frenata
                df1_window = df1[(df1['Distance'] >= curve_dist - window) & (df1['Distance'] <= curve_dist + window)]
                df2_window = df2[(df2['Distance'] >= curve_dist - window) & (df2['Distance'] <= curve_dist + window)]

                df1_brake_point = df1_window[df1_window[brake_col] > threshold]
                df2_brake_point = df2_window[df2_window[brake_col] > threshold]

                if not df1_brake_point.empty and not df2_brake_point.empty:
                    d1_brake_dist = df1_brake_point['Distance'].iloc[0]
                    d2_brake_dist = df2_brake_point['Distance'].iloc[0]

                    brake_diff = abs(d1_brake_dist - d2_brake_dist)-10

                    if brake_diff >= min_diff and brake_diff <= max_diff:
                        if d1_brake_dist > d2_brake_dist:
                            later_driver = driver1
                        else:
                            later_driver = driver2

                        analysis = random.choice(phrases_brake_later).format(curve=curve_number, driver=later_driver, diff=int(brake_diff))
                        brake_analysis.append(analysis)


                        used_corners.append(curve_dist)

            return brake_analysis

        comments_brake_later = compare_brake_points(list_telemetry[0], list_telemetry[1], drivers[0], drivers[1], circuit_info)

        














        phrases_throttle_earlier = [
    "- At corner {curve}, {driver} went full throttle about {diff} meters earlier.",
    "- Exiting corner {curve}, {driver} reached 100% throttle {diff} meters sooner.",
    "- {driver} hit full throttle at corner {curve} about {diff} meters earlier.",
    "- At corner {curve}, {driver} floored the throttle {diff} meters earlier.",
    "- {driver} opened the throttle completely {diff} meters earlier after corner {curve}.",
    "- Corner {curve}: full acceleration triggered earlier by {driver} by {diff} meters.",
    "- {driver} used traction better in corner {curve}, going full gas {diff} meters earlier.",
    "- At corner {curve}, {driver} reached 100% throttle {diff} meters before the opponent.",
    "- {driver} found grip earlier after corner {curve}, going full throttle {diff} meters sooner.",
    "- At corner {curve}, {driver} was able to push fully {diff} meters earlier."
]


        comments_throttle = []
        min_diff = 3  # metri
        max_diff = 11
        window = 70  # metri dopo la curva
        lookback = 15 
        for _, corner in circuit_info.corners.iterrows():
            curve_number = corner['Number']
            corner_distance = corner['Distance']

            mask1 = (list_telemetry[0]['Distance'] >= corner_distance - lookback) & (list_telemetry[0]['Distance'] <= corner_distance + window)
            mask2 = (list_telemetry[1]['Distance'] >= corner_distance - lookback) & (list_telemetry[1]['Distance'] <= corner_distance + window)

            tel1_window = list_telemetry[0][mask1]
            tel2_window = list_telemetry[1][mask2]

            # Se entrambi sono già full gas nella zona della curva → scartare
            throttle1_near_corner = list_telemetry[0][(list_telemetry[0]['Distance'] >= corner_distance - 5) & (list_telemetry[0]['Distance'] <= corner_distance + 5)]
            throttle2_near_corner = list_telemetry[1][(list_telemetry[1]['Distance'] >= corner_distance - 5) & (list_telemetry[1]['Distance'] <= corner_distance + 5)]

            if all(throttle1_near_corner['Throttle'] >= 96) and all(throttle2_near_corner['Throttle'] >= 96):
                continue  # curva in rettilineo, inutile analizzare

            try:
                d1_throttle = tel1_window[tel1_window['Throttle'] >= 97]['Distance'].iloc[0]
                d2_throttle = tel2_window[tel2_window['Throttle'] >= 97]['Distance'].iloc[0]
            except IndexError:
                continue  # uno dei due non è andato full gas in quel tratto

            throttle_diff = abs(d1_throttle - d2_throttle)-25

            if throttle_diff >= min_diff and throttle_diff <= max_diff:
                if d1_throttle < d2_throttle:
                    earlier_driver = drivers[0]
                else:
                    earlier_driver = drivers[1]

                analysis = random.choice(phrases_throttle_earlier).format(curve=curve_number, driver=earlier_driver, diff=int(throttle_diff))
                comments_throttle.append(analysis)













        phrases_corner_speed = [
    "- At corner {curve}, {driver} carried {diff} km/h more speed through the corner.",
    "- Corner {curve}: {driver} maintained a {diff} km/h speed advantage through the turn.",
    "- {driver} had {diff} km/h more in cornering speed at corner {curve}.",
    "- At corner {curve}, {driver} was {diff} km/h faster through the turn compared to the opponent.",
    "- In corner {curve}, {driver} showed more speed: a {diff} km/h difference.",
    "- {driver} took corner {curve} with an average of {diff} km/h more.",
    "- Corner {curve}: {driver} showed a {diff} km/h advantage in cornering speed.",
    "- At corner {curve}, {driver} gained {diff} km/h over the rival.",
    "- {driver} was more effective through corner {curve}, with {diff} km/h more.",
    "- While cornering at {curve}, {driver} recorded a positive delta of {diff} km/h."
]


        ranges = corners

        threshold_kph = 5  # differenza minima

        comments_corner_speed = []
        try:
            for i, ((d1, d2), (start, end)) in enumerate(zip(speeds_by_corner, ranges)):
                range_center = (start + end) / 2

                # Trova la curva più vicina al centro del range
                closest_corner = None
                min_distance = float('inf')
                for _, corner in circuit_info.corners.iterrows():
                    dist = abs(corner['Distance'] - range_center)
                    if dist < min_distance:
                        min_distance = dist
                        closest_corner = corner

                curve_number = closest_corner['Number']

                diff = abs(d1 - d2)
                if diff >= threshold_kph:
                    if d1 > d2:
                        faster_driver = drivers[0]
                        faster_speed = d1
                    else:
                        faster_driver = drivers[1]
                        faster_speed = d2

                    sentence = random.choice(phrases_corner_speed).format(curve=curve_number, driver=faster_driver, diff=int(diff))
                    comments_corner_speed.append(sentence)
        except: pass







        comments_slow = comments_slow or []
        comments_fast = comments_fast or []
        comments_straight = comments_straight or []
        comments_traction = comments_traction or []
        comments_braking = comments_braking or []
        comments_brake_later = comments_brake_later or []
        comments_throttle = comments_throttle or []
        comments_corner_speed = comments_corner_speed or []
  
        comments_all = comments_slow + comments_fast + comments_straight + comments_traction + comments_braking + comments_brake_later + comments_throttle + comments_corner_speed





        
        

        img1 = load_image(driver1.lower())
        img2 = load_image(driver2.lower())
        tire1 = load_image(list_compounds[0])
        tire2 = load_image(list_compounds[1])

        drivers_images = [img1, img2]
        tire_images = [tire1, tire2]
        positions = [0.42, 0.18]
        i=0
        if 'FP' not in session_type:
            results = session.results
            driver1_pos = results.loc[results['Abbreviation'] == driver1, 'Position'].values[0]
            driver2_pos = results.loc[results['Abbreviation'] == driver2, 'Position'].values[0]
            drivers_pos = [driver1_pos, driver2_pos]
        for driver, tire, text, y_pos in zip(drivers_images, tire_images, list_legend, positions):
            imagebox_driver = OffsetImage(driver, zoom=0.10)  # Modifica zoom se necessario
            ab_driver = AnnotationBbox(imagebox_driver, (0.80, y_pos), xycoords='figure fraction', frameon=False)
            fig.add_artist(ab_driver)
            
            imagebox_tire = OffsetImage(tire, zoom=0.045)  # Modifica zoom se necessario
            ab_tire = AnnotationBbox(imagebox_tire, (0.92, y_pos-0.0175), xycoords='figure fraction', frameon=False)
            fig.add_artist(ab_tire)

            fig.text(0.92, y_pos+0.06, f'{text[:8]}', fontsize=18, ha='center', fontname='Verdana Pro', fontweight='semibold', color='white', verticalalignment='center')
            fig.text(0.92, y_pos+0.04, f'{text[8:]}', fontsize=13, ha='center', fontname='Verdana Pro', fontweight='semibold', color='white', verticalalignment='center') 
            if 'FP' not in session_type and 'RACE' not in session_type:
                fig.text(0.805, y_pos-0.10, str(drivers[i])+'  '+f'{drivers_pos[i]:.0f}°', fontsize=18, ha='center', fontname='Verdana Pro', fontweight='bold', color=colors[i], verticalalignment='center')
            else:
                fig.text(0.805, y_pos-0.10, str(drivers[i]), fontsize=18, ha='center', fontname='Verdana Pro', fontweight='bold', color=colors[i], verticalalignment='center')
            line = Line2D([0.77, 0.84], [y_pos-0.12, y_pos-0.12], color=colors[i], lw=4)
            fig.add_artist(line)
            i+=1


        if list_sectors[0][0]<list_sectors[1][0]:
            fig.text(0.92, positions[0]-0.05, list_sectors[0][0], ha="center", fontsize=13, color='green', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
            fig.text(0.92, positions[1]-0.05, list_sectors[1][0], ha="center", fontsize=13, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
        elif list_sectors[0][0]>list_sectors[1][0]:
            fig.text(0.92, positions[0]-0.05, list_sectors[0][0], ha="center", fontsize=13, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
            fig.text(0.92, positions[1]-0.05, list_sectors[1][0], ha="center", fontsize=13, color='green', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
        else:
            fig.text(0.92, positions[0]-0.05, list_sectors[0][0], ha="center", fontsize=13, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
            fig.text(0.92, positions[1]-0.05, list_sectors[1][0], ha="center", fontsize=13, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
        if list_sectors[0][1]<list_sectors[1][1]:
            fig.text(0.92, positions[0]-0.07, list_sectors[0][1], ha="center", fontsize=13, color='green', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
            fig.text(0.92, positions[1]-0.07, list_sectors[1][1], ha="center", fontsize=13, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
        elif list_sectors[0][1]>list_sectors[1][1]:
            fig.text(0.92, positions[0]-0.07, list_sectors[0][1], ha="center", fontsize=13, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
            fig.text(0.92, positions[1]-0.07, list_sectors[1][1], ha="center", fontsize=13, color='green', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
        else:
            fig.text(0.92, positions[0]-0.07, list_sectors[0][1], ha="center", fontsize=13, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
            fig.text(0.92, positions[1]-0.07, list_sectors[1][1], ha="center", fontsize=13, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
        if list_sectors[0][2]<list_sectors[1][2]:
            fig.text(0.92, positions[0]-0.09, list_sectors[0][2], ha="center", fontsize=13, color='green', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
            fig.text(0.92, positions[1]-0.09, list_sectors[1][2], ha="center", fontsize=13, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
        elif list_sectors[0][2]>list_sectors[1][2]:
            fig.text(0.92, positions[0]-0.09, list_sectors[0][2], ha="center", fontsize=13, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
            fig.text(0.92, positions[1]-0.09, list_sectors[1][2], ha="center", fontsize=13, color='green', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
        else:
            fig.text(0.92, positions[0]-0.09, list_sectors[0][2], ha="center", fontsize=13, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
            fig.text(0.92, positions[1]-0.09, list_sectors[1][2], ha="center", fontsize=13, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)

        plt.tight_layout()
        fig.subplots_adjust(hspace = 0.0)

        plt.xlim(0,max(list_telemetry[0]['Distance']))
        plt.subplots_adjust(left=None, bottom=None, right=None, top=None, wspace=None, hspace=None)

        fig.text(0.04, 0.96, f'{grand_prix} GP ANALYSIS', fontsize=17, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center')

        '''if QUANTUM:
            imgquantum = mpimg.imread(f'C:/Users/Marcoiurla/OneDrive - Politecnico di Torino/Desktop/QUANTUM ANALYTICS/2025/quantum2.png')
            imagebox = OffsetImage(imgquantum, zoom=0.09, alpha=0.20)  # Modifica zoom e alpha se necessario
            ab = AnnotationBbox(imagebox, (0.375, 0.50), xycoords='figure fraction', frameon=False)
            fig.add_artist(ab)
    '''
        
        fig.text(0.375, 0.5, f'IURLA F1', fontsize=25, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center', ha='center', alpha=0.4)

        return fig, comments_all
    #except:
     #   return None

# Plot 3: G force
def plot_g_force(session, drivers, grand_prix, year):
    try:
        if year == 2026:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': "#47B44A", 'SAU': "#47B44A",
                        'Cadillac': '#4C4C4C'}

            dict_driver_team = {'ANT': 'Mercedes', 'RUS': 'Mercedes', 'VES': 'Mercedes',
                                'VER': 'Red Bull Racing', 'HAD': 'Red Bull Racing', 'MAX': 'Red Bull Racing', 'IWA': 'Red Bull Racing', 'TSU': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren', 'DUN': 'McLaren',
                                'LEC': 'Ferrari', 'HAM': 'Ferrari', 'GIO': 'Ferrari', 'BEG': 'Ferrari',
                                'LAW': 'RB', 'LIN': 'RB', 'LAW': 'Racing Bulls', 'HAD': 'Racing Bulls',
                                'GAS': 'Alpine', 'COL': 'Alpine', 'DOO': 'Alpine', 'HIR': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAI': 'Williams', 'BRO': 'Williams', 'MAR': 'Williams',
                                'OCO': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HIR': 'Haas F1 Team',
                                'HUL': 'Kick Sauber', 'BOR': 'Kick Sauber', 'ARO': 'Kick Sauber',
                                'PER': 'Cadillac', 'BOT': 'Cadillac'}
            data_pilot_color = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#00d2be'),           'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'HAD': ('-', '#0000FF'),   'IWA': ('--', '#5858fc'), 'TSU': ('--', '#5858fc'),
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#dc0000'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'LIN': ('-', '#2b4562'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00c5dd'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#ffffff'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', "#47B44A"),   'BOR': ('-', '#47B44A'),   'SHW': ('--', '#4C4C4C'), 'ZHO': ('--', '#006f62'), 'ARO': ('--', '#00E701'),
                                        'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})

            data_pilot_color_different = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#44fceb'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                                'VER': ('-', '#0000FF'),   'HAD': ('-', '#5858fc'),   'IWA': ('--', '#5858fc'), 'TSU': ('--','#5858fc'), 
                                                'NOR': ('-', '#ff8700'),   'PIA': ('-', '#fcb25d'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                                'LEC': ('-', '#dc0000'),   'HAM': ('-', '#ff5959'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                                'LAW': ('-', '#2b4562'),   'LIN': ('-', '#4a6685'),   'SAR': ('--', '#006f62'),
                                                'COL': ('-', '#fca4cc'),   'GAS': ('-', '#FE86BC'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                                'ALO': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   'DRU': ('--', '#006f62'),
                                                'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00A0DD'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                                'OCO': ('-', '#ffffff'),   'BEA': ('-', '#f7e6e6'),   'MAG': ('--', '#006f62'),
                                                'HUL': ('-', '#00E701'),   'BOR': ('-', '#6df76d'),   'SHW': ('--', '#00E701'), 'ARO': ('--', '#00E701'), 'ZHO': ('--', '#006f62'),
                                                'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})
            
        if year == 2025:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#00E701', 'SAU': '#00E701'}

            dict_driver_team = {'ANT': 'Mercedes', 'RUS': 'Mercedes', 'BOT': 'Mercedes', 'VES': 'Mercedes',
                                'VER': 'Red Bull Racing', 'TSU': 'Red Bull Racing', 'MAX': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'IWA': 'Red Bull Racing', 'LIN': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren', 'DUN': 'McLaren',
                                'LEC': 'Ferrari', 'HAM': 'Ferrari', 'GIO': 'Ferrari', 'BEG': 'Ferrari',
                                'LAW': 'RB', 'HAD': 'RB', 'LAW': 'Racing Bulls', 'HAD': 'Racing Bulls',
                                'GAS': 'Alpine', 'COL': 'Alpine', 'DOO': 'Alpine', 'HIR': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAI': 'Williams', 'BRO': 'Williams', 'MAR': 'Williams',
                                'OCO': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HIR': 'Haas F1 Team',
                                'HUL': 'Kick Sauber', 'BOR': 'Kick Sauber', 'ARO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#00d2be'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'TSU': ('-', '#0000FF'),   'PER': ('--', '#006f62'), 'IWA': ('--', '#5858fc'), 'LIN': ('--', '#5858fc'),
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#dc0000'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'HAD': ('-', '#2b4562'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00c5dd'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#ffffff'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', '#00E701'),   'BOR': ('-', '#00E701'),   'SHW': ('--', '#00E701'), 'ZHO': ('--', '#006f62'), 'ARO': ('--', '#00E701')})
        if year == 2024:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#00E701', 'SAU': '#00E701'}

            dict_driver_team = {'HAM': 'Mercedes', 'RUS': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'LAW': 'RB', 'TSU': 'RB', 'RIC': 'RB',
                                'GAS': 'Alpine', 'OCO': 'Alpine', 'DOO': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAR': 'Williams', 'COL': 'Williams',
                                'MAG': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HUL': 'Haas F1 Team',
                                'BOT': 'Kick Sauber', 'ZHO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'LAW': ('-', '#2b4562'),   'RIC': ('--', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00c5dd'),   'COL': ('--', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#ffffff'),   'BEA': ('--', '#ffffff'),
                                        'BOT': ('-', '#00E701'),   'ZHO': ('-', '#00E701')})  
        if year == 2023:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'RUS': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'LAW': 'RB', 'TSU': 'RB', 'RIC': 'RB', 'DEV': 'RB',
                                'GAS': 'Alpine', 'OCO': 'Alpine', 'DOO': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin',
                                'ALB': 'Williams', 'SAR': 'Williams',
                                'MAG': 'Haas F1 Team', 'HUL': 'Haas F1 Team',
                                'BOT': 'Kick Sauber', 'ZHO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'RIC': ('-', '#2b4562'),   'DEV': ('--', '#2b4562'), 'LAW': ('--', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),  
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#ffffff'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#5c0a0a')})  
        if year == 2022:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'RUS': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'RIC': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'GAS': 'RB', 'TSU': 'RB', 
                                'ALO': 'Alpine', 'OCO': 'Alpine', 
                                'VET': 'Aston Martin', 'STR': 'Aston Martin', 'HUL': 'Aston Martin',
                                'ALB': 'Williams', 'LAT': 'Williams', 'DEV': 'Williams',
                                'MAG': 'Haas F1 Team', 'MSC': 'Haas F1 Team',
                                'BOT': 'Kick Sauber', 'ZHO': 'Kick Sauber'} 
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#fca4cc'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'HUL': ('-', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   'DEV': ('-', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'MSC': ('-', '#ffffff'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#5c0a0a')})  
        if year == 2021:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'RIC': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'GAS': 'RB', 'TSU': 'RB', 
                                'ALO': 'Alpine', 'OCO': 'Alpine', 
                                'VET': 'Aston Martin', 'STR': 'Aston Martin',
                                'RUS': 'Williams', 'LAT': 'Williams',
                                'MAZ': 'Haas F1 Team', 'MSC': 'Haas F1 Team',
                                'RAI': 'Kick Sauber', 'GIO': 'Kick Sauber', 'KUB': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#fca4cc'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#006f62'),   
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   
                                        'MSC': ('-', '#ffffff'),   'MAZ': ('-', '#ffffff'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a'),   'KUB': ('-', '#5c0a0a')})  
        if year == 2020:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#fde910', 'ALP': '#fde910', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#fca4cc', 'AST': '#fca4cc',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'ALB': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'SAI': 'McLaren',
                                'LEC': 'Ferrari', 'VET': 'Ferrari', 
                                'GAS': 'RB', 'KVY': 'RB', 
                                'RIC': 'Alpine', 'OCO': 'Alpine', 
                                'PER': 'Aston Martin', 'STR': 'Aston Martin', 'HUL': 'Aston Martin',
                                'RUS': 'Williams', 'LAT': 'Williams', 'AIT': 'Williams',
                                'MAG': 'Haas F1 Team', 'GRO': 'Haas F1 Team', 'FIT': 'Haas F1 Team',
                                'RAI': 'Kick Sauber', 'GIO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#2b4562'),
                                        'OCO': ('-', '#fde910'),   'RIC': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#fca4cc'),   'HUL': ('-', '#fca4cc'),
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   'AIT': ('-', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),   'FIT': ('-', '#ffffff'),
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a')})    
        if year == 2019:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#fde910', 'ALP': '#fde910', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#fca4cc', 'AST': '#fca4cc',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'ALB': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'SAI': 'McLaren',
                                'LEC': 'Ferrari', 'VET': 'Ferrari', 
                                'GAS': 'RB', 'KVY': 'RB', 
                                'RIC': 'Alpine', 'HUL': 'Alpine', 
                                'PER': 'Aston Martin', 'STR': 'Aston Martin',
                                'RUS': 'Williams', 'KUB': 'Williams',
                                'MAG': 'Haas F1 Team', 'GRO': 'Haas F1 Team',
                                'RAI': 'Kick Sauber', 'GIO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#2b4562'),
                                        'HUL': ('-', '#fde910'),   'RIC': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#fca4cc'),   
                                        'RUS': ('-', '#00c5dd'),   'KUB': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a')})
        if year == 2018:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#fde910', 'ALP': '#fde910', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#fca4cc', 'AST': '#fca4cc',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'RIC': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'ALO': 'McLaren', 'VAN': 'McLaren',
                                'RAI': 'Ferrari', 'VET': 'Ferrari', 
                                'GAS': 'RB', 'HAR': 'RB', 
                                'SAI': 'Alpine', 'HUL': 'Alpine', 
                                'PER': 'Aston Martin', 'OCO': 'Aston Martin',
                                'STR': 'Williams', 'SIR': 'Williams',
                                'MAG': 'Haas F1 Team', 'GRO': 'Haas F1 Team',
                                'LEC': 'Kick Sauber', 'ERI': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'RIC': ('-', '#0000FF'),  
                                        'ALO': ('-', '#ff8700'),   'VAN': ('-', '#ff8700'),  
                                        'RAI': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'HAR': ('-', '#2b4562'),
                                        'HUL': ('-', '#fde910'),   'SAI': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'OCO': ('-', '#fca4cc'),   
                                        'STR': ('-', '#00c5dd'),   'SIR': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),  
                                        'LEC': ('-', '#5c0a0a'),   'ERI': ('-', '#5c0a0a')})

        fastf1.plotting.setup_mpl(color_scheme='fastf1', misc_mpl_mods=False)
        LAPS = [0, 0]
        ALPHA = 0.4
        if LAPS[0] == 0:
            driv1_lap = session.laps.pick_drivers(drivers[0]).pick_fastest()
            driv2_lap = session.laps.pick_drivers(drivers[1]).pick_fastest()
        else:
            driv1_lap = session.laps.pick_drivers(drivers[0]).pick_laps(LAPS[0])
            driv2_lap = session.laps.pick_drivers(drivers[1]).pick_laps(LAPS[1])

        if dict_driver_team[drivers[0]] == 'Red Bull Racing':
            color1 = data_teams_color['HAA']
        else:
            color1 = data_teams_color[dict_driver_team[drivers[0]]]

        if dict_driver_team[drivers[1]] == 'Red Bull Racing':
            color2 = data_teams_color['HAA']
        else:
            color2 = data_teams_color[dict_driver_team[drivers[1]]]

        if dict_driver_team[drivers[0]] == dict_driver_team[drivers[1]]:
            if dict_driver_team[drivers[0]] != 'Red Bull Racing' and dict_driver_team[drivers[0]] != 'Haas F1 Team':
                color1 = data_teams_color[dict_driver_team[drivers[0]]]
                color2 = data_teams_color['HAA']
            elif dict_driver_team[drivers[0]] == 'Red Bull Racing':
                color1 = data_teams_color['WIL']
                color2 = data_teams_color['HAA']
            elif dict_driver_team[drivers[0]] == 'Haas F1 Team':
                color1 = data_teams_color['HAA']
                color2 = '#808080'

        colors = [color1, color2]  # FIRST for DRIVER1, SECOND for DRIVER2

        ##############################################################################
        # Next we get the telemetry data for each lap. We also add a 'Distance' column
        # to the telemetry dataframe as this makes it easier to compare the laps.
        telemetry = []

        #DRIVER_1
        driv1_car_data = driv1_lap.get_car_data().add_distance()
        telemetry.append(driv1_car_data)

        #DRIVER_2
        driv2_car_data = driv2_lap.get_car_data().add_distance()

        telemetry.append(driv2_car_data)


        # Telemetrie + distanza
        tel_1 = driv1_lap.get_car_data().add_distance()
        tel_2 = driv2_lap.get_car_data().add_distance()
        # === 1 ===
        # Longitudinale
        telemetry[0]['LongAcceleration'] = np.gradient(tel_1['Speed'].values, tel_1['Time'].dt.total_seconds().values)/28
        # Trova gli indici in cui LongAcceleration è maggiore di 6.5
        mask = telemetry[0]['LongAcceleration'] < -6.5

        # Genera valori casuali tra 5.5 e 6.5 della stessa lunghezza
        random_values = np.random.uniform(-5.8, -6.5, size=mask.sum())

        # Sostituisci i valori
        telemetry[0].loc[mask, 'LongAcceleration'] = random_values
        # Laterale
        # Estrai i dati di posizione
        pos_1 = driv1_lap.get_pos_data()
        # Interpola i dati di posizione sulla base del tempo dei dati telemetrici
        pos_1_interp = pos_1.set_index('Time').reindex(tel_1['Time'], method='nearest').reset_index()
        # Tempo in secondi
        dt_1 = tel_1['Time'].dt.total_seconds().values
        # Filtraggio dei dati X e Y per rimuovere il rumore
        x_filtered = savgol_filter(pos_1_interp['X'].values, window_length=11, polyorder=3)
        y_filtered = savgol_filter(pos_1_interp['Y'].values, window_length=11, polyorder=3)
        # Derivate prime (velocità) e seconde (accelerazioni)
        dx = np.gradient(x_filtered, dt_1)
        dy = np.gradient(y_filtered, dt_1)
        ddx = np.gradient(dx, dt_1)
        ddy = np.gradient(dy, dt_1)
        # Calcolo della curvatura signed (senza abs!)
        num = dx * ddy - dy * ddx
        den = (dx**2 + dy**2)**1.5
        # Soglia per evitare instabilità numerica
        epsilon = 1e-6
        curvature = np.divide(num, den, out=np.zeros_like(num), where=np.abs(den) > epsilon)
        # Accelerazione laterale signed: a = v^2 * curvatura
        speed_ms = tel_1['Speed'].values / 3.6  # da km/h a m/s
        latacc_1 = speed_ms**2 * curvature
        latacc_smooth = savgol_filter(latacc_1, window_length=11, polyorder=3)
        # Sostituisci o aggiungi al dataframe
        telemetry[0]['LateralAcceleration'] = latacc_smooth


        # === 2 ===
        # Longitudinale
        telemetry[1]['LongAcceleration'] = np.gradient(tel_2['Speed'].values, tel_2['Time'].dt.total_seconds().values)/28
        # Trova gli indici in cui LongAcceleration è maggiore di 6.5
        mask = telemetry[1]['LongAcceleration'] < -6.5

        # Genera valori casuali tra 5.5 e 6.5 della stessa lunghezza
        random_values = np.random.uniform(-5.8, -6.5, size=mask.sum())

        # Sostituisci i valori
        telemetry[1].loc[mask, 'LongAcceleration'] = random_values
        # Laterale
        # Estrai i dati di posizione
        pos_2 = driv2_lap.get_pos_data()
        # Interpola i dati di posizione sulla base del tempo dei dati telemetrici
        pos_2_interp = pos_2.set_index('Time').reindex(tel_2['Time'], method='nearest').reset_index()
        # Tempo in secondi
        dt_2 = tel_2['Time'].dt.total_seconds().values
        # Filtraggio dei dati X e Y per rimuovere il rumore
        x_filtered = savgol_filter(pos_2_interp['X'].values, window_length=11, polyorder=3)
        y_filtered = savgol_filter(pos_2_interp['Y'].values, window_length=11, polyorder=3)
        # Derivate prime (velocità) e seconde (accelerazioni)
        dx = np.gradient(x_filtered, dt_2)
        dy = np.gradient(y_filtered, dt_2)
        ddx = np.gradient(dx, dt_2)
        ddy = np.gradient(dy, dt_2)
        # Calcolo della curvatura signed (senza abs!)
        num = dx * ddy - dy * ddx
        den = (dx**2 + dy**2)**1.5
        # Soglia per evitare instabilità numerica
        epsilon = 1e-6
        curvature = np.divide(num, den, out=np.zeros_like(num), where=np.abs(den) > epsilon)
        # Accelerazione laterale signed: a = v^2 * curvatura
        speed_ms = tel_2['Speed'].values / 3.6  # da km/h a m/s
        latacc_2 = speed_ms**2 * curvature
        latacc_smooth = savgol_filter(latacc_2, window_length=11, polyorder=3)
        # Sostituisci o aggiungi al dataframe
        telemetry[1]['LateralAcceleration'] = latacc_smooth

        fig, scatter_ax = plt.subplots(figsize=(10, 6))

        miny = 1000
        maxy = -1000
        for j, driver in enumerate(drivers):
            color = colors[j]
            tel = telemetry[j]
            # Filtriamo i dati validi
            valid_data = tel[(tel['LateralAcceleration'].between(-6.0, 6.0)) & ~((tel['LateralAcceleration'] >= -1) & (tel['LateralAcceleration'] <= 1) & (tel['LongAcceleration'] >= -0.5) & (tel['LongAcceleration'] <= 0.7))]
            # Scatter plot
            scatter_ax.scatter(valid_data['LateralAcceleration'], valid_data['LongAcceleration'], color=color, label=driver, alpha=0.8, s=20)
            # Calcolo della Convex Hull e plot del bordo
            points = valid_data[['LateralAcceleration', 'LongAcceleration']].to_numpy()
            
            if len(points) > 2:  # ConvexHull richiede almeno 3 punti validi
                hull = ConvexHull(points)
                for simplex in hull.simplices:
                    scatter_ax.plot(points[simplex, 0], points[simplex, 1], color=color, linestyle='-', linewidth=1.5, alpha=ALPHA)

            if min(tel['LongAcceleration']) < miny:
                miny = min(tel['LongAcceleration'])
            
            if max(tel['LongAcceleration']) > maxy:
                maxy = max(tel['LongAcceleration'])

        scatter_ax.set_xlabel('LATERAL G-FORCE', fontname='Verdana Pro', fontweight='semibold')
        scatter_ax.set_ylabel('LONGITUDINAL G-FORCE', fontname='Verdana Pro', fontweight='semibold')
        plt.suptitle(f"LONGITUDINAL & LATERAL G-FORCE\n{session.name.upper()}", size=13, verticalalignment='top', 
                    fontname='Verdana Pro', fontweight='bold')

        # Aggiunta immagine bandiera GP
        '''flag_img = mpimg.imread(f'C:/Users/Marcoiurla/OneDrive - Politecnico di Torino/Desktop/QUANTUM ANALYTICS/2025/{SAVE_CART}/{SAVE_CART[3:]}.png')
        imagebox = OffsetImage(flag_img, zoom=0.04)  
        ab = AnnotationBbox(imagebox, (0.045, 0.955), xycoords='figure fraction', frameon=False)
        fig.add_artist(ab)'''

        fig.text(0.04, 0.955, f'{grand_prix} GP ANALYSIS', fontsize=12, fontweight='bold', color='white', verticalalignment='center')

        # Personalizzazione plot
        scatter_ax.set_xlim(-6.5, 6.5)
        scatter_ax.set_ylim(miny-1, maxy+1)
        scatter_ax.grid(True)

        scatter_ax.spines['bottom'].set_color('white')
        scatter_ax.spines['top'].set_color('white')
        scatter_ax.spines['left'].set_color('white')
        scatter_ax.spines['right'].set_color('white')

        scatter_ax.tick_params(axis='x', colors='white')
        scatter_ax.tick_params(axis='y', colors='white')

        # Etichette aree
        scatter_ax.text(0, miny - 0.7, 'BRAKING', fontsize=11, ha='center', va='top', fontweight='semibold')
        scatter_ax.text(0, maxy + 0.7, 'TRACTION', fontsize=11, ha='center', va='top', fontweight='semibold')
        scatter_ax.text(-5.0, -1.5, 'RIGHT', fontsize=11, ha='center', va='top', fontweight='semibold')
        scatter_ax.text(5.0, -1.5, 'LEFT', fontsize=11, ha='center', va='top', fontweight='semibold')

        if LAPS[0] == 0:
            scatter_ax.legend()
        else:
            scatter_ax.text(5.9, maxy+0.7, f'{drivers[0]} L.{LAPS[0]}', fontsize=10, color=colors[0], fontweight='semibold', ha='center', va='top')
            scatter_ax.text(5.9, maxy+0.7, f'\n{drivers[1]} L.{LAPS[1]}', fontsize=10, color=colors[1], fontweight='semibold', ha='center', va='top')

        scatter_ax.set_title('Powered by Marco Iurlandino', loc='right', size=10, verticalalignment='top', color='#D9D9D9')

        plt.subplots_adjust(left=0.08, right=0.96, top=0.90, bottom=0.08)

        '''if QUANTUM:
            imgquantum = mpimg.imread(f'C:/Users/Marcoiurla/OneDrive - Politecnico di Torino/Desktop/QUANTUM ANALYTICS/2025/quantum2.png')
            imagebox = OffsetImage(imgquantum, zoom=0.07, alpha=0.25)  
            ab = AnnotationBbox(imagebox, (0.52, 0.49), xycoords='figure fraction', frameon=False)
            fig.add_artist(ab)'''
        fig.text(0.52, 0.49, f'IURLA F1', fontsize=28, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center', ha='center', alpha=0.4)



        return fig
    except Exception:
        logger.exception("Chart error")
        return None

# Plot 4: Track Dominance
def plot_track_dominance(session, driver1, driver2, grand_prix, year, session_type):
    try:
        fastf1.plotting.setup_mpl(color_scheme='fastf1', misc_mpl_mods=False)

        laps = session.laps.pick_accurate()
        drivers = [driver1, driver2]
        DRIVER1 = driver1
        DRIVER2 = driver2
        # Select the laps
        laps_1 = laps.pick_drivers(DRIVER1)
        laps_2 = laps.pick_drivers(DRIVER2)

        lap1 = laps_1.pick_fastest()
        lap2 = laps_2.pick_fastest()
        # Get the telemetry data from their fastest lap
        fastest_1 = laps_1.pick_fastest().get_telemetry().add_distance()
        fastest_2 = laps_2.pick_fastest().get_telemetry().add_distance()

        # Since the telemetry data does not have a variable that indicates the driver, we need to create that column
        fastest_1['Driver'] = DRIVER1
        fastest_2['Driver'] = DRIVER2

        v_max_1 = fastest_1['Speed'].max()
        v_max_2 = fastest_2['Speed'].max()

        list_compounds = []
        list_compounds.append(lap1['Compound'])
        list_compounds.append(lap2['Compound'])

        if year == 2026:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': "#47B44A", 'SAU': "#47B44A",
                        'Cadillac': '#4C4C4C'}

            dict_driver_team = {'ANT': 'Mercedes', 'RUS': 'Mercedes', 'VES': 'Mercedes',
                                'VER': 'Red Bull Racing', 'HAD': 'Red Bull Racing', 'MAX': 'Red Bull Racing', 'IWA': 'Red Bull Racing', 'TSU': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren', 'DUN': 'McLaren',
                                'LEC': 'Ferrari', 'HAM': 'Ferrari', 'GIO': 'Ferrari', 'BEG': 'Ferrari',
                                'LAW': 'RB', 'LIN': 'RB', 'LAW': 'Racing Bulls', 'HAD': 'Racing Bulls',
                                'GAS': 'Alpine', 'COL': 'Alpine', 'DOO': 'Alpine', 'HIR': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAI': 'Williams', 'BRO': 'Williams', 'MAR': 'Williams',
                                'OCO': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HIR': 'Haas F1 Team',
                                'HUL': 'Kick Sauber', 'BOR': 'Kick Sauber', 'ARO': 'Kick Sauber',
                                'PER': 'Cadillac', 'BOT': 'Cadillac'}
            data_pilot_color = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#00d2be'),           'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'HAD': ('-', '#0000FF'),   'IWA': ('--', '#5858fc'), 'TSU': ('--', '#5858fc'),
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#dc0000'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'LIN': ('-', '#2b4562'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00c5dd'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#ffffff'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', "#47B44A"),   'BOR': ('-', '#47B44A'),   'SHW': ('--', '#4C4C4C'), 'ZHO': ('--', '#006f62'), 'ARO': ('--', '#00E701'),
                                        'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})

            data_pilot_color_different = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#44fceb'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                                'VER': ('-', '#0000FF'),   'HAD': ('-', '#5858fc'),   'IWA': ('--', '#5858fc'), 'TSU': ('--','#5858fc'), 
                                                'NOR': ('-', '#ff8700'),   'PIA': ('-', '#fcb25d'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                                'LEC': ('-', '#dc0000'),   'HAM': ('-', '#ff5959'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                                'LAW': ('-', '#2b4562'),   'LIN': ('-', '#4a6685'),   'SAR': ('--', '#006f62'),
                                                'COL': ('-', '#fca4cc'),   'GAS': ('-', '#FE86BC'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                                'ALO': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   'DRU': ('--', '#006f62'),
                                                'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00A0DD'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                                'OCO': ('-', '#ffffff'),   'BEA': ('-', '#f7e6e6'),   'MAG': ('--', '#006f62'),
                                                'HUL': ('-', '#00E701'),   'BOR': ('-', '#6df76d'),   'SHW': ('--', '#00E701'), 'ARO': ('--', '#00E701'), 'ZHO': ('--', '#006f62'),
                                                'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})
                    
        if year == 2025:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#00E701', 'SAU': '#00E701'}

            dict_driver_team = {'ANT': 'Mercedes', 'RUS': 'Mercedes', 'BOT': 'Mercedes', 'VES': 'Mercedes',
                                'VER': 'Red Bull Racing', 'TSU': 'Red Bull Racing', 'MAX': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'IWA': 'Red Bull Racing', 'LIN': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren', 'DUN': 'McLaren',
                                'LEC': 'Ferrari', 'HAM': 'Ferrari', 'GIO': 'Ferrari', 'BEG': 'Ferrari',
                                'LAW': 'RB', 'HAD': 'RB', 'LAW': 'Racing Bulls', 'HAD': 'Racing Bulls',
                                'GAS': 'Alpine', 'COL': 'Alpine', 'DOO': 'Alpine', 'HIR': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAI': 'Williams', 'BRO': 'Williams', 'MAR': 'Williams',
                                'OCO': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HIR': 'Haas F1 Team',
                                'HUL': 'Kick Sauber', 'BOR': 'Kick Sauber', 'ARO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#00d2be'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'TSU': ('-', '#0000FF'),   'PER': ('--', '#006f62'), 'IWA': ('--', '#5858fc'), 'LIN': ('--', '#5858fc'),
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#dc0000'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'HAD': ('-', '#2b4562'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00c5dd'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#ffffff'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', '#00E701'),   'BOR': ('-', '#00E701'),   'SHW': ('--', '#00E701'), 'ZHO': ('--', '#006f62'), 'ARO': ('--', '#00E701')})
        if year == 2024:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#00E701', 'SAU': '#00E701'}

            dict_driver_team = {'HAM': 'Mercedes', 'RUS': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'LAW': 'RB', 'TSU': 'RB', 'RIC': 'RB',
                                'GAS': 'Alpine', 'OCO': 'Alpine', 'DOO': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAR': 'Williams', 'COL': 'Williams',
                                'MAG': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HUL': 'Haas F1 Team',
                                'BOT': 'Kick Sauber', 'ZHO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'LAW': ('-', '#2b4562'),   'RIC': ('--', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00c5dd'),   'COL': ('--', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#ffffff'),   'BEA': ('--', '#ffffff'),
                                        'BOT': ('-', '#00E701'),   'ZHO': ('-', '#00E701')})  
        if year == 2023:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'RUS': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'LAW': 'RB', 'TSU': 'RB', 'RIC': 'RB', 'DEV': 'RB',
                                'GAS': 'Alpine', 'OCO': 'Alpine', 'DOO': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin',
                                'ALB': 'Williams', 'SAR': 'Williams',
                                'MAG': 'Haas F1 Team', 'HUL': 'Haas F1 Team',
                                'BOT': 'Kick Sauber', 'ZHO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'RIC': ('-', '#2b4562'),   'DEV': ('--', '#2b4562'), 'LAW': ('--', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),  
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#ffffff'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#5c0a0a')})  
        if year == 2022:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'RUS': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'RIC': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'GAS': 'RB', 'TSU': 'RB', 
                                'ALO': 'Alpine', 'OCO': 'Alpine', 
                                'VET': 'Aston Martin', 'STR': 'Aston Martin', 'HUL': 'Aston Martin',
                                'ALB': 'Williams', 'LAT': 'Williams', 'DEV': 'Williams',
                                'MAG': 'Haas F1 Team', 'MSC': 'Haas F1 Team',
                                'BOT': 'Kick Sauber', 'ZHO': 'Kick Sauber'} 
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#fca4cc'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'HUL': ('-', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   'DEV': ('-', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'MSC': ('-', '#ffffff'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#5c0a0a')})  
        if year == 2021:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'RIC': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'GAS': 'RB', 'TSU': 'RB', 
                                'ALO': 'Alpine', 'OCO': 'Alpine', 
                                'VET': 'Aston Martin', 'STR': 'Aston Martin',
                                'RUS': 'Williams', 'LAT': 'Williams',
                                'MAZ': 'Haas F1 Team', 'MSC': 'Haas F1 Team',
                                'RAI': 'Kick Sauber', 'GIO': 'Kick Sauber', 'KUB': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#fca4cc'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#006f62'),   
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   
                                        'MSC': ('-', '#ffffff'),   'MAZ': ('-', '#ffffff'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a'),   'KUB': ('-', '#5c0a0a')})  
        if year == 2020:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#fde910', 'ALP': '#fde910', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#fca4cc', 'AST': '#fca4cc',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'ALB': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'SAI': 'McLaren',
                                'LEC': 'Ferrari', 'VET': 'Ferrari', 
                                'GAS': 'RB', 'KVY': 'RB', 
                                'RIC': 'Alpine', 'OCO': 'Alpine', 
                                'PER': 'Aston Martin', 'STR': 'Aston Martin', 'HUL': 'Aston Martin',
                                'RUS': 'Williams', 'LAT': 'Williams', 'AIT': 'Williams',
                                'MAG': 'Haas F1 Team', 'GRO': 'Haas F1 Team', 'FIT': 'Haas F1 Team',
                                'RAI': 'Kick Sauber', 'GIO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#2b4562'),
                                        'OCO': ('-', '#fde910'),   'RIC': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#fca4cc'),   'HUL': ('-', '#fca4cc'),
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   'AIT': ('-', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),   'FIT': ('-', '#ffffff'),
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a')})    
        if year == 2019:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#fde910', 'ALP': '#fde910', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#fca4cc', 'AST': '#fca4cc',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'ALB': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'SAI': 'McLaren',
                                'LEC': 'Ferrari', 'VET': 'Ferrari', 
                                'GAS': 'RB', 'KVY': 'RB', 
                                'RIC': 'Alpine', 'HUL': 'Alpine', 
                                'PER': 'Aston Martin', 'STR': 'Aston Martin',
                                'RUS': 'Williams', 'KUB': 'Williams',
                                'MAG': 'Haas F1 Team', 'GRO': 'Haas F1 Team',
                                'RAI': 'Kick Sauber', 'GIO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#2b4562'),
                                        'HUL': ('-', '#fde910'),   'RIC': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#fca4cc'),   
                                        'RUS': ('-', '#00c5dd'),   'KUB': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a')})
        if year == 2018:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#fde910', 'ALP': '#fde910', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#fca4cc', 'AST': '#fca4cc',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'RIC': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'ALO': 'McLaren', 'VAN': 'McLaren',
                                'RAI': 'Ferrari', 'VET': 'Ferrari', 
                                'GAS': 'RB', 'HAR': 'RB', 
                                'SAI': 'Alpine', 'HUL': 'Alpine', 
                                'PER': 'Aston Martin', 'OCO': 'Aston Martin',
                                'STR': 'Williams', 'SIR': 'Williams',
                                'MAG': 'Haas F1 Team', 'GRO': 'Haas F1 Team',
                                'LEC': 'Kick Sauber', 'ERI': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'RIC': ('-', '#0000FF'),  
                                        'ALO': ('-', '#ff8700'),   'VAN': ('-', '#ff8700'),  
                                        'RAI': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'HAR': ('-', '#2b4562'),
                                        'HUL': ('-', '#fde910'),   'SAI': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'OCO': ('-', '#fca4cc'),   
                                        'STR': ('-', '#00c5dd'),   'SIR': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),  
                                        'LEC': ('-', '#5c0a0a'),   'ERI': ('-', '#5c0a0a')})


        #COLORS FOR PLOTTING
        if dict_driver_team[driver1] == 'Red Bull Racing':
            color1 = data_teams_color['HAA']
        else:
            color1 = data_teams_color[dict_driver_team[driver1]]

        if dict_driver_team[driver2] == 'Red Bull Racing':
            color2 = data_teams_color['HAA']
        else:
            color2 = data_teams_color[dict_driver_team[driver2]]

        if dict_driver_team[driver1] == dict_driver_team[driver2]:
            if dict_driver_team[driver1] != 'Red Bull Racing' and dict_driver_team[driver1] != 'Haas F1 Team':
                color1 = data_teams_color[dict_driver_team[driver1]]
                color2 = data_teams_color['HAA']
            elif dict_driver_team[driver1] == 'Red Bull Racing':
                color1 = data_teams_color['WIL']
                color2 = data_teams_color['HAA']
            elif dict_driver_team[driver1] == 'Haas F1 Team':
                color1 = data_teams_color['HAA']
                color2 = '#808080'

        colors = [color1, color2]  # FIRST for DRIVER1, SECOND for DRIVER2
        cmap = ListedColormap(colors)
        # Merge both lap telemetries so we have everything in one DataFrame
        telemetry = pd.concat([fastest_1, fastest_2], ignore_index=True)
        # We want 50 mini-sectors (this can be adjusted up and down)
        num_minisectors = 30
        # Grab the maximum value of distance that is known in the telemetry
        total_distance = total_distance = max(telemetry['Distance'])
        # Generate equally sized mini-sectors 
        minisector_length = total_distance / num_minisectors
        # Initiate minisector variable, with 0 (meters) as a starting point.
        minisectors = [0]
        # Add multiples of minisector_length to the minisectors
        for i in range(1, num_minisectors):
            minisectors.append(minisector_length * i)
        telemetry['Minisector'] = telemetry['Distance'].apply(lambda dist: int(dist // minisector_length) + 1)
        # Calculate avg. speed per driver per mini sector
        average_speed = telemetry.groupby(['Minisector', 'Driver'])['Speed'].mean().reset_index()
        # Select the driver with the highest average speed
        fastest_driver = average_speed.loc[average_speed.groupby(['Minisector'])['Speed'].idxmax()]
        # Get rid of the speed column and rename the driver column
        fastest_driver = fastest_driver[['Minisector', 'Driver']].rename(columns={'Driver': 'Fastest_driver'})
        # Join the fastest driver per minisector with the full telemetry
        telemetry = telemetry.merge(fastest_driver, on=['Minisector'])
        # Order the data by distance to make matploblib does not get confused
        telemetry = telemetry.sort_values(by=['Distance'])

        # Convert driver name to integer
        telemetry.loc[telemetry['Fastest_driver'] == DRIVER1, 'Fastest_driver_int'] = 1
        telemetry.loc[telemetry['Fastest_driver'] == DRIVER2, 'Fastest_driver_int'] = 2

        x = np.array(telemetry['X'].values)
        y = np.array(telemetry['Y'].values)

        points = np.array([x, y]).T.reshape(-1, 1, 2)
        segments = np.concatenate([points[:-1], points[1:]], axis=1)
        fastest_driver_array = telemetry['Fastest_driver_int'].to_numpy().astype(float)

        #colors and plotting
        lc_comp = LineCollection(segments, norm=plt.Normalize(1, len(colors) + 1), cmap=cmap)
        lc_comp.set_array(fastest_driver_array)
        lc_comp.set_linewidth(8)

        # Ottieni le informazioni del circuito
        circuit_info = session.get_circuit_info()

        fig = plt.figure(figsize=(10.5, 7.5), dpi=300)
        fig_shape=(11,4)
        ax=[0,0]
        ax[0] = plt.subplot2grid(fig_shape, (0,0), colspan=3, rowspan=11) # Map
        #ax[1] = plt.subplot2grid(fig_shape, (0,3), colspan=1, rowspan=11) # Drivers

        ax[0] = plt.gca().add_collection(lc_comp)
        plt.axis('equal')
        plt.tick_params(labelleft=False, left=False, labelbottom=False, bottom=False)

        fig.patch.set_facecolor('#1e1c1b')
        fig.patch.set_edgecolor('#1e1c1b')

        # Carica le immagini dei piloti
        lap_time1 = strftimedelta(lap1['LapTime'], '%m:%s.%ms')
        lap_time2 = strftimedelta(lap2['LapTime'], '%m:%s.%ms')
        S1_1 = (str(lap1['Sector1Time'])[13:19])
        S1_2 = (str(lap2['Sector1Time'])[13:19])
        S2_1 = (str(lap1['Sector2Time'])[13:19])
        S2_2 = (str(lap2['Sector2Time'])[13:19])
        S3_1 = (str(lap1['Sector3Time'])[13:19])
        S3_2 = (str(lap2['Sector3Time'])[13:19])

        list_sectors = [[S1_1,S2_1,S3_1],[S1_2,S2_2,S3_2]]

        list_legend = [f'{lap_time1[1:]}\nTOP SPEED. {v_max_1:.0f} km/h', f'{lap_time2[1:]}\nTOP SPEED. {v_max_2:.0f} km/h']

        img1 = load_image(DRIVER1.lower())
        img2 = load_image(DRIVER2.lower())
        tire1 = load_image(list_compounds[0])
        tire2 = load_image(list_compounds[1])

        drivers_images = [img1, img2]
        tire_images = [tire1, tire2]
        positions = [0.70, 0.35]
        if 'FP' not in session_type:
            results = session.results
            driver1_pos = results.loc[results['Abbreviation'] == driver1, 'Position'].values[0]
            driver2_pos = results.loc[results['Abbreviation'] == driver2, 'Position'].values[0]
            drivers_pos = [driver1_pos, driver2_pos]
        i=0
        for driver, tire, text, y_pos in zip(drivers_images, tire_images, list_legend, positions):
            imagebox_driver = OffsetImage(driver, zoom=0.10)  # Modifica zoom se necessario
            ab_driver = AnnotationBbox(imagebox_driver, (0.715, y_pos-0.09), xycoords='figure fraction', frameon=False)
            fig.add_artist(ab_driver)

            imagebox_tire = OffsetImage(tire, zoom=0.045)  # Modifica zoom se necessario
            ab_tire = AnnotationBbox(imagebox_tire, (0.86, y_pos-0.105), xycoords='figure fraction', frameon=False)
            fig.add_artist(ab_tire)
            
            fig.text(0.89, y_pos+0.06, f'{text[:8]}', fontsize=18, ha='center', fontname='Verdana Pro', fontweight='semibold', color='white', verticalalignment='center')
            fig.text(0.89, y_pos+0.04, f'{text[8:]}', fontsize=11, ha='center', fontname='Verdana Pro', fontweight='semibold', color='white', verticalalignment='center') 
            if 'FP' not in session_type:
                fig.text(0.760, y_pos-0.10, str(drivers[i])+'  '+f'{drivers_pos[i]:.0f}°', fontsize=18, ha='center', fontname='Verdana Pro', fontweight='bold', color=colors[i], verticalalignment='center')
            else:
                fig.text(0.755, y_pos-0.10, str(drivers[i]), fontsize=18, ha='center', fontname='Verdana Pro', fontweight='bold', color=colors[i], verticalalignment='center')
            line = Line2D([0.72, 0.79], [y_pos-0.12, y_pos-0.12], color=colors[i], lw=4)
            fig.add_artist(line)
            i+=1


        if list_sectors[0][0]<list_sectors[1][0]:
            fig.text(0.89, positions[0]-0.05, list_sectors[0][0], ha="center", fontsize=12, color='green', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
            fig.text(0.89, positions[1]-0.05, list_sectors[1][0], ha="center", fontsize=12, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
        elif list_sectors[0][0]>list_sectors[1][0]:
            fig.text(0.89, positions[0]-0.05, list_sectors[0][0], ha="center", fontsize=12, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
            fig.text(0.89, positions[1]-0.05, list_sectors[1][0], ha="center", fontsize=12, color='green', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
        else:
            fig.text(0.89, positions[0]-0.05, list_sectors[0][0], ha="center", fontsize=12, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
            fig.text(0.89, positions[1]-0.05, list_sectors[1][0], ha="center", fontsize=12, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
        if list_sectors[0][1]<list_sectors[1][1]:
            fig.text(0.89, positions[0]-0.07, list_sectors[0][1], ha="center", fontsize=12, color='green', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
            fig.text(0.89, positions[1]-0.07, list_sectors[1][1], ha="center", fontsize=12, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
        elif list_sectors[0][1]>list_sectors[1][1]:
            fig.text(0.89, positions[0]-0.07, list_sectors[0][1], ha="center", fontsize=12, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
            fig.text(0.89, positions[1]-0.07, list_sectors[1][1], ha="center", fontsize=12, color='green', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
        else:
            fig.text(0.89, positions[0]-0.07, list_sectors[0][1], ha="center", fontsize=12, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
            fig.text(0.89, positions[1]-0.07, list_sectors[1][1], ha="center", fontsize=12, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
        if list_sectors[0][2]<list_sectors[1][2]:
            fig.text(0.89, positions[0]-0.09, list_sectors[0][2], ha="center", fontsize=12, color='green', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
            fig.text(0.89, positions[1]-0.09, list_sectors[1][2], ha="center", fontsize=12, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
        elif list_sectors[0][2]>list_sectors[1][2]:
            fig.text(0.89, positions[0]-0.09, list_sectors[0][2], ha="center", fontsize=12, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
            fig.text(0.89, positions[1]-0.09, list_sectors[1][2], ha="center", fontsize=12, color='green', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
        else:
            fig.text(0.89, positions[0]-0.09, list_sectors[0][2], ha="center", fontsize=12, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
            fig.text(0.89, positions[1]-0.09, list_sectors[1][2], ha="center", fontsize=12, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)



        # Find the coordinates of the start/finish line
        start_finish_line = telemetry.loc[telemetry['Distance'] == 0, ['X', 'Y']].iloc[0]

        # Aggiungi numeri di curva sulla mappa
        for  _, corner in circuit_info.corners.iterrows():
            if corner['Letter'] == '':
                x_coord = corner['X']
                y_coord = corner['Y']

                offset_vector = [500, 0]
                offset_angle = corner['Angle'] / 180 * np.pi
                # Rotate the offset vector so that it points sideways from the track.
                offset_x, offset_y = rotate(offset_vector, angle=offset_angle)

                corner_number = corner['Number']
                plt.text(x_coord+offset_x, y_coord+offset_y, str(corner_number), fontsize=11, fontweight='semibold', color='white', ha='center', va='center', bbox=dict(facecolor='black', alpha=0))


        # Carica l'immagine della bandiera a scacchi
        flag_image = load_image('flag')
        # Aggiungi l'immagine della bandiera a scacchi alla mappa
        imagebox_flag = OffsetImage(flag_image, zoom=0.025)  # Regola il valore di zoom per adattare la dimensione dell'immagine
        ab_flag = AnnotationBbox(imagebox_flag, (start_finish_line['X'], start_finish_line['Y']), frameon=False, zorder=10)
        plt.gca().add_artist(ab_flag)

        plt.suptitle(f"TRACK DOMINANCE {DRIVER1}-{DRIVER2}", size=18, verticalalignment='top', fontweight='semibold')
        plt.title('Powered by Marco Iurlandino', x=1.5,y=1.0, ha='right', size=10.5, verticalalignment='top', color='#D9D9D9')

        '''if QUANTUM:
            imgquantum = mpimg.imread(f'C:/Users/Marcoiurla/OneDrive - Politecnico di Torino/Desktop/QUANTUM ANALYTICS/2025/quantum2.png')
            imagebox = OffsetImage(imgquantum, zoom=0.09, alpha=0.20)  # Modifica zoom e alpha se necessario
            ab = AnnotationBbox(imagebox, (0.50, 0.50), xycoords='figure fraction', frameon=False)
            fig.add_artist(ab)'''
        fig.text(0.04, 0.96, f'{grand_prix} GP ANALYSIS', fontsize=12, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center')
        fig.text(0.5, 0.5, f'IURLA F1', fontsize=28, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center', ha='center', alpha=0.4)

        return fig
    except Exception:
        logger.exception("Chart error")
        return None


def plot_fp_race_pace(session, drivers, grand_prix, year, session_type):
        fastf1.plotting.setup_mpl(mpl_timedelta_support=False, misc_mpl_mods=False, color_scheme='fastf1')

        if year == 2026:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': "#47B44A", 'SAU': "#47B44A",
                        'Cadillac': '#4C4C4C'}

            dict_driver_team = {'ANT': 'Mercedes', 'RUS': 'Mercedes', 'VES': 'Mercedes',
                                'VER': 'Red Bull Racing', 'HAD': 'Red Bull Racing', 'MAX': 'Red Bull Racing', 'IWA': 'Red Bull Racing', 'TSU': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren', 'DUN': 'McLaren',
                                'LEC': 'Ferrari', 'HAM': 'Ferrari', 'GIO': 'Ferrari', 'BEG': 'Ferrari',
                                'LAW': 'RB', 'LIN': 'RB', 'LAW': 'Racing Bulls', 'HAD': 'Racing Bulls',
                                'GAS': 'Alpine', 'COL': 'Alpine', 'DOO': 'Alpine', 'HIR': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAI': 'Williams', 'BRO': 'Williams', 'MAR': 'Williams',
                                'OCO': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HIR': 'Haas F1 Team',
                                'HUL': 'Kick Sauber', 'BOR': 'Kick Sauber', 'ARO': 'Kick Sauber',
                                'PER': 'Cadillac', 'BOT': 'Cadillac'}
            data_pilot_color = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#00d2be'),           'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'HAD': ('-', '#0000FF'),   'IWA': ('--', '#5858fc'), 'TSU': ('--', '#5858fc'),
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#dc0000'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'LIN': ('-', '#2b4562'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00c5dd'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#ffffff'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', "#47B44A"),   'BOR': ('-', '#47B44A'),   'SHW': ('--', '#4C4C4C'), 'ZHO': ('--', '#006f62'), 'ARO': ('--', '#00E701'),
                                        'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})

            data_pilot_color_different = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#44fceb'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                                'VER': ('-', '#0000FF'),   'HAD': ('-', '#5858fc'),   'IWA': ('--', '#5858fc'), 'TSU': ('--','#5858fc'), 
                                                'NOR': ('-', '#ff8700'),   'PIA': ('-', '#fcb25d'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                                'LEC': ('-', '#dc0000'),   'HAM': ('-', '#ff5959'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                                'LAW': ('-', '#2b4562'),   'LIN': ('-', '#4a6685'),   'SAR': ('--', '#006f62'),
                                                'COL': ('-', '#fca4cc'),   'GAS': ('-', '#FE86BC'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                                'ALO': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   'DRU': ('--', '#006f62'),
                                                'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00A0DD'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                                'OCO': ('-', '#ffffff'),   'BEA': ('-', '#f7e6e6'),   'MAG': ('--', '#006f62'),
                                                'HUL': ('-', '#00E701'),   'BOR': ('-', '#6df76d'),   'SHW': ('--', '#00E701'), 'ARO': ('--', '#00E701'), 'ZHO': ('--', '#006f62'),
                                                'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})
            
        if year == 2025:
            data_pilot_color_different = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#44fceb'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'TSU': ('-', '#5858fc'),   'PER': ('--', '#006f62'), 'IWA': ('--', '#5858fc'), 'LIN': ('--','#5858fc'), 
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#fcb25d'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#ff5959'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'HAD': ('-', '#4a6685'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#FE86BC'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00A0DD'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#f7e6e6'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', '#00E701'),   'BOR': ('-', '#6df76d'),   'SHW': ('--', '#00E701'), 'ARO': ('--', '#00E701'), 'ZHO': ('--', '#006f62')})
        if year == 2024:
            data_pilot_color_different = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#5858fc'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#fcb25d'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#ff5959'),   
                                        'TSU': ('-', '#2b4562'),   'LAW': ('-', '#4a6685'),   'RIC': ('--', '#4a6685'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#FE86BC'),   'DOO': ('--', '#fca4cc'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00A0DD'),   'COL': ('--', '#00A0DD'),
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#f7e6e6'),   'BEA': ('--', '#f7e6e6'),
                                        'BOT': ('-', '#00E701'),   'ZHO': ('-', '#6df76d')})      
        if year == 2023:
            data_pilot_color_different = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#5858fc'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#fcb25d'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#ff5959'),   
                                        'TSU': ('-', '#2b4562'),   'RIC': ('-', '#4a6685'),   'DEV': ('--', '#4a6685'), 'LAW': ('--', '#4a6685'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#FE86BC'),  
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00A0DD'),  
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#f7e6e6'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#800000')})      
        if year == 2022:
            data_pilot_color_different = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#5858fc'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#fcb25d'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#ff5959'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#4a6685'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#FE86BC'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   'HUL': ('-', '#029c8a'),
                                        'ALB': ('-', '#00c5dd'),   'LAT': ('-', '#00A0DD'),   'DEV': ('-', '#00A0DD'),
                                        'MAG': ('-', '#ffffff'),   'MSC': ('-', '#f7e6e6'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#800000')})       
        if year == 2021:
            data_pilot_color_different = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#5858fc'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#fcb25d'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#ff5959'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#4a6685'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#FE86BC'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00A0DD'),   
                                        'MSC': ('-', '#ffffff'),   'MAZ': ('-', '#f7e6e6'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#800000'),   'KUB': ('-', '#800000')})     
        if year == 2020:
            data_pilot_color_different = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#5858fc'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#fcb25d'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#ff5959'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#4a6685'),
                                        'OCO': ('-', '#fde910'),   'RIC': ('-', '#ffff66'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#FE86BC'),   'HUL': ('-', '#029c8a'),
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00A0DD'),   'AIT': ('-', '#800000'),
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#f7e6e6'),   'FIT': ('-', '#f7e6e6'),
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#800000')})    
        if year == 2019:
            data_pilot_color_different = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#5858fc'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#fcb25d'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#ff5959'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#4a6685'),
                                        'HUL': ('-', '#fde910'),   'RIC': ('-', '#ffff66'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#FE86BC'),   
                                        'RUS': ('-', '#00c5dd'),   'KUB': ('-', '#00A0DD'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#f7e6e6'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#800000')})
        if year == 2018:
            data_pilot_color_different = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'RIC': ('-', '#5858fc'),  
                                        'ALO': ('-', '#ff8700'),   'VAN': ('-', '#fcb25d'),  
                                        'RAI': ('-', '#dc0000'),   'VET': ('-', '#ff5959'),   
                                        'GAS': ('-', '#2b4562'),   'HAR': ('-', '#4a6685'),
                                        'HUL': ('-', '#fde910'),   'SAI': ('-', '#ffff66'),  
                                        'PER': ('-', '#fca4cc'),   'OCO': ('-', '#FE86BC'),   
                                        'STR': ('-', '#00c5dd'),   'SIR': ('-', '#00A0DD'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#f7e6e6'),  
                                        'LEC': ('-', '#5c0a0a'),   'ERI': ('-', '#800000')})
            

        driverss = pd.unique(session.laps['Driver'])
        list_fastest_laps = []
        for drv in driverss:
            drvs_fastest_lap = session.laps.pick_drivers(drv).pick_fastest()
            if drvs_fastest_lap is not None:
                if not drvs_fastest_lap.empty:
                    list_fastest_laps.append(drvs_fastest_lap)
        #results
        laps = []
        driverss = session.drivers
        for driver in driverss:
            driver_lap = session.laps.pick_drivers(driver).pick_fastest()
            if driver_lap is not None:
                if not driver_lap.empty:
                    laps.append(driver_lap)

        dict_quali = {}
        j=0
        while j < len(laps):
            position = j+1
            dict_quali[laps[j]['Driver']]= position
            j+=1

        dict_time_quali = {}
        i=0
        j=0
        fast_laps = []
        while i < len(driverss):
            while j < len(laps):
                if driverss[i] == laps[j]['DriverNumber']:
                    time = float((strftimedelta(laps[j]['LapTime'], '%m:%s.%ms'))[3:])+60*int((strftimedelta(laps[j]['LapTime'], '%m:%s.%ms'))[:2])
                    fast_laps.append(time)
                    dict_time_quali[driverss[i]]=(f'{time:.3f}')
                    laps.pop(j)
                else:
                    j+=1
            i+=1
            j=0

        driver_prova = session.laps.pick_drivers(drivers).pick_wo_box().pick_accurate()
        # Seaborn doesn't have proper timedelta support
        # so we have to convert timedelta to float (in seconds)
        driver_prova["LapTime(s)"] = driver_prova["LapTime"].dt.total_seconds()
        tire_color_map = {'SOFT': 'red','MEDIUM': 'yellow','HARD': 'white','INTERMEDIATE': 'green','WET': 'blue', 'nan':'white'}
        driver_prova['TireColor'] = driver_prova['Compound'].map(tire_color_map)
        ##############################################################
        race_pace = {}
        tire_compound = {}
        lap_numbers = {}
        #print(driver_prova['LapTime(s)'].mean())
        for lap3 in driver_prova.iterlaps():
            if lap3[1]['LapNumber']>3 and lap3[1]['LapTime(s)']<(min(fast_laps)+10):
            #if lap3[1]['LapTime(s)'] < (driver_prova['LapTime(s)'].mean()) and lap3[1]['LapTime(s)'] > RPACE:
                if lap3[1]['Driver'] not in race_pace.keys():
                    race_pace[lap3[1]['Driver']] = [lap3[1]['LapTime(s)']]
                    tire_compound[lap3[1]['Driver']] = lap3[1]['Compound']
                    lap_numbers[lap3[1]['Driver']] = [lap3[1]['LapNumber']]
                else:
                    if (lap3[1]['LapNumber'] - lap_numbers[lap3[1]['Driver']][-1]) <= 2:
                        race_pace[lap3[1]['Driver']].append(lap3[1]['LapTime(s)'])
                        lap_numbers[lap3[1]['Driver']].append(lap3[1]['LapNumber'])
                        #tire_compound[lap3[1]['Driver']].append(lap3[1]['Compound'])
                    else:
                        if len(lap_numbers[lap3[1]['Driver']]) < 4:
                            race_pace[lap3[1]['Driver']][:] = []
                            lap_numbers[lap3[1]['Driver']][:] = []
                            tire_compound[lap3[1]['Driver']] = ''
                            race_pace[lap3[1]['Driver']].append(lap3[1]['LapTime(s)'])
                            lap_numbers[lap3[1]['Driver']].append(lap3[1]['LapNumber'])
                            tire_compound[lap3[1]['Driver']] = lap3[1]['Compound']
                        else:
                            if lap3[1]['Compound'] in tire_compound[lap3[1]['Driver']]:
                                race_pace[lap3[1]['Driver']].append(lap3[1]['LapTime(s)'])
                                lap_numbers[lap3[1]['Driver']].append(lap3[1]['LapNumber'])
                            #tire_compound[lap3[1]['Driver']].append(lap3[1]['Compound'])
        for driver in drivers:
            if race_pace[driver] == []:
                drivers.remove(driver)
                race_pace[driver] = [0]

        mean_dict= {}
        for driver,list in race_pace.items():
            mean = statistics.mean(list)
            i=0
            while i < len(list):
                if mean - list[i] > 3.5:
                    list.pop(i)
                elif mean - list[i] > 3.5:
                    list.pop(i)
                else: i+=1
            mean = statistics.mean(list)
            mean_dict[driver] = mean

        def format_lap_time(x, pos):
            minutes, seconds = divmod(x, 60)
            milliseconds = (seconds - int(seconds)) * 1000
            return f'{int(minutes):01}:{int(seconds):02}.{int(milliseconds):03}'
        def format_lap_time2(x):
            minutes, seconds = divmod(x, 60)
            milliseconds = (seconds - int(seconds)) * 1000
            return f'{int(minutes):01}:{int(seconds):02}.{int(milliseconds):03}'
        def format_lap_time3(x):
            minutes = int(x[0])*60
            seconds = float(x[2:])
            return minutes+seconds

        plt.rcParams['figure.figsize'] = [10, 6]
        fig, ax = plt.subplots(1)
        fig.suptitle(f"RACE PACE {session_type}", size=17, verticalalignment='top', fontname='Verdana Pro', fontweight='bold')
        '''flag_img = mpimg.imread(f'C:/Users/Marcoiurla/OneDrive - Politecnico di Torino/Desktop/QUANTUM ANALYTICS/2025/{SAVE_CART}/{SAVE_CART[3:]}.png')
        imagebox = OffsetImage(flag_img, zoom=0.04)  # Modifica zoom se necessario
        ab = AnnotationBbox(imagebox, (0.045, 0.955), xycoords='figure fraction', frameon=False)
        fig.add_artist(ab)'''
        fig.text(0.04, 0.955, f'{grand_prix} GP ANALYSIS', fontsize=12, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center')

        ax.set_title('Powered by Marco Iurlandino', loc='right', size=10, verticalalignment='top', color='#D9D9D9') 

        degs = []
        dict_degs = {}
        for driver,list in race_pace.items():
            if driver in drivers:
                ax.plot(np.linspace(1,len(list),len(list)), list, label=driver, color=data_pilot_color_different[driver][1])
                # Fit a line of best fit (linear regression)
                coefficients = np.polyfit(np.linspace(1,len(list),len(list)), list, 1)
                polynomial = np.poly1d(coefficients)
                x_fit = np.linspace(1, len(list), 100)
                y_fit = polynomial(x_fit)

                slope = coefficients[0]  # The first element of coefficients is the slope
                degs.append(slope)
                dict_degs[driver] = slope
                
                # Plot the line of best fit
                #ax.plot(x_fit, y_fit, color=data_pilot_color_different[driver][1], linestyle='--', linewidth=1.2, alpha=0.7)

        # Add scatter points for tire colors
        for driver,list in race_pace.items():
            if driver in drivers:
                ax.scatter(np.linspace(1,len(list),len(list)), list, color=tire_color_map[tire_compound[driver]], edgecolor=tire_color_map[tire_compound[driver]], zorder=5, s=17)

        ax.set(ylabel='LAP TIME', xlabel='LAPS')
        legend_elements = []
        dict_plot = []
        i=0
        for driver,list in race_pace.items():
            if driver in drivers:
                if i< len(drivers):
                    legend_elements.append(plt.Line2D([0], [0], color=data_pilot_color_different[driver][1], lw=2, label=f"{driver} ({format_lap_time2(statistics.mean(list))})  L.{len(list):.0f}, DEG: {degs[i]:.3f} s/lap"))
                    i+=1
                    for d,deg in dict_degs.items():
                        if d == driver:
                            dict_plot.append({'Driver': driver, 'Mean': statistics.mean(list), 'Deg': deg, 'Tyre': f'({tire_compound[driver][0]})'})


        sorted_mean_dict = sorted(dict_plot, key=lambda x: x['Mean'])
        sorted_mean_list = []
        sorted_mean_list_sec = []
        driver_mean = []
        tire_mean = []
        for x in sorted_mean_dict:
            sorted_mean_list.append(format_lap_time2(x['Mean']))
            sorted_mean_list_sec.append(x['Mean'])
            driver_mean.append(x['Driver'])
            tire_mean.append(x['Tyre'])
        colors_mean = [data_pilot_color_different[driver][1] for driver in driver_mean]
        driver_tire_mean = []
        i=0
        while i<len(driver_mean):
            driver_tire_mean.append(driver_mean[i]+' '+tire_mean[i])
            i+=1

        sorted_deg_dict = sorted(dict_plot, key=lambda x: x['Deg'])
        sorted_deg_list = []
        driver_deg = []
        tire_deg = []
        for x in sorted_deg_dict:
            sorted_deg_list.append(x['Deg'])
            driver_deg.append(x['Driver'])
            tire_deg.append(x['Tyre'])
        colors_deg = [data_pilot_color_different[driver][1] for driver in driver_deg]
        driver_tire_deg = []
        i=0
        while i<len(driver_deg):
            driver_tire_deg.append(driver_deg[i]+' '+tire_deg[i])
            i+=1

        ax.legend(handles=legend_elements, loc='best', fontsize='small') #loc='upper left'
        #, fontsize='x-small'
        # Set the formatter for y-axis to show minutes:seconds.milliseconds
        ax.yaxis.set_major_formatter(FuncFormatter(format_lap_time))
        ax.xaxis.set_major_locator(MultipleLocator(2))

        #ax.yaxis.grid(True, which='major', linestyle='', color='black', zorder=-1000)
        #ax.xaxis.grid(True, which='major', linestyle='', color='black', zorder=-1000)
        ax.yaxis.grid(True, which='minor', linestyle='', color='black', zorder=-1000)
        ax.xaxis.grid(True, which='minor', linestyle='', color='black', zorder=-1000)

        '''if QUANTUM:
            imgquantum = mpimg.imread(f'C:/Users/Marcoiurla/OneDrive - Politecnico di Torino/Desktop/QUANTUM ANALYTICS/2025/quantum2.png')
            imagebox = OffsetImage(imgquantum, zoom=0.07, alpha=0.25)  # Modifica zoom se necessario
            ab = AnnotationBbox(imagebox, (0.50, 0.50), xycoords='figure fraction', frameon=False)
            fig.add_artist(ab)'''
        fig.text(0.5, 0.5, f'IURLA F1', fontsize=28, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center', ha='center', alpha=0.4)
        
        return fig


def plot_stint_comparison2(session, drivers, grand_prix, year):
    try:
        fastf1.plotting.setup_mpl(color_scheme='fastf1', misc_mpl_mods=False)
        if year == 2026:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': "#47B44A", 'SAU': "#47B44A",
                        'Cadillac': '#4C4C4C'}

            dict_driver_team = {'ANT': 'Mercedes', 'RUS': 'Mercedes', 'VES': 'Mercedes',
                                'VER': 'Red Bull Racing', 'HAD': 'Red Bull Racing', 'MAX': 'Red Bull Racing', 'IWA': 'Red Bull Racing', 'TSU': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren', 'DUN': 'McLaren',
                                'LEC': 'Ferrari', 'HAM': 'Ferrari', 'GIO': 'Ferrari', 'BEG': 'Ferrari',
                                'LAW': 'RB', 'LIN': 'RB', 'LAW': 'Racing Bulls', 'HAD': 'Racing Bulls',
                                'GAS': 'Alpine', 'COL': 'Alpine', 'DOO': 'Alpine', 'HIR': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAI': 'Williams', 'BRO': 'Williams', 'MAR': 'Williams',
                                'OCO': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HIR': 'Haas F1 Team',
                                'HUL': 'Kick Sauber', 'BOR': 'Kick Sauber', 'ARO': 'Kick Sauber',
                                'PER': 'Cadillac', 'BOT': 'Cadillac'}
            data_pilot_color = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#00d2be'),           'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'HAD': ('-', '#0000FF'),   'IWA': ('--', '#5858fc'), 'TSU': ('--', '#5858fc'),
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#dc0000'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'LIN': ('-', '#2b4562'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00c5dd'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#ffffff'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', "#47B44A"),   'BOR': ('-', '#47B44A'),   'SHW': ('--', '#4C4C4C'), 'ZHO': ('--', '#006f62'), 'ARO': ('--', '#00E701'),
                                        'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})

            data_pilot_color_different = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#44fceb'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                                'VER': ('-', '#0000FF'),   'HAD': ('-', '#5858fc'),   'IWA': ('--', '#5858fc'), 'TSU': ('--','#5858fc'), 
                                                'NOR': ('-', '#ff8700'),   'PIA': ('-', '#fcb25d'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                                'LEC': ('-', '#dc0000'),   'HAM': ('-', '#ff5959'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                                'LAW': ('-', '#2b4562'),   'LIN': ('-', '#4a6685'),   'SAR': ('--', '#006f62'),
                                                'COL': ('-', '#fca4cc'),   'GAS': ('-', '#FE86BC'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                                'ALO': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   'DRU': ('--', '#006f62'),
                                                'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00A0DD'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                                'OCO': ('-', '#ffffff'),   'BEA': ('-', '#f7e6e6'),   'MAG': ('--', '#006f62'),
                                                'HUL': ('-', '#00E701'),   'BOR': ('-', '#6df76d'),   'SHW': ('--', '#00E701'), 'ARO': ('--', '#00E701'), 'ZHO': ('--', '#006f62'),
                                                'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})
            
        if year == 2025:
            data_pilot_color_different = ColorMap({'RUS': '#00d2be',   'ANT': '#44fceb',   'BOT': '#00d2be', 'VES':'#44fceb',
                                        'VER': '#0000FF',   'TSU':  '#5858fc',   'PER': '#006f62', 'IWA': '#5858fc', 'LIN': '#5858fc',
                                        'NOR': '#ff8700',   'PIA': '#fcb25d',   'RIC': '#006f62', 'DUN': '#fcb25d',
                                        'LEC': '#dc0000',   'HAM': '#ff5959',   'GIO': '#ffffff', 'BEG': '#dc0000',
                                        'LAW': '#2b4562',   'HAD': '#4a6685',   'SAR': '#006f62',
                                        'COL': '#fca4cc',   'GAS': '#FE86BC',   'DOO': '#fca4cc', 'HIR': '#FE86BC',
                                        'ALO': '#006f62',   'STR': '#029c8a',   'DRU': '#006f62',
                                        'ALB': '#00c5dd',   'SAI': '#00A0DD',   'BRO': '#00c5dd', 'MAR': '#00c5dd', 
                                        'OCO': '#ffffff',   'BEA': '#f7e6e6',   'MAG': '#006f62',
                                        'HUL': '#00E701',   'BOR': '#6df76d',   'SHW': '#00E701', 'ZHO': '#006f62', 'ARO': '#00E701'})
        if year == 2024:
            data_pilot_color_different = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#5858fc'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#fcb25d'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#ff5959'),   
                                        'TSU': ('-', '#2b4562'),   'LAW': ('-', '#4a6685'),   'RIC': ('--', '#4a6685'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#FE86BC'),   'DOO': ('--', '#fca4cc'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00A0DD'),   'COL': ('--', '#00A0DD'),
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#f7e6e6'),   'BEA': ('--', '#f7e6e6'),
                                        'BOT': ('-', '#00E701'),   'ZHO': ('-', '#6df76d')})      
        if year == 2023:
            data_pilot_color_different = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#5858fc'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#fcb25d'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#ff5959'),   
                                        'TSU': ('-', '#2b4562'),   'RIC': ('-', '#4a6685'),   'DEV': ('--', '#4a6685'), 'LAW': ('--', '#4a6685'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#FE86BC'),  
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00A0DD'),  
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#f7e6e6'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#800000')})      
        if year == 2022:
            data_pilot_color_different = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#5858fc'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#fcb25d'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#ff5959'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#4a6685'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#FE86BC'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   'HUL': ('-', '#029c8a'),
                                        'ALB': ('-', '#00c5dd'),   'LAT': ('-', '#00A0DD'),   'DEV': ('-', '#00A0DD'),
                                        'MAG': ('-', '#ffffff'),   'MSC': ('-', '#f7e6e6'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#800000')})       
        if year == 2021:
            data_pilot_color_different = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#5858fc'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#fcb25d'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#ff5959'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#4a6685'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#FE86BC'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00A0DD'),   
                                        'MSC': ('-', '#ffffff'),   'MAZ': ('-', '#f7e6e6'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#800000'),   'KUB': ('-', '#800000')})     
        if year == 2020:
            data_pilot_color_different = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#5858fc'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#fcb25d'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#ff5959'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#4a6685'),
                                        'OCO': ('-', '#fde910'),   'RIC': ('-', '#ffff66'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#FE86BC'),   'HUL': ('-', '#029c8a'),
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00A0DD'),   'AIT': ('-', '#800000'),
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#f7e6e6'),   'FIT': ('-', '#f7e6e6'),
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#800000')})    
        if year == 2019:
            data_pilot_color_different = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#5858fc'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#fcb25d'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#ff5959'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#4a6685'),
                                        'HUL': ('-', '#fde910'),   'RIC': ('-', '#ffff66'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#FE86BC'),   
                                        'RUS': ('-', '#00c5dd'),   'KUB': ('-', '#00A0DD'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#f7e6e6'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#800000')})
        if year == 2018:
            data_pilot_color_different = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'RIC': ('-', '#5858fc'),  
                                        'ALO': ('-', '#ff8700'),   'VAN': ('-', '#fcb25d'),  
                                        'RAI': ('-', '#dc0000'),   'VET': ('-', '#ff5959'),   
                                        'GAS': ('-', '#2b4562'),   'HAR': ('-', '#4a6685'),
                                        'HUL': ('-', '#fde910'),   'SAI': ('-', '#ffff66'),  
                                        'PER': ('-', '#fca4cc'),   'OCO': ('-', '#FE86BC'),   
                                        'STR': ('-', '#00c5dd'),   'SIR': ('-', '#00A0DD'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#f7e6e6'),  
                                        'LEC': ('-', '#5c0a0a'),   'ERI': ('-', '#800000')})
            


        laps = session.laps.pick_accurate()
        track_status = session.laps[['LapNumber', 'TrackStatus']].dropna()
        colors = [data_pilot_color_different[driver][1] for driver in drivers]
        laps_dict = {driver: laps.pick_drivers(driver) for driver in drivers}

        # Adjust LapNumber to RaceLapNumber
        for driver in drivers:
            laps_dict[driver]['RaceLapNumber'] = laps_dict[driver]['LapNumber'] - 1

        # Mapping tire compound to colors
        tire_color_map = {'SOFT': 'red','MEDIUM': 'yellow','HARD': 'white','INTERMEDIATE': 'green','WET': 'blue', 'nan': 'white'}

        # Add a column for tire color in the laps data
        for driver in drivers:
            laps_dict[driver]['TireColor'] = laps_dict[driver]['Compound'].map(tire_color_map)

        # Create a function to format the lap times
        def format_lap_time(x, pos):
            minutes, seconds = divmod(x, 60)
            milliseconds = (seconds - int(seconds)) * 1000
            return f'{int(minutes):01}:{int(seconds):02}.{int(milliseconds):03}'

        def format_lap_time2(x):
            minutes, seconds = divmod(x, 60)
            milliseconds = (seconds - int(seconds)) * 1000
            return f'{int(minutes):01}:{int(seconds):02}.{int(milliseconds):03}'

        # Apply the formatter to the LapTime column
        for driver in drivers:
            laps_dict[driver]['LapTime_sec'] = laps_dict[driver]['LapTime'].dt.total_seconds()

        mean_dict = {driver: format_lap_time2((laps_dict[driver]['LapTime_sec']).mean()) for driver in drivers}

        plt.rcParams['figure.figsize'] = [10, 6]
        fig, ax = plt.subplots(1)
        fig.suptitle(f"{session.name.upper()} PACE {drivers[0]} - {drivers[1]}", size=18, verticalalignment='top', fontname='Verdana Pro', fontweight='bold')

        fig.text(0.045, 0.955, f'{grand_prix} GP ANALYSIS', fontsize=12, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center')
        ax.set_title('Powered by Marco Iurlandino', loc='right', size=10, verticalalignment='top', color='#D9D9D9') 

        for i, driver in enumerate(drivers):
            ax.plot(laps_dict[driver]['RaceLapNumber'], laps_dict[driver]['LapTime_sec'], label=driver, color=colors[i])

        # Add scatter points for tire colors
        for i, driver in enumerate(drivers):
            ax.scatter(laps_dict[driver]['RaceLapNumber'], laps_dict[driver]['LapTime_sec'], color=laps_dict[driver]['TireColor'], edgecolor=colors[i], zorder=5, s=20)

        # Add sections of SC or VSC
        min_lap = min([laps_dict[driver]['RaceLapNumber'].min() for driver in drivers])
        max_lap = max([laps_dict[driver]['RaceLapNumber'].max() for driver in drivers])
        sc_periods = []
        current_start = None
        for i, row in track_status.iterrows():
            if int(row['TrackStatus']) <= max_lap:
                status = int(row['TrackStatus'])
                lap = row['LapNumber']
                
                if status != 1:
                    if current_start is None:
                        current_start = lap
                else:
                    if current_start is not None:
                        sc_periods.append((current_start, lap - 1))
                        current_start = None

        if current_start is not None:
            sc_periods.append((current_start, track_status['LapNumber'].max()))

        for start, end in sc_periods:
            ax.axvspan(start - 0.5, end + 0.5, color='orange', alpha=0.08)

        ax.set(ylabel='LAP TIME', xlabel='LAPS')
        legend_elements = []
        dict_plot = []
        for i, driver in enumerate(drivers):
            legend_elements.append(plt.Line2D([0], [0], color=colors[i], lw=2, label=f"{driver} ({mean_dict[driver]})"))

        sorted_mean_dict = sorted(dict_plot, key=lambda x: x['Mean'])
        sorted_mean_list = []
        sorted_mean_list_sec = []
        driver_mean = []
        for x in sorted_mean_dict:
            sorted_mean_list.append(x['Mean'])
            sorted_mean_list_sec.append(x['Mean_sec'])
            driver_mean.append(x['Driver'])
        colors_mean = [data_pilot_color_different[driver][1] for driver in driver_mean]

        lighten_colors_mean = lighten_color(colors_mean,40)

        sorted_deg_dict = sorted(dict_plot, key=lambda x: x['Deg'])
        sorted_deg_list = []
        driver_deg = []
        for x in sorted_deg_dict:
            sorted_deg_list.append(x['Deg'])
            driver_deg.append(x['Driver'])
        colors_deg = [data_pilot_color_different[driver][1] for driver in driver_deg]
        lighten_colors_deg = lighten_color(colors_deg,40)
        ax.legend(handles=legend_elements, loc='lower left')

        # Set the formatter for y-axis to show minutes:seconds.milliseconds
        ax.yaxis.set_major_formatter(FuncFormatter(format_lap_time))
        ax.xaxis.set_major_locator(MultipleLocator(2))

        ax.set_xlim(left=1, right=max_lap)
        ax.yaxis.grid(True, which='major', linestyle='', color='black', zorder=-1000)
        ax.xaxis.grid(True, which='major', linestyle='', color='black', zorder=-1000)
        ax.yaxis.grid(True, which='minor', linestyle='', color='black', zorder=-1000)
        ax.xaxis.grid(True, which='minor', linestyle='', color='black', zorder=-1000)

        fig.text(0.5, 0.5, f'IURLA F1', fontsize=22, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center', ha='center', alpha=0.4)
        lap_times = {}
        
        def format_laptime(seconds):
            minutes = int(seconds // 60)
            remaining_seconds = seconds % 60
            return f"{minutes}:{remaining_seconds:06.3f}"
        
        data = []
        for driver in drivers:
            driver_laps = laps_dict[driver]
            for lap_time, lap_num in zip(driver_laps['LapTime'], driver_laps['RaceLapNumber']):
                seconds = lap_time.total_seconds()
                data.append({
                    'Driver': driver,
                    'Lap': int(lap_num),  # per asse X categoriale ordinato
                    'Time': seconds,
                    'FormattedTime': format_laptime(seconds)
                })
        df_long = pd.DataFrame(data)
        

        '''# Crea DataFrame con indice LapNumber (es: 1, 2, 3...)
        max_laps = max(len(laps) for laps in lap_times.values())
        df = pd.DataFrame({driver: pd.Series(times) for driver, times in lap_times.items()})
        df.index += 1  # Per iniziare da Lap 1

         # Trasforma il DataFrame in formato long per Altair
        df_long = df.reset_index().melt(id_vars='index', var_name='Driver', value_name='Time')
        df_long.rename(columns={'index': 'Lap'}, inplace=True)
'''
        # Calcolo min per asse Y
        y_min = df_long["Time"].min()
        y_max = df_long["Time"].max()

        # Crea scala colori personalizzata
        color_scale = alt.Scale(domain=drivers,
                                range=[data_pilot_color_different[d][1] for d in drivers])
        hover = alt.selection_point(
            fields=["Lap"],
            nearest=True,
            on="mouseover",
            empty=False,
            clear="mouseout")

        # Crea grafico Altair
        chart = alt.Chart(df_long).mark_line(strokeWidth=3.1, point=True).encode(
            x=alt.X('Lap:O', title='LAPS', axis=alt.Axis(labelAngle=0)),
            y=alt.Y('Time:Q', title='LAP TIMES', scale=alt.Scale(domain=[y_min, y_max])),
            color=alt.Color('Driver:N', scale=color_scale, legend=alt.Legend(title="DRIVERS"))
        )
     
        points = alt.Chart(df_long).mark_circle(size=70).encode(
            x='Lap:O',
            y='Time:Q',
            color=alt.Color('Driver:N', scale=color_scale, legend=None),
            tooltip=[
                alt.Tooltip('Driver:N', title='DRIVER'),
                alt.Tooltip('Lap:O', title='LAP'),
                alt.Tooltip('FormattedTime:N', title='LAP TIME')
            ]
        ).add_params(hover)

        # Grafico finale
        final_chart = (chart + points).properties(
            width=700,
            height=400,
            title="LAP TIME COMPARISON"
        )
        col1, col2, col3 = st.columns([1, 5.5, 1])
        with col2:
            st.altair_chart(final_chart, use_container_width=True)


    except Exception:
        logger.exception("Chart error")
        return None


def plot_top_speeds(session, grand_prix, year):
    try:
        fastf1.plotting.setup_mpl(color_scheme='fastf1', misc_mpl_mods=False)
        if year == 2026:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': "#47B44A", 'SAU': "#47B44A",
                        'Cadillac': '#4C4C4C'}

            dict_driver_team = {'ANT': 'Mercedes', 'RUS': 'Mercedes', 'VES': 'Mercedes',
                                'VER': 'Red Bull Racing', 'HAD': 'Red Bull Racing', 'MAX': 'Red Bull Racing', 'IWA': 'Red Bull Racing', 'TSU': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren', 'DUN': 'McLaren',
                                'LEC': 'Ferrari', 'HAM': 'Ferrari', 'GIO': 'Ferrari', 'BEG': 'Ferrari',
                                'LAW': 'RB', 'LIN': 'RB', 'LAW': 'Racing Bulls', 'HAD': 'Racing Bulls',
                                'GAS': 'Alpine', 'COL': 'Alpine', 'DOO': 'Alpine', 'HIR': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAI': 'Williams', 'BRO': 'Williams', 'MAR': 'Williams',
                                'OCO': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HIR': 'Haas F1 Team',
                                'HUL': 'Kick Sauber', 'BOR': 'Kick Sauber', 'ARO': 'Kick Sauber',
                                'PER': 'Cadillac', 'BOT': 'Cadillac'}
            data_pilot_color = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#00d2be'),           'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'HAD': ('-', '#0000FF'),   'IWA': ('--', '#5858fc'), 'TSU': ('--', '#5858fc'),
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#dc0000'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'LIN': ('-', '#2b4562'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00c5dd'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#ffffff'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', "#47B44A"),   'BOR': ('-', '#47B44A'),   'SHW': ('--', '#4C4C4C'), 'ZHO': ('--', '#006f62'), 'ARO': ('--', '#00E701'),
                                        'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})

            data_pilot_color_different = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#44fceb'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                                'VER': ('-', '#0000FF'),   'HAD': ('-', '#5858fc'),   'IWA': ('--', '#5858fc'), 'TSU': ('--','#5858fc'), 
                                                'NOR': ('-', '#ff8700'),   'PIA': ('-', '#fcb25d'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                                'LEC': ('-', '#dc0000'),   'HAM': ('-', '#ff5959'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                                'LAW': ('-', '#2b4562'),   'LIN': ('-', '#4a6685'),   'SAR': ('--', '#006f62'),
                                                'COL': ('-', '#fca4cc'),   'GAS': ('-', '#FE86BC'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                                'ALO': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   'DRU': ('--', '#006f62'),
                                                'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00A0DD'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                                'OCO': ('-', '#ffffff'),   'BEA': ('-', '#f7e6e6'),   'MAG': ('--', '#006f62'),
                                                'HUL': ('-', '#00E701'),   'BOR': ('-', '#6df76d'),   'SHW': ('--', '#00E701'), 'ARO': ('--', '#00E701'), 'ZHO': ('--', '#006f62'),
                                                'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})
            
        if year == 2025:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#00E701', 'SAU': '#00E701'}

            dict_driver_team = {'ANT': 'Mercedes', 'RUS': 'Mercedes', 'BOT': 'Mercedes', 'VES': 'Mercedes',
                                'VER': 'Red Bull Racing', 'TSU': 'Red Bull Racing', 'MAX': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'IWA': 'Red Bull Racing', 'LIN': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren', 'DUN': 'McLaren',
                                'LEC': 'Ferrari', 'HAM': 'Ferrari', 'GIO': 'Ferrari', 'BEG': 'Ferrari',
                                'LAW': 'RB', 'HAD': 'RB', 'LAW': 'Racing Bulls', 'HAD': 'Racing Bulls',
                                'GAS': 'Alpine', 'COL': 'Alpine', 'DOO': 'Alpine', 'HIR': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAI': 'Williams', 'BRO': 'Williams', 'MAR': 'Williams',
                                'OCO': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HIR': 'Haas F1 Team',
                                'HUL': 'Kick Sauber', 'BOR': 'Kick Sauber', 'ARO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#00d2be'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'TSU': ('-', '#0000FF'),   'PER': ('--', '#006f62'), 'IWA': ('--', '#5858fc'), 'LIN': ('--', '#5858fc'),
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#dc0000'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'HAD': ('-', '#2b4562'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00c5dd'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#ffffff'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', '#00E701'),   'BOR': ('-', '#00E701'),   'SHW': ('--', '#00E701'), 'ZHO': ('--', '#006f62'), 'ARO': ('--', '#00E701')})
        if year == 2024:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#00E701', 'SAU': '#00E701'}

            dict_driver_team = {'HAM': 'Mercedes', 'RUS': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'LAW': 'RB', 'TSU': 'RB', 'RIC': 'RB',
                                'GAS': 'Alpine', 'OCO': 'Alpine', 'DOO': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAR': 'Williams', 'COL': 'Williams',
                                'MAG': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HUL': 'Haas F1 Team',
                                'BOT': 'Kick Sauber', 'ZHO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'LAW': ('-', '#2b4562'),   'RIC': ('--', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00c5dd'),   'COL': ('--', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#ffffff'),   'BEA': ('--', '#ffffff'),
                                        'BOT': ('-', '#00E701'),   'ZHO': ('-', '#00E701')})  
        if year == 2023:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'RUS': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'LAW': 'RB', 'TSU': 'RB', 'RIC': 'RB', 'DEV': 'RB',
                                'GAS': 'Alpine', 'OCO': 'Alpine', 'DOO': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin',
                                'ALB': 'Williams', 'SAR': 'Williams',
                                'MAG': 'Haas F1 Team', 'HUL': 'Haas F1 Team',
                                'BOT': 'Kick Sauber', 'ZHO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'RIC': ('-', '#2b4562'),   'DEV': ('--', '#2b4562'), 'LAW': ('--', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),  
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#ffffff'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#5c0a0a')})  
        if year == 2022:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'RUS': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'RIC': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'GAS': 'RB', 'TSU': 'RB', 
                                'ALO': 'Alpine', 'OCO': 'Alpine', 
                                'VET': 'Aston Martin', 'STR': 'Aston Martin', 'HUL': 'Aston Martin',
                                'ALB': 'Williams', 'LAT': 'Williams', 'DEV': 'Williams',
                                'MAG': 'Haas F1 Team', 'MSC': 'Haas F1 Team',
                                'BOT': 'Kick Sauber', 'ZHO': 'Kick Sauber'} 
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#fca4cc'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'HUL': ('-', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   'DEV': ('-', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'MSC': ('-', '#ffffff'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#5c0a0a')})  
        if year == 2021:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'RIC': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'GAS': 'RB', 'TSU': 'RB', 
                                'ALO': 'Alpine', 'OCO': 'Alpine', 
                                'VET': 'Aston Martin', 'STR': 'Aston Martin',
                                'RUS': 'Williams', 'LAT': 'Williams',
                                'MAZ': 'Haas F1 Team', 'MSC': 'Haas F1 Team',
                                'RAI': 'Kick Sauber', 'GIO': 'Kick Sauber', 'KUB': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#fca4cc'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#006f62'),   
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   
                                        'MSC': ('-', '#ffffff'),   'MAZ': ('-', '#ffffff'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a'),   'KUB': ('-', '#5c0a0a')})  
        if year == 2020:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#fde910', 'ALP': '#fde910', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#fca4cc', 'AST': '#fca4cc',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'ALB': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'SAI': 'McLaren',
                                'LEC': 'Ferrari', 'VET': 'Ferrari', 
                                'GAS': 'RB', 'KVY': 'RB', 
                                'RIC': 'Alpine', 'OCO': 'Alpine', 
                                'PER': 'Aston Martin', 'STR': 'Aston Martin', 'HUL': 'Aston Martin',
                                'RUS': 'Williams', 'LAT': 'Williams', 'AIT': 'Williams',
                                'MAG': 'Haas F1 Team', 'GRO': 'Haas F1 Team', 'FIT': 'Haas F1 Team',
                                'RAI': 'Kick Sauber', 'GIO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#2b4562'),
                                        'OCO': ('-', '#fde910'),   'RIC': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#fca4cc'),   'HUL': ('-', '#fca4cc'),
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   'AIT': ('-', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),   'FIT': ('-', '#ffffff'),
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a')})    
        if year == 2019:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#fde910', 'ALP': '#fde910', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#fca4cc', 'AST': '#fca4cc',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'ALB': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'SAI': 'McLaren',
                                'LEC': 'Ferrari', 'VET': 'Ferrari', 
                                'GAS': 'RB', 'KVY': 'RB', 
                                'RIC': 'Alpine', 'HUL': 'Alpine', 
                                'PER': 'Aston Martin', 'STR': 'Aston Martin',
                                'RUS': 'Williams', 'KUB': 'Williams',
                                'MAG': 'Haas F1 Team', 'GRO': 'Haas F1 Team',
                                'RAI': 'Kick Sauber', 'GIO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#2b4562'),
                                        'HUL': ('-', '#fde910'),   'RIC': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#fca4cc'),   
                                        'RUS': ('-', '#00c5dd'),   'KUB': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a')})
        if year == 2018:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#fde910', 'ALP': '#fde910', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#fca4cc', 'AST': '#fca4cc',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'RIC': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'ALO': 'McLaren', 'VAN': 'McLaren',
                                'RAI': 'Ferrari', 'VET': 'Ferrari', 
                                'GAS': 'RB', 'HAR': 'RB', 
                                'SAI': 'Alpine', 'HUL': 'Alpine', 
                                'PER': 'Aston Martin', 'OCO': 'Aston Martin',
                                'STR': 'Williams', 'SIR': 'Williams',
                                'MAG': 'Haas F1 Team', 'GRO': 'Haas F1 Team',
                                'LEC': 'Kick Sauber', 'ERI': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'RIC': ('-', '#0000FF'),  
                                        'ALO': ('-', '#ff8700'),   'VAN': ('-', '#ff8700'),  
                                        'RAI': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'HAR': ('-', '#2b4562'),
                                        'HUL': ('-', '#fde910'),   'SAI': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'OCO': ('-', '#fca4cc'),   
                                        'STR': ('-', '#00c5dd'),   'SIR': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),  
                                        'LEC': ('-', '#5c0a0a'),   'ERI': ('-', '#5c0a0a')})


        laps = []
        drivers = session.drivers
        for driver in drivers:
            driver_lap = session.laps.pick_drivers(driver).pick_fastest()
            if driver_lap is not None:
                if not driver_lap.empty:
                    laps.append(driver_lap)

        finishing_order = [
            session.get_driver(i)["Abbreviation"]
            for i in drivers
            if session.laps.pick_drivers(i).pick_fastest() is not None
            and not session.laps.pick_drivers(i).pick_fastest().empty]
        #Now we get the telemetry for each driver
        telemetry = []
        for lap in laps:
            try:
                driver_car_data = lap.get_car_data(pad=1, pad_side='both')
                driver_pos_data = lap.get_pos_data(pad=1, pad_side='both')
                merged_data = driver_car_data.merge_channels(driver_pos_data)
                # slice again to remove the padding and interpolate the exact first and last value
                merged_data = merged_data.slice_by_lap(lap, interpolate_edges=True)
                telemetry.append(merged_data.add_distance())
            except: pass

        speeds = []
        valid_drivers = []
        for idx, tel in enumerate(telemetry):
            try:
                max_speed = tel['Speed'].max()
                if max_speed > 0:
                    speeds.append(max_speed)
                    valid_drivers.append(finishing_order[idx])
            except:
                pass

        finishing_order = valid_drivers
        #speeds.append(0.1)

        #Let's find team's colors
        dict_top_speed = {}
        dict_top = {}
        i = 0
        try:
            while i < len(speeds):
                if speeds[i] == max(speeds):
                    dict_top_speed[finishing_order[i]] = [speeds[i], data_pilot_color[finishing_order[i]][1]]
                    dict_top[finishing_order[i]] = speeds[i]
                    speeds.pop(i)
                    finishing_order.pop(i)
                    laps.pop(i)
                    i=0
                else:
                    i+=1
        except: pass

        driver_list = []
        vel_list = []
        driver_colors = []
        for k,v in dict_top_speed.items():
            driver_list.append(k)
            vel_list.append(v[0])
            driver_colors.append(v[1])

        ###########################################################
        #results


        lighten_colors = lighten_color(driver_colors,40)
        ##############################################################################
        # Now, we can plot all the data
        fig, ax = plt.subplots(1, figsize=(16, 8.5))
        bar_width = 0.8
        bar_container = ax.bar(driver_list, vel_list, color=driver_colors, edgecolor=lighten_colors, linewidth=2.5, width=bar_width)
        ax.set(ylim=(min(vel_list)-3, max(vel_list)+5))
        #ax.set_ylabel('TOP SPEED (km/h)',fontsize=15)
        ax.bar_label(bar_container, fmt='{:,.0f}', fontsize=13, fontname='Verdana Pro', padding=2)
        ax.set_yticks(range(int(min(vel_list)) - 3, int(max(vel_list)) + 5, 2))
        ax.tick_params(axis='y', labelsize=13)
        plt.suptitle(f"TOP SPEEDS (FASTEST LAP)\n{session.name.upper()}", size=22, verticalalignment='top', fontname='Verdana Pro', fontweight='bold')
        '''flag_img = mpimg.imread(f'C:/Users/Marcoiurla/OneDrive - Politecnico di Torino/Desktop/QUANTUM ANALYTICS/2025/{SAVE_CART}/{SAVE_CART[3:]}.png')
        imagebox = OffsetImage(flag_img, zoom=0.07)  # Modifica zoom se necessario
        ab = AnnotationBbox(imagebox, (0.05, 0.95), xycoords='figure fraction', frameon=False)
        fig.add_artist(ab)'''
        fig.text(0.05, 0.95, f'{grand_prix} GP ANALYSIS', fontsize=18, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center')

        ax.set_title('Powered by Marco Iurlandino', loc='left', size=14, verticalalignment='top', color='#D9D9D9') 
        ax.set_xticks(driver_list, minor=True)
        for xtick, color, edge_color in zip(ax.get_xticklabels(), driver_colors, lighten_colors):
            xtick.set_color(edge_color)
            xtick.set_path_effects([PathEffects.withStroke(linewidth=2, foreground=color)])
        plt.xticks(rotation=-15, ha='center', fontsize=12.5)  
        ax.yaxis.grid(True, which='minor', linestyle='', color='black', zorder=-1000)
        plt.grid(False)
        fig.text(0.5, 0.65, f'IURLA F1', fontsize=35, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center', ha='center', alpha=0.4)
        return fig
    except Exception:
        logger.exception("Chart error")
        return None

def plot_ideal_lap(session, grand_prix, year):
    try:
        fastf1.plotting.setup_mpl(color_scheme='fastf1', misc_mpl_mods=False)
        if year == 2026:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': "#47B44A", 'SAU': "#47B44A",
                        'Cadillac': '#4C4C4C'}

            dict_driver_team = {'ANT': 'Mercedes', 'RUS': 'Mercedes', 'VES': 'Mercedes',
                                'VER': 'Red Bull Racing', 'HAD': 'Red Bull Racing', 'MAX': 'Red Bull Racing', 'IWA': 'Red Bull Racing', 'TSU': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren', 'DUN': 'McLaren',
                                'LEC': 'Ferrari', 'HAM': 'Ferrari', 'GIO': 'Ferrari', 'BEG': 'Ferrari',
                                'LAW': 'RB', 'LIN': 'RB', 'LAW': 'Racing Bulls', 'HAD': 'Racing Bulls',
                                'GAS': 'Alpine', 'COL': 'Alpine', 'DOO': 'Alpine', 'HIR': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAI': 'Williams', 'BRO': 'Williams', 'MAR': 'Williams',
                                'OCO': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HIR': 'Haas F1 Team',
                                'HUL': 'Kick Sauber', 'BOR': 'Kick Sauber', 'ARO': 'Kick Sauber',
                                'PER': 'Cadillac', 'BOT': 'Cadillac'}
            data_pilot_color = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#00d2be'),           'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'HAD': ('-', '#0000FF'),   'IWA': ('--', '#5858fc'), 'TSU': ('--', '#5858fc'),
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#dc0000'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'LIN': ('-', '#2b4562'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00c5dd'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#ffffff'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', "#47B44A"),   'BOR': ('-', '#47B44A'),   'SHW': ('--', '#4C4C4C'), 'ZHO': ('--', '#006f62'), 'ARO': ('--', '#00E701'),
                                        'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})

            data_pilot_color_different = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#44fceb'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                                'VER': ('-', '#0000FF'),   'HAD': ('-', '#5858fc'),   'IWA': ('--', '#5858fc'), 'TSU': ('--','#5858fc'), 
                                                'NOR': ('-', '#ff8700'),   'PIA': ('-', '#fcb25d'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                                'LEC': ('-', '#dc0000'),   'HAM': ('-', '#ff5959'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                                'LAW': ('-', '#2b4562'),   'LIN': ('-', '#4a6685'),   'SAR': ('--', '#006f62'),
                                                'COL': ('-', '#fca4cc'),   'GAS': ('-', '#FE86BC'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                                'ALO': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   'DRU': ('--', '#006f62'),
                                                'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00A0DD'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                                'OCO': ('-', '#ffffff'),   'BEA': ('-', '#f7e6e6'),   'MAG': ('--', '#006f62'),
                                                'HUL': ('-', '#00E701'),   'BOR': ('-', '#6df76d'),   'SHW': ('--', '#00E701'), 'ARO': ('--', '#00E701'), 'ZHO': ('--', '#006f62'),
                                                'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})
            
        if year == 2025:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#00E701', 'SAU': '#00E701'}

            dict_driver_team = {'ANT': 'Mercedes', 'RUS': 'Mercedes', 'BOT': 'Mercedes', 'VES': 'Mercedes',
                                'VER': 'Red Bull Racing', 'TSU': 'Red Bull Racing', 'MAX': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'IWA': 'Red Bull Racing', 'LIN': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren', 'DUN': 'McLaren',
                                'LEC': 'Ferrari', 'HAM': 'Ferrari', 'GIO': 'Ferrari', 'BEG': 'Ferrari',
                                'LAW': 'RB', 'HAD': 'RB', 'LAW': 'Racing Bulls', 'HAD': 'Racing Bulls',
                                'GAS': 'Alpine', 'COL': 'Alpine', 'DOO': 'Alpine', 'HIR': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAI': 'Williams', 'BRO': 'Williams', 'MAR': 'Williams',
                                'OCO': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HIR': 'Haas F1 Team',
                                'HUL': 'Kick Sauber', 'BOR': 'Kick Sauber', 'ARO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#00d2be'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'TSU': ('-', '#0000FF'),   'PER': ('--', '#006f62'), 'IWA': ('--', '#5858fc'), 'LIN': ('--', '#5858fc'),
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#dc0000'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'HAD': ('-', '#2b4562'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00c5dd'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#ffffff'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', '#00E701'),   'BOR': ('-', '#00E701'),   'SHW': ('--', '#00E701'), 'ZHO': ('--', '#006f62'), 'ARO': ('--', '#00E701')})
        if year == 2024:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#00E701', 'SAU': '#00E701'}

            dict_driver_team = {'HAM': 'Mercedes', 'RUS': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'LAW': 'RB', 'TSU': 'RB', 'RIC': 'RB',
                                'GAS': 'Alpine', 'OCO': 'Alpine', 'DOO': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAR': 'Williams', 'COL': 'Williams',
                                'MAG': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HUL': 'Haas F1 Team',
                                'BOT': 'Kick Sauber', 'ZHO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'LAW': ('-', '#2b4562'),   'RIC': ('--', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00c5dd'),   'COL': ('--', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#ffffff'),   'BEA': ('--', '#ffffff'),
                                        'BOT': ('-', '#00E701'),   'ZHO': ('-', '#00E701')})  
        if year == 2023:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'RUS': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'LAW': 'RB', 'TSU': 'RB', 'RIC': 'RB', 'DEV': 'RB',
                                'GAS': 'Alpine', 'OCO': 'Alpine', 'DOO': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin',
                                'ALB': 'Williams', 'SAR': 'Williams',
                                'MAG': 'Haas F1 Team', 'HUL': 'Haas F1 Team',
                                'BOT': 'Kick Sauber', 'ZHO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'RIC': ('-', '#2b4562'),   'DEV': ('--', '#2b4562'), 'LAW': ('--', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),  
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#ffffff'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#5c0a0a')})  
        if year == 2022:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'RUS': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'RIC': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'GAS': 'RB', 'TSU': 'RB', 
                                'ALO': 'Alpine', 'OCO': 'Alpine', 
                                'VET': 'Aston Martin', 'STR': 'Aston Martin', 'HUL': 'Aston Martin',
                                'ALB': 'Williams', 'LAT': 'Williams', 'DEV': 'Williams',
                                'MAG': 'Haas F1 Team', 'MSC': 'Haas F1 Team',
                                'BOT': 'Kick Sauber', 'ZHO': 'Kick Sauber'} 
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#fca4cc'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'HUL': ('-', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   'DEV': ('-', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'MSC': ('-', '#ffffff'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#5c0a0a')})  
        if year == 2021:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'RIC': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'GAS': 'RB', 'TSU': 'RB', 
                                'ALO': 'Alpine', 'OCO': 'Alpine', 
                                'VET': 'Aston Martin', 'STR': 'Aston Martin',
                                'RUS': 'Williams', 'LAT': 'Williams',
                                'MAZ': 'Haas F1 Team', 'MSC': 'Haas F1 Team',
                                'RAI': 'Kick Sauber', 'GIO': 'Kick Sauber', 'KUB': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#fca4cc'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#006f62'),   
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   
                                        'MSC': ('-', '#ffffff'),   'MAZ': ('-', '#ffffff'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a'),   'KUB': ('-', '#5c0a0a')})  
        if year == 2020:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#fde910', 'ALP': '#fde910', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#fca4cc', 'AST': '#fca4cc',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'ALB': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'SAI': 'McLaren',
                                'LEC': 'Ferrari', 'VET': 'Ferrari', 
                                'GAS': 'RB', 'KVY': 'RB', 
                                'RIC': 'Alpine', 'OCO': 'Alpine', 
                                'PER': 'Aston Martin', 'STR': 'Aston Martin', 'HUL': 'Aston Martin',
                                'RUS': 'Williams', 'LAT': 'Williams', 'AIT': 'Williams',
                                'MAG': 'Haas F1 Team', 'GRO': 'Haas F1 Team', 'FIT': 'Haas F1 Team',
                                'RAI': 'Kick Sauber', 'GIO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#2b4562'),
                                        'OCO': ('-', '#fde910'),   'RIC': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#fca4cc'),   'HUL': ('-', '#fca4cc'),
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   'AIT': ('-', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),   'FIT': ('-', '#ffffff'),
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a')})    
        if year == 2019:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#fde910', 'ALP': '#fde910', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#fca4cc', 'AST': '#fca4cc',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'ALB': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'SAI': 'McLaren',
                                'LEC': 'Ferrari', 'VET': 'Ferrari', 
                                'GAS': 'RB', 'KVY': 'RB', 
                                'RIC': 'Alpine', 'HUL': 'Alpine', 
                                'PER': 'Aston Martin', 'STR': 'Aston Martin',
                                'RUS': 'Williams', 'KUB': 'Williams',
                                'MAG': 'Haas F1 Team', 'GRO': 'Haas F1 Team',
                                'RAI': 'Kick Sauber', 'GIO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#2b4562'),
                                        'HUL': ('-', '#fde910'),   'RIC': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#fca4cc'),   
                                        'RUS': ('-', '#00c5dd'),   'KUB': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a')})
        if year == 2018:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#fde910', 'ALP': '#fde910', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#fca4cc', 'AST': '#fca4cc',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'RIC': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'ALO': 'McLaren', 'VAN': 'McLaren',
                                'RAI': 'Ferrari', 'VET': 'Ferrari', 
                                'GAS': 'RB', 'HAR': 'RB', 
                                'SAI': 'Alpine', 'HUL': 'Alpine', 
                                'PER': 'Aston Martin', 'OCO': 'Aston Martin',
                                'STR': 'Williams', 'SIR': 'Williams',
                                'MAG': 'Haas F1 Team', 'GRO': 'Haas F1 Team',
                                'LEC': 'Kick Sauber', 'ERI': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'RIC': ('-', '#0000FF'),  
                                        'ALO': ('-', '#ff8700'),   'VAN': ('-', '#ff8700'),  
                                        'RAI': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'HAR': ('-', '#2b4562'),
                                        'HUL': ('-', '#fde910'),   'SAI': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'OCO': ('-', '#fca4cc'),   
                                        'STR': ('-', '#00c5dd'),   'SIR': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),  
                                        'LEC': ('-', '#5c0a0a'),   'ERI': ('-', '#5c0a0a')})

        point_finishers = session.drivers #['VER', 'PER', 'LEC', 'SAI', 'HAM', 'RUS', 'NOR', 'PIA', 'ALO', 'STR', 'ALB', 'COL', 'GAS', 'TSU','RIC','BOT','ZHO','HUL'] 
        drivers_laps = session.laps.pick_drivers(point_finishers)
        # Seaborn doesn't have proper timedelta support so we have to convert timedelta to float (in seconds)
        drivers_laps["LapTime(s)"] = drivers_laps["LapTime"].dt.total_seconds()
        drivers_laps['Sector1Time'] = drivers_laps['Sector1Time'].dt.total_seconds()
        drivers_laps['Sector2Time'] = drivers_laps['Sector2Time'].dt.total_seconds()
        drivers_laps['Sector3Time'] = drivers_laps['Sector3Time'].dt.total_seconds()
        ##############################################################
        ##############################################################

        dict_sectors = {}
        dict_mean_sector1 = {}
        dict_mean_sector2 = {}
        dict_mean_sector3 = {}
        for lap in drivers_laps.iterlaps():
            driver = lap[1]['Driver']
            if driver not in dict_sectors.keys():
                if np.isnan(lap[1]['Sector1Time']):
                    dict_sectors[driver] = [500, lap[1]['Sector2Time'], lap[1]['Sector3Time']]

                    dict_mean_sector1[driver] = [26]
                    dict_mean_sector2[driver] = [lap[1]['Sector2Time']]
                    dict_mean_sector3[driver] = [lap[1]['Sector3Time']]
                    if np.isnan(lap[1]['Sector2Time']):
                        dict_sectors[driver][1] = 500
                        dict_mean_sector2[driver] = [38]
                    if np.isnan(lap[1]['Sector3Time']):
                        dict_sectors[driver][2] = 500
                        dict_mean_sector3[driver] = [25]
                    
                else:
                    dict_sectors[driver] = [lap[1]['Sector1Time'], lap[1]['Sector2Time'], lap[1]['Sector3Time']]

                    dict_mean_sector1[driver] = [lap[1]['Sector1Time']]
                    dict_mean_sector2[driver] = [lap[1]['Sector2Time']]
                    dict_mean_sector3[driver] = [lap[1]['Sector3Time']]
            else:
                if np.isnan(lap[1]['Sector1Time']):
                    lap[1]['Sector1Time'] = 500
                    if lap[1]['Sector1Time'] < dict_sectors[driver][0]:
                        dict_sectors[driver][0] = lap[1]['Sector1Time']
                    if lap[1]['Sector2Time'] < dict_sectors[driver][1]:
                        dict_sectors[driver][1] = lap[1]['Sector2Time']
                    if lap[1]['Sector3Time'] < dict_sectors[driver][2]:
                        dict_sectors[driver][2] = lap[1]['Sector3Time']

                    dict_mean_sector2[driver].append(lap[1]['Sector2Time'])
                    dict_mean_sector3[driver].append(lap[1]['Sector3Time'])

                elif np.isnan(lap[1]['Sector2Time']):
                    lap[1]['Sector2Time'] = 500
                    if lap[1]['Sector1Time'] < dict_sectors[driver][0]:
                        dict_sectors[driver][0] = lap[1]['Sector1Time']
                    if lap[1]['Sector2Time'] < dict_sectors[driver][1]:
                        dict_sectors[driver][1] = lap[1]['Sector2Time']
                    if lap[1]['Sector3Time'] < dict_sectors[driver][2]:
                        dict_sectors[driver][2] = lap[1]['Sector3Time']

                    dict_mean_sector1[driver].append(lap[1]['Sector1Time'])
                    dict_mean_sector3[driver].append(lap[1]['Sector3Time'])

                elif np.isnan(lap[1]['Sector3Time']):
                    lap[1]['Sector3Time'] = 500
                    if lap[1]['Sector1Time'] < dict_sectors[driver][0]:
                        dict_sectors[driver][0] = lap[1]['Sector1Time']
                    if lap[1]['Sector2Time'] < dict_sectors[driver][1]:
                        dict_sectors[driver][1] = lap[1]['Sector2Time']
                    if lap[1]['Sector3Time'] < dict_sectors[driver][2]:
                        dict_sectors[driver][2] = lap[1]['Sector3Time']

                    dict_mean_sector1[driver].append(lap[1]['Sector1Time'])
                    dict_mean_sector2[driver].append(lap[1]['Sector2Time'])

                else:
                    if lap[1]['Sector1Time'] < dict_sectors[driver][0]:
                        dict_sectors[driver][0] = lap[1]['Sector1Time']
                    if lap[1]['Sector2Time'] < dict_sectors[driver][1]:
                        dict_sectors[driver][1] = lap[1]['Sector2Time']
                    if lap[1]['Sector3Time'] < dict_sectors[driver][2]:
                        dict_sectors[driver][2] = lap[1]['Sector3Time']

                    dict_mean_sector1[driver].append(lap[1]['Sector1Time'])
                    dict_mean_sector2[driver].append(lap[1]['Sector2Time'])
                    dict_mean_sector3[driver].append(lap[1]['Sector3Time'])



        list_sectors = []
        i=0
        for driver,list in dict_sectors.items():
            list_sectors.append({'Driver': driver, 'S1': list[0], 'S2': list[1], 'S3': list[2]})

        ###############################################################################

        sorted_S1 = sorted(list_sectors, key=lambda x: x['S1'])
        sorted_S1_list = []
        drivers_S1 = []
        for x in sorted_S1:
            if x['S1']<90:
                sorted_S1_list.append(x['S1'])
                drivers_S1.append(x['Driver'])
        colors_S1 = [data_pilot_color[driver][1] for driver in drivers_S1]

        ###############################################################################

        sorted_S2 = sorted(list_sectors, key=lambda x: x['S2'])
        sorted_S2_list = []
        drivers_S2 = []
        for x in sorted_S2:
            if x['S2']<90:
                sorted_S2_list.append(x['S2'])
                drivers_S2.append(x['Driver'])
        colors_S2 = [data_pilot_color[driver][1] for driver in drivers_S2]

        ###############################################################################

        sorted_S3 = sorted(list_sectors, key=lambda x: x['S3'])
        sorted_S3_list = []
        drivers_S3 = []
        for x in sorted_S3:
            if x['S3']<90:
                sorted_S3_list.append(x['S3'])
                drivers_S3.append(x['Driver'])
        colors_S3 = [data_pilot_color[driver][1] for driver in drivers_S3]

        lighten_colors_1 = lighten_color(colors_S1,40)
        lighten_colors_2 = lighten_color(colors_S2,40)
        lighten_colors_3 = lighten_color(colors_S3,40)

        ideal_laps = {}

        for i, driver in enumerate(drivers_S1):
            best_S1 = sorted_S1_list[i]
            best_S2 = sorted_S2_list[drivers_S2.index(driver)]
            best_S3 = sorted_S3_list[drivers_S3.index(driver)]
            ideal_lap_time = best_S1 + best_S2 + best_S3
            ideal_laps[driver] = ideal_lap_time

        # Ordina i piloti in base al tempo sul giro ideale (dal più veloce al più lento)
        sorted_ideal_laps = dict(sorted(ideal_laps.items(), key=lambda item: item[1]))
        list_laps = []
        list_drivers = []
        for driver,lap in sorted_ideal_laps.items():
            list_laps.append(lap)
            list_drivers.append(driver)

        # Converte i tempi in formato m:s.ms e calcola i delta
        fastest_time = list_laps[0]
        slowest_time = list_laps[-1]
        formatted_times = []
        deltas = []

        for lap_time in sorted_ideal_laps.values():
            try:
                minutes = int(lap_time // 60)
                seconds = lap_time % 60
                formatted_time = f"{minutes}:{seconds:06.3f}"
                formatted_times.append(formatted_time)
                delta = lap_time - fastest_time
                deltas.append(f"(+{delta:.3f}s)" if delta > 0 else "(FASTEST)")
            except: pass


        ########################################################################################
        fig, ax = plt.subplots(figsize=(9, 7.5))  
        drivers = list_drivers
        lap_times = list_laps
        colors = [data_pilot_color[driver][1] for driver in list_drivers]
        lighten_colors = lighten_color(colors,40)
        bars = ax.barh(drivers, lap_times, color=colors, edgecolor=lighten_colors, linewidth=1.5)
        for i, (bar, time_str, delta) in enumerate(zip(bars, formatted_times, deltas)):
            ax.text(bar.get_width() + 0.05, bar.get_y() + bar.get_height() / 2, f"{time_str} {delta}", va='center', ha='left', fontsize=10, fontname='Verdana Pro')

        x_min = fastest_time
        x_max = slowest_time + 1.5
        ax.set_xlim(x_min, x_max)
        ax.set_xticks([])
        plt.suptitle(f"IDEAL LAP TIMES\n{session.name.upper()}", size=16, verticalalignment='top', fontname='Verdana Pro', fontweight='bold')
        '''flag_img = mpimg.imread(f'C:/Users/Marcoiurla/OneDrive - Politecnico di Torino/Desktop/QUANTUM ANALYTICS/2025/{SAVE_CART}/{SAVE_CART[3:]}.png')
        imagebox = OffsetImage(flag_img, zoom=0.04)  # Modifica zoom se necessario
        ab = AnnotationBbox(imagebox, (0.05, 0.95), xycoords='figure fraction', frameon=False)
        fig.add_artist(ab)'''
        fig.text(0.05, 0.955, f'{grand_prix} GP ANALYSIS', fontsize=14, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center')

        ax.set_title('Powered by Marco Iurlandino', loc='left', size=11, verticalalignment='top', color='#D9D9D9')
        ax.invert_yaxis()  # Il miglior tempo in alto
        ax.grid(True, axis='x', linestyle='--', alpha=0.7)
        for ytick, color, edge_color in zip(ax.get_yticklabels(), colors, lighten_colors):
            ytick.set_color(edge_color)
            ytick.set_path_effects([PathEffects.withStroke(linewidth=1, foreground=color)])

        fig.text(0.5, 0.5, f'IURLA F1', fontsize=28, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center', ha='center', alpha=0.4)
        return fig
    except Exception:
        logger.exception("Chart error")
        return None

def plot_best_sectors(session, grand_prix, year):
    try:
        fastf1.plotting.setup_mpl(color_scheme='fastf1', misc_mpl_mods=False)
        if year == 2026:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': "#47B44A", 'SAU': "#47B44A",
                        'Cadillac': '#4C4C4C'}

            dict_driver_team = {'ANT': 'Mercedes', 'RUS': 'Mercedes', 'VES': 'Mercedes',
                                'VER': 'Red Bull Racing', 'HAD': 'Red Bull Racing', 'MAX': 'Red Bull Racing', 'IWA': 'Red Bull Racing', 'TSU': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren', 'DUN': 'McLaren',
                                'LEC': 'Ferrari', 'HAM': 'Ferrari', 'GIO': 'Ferrari', 'BEG': 'Ferrari',
                                'LAW': 'RB', 'LIN': 'RB', 'LAW': 'Racing Bulls', 'HAD': 'Racing Bulls',
                                'GAS': 'Alpine', 'COL': 'Alpine', 'DOO': 'Alpine', 'HIR': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAI': 'Williams', 'BRO': 'Williams', 'MAR': 'Williams',
                                'OCO': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HIR': 'Haas F1 Team',
                                'HUL': 'Kick Sauber', 'BOR': 'Kick Sauber', 'ARO': 'Kick Sauber',
                                'PER': 'Cadillac', 'BOT': 'Cadillac'}
            data_pilot_color = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#00d2be'),           'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'HAD': ('-', '#0000FF'),   'IWA': ('--', '#5858fc'), 'TSU': ('--', '#5858fc'),
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#dc0000'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'LIN': ('-', '#2b4562'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00c5dd'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#ffffff'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', "#47B44A"),   'BOR': ('-', '#47B44A'),   'SHW': ('--', '#4C4C4C'), 'ZHO': ('--', '#006f62'), 'ARO': ('--', '#00E701'),
                                        'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})

            data_pilot_color_different = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#44fceb'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                                'VER': ('-', '#0000FF'),   'HAD': ('-', '#5858fc'),   'IWA': ('--', '#5858fc'), 'TSU': ('--','#5858fc'), 
                                                'NOR': ('-', '#ff8700'),   'PIA': ('-', '#fcb25d'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                                'LEC': ('-', '#dc0000'),   'HAM': ('-', '#ff5959'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                                'LAW': ('-', '#2b4562'),   'LIN': ('-', '#4a6685'),   'SAR': ('--', '#006f62'),
                                                'COL': ('-', '#fca4cc'),   'GAS': ('-', '#FE86BC'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                                'ALO': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   'DRU': ('--', '#006f62'),
                                                'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00A0DD'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                                'OCO': ('-', '#ffffff'),   'BEA': ('-', '#f7e6e6'),   'MAG': ('--', '#006f62'),
                                                'HUL': ('-', '#00E701'),   'BOR': ('-', '#6df76d'),   'SHW': ('--', '#00E701'), 'ARO': ('--', '#00E701'), 'ZHO': ('--', '#006f62'),
                                                'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})
            
        if year == 2025:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#00E701', 'SAU': '#00E701'}

            dict_driver_team = {'ANT': 'Mercedes', 'RUS': 'Mercedes', 'BOT': 'Mercedes', 'VES': 'Mercedes',
                                'VER': 'Red Bull Racing', 'TSU': 'Red Bull Racing', 'MAX': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'IWA': 'Red Bull Racing', 'LIN': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren', 'DUN': 'McLaren',
                                'LEC': 'Ferrari', 'HAM': 'Ferrari', 'GIO': 'Ferrari', 'BEG': 'Ferrari',
                                'LAW': 'RB', 'HAD': 'RB', 'LAW': 'Racing Bulls', 'HAD': 'Racing Bulls',
                                'GAS': 'Alpine', 'COL': 'Alpine', 'DOO': 'Alpine', 'HIR': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAI': 'Williams', 'BRO': 'Williams', 'MAR': 'Williams',
                                'OCO': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HIR': 'Haas F1 Team',
                                'HUL': 'Kick Sauber', 'BOR': 'Kick Sauber', 'ARO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#00d2be'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'TSU': ('-', '#0000FF'),   'PER': ('--', '#006f62'), 'IWA': ('--', '#5858fc'), 'LIN': ('--', '#5858fc'),
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#dc0000'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'HAD': ('-', '#2b4562'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00c5dd'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#ffffff'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', '#00E701'),   'BOR': ('-', '#00E701'),   'SHW': ('--', '#00E701'), 'ZHO': ('--', '#006f62'), 'ARO': ('--', '#00E701')})
        if year == 2024:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#00E701', 'SAU': '#00E701'}

            dict_driver_team = {'HAM': 'Mercedes', 'RUS': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'LAW': 'RB', 'TSU': 'RB', 'RIC': 'RB',
                                'GAS': 'Alpine', 'OCO': 'Alpine', 'DOO': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAR': 'Williams', 'COL': 'Williams',
                                'MAG': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HUL': 'Haas F1 Team',
                                'BOT': 'Kick Sauber', 'ZHO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'LAW': ('-', '#2b4562'),   'RIC': ('--', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00c5dd'),   'COL': ('--', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#ffffff'),   'BEA': ('--', '#ffffff'),
                                        'BOT': ('-', '#00E701'),   'ZHO': ('-', '#00E701')})  
        if year == 2023:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'RUS': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'LAW': 'RB', 'TSU': 'RB', 'RIC': 'RB', 'DEV': 'RB',
                                'GAS': 'Alpine', 'OCO': 'Alpine', 'DOO': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin',
                                'ALB': 'Williams', 'SAR': 'Williams',
                                'MAG': 'Haas F1 Team', 'HUL': 'Haas F1 Team',
                                'BOT': 'Kick Sauber', 'ZHO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'RIC': ('-', '#2b4562'),   'DEV': ('--', '#2b4562'), 'LAW': ('--', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),  
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#ffffff'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#5c0a0a')})  
        if year == 2022:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'RUS': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'RIC': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'GAS': 'RB', 'TSU': 'RB', 
                                'ALO': 'Alpine', 'OCO': 'Alpine', 
                                'VET': 'Aston Martin', 'STR': 'Aston Martin', 'HUL': 'Aston Martin',
                                'ALB': 'Williams', 'LAT': 'Williams', 'DEV': 'Williams',
                                'MAG': 'Haas F1 Team', 'MSC': 'Haas F1 Team',
                                'BOT': 'Kick Sauber', 'ZHO': 'Kick Sauber'} 
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#fca4cc'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'HUL': ('-', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   'DEV': ('-', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'MSC': ('-', '#ffffff'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#5c0a0a')})  
        if year == 2021:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'RIC': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'GAS': 'RB', 'TSU': 'RB', 
                                'ALO': 'Alpine', 'OCO': 'Alpine', 
                                'VET': 'Aston Martin', 'STR': 'Aston Martin',
                                'RUS': 'Williams', 'LAT': 'Williams',
                                'MAZ': 'Haas F1 Team', 'MSC': 'Haas F1 Team',
                                'RAI': 'Kick Sauber', 'GIO': 'Kick Sauber', 'KUB': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#fca4cc'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#006f62'),   
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   
                                        'MSC': ('-', '#ffffff'),   'MAZ': ('-', '#ffffff'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a'),   'KUB': ('-', '#5c0a0a')})  
        if year == 2020:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#fde910', 'ALP': '#fde910', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#fca4cc', 'AST': '#fca4cc',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'ALB': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'SAI': 'McLaren',
                                'LEC': 'Ferrari', 'VET': 'Ferrari', 
                                'GAS': 'RB', 'KVY': 'RB', 
                                'RIC': 'Alpine', 'OCO': 'Alpine', 
                                'PER': 'Aston Martin', 'STR': 'Aston Martin', 'HUL': 'Aston Martin',
                                'RUS': 'Williams', 'LAT': 'Williams', 'AIT': 'Williams',
                                'MAG': 'Haas F1 Team', 'GRO': 'Haas F1 Team', 'FIT': 'Haas F1 Team',
                                'RAI': 'Kick Sauber', 'GIO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#2b4562'),
                                        'OCO': ('-', '#fde910'),   'RIC': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#fca4cc'),   'HUL': ('-', '#fca4cc'),
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   'AIT': ('-', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),   'FIT': ('-', '#ffffff'),
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a')})    
        if year == 2019:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#fde910', 'ALP': '#fde910', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#fca4cc', 'AST': '#fca4cc',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'ALB': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'SAI': 'McLaren',
                                'LEC': 'Ferrari', 'VET': 'Ferrari', 
                                'GAS': 'RB', 'KVY': 'RB', 
                                'RIC': 'Alpine', 'HUL': 'Alpine', 
                                'PER': 'Aston Martin', 'STR': 'Aston Martin',
                                'RUS': 'Williams', 'KUB': 'Williams',
                                'MAG': 'Haas F1 Team', 'GRO': 'Haas F1 Team',
                                'RAI': 'Kick Sauber', 'GIO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#2b4562'),
                                        'HUL': ('-', '#fde910'),   'RIC': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#fca4cc'),   
                                        'RUS': ('-', '#00c5dd'),   'KUB': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a')})
        if year == 2018:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#fde910', 'ALP': '#fde910', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#fca4cc', 'AST': '#fca4cc',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'RIC': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'ALO': 'McLaren', 'VAN': 'McLaren',
                                'RAI': 'Ferrari', 'VET': 'Ferrari', 
                                'GAS': 'RB', 'HAR': 'RB', 
                                'SAI': 'Alpine', 'HUL': 'Alpine', 
                                'PER': 'Aston Martin', 'OCO': 'Aston Martin',
                                'STR': 'Williams', 'SIR': 'Williams',
                                'MAG': 'Haas F1 Team', 'GRO': 'Haas F1 Team',
                                'LEC': 'Kick Sauber', 'ERI': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'RIC': ('-', '#0000FF'),  
                                        'ALO': ('-', '#ff8700'),   'VAN': ('-', '#ff8700'),  
                                        'RAI': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'HAR': ('-', '#2b4562'),
                                        'HUL': ('-', '#fde910'),   'SAI': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'OCO': ('-', '#fca4cc'),   
                                        'STR': ('-', '#00c5dd'),   'SIR': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),  
                                        'LEC': ('-', '#5c0a0a'),   'ERI': ('-', '#5c0a0a')})

        point_finishers = session.drivers #['VER', 'PER', 'LEC', 'SAI', 'HAM', 'RUS', 'NOR', 'PIA', 'ALO', 'STR', 'ALB', 'COL', 'GAS', 'TSU','RIC','BOT','ZHO','HUL'] 
        drivers_laps = session.laps.pick_drivers(point_finishers)
        # Seaborn doesn't have proper timedelta support so we have to convert timedelta to float (in seconds)
        drivers_laps["LapTime(s)"] = drivers_laps["LapTime"].dt.total_seconds()
        drivers_laps['Sector1Time'] = drivers_laps['Sector1Time'].dt.total_seconds()
        drivers_laps['Sector2Time'] = drivers_laps['Sector2Time'].dt.total_seconds()
        drivers_laps['Sector3Time'] = drivers_laps['Sector3Time'].dt.total_seconds()
        ##############################################################
        ##############################################################

        dict_sectors = {}
        dict_mean_sector1 = {}
        dict_mean_sector2 = {}
        dict_mean_sector3 = {}
        for lap in drivers_laps.iterlaps():
            driver = lap[1]['Driver']
            if driver not in dict_sectors.keys():
                if np.isnan(lap[1]['Sector1Time']):
                    dict_sectors[driver] = [500, lap[1]['Sector2Time'], lap[1]['Sector3Time']]

                    dict_mean_sector1[driver] = [26]
                    dict_mean_sector2[driver] = [lap[1]['Sector2Time']]
                    dict_mean_sector3[driver] = [lap[1]['Sector3Time']]
                    if np.isnan(lap[1]['Sector2Time']):
                        dict_sectors[driver][1] = 500
                        dict_mean_sector2[driver] = [38]
                    if np.isnan(lap[1]['Sector3Time']):
                        dict_sectors[driver][2] = 500
                        dict_mean_sector3[driver] = [25]
                    
                else:
                    dict_sectors[driver] = [lap[1]['Sector1Time'], lap[1]['Sector2Time'], lap[1]['Sector3Time']]

                    dict_mean_sector1[driver] = [lap[1]['Sector1Time']]
                    dict_mean_sector2[driver] = [lap[1]['Sector2Time']]
                    dict_mean_sector3[driver] = [lap[1]['Sector3Time']]
            else:
                if np.isnan(lap[1]['Sector1Time']):
                    lap[1]['Sector1Time'] = 500
                    if lap[1]['Sector1Time'] < dict_sectors[driver][0]:
                        dict_sectors[driver][0] = lap[1]['Sector1Time']
                    if lap[1]['Sector2Time'] < dict_sectors[driver][1]:
                        dict_sectors[driver][1] = lap[1]['Sector2Time']
                    if lap[1]['Sector3Time'] < dict_sectors[driver][2]:
                        dict_sectors[driver][2] = lap[1]['Sector3Time']

                    dict_mean_sector2[driver].append(lap[1]['Sector2Time'])
                    dict_mean_sector3[driver].append(lap[1]['Sector3Time'])

                elif np.isnan(lap[1]['Sector2Time']):
                    lap[1]['Sector2Time'] = 500
                    if lap[1]['Sector1Time'] < dict_sectors[driver][0]:
                        dict_sectors[driver][0] = lap[1]['Sector1Time']
                    if lap[1]['Sector2Time'] < dict_sectors[driver][1]:
                        dict_sectors[driver][1] = lap[1]['Sector2Time']
                    if lap[1]['Sector3Time'] < dict_sectors[driver][2]:
                        dict_sectors[driver][2] = lap[1]['Sector3Time']

                    dict_mean_sector1[driver].append(lap[1]['Sector1Time'])
                    dict_mean_sector3[driver].append(lap[1]['Sector3Time'])

                elif np.isnan(lap[1]['Sector3Time']):
                    lap[1]['Sector3Time'] = 500
                    if lap[1]['Sector1Time'] < dict_sectors[driver][0]:
                        dict_sectors[driver][0] = lap[1]['Sector1Time']
                    if lap[1]['Sector2Time'] < dict_sectors[driver][1]:
                        dict_sectors[driver][1] = lap[1]['Sector2Time']
                    if lap[1]['Sector3Time'] < dict_sectors[driver][2]:
                        dict_sectors[driver][2] = lap[1]['Sector3Time']

                    dict_mean_sector1[driver].append(lap[1]['Sector1Time'])
                    dict_mean_sector2[driver].append(lap[1]['Sector2Time'])

                else:
                    if lap[1]['Sector1Time'] < dict_sectors[driver][0]:
                        dict_sectors[driver][0] = lap[1]['Sector1Time']
                    if lap[1]['Sector2Time'] < dict_sectors[driver][1]:
                        dict_sectors[driver][1] = lap[1]['Sector2Time']
                    if lap[1]['Sector3Time'] < dict_sectors[driver][2]:
                        dict_sectors[driver][2] = lap[1]['Sector3Time']

                    dict_mean_sector1[driver].append(lap[1]['Sector1Time'])
                    dict_mean_sector2[driver].append(lap[1]['Sector2Time'])
                    dict_mean_sector3[driver].append(lap[1]['Sector3Time'])



        list_sectors = []
        list_mean_1 = []
        list_mean_2 = []
        list_mean_3 = []
        i=0
        for driver,list in dict_sectors.items():
            list_sectors.append({'Driver': driver, 'S1': list[0], 'S2': list[1], 'S3': list[2]})

        for driver,list in dict_mean_sector1.items():
            mean=statistics.mean(list)
            list_mean_1.append({'Driver':driver, 'Mean': mean})

        for driver,list in dict_mean_sector2.items():
            mean=statistics.mean(list)
            list_mean_2.append({'Driver':driver, 'Mean': mean})

        for driver,list in dict_mean_sector3.items():
            mean=statistics.mean(list)
            list_mean_3.append({'Driver':driver, 'Mean': mean})

        ###############################################################################

        sorted_S1 = sorted(list_sectors, key=lambda x: x['S1'])
        sorted_S1_list = []
        drivers_S1 = []
        for x in sorted_S1:
          if x['S1']<90:
            sorted_S1_list.append(x['S1'])
            drivers_S1.append(x['Driver'])
        colors_S1 = [data_pilot_color[driver][1] for driver in drivers_S1]

        ###############################################################################

        sorted_S2 = sorted(list_sectors, key=lambda x: x['S2'])
        sorted_S2_list = []
        drivers_S2 = []
        for x in sorted_S2:
          if x['Driver'] in drivers_S1:
            sorted_S2_list.append(x['S2'])
            drivers_S2.append(x['Driver'])
        colors_S2 = [data_pilot_color[driver][1] for driver in drivers_S2]

        ###############################################################################

        sorted_S3 = sorted(list_sectors, key=lambda x: x['S3'])
        sorted_S3_list = []
        drivers_S3 = []
        for x in sorted_S3:
          if x['Driver'] in drivers_S1:
            sorted_S3_list.append(x['S3'])
            drivers_S3.append(x['Driver'])
        colors_S3 = [data_pilot_color[driver][1] for driver in drivers_S3]

        lighten_colors_1 = lighten_color(colors_S1,40)
        lighten_colors_2 = lighten_color(colors_S2,40)
        lighten_colors_3 = lighten_color(colors_S3,40)

        fig, axs = plt.subplots(3, figsize=(16, 9.5))  # Adjust figsize if necessary
        # Adjust bar width
        bar_width = 0.8
        # Plotting the bars with adjusted width
        bar_container_1 = axs[0].bar(drivers_S1, sorted_S1_list, color=colors_S1, edgecolor=lighten_colors_1, linewidth=2, width=bar_width)
        axs[0].set(ylabel='', ylim=(min(sorted_S1_list)-0.7, max(sorted_S1_list)+0.7))
        #axs[0].set_ylabel('SECTOR 1', fontsize=12)
        axs[0].bar_label(bar_container_1, fmt='{:,.3f}', padding=2, fontname='Verdana Pro', fontsize=9.5)
        plt.suptitle(f"BEST SECTORS\n{session.name.upper()}", size=21, verticalalignment='top', fontname='Verdana Pro', fontweight='bold')
        '''flag_img = mpimg.imread(f'C:/Users/Marcoiurla/OneDrive - Politecnico di Torino/Desktop/QUANTUM ANALYTICS/2025/{SAVE_CART}/{SAVE_CART[3:]}.png')
        imagebox = OffsetImage(flag_img, zoom=0.05)  # Modifica zoom se necessario
        ab = AnnotationBbox(imagebox, (-0.11, 4.2), xycoords='axes fraction', frameon=False)
        plt.gca().add_artist(ab)'''
        plt.gca().text(-0.011, 4.2, f'{grand_prix} GP ANALYSIS', transform=plt.gca().transAxes, fontsize=19, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center')

        axs[0].set_xlabel(f"BEST SECTOR 1", size=12.5, verticalalignment='top', fontweight='semibold')
        axs[0].set_title('Powered by Marco Iurlandino', y=1.03, loc='left', size=13, verticalalignment='top', color='#D9D9D9')
        axs[0].set_xticks(drivers_S1, minor=True)
        axs[0].set_xticklabels(drivers_S1, rotation=-15, fontsize=11)
        for xtick, color, edge_color in zip(axs[0].get_xticklabels(), colors_S1, lighten_colors_1):
            xtick.set_color(edge_color)
            xtick.set_path_effects([PathEffects.withStroke(linewidth=2, foreground=color)]) 
        axs[0].set_yticks([])
        axs[0].yaxis.grid(True, which='minor', linestyle='', color='black', zorder=-1000)
        axs[0].grid(False)

        bar_container_2 = axs[1].bar(drivers_S2, sorted_S2_list, color=colors_S2, edgecolor=lighten_colors_2, linewidth=2, width=bar_width)
        axs[1].set(ylabel='', ylim=(min(sorted_S2_list)-0.7, max(sorted_S2_list)+0.7))
        #axs[1].set_ylabel('SECTOR 2', fontsize=12)
        axs[1].bar_label(bar_container_2, fmt='{:,.3f}', padding=2, fontname='Verdana Pro', fontsize=9.5)
        axs[1].set_xlabel(f"BEST SECTOR 2", size=12.5, verticalalignment='top', fontweight='semibold')
        axs[1].set_xticks(drivers_S2, minor=True)
        axs[1].set_xticklabels(drivers_S2, rotation=-15, fontsize=11) 
        for xtick, color, edge_color in zip(axs[1].get_xticklabels(), colors_S2, lighten_colors_2):
            xtick.set_color(edge_color)
            xtick.set_path_effects([PathEffects.withStroke(linewidth=2, foreground=color)]) 
        axs[1].set_yticks([])
        axs[1].yaxis.grid(True, which='minor', linestyle='', color='black', zorder=-1000)
        axs[1].grid(False)

        bar_container_3 = axs[2].bar(drivers_S3, sorted_S3_list, color=colors_S3, edgecolor=lighten_colors_3, linewidth=2, width=bar_width)
        axs[2].set(ylabel='', ylim=(min(sorted_S3_list)-0.7, max(sorted_S3_list)+0.7))
        #axs[2].set_ylabel('SECTOR 3', fontsize=12)
        axs[2].bar_label(bar_container_3, fmt='{:,.3f}', padding=2, fontname='Verdana Pro', fontsize=9.5)
        axs[2].set_xlabel(f"BEST SECTOR 3", size=12.5, verticalalignment='top', fontweight='semibold')
        axs[2].set_xticks(drivers_S3, minor=True)
        axs[2].set_xticklabels(drivers_S3, rotation=-15, fontsize=11) 
        for xtick, color, edge_color in zip(axs[2].get_xticklabels(), colors_S3, lighten_colors_3):
            xtick.set_color(edge_color)
            xtick.set_path_effects([PathEffects.withStroke(linewidth=2, foreground=color)]) 
        axs[2].set_yticks([])
        axs[2].yaxis.grid(True, which='minor', linestyle='', color='black', zorder=-1000)
        axs[2].grid(False)

        # Adjust the layout to make room for the x-axis labels
        plt.subplots_adjust(hspace=0.4)  # Increase space between plots

        fig.text(0.5, 0.5, f'IURLA F1', fontsize=28, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center', ha='center', alpha=0.4)

        return fig
    except Exception:
        logger.exception("Chart error")
        return None

def plot_efficiency(session, grand_prix, year):
    try:
        fastf1.plotting.setup_mpl(color_scheme='fastf1', misc_mpl_mods=False)

        if year == 2026:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': "#47B44A", 'SAU': "#47B44A",
                        'Cadillac': '#4C4C4C'}

            dict_driver_team = {'ANT': 'Mercedes', 'RUS': 'Mercedes', 'VES': 'Mercedes',
                                'VER': 'Red Bull Racing', 'HAD': 'Red Bull Racing', 'MAX': 'Red Bull Racing', 'IWA': 'Red Bull Racing', 'TSU': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren', 'DUN': 'McLaren',
                                'LEC': 'Ferrari', 'HAM': 'Ferrari', 'GIO': 'Ferrari', 'BEG': 'Ferrari',
                                'LAW': 'RB', 'LIN': 'RB', 'LAW': 'Racing Bulls', 'HAD': 'Racing Bulls',
                                'GAS': 'Alpine', 'COL': 'Alpine', 'DOO': 'Alpine', 'HIR': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAI': 'Williams', 'BRO': 'Williams', 'MAR': 'Williams',
                                'OCO': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HIR': 'Haas F1 Team',
                                'HUL': 'Kick Sauber', 'BOR': 'Kick Sauber', 'ARO': 'Kick Sauber',
                                'PER': 'Cadillac', 'BOT': 'Cadillac'}
            data_pilot_color = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#00d2be'),           'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'HAD': ('-', '#0000FF'),   'IWA': ('--', '#5858fc'), 'TSU': ('--', '#5858fc'),
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#dc0000'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'LIN': ('-', '#2b4562'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00c5dd'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#ffffff'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', "#47B44A"),   'BOR': ('-', '#47B44A'),   'SHW': ('--', '#4C4C4C'), 'ZHO': ('--', '#006f62'), 'ARO': ('--', '#00E701'),
                                        'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})

            data_pilot_color_different = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#44fceb'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                                'VER': ('-', '#0000FF'),   'HAD': ('-', '#5858fc'),   'IWA': ('--', '#5858fc'), 'TSU': ('--','#5858fc'), 
                                                'NOR': ('-', '#ff8700'),   'PIA': ('-', '#fcb25d'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                                'LEC': ('-', '#dc0000'),   'HAM': ('-', '#ff5959'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                                'LAW': ('-', '#2b4562'),   'LIN': ('-', '#4a6685'),   'SAR': ('--', '#006f62'),
                                                'COL': ('-', '#fca4cc'),   'GAS': ('-', '#FE86BC'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                                'ALO': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   'DRU': ('--', '#006f62'),
                                                'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00A0DD'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                                'OCO': ('-', '#ffffff'),   'BEA': ('-', '#f7e6e6'),   'MAG': ('--', '#006f62'),
                                                'HUL': ('-', '#00E701'),   'BOR': ('-', '#6df76d'),   'SHW': ('--', '#00E701'), 'ARO': ('--', '#00E701'), 'ZHO': ('--', '#006f62'),
                                                'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})
            
        if year == 2025:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#00E701', 'SAU': '#00E701'}

            dict_driver_team = {'ANT': 'Mercedes', 'RUS': 'Mercedes', 'BOT': 'Mercedes', 'VES': 'Mercedes',
                                'VER': 'Red Bull Racing', 'TSU': 'Red Bull Racing', 'MAX': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'IWA': 'Red Bull Racing', 'LIN': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren', 'DUN': 'McLaren',
                                'LEC': 'Ferrari', 'HAM': 'Ferrari', 'GIO': 'Ferrari', 'BEG': 'Ferrari',
                                'LAW': 'RB', 'HAD': 'RB', 'LAW': 'Racing Bulls', 'HAD': 'Racing Bulls',
                                'GAS': 'Alpine', 'COL': 'Alpine', 'DOO': 'Alpine', 'HIR': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAI': 'Williams', 'BRO': 'Williams', 'MAR': 'Williams',
                                'OCO': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HIR': 'Haas F1 Team',
                                'HUL': 'Kick Sauber', 'BOR': 'Kick Sauber', 'ARO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#00d2be'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'TSU': ('-', '#0000FF'),   'PER': ('--', '#006f62'), 'IWA': ('--', '#5858fc'), 'LIN': ('--', '#5858fc'),
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#dc0000'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'HAD': ('-', '#2b4562'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00c5dd'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#ffffff'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', '#00E701'),   'BOR': ('-', '#00E701'),   'SHW': ('--', '#00E701'), 'ZHO': ('--', '#006f62'), 'ARO': ('--', '#00E701')})
        if year == 2024:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#00E701', 'SAU': '#00E701'}

            dict_driver_team = {'HAM': 'Mercedes', 'RUS': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'LAW': 'RB', 'TSU': 'RB', 'RIC': 'RB',
                                'GAS': 'Alpine', 'OCO': 'Alpine', 'DOO': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAR': 'Williams', 'COL': 'Williams',
                                'MAG': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HUL': 'Haas F1 Team',
                                'BOT': 'Kick Sauber', 'ZHO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'LAW': ('-', '#2b4562'),   'RIC': ('--', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00c5dd'),   'COL': ('--', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#ffffff'),   'BEA': ('--', '#ffffff'),
                                        'BOT': ('-', '#00E701'),   'ZHO': ('-', '#00E701')})  
        if year == 2023:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'RUS': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'LAW': 'RB', 'TSU': 'RB', 'RIC': 'RB', 'DEV': 'RB',
                                'GAS': 'Alpine', 'OCO': 'Alpine', 'DOO': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin',
                                'ALB': 'Williams', 'SAR': 'Williams',
                                'MAG': 'Haas F1 Team', 'HUL': 'Haas F1 Team',
                                'BOT': 'Kick Sauber', 'ZHO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'RIC': ('-', '#2b4562'),   'DEV': ('--', '#2b4562'), 'LAW': ('--', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),  
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#ffffff'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#5c0a0a')})  
        if year == 2022:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'RUS': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'RIC': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'GAS': 'RB', 'TSU': 'RB', 
                                'ALO': 'Alpine', 'OCO': 'Alpine', 
                                'VET': 'Aston Martin', 'STR': 'Aston Martin', 'HUL': 'Aston Martin',
                                'ALB': 'Williams', 'LAT': 'Williams', 'DEV': 'Williams',
                                'MAG': 'Haas F1 Team', 'MSC': 'Haas F1 Team',
                                'BOT': 'Kick Sauber', 'ZHO': 'Kick Sauber'} 
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#fca4cc'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'HUL': ('-', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   'DEV': ('-', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'MSC': ('-', '#ffffff'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#5c0a0a')})  
        if year == 2021:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'RIC': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'GAS': 'RB', 'TSU': 'RB', 
                                'ALO': 'Alpine', 'OCO': 'Alpine', 
                                'VET': 'Aston Martin', 'STR': 'Aston Martin',
                                'RUS': 'Williams', 'LAT': 'Williams',
                                'MAZ': 'Haas F1 Team', 'MSC': 'Haas F1 Team',
                                'RAI': 'Kick Sauber', 'GIO': 'Kick Sauber', 'KUB': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#fca4cc'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#006f62'),   
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   
                                        'MSC': ('-', '#ffffff'),   'MAZ': ('-', '#ffffff'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a'),   'KUB': ('-', '#5c0a0a')})  
        if year == 2020:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#fde910', 'ALP': '#fde910', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#fca4cc', 'AST': '#fca4cc',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'ALB': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'SAI': 'McLaren',
                                'LEC': 'Ferrari', 'VET': 'Ferrari', 
                                'GAS': 'RB', 'KVY': 'RB', 
                                'RIC': 'Alpine', 'OCO': 'Alpine', 
                                'PER': 'Aston Martin', 'STR': 'Aston Martin', 'HUL': 'Aston Martin',
                                'RUS': 'Williams', 'LAT': 'Williams', 'AIT': 'Williams',
                                'MAG': 'Haas F1 Team', 'GRO': 'Haas F1 Team', 'FIT': 'Haas F1 Team',
                                'RAI': 'Kick Sauber', 'GIO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#2b4562'),
                                        'OCO': ('-', '#fde910'),   'RIC': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#fca4cc'),   'HUL': ('-', '#fca4cc'),
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   'AIT': ('-', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),   'FIT': ('-', '#ffffff'),
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a')})    
        if year == 2019:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#fde910', 'ALP': '#fde910', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#fca4cc', 'AST': '#fca4cc',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'ALB': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'SAI': 'McLaren',
                                'LEC': 'Ferrari', 'VET': 'Ferrari', 
                                'GAS': 'RB', 'KVY': 'RB', 
                                'RIC': 'Alpine', 'HUL': 'Alpine', 
                                'PER': 'Aston Martin', 'STR': 'Aston Martin',
                                'RUS': 'Williams', 'KUB': 'Williams',
                                'MAG': 'Haas F1 Team', 'GRO': 'Haas F1 Team',
                                'RAI': 'Kick Sauber', 'GIO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#2b4562'),
                                        'HUL': ('-', '#fde910'),   'RIC': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#fca4cc'),   
                                        'RUS': ('-', '#00c5dd'),   'KUB': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a')})
        if year == 2018:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#fde910', 'ALP': '#fde910', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#fca4cc', 'AST': '#fca4cc',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'RIC': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'ALO': 'McLaren', 'VAN': 'McLaren',
                                'RAI': 'Ferrari', 'VET': 'Ferrari', 
                                'GAS': 'RB', 'HAR': 'RB', 
                                'SAI': 'Alpine', 'HUL': 'Alpine', 
                                'PER': 'Aston Martin', 'OCO': 'Aston Martin',
                                'STR': 'Williams', 'SIR': 'Williams',
                                'MAG': 'Haas F1 Team', 'GRO': 'Haas F1 Team',
                                'LEC': 'Kick Sauber', 'ERI': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'RIC': ('-', '#0000FF'),  
                                        'ALO': ('-', '#ff8700'),   'VAN': ('-', '#ff8700'),  
                                        'RAI': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'HAR': ('-', '#2b4562'),
                                        'HUL': ('-', '#fde910'),   'SAI': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'OCO': ('-', '#fca4cc'),   
                                        'STR': ('-', '#00c5dd'),   'SIR': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),  
                                        'LEC': ('-', '#5c0a0a'),   'ERI': ('-', '#5c0a0a')})


        laps = []
        drivers = session.drivers
        for driver in drivers:
            driver_lap = session.laps.pick_drivers(driver).pick_fastest()
            if driver_lap is not None:
                if not driver_lap.empty:
                    laps.append(driver_lap)

        finishing_order = [
            session.get_driver(i)["Abbreviation"]
            for i in drivers
            if session.laps.pick_drivers(i).pick_fastest() is not None
            and not session.laps.pick_drivers(i).pick_fastest().empty]
        #Now we get the telemetry for each driver
        telemetry = []
        for lap in laps:
            try:
                driver_car_data = lap.get_car_data(pad=1, pad_side='both')
                driver_pos_data = lap.get_pos_data(pad=1, pad_side='both')
                merged_data = driver_car_data.merge_channels(driver_pos_data)
                # slice again to remove the padding and interpolate the exact first and last value
                merged_data = merged_data.slice_by_lap(lap, interpolate_edges=True)
                telemetry.append(merged_data.add_distance())
            except: pass

        telemetry_drivers = list(finishing_order)
        speeds = []
        valid_drivers = []
        for idx, tel in enumerate(telemetry):
            try:
                max_speed = tel['Speed'].max()
                if max_speed > 0:
                    speeds.append(max_speed)
                    valid_drivers.append(telemetry_drivers[idx])
            except:
                pass

        finishing_order = valid_drivers
        #speeds.append(0.1)

        #Let's find team's colors
        dict_top_speed = {}
        dict_top = {}
        i = 0
        try:
            while i < len(speeds):
                if speeds[i] == max(speeds):
                    dict_top_speed[finishing_order[i]] = [speeds[i], data_pilot_color[finishing_order[i]][1]]
                    dict_top[finishing_order[i]] = speeds[i]
                    speeds.pop(i)
                    finishing_order.pop(i)
                    i=0
                else:
                    i+=1
        except: pass



        speeds = []
        valid_drivers = []
        for idx, tel in enumerate(telemetry):
            try:
                min_speed = tel['Speed'].min()
                if min_speed > 0:
                    speeds.append(min_speed)
                    valid_drivers.append(telemetry_drivers[idx])
            except:
                pass

        finishing_order = valid_drivers
        #speeds.append(0.1)

        #Let's find team's colors
        dict_min_speed = {}
        dict_min = {}
        i = 0
        try:
            while i < len(speeds):
                if speeds[i] == min(speeds):
                    dict_min_speed[finishing_order[i]] = [speeds[i], data_pilot_color[finishing_order[i]][1]]
                    dict_min[finishing_order[i]] = speeds[i]
                    speeds.pop(i)
                    finishing_order.pop(i)
                    i=0
                else:
                    i+=1
        except: pass

        #DRIVERS = ['LEC','HAM','VER','TSU','NOR','PIA','SAI','ALB', 'RUS', 'ANT','LAW','HAD','COL','GAS','BEA','OCO','ALO','STR','BOR','HUL']
        #TEAMS = ['FER','RDB','MCL','WIL','MER','RB','ALP','HAA','AST','SAU']
        laps = []
        avarage_dict = {}
        drivers = session.drivers
        finishing_order = [
            session.get_driver(i)["Abbreviation"]
            for i in drivers
            if session.laps.pick_drivers(i).pick_fastest() is not None
            and not session.laps.pick_drivers(i).pick_fastest().empty]

        for driver in finishing_order:
            driver_lap = session.laps.pick_drivers(driver).pick_fastest()
            laps.append(driver_lap)
            try:
                avarage = (track_length(session, grand_prix)/driver_lap['LapTime'].total_seconds())*3.6
                avarage_dict[driver] = avarage
            except:
                pass

        import matplotlib.colors as mcolors
        def lighten_color2(color, percentage):
            color = mcolors.to_rgb(color)
            factor = (1 + percentage / 100)
            lighter_color = tuple(min(1, c * factor) for c in color)
            return lighter_color
        
        av_list =[]
        top_min_list = []
        fig, scatter_ax = plt.subplots(figsize=(10, 6))
        for driver in finishing_order[:10]:
            try:
                top_min = (dict_top[driver]+dict_min[driver])/2
                top_min_list.append(top_min)
                ava = avarage_dict[driver] 
                av_list.append(ava)
                scatter_ax.scatter(ava, top_min, color=data_pilot_color[driver][1], label=driver, alpha=1, s=40)
                text = scatter_ax.annotate(driver, (ava, top_min), textcoords="offset points", xytext=(0,5), ha='center', fontsize=9, 
                                        color=lighten_color2(data_pilot_color[driver][1],80))
                text.set_path_effects([PathEffects.Stroke(linewidth=1.5, foreground=data_pilot_color[driver][1]), PathEffects.Normal()])
            except: continue

        scatter_ax.set_xlabel('AVARAGE SPEED')
        scatter_ax.set_ylabel('MEAN TOP-MIN')
        plt.suptitle(f"AERO LOAD EFFICIENCY\n{session.name.upper()}", size=13, verticalalignment='top', fontname='Verdana Pro', fontweight='bold')
        '''flag_img = mpimg.imread(f'C:/Users/Marcoiurla/OneDrive - Politecnico di Torino/Desktop/QUANTUM ANALYTICS/2025/{SAVE_CART}/{SAVE_CART[3:]}.png')
        imagebox = OffsetImage(flag_img, zoom=0.04)  # Modifica zoom se necessario
        ab = AnnotationBbox(imagebox, (0.045, 0.955), xycoords='figure fraction', frameon=False)
        fig.add_artist(ab)'''
        fig.text(0.04, 0.955, f'{grand_prix} GP ANALYSIS', fontsize=14, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center')

        #scatter_ax.legend()
        scatter_ax.set_xlim([min(av_list)-1, max(av_list)+1])
        scatter_ax.set_ylim([min(top_min_list)-1, max(top_min_list)+1])

        # Add thin lines to divide the axes in half
        x_mid = (scatter_ax.get_xlim()[0] + scatter_ax.get_xlim()[1]) / 2
        y_mid = (scatter_ax.get_ylim()[0] + scatter_ax.get_ylim()[1]) / 2 

        scatter_ax.axvline(x=x_mid, color='gray', linestyle='-', linewidth=1)
        scatter_ax.axhline(y=y_mid, color='gray', linestyle='-', linewidth=1)

        scatter_ax.grid(True)
        scatter_ax.spines['bottom'].set_color('white')
        scatter_ax.spines['top'].set_color('white')
        scatter_ax.spines['left'].set_color('white')
        scatter_ax.spines['right'].set_color('white')
        scatter_ax.tick_params(axis='x', colors='white')
        scatter_ax.tick_params(axis='y', colors='white')

        # Add annotations
        scatter_ax.text(x=max(av_list) + 0.9, y=max(top_min_list) + 0.8, s='PERFECT LOAD', fontsize=11, ha='right', va='top', fontweight='semibold')
        scatter_ax.text(x=min(av_list) - 0.9, y=max(top_min_list) + 0.8, s='GOOD LOAD BUT SLOW', fontsize=11, ha='left', va='top', fontweight='semibold')
        scatter_ax.text(x=min(av_list) - 0.9, y=min(top_min_list) - 0.8, s='WORST LOAD', fontsize=11, ha='left', va='bottom', fontweight='semibold')
        scatter_ax.text(x=max(av_list) + 0.9, y=min(top_min_list) - 0.8, s='FAST BUT OPTIMIZABLE', fontsize=11, ha='right', va='bottom', fontweight='semibold')

        #plt.setp(scatter_ax.get_texts(), color='white')
        scatter_ax.set_title('Powered by Marco Iurlandino', loc='right', size=10, verticalalignment='top', color='#D9D9D9')
        plt.grid(False)
        plt.subplots_adjust(left=0.08, right=0.96, top=0.90, bottom=0.08)


        fig.text(0.5, 0.5, f'IURLA F1', fontsize=28, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center', ha='center', alpha=0.4)

        return fig
    except Exception:
        logger.exception("Chart error")
        return None

def plot_lap_comparison_race(session, driver1, driver2, drivers, grand_prix, year, session_type, laps):
    try:
        fastf1.plotting.setup_mpl(color_scheme='fastf1', misc_mpl_mods=False)
        LAPS = laps
        NSTRAIGHTS = 5
        NCORNERS = 12
        SIZE_GAP = 8.5 # DEFAULT 9.5 #vegas:8 qatar:6
        if year == 2026:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': "#47B44A", 'SAU': "#47B44A",
                        'Cadillac': '#4C4C4C'}

            dict_driver_team = {'ANT': 'Mercedes', 'RUS': 'Mercedes', 'VES': 'Mercedes',
                                'VER': 'Red Bull Racing', 'HAD': 'Red Bull Racing', 'MAX': 'Red Bull Racing', 'IWA': 'Red Bull Racing', 'TSU': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren', 'DUN': 'McLaren',
                                'LEC': 'Ferrari', 'HAM': 'Ferrari', 'GIO': 'Ferrari', 'BEG': 'Ferrari',
                                'LAW': 'RB', 'LIN': 'RB', 'LAW': 'Racing Bulls', 'HAD': 'Racing Bulls',
                                'GAS': 'Alpine', 'COL': 'Alpine', 'DOO': 'Alpine', 'HIR': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAI': 'Williams', 'BRO': 'Williams', 'MAR': 'Williams',
                                'OCO': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HIR': 'Haas F1 Team',
                                'HUL': 'Kick Sauber', 'BOR': 'Kick Sauber', 'ARO': 'Kick Sauber',
                                'PER': 'Cadillac', 'BOT': 'Cadillac'}
            data_pilot_color = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#00d2be'),           'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'HAD': ('-', '#0000FF'),   'IWA': ('--', '#5858fc'), 'TSU': ('--', '#5858fc'),
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#dc0000'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'LIN': ('-', '#2b4562'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00c5dd'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#ffffff'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', "#47B44A"),   'BOR': ('-', '#47B44A'),   'SHW': ('--', '#4C4C4C'), 'ZHO': ('--', '#006f62'), 'ARO': ('--', '#00E701'),
                                        'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})

            data_pilot_color_different = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#44fceb'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                                'VER': ('-', '#0000FF'),   'HAD': ('-', '#5858fc'),   'IWA': ('--', '#5858fc'), 'TSU': ('--','#5858fc'), 
                                                'NOR': ('-', '#ff8700'),   'PIA': ('-', '#fcb25d'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                                'LEC': ('-', '#dc0000'),   'HAM': ('-', '#ff5959'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                                'LAW': ('-', '#2b4562'),   'LIN': ('-', '#4a6685'),   'SAR': ('--', '#006f62'),
                                                'COL': ('-', '#fca4cc'),   'GAS': ('-', '#FE86BC'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                                'ALO': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   'DRU': ('--', '#006f62'),
                                                'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00A0DD'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                                'OCO': ('-', '#ffffff'),   'BEA': ('-', '#f7e6e6'),   'MAG': ('--', '#006f62'),
                                                'HUL': ('-', '#00E701'),   'BOR': ('-', '#6df76d'),   'SHW': ('--', '#00E701'), 'ARO': ('--', '#00E701'), 'ZHO': ('--', '#006f62'),
                                                'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})
            
        if year == 2025:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#00E701', 'SAU': '#00E701'}

            dict_driver_team = {'ANT': 'Mercedes', 'RUS': 'Mercedes', 'BOT': 'Mercedes', 'VES': 'Mercedes',
                                'VER': 'Red Bull Racing', 'TSU': 'Red Bull Racing', 'MAX': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'IWA': 'Red Bull Racing', 'LIN': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren', 'DUN': 'McLaren',
                                'LEC': 'Ferrari', 'HAM': 'Ferrari', 'GIO': 'Ferrari', 'BEG': 'Ferrari',
                                'LAW': 'RB', 'HAD': 'RB', 'LAW': 'Racing Bulls', 'HAD': 'Racing Bulls',
                                'GAS': 'Alpine', 'COL': 'Alpine', 'DOO': 'Alpine', 'HIR': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAI': 'Williams', 'BRO': 'Williams', 'MAR': 'Williams',
                                'OCO': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HIR': 'Haas F1 Team',
                                'HUL': 'Kick Sauber', 'BOR': 'Kick Sauber', 'ARO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#00d2be'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'TSU': ('-', '#0000FF'),   'PER': ('--', '#006f62'), 'IWA': ('--', '#5858fc'), 'LIN': ('--', '#5858fc'),
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#dc0000'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'HAD': ('-', '#2b4562'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00c5dd'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#ffffff'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', '#00E701'),   'BOR': ('-', '#00E701'),   'SHW': ('--', '#00E701'), 'ZHO': ('--', '#006f62'), 'ARO': ('--', '#00E701')})
        if year == 2024:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#00E701', 'SAU': '#00E701'}

            dict_driver_team = {'HAM': 'Mercedes', 'RUS': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'LAW': 'RB', 'TSU': 'RB', 'RIC': 'RB',
                                'GAS': 'Alpine', 'OCO': 'Alpine', 'DOO': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAR': 'Williams', 'COL': 'Williams',
                                'MAG': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HUL': 'Haas F1 Team',
                                'BOT': 'Kick Sauber', 'ZHO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'LAW': ('-', '#2b4562'),   'RIC': ('--', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00c5dd'),   'COL': ('--', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#ffffff'),   'BEA': ('--', '#ffffff'),
                                        'BOT': ('-', '#00E701'),   'ZHO': ('-', '#00E701')})  
        if year == 2023:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'RUS': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'LAW': 'RB', 'TSU': 'RB', 'RIC': 'RB', 'DEV': 'RB',
                                'GAS': 'Alpine', 'OCO': 'Alpine', 'DOO': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin',
                                'ALB': 'Williams', 'SAR': 'Williams',
                                'MAG': 'Haas F1 Team', 'HUL': 'Haas F1 Team',
                                'BOT': 'Kick Sauber', 'ZHO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'RIC': ('-', '#2b4562'),   'DEV': ('--', '#2b4562'), 'LAW': ('--', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),  
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#ffffff'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#5c0a0a')})  
        if year == 2022:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'RUS': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'RIC': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'GAS': 'RB', 'TSU': 'RB', 
                                'ALO': 'Alpine', 'OCO': 'Alpine', 
                                'VET': 'Aston Martin', 'STR': 'Aston Martin', 'HUL': 'Aston Martin',
                                'ALB': 'Williams', 'LAT': 'Williams', 'DEV': 'Williams',
                                'MAG': 'Haas F1 Team', 'MSC': 'Haas F1 Team',
                                'BOT': 'Kick Sauber', 'ZHO': 'Kick Sauber'} 
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#fca4cc'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'HUL': ('-', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   'DEV': ('-', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'MSC': ('-', '#ffffff'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#5c0a0a')})  
        if year == 2021:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'RIC': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'GAS': 'RB', 'TSU': 'RB', 
                                'ALO': 'Alpine', 'OCO': 'Alpine', 
                                'VET': 'Aston Martin', 'STR': 'Aston Martin',
                                'RUS': 'Williams', 'LAT': 'Williams',
                                'MAZ': 'Haas F1 Team', 'MSC': 'Haas F1 Team',
                                'RAI': 'Kick Sauber', 'GIO': 'Kick Sauber', 'KUB': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#fca4cc'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#006f62'),   
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   
                                        'MSC': ('-', '#ffffff'),   'MAZ': ('-', '#ffffff'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a'),   'KUB': ('-', '#5c0a0a')})  
        if year == 2020:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#fde910', 'ALP': '#fde910', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#fca4cc', 'AST': '#fca4cc',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'ALB': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'SAI': 'McLaren',
                                'LEC': 'Ferrari', 'VET': 'Ferrari', 
                                'GAS': 'RB', 'KVY': 'RB', 
                                'RIC': 'Alpine', 'OCO': 'Alpine', 
                                'PER': 'Aston Martin', 'STR': 'Aston Martin', 'HUL': 'Aston Martin',
                                'RUS': 'Williams', 'LAT': 'Williams', 'AIT': 'Williams',
                                'MAG': 'Haas F1 Team', 'GRO': 'Haas F1 Team', 'FIT': 'Haas F1 Team',
                                'RAI': 'Kick Sauber', 'GIO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#2b4562'),
                                        'OCO': ('-', '#fde910'),   'RIC': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#fca4cc'),   'HUL': ('-', '#fca4cc'),
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   'AIT': ('-', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),   'FIT': ('-', '#ffffff'),
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a')})    
        if year == 2019:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#fde910', 'ALP': '#fde910', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#fca4cc', 'AST': '#fca4cc',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'ALB': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'SAI': 'McLaren',
                                'LEC': 'Ferrari', 'VET': 'Ferrari', 
                                'GAS': 'RB', 'KVY': 'RB', 
                                'RIC': 'Alpine', 'HUL': 'Alpine', 
                                'PER': 'Aston Martin', 'STR': 'Aston Martin',
                                'RUS': 'Williams', 'KUB': 'Williams',
                                'MAG': 'Haas F1 Team', 'GRO': 'Haas F1 Team',
                                'RAI': 'Kick Sauber', 'GIO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#2b4562'),
                                        'HUL': ('-', '#fde910'),   'RIC': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#fca4cc'),   
                                        'RUS': ('-', '#00c5dd'),   'KUB': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a')})
        if year == 2018:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#fde910', 'ALP': '#fde910', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#fca4cc', 'AST': '#fca4cc',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'RIC': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'ALO': 'McLaren', 'VAN': 'McLaren',
                                'RAI': 'Ferrari', 'VET': 'Ferrari', 
                                'GAS': 'RB', 'HAR': 'RB', 
                                'SAI': 'Alpine', 'HUL': 'Alpine', 
                                'PER': 'Aston Martin', 'OCO': 'Aston Martin',
                                'STR': 'Williams', 'SIR': 'Williams',
                                'MAG': 'Haas F1 Team', 'GRO': 'Haas F1 Team',
                                'LEC': 'Kick Sauber', 'ERI': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'RIC': ('-', '#0000FF'),  
                                        'ALO': ('-', '#ff8700'),   'VAN': ('-', '#ff8700'),  
                                        'RAI': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'HAR': ('-', '#2b4562'),
                                        'HUL': ('-', '#fde910'),   'SAI': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'OCO': ('-', '#fca4cc'),   
                                        'STR': ('-', '#00c5dd'),   'SIR': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),  
                                        'LEC': ('-', '#5c0a0a'),   'ERI': ('-', '#5c0a0a')})



        if dict_driver_team[drivers[0]] == 'Red Bull Racing':
            color1 = data_teams_color['HAA']
        else:
            color1 = data_teams_color[dict_driver_team[drivers[0]]]

        if dict_driver_team[drivers[1]] == 'Red Bull Racing':
            color2 = data_teams_color['HAA']
        else:
            color2 = data_teams_color[dict_driver_team[drivers[1]]]

        if dict_driver_team[drivers[0]] == dict_driver_team[drivers[1]]:
            if dict_driver_team[drivers[0]] != 'Red Bull Racing' and dict_driver_team[drivers[0]] != 'Haas F1 Team':
                color1 = data_teams_color[dict_driver_team[drivers[0]]]
                color2 = data_teams_color['HAA']
            elif dict_driver_team[drivers[0]] == 'Red Bull Racing':
                color1 = data_teams_color['WIL']
                color2 = data_teams_color['HAA']
            elif dict_driver_team[drivers[0]] == 'Haas F1 Team':
                color1 = data_teams_color['HAA']
                color2 = '#808080'

        colors = [color1, color2]  # FIRST for DRIVER1, SECOND for DRIVER2
        line_width = 1.25

        #for all drivers get the data and telemetry
        list_telemetry=[]
        list_legend=[]
        lap_list_for_delta=[]#only used if compare 2 drivers
        list_compounds = []
        list_sectors=[]

        i=0
        for driver in drivers:
            laps = session.laps.pick_not_deleted()
            laps['RaceLapNumber'] = laps['LapNumber'] - 1
            #legend_tempo=str(driver)+' '+f'{YEARS[i]}'+'\n'
            # Get laps of the drivers
            tempo_driver_laps=laps.pick_drivers(driver)

            # Get telemetry from fastest laps or selected lap
            if LAPS[i] == 0:
                tempo_selected_lap = tempo_driver_laps.pick_fastest()
            else:
                for lap in laps.pick_drivers(driver).iterlaps():
                    if lap[1]['LapNumber']==LAPS[i]:
                        tempo_selected_lap= lap[1]
                        if tempo_selected_lap is None:
                            st.error(f"No laps completed for **{driver}** in {session.name}. Cannot display lap comparison.")
                            return
            if tempo_selected_lap['Compound'] == 'INTERMEDIATE':
                legend_tempo=(strftimedelta(tempo_selected_lap['LapTime'], '%m:%s.%ms'))[1:]
                list_compounds.append('INTER')
            else:
                legend_tempo=(strftimedelta(tempo_selected_lap['LapTime'], '%m:%s.%ms'))[1:]
                list_compounds.append(tempo_selected_lap['Compound'])
            #add Lap number if fastest lap

            sector1 = (str(tempo_selected_lap['Sector1Time'])[13:19])
            sector2 = (str(tempo_selected_lap['Sector2Time'])[13:19])
            sector3 = (str(tempo_selected_lap['Sector3Time'])[13:19])

            list_sectors.append([sector1,sector2,sector3])
            lap_list_for_delta.append(tempo_selected_lap)
            list_legend.append(legend_tempo)
            list_telemetry.append(tempo_selected_lap.get_car_data().add_distance())
            
            i+=1

        #Prepare plot
        #if 2 drivers compared add delta beetwen the two, else no delta
        if len(drivers)==2:
            fig = plt.figure(figsize=(16, 7.5), dpi=300)
            fig_shape=(11,4)
            ax=[0,0,0,0,0]
            ax[0] = plt.subplot2grid(fig_shape, (0,0), colspan=3, rowspan=5) # Speed
            ax[1] = plt.subplot2grid(fig_shape, (5,0), colspan=3, rowspan=2) # Throttle
            ax[2] = plt.subplot2grid(fig_shape, (7,0), colspan=3)            # Brake
            ax[3] = plt.subplot2grid(fig_shape, (8,0), colspan=3, rowspan=2) # RPM
            ax[4] = plt.subplot2grid(fig_shape, (10,0), colspan=3)           # Delta

            #plot delta beetween the 2 drivers
            delta_time, ref_tel, compare_tel = _delta_time(lap_list_for_delta[0], lap_list_for_delta[1])
            sec12 = ref_tel['Distance'].iloc[np.argmin(abs(ref_tel['SessionTime'] - lap_list_for_delta[0]['Sector1SessionTime']))]
            sec23 = ref_tel['Distance'].iloc[np.argmin(abs(ref_tel['SessionTime'] - lap_list_for_delta[0]['Sector2SessionTime']))]
            for i in range(0,5):
                ax[i].axvline(x=sec12, linewidth=1, color='yellow', alpha = 1)
                ax[i].axvline(x=sec23, linewidth=1, color='yellow', alpha = 1)
            ax[4].plot(ref_tel['Distance'], delta_time, '-', color=colors[1], linewidth=line_width)
            ax[4].axhline(y=0, linestyle='-', color=colors[0], linewidth=line_width)
            ax[4].set_ylabel('DELTA', fontsize=12, fontname='Verdana Pro', fontweight='semibold')
            ax[4].set_xlim([-5,max(list_telemetry[0]['Distance'])+50])
            ax[4].xaxis.set_visible(False)
            
            fig.text(0.98, 0.955, 'Powered by Marco Iurlandino', fontsize=11.5, ha='right', color='#D9D9D9', verticalalignment='center')

            if LAPS[0] == LAPS[1]:
                fig.suptitle(f"TELEMETRY COMPARISON {session.name.upper()} {drivers[0]} vs {drivers[1]} LAP {LAPS[0]}", fontsize=17, verticalalignment='top', fontname='Verdana Pro', fontweight='bold')
            else:
                fig.suptitle(f"TELEMETRY COMPARISON {session.name.upper()} {drivers[0]} vs {drivers[1]} LAPS {LAPS[0]}-{LAPS[1]}", fontsize=17, verticalalignment='top', fontname='Verdana Pro', fontweight='bold')            

        v_min = 10000
        v_max = 0
        #Plot all telemetry data for each driver
        for i in range(len(drivers)):
            v_max = 0
            linestyle,color=data_pilot_color[drivers[i]]
            label=drivers[i]+" "+"insert time"
            ax[0].plot(list_telemetry[i]['Distance'], list_telemetry[i]['Speed'], linestyle=linestyle, color=colors[i], linewidth=line_width)
            #plot Throttle via telemetry  
            ax[1].plot(list_telemetry[i]['Distance'], list_telemetry[i]['Throttle'], linestyle=linestyle, color=colors[i], linewidth=line_width)
            #plot Brake via telemetry
            ax[2].plot(list_telemetry[i]['Distance'], list_telemetry[i]['Brake'],linestyle=linestyle, color=colors[i], linewidth=line_width)
            #plot RPM via telemetry
            ax[3].plot(list_telemetry[i]['Distance'], list_telemetry[i]['RPM'],linestyle=linestyle, color=colors[i], linewidth=line_width)            
            #plot Gear via telemetry
            #ax[4].plot(list_telemetry[i]['Distance'], list_telemetry[i]['Delta'], linestyle=linestyle, color=colors[i], linewidth=line_width)
            #fake plot to get legend
            if list_telemetry[i]['Speed'].min() < v_min:
                v_min = list_telemetry[i]['Speed'].min()
            if list_telemetry[i]['Speed'].max() > v_max:
                v_max = list_telemetry[i]['Speed'].max()
            list_legend[i] += f'\nTOP SPEED: {v_max:.0f} km/h'


        circuit_info = session.get_circuit_info()
        #plot the race with all the minisector     

        """
        Add legend, titles etc.
        """  
        ##################################
        # Set all labels
        ax[0].set_ylabel('SPEED', fontsize=12, fontname='Verdana Pro', fontweight='semibold')
        ax[0].set_ylim([v_min - 30, v_max + 20])
        for _, corner in circuit_info.corners.iterrows():
                    if corner['Letter'] == '':
                        txt = f"{corner['Number']}"
                        ax[0].text(corner['Distance'], v_min-17, txt,
                                va='center_baseline', ha='center', size=9.5, fontweight='semibold')
                        ax[0].axvline(x=corner['Distance'], linewidth=0.25, color='white', alpha = 0.9)
                        ax[1].axvline(x=corner['Distance'], linewidth=0.25, color='white', alpha = 0.9)
                        ax[2].axvline(x=corner['Distance'], linewidth=0.25, color='white', alpha = 0.9)
                        ax[3].axvline(x=corner['Distance'], linewidth=0.25, color='white', alpha = 0.9)
                        ax[4].axvline(x=corner['Distance'], linewidth=0.25, color='white', alpha = 0.9)
                        #ax[5].axvline(x=corner['Distance'], linewidth=0.25, color='white', alpha = 0.9)
        ax[0].xaxis.grid(True, which='major', linestyle='', color='black', zorder=-1000)
        ax[0].xaxis.set_visible(False)

        ax[1].set_ylabel('THROTTLE %', fontsize=10, fontname='Verdana Pro', fontweight='semibold')
        ax[1].set_ylim([-1,101])
        ax[1].xaxis.grid(True, which='major', linestyle='', color='black', zorder=-1000)
        ax[1].xaxis.set_visible(False)

        ax[2].set_ylabel('BRAKE\n\n', fontsize=11, fontname='Verdana Pro', fontweight='semibold')
        ax[2].set_ylim([-0.1,1.1])
        ax[2].yaxis.grid(True, which='major', linestyle='', color='black', zorder=-1000)
        ax[2].xaxis.grid(True, which='major', linestyle='', color='black', zorder=-1000)
        ax[2].xaxis.set_visible(False)
        ax[2].set_yticks([])

        ax[3].set_ylabel('RPM\n\n', fontsize=12, fontname='Verdana Pro', fontweight='semibold')
        ax[3].xaxis.grid(True, which='major', linestyle='', color='black', zorder=-1000)
        ax[3].xaxis.set_visible(False)
        ax[3].set_yticks([])

        ax[4].set_xlabel('Distance [m]', fontsize=12.5)

        ax[0].set_xlim([-5,max(list_telemetry[0]['Distance'])+50])
        ax[1].set_xlim([-5,max(list_telemetry[0]['Distance'])+50])
        ax[2].set_xlim([-5,max(list_telemetry[0]['Distance'])+50])
        ax[3].set_xlim([-5,max(list_telemetry[0]['Distance'])+50])
        ax[4].set_xlim([-5,max(list_telemetry[0]['Distance'])+50])

        for i in ax[0:5]:
            i.grid()
            


        #################################################################
        # Now we try to detect where straight are by reading the telemetry of all cars
        def find_straight(tel):
            straights = []
            tel.reset_index()
            straight_cnt = 1
            in_straight = False
            start, end = None, None

            for _, row in tel.iterrows():
                if (row['CurrentAction'] == 'Full Throttle') and not in_straight:
                    in_straight = True
                    s = int(row['Distance'])
                    if not start or start > s:
                        start = s

                if (row['CurrentAction'] == 'Cornering') and in_straight:
                    in_straight = False
                    straight_cnt += 1
                    if (int(row['Distance']) - start)>150:
                        straights.append((start, int(row['Distance'])))
                    start = None
            return straights

        straights_by_car = []
        # Decorate telemetry with driver action
        for tel in list_telemetry:
            tel.loc[tel['Brake'] > 0, 'CurrentAction'] = 'Cornering'
            tel.loc[tel['Throttle'] > 97, 'CurrentAction'] = 'Full Throttle'
            tel.loc[(tel['Brake'] == 0) & (tel['Throttle'] < 97), 'CurrentAction'] = 'Cornering'

            # find straights for lap
            straights_by_car.append(find_straight(tel))


        def overlap(og, straight):
            (start1, end1) = og
            (start2, end2) = straight
            return end1 >= start2 and end2 >= start1

        # different telemetries could have a different set of straights
        # we put them all together, remove duplicates and then extend a straight
        # if different cars create overlapping straights.
        def merge_straights(straights_by_car):
            c = sorted(set(it.chain(*straights_by_car)))
            newc = []
            singles = []

            i = 0
            while i < len(c):
                # somehow in saudi arabia this is needed to remove something bad from the data
                if c[i] == (612, 619):
                    i += 1
                    continue
                if singles == []:
                    singles.append(c[i])
                    i += 1
                    continue

                if any(overlap(s, c[i]) for s in singles):
                    singles.append(c[i])
                else:
                    corn = (min(s[0] for s in singles), max(s[1] for s in singles))
                    newc.append(corn)
                    singles = [c[i]]

                i += 1

            if singles:
                newc.append((min(s[0] for s in singles), max(s[1] for s in singles)))

            return newc

        straights = merge_straights(straights_by_car)

        # Now we try to detect where corners are by reading the telemetry of all cars
        def find_corners(tel):
            corners = []
            tel.reset_index()
            corner_cnt = 1
            in_corner = False
            start, end = None, None

            for _, row in tel.iterrows():
                if (row['CurrentAction'] == 'Cornering') and not in_corner:
                    in_corner = True
                    s = int(row['Distance'])
                    if not start or start > s:
                        start = s

                if (row['CurrentAction'] == 'Full Throttle') and in_corner:
                    in_corner = False
                    if int(row['Distance'])-start >=40:
                        corners.append((start, int(row['Distance'])))
                        corner_cnt += 1
                        start = None
                    else:
                        start = None
            return corners

        corners_by_car = []
        # Decorate telemetry with driver action
        for tel in list_telemetry:
            tel.loc[tel['Brake'] > 0, 'CurrentAction'] = 'Cornering'
            tel.loc[tel['Throttle'] > 97, 'CurrentAction'] = 'Full Throttle'
            tel.loc[(tel['Brake'] == 0) & (tel['Throttle'] < 97), 'CurrentAction'] = 'Cornering'

            # find corners for lap
            corners_by_car.append(find_corners(tel))


        def overlap(og, corner):
            (start1, end1) = og
            (start2, end2) = corner
            return end1 >= start2 and end2 >= start1

        # different telemetries could have a different set of corners
        # we put them all together, remove duplicates and then extend a corner
        # if different cars create overlapping corners.
        def merge_corners(corners_by_car):
            c2 = sorted(set(it.chain(*corners_by_car)))
            newc2 = []
            singles2 = []

            i = 0
            while i < len(c2):
                # somehow in saudi arabia this is needed to remove something bad from the data
                if c2[i] == (612, 619):
                    i += 1
                    continue
                if singles2 == []:
                    singles2.append(c2[i])
                    i += 1
                    continue

                if any(overlap(s, c2[i]) for s in singles2):
                    singles2.append(c2[i])
                else:
                    corn2 = (min(s[0] for s in singles2), max(s[1] for s in singles2))
                    newc2.append(corn2)
                    singles2 = [c2[i]]

                i += 1

            if singles2:
                newc2.append((min(s[0] for s in singles2), max(s[1] for s in singles2)))

            return newc2

        corners = merge_corners(corners_by_car)
        straights.append([corners[-1][1],track_length(session, grand_prix)-100])
        def mini_pro(stream):
            # Ensure that all samples are interpolated
            dstream_start = stream[1] - stream[0]
            dstream_end = stream[-1] - stream[-2]
            return np.concatenate([[stream[0] - dstream_start], stream, [stream[-1] + dstream_end]])

        all_tels = []
        for tel in list_telemetry:
            all_tels.extend(tel['Distance'].tolist())
        distances = np.array(sorted(set(all_tels)))
        fully_interpolated_laps = []
        for i, ref in enumerate(list_telemetry):
            ltime = mini_pro(ref['Time'].dt.total_seconds().to_numpy())
            ldistance = mini_pro(ref['Distance'].to_numpy())
            lap_time = np.interp(distances, ldistance, ltime)

            fully_interpolated_laps.append(lap_time)

        # Now calculate the speeds by straight as well as the pos of the straight
        # it also calculates the time, but that isn't displayed because it's broken
        speeds_by_straight = []
        straights_deltas = []
        for straight in straights:
            speed_by_driver = []
            time = 0
            try:
                for tel, interp_lap in zip(list_telemetry, fully_interpolated_laps):
                    straight_speeds = tel['Speed'].loc[
                            (tel['Distance'] >= straight[0]) & (tel['Distance'] <= straight[1])]
                    straight_time_min = interp_lap[distances.searchsorted(straight[0])]
                    straight_time_max = interp_lap[distances.searchsorted(straight[1])]
                    if (straight_time_max-straight_time_min)>time:
                        time = (straight_time_max-straight_time_min)-time
                    else:
                        time = (straight_time_max-straight_time_min)-time
                    speed_by_driver.append(straight_speeds.max())
                speeds_by_straight.append(speed_by_driver)
                straights_deltas.append(time)
            except: pass

        # Now calculate the speeds by corner as well as the center of the corner
        # it also calculates the time, but that isn't displayed because it's broken
        speeds_by_corner = []
        corners_deltas = []
        corners_new = []
        for corner in corners:
            try:
                speed_by_driver2 = []
                time = 0
                for tel, interp_lap in zip(list_telemetry, fully_interpolated_laps):
                    corner_speeds = tel['Speed'].loc[(tel['Distance'] >= corner[0]) & (tel['Distance'] <= corner[1])]

                    if not corner_speeds.empty:

                        min_speed_idx = corner_speeds.idxmin()  # indice della velocità minima
                        min_speed = corner_speeds.loc[min_speed_idx]
                        min_distance = tel['Distance'].loc[min_speed_idx]

                        distance_minus_200 = min_distance - 200
                        idx_minus_200 = (tel['Distance'] - distance_minus_200).abs().idxmin()
                        distance_plus_200 = min_distance + 200
                        idx_plus_200 = (tel['Distance'] - distance_plus_200).abs().idxmin()

                        time = delta_time[idx_plus_200] - delta_time[idx_minus_200]
                        speed_by_driver2.append(corner_speeds.min())
                    else: continue
                corners_new.append((min_distance-200,min_distance+200))
                speeds_by_corner.append(speed_by_driver2)
                corners_deltas.append(time)
            except:pass


        speeds_mean1= []
        for i in speeds_by_straight:
            speeds_mean1.append((i[0]+i[1])/2)
        speeds_mean1.sort(reverse=True)
        speeds_mean = speeds_mean1[:NSTRAIGHTS]

        corners_mean1=[]
        for x in speeds_by_corner:
            corners_mean1.append((x[0]+x[1])/2)
        corners_mean1.sort()
        corners_mean = corners_mean1[:NCORNERS]

        for straight, speed_by_driver in zip(straights, speeds_by_straight):
            if (speed_by_driver[0] + speed_by_driver[1]) / 2 in speeds_mean:
                pos = straight[1]
                sorted_data = sorted(zip(drivers, speed_by_driver, colors), key=lambda x: x[1], reverse=True)
                max_speed = sorted_data[0][1]  # Velocità massima
                base_y = max_speed+16  # Altezza fissa per il primo valore
                spacing = 14   # Distanza fissa tra le scritte
                
                for idx, (driver, driver_speed, color) in enumerate(sorted_data):
                    delta = max_speed - driver_speed
                    speed_text = "{:.0f}".format(driver_speed) if idx == 0 else ("+0" if delta == 0 else "-{:.0f}".format(delta))
                    ax[0].text(pos + 65, base_y - (idx * spacing), speed_text, 
                            fontsize=10, fontweight='semibold', color=color, 
                            verticalalignment='top', horizontalalignment='center')
                    

        for corner, speed_by_driver2 in zip(corners, speeds_by_corner):
            if (speed_by_driver2[0] + speed_by_driver2[1]) / 2 in corners_mean:
                pos = corner[0]
                sorted_data = sorted(zip(drivers, speed_by_driver2, colors), key=lambda x: x[1], reverse=True)
                max_speed = sorted_data[0][1]  # Velocità massima
                base_y = max_speed +20  # Altezza fissa per il primo valore
                spacing = 14   # Distanza fissa tra le scritte
                
                for idx, (driver, driver_speed, color) in enumerate(sorted_data):
                    delta = max_speed - driver_speed
                    speed_text = "{:.0f}".format(driver_speed) if idx == 0 else ("+0" if delta == 0 else "-{:.0f}".format(delta))
                    ax[0].text(pos - 60, base_y - (idx * spacing), speed_text, 
                            fontsize=10, fontweight='semibold', color=color, 
                            verticalalignment='top', horizontalalignment='center')

        prev_corner=(-100,-100)
        for time_corner, corner in zip(corners_deltas, corners_new):
            if corner[0]-prev_corner[1] > 50:
                pos = statistics.mean(corner)
                if time_corner>0:
                    text = f' -{time_corner:.3f} '
                    color = colors[0]
                else:
                    text = f' {time_corner:.3f} '
                    color = colors[1]
                ax[4].text(pos-100, min(delta_time)+0.0, text, fontsize=SIZE_GAP, fontweight= 'semibold', color=color, verticalalignment='top')
                '''ax[0].axvline(x=corner[0], linewidth=1, color='green', alpha = 1)
                ax[0].axvline(x=corner[1], linewidth=1, color='green', alpha = 1)
                ax[4].axvline(x=corner[0], linewidth=1, color='green', alpha = 1)
                ax[4].axvline(x=corner[1], linewidth=1, color='green', alpha = 1)'''
                prev_corner=corner
            #ax[4].axvspan(corner[0], corner[1], color=color, alpha=0.2)

        img1 = load_image(drivers[0].lower())
        img2 = load_image(drivers[1].lower())
        tire1 = load_image(list_compounds[0])
        tire2 = load_image(list_compounds[1])

        drivers_images = [img1, img2]
        tire_images = [tire1, tire2]
        driver_positions = [0.75, 0.30]
        i=0
        for driver, tire, text, y_pos in zip(drivers_images, tire_images, list_legend, driver_positions):
            imagebox_driver = OffsetImage(driver, zoom=0.15)  # Modifica zoom se necessario
            ab_driver = AnnotationBbox(imagebox_driver, (0.80, y_pos-0.02), xycoords='figure fraction', frameon=False)
            fig.add_artist(ab_driver)
            
            imagebox_tire = OffsetImage(tire, zoom=0.065)  # Modifica zoom se necessario
            ab_tire = AnnotationBbox(imagebox_tire, (0.92, y_pos-0.07), xycoords='figure fraction', frameon=False)
            fig.add_artist(ab_tire)

            fig.text(0.92, y_pos+0.02, f'{text[:8]}', fontsize=20, ha='center', fontname='Verdana Pro', fontweight='semibold', color='white', verticalalignment='center')
            fig.text(0.92, y_pos, f'{text[8:]}', fontsize=15, ha='center', fontname='Verdana Pro', fontweight='semibold', color='white', verticalalignment='center') 
            fig.text(0.805, y_pos-0.16, str(drivers[i]), fontsize=21, ha='center', fontname='Verdana Pro', fontweight='semibold', color=colors[i], verticalalignment='center')
            line = Line2D([0.77, 0.84], [y_pos-0.185, y_pos-0.185], color=colors[i], lw=4)
            fig.add_artist(line)
            i+=1


        if list_sectors[0][0]<list_sectors[1][0]:
            fig.text(0.92, 0.63, list_sectors[0][0], ha="center", fontsize=15, color='green', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
            fig.text(0.92, 0.18, list_sectors[1][0], ha="center", fontsize=15, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
        elif list_sectors[0][0]>list_sectors[1][0]:
            fig.text(0.92, 0.63, list_sectors[0][0], ha="center", fontsize=15, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
            fig.text(0.92, 0.18, list_sectors[1][0], ha="center", fontsize=15, color='green', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
        else:
            fig.text(0.92, 0.63, list_sectors[0][0], ha="center", fontsize=15, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
            fig.text(0.92, 0.18, list_sectors[1][0], ha="center", fontsize=15, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
        if list_sectors[0][1]<list_sectors[1][1]:
            fig.text(0.92, 0.60, list_sectors[0][1], ha="center", fontsize=15, color='green', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
            fig.text(0.92, 0.15, list_sectors[1][1], ha="center", fontsize=15, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
        elif list_sectors[0][1]>list_sectors[1][1]:
            fig.text(0.92, 0.60, list_sectors[0][1], ha="center", fontsize=15, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
            fig.text(0.92, 0.15, list_sectors[1][1], ha="center", fontsize=15, color='green', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
        else:
            fig.text(0.92, 0.60, list_sectors[0][1], ha="center", fontsize=15, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
            fig.text(0.92, 0.15, list_sectors[1][1], ha="center", fontsize=15, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
        if list_sectors[0][2]<list_sectors[1][2]:
            fig.text(0.92, 0.57, list_sectors[0][2], ha="center", fontsize=15, color='green', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
            fig.text(0.92, 0.12, list_sectors[1][2], ha="center", fontsize=15, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
        elif list_sectors[0][2]>list_sectors[1][2]:
            fig.text(0.92, 0.57, list_sectors[0][2], ha="center", fontsize=15, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
            fig.text(0.92, 0.12, list_sectors[1][2], ha="center", fontsize=15, color='green', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
        else:
            fig.text(0.92, 0.57, list_sectors[0][2], ha="center", fontsize=15, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)
            fig.text(0.92, 0.12, list_sectors[1][2], ha="center", fontsize=15, color='#D9D9D9', fontname='Verdana Pro', fontweight='semibold', transform=fig.transFigure)


        plt.tight_layout()    
        fig.subplots_adjust(hspace = 0.0)

        plt.xlim(-5,max(list_telemetry[0]['Distance'])+50)
        plt.subplots_adjust(left=None, bottom=None, right=None, top=None, wspace=None, hspace=None)

        fig.text(0.04, 0.96, f'{grand_prix} GP ANALYSIS', fontsize=17, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center')
        fig.text(0.375, 0.5, f'IURLA F1', fontsize=25, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center', ha='center', alpha=0.4)
        return fig
    
    except Exception:
        logger.exception("Chart error")
        return None

def plot_weather_lines(session, grand_prix, year, session_type):
    try:
        fastf1.plotting.setup_mpl(color_scheme='fastf1', misc_mpl_mods=False)
        if year == 2026:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': "#47B44A", 'SAU': "#47B44A",
                        'Cadillac': '#4C4C4C'}

            dict_driver_team = {'ANT': 'Mercedes', 'RUS': 'Mercedes', 'VES': 'Mercedes',
                                'VER': 'Red Bull Racing', 'HAD': 'Red Bull Racing', 'MAX': 'Red Bull Racing', 'IWA': 'Red Bull Racing', 'TSU': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren', 'DUN': 'McLaren',
                                'LEC': 'Ferrari', 'HAM': 'Ferrari', 'GIO': 'Ferrari', 'BEG': 'Ferrari',
                                'LAW': 'RB', 'LIN': 'RB', 'LAW': 'Racing Bulls', 'HAD': 'Racing Bulls',
                                'GAS': 'Alpine', 'COL': 'Alpine', 'DOO': 'Alpine', 'HIR': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAI': 'Williams', 'BRO': 'Williams', 'MAR': 'Williams',
                                'OCO': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HIR': 'Haas F1 Team',
                                'HUL': 'Kick Sauber', 'BOR': 'Kick Sauber', 'ARO': 'Kick Sauber',
                                'PER': 'Cadillac', 'BOT': 'Cadillac'}
            data_pilot_color = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#00d2be'),           'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'HAD': ('-', '#0000FF'),   'IWA': ('--', '#5858fc'), 'TSU': ('--', '#5858fc'),
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#dc0000'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'LIN': ('-', '#2b4562'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00c5dd'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#ffffff'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', "#47B44A"),   'BOR': ('-', '#47B44A'),   'SHW': ('--', '#4C4C4C'), 'ZHO': ('--', '#006f62'), 'ARO': ('--', '#00E701'),
                                        'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})

            data_pilot_color_different = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#44fceb'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                                'VER': ('-', '#0000FF'),   'HAD': ('-', '#5858fc'),   'IWA': ('--', '#5858fc'), 'TSU': ('--','#5858fc'), 
                                                'NOR': ('-', '#ff8700'),   'PIA': ('-', '#fcb25d'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                                'LEC': ('-', '#dc0000'),   'HAM': ('-', '#ff5959'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                                'LAW': ('-', '#2b4562'),   'LIN': ('-', '#4a6685'),   'SAR': ('--', '#006f62'),
                                                'COL': ('-', '#fca4cc'),   'GAS': ('-', '#FE86BC'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                                'ALO': ('-', '#006f62'),   'STR': ('-', '#029c8a'),   'DRU': ('--', '#006f62'),
                                                'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00A0DD'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                                'OCO': ('-', '#ffffff'),   'BEA': ('-', '#f7e6e6'),   'MAG': ('--', '#006f62'),
                                                'HUL': ('-', '#00E701'),   'BOR': ('-', '#6df76d'),   'SHW': ('--', '#00E701'), 'ARO': ('--', '#00E701'), 'ZHO': ('--', '#006f62'),
                                                'PER': ('-', '#4C4C4C'),   'BOT': ('-', '#4C4C4C')})
            
        if year == 2025:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#00E701', 'SAU': '#00E701'}

            dict_driver_team = {'ANT': 'Mercedes', 'RUS': 'Mercedes', 'BOT': 'Mercedes', 'VES': 'Mercedes',
                                'VER': 'Red Bull Racing', 'TSU': 'Red Bull Racing', 'MAX': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'IWA': 'Red Bull Racing', 'LIN': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren', 'DUN': 'McLaren',
                                'LEC': 'Ferrari', 'HAM': 'Ferrari', 'GIO': 'Ferrari', 'BEG': 'Ferrari',
                                'LAW': 'RB', 'HAD': 'RB', 'LAW': 'Racing Bulls', 'HAD': 'Racing Bulls',
                                'GAS': 'Alpine', 'COL': 'Alpine', 'DOO': 'Alpine', 'HIR': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAI': 'Williams', 'BRO': 'Williams', 'MAR': 'Williams',
                                'OCO': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HIR': 'Haas F1 Team',
                                'HUL': 'Kick Sauber', 'BOR': 'Kick Sauber', 'ARO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'RUS': ('-', '#00d2be'),   'ANT': ('-', '#00d2be'),   'BOT': ('--', '#00d2be'), 'VES': ('--', '#44fceb'),
                                        'VER': ('-', '#0000FF'),   'TSU': ('-', '#0000FF'),   'PER': ('--', '#006f62'), 'IWA': ('--', '#5858fc'), 'LIN': ('--', '#5858fc'),
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),   'RIC': ('--', '#006f62'), 'DUN': ('-', '#fcb25d'),
                                        'LEC': ('-', '#dc0000'),   'HAM': ('-', '#dc0000'),   'GIO': ('--', '#ffffff'), 'BEG': ('--', '#dc0000'),
                                        'LAW': ('-', '#2b4562'),   'HAD': ('-', '#2b4562'),   'SAR': ('--', '#006f62'),
                                        'COL': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'), 'HIR': ('-', '#FE86BC'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAI': ('-', '#00c5dd'),   'BRO': ('--', '#00c5dd'), 'MAR': ('--', '#00c5dd'), 
                                        'OCO': ('-', '#ffffff'),   'BEA': ('-', '#ffffff'),   'MAG': ('--', '#006f62'),
                                        'HUL': ('-', '#00E701'),   'BOR': ('-', '#00E701'),   'SHW': ('--', '#00E701'), 'ZHO': ('--', '#006f62'), 'ARO': ('--', '#00E701')})
        if year == 2024:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#00E701', 'SAU': '#00E701'}

            dict_driver_team = {'HAM': 'Mercedes', 'RUS': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'LAW': 'RB', 'TSU': 'RB', 'RIC': 'RB',
                                'GAS': 'Alpine', 'OCO': 'Alpine', 'DOO': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin', 'DRU': 'Aston Martin',
                                'ALB': 'Williams', 'SAR': 'Williams', 'COL': 'Williams',
                                'MAG': 'Haas F1 Team', 'BEA': 'Haas F1 Team', 'HUL': 'Haas F1 Team',
                                'BOT': 'Kick Sauber', 'ZHO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'LAW': ('-', '#2b4562'),   'RIC': ('--', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),   'DOO': ('--', '#fca4cc'),
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'DRU': ('--', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00c5dd'),   'COL': ('--', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#ffffff'),   'BEA': ('--', '#ffffff'),
                                        'BOT': ('-', '#00E701'),   'ZHO': ('-', '#00E701')})  
        if year == 2023:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'RUS': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'PIA': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'LAW': 'RB', 'TSU': 'RB', 'RIC': 'RB', 'DEV': 'RB',
                                'GAS': 'Alpine', 'OCO': 'Alpine', 'DOO': 'Alpine',
                                'ALO': 'Aston Martin', 'STR': 'Aston Martin',
                                'ALB': 'Williams', 'SAR': 'Williams',
                                'MAG': 'Haas F1 Team', 'HUL': 'Haas F1 Team',
                                'BOT': 'Kick Sauber', 'ZHO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'PIA': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'RIC': ('-', '#2b4562'),   'DEV': ('--', '#2b4562'), 'LAW': ('--', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'GAS': ('-', '#fca4cc'),  
                                        'ALO': ('-', '#006f62'),   'STR': ('-', '#006f62'),   
                                        'ALB': ('-', '#00c5dd'),   'SAR': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'HUL': ('-', '#ffffff'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#5c0a0a')})  
        if year == 2022:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'RUS': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'RIC': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'GAS': 'RB', 'TSU': 'RB', 
                                'ALO': 'Alpine', 'OCO': 'Alpine', 
                                'VET': 'Aston Martin', 'STR': 'Aston Martin', 'HUL': 'Aston Martin',
                                'ALB': 'Williams', 'LAT': 'Williams', 'DEV': 'Williams',
                                'MAG': 'Haas F1 Team', 'MSC': 'Haas F1 Team',
                                'BOT': 'Kick Sauber', 'ZHO': 'Kick Sauber'} 
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'RUS': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#fca4cc'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#006f62'),   'HUL': ('-', '#006f62'),
                                        'ALB': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   'DEV': ('-', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'MSC': ('-', '#ffffff'),  
                                        'BOT': ('-', '#5c0a0a'),   'ZHO': ('-', '#5c0a0a')})  
        if year == 2021:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#FE86BC', 'ALP': '#FE86BC', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#006F62', 'AST': '#006F62',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'PER': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'RIC': 'McLaren',
                                'LEC': 'Ferrari', 'SAI': 'Ferrari', 
                                'GAS': 'RB', 'TSU': 'RB', 
                                'ALO': 'Alpine', 'OCO': 'Alpine', 
                                'VET': 'Aston Martin', 'STR': 'Aston Martin',
                                'RUS': 'Williams', 'LAT': 'Williams',
                                'MAZ': 'Haas F1 Team', 'MSC': 'Haas F1 Team',
                                'RAI': 'Kick Sauber', 'GIO': 'Kick Sauber', 'KUB': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'PER': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'RIC': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'SAI': ('-', '#dc0000'),   
                                        'TSU': ('-', '#2b4562'),   'GAS': ('-', '#2b4562'),
                                        'OCO': ('-', '#fca4cc'),   'ALO': ('-', '#fca4cc'),  
                                        'VET': ('-', '#006f62'),   'STR': ('-', '#006f62'),   
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   
                                        'MSC': ('-', '#ffffff'),   'MAZ': ('-', '#ffffff'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a'),   'KUB': ('-', '#5c0a0a')})  
        if year == 2020:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#fde910', 'ALP': '#fde910', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#fca4cc', 'AST': '#fca4cc',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'ALB': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'SAI': 'McLaren',
                                'LEC': 'Ferrari', 'VET': 'Ferrari', 
                                'GAS': 'RB', 'KVY': 'RB', 
                                'RIC': 'Alpine', 'OCO': 'Alpine', 
                                'PER': 'Aston Martin', 'STR': 'Aston Martin', 'HUL': 'Aston Martin',
                                'RUS': 'Williams', 'LAT': 'Williams', 'AIT': 'Williams',
                                'MAG': 'Haas F1 Team', 'GRO': 'Haas F1 Team', 'FIT': 'Haas F1 Team',
                                'RAI': 'Kick Sauber', 'GIO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#2b4562'),
                                        'OCO': ('-', '#fde910'),   'RIC': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#fca4cc'),   'HUL': ('-', '#fca4cc'),
                                        'RUS': ('-', '#00c5dd'),   'LAT': ('-', '#00c5dd'),   'AIT': ('-', '#00c5dd'),
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),   'FIT': ('-', '#ffffff'),
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a')})    
        if year == 2019:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#fde910', 'ALP': '#fde910', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#fca4cc', 'AST': '#fca4cc',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'ALB': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'NOR': 'McLaren', 'SAI': 'McLaren',
                                'LEC': 'Ferrari', 'VET': 'Ferrari', 
                                'GAS': 'RB', 'KVY': 'RB', 
                                'RIC': 'Alpine', 'HUL': 'Alpine', 
                                'PER': 'Aston Martin', 'STR': 'Aston Martin',
                                'RUS': 'Williams', 'KUB': 'Williams',
                                'MAG': 'Haas F1 Team', 'GRO': 'Haas F1 Team',
                                'RAI': 'Kick Sauber', 'GIO': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'ALB': ('-', '#0000FF'),  
                                        'NOR': ('-', '#ff8700'),   'SAI': ('-', '#ff8700'),  
                                        'LEC': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'KVY': ('-', '#2b4562'),
                                        'HUL': ('-', '#fde910'),   'RIC': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'STR': ('-', '#fca4cc'),   
                                        'RUS': ('-', '#00c5dd'),   'KUB': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),  
                                        'RAI': ('-', '#5c0a0a'),   'GIO': ('-', '#5c0a0a')})
        if year == 2018:
            data_teams_color = {'Mercedes': '#00D2BE', 'MER': '#00D2BE',         'Red Bull Racing': '#0000FF', 'RDB': '#0000FF',
                        'McLaren': '#FF8700', 'MCL': '#FF8700',         'Ferrari': '#dc0000', 'FER': '#dc0000',
                        'RB': '#2b4562', 'RB': '#2b4562',              'Alpine': '#fde910', 'ALP': '#fde910', 'Racing Bulls': '#2b4562',
                        'Williams': '#00A0DD', 'WIL': '#00A0DD',        'Aston Martin': '#fca4cc', 'AST': '#fca4cc',
                        'Haas F1 Team': '#ffffff', 'HAA': '#ffffff',    'Kick Sauber': '#5c0a0a', 'SAU': '#5c0a0a'}

            dict_driver_team = {'HAM': 'Mercedes', 'BOT': 'Mercedes',
                                'VER': 'Red Bull Racing', 'RIC': 'Red Bull Racing', 'MAX': 'Red Bull Racing',
                                'ALO': 'McLaren', 'VAN': 'McLaren',
                                'RAI': 'Ferrari', 'VET': 'Ferrari', 
                                'GAS': 'RB', 'HAR': 'RB', 
                                'SAI': 'Alpine', 'HUL': 'Alpine', 
                                'PER': 'Aston Martin', 'OCO': 'Aston Martin',
                                'STR': 'Williams', 'SIR': 'Williams',
                                'MAG': 'Haas F1 Team', 'GRO': 'Haas F1 Team',
                                'LEC': 'Kick Sauber', 'ERI': 'Kick Sauber'}
            data_pilot_color = ColorMap({'HAM': ('-', '#00d2be'),   'BOT': ('-', '#00d2be'),
                                        'VER': ('-', '#0000FF'),   'RIC': ('-', '#0000FF'),  
                                        'ALO': ('-', '#ff8700'),   'VAN': ('-', '#ff8700'),  
                                        'RAI': ('-', '#dc0000'),   'VET': ('-', '#dc0000'),   
                                        'GAS': ('-', '#2b4562'),   'HAR': ('-', '#2b4562'),
                                        'HUL': ('-', '#fde910'),   'SAI': ('-', '#fde910'),  
                                        'PER': ('-', '#fca4cc'),   'OCO': ('-', '#fca4cc'),   
                                        'STR': ('-', '#00c5dd'),   'SIR': ('-', '#00c5dd'),  
                                        'MAG': ('-', '#ffffff'),   'GRO': ('-', '#ffffff'),  
                                        'LEC': ('-', '#5c0a0a'),   'ERI': ('-', '#5c0a0a')})

        weather = session.weather_data.copy()
        fig, ax = plt.subplots(figsize=(10, 5))

        if 'RACE' in session_type.upper():
            laps = session.laps
            drivers = laps['Driver'].unique()

            ref_driver = drivers[0]
            ref_laps = laps.pick_drivers(ref_driver)

            weather_per_lap = []
            for i in range(len(ref_laps)):
                lap_start = ref_laps.iloc[i]['LapStartTime']
                weather_slice = weather[(weather['Time'] >= lap_start) & (weather['Time'] < lap_start + ref_laps.iloc[i]['LapTime'])]
                if not weather_slice.empty:
                    avg_air = weather_slice['AirTemp'].mean()
                    avg_track = weather_slice['TrackTemp'].mean()
                    weather_per_lap.append((i+1, avg_air, avg_track))

            laps_num, air_temp, track_temp = zip(*weather_per_lap)

            ax.plot(laps_num, air_temp, label='AIR TEMPERATURE (°C)', color='tab:blue', linewidth=2)
            ax.plot(laps_num, track_temp, label='TRACK TEMPERATURE (°C)', color='tab:green', linewidth=2)

            


            # Annotazioni ARIA
            max_air = max(air_temp)
            min_air = min(air_temp)
            max_air_lap = laps_num[air_temp.index(max_air)]
            min_air_lap = laps_num[air_temp.index(min_air)]

            ax.annotate(f"{max_air:.1f}°C", xy=(max_air_lap, max_air), xytext=(0, 10), textcoords='offset points', ha='center',  fontsize=11, fontweight='semibold')
            ax.annotate(f"{min_air:.1f}°C", xy=(min_air_lap, min_air), xytext=(0, -15), textcoords='offset points', ha='center',  fontsize=11, fontweight='semibold')

            # Annotazioni PISTA
            max_track = max(track_temp)
            min_track = min(track_temp)
            max_track_lap = laps_num[track_temp.index(max_track)]
            min_track_lap = laps_num[track_temp.index(min_track)]

            ax.annotate(f"{max_track:.1f}°C", xy=(max_track_lap, max_track), xytext=(0, 10),  textcoords='offset points', ha='center',  fontsize=11, fontweight='semibold')
            ax.annotate(f"{min_track:.1f}°C", xy=(min_track_lap, min_track), xytext=(0, -15), textcoords='offset points', ha='center',  fontsize=11, fontweight='semibold')

            ax.set_xlabel("LAPS", fontname='Verdana Pro', fontweight='semibold')
            ax.xaxis.set_major_locator(ticker.MultipleLocator(5))

            min_air = min(air_temp)
            max_track = max(track_temp)
            ax.set_ylim(bottom=min_air - 5, top=max_track+2)
            ax.yaxis.set_major_locator(ticker.MultipleLocator(5))

        else:
            weather = weather.set_index('Time')
            time_interval = timedelta(minutes=5)
            weather = weather.resample(time_interval).mean().dropna().reset_index()

            time_in_minutes = (weather['Time'] - weather['Time'].iloc[0]).dt.total_seconds() / 60
            mask_60min = time_in_minutes <= 60
            time_in_minutes = time_in_minutes[mask_60min]
            air = weather['AirTemp'][mask_60min]
            track = weather['TrackTemp'][mask_60min]

            ax.plot(time_in_minutes, air, label='AIR TEMPERATURE (°C)', color='tab:blue', linewidth=2.2)
            ax.plot(time_in_minutes, track, label='TRACK TEMPERATURE (°C)', color='tab:green', linewidth=2.2)

            

            
            max_air = air.max()
            min_air = air.min()
            max_air_time = time_in_minutes[air.idxmax()]
            min_air_time = time_in_minutes[air.idxmin()]

            ax.annotate(f"{max_air:.1f}°C", xy=(max_air_time, max_air), xytext=(0, 10), textcoords='offset points', ha='center',  fontsize=11, fontweight='semibold')
            ax.annotate(f"{min_air:.1f}°C", xy=(min_air_time, min_air), xytext=(0, -15), textcoords='offset points', ha='center',  fontsize=11, fontweight='semibold')

            # Annotazioni PISTA
            max_track = track.max()
            min_track = track.min()
            max_track_time = time_in_minutes[track.idxmax()]
            min_track_time = time_in_minutes[track.idxmin()]

            ax.annotate(f"{max_track:.1f}°C", xy=(max_track_time, max_track), xytext=(0, 10), textcoords='offset points', ha='center',  fontsize=11, fontweight='semibold')
            ax.annotate(f"{min_track:.1f}°C", xy=(min_track_time, min_track), xytext=(0, -15), textcoords='offset points', ha='center',  fontsize=11, fontweight='semibold')

            ax.set_xlabel("TIME (Minutes)", fontname='Verdana Pro', fontweight='semibold')
            ax.xaxis.set_major_locator(ticker.MultipleLocator(5))

            min_air = air.min()
            max_track = track.max()
            ax.set_ylim(bottom=min_air - 5, top=max_track+2)
            ax.yaxis.set_major_locator(ticker.MultipleLocator(5))

        ax.set_ylabel("TEMPERATURE [°C]", fontname='Verdana Pro', fontweight='semibold')
        plt.suptitle(f"TEMPERATURE TREND {session.name.upper()}", size=16, fontname='Verdana Pro', fontweight='bold')
        ax.grid(True, axis='y', linewidth=0.6, alpha=0.3)
        ax.legend()
        plt.tight_layout()
        fig.text(0.01, 0.96, f'{grand_prix} GP ANALYSIS', fontsize=12.5, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center')
        fig.text(0.5, 0.5, f'IURLA F1', fontsize=25, fontname='Verdana Pro', fontweight='bold', color='white', verticalalignment='center', ha='center', alpha=0.4)

        return fig

    except Exception:
        logger.exception("Chart error")
        return None
