# The basics
import numpy as np
import matplotlib.pyplot as plt
import pandas as pd
import geopandas as gpd
import seaborn as sns

# System imports
import sys
import os
from pathlib import Path

# Special imports
import flopy
import pickle
import imageio.v2 as imageio
from shapely.geometry import Point
from fpdf import FPDF
import matplotlib as mpl
from matplotlib import patches as mpatches
from matplotlib.patches import Patch
from matplotlib.lines import Line2D
from scipy.interpolate import griddata
import contextily as ctx
from matplotlib.colors import BoundaryNorm, ListedColormap
from matplotlib import cm
from matplotlib import colormaps
import contextily as ctx
import matplotlib.colors as colors
import matplotlib.colors as mcolors
from matplotlib.ticker import FuncFormatter
from scipy.stats import linregress
from docx import Document
from docx.shared import Inches
from docx.enum.text import WD_ALIGN_PARAGRAPH
import shutil
import pymannkendall as mk
from mapclassify import NaturalBreaks
import matplotlib.ticker as mticker
from matplotlib.cm import ScalarMappable


# # Misc. Stand-Alone Functions
# # Strongly recommended so text stays editable in vector outputs
# mpl.rcParams["pdf.fonttype"] = 42
# mpl.rcParams["ps.fonttype"]  = 42

# “Final size” presets (inches). Adjust if you learn WRR uses slightly different widths in production.
AGU_SINGLE_COL_IN  = 3.5
AGU_ONEHALF_COL_IN = 5.0
AGU_DOUBLE_COL_IN  = 7.2

def save_figure_agu(
    fig,
    out_basepath,                 # no extension
    *,
    width_in=None,                # set final width here
    height_in=None,               # optional; if None keeps current aspect
    formats=("png", "pdf"),       # default: png for quick viewing, pdf for vector/print
    dpi_raster=600,
    transparent=False,
    tight=True
                    ):
    os.makedirs(os.path.dirname(out_basepath), exist_ok=True)

    if width_in is not None:
        if height_in is None:
            # preserve aspect ratio
            w0, h0 = fig.get_size_inches()
            height_in = (h0 / w0) * width_in
        fig.set_size_inches(width_in, height_in)

    save_kwargs = {}
    if tight:
        save_kwargs.update(dict(bbox_inches="tight", pad_inches=0.02))

    for fmt in formats:
        out = f"{out_basepath}.{fmt}"
        if fmt.lower() in ("png", "jpg", "jpeg", "tif", "tiff"):
            fig.savefig(out, dpi=dpi_raster, transparent=transparent, **save_kwargs)
        else:
            # pdf/eps/svg ignore dpi for vector elements, but keep it anyway for embedded rasters
            fig.savefig(out, transparent=transparent, **save_kwargs)

def save_fig_png_pdf(fig, out_basepath, extra_fmt=None, **kwargs):
    """
    Save a figure as both PNG and PDF via save_figure_agu. If extra_fmt is
    given (e.g. a caller-supplied fig_fmt) and isn't already png/pdf, it's
    saved as well, so existing callers that requested a specific format
    still get it in addition to the new png+pdf default.
    """
    formats = ['png', 'pdf']
    if extra_fmt and extra_fmt.lower() not in formats:
        formats.append(extra_fmt.lower())
    save_figure_agu(fig, out_basepath, formats=tuple(formats), **kwargs)

def make_city_gdf(projection):
    # Define city names and (longitude, latitude) coordinates
    cities = {
        "Sacramento": (-121.4944, 38.5816),
        "Woodland": (-121.7733, 38.6785),
        "Yuba City": (-121.6169, 39.1404),
        "Orland": (-122.1933, 39.7471),
        # "Corning": (-122.1792, 39.9271),
        # "Willows": (-122.1933, 39.5241),
        "Red Bluff": (-122.2358, 40.1785),
        # "Davis": (-121.7405, 38.5449),
        "Chico": (-121.8375, 39.7285),
        "Redding": (-122.3917, 40.5865),
        "Fairfield": (-122.0016, 38.2494),
        "Lodi": (-121.2725, 38.1341),
    }

    # Convert to GeoDataFrame (WGS84 - lon/lat)
    city_gdf = gpd.GeoDataFrame(
        {"City": list(cities.keys())},
        geometry=[Point(xy) for xy in cities.values()],
        crs="EPSG:4326"
    )

    # Reproject to match your model CRS (assumed EPSG:26910 - UTM Zone 10N)
    city_gdf = city_gdf.to_crs(projection)

    return city_gdf

def format_sigfig(value, sigfigs=2):
    formatted = f"{value:.{sigfigs}g}"
    # Ensure trailing .0 for integers if needed
    if '.' not in formatted and 'e' not in formatted:
        formatted += '.0'
    return formatted

def safe_mk_test(ts, label=None):
    try:
        return mk.original_test(ts.dropna())
    except Exception as e:
        print(f"[{label}] MK test failed:", e)
        return None

# Fixed (not colormap-sampled) blue/red anchors: every entry stays clearly
# visible against white, unlike sampling a diverging colormap near its
# washed-out center band.
WELL_NEST_BLUES = ['#08306b', '#2171b5', '#6baed6']
WELL_NEST_REDS = ['#cb181d', '#a50f15', '#67000d']

def get_well_nest_line_style(n):
    """
    Colors run shallow (blue) -> deep (red); linestyles cycle as a second,
    redundant encoding so individual screens stay distinguishable in greyscale.
    """
    n_blue = (n + 1) // 2
    n_red = n // 2
    colors = ([WELL_NEST_BLUES[i % len(WELL_NEST_BLUES)] for i in range(n_blue)] +
              [WELL_NEST_REDS[i % len(WELL_NEST_REDS)] for i in range(n_red)])
    linestyle_cycle = ['-', '--', ':', '-.', (0, (3, 1, 1, 1)), (0, (3, 5, 1, 5))]
    styles = [linestyle_cycle[i % len(linestyle_cycle)] for i in range(n)]
    return colors, styles

BOXPLOT_HATCH_CYCLE = ['', '//', 'xx', '..', '\\\\']

def style_boxplot_hue_patches(ax, model_palette, hatch_dict):
    """
    Give each hue's box patches a distinct hatch (in addition to color) so
    grouped boxplots stay distinguishable in greyscale/colorblind viewing.
    Matches by facecolor, since seaborn's box-patch draw order isn't reliably
    predictable (it's hue-major/category-minor using first-appearance hue
    order, not alphabetical, and blocks vary in size when a category is
    missing a hue). This requires the boxplot call to use saturation=1, since
    seaborn's default saturation=0.75 desaturates fills relative to the
    palette passed in, which otherwise breaks the match.
    """
    color_to_model = {tuple(np.round(rgb, 3)): model for model, rgb in model_palette.items()}
    for patch in ax.patches:
        if type(patch).__name__ != 'PathPatch':
            continue
        rgb = tuple(np.round(patch.get_facecolor()[:3], 3))
        model = color_to_model.get(rgb)
        if model is not None:
            patch.set_hatch(hatch_dict[model])

def plot_well_nest_lines(df, ax):
    """Plot each column of df with a colorblind/greyscale-safe blue->red color + linestyle."""
    colors, styles = get_well_nest_line_style(len(df.columns))
    for col, color, style in zip(df.columns, colors, styles):
        ax.plot(df.index, df[col], color=color, linestyle=style, label=col)

class ClassyNests:
    def __init__(self, data_path='Obs_WellNest_Data'):
        self.data_path = data_path
        self.data_dict = {}           # Dictionary for column explanations
        self.well_nest_station_df = pd.DataFrame()  # DataFrame with station information
        self.head_ft_AMSL_df = pd.DataFrame()    # head values in feet AMSL
        self.head_m_AMSL_df = pd.DataFrame()     # head values in meters AMSL
        self.VG_df = pd.DataFrame()     # Top-bottom Vertical Gradient values
        self.VG_df = pd.DataFrame()             # VGs between all layer pairs
        self.gdf = gpd.GeoDataFrame()           # GeoDataFrame for spatial data
        self.name = 'Observed'       # Name of the dataset

    def import_data(self, latest_date=None, projection='EPSG:4269'):
        # File paths
        data_dict_file = os.path.join(self.data_path, 'daily-data-dictionary.csv')
        station_data_file = os.path.join(self.data_path, 'gwl-stations_EDITED.csv')
        # monthly_data_file = os.path.join(self.data_path, 'gwl-monthly.csv')
        monthly_data_file = os.path.join(self.data_path, 'gwl-monthly-updated-Dec2025.csv')

        # save the crs
        self.projection = projection

        # Read data
        self.data_dict = pd.read_csv(data_dict_file)
        self.well_nest_station_df = pd.read_csv(station_data_file, index_col='STATION')

        # Add midpoint elevation to the well_nest_station_df
        self.well_nest_station_df['SCREEN_TOP_ELE_FT'] = self.well_nest_station_df['ELEV'] - self.well_nest_station_df['SCREEN_TOP_DEPTH_FT']
        self.well_nest_station_df['SCREEN_BOT_ELE_FT'] = self.well_nest_station_df['ELEV'] - self.well_nest_station_df['SCREEN_BOT_DEPTH_FT']
        self.well_nest_station_df['SCREEN_MID_ELE_FT'] = (self.well_nest_station_df['SCREEN_TOP_ELE_FT'] + self.well_nest_station_df['SCREEN_BOT_ELE_FT']) / 2

        # Clean any trailing or leading spaces in the WELL_NEST_NAME column & swap underscores for spaces
        self.well_nest_station_df['WELL_NEST_NAME'] = self.well_nest_station_df['WELL_NEST_NAME'].str.strip().str.replace('_', ' ')
        
        # if 17N01E24A002M in index, drop it (it has no timeseries data)
        if '17N01E24A002M' in self.well_nest_station_df.index:
            self.well_nest_station_df = self.well_nest_station_df.drop(index='17N01E24A002M')

        # Read monthly data
        monthly_data = pd.read_csv(monthly_data_file)

        # Process dates
        monthly_data['MSMT_DATE'] = pd.to_datetime(monthly_data['MSMT_DATE'])

        # Create timeseries DataFrame
        head_ft_df = monthly_data.pivot(index='MSMT_DATE', columns='STATION', values='WSE')

        # Specifcy wells that should be combined through time since one replaces the other
        # Make sure they have about the same depth
        original_and_replacement_perfs = ['21N04W12A001M','21N04W12A004M']

        # Combine the wells for the GLE_12A Well Nest
        head_ft_df['21N04W12A001M'] = head_ft_df[original_and_replacement_perfs].mean(axis=1)
        head_ft_df.drop(columns='21N04W12A004M', inplace=True)
        # Also drop this station from the well_nest_station_df
        self.well_nest_station_df.drop(index='21N04W12A004M', inplace=True)

        self.head_ft_AMSL_df = head_ft_df
        self.head_m_AMSL_df = head_ft_df * 0.3048  # Convert feet to meters

        if latest_date is not None:
            self.head_ft_AMSL_df = self.head_ft_AMSL_df[self.head_ft_AMSL_df.index <= latest_date]
            self.head_m_AMSL_df = self.head_m_AMSL_df[self.head_m_AMSL_df.index <= latest_date]

    def compute_VGs(self):
        """
        Compute vertical gradients (VGs) between wells in each well nest.
        - Saves VGs between each layer pair and the top-bottom VG.
        """
        # Initialize dictionaries to store VG time series
        vg_records = {}

        # Loop over each unique well nest
        for well_nest in self.well_nest_station_df['WELL_NEST_NAME'].unique():
        # for well_nest in ['Sutter County MW-5']:
            try:
                # Get all wells in this nest
                nest_wells = self.well_nest_station_df[self.well_nest_station_df['WELL_NEST_NAME'] == well_nest]

                # Sort wells by screen mid elevation (shallower to deeper)
                nest_wells = nest_wells.sort_values(by='SCREEN_MID_ELE_FT', ascending=False)
                stations = nest_wells.index.tolist()

                # get the head for each station
                head_df = self.head_ft_AMSL_df[stations]

                # get the head diffs subtracting the head in the deep well from the head in the shallow well
                head_diffs = head_df.diff(periods=-1, axis=1)

                # get the elev diffs
                elev_diffs = nest_wells['SCREEN_MID_ELE_FT'].diff(periods=-1)

                # get the VGs
                VGs = head_diffs / elev_diffs

                # drop any completely empty columns
                VGs = VGs.dropna(axis=1, how='all')

                # rename the columns
                VGs.columns = [f'{well_nest}_{col}_to_{col2}' for col, col2 in zip(stations, stations[1:])]
                
                # if there are more than 2 wells in the nest compute the top-to-bottom VG
                if len(stations) > 2:
                    # add a top-to-bottom VG
                    top_head = head_df.iloc[:, 0]
                    bot_head = head_df.iloc[:, -1]
                    top_bot_diff = top_head - bot_head
                    top_bot_elev_diff = nest_wells['SCREEN_MID_ELE_FT'].iloc[0] - nest_wells['SCREEN_MID_ELE_FT'].iloc[-1]
                    top_bot_VG = top_bot_diff / top_bot_elev_diff
                    VGs[f'{well_nest}_Top_to_Bottom'] = top_bot_VG

                # save the VGs
                # append on the right side of the df adding new cols
                vg_records.update(VGs)

            except Exception as e:
                print(f'Error computing VG for {well_nest}: {e}')

        # Combine VG time series into DataFrames
        if vg_records:
            self.VG_df = pd.DataFrame(vg_records)
        else:
            self.VG_df = pd.DataFrame()

    def create_gdf(self):
        # Create GeoDataFrame for well nests
        # Projection indicates the output coordinate system
        self.well_nest_station_df['geometry'] = gpd.points_from_xy(
            self.well_nest_station_df['LONGITUDE'], self.well_nest_station_df['LATITUDE'])
        self.gdf = gpd.GeoDataFrame(
            self.well_nest_station_df, geometry='geometry', crs='EPSG:4269'
        ).to_crs(self.projection)

    def get_data(self):
        return self.head_ft_AMSL_df, self.head_m_AMSL_df, self.VG_df, self.gdf

    def plot_head_and_vg_timeseries(self, well_nest_name, save_path=None, axes=None, show_percentile_hlines_bool=False, fancy_legend_bool=False, fig_fmt='png'):
        """
        Plot head and VG time series for a given well nest.
        """
        # Get stations in the well nest
        nest_wells = self.well_nest_station_df[
            self.well_nest_station_df['WELL_NEST_NAME'] == well_nest_name
        ]
        stations_in_nest = nest_wells.index.tolist()

        # Make sure station_in_nest is sorted by screen mid elevation
        stations_in_nest = nest_wells.sort_values(by='SCREEN_MID_ELE_FT', ascending=False).index.tolist()

        # Prepare labels with perforation midpoints
        label_dict = {}
        for station in stations_in_nest:
            mid_elev_ft = self.well_nest_station_df.loc[station, 'SCREEN_MID_ELE_FT']
            mid_elev_m = mid_elev_ft * 0.3048  # Convert ft to m
            label_dict[station] = f'{mid_elev_m:.0f} m AMSL'

        # Save label_dict as an attribute for later use
        self.label_dict = label_dict

        vg_df = self.VG_df

        # Get VG columns for the well nest
        VG_cols = [col for col in vg_df.columns if col.startswith(well_nest_name+"_")]
        VG_labels = []
        for col in VG_cols:
            label = col.split(f'{well_nest_name}_')[1]
            split_label = label.split('_to_')
            first_label = self.label_dict.get(split_label[0], split_label[0]).replace(' m AMSL', '')
            second_label = self.label_dict.get(split_label[1], split_label[1])
            new_label = f'{first_label} to {second_label}'
            VG_labels.append(new_label)

        if axes is None:
            # Create figure with two subplots
            fig, axes = plt.subplots(2, 1, figsize=(12, 7), sharex=True)
            # fig.suptitle(well_nest_name.replace('_', ' ')+' Nest', fontsize=16)
            show_save_bool = True
        else:
            show_save_bool = False  # don't show or save the plot if axes were passed in

        # Plot head
        head_m = self.head_m_AMSL_df[stations_in_nest]
        head_m = head_m.rename(columns=self.label_dict)
        plot_well_nest_lines(head_m, axes[0])
        axes[0].set_title('Observed Head')
        axes[0].set_ylabel('Head (m AMSL)')
        if fancy_legend_bool:
            axes[0].legend(title='Screen Midpoint', fontsize=10, title_fontsize=12)
        else:
            axes[0].legend(title='Screen Midpoint', fontsize=10)
        axes[0].grid(True)

        # # Add mean and variance annotations for shallow and deep
        # if len(head_m.columns) >= 2:
        #     shallow_col = head_m.columns[0]
        #     deep_col = head_m.columns[-1]
        #     mean_shallow = head_m[shallow_col].mean()
        #     var_shallow = head_m[shallow_col].var()
        #     var_deep = head_m[deep_col].var()
        #     axes[0].axhline(mean_shallow, color='blue', linestyle='--', linewidth=2, label=f'Mean {shallow_col}: {mean_shallow:.2f}')
        #     axes[0].annotate(f'Var = {var_shallow:.2f}', xy=(0.01, 0.95), xycoords='axes fraction', color='blue')
        #     axes[0].annotate(f'Var = {var_deep:.2f}', xy=(0.01, 0.88), xycoords='axes fraction', color='red')

        # Plot VG
        vg_plot_df = vg_df[VG_cols]
        vg_plot_df.columns = VG_labels
        plot_well_nest_lines(vg_plot_df, axes[1])
        axes[1].set_title('Observed Vertical Gradient')
        axes[1].set_ylabel('VG')
        axes[1].legend(title='VG Depth Range (Screen Midpoints)', fontsize=10)
        axes[1].grid(True)
        
        # line at zero
        axes[1].axhline(0, color='black', linestyle='-', zorder=0)

        if show_percentile_hlines_bool:
            # Add VG summary lines
            vg_90 = vg_plot_df.quantile(0.9, axis=0).mean()
            vg_10 = vg_plot_df.quantile(0.1, axis=0).mean()
            axes[1].axhline(vg_90, color='0.5', linestyle='--')
            axes[1].axhline(vg_10, color='0.5', linestyle='--')

            # annotate the 90th and 10th percentiles right on the horizontal lines for each value
            axes[1].annotate(f'90th Percentile\nLayer-Pair VG: {vg_90:.3f}', xy=(.999, 0.49), xycoords='axes fraction', color='0.2', ha='right')
            axes[1].annotate(f'10th Percentile\nLayer-Pair VG: {vg_10:.3f}', xy=(.999, 0.13), xycoords='axes fraction', color='0.2', ha='right')

        min_year = vg_plot_df.dropna(axis=0, how='all').index.min().year - 1
        max_year = vg_plot_df.dropna(axis=0, how='all').index.max().year
        # set the x-axis limits to the min and max years
        axes[0].set_xlim(pd.Timestamp(f'{min_year}-10-01'), pd.Timestamp(f'{max_year}-12-31'))
        axes[1].set_xlim(pd.Timestamp(f'{min_year}-10-01'), pd.Timestamp(f'{max_year}-12-31'))

        if show_save_bool:  # No axes were passed in, so we created them and should now show or save the plot
            # annotate the plot with (a) and (b) for the two subplots
            axes[0].text(0, 1.08, '(a)', transform=axes[0].transAxes, fontsize=12, va='top')
            axes[1].text(0, 1.08, '(b)', transform=axes[1].transAxes, fontsize=12, va='top')

        if show_save_bool:  # No axes were passed in, so we created them and should now show or save the plot
            axes[1].set_xlabel('Date')

            plt.tight_layout()  # Adjust layout

            if save_path is not None:
                save_fig_png_pdf(plt.gcf(), os.path.join(save_path, well_nest_name), extra_fmt=fig_fmt)

            plt.show()
            
    def plot_vg_timeseries(self, well_nest_name, save_path=None, axes=None):
        """
        Plot VG time series for a given well nest.
        """

        # Get stations in the well nest
        nest_wells = self.well_nest_station_df[
            self.well_nest_station_df['WELL_NEST_NAME'] == well_nest_name
        ]
        stations_in_nest = nest_wells.index.tolist()

        # Make sure station_in_nest is sorted by screen mid elevation
        stations_in_nest = nest_wells.sort_values(by='SCREEN_MID_ELE_FT', ascending=False).index.tolist()

        # Prepare labels with perforation midpoints
        label_dict = {}
        for station in stations_in_nest:
            mid_elev_ft = self.well_nest_station_df.loc[station, 'SCREEN_MID_ELE_FT']
            mid_elev_m = mid_elev_ft * 0.3048  # Convert ft to m
            label_dict[station] = f'{mid_elev_m:.0f} m AMSL'

        # Save label_dict as an attribute for later use
        self.label_dict = label_dict

        vg_df = self.VG_df

        # Get VG columns for the well nest
        VG_cols = [col for col in vg_df.columns if col.startswith(well_nest_name+'_')]
        VG_labels = []
        for col in VG_cols:
            label = col.split(f'{well_nest_name}_')[1]
            split_label = label.split('_to_')
            first_label = self.label_dict.get(split_label[0], split_label[0]).replace(' m AMSL', '')
            second_label = self.label_dict.get(split_label[1], split_label[1])
            new_label = f'{first_label} to {second_label}'
            VG_labels.append(new_label)

        if axes is None:
            # Create figure with two subplots
            fig, axes = plt.subplots(1, 1, figsize=(18, 5))
            fig.suptitle(f'Observed Vertical Gradient Timeseries at {well_nest_name}', fontsize=16)
            show_save_bool =  True
        else:
            show_save_bool = False # don't show or save the plot if axes were passed in

        # Plot VG
        vg_plot_df = vg_df[VG_cols]
        vg_plot_df.columns = VG_labels
        vg_plot_df.plot(ax=axes, legend=True, cmap='jet')
        axes.set_ylabel('VG')
        axes.legend(title='VG Depth Range (Screen Midpoints)', fontsize=10)
        axes.grid(True)

        # add a line at 0
        axes.axhline(0, color='black', linestyle='--', zorder=0)

        min_year = vg_plot_df.dropna(axis=0, how='all').index.min().year - 1
        max_year = vg_plot_df.dropna(axis=0, how='all').index.max().year
        # set the x-axis limits to the min and max years
        axes.set_xlim(pd.Timestamp(f'{min_year}-10-01'), pd.Timestamp(f'{max_year}-12-31'))

        if show_save_bool: # No axes were passed in, so we created them and should now show or save the plot
            plt.tight_layout() # Adjust layout

            if save_path is not None:
                save_fig_png_pdf(plt.gcf(), os.path.join(save_path, f'{well_nest_name}_obs_VG'))

            plt.show()

    def plot_head_timeseries(self, well_nest_name, save_path=None, ax=None):
        """
        Plot head and VG time series for a given well nest.
        """
        # Get stations in the well nest
        nest_wells = self.well_nest_station_df[
            self.well_nest_station_df['WELL_NEST_NAME'] == well_nest_name
        ]
        stations_in_nest = nest_wells.index.tolist()

        # Make sure station_in_nest is sorted by screen mid elevation
        stations_in_nest = nest_wells.sort_values(by='SCREEN_MID_ELE_FT', ascending=False).index.tolist()

        # Prepare labels with perforation midpoints
        label_dict = {}
        for station in stations_in_nest:
            mid_elev_ft = self.well_nest_station_df.loc[station, 'SCREEN_MID_ELE_FT']
            mid_elev_m = mid_elev_ft * 0.3048  # Convert ft to m
            label_dict[station] = f'{mid_elev_m:.0f} m AMSL'

        # Save label_dict as an attribute for later use
        self.label_dict = label_dict

        if ax is None:
            # Create figure with two subplots
            fig, ax = plt.subplots(1, 1, figsize=(18, 5))
            fig.suptitle(f'Observed Head at {well_nest_name}', fontsize=16)
            show_save_bool =  True
        else:
            show_save_bool = False # don't show or save the plot if axes were passed in

        # Plot head
        head_m = self.head_m_AMSL_df[stations_in_nest]
        head_m = head_m.rename(columns=self.label_dict)
        head_m.plot(ax=ax, legend=True, cmap='jet')
        ax.set_ylabel('Head (m AMSL)')
        ax.legend(title='Screen Midpoint', fontsize=10)
        ax.grid(True)

        min_year = head_m.dropna(axis=0, how='all').index.min().year - 1
        max_year = head_m.dropna(axis=0, how='all').index.max().year
        # set the x-axis limits to the min and max years
        ax.set_xlim(pd.Timestamp(f'{min_year}-10-01'), pd.Timestamp(f'{max_year}-12-31'))

        if show_save_bool: # No axes were passed in, so we created them and should now show or save the plot
            plt.tight_layout() # Adjust layout

            if save_path is not None:
                save_fig_png_pdf(plt.gcf(), os.path.join(save_path, f'{well_nest_name}_obs_head'))

            plt.show()

    def plot_all_well_nests(self, save_path=None):
        """
        Plot head and VG time series for all well nests.
        - vg_type: 'all' for all layer pairs, 'top_bot' for top-bottom VG only.
        """
        # Create a directory for saving plots
        if save_path:
            Path(save_path).mkdir(parents=True, exist_ok=True)

        # Loop over each well nest
        for well_nest in self.well_nest_station_df['WELL_NEST_NAME'].unique():
            try:
                save_name = os.path.join(save_path) if save_path else None
                self.plot_head_and_vg_timeseries(well_nest, save_name)
            except Exception as e:
                print(f'Error plotting {well_nest}: {e}')

    def plot_all_well_nests_head(self, save_path=None):
        """
        Plot head and VG time series for all well nests.
        - vg_type: 'all' for all layer pairs, 'top_bot' for top-bottom VG only.
        """
        # Create a directory for saving plots
        if save_path:
            Path(save_path).mkdir(parents=True, exist_ok=True)

        # Loop over each well nest
        for well_nest in self.well_nest_station_df['WELL_NEST_NAME'].unique():
            try:
                save_name = os.path.join(save_path) if save_path else None
                self.plot_head_timeseries(well_nest, save_name)
            except Exception as e:
                print(f'Error plotting {well_nest}: {e}')

    def plot_all_well_nests_VGs(self, save_path=None):
        """
        Plot head and VG time series for all well nests.
        - vg_type: 'all' for all layer pairs, 'top_bot' for top-bottom VG only.
        """
        # Create a directory for saving plots
        if save_path:
            Path(save_path).mkdir(parents=True, exist_ok=True)

        # Loop over each well nest
        for well_nest in self.well_nest_station_df['WELL_NEST_NAME'].unique():
            try:
                save_name = os.path.join(save_path) if save_path else None
                self.plot_vg_timeseries(well_nest, save_name)
            except Exception as e:
                print(f'Error plotting {well_nest}: {e}')

    def plot_well_nest_locations(self, well_nest_name, save_path=None):
        well_nest = self.gdf[self.gdf['WELL_NEST_NAME'] == well_nest_name]

        # Get the centroid of the well nest location (assuming it's a point geometry, or a polygon that can be centroided)
        centroid = well_nest.geometry.centroid.iloc[0]
        x_center, y_center = centroid.x, centroid.y

        # Define the half-size of the area around the well nest
        # 10 km = 10,000 meters, half of that is 5,000 meters in each direction
        half_size = 10000  # meters

        x_min = x_center - half_size
        x_max = x_center + half_size
        y_min = y_center - half_size
        y_max = y_center + half_size

        fig, ax = plt.subplots(figsize=(10, 10))
        well_nest.plot(ax=ax, color='red', markersize=50)

        # Set the map extent
        ax.set_xlim(x_min, x_max)
        ax.set_ylim(y_min, y_max)

        # Add a hydro reference overlay (streams labeled)
        ctx.add_basemap(ax, crs=well_nest.crs, source=ctx.providers.USGS.USImageryTopo)

        plt.title(f'{well_nest_name} Location')
        if save_path:
            save_fig_png_pdf(plt.gcf(), os.path.join(save_path, f'{well_nest_name}_location'))
        plt.show()

class ClassyCVHM2:
    def __init__(self):
        # Initialize class attributes
        self.CVHM2_model_name = None
        self.CVHM2_model_dir = None
        self.CVHM2_output_dir = None
        self.heads_data = None
        self.vertK_array = None
        self.colK_array = None
        self.rowK_array = None
        self.Ss_array = None
        self.latK_arithMean_array = None
        self.lat_vert_K_ratio_array = None
        self.layer_top_m = None
        self.cell_gdf = None
        self.name = 'CVHM2'

    def set_paths(self, CVHM2_model_name=os.path.join('CVHM', 'CVHM2')):
        """
        Set paths for CVHM2 model directories.
        """
        # Use os.path.join for OS-independent paths
        self.CVHM2_model_name = CVHM2_model_name
        self.CVHM2_model_dir = os.path.join(CVHM2_model_name, 'model')
        self.CVHM2_output_dir = os.path.join(CVHM2_model_name, 'output')
        self.GIS_filepath = os.path.join('CVHM', 'CVHM2_Setup_Files', 'CVHM2_DIS', 'CVHM2_DIS.shp')
        self.CVHM_GIS_Subregion_filepath = os.path.join('CVHM', 'CVHM2_Setup_Files', 'CVHM2_21subregion', 'CVHM2_21subregion.shp')
        self.dis_top_lay_filepath = os.path.join(CVHM2_model_name, 'model', 'model_arrays')

    def read_headsout(self, file_path, nlay, nrow, ncol, nper):
        """
        Reads head output from the specified file and returns it as a NumPy array.

        Parameters:
            file_path (str): Path to the heads output file.
            nlay (int): Number of layers.
            nrow (int): Number of rows.
            ncol (int): Number of columns.
            nper (int): Number of stress periods.

        Returns:
            numpy.ndarray: 4D array of head data with dimensions (nper, nlay, nrow, ncol).
        """
        pkl_file = file_path.replace('.txt', '.pkl')

        # Check if the pickled file exists
        if os.path.exists(pkl_file):
            # print(f"Loading data from {pkl_file}")
            with open(pkl_file, 'rb') as f:
                heads_data = pickle.load(f)
        else:
            heads_data = np.zeros((nper, nlay, nrow, ncol), dtype=float)
            with open(file_path, 'r') as file:
                for line in file:
                    # Check if the line is a header
                    if 'HEAD' in line.split():
                        header = line.split()
                        time_step = int(header[1])
                        layer = int(header[7])
                        row_counter = 0
                        ele_counter = 0
                    else:
                        values = np.array(line.split(), dtype=float)
                        line_len = len(values)
                        heads_data[time_step-1, layer-1, row_counter, ele_counter:ele_counter+line_len] = values
                        ele_counter += line_len
                        if ele_counter >= ncol:
                            ele_counter = 0
                            row_counter += 1

            # Replace missing values
            heads_data[heads_data == -9999] = np.nan

            # Save the numpy array to a pickle file for future use
            with open(pkl_file, 'wb') as f:
                pickle.dump(heads_data, f)
                print(f"Data saved to {pkl_file}")

        return heads_data # in m AMSL
   
    def import_data(self, projection='EPSG:3310'):
        """
        Import the heads, aquifer parameter, stratigraphy, and GIS data from the model output.
        """
        NLAY, NROW, NCOL, NPER = 13, 441, 98, 702  # From DIS.txt file
        DELR = DELC = 1.609330E+03  # Grid size from DIS file in meters

        zone_file_path =  os.path.join('CVHM', 'CVHM2', 'Zone Budget', 'CVHM2_Sac_Valley_Zone.dat') # shows what cells are in Sac Valley
        zone_file = pd.read_csv(zone_file_path, skiprows=3, header=None, delim_whitespace=True, nrows=441).values

        self.NLAY, self.NROW, self.NCOL, self.NPER = NLAY, NROW, NCOL, NPER
        self.DELR, self.DELC = DELR, DELC

        # Path to the heads output file
        self.set_paths()

        head_file = os.path.join(self.CVHM2_output_dir, 'output_modflow', 'headsout.txt')

        # Read the data
        heads_data_m = self.read_headsout(head_file, NLAY, NROW, NCOL, NPER)  # m, Time, Layer, Row, Column
        # save as class attribute
        self.heads_data_m = heads_data_m

        # Load in the K, Ss, and Sy data
        # Create empty 3D arrays to store the K values and storage parameters
        vertK_array = np.zeros((NLAY, NROW, NCOL))
        colK_array = np.zeros((NLAY, NROW, NCOL))
        rowK_array = np.zeros((NLAY, NROW, NCOL))
        Ss_array = np.zeros((NLAY, NROW, NCOL))
        Sy_array = np.zeros((NLAY, NROW, NCOL))
        Pc_array = np.zeros((NLAY, NROW, NCOL))

        # Load K, Ss, and Sy data
        for layer in range(NLAY):
            vertK_file = os.path.join(self.CVHM2_output_dir, 'output_model_arrays', f'PARAM_VKA_G1_L{layer+1}.txt')
            colK_file = os.path.join(self.CVHM2_output_dir, 'output_model_arrays', f'PARAM_HKC_G1_L{layer+1}.txt')
            rowK_file = os.path.join(self.CVHM2_output_dir, 'output_model_arrays', f'PARAM_HKR_G1_L{layer+1}.txt')
            Ss_file = os.path.join(self.CVHM2_output_dir, 'output_model_arrays', f'PARAM_Ss_G1_L{layer+1}.txt')
            Sy_file = os.path.join('d:\\ympasner\\GSR_HelenDahlke\\CVHM\\CVHM2\\model', 'Array_Calc', f'sy_lyr0{layer+1}.txt')

            if layer+1 > 9: # if layer is 10 or greater, no leading zero needed
                layer_zero_pre = str(layer+1)
            else: # if layer is 1-9, add a leading zero
                layer_zero_pre = '0' + str(layer+1)
            Pc_file = os.path.join('d:\\ympasner\\GSR_HelenDahlke\\CVHM\\CVHM2\\model', 'model_arrays', f'pc_lyr{layer_zero_pre}.txt')

            # Read data assuming they are in m for any length unit
            vertK_data = pd.read_csv(vertK_file, sep='\\s+', header=None, skiprows=1).values
            colK_data = pd.read_csv(colK_file, sep='\\s+', header=None, skiprows=1).values
            rowK_data = pd.read_csv(rowK_file, sep='\\s+', header=None, skiprows=1).values
            Ss_data = pd.read_csv(Ss_file, sep='\\s+', header=None, skiprows=1).values # 1/m
            Pc_data = pd.read_csv(Pc_file, sep='\\s+', header=None, skiprows=0).values # percent coarse
            if layer < 5: # for layers 1-5, get the specific yield from the file
                Sy_data = pd.read_csv(Sy_file, sep='\\s+', header=None, skiprows=0).values
                Sy_array[layer] = Sy_data/100  # Specific yield, dimensionless (converted from percent)

            vertK_array[layer] = vertK_data
            colK_array[layer] = colK_data
            rowK_array[layer] = rowK_data
            Ss_array[layer] = Ss_data
            Pc_array[layer] = Pc_data

        # Mask Ss, Sy, and Pc arrays where vertK is NaN
        vertK_mask = np.isnan(vertK_array)
        Ss_array[vertK_mask] = np.nan
        Sy_array[vertK_mask] = np.nan
        Pc_array[vertK_mask] = np.nan

        latK_arithMean_array = (colK_array + rowK_array) / 2
        lat_vert_K_ratio_array = latK_arithMean_array / vertK_array

        # Save the arrays as attributes
        self.vertK_array = vertK_array  # Vertical K, m/day
        self.colK_array = colK_array    # Column K, m/day
        self.rowK_array = rowK_array    # Row K, m/day
        self.Ss_array = Ss_array        # Specific storage, 1/m
        self.Sy_array = Sy_array        # Specific yield, dimensionless
        self.Pc_array = Pc_array        # Percent coarse, dimensionless
        self.latK_arithMean_array = latK_arithMean_array  # Arithmetic mean of column and row K, m/day
        self.lat_vert_K_ratio_array = lat_vert_K_ratio_array  # Ratio of lateral to vertical K

        # Load in the stratigraphy data
        # Create a 3D array of the elevation of the top of the layers
        layer_top_m = np.zeros((NLAY, NROW, NCOL), dtype=float)
        for layer_number in range(NLAY):
            dis_top_lay = np.loadtxt(os.path.join(self.dis_top_lay_filepath, f'lay{layer_number+1}t_m.txt'))  # Load the data
            layer_top_m[layer_number, :, :] = dis_top_lay  # Assign the data to the array

        # Get the bottom elevation of the bottom layer
        bot_lay_bot_m = np.loadtxt(os.path.join(self.dis_top_lay_filepath, 'lay13b_m.txt'))  # Shape (NROW, NCOL)

        # Expand dimensions to match layer_top_m
        bot_lay_bot_m = bot_lay_bot_m[np.newaxis, :, :]  # Shape becomes (1, NROW, NCOL)

        # Stack layer_top_m and bot_lay_bot_m along axis=0
        layer_bottoms_m = np.concatenate((layer_top_m, bot_lay_bot_m), axis=0)  # Shape (NLAY+1, NROW, NCOL)

        # Compute thicknesses for each layer
        layer_thickness_m = np.diff(layer_bottoms_m, axis=0)*-1  # Shape (NLAY, NROW, NCOL)

        # Save the arrays as attributes
        self.layer_top_m = layer_top_m          # Elevation of the top of each layer in meters
        self.layer_bottoms_m = layer_bottoms_m[1:]  # Elevation of the bottom of each layer
        self.layer_thickness_m = layer_thickness_m  # Thickness of each layer in meters

        # Create 2D arrays of the x and y coordinates of the cell centers
        x = np.linspace(0 + self.DELR / 2, self.NCOL * self.DELR - self.DELR / 2, self.NCOL)
        y = np.linspace(0 + self.DELC / 2, self.NROW * self.DELC - self.DELC / 2, self.NROW)

        self.x_coords = x  # x coordinates of cell centers
        self.y_coords = y  # y coordinates of cell centers

        # Import GIS data
        cell_gdf = gpd.read_file(self.GIS_filepath)
        self.cell_gdf = cell_gdf.to_crs(projection)
    
    def compute_sim_VG_at_nodes_water_table_to_bottom(self):
        """
        For each time step and grid cell (row, col), compute:

        1. WT_head_m: The head at the water table (shallowest valid head).
        2. WT_to_L13_aquifer_thickness_m: The vertical distance from the top of the layer that
            contains the water table to the top of the bottom layer (layer 13).
        3. bottom_layer_head_m: The head at the bottom layer (layer 13).
        4. VG_WT_to_L13_m_m: The vertical gradient from the water table to layer 13,
            calculated as (WT head - bottom-layer head) / WT_to_L13_top_m.

        NOTES:
        - Cells where all layers are NaN get NaN values for all outputs.
        - If the computed vertical distance is <= 0, the gradient is set to NaN.

        REQUIREMENTS on CVHM2:
        - CVHM2.heads_data_m: shape (ntimes, nlay, nrow, ncol),
            with possible NaNs where heads are invalid.
        - CVHM2.layer_top_m: shape (nlay, nrow, ncol),
            giving the top elevation (AMSL) of each layer.
        - The bottom layer is assumed to be the last index (layer 13 in 1-based, i.e. index 12 in 0-based).

        OUTPUT (added as attributes to CVHM2):
        - CVHM2.WT_head_m:        shape (ntimes, nrow, ncol)
        - CVHM2.WT_to_L13_aquifer_thickness_m:  shape (ntimes, nrow, ncol)
        - CVHM2.bottom_layer_head_m:  shape (ntimes, nrow, ncol)
        - CVHM2.VG_WT_to_L13_m_m: shape (ntimes, nrow, ncol)
        """

        heads_data = self.heads_data_m   # (ntimes, nlay, nrow, ncol)
        layer_tops = self.layer_top_m    # (nlay, nrow, ncol)
        ntimes, nlay, nrow, ncol = heads_data.shape

        # 1) Create output arrays (time, row, col)
        self.WT_head_m          = np.full((ntimes, nrow, ncol), np.nan, dtype=float)
        self.WT_to_L13_aquifer_thickness_m    = np.full((ntimes, nrow, ncol), np.nan, dtype=float)
        self.bottom_layer_head_m = np.full((ntimes, nrow, ncol), np.nan, dtype=float)
        self.VG_WT_to_L13_m_m   = np.full((ntimes, nrow, ncol), np.nan, dtype=float)

        # 2) Get row/col indices for fancy indexing
        rows, cols = np.indices((nrow, ncol))

        # 3) The top elevation of the bottom layer (layer 13 in 1-based)
        bottom_layer_top = layer_tops[-1]  # shape (nrow, ncol)

        # 4) The head in the bottom layer at each time step
        #    heads_data[:, -1, r, c] => shape (ntimes, nrow, ncol)
        bottom_layer_head = heads_data[:, -1, rows, cols]

        # 5) Loop over time (vectorized in row & col)
        for t in range(ntimes):
            heads_t = heads_data[t]         # shape (nlay, nrow, ncol)
            valid_t = ~np.isnan(heads_t)    # True where heads_t is not NaN

            # Shallowest valid layer index for each (row, col)
            # If all layers are NaN, argmax => 0, but we'll detect that below
            top_layer_indices = np.argmax(valid_t, axis=0)  # (nrow, ncol)

            # Cells where all layers are invalid
            all_invalid_mask = ~np.any(valid_t, axis=0)     # (nrow, ncol)

            # Water-table layer top elevation
            WT_layer_top_elev = layer_tops[top_layer_indices, rows, cols]  # (nrow, ncol)

            # Distance from water-table layer's top down to bottom-layer top
            dist_WT_to_L13 = WT_layer_top_elev - bottom_layer_top

            # Water-table head
            WT_head_t = heads_t[top_layer_indices, rows, cols]  # (nrow, ncol)

            # Mask out cells that are entirely NaN
            dist_WT_to_L13[all_invalid_mask] = np.nan
            WT_head_t[all_invalid_mask]      = np.nan

            # Calculate the vertical gradient:
            #   (WT head - bottom-layer head) / vertical distance
            head_diff = WT_head_t - bottom_layer_head[t]  # (nrow, ncol)

            # Avoid division by zero or negative distances:
            with np.errstate(divide='ignore', invalid='ignore'):
                VG = head_diff / dist_WT_to_L13
            # Where distance <= 0 or invalid, set gradient to NaN
            bad_mask = (dist_WT_to_L13 <= 0) | np.isnan(dist_WT_to_L13)
            VG[bad_mask] = np.nan

            # Store
            self.WT_head_m[t]          = WT_head_t
            self.WT_to_L13_aquifer_thickness_m[t]    = dist_WT_to_L13
            self.VG_WT_to_L13_m_m[t]   = VG

        # Done! Now you have:
        #   CVHM2.WT_head_m        -> shallowest valid head
        #   CVHM2.WT_to_L13_aquifer_thickness_m  -> distance from WT top to bottom layer's top
        #   CVHM2.bottom_layer_head_m -> head at bottom layer
        #   CVHM2.VG_WT_to_L13_m_m -> vertical gradient (head diff / distance)

    def create_gdf(self):
        """
        Create a GeoDataFrame with parameters for each layer without averaging,
        ensuring units are in meters where appropriate. Also computes and adds
        vertically averaged Kh and Kv, weighted by layer thickness, masking layers
        where K values are NaN.
        """
        NROW = self.NROW
        NCOL = self.NCOL
        NLAY = self.NLAY

        # Ensure that 'ROW' and 'COLUMN_' columns are available in cell_gdf
        if 'ROW' not in self.cell_gdf.columns or 'COLUMN_' not in self.cell_gdf.columns:
            # Generate 'ROW' and 'COLUMN_' columns
            self.cell_gdf['ROW'] = np.repeat(np.arange(NROW), NCOL)
            self.cell_gdf['COLUMN_'] = np.tile(np.arange(NCOL), NROW)

        # Sort cell_gdf by 'ROW' and 'COLUMN_'
        CVHM_GIS_sorted = self.cell_gdf.sort_values(by=['ROW', 'COLUMN_']).reset_index(drop=True)

        # Create base GeoDataFrame
        base_gdf = CVHM_GIS_sorted.copy().reset_index(drop=True)

        # --- Include Stratigraphy Data ---
        # For each layer, add the top elevation and thickness to the GeoDataFrame
        for layer in range(self.NLAY):
            layer_top = self.layer_top_m[layer, :, :].flatten()
            base_gdf[f'Layer_{layer+1}_Top_m'] = layer_top

            thickness_layer = self.layer_thickness_m[layer, :, :].flatten()
            base_gdf[f'Layer_{layer+1}_Thickness_m'] = thickness_layer

        # --- Include K, percent coarse, and Storage Data ---
        # Vertical Hydraulic Conductivity (Kv) in m/day
            kv_layer = self.vertK_array[layer, :, :].flatten()
            base_gdf[f'Kv_Layer_{layer+1}_m_d'] = kv_layer

        # Lateral Hydraulic Conductivity (Kh) in m/day
            kh_layer = self.latK_arithMean_array[layer, :, :].flatten()
            base_gdf[f'Kh_Layer_{layer+1}_m_d'] = kh_layer

        # Specific Storage (Ss) in 1/m
            ss_layer = self.Ss_array[layer, :, :].flatten()
            base_gdf[f'Ss_Layer_{layer+1}_1_per_m'] = ss_layer

        # Percent Coarse (Pc) in percent
            pc_layer = self.Pc_array[layer, :, :].flatten()
            base_gdf[f'Pc_Layer_{layer+1}_percent'] = pc_layer

        # Specific Yield (Sy)
            sy_layer = self.Sy_array[layer, :, :].flatten()
            base_gdf[f'Sy_Layer_{layer+1}_dimensionless'] = sy_layer

        # Kh over Kv ratio (dimensionless)
            kh_layer = self.latK_arithMean_array[layer, :, :].flatten()
            kv_layer = self.vertK_array[layer, :, :].flatten()
            kh_over_kv = kh_layer / kv_layer
            base_gdf[f'Kh_over_Kv_Layer_{layer+1}'] = kh_over_kv

        # --- Compute Vertically Averaged Kh and Kv ---
        # Exclude ghost layers (layers 6, 7, 8 in 1-based indexing, which are 5, 6, 7 in 0-based)
        layers_to_include = [i for i in range(self.NLAY) if i not in [5, 6, 7]]

        # Extract the data for the layers to include
        Kh_layers = self.latK_arithMean_array[layers_to_include, :, :]  # Shape: (num_layers, NROW, NCOL)
        Kv_layers = self.vertK_array[layers_to_include, :, :]
        thickness_layers = self.layer_thickness_m[layers_to_include, :, :]

        # Mask the thickness arrays where Kh or Kv are NaN
        Kh_nan_mask = np.isnan(Kh_layers)
        Kv_nan_mask = np.isnan(Kv_layers)

        # Apply the mask to the thickness layers
        thickness_layers_Kh = np.where(Kh_nan_mask, np.nan, thickness_layers)
        thickness_layers_Kv = np.where(Kv_nan_mask, np.nan, thickness_layers)

        # Compute the total thickness per cell (sum over layers), considering only valid layers
        total_thickness_Kh = np.nansum(thickness_layers_Kh, axis=0)  # Shape: (NROW, NCOL)
        total_thickness_Kv = np.nansum(thickness_layers_Kv, axis=0)

        # Avoid division by zero
        total_thickness_Kh[total_thickness_Kh == 0] = np.nan
        total_thickness_Kv[total_thickness_Kv == 0] = np.nan

        # Compute weighted average Kh -- arithmetic
        Kh_weighted_sum = np.nansum(Kh_layers * thickness_layers_Kh, axis=0)  # Shape: (NROW, NCOL)
        Kh_vert_avg = Kh_weighted_sum / total_thickness_Kh  # Shape: (NROW, NCOL)

        # Compute weighted average Kv -- harmonic
        Kv_weighted_sum = np.nansum(thickness_layers_Kv / Kv_layers, axis=0)
        Kv_vert_avg = total_thickness_Kv / Kv_weighted_sum

        # Flatten the arrays to align with the GeoDataFrame
        Kh_vert_avg_flat = Kh_vert_avg.flatten()
        Kv_vert_avg_flat = Kv_vert_avg.flatten()

        # Add the vertically averaged Kh and Kv to the GeoDataFrame
        base_gdf['Kh_Vertical_Avg_m_d'] = Kh_vert_avg_flat
        base_gdf['Kv_Vertical_Avg_m_d'] = Kv_vert_avg_flat
        # vertical anisotropy
        base_gdf['Kv_Kh_Vertical_Anisotropy_Avg'] = Kh_vert_avg_flat / Kv_vert_avg_flat

        # Store the averaged values as class attributes (optional)
        self.Kh_vertical_avg = Kh_vert_avg
        self.Kv_vertical_avg = Kv_vert_avg

        # Save the GeoDataFrame as a class attribute
        self.parameter_gdf = base_gdf

    def sim_VG_at_nodes_gdf(self):
        # Get the VG from water table to L13 (bottom layer)
        self.compute_sim_VG_at_nodes_water_table_to_bottom()

        # Make sure there is a cell gdf
        if self.cell_gdf is None:
            print("cell_gdf not found.")
            return
        
        # Create an empty gdf with the same geometry as cell_gdf
        VG_gdf = gpd.GeoDataFrame(geometry=self.cell_gdf.sort_values(by=['ROW', 'COLUMN_']).reset_index(drop=True)['geometry'])
        WT_head_elev_m_gdf = gpd.GeoDataFrame(geometry=self.cell_gdf.sort_values(by=['ROW', 'COLUMN_']).reset_index(drop=True)['geometry'])

        # # Flatten the aquifer thickness array to align with the GeoDataFrame
        # WT_to_L13_top_aquifer_thickness_m_flat = self.WT_to_L13_aquifer_thickness_m

        # Get the water table and VG arrays with shape (ntimes, nrow, ncol)
        VG_WT_to_L13_m_m = self.VG_WT_to_L13_m_m
        WT_head_m = self.WT_head_m

        # Flatten the arrays to align with the GeoDataFrame for each timestep
        for t in range(self.NPER):
            # Get the water table head at this timestep
            WT_head_t = WT_head_m[t].flatten()

            # Get the VG at this timestep
            VG_t = VG_WT_to_L13_m_m[t].flatten()

            # Convert from nper to month and year
            date = pd.Timestamp('1961-04') + pd.DateOffset(months=t)

            # format date to be just month and year
            date = date.strftime('%Y_%m')

            # Add the water table head and VG to the GeoDataFrame
            WT_head_elev_m_gdf[date] = WT_head_t
            VG_gdf[date] = VG_t

        # Save the GeoDataFrames as class attributes
        self.WT_head_elev_m_gdf = WT_head_elev_m_gdf
        self.VG_nodes_gdf = VG_gdf

    def get_gdf(self):
        """
        Return the GeoDataFrame containing parameters for each layer without averaging.

        Returns:
            GeoDataFrame: GeoDataFrame with parameters for each layer.
        """
        return self.parameter_gdf
    
    def sim_head_at_nests(self, nests):
        """
        Extract simulated head time series at each well nest location, matching model layers
        to well screens based on the layer with midpoint closest to the perforation midpoint.

        Parameters:
            nests (ClassyNests): An instance of ClassyNests class containing the well nests.

        Returns:
            DataFrame: A DataFrame head_m_AMSL_df with columns as perforation IDs and index as time.
        """
        # Ensure that the model cell GeoDataFrame has 'ROW' and 'COLUMN_' columns
        if 'ROW' not in self.cell_gdf.columns or 'COLUMN_' not in self.cell_gdf.columns:
            print("ROW and COLUMN_ columns not found in cell_gdf.")
            return

        # Ensure the CRS are the same
        wells_gdf = nests.gdf.to_crs(self.cell_gdf.crs)

        # Ghost nodes
        ghost_lays = [6, 7, 8] # 1-based indexing, ignore these layers
        ghost_lays_zero_based = [i - 1 for i in ghost_lays] # 0-based indexing

        # Perform spatial join to get the cell containing each well
        wells_with_cells = gpd.sjoin(
            wells_gdf,
            self.cell_gdf[['geometry', 'ROW', 'COLUMN_']], # row and col are 1-based
            how='left',
            predicate='intersects'
        )

        # Get the screen mid elevations in meters
        wells_with_cells['SCREEN_MID_ELE_M'] = wells_with_cells['SCREEN_MID_ELE_FT'] * 0.3048

        # Create the date index for the model stress periods
        start_date = '1961-04-01' # Start date of the model
        dates = pd.date_range(start=start_date, periods=self.NPER, freq='MS')  # 'MS' for Month Start

        # Create a DataFrame to store the simulated heads
        head_m_AMSL_dict = {}

        # Initialize DataFrame to store layer information
        layer_info_df = pd.DataFrame()

        # Loop over each well
        for well_id, well in wells_with_cells.iterrows():
            if not pd.isnull(well['ROW']): # if the well is in the domain and intersects with a cell
                try:
                    # Get the row and column indices
                    row = int(well['ROW']) - 1  # Convert to 0-based indexing
                    col = int(well['COLUMN_']) - 1 # Convert to 0-based indexing

                    # Get screen mid elevation in meters
                    screen_mid_elev_m = well['SCREEN_MID_ELE_M']

                    # Get layer top and bottom elevations at this cell
                    layer_tops = self.layer_top_m[:, row, col]  # Shape: (NLAY,)
                    layer_bottoms = self.layer_bottoms_m[:, row, col]  # Shape: (NLAY,)

                    # Compute layer midpoints
                    layer_midpoints = (layer_tops + layer_bottoms) / 2  # Shape: (NLAY,)

                    # Compute absolute differences between CVHM2 layer midpoints and screen mid elevation
                    differences = np.abs(layer_midpoints - screen_mid_elev_m)

                    # Replace differences with np.inf where layer is a ghost layer to ensure these layers are not selected
                    differences[ghost_lays_zero_based] = np.inf

                    # Find the layer index with the smallest difference
                    closest_layer_idx = np.argmin(differences) # 0-based layer index

                    # Extract the entire vertical column for the well at once
                    well_column = self.heads_data_m[:, :, row, col]  # shape: (NPER, NLAY)
                    head_timeseries = well_column[:, closest_layer_idx]

                    # if the well_column is all NaNs, find the first layer with non-NaN data
                    if np.all(np.isnan(head_timeseries)):
                        print(f'\nIssue: Well {well_id} at {well.WELL_NEST_NAME} is unsaturated in layer {closest_layer_idx+1}.')
                        # Identify the first layer (from shallow to deeper) with non-NaN data
                        for test_layer_idx in range(closest_layer_idx, closest_layer_idx+4):
                            if test_layer_idx < well_column.shape[1]:
                                potential_head_timeseries = well_column[:, test_layer_idx]
                                if not np.all(np.isnan(potential_head_timeseries)):
                                    # Found a suitable layer
                                    head_timeseries = potential_head_timeseries
                                    if test_layer_idx != closest_layer_idx:
                                        print(f'            Fixed: Now using layer {test_layer_idx+1}.\n')
                                    closest_layer_idx = test_layer_idx
                                    break
                        else:
                            # If we didn't break, no suitable layer was found in that range
                            print(f'No suitable saturated layer found for well {well_id} at {well.WELL_NEST_NAME} within 4 layers down.')

                    # else:
                    #     print(f'All good at {well_id} nest {well.WELL_NEST_NAME}. Associated with layer {closest_layer_idx+1}.')

                    # Get the layer midpoint elevation
                    layer_midpoint_elev_m = layer_midpoints[closest_layer_idx]
                    layer_top_elev_m = layer_tops[closest_layer_idx]
                    layer_bot_elev_m = layer_bottoms[closest_layer_idx]

                    # Create a Series with index as dates
                    head_series = pd.Series(head_timeseries, index=dates, name=well_id)

                    # Add the Series to the dictionary
                    head_m_AMSL_dict[well_id] = head_series

                    # Store layer information
                    layer_info_df.loc[well_id, 'LAY_NUM'] = closest_layer_idx # 0-based index
                    layer_info_df.loc[well_id, 'LAY_TOP_ELEV_M'] = layer_top_elev_m
                    layer_info_df.loc[well_id, 'LAY_BOT_ELEV_M'] = layer_bot_elev_m
                    layer_info_df.loc[well_id, 'LAY_MID_ELEV_M'] = layer_midpoint_elev_m
                    layer_info_df.loc[well_id, 'SCREEN_MID_ELEV_M'] = screen_mid_elev_m
                    layer_info_df.loc[well_id, 'ROW'] = row # 0-based index
                    layer_info_df.loc[well_id, 'COLUMN'] = col # 0-based index
                    layer_info_df.loc[well_id, 'station_name'] = well['WELL_NEST_NAME']

                except Exception as e:
                    print(f'Error with well {well_id}: {e}')

        # Assign the DataFrames to class attributes
        self.head_m_AMSL_df = pd.DataFrame(head_m_AMSL_dict)
        self.layer_info_df = layer_info_df

        # Save the list of unique well nest names
        self.well_nest_names = layer_info_df['station_name'].unique()
        return

    def compute_simulated_VGs(self):
        """
        Compute simulated vertical gradients (VGs) between wells in each well nest,
        using self.head_m_AMSL_df and self.layer_info_df.

        Returns:
            DataFrame: A DataFrame VG_df with columns as VG identifiers and index as time.
        """
        # Ensure that head_m_AMSL_df and layer_info_df have been computed
        if not hasattr(self, 'head_m_AMSL_df') or not hasattr(self, 'layer_info_df'):
            print("Please run 'sim_head_at_nests(nests)' method first.")
            return

        # Initialize dictionary to store VG time series
        vg_records = {}

        # Get unique well nests (station_names) from layer_info_df
        well_nests = self.layer_info_df['station_name'].unique()

        # Loop over each well nest
        for well_nest in well_nests:
            try:
                # Get CVHM2 info at the corresponding depth & location of perfs in this nest
                CVHM2_at_well_nest_info = self.layer_info_df[self.layer_info_df['station_name'] == well_nest]

                # Sort wells by screen midpoint elevation (shallower to deeper)
                CVHM2_at_well_nest_info = CVHM2_at_well_nest_info.sort_values(by='SCREEN_MID_ELEV_M', ascending=False)
                well_ids = CVHM2_at_well_nest_info.index.tolist()

                # Get the simulated heads for these wells
                sim_heads_df = self.head_m_AMSL_df[well_ids]

                # Get the layer top elevations in meters
                lay_top_elevs = CVHM2_at_well_nest_info['LAY_TOP_ELEV_M']

                # Compute head differences between adjacent pairs (shallow minus deep)
                head_diffs = sim_heads_df.diff(periods=-1, axis=1).iloc[:, :-1]  # Exclude last NaN column

                # Compute elevation differences between adjacent screens
                elev_diffs = lay_top_elevs.values[:-1] - lay_top_elevs.values[1:]

                # Compute VGs
                VGs = head_diffs.divide(elev_diffs, axis=1)

                # Rename columns
                VGs.columns = [f'{well_nest}_{shallow}_to_{deep}' for shallow, deep in zip(well_ids[:-1], well_ids[1:])]

                # If there are more than two wells, compute Top_to_Bottom VG
                if len(well_ids) > 2:
                    top_head = sim_heads_df.iloc[:, 0]
                    bottom_head = sim_heads_df.iloc[:, -1]
                    top_bot_head_diff = top_head - bottom_head
                    top_bot_elev_diff = lay_top_elevs.values[0] - lay_top_elevs.values[-1]
                    top_bot_VG = top_bot_head_diff / top_bot_elev_diff
                    VGs[f'{well_nest}_Top_to_Bottom'] = top_bot_VG

                # Save the VGs
                vg_records.update(VGs.to_dict(orient='series'))

            except Exception as e:
                print(f'Error computing simulated VGs for well nest {well_nest}: {e}')

        # Combine VG time series into DataFrame
        VG_df = pd.DataFrame(vg_records)

        # drop any all zero cols
        VG_df = VG_df.loc[:, (VG_df != 0).any(axis=0)]

        # save as an attribute
        self.VG_df = VG_df

        # Make labels for plotting
        self.make_head_and_VG_labels()

    def make_head_and_VG_labels(self):
        head_label_dict_nest = {}
        VG_label_dict_nest = {}
        for well_nest_name in self.well_nest_names:
            # Get stations in the well nest from layer_info_df
            nest_wells = self.layer_info_df[self.layer_info_df['station_name'] == well_nest_name].sort_values(by='LAY_NUM')
            stations_in_nest = nest_wells.index.tolist()

            # Prepare head timeseries labels
            head_label_dict_station = {}
            for station in stations_in_nest:
                mid_elev_m = self.layer_info_df.loc[station, 'LAY_MID_ELEV_M']
                layer_number = self.layer_info_df.loc[station, 'LAY_NUM'].astype(int) + 1
                head_label_dict_station[station] = f'L{layer_number} ({mid_elev_m:.0f} m AMSL)'
            head_label_dict_nest[well_nest_name] = head_label_dict_station

            # Prepare VG labels
            vg_df = self.VG_df
            VG_cols = [col for col in vg_df.columns if col.startswith(well_nest_name+'_')] # Get VG columns for the well nest
            VG_label_perf_dict = {} # Prepare a dictionary to store VG labels for each station
            for col in VG_cols:
                col_split = col.split(well_nest_name+'_')[-1]
                perf_shallow = col_split.split('_to_')[0]
                if perf_shallow == 'Top':
                    VG_label_perf = 'Top-to-Bottom'
                else:
                    mid_elev_m_shallow = self.layer_info_df.loc[perf_shallow, 'LAY_MID_ELEV_M']
                    layer_number_shallow = self.layer_info_df.loc[perf_shallow, 'LAY_NUM'].astype(int) + 1

                    perf_deep = col_split.split('_to_')[1]
                    mid_elev_m_deep = self.layer_info_df.loc[perf_deep, 'LAY_MID_ELEV_M']
                    layer_number_deep = self.layer_info_df.loc[perf_deep, 'LAY_NUM'].astype(int) + 1

                    VG_label_perf = f'L{layer_number_shallow} to L{layer_number_deep} ({mid_elev_m_shallow:.0f} to {mid_elev_m_deep:.0f} m AMSL)'

                VG_label_perf_dict[col] = VG_label_perf
            VG_label_dict_nest[well_nest_name] = VG_label_perf_dict


        # Save label_dicts as attributes for later use
        self.VG_label_dict = VG_label_dict_nest
        self.head_label_dict = head_label_dict_nest

    def plot_head_and_vg_timeseries(self, well_nest_name, save_path=None, axes=None):
        """
        Plot simulated head and VG time series for a given well nest.
        """
        # Check if head_m_AMSL_df and VG_df have been computed
        if not hasattr(self, 'head_m_AMSL_df') or not hasattr(self, 'VG_df'):
            print("Please run 'sim_head_at_nests(nests)' and 'compute_simulated_VGs()' methods first.")
            return

        # Check if the label dicts have been created
        if not hasattr(self, 'head_label_dict') or not hasattr(self, 'VG_label_dict'):
            self.make_head_and_VG_labels()

        # Get all the data and labels
        head_label_dict_station = self.head_label_dict[well_nest_name]
        VG_label_dict_station = self.VG_label_dict[well_nest_name]

        head_m = self.head_m_AMSL_df[head_label_dict_station.keys()]
        VG = self.VG_df[VG_label_dict_station.keys()]

        # Rename cols with the labels
        head_m = head_m.rename(columns=head_label_dict_station)
        VG = VG.rename(columns=VG_label_dict_station)

        # If column names are repeated, drop the second occurrence
        head_m = head_m.loc[:, ~head_m.columns.duplicated()]
        VG = VG.loc[:, ~VG.columns.duplicated()]

        # If a col in VG is within same layer (ex. VG from L4 to L4), drop it
        for col in VG.columns:
            if col.split('to')[1].strip().startswith(col.split('to')[0].strip()):
                VG = VG.drop(columns=col)
                print(f'Dropped {col} from VG for plotting')

        # print(VG.columns)
        if axes is None:
            # Create figure with two subplots
            fig, axes = plt.subplots(1, 2, figsize=(18, 6))
            fig.suptitle(f'{well_nest_name} - CVHM2 Simulated Data', fontsize=16)

        # Plot head
        plot_well_nest_lines(head_m, axes[0])
        axes[0].set_title('CVHM2 Simulated Head')
        axes[0].set_ylabel('Simulated Head (m AMSL)')
        axes[0].legend(title='Layer Number & Midpoint', fontsize=10)

        # Plot VG
        plot_well_nest_lines(VG, axes[1])
        axes[1].set_title('CVHM2 Simulated Vertical Gradient')
        axes[1].set_ylabel('Simulated VG')
        axes[1].legend(title='VG Depth Range (Layer Numbers & Midpoints)', fontsize=10)

        # add gridlines
        axes[0].grid(True)
        axes[1].grid(True)

        # if not VG.dropna(axis=0, how='all').empty:
        #     min_year = VG.dropna(axis=0, how='all').index.min().year - 1
        #     max_year = VG.dropna(axis=0, how='all').index.max().year
        #     # Set the x-axis limits to the min and max years
        #     axes[0].set_xlim(pd.Timestamp(f'{min_year}-01-01'), pd.Timestamp(f'{max_year}-12-31'))
        #     axes[1].set_xlim(pd.Timestamp(f'{min_year}-01-01'), pd.Timestamp(f'{max_year}-12-31'))

        if save_path:
            save_fig_png_pdf(plt.gcf(), os.path.join(save_path, f'{well_nest_name}_simulated'))

        if axes is None:
            # Adjust layout
            plt.tight_layout()
            plt.show()
            
    def plot_all_well_nests(self, save_path=None):
        """
        Plot simulated head and VG time series for all well nests.
        """
        # Create a directory for saving plots
        if save_path:
            Path(save_path).mkdir(parents=True, exist_ok=True)

        # Loop over each well nest
        for well_nest in self.well_nest_names:
            try:
                self.plot_head_and_vg_timeseries(well_nest, save_path)
            except Exception as e:
                print(f'Error plotting {well_nest}: {e}')

    def plot_conductivity_layers(self):
        """
        Plot Kh, Kv, and Kh/Kv ratio for each layer, excluding ghost layers 6, 7, and 8.
        """
        import matplotlib.pyplot as plt

        # Layers to plot (exclude layers 5,6,7 which are ghost layers)
        layers_to_plot = [i for i in range(self.NLAY) if i not in [5, 6, 7]]

        num_layers = len(layers_to_plot)
        fig, axes = plt.subplots(nrows=num_layers, ncols=4, figsize=(10, num_layers * 5))

        for idx, layer in enumerate(layers_to_plot):
            # Get data for the layer
            Kh = self.latK_arithMean_array[layer, :, :]
            Kv = self.vertK_array[layer, :, :]
            Kh_over_Kv = Kh / Kv
            Ss = self.Ss_array[layer, :, :]

            # Mask invalid values
            Kh = np.ma.masked_invalid(Kh)
            Kv = np.ma.masked_invalid(Kv)
            Kh_over_Kv = np.ma.masked_invalid(Kh_over_Kv)
            Ss = np.ma.masked_invalid(Ss)

            # Plot Kh
            ax = axes[idx, 0] if num_layers > 1 else ax
            im1 = ax.imshow(Kh, interpolation='none')
            ax.set_title(f'Layer {layer+1} Kh (m/day)')
            fig.colorbar(im1, ax=ax, orientation='vertical')

            # Plot Kv
            ax = axes[idx, 1] if num_layers > 1 else axes[1]
            im2 = ax.imshow(Kv, interpolation='none')
            ax.set_title(f'Layer {layer+1} Kv (m/day)')
            fig.colorbar(im2, ax=ax, orientation='vertical')

            # Plot Kh/Kv
            ax = axes[idx, 2] if num_layers > 1 else axes[2]
            im3 = ax.imshow(Kh_over_Kv, interpolation='none')
            ax.set_title(f'Layer {layer+1} Kh/Kv Ratio')
            fig.colorbar(im3, ax=ax, orientation='vertical')

            # Plot Ss
            ax = axes[idx, 3] if num_layers > 1 else axes[3]
            im4 = ax.imshow(Ss, interpolation='none')
            ax.set_title(f'Layer {layer+1} Ss (1/m)')
            fig.colorbar(im4, ax=ax, orientation='vertical')

        plt.tight_layout()
        plt.show()

    def plot_conductivity_averages(self):
        """
        Plot the vertically averaged Kh, Kv, and Kh/Kv ratio.
        """

        # Get the data
        Kh_vert_avg = self.parameter_gdf['Kh_Vertical_Avg_m_d'].values.reshape(self.NROW, self.NCOL)
        Kv_vert_avg = self.parameter_gdf['Kv_Vertical_Avg_m_d'].values.reshape(self.NROW, self.NCOL)
        Kh_over_Kv = self.parameter_gdf['Kv_Kh_Vertical_Anisotropy_Avg'].values.reshape(self.NROW, self.NCOL)

        # Mask invalid values
        Kh_vert_avg = np.ma.masked_invalid(Kh_vert_avg)
        Kv_vert_avg = np.ma.masked_invalid(Kv_vert_avg)
        Kh_over_Kv = np.ma.masked_invalid(Kh_over_Kv)

        # Create the figure
        fig, axes = plt.subplots(nrows=1, ncols=3, figsize=(10, 25))

        # Plot Kh
        im1 = axes[0].imshow(Kh_vert_avg, interpolation='none')
        axes[0].set_title('Vertically Averaged Kh (m/day)')
        fig.colorbar(im1, ax=axes[0], orientation='vertical')

        # Plot Kv
        im2 = axes[1].imshow(Kv_vert_avg, interpolation='none')
        axes[1].set_title('Vertically Averaged Kv (m/day)')
        fig.colorbar(im2, ax=axes[1], orientation='vertical')

        # Plot Kh/Kv
        im3 = axes[2].imshow(Kh_over_Kv, interpolation='none')
        axes[2].set_title('Vertically Averaged Kh/Kv Ratio')
        fig.colorbar(im3, ax=axes[2], orientation='vertical')

        plt.tight_layout()
        plt.show()

class ClassySVSim:
    def __init__(self):
        self.name = 'SVSim' # Name of the model
        self.SVSim_model_dir = os.path.join('SVSim_v1.0', 'SVSim Version 1.0 Model Files June 20, 2021')

        pass

    def import_GIS_data(self, projection='EPSG:3310'):
        """
        Import the GIS data from the SVSim model output.
        """
        # Load the GIS data
        
        GIS_nodes_file = 'd:\\ympasner\\GSR_HelenDahlke\\SVSim_v1.0\\svsim_gis\\GIS\\SVSim_Nodes.shp'
        nodes_gdf = gpd.read_file(GIS_nodes_file).to_crs(projection)

        GIS_elements_file = 'd:\\ympasner\\GSR_HelenDahlke\\SVSim_v1.0\\svsim_gis\\GIS\\SVSim_Elements.shp'
        elements_gdf = gpd.read_file(GIS_elements_file).to_crs(projection)

        GIS_subregions_file = 'd:\\ympasner\\GSR_HelenDahlke\\SVSim_v1.0\\svsim_gis\\GIS\\SVSim_Subregions.shp'
        subregions_gdf = gpd.read_file(GIS_subregions_file).to_crs(projection)

        # Save the GeoDataFrames as class attributes
        self.nodes_gdf = nodes_gdf
        self.elements_gdf = elements_gdf
        self.subregions_gdf = subregions_gdf

    def import_head_at_node_data(self):
        """
        Import the head simulated at every node at every timestep from the SVSim model output.
        Columns: NodeID
        Index: Time
        Values: Head (ft AMSL)
        """
        # Load the head at node data
        headAll_input_filePath = os.path.join('SVSim_v1.0', 
                                    'SVSim Version 1.0 Model Files June 20, 2021', 
                                    'Results','SVSim_GW_HeadAll')
        SVSim_nlays = 9
        
        pickle_file = headAll_input_filePath + '.pkl'

        if os.path.exists(pickle_file):
            # Load the DataFrame from the pickle file
            with open(pickle_file, 'rb') as file:
                headAll_input_df = pickle.load(file)
        else:
            # Import head data from the text file
            print("Importing head data from text file, this might take a few minutes...")
            nrows_skip = 5
            headAll_input_df = pd.read_fwf(headAll_input_filePath+'.out', skiprows=nrows_skip, infer_nrows=4552)
            
            # Save the DataFrame to a pickle file for later
            with open(pickle_file, 'wb') as file:
                pickle.dump(headAll_input_df, file)

            print("Head data imported successfully, pickle file created for faster imports in the future.")

        # Clean head data by gathering into a DataFrame
        headIndex = headAll_input_df['*        TIME'].ffill().values
        headAll_df = pd.DataFrame(headAll_input_df.values[:,1:].astype('float'),
                                index=pd.to_datetime(headIndex, format='%m/%d/%Y_24:00'),
                                columns=headAll_input_df.columns[1:].astype('int')
                                )
        
        # Add a column for the layer number which is one through SVSim_nlays repeated
        headAll_df['layer'] = np.tile(np.arange(1,SVSim_nlays+1), len(headAll_df.index)//SVSim_nlays)

        # Use the layer col to create a multiindex
        headAll_df.set_index('layer', append=True, inplace=True)
        
        # Save the DataFrame as a class attribute
        self.head_ft_AMSL_all_nodes_df = headAll_df.copy()
        self.head_m_AMSL_all_nodes_df = headAll_df * 0.3048

    def import_aquifer_params(self, projection='EPSG:3310'):
        # Import aquifer parameters
        ## Aquifer Parameters in SVSim
        # Import Aquifer parameter data
        aquiferParams_input_filePath = 'd:\\ympasner\\GSR_HelenDahlke\\SVSim_v1.0\\SVSim Version 1.0 Model Files June 20, 2021\\Simulation\\Groundwater\\SVSim_Groundwater1973'
        
        # NodeID   ;   Groundwater node number
        # PKH  ;   Hydraulic conductivity; [ft/day]
        # PS   ;   Specific storage; [1/L]
        # PN   ;   Specific yield; [L/L]
        # PV   ;   Aquitard vertical hydraulic conductivity; [ft/day]
        # PL   ;   Aquifer vertical hydraulic conductivity; [ft/day]

        # Make sure the import GIS data function has been ran
        if not hasattr(self, 'nodes_gdf'):
            self.import_GIS_data(projection=projection) # run the GIS data import

        # check if the path exists in pickled format
        if os.path.exists(aquiferParams_input_filePath + '.pkl'):
            print(f"Loading data from {aquiferParams_input_filePath + '.pkl'}")
            with open(aquiferParams_input_filePath + '.pkl', 'rb') as f:
                aquiferParams_input_df = pickle.load(f)
            
        else:
            nrows_skip = 9488
            nrows = 213267 - nrows_skip
            colNames = ['NodeID','PKH','PS','PN','PV','PL']
            
            ## WARNING: Really slow using text files
            aquiferParams_input_df = pd.read_fwf(aquiferParams_input_filePath + '.dat',
                                            skiprows=nrows_skip, 
                                            infer_nrows=nrows,
                                            nrows=nrows,
                                            names=colNames
                                        )
            # pickle the data
            with open(aquiferParams_input_filePath + '.pkl', 'wb') as f:
                pickle.dump(aquiferParams_input_df, f)
                print(f"Computed VGs saved to {aquiferParams_input_filePath + '.pkl'}")
            

        # forward fill the NodeID data
        aquiferParams_input_df.NodeID = aquiferParams_input_df.NodeID.ffill()

        # add lauers (1-4 repeated for each node)
        aquiferParams_input_df['Layer'] = aquiferParams_input_df.groupby('NodeID').cumcount() + 1

        # reset index to NodeID
        aquiferParams_input_df.index = aquiferParams_input_df.NodeID

        # create a new gdf with the node ID geometry and the aquifer parameters
        nodes_gdf = self.nodes_gdf.copy()
        nodes_gdf.index = nodes_gdf.NodeID # set the NodeID as the index
        
        # Georeference the aquifer parameters using the nodes_gdf
        aquiferParams_gdf = gpd.GeoDataFrame(aquiferParams_input_df, geometry=nodes_gdf.geometry)

        # Save the GeoDataFrame as a class attribute
        self.aquiferParams_gdf = aquiferParams_gdf

    def get_stratigraphy(self):
        # if nodes gdf doesn't exist, import it
        if not hasattr(self, 'nodes_gdf'):
            self.import_GIS_data()
        strat_file_path = f'{self.SVSim_model_dir}\\PreProcessor\\SVSim_Stratigraphy.dat'
        nrows_skip = 108
        header = ['NodeID', 'GSE', 'A1', 'L1', 'A2', 'L2', 'A3', 'L3', 'A4', 'L4', 'A5', 'L5', 'A6', 'L6', 'A7', 'L7', 'A8', 'L8', 'A9', 'L9']
        stratigraphy_df = pd.read_csv(strat_file_path, skiprows=nrows_skip, sep='\\s+', names=header, index_col=0, engine='python')
        stratigraphy_gdf = gpd.GeoDataFrame(stratigraphy_df, geometry=self.nodes_gdf.geometry)
        layer_mid_elevation = pd.DataFrame()
        layer_top_elevation = pd.DataFrame()
        layer_mid_elevation['GSE'] = stratigraphy_gdf['GSE']
        layer_mid_elevation['L1_mid_elev_ft_AMSL'] = stratigraphy_gdf['GSE'] - stratigraphy_gdf['L1'].divide(2)
        layer_top_elevation['L1_top_elev_ft_AMSL'] = stratigraphy_gdf['GSE']
        for i in range(2, 10):
            layer_top_elevation[f'L{i}_top_elev_ft_AMSL'] = layer_top_elevation[f'L{i-1}_top_elev_ft_AMSL'] - stratigraphy_gdf[f'L{i-1}']
            layer_mid_elevation[f'L{i}_mid_elev_ft_AMSL'] = layer_mid_elevation[f'L{i-1}_mid_elev_ft_AMSL'] - stratigraphy_gdf[f'L{i-1}'].divide(2) - stratigraphy_gdf[f'L{i}'].divide(2)
        layer_mid_elevation_gdf = gpd.GeoDataFrame(layer_mid_elevation, geometry=stratigraphy_gdf.geometry)  
        layer_top_elevation_gdf = gpd.GeoDataFrame(layer_top_elevation, geometry=stratigraphy_gdf.geometry)
        self.stratigraphy_gdf = stratigraphy_gdf
        self.layer_mid_elevation_gdf = layer_mid_elevation_gdf
        self.layer_top_elevation_gdf = layer_top_elevation_gdf

    def VG_top_bot_all_nodes_df(self):
        """
        Compute the VGs at all the nodes in the model
        from layer 1 to layer 9 (bottom layer)
        """
        # Get the head data at all nodes
        self.import_head_at_node_data()

        # get the stratigraphy, too
        self.get_stratigraphy()

        head_m_AMSL_all_nodes_df = self.head_m_AMSL_all_nodes_df.reset_index()
        layer_top_elevation_gdf = self.layer_top_elevation_gdf

        # get head data at all nodes and timesteps for the top layer
        top_layer_head_m = head_m_AMSL_all_nodes_df.where(head_m_AMSL_all_nodes_df.layer == 1).dropna(how='all').drop(columns='layer').transpose()
        # make the first row the header
        top_layer_head_m.columns = top_layer_head_m.iloc[0]
        # drop the first row
        top_layer_head_m = top_layer_head_m.drop(top_layer_head_m.index[0])
        # rename index to NodeID
        top_layer_head_m.index.name = 'NodeID'

        # get the head data at all nodes and timesteps for the bottom layer
        bottom_layer_head_m = head_m_AMSL_all_nodes_df.where(head_m_AMSL_all_nodes_df.layer == 9).dropna(how='all').drop(columns='layer').transpose()
        # make the first row the header
        bottom_layer_head_m.columns = bottom_layer_head_m.iloc[0]
        # drop the first row
        bottom_layer_head_m = bottom_layer_head_m.drop(bottom_layer_head_m.index[0])
        # rename index to NodeID
        bottom_layer_head_m.index.name = 'NodeID'

        # get the head difference from the top layer to the bottom layer
        head_diff_m = top_layer_head_m.subtract(bottom_layer_head_m)

        # Get the total distance from the top layer midpoint to the bottom layer midpoint
        dz_ft_df = np.subtract(layer_top_elevation_gdf['L1_top_elev_ft_AMSL'], layer_top_elevation_gdf['L9_top_elev_ft_AMSL'])
        dz_m_df = dz_ft_df * 0.3048
        
        # Divide each col of head_diff_m  by dz_m_df to get the VGs at every node from the top to the bottom layer
        VG_df = head_diff_m.divide(dz_m_df, axis=0)

        # format columns to just be month and year
        VG_df.columns = VG_df.columns.strftime('%Y_%m')

        # make sure the values are interpreted as floats
        VG_df = VG_df.astype(float)

        # georeference the data to get the VG_gdf
        self.VG_nodes_gdf = gpd.GeoDataFrame(VG_df, geometry=layer_top_elevation_gdf.geometry)

        # georeference the head data in the top layer and save it
        self.WT_head_elev_m_gdf = gpd.GeoDataFrame(top_layer_head_m, geometry=layer_top_elevation_gdf.geometry)

    def aquifer_params_avg(self):
        # check if the aquiferParams_gdf are in the class
        if not hasattr(self, 'aquiferParams_gdf'):
            self.import_aquifer_params()
            
        aquiferParams_gdf = self.aquiferParams_gdf.copy()

        # Reshape the dataframe from wide to long format for the aquifer thickness (L1, L2, L3, L4)
        strat_df_long = pd.melt(
            self.stratigraphy_gdf.reset_index(),            # the dataframe to unpivot
            id_vars=['NodeID', 'GSE', 'geometry'],         # columns to keep the same for each row
            value_vars=['L1', 'L2', 'L3', 'L4'],              # columns to unpivot (the layer thicknesses)
            var_name='Layer',                                # name for the new column that will hold the layer IDs
            value_name='Aquifer_Thickness'                   # name for the new column that will hold the thickness values
        )

        # Optionally, if you want the layer number to be numeric instead of a string like "L1":
        strat_df_long['Layer'] = strat_df_long['Layer'].str.extract('(\\d+)').astype(int)
        # index by nodeID and layer
        strat_df_long = strat_df_long.set_index(['NodeID', 'Layer'])
        aquiferParams_gdf = aquiferParams_gdf.set_index(['NodeID', 'Layer'])

        # add PKH and PL to strat_df_long
        strat_df_long = strat_df_long.join(aquiferParams_gdf[['PKH', 'PL']])

        # convert everything to m from ft
        strat_df_long['Aquifer_Thickness_m'] = strat_df_long['Aquifer_Thickness']*0.3048
        strat_df_long['PKH_m_day'] = strat_df_long['PKH']*0.3048
        strat_df_long['PL_m_day'] = strat_df_long['PL']*0.3048

        # get the aquifer thickness weighted vertical average of PKH -- arithmetically
        # group by nodeID, then for each node, get the weighted average of PKH
        # weighted average is the sum of the product of PKH and thickness divided by the sum of the thickness
        strat_df_long = strat_df_long.reset_index().sort_values(by=['NodeID', 'Layer'])
        # create an aquifer params gdf with geometry from C2VSim.stratigraphy_gdf (nodes aren't repeated by layers)
        avg_aquiferParams_gdf = gpd.GeoDataFrame(geometry=self.stratigraphy_gdf['geometry'])
        # group by nodeID, summing to get total aquifer thickness
        avg_aquiferParams_gdf['total_thickness_m'] = strat_df_long.groupby('NodeID')['Aquifer_Thickness_m'].sum()
        # get the weighted sum of PKH at each node using groupby
        strat_df_long['weighted_sum_PKH'] = strat_df_long['PKH_m_day']*strat_df_long['Aquifer_Thickness_m']
        strat_df_long['inverse_weighted_sum_PL'] = strat_df_long['Aquifer_Thickness_m']/strat_df_long['PL_m_day']

        # sum the weighted PKH and inverse weighted PL over layers and divide by the total aquifer thickness, save to aquiferParams_gdf
        avg_aquiferParams_gdf['arith_avg_PKH_m_day'] = strat_df_long.groupby('NodeID')['weighted_sum_PKH'].sum()/avg_aquiferParams_gdf['total_thickness_m']
        avg_aquiferParams_gdf['harm_avg_PL_m_day'] = avg_aquiferParams_gdf['total_thickness_m']/strat_df_long.groupby('NodeID')['inverse_weighted_sum_PL'].sum()
        avg_aquiferParams_gdf['vert_anisotropy'] = avg_aquiferParams_gdf['arith_avg_PKH_m_day']/avg_aquiferParams_gdf['harm_avg_PL_m_day']

        # save to C2VSim class
        self.avg_aquiferParams_gdf = avg_aquiferParams_gdf
        return

    def get_nearest_node_to_wells(self, nests):
        """
        Get the nearest node to each well in the well nests.
        """
        # Ensure that the GIS data has been imported
        if not hasattr(self, 'nodes_gdf'):
            print("Please run 'import_GIS_data(projection)' method first.")
            return

        # Ensure that the CRS are the same
        wells_gdf = nests.gdf.to_crs(self.nodes_gdf.crs)
        strat_gdf = self.stratigraphy_gdf.reset_index()

        # Perform spatial join to get the nearest node to each well
        wells_with_nodes = gpd.sjoin_nearest(
            wells_gdf,
            strat_gdf[['geometry', 'NodeID']],
            how='left',
        )

        # Save the nearest node IDs as a class attribute
        # self.nearest_nodes = wells_with_nodes['NodeID']
        self.nearest_nodes_gdf = wells_with_nodes

    def get_head_at_nearest_nodes(self):
        """
        Get the head at the nearest nodes to the wells.
        Index: Time
        Columns: Station Names
        Values: head (m AMSL)
        """
        # Ensure that the head at node data has been imported
        if not hasattr(self, 'head_m_AMSL_all_nodes_df'):
            print("Please run 'import_head_at_node_data()' method first.")
            return
        
        if not hasattr(self, 'nearest_nodes_gdf'):
            print("Please run 'get_nearest_node_to_wells(nests)' method first.")
            return

        # Copy the original DataFrame with all nodes
        head_m_AMSL_all_nodes_df = self.head_m_AMSL_all_nodes_df.copy()
        
        # Make the layer index a column
        head_m_AMSL_all_nodes_df.reset_index(level='layer', inplace=True)

        # nearest_nodes_gdf should contain at least: STATION, NodeID, closest_layer_to_station
        nearest_nodes_gdf = self.nearest_nodes_gdf.copy().reset_index()

        # Create a dictionary to hold the final timeseries data per station
        head_m_AMSL_nearest_nodes_dict = {}

        # Iterate over each station in nearest_nodes_gdf
        for i, row in nearest_nodes_gdf.iterrows():
            station = row['STATION']
            node_id = row['NodeID']
            layer_str = row['closest_layer_to_station']
            
            # Convert the layer string like 'L3' to an integer 3
            layer = int(layer_str.strip('L'))

            # Filter the main DataFrame by the given layer
            # Assuming that 'layer' is a column in head_m_AMSL_all_nodes_df
            station_layer_df = head_m_AMSL_all_nodes_df[head_m_AMSL_all_nodes_df['layer'] == layer]

            # Check if the node_id is a column in station_layer_df
            if node_id not in station_layer_df.columns:
                # If for some reason the node_id column doesn't exist, skip
                continue

            # Extract the head time series for this station
            station_series = station_layer_df[node_id].copy()
            station_series.name = station  # Rename the series to the station name

            # Add this series to our dictionary
            head_m_AMSL_nearest_nodes_dict[station] = station_series

        # Construct a DataFrame from the dictionary
        # The index should be the time index already set in head_m_AMSL_all_nodes_df
        head_m_AMSL_nearest_nodes_df = pd.DataFrame(head_m_AMSL_nearest_nodes_dict)

        # Save the DataFrame as a class attribute
        self.head_m_AMSL_nearest_nodes_df = head_m_AMSL_nearest_nodes_df

    def get_head_Data_HydOut_Method(self, nests):
        # First read the SVSim_Groundwater1973.dat file to get the hydrograph IDs and locations
        SVSim_GW_file_path = f'{self.SVSim_model_dir}\\Simulation\\Groundwater\\SVSim_Groundwater1973.dat'
        n_row_skip_SVSim_GW_file = 186
        nrows_use = 9258 - n_row_skip_SVSim_GW_file
        col_names = ['ID', 'HYDTYP', 'IOUTHL', 'X', 'Y', 'IOUTH', 'NAME']
        # ID    ;  Sequential hydrograph ID number (1 through NOUTH)
        # HYDTYP;  Hydrograph location type
        #            0 = hydrograph location is given as x-y coordinates
        #            1 =    "          "      "   "    " groundwater node number
        # IOUTHL;  Layer number
        #            * Enter 0 to print average head for all layers
        # X     ;  The x-coordinate of the hydrograph location; [L]
        #            * Leave blank if HYDTYP = 1
        # Y     ;  The y-coordinate of the hydrograph location; [L]
        #            * Leave blank if HYDTYP = 1
        # IOUTH ;  Groundwater node number
        #            * Leave blank if HYDTYP = 0
        # NAME  ;  Name of the hydrograph print location 
        #           In this case, Name is the well name with %layer_nubmer at the end (max. 30 characters)
        SVSim_GW_HydID_df = pd.read_csv(SVSim_GW_file_path, skiprows=n_row_skip_SVSim_GW_file, nrows=nrows_use, 
                                        sep='\\t', names=col_names, index_col=0, engine='python')

        # Now read the SVSim_GW_Hyd.out file to get the simulated head data at each hydrograph location
        SVSim_GW_HydOut_file_path = f'{self.SVSim_model_dir}\\Results\\SVSim_GWhyd.out'
        n_row_skip_HydOut_file = 9
        SVSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df = pd.read_csv(SVSim_GW_HydOut_file_path, skiprows=n_row_skip_HydOut_file, sep='\\s+', header=None, index_col=None, engine='python')
        SVSim_time_index = pd.to_datetime(SVSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df[0].str.replace("_24:00", ""))
        SVSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df = SVSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df.drop(columns=0)
        SVSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df = SVSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df.transpose() # transpose to add the perf IDs as cols
        SVSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df['StationID'] = SVSim_GW_HydID_df.NAME.str.split('%').str[0] # Leave off the % and everything after it (layer numer)
        SVSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df['Layer'] = SVSim_GW_HydID_df.NAME.str.split('%').str[1] # Get the layer number
        SVSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df = SVSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df.transpose() # transpose back to have the dates as the index
        SVSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df.columns = pd.MultiIndex.from_arrays([SVSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df.loc['StationID'], # make StationID and Layer the multi-index header of the df
                                                                                    SVSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df.loc['Layer']])
        SVSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df = SVSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df.drop(['StationID', 'Layer']) # drop the StationID and Layer rows
        SVSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df.index = SVSim_time_index # set index to SVSim_time_index
        SVSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df.index.name = 'Date' # set the name of the index
        SVSim_GW_HydOut_head_ft_AMSL_df = SVSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df.copy()

        # Convert from SITE_CODE to STATION
        STATION_to_SITE_CODE_dict = nests.well_nest_station_df['SITE_CODE'] # Create a dict with SITE_CODE as index and STATION as value
        STATION_to_SITE_CODE_dict = {k.strip().upper(): v.strip().upper() for k, v in STATION_to_SITE_CODE_dict.items()}
        SITE_CODE_to_STATION_dict = {v: k for k, v in STATION_to_SITE_CODE_dict.items()}

        # Check overlap since SVSim has more stations in the hydo out data than we'll analyze at here (we'll only look at nests)
        overlap_columns = [col for col in SVSim_GW_HydOut_head_ft_AMSL_df.columns if col[0] in SITE_CODE_to_STATION_dict.keys()]

        # # Debugging: Check the actual overlaps
        # print("Columns in SVSim data (SITE_CODES):", SVSim_GW_HydOut_head_ft_AMSL_df.columns.tolist())
        # print("Keys in SITE_CODE_to_STATION_dict (SITE_CODES):", list(SITE_CODE_to_STATION_dict.keys()))
        # print("Overlap:", overlap_columns)

        # Filter and rename columns based on overlap
        SVSim_GW_HydOut_head_ft_AMSL_df = SVSim_GW_HydOut_head_ft_AMSL_df[overlap_columns]

        # Rename the top level header from SITE_CODE to STATION
        SVSim_GW_HydOut_head_ft_AMSL_df.columns = pd.MultiIndex.from_tuples([(SITE_CODE_to_STATION_dict[col[0]], col[1]) for col in SVSim_GW_HydOut_head_ft_AMSL_df.columns])
                
        self.GW_HydOut_head_ft_AMSL_all_layers_df = SVSim_GW_HydOut_head_ft_AMSL_df

        # convert to m
        self.GW_HydOut_head_m_AMSL_all_layers_df = SVSim_GW_HydOut_head_ft_AMSL_df * 0.3048

    def interpolate_stratigraphy_at_nests(self, nests):
        nests_gdf = nests.gdf.copy()
        nests_gdf = nests_gdf.clip(self.subregions_gdf)
        layer_mid_elevation_gdf = self.layer_mid_elevation_gdf.dropna(subset=['geometry'])
        layer_top_elevation_gdf = self.layer_top_elevation_gdf.dropna(subset=['geometry'])

        # Extract coordinates of well nests and nodes from geometries
        nests_coords = np.column_stack((nests_gdf.geometry.x, nests_gdf.geometry.y))
        nodes_coords = np.column_stack((layer_mid_elevation_gdf.geometry.x, layer_mid_elevation_gdf.geometry.y))

        # Identify layer columns to interpolate (e.g., 'L1_mid_elev_ft_AMSL', 'L2_mid_elev_ft_AMSL', etc.)
        layer_columns_mids = [
            col for col in layer_mid_elevation_gdf.columns
            if col.startswith('L') and col.endswith('_mid_elev_ft_AMSL') or col.startswith('GSE')]

        # Prepare a DataFrame to store interpolated values, indexed by station
        interpolated_layer_midpoint_df = pd.DataFrame(index=nests_gdf.index)

        # Loop over each layer and perform interpolation
        for layer_col in layer_columns_mids:
            # Extract the values to interpolate
            values = layer_mid_elevation_gdf[layer_col].values
            
            # Perform linear interpolation
            interpolated_values = griddata(nodes_coords, values, nests_coords, method='linear')
            
            # Since all nests are within the model domain, we assume no NaNs are present
            # Add the interpolated values to the DataFrame
            interpolated_layer_midpoint_df[layer_col] = interpolated_values

        # Identify layer columns to interpolate (e.g., 'L1_top_elev_ft_AMSL', 'L2_top_elev_ft_AMSL', etc.)
        layer_columns_tops = [
            col for col in layer_top_elevation_gdf.columns
            if col.startswith('L') and col.endswith('_top_elev_ft_AMSL') or col.startswith('GSE')]
        
        # Prepare the DataFrame to store interpolated values, indexed by station
        interpolated_layer_top_df = pd.DataFrame(index=nests_gdf.index)

        # Loop over each layer and perform interpolation
        for layer_col in layer_columns_tops:
            # Extract the values to interpolate
            values = layer_top_elevation_gdf[layer_col].values
            
            # Perform linear interpolation
            interpolated_values = griddata(nodes_coords, values, nests_coords, method='linear')
            
            # Since all nests are within the model domain, we assume no NaNs are present
            # Add the interpolated values to the DataFrame
            interpolated_layer_top_df[layer_col] = interpolated_values

        # save the interpolated values as attributes
        self.interpolated_layer_midpoint_ft_AMSL_df = interpolated_layer_midpoint_df
        self.interpolated_layer_top_ft_AMSL_df = interpolated_layer_top_df

    def get_model_layer_for_each_perf(self, nests):
        nests_gdf = nests.gdf.copy()
        interpolated_layer_midpoint_ft_AMSL_df = self.interpolated_layer_midpoint_ft_AMSL_df
        interpolated_layer_top_ft_AMSL_df = self.interpolated_layer_top_ft_AMSL_df
        interpolated_layer_midpoint_ft_AMSL_df['Nest_SCREEN_MID_ELE_FT'] = nests_gdf['SCREEN_MID_ELE_FT']
        closest_layer_to_station_df = pd.DataFrame(interpolated_layer_midpoint_ft_AMSL_df.subtract(interpolated_layer_midpoint_ft_AMSL_df['Nest_SCREEN_MID_ELE_FT'], axis=0).drop('Nest_SCREEN_MID_ELE_FT', axis=1).abs().idxmin(axis=1),
                                                columns=['closest_layer_to_station'])
        # get the interpolated layer midpoint from the interpolated_layer_midpoint_ft_AMSL_df and the column name from the closest_layer_to_station
        # Retrieve the midpoint elevation for the closest layer
        closest_layer_to_station_df['midpoint_elevation_ft_AMSL'] = closest_layer_to_station_df.apply(
            lambda row: interpolated_layer_midpoint_ft_AMSL_df.at[row.name, row['closest_layer_to_station']],
            axis=1
        )
        closest_layer_to_station_df['midpoint_elevation_m_AMSL'] = closest_layer_to_station_df['midpoint_elevation_ft_AMSL'] * 0.3048

        # Retrieve top elevation for the closest layer
        # first create a new column called closest_layer_to_station_top_ele (same as closest_layer_to_station but with _top_ instead of _mid_)
        closest_layer_to_station_df['closest_layer_to_station_top_ele'] = closest_layer_to_station_df['closest_layer_to_station'].str.replace('_mid_', '_top_')
        closest_layer_to_station_df['top_elevation_ft_AMSL'] = closest_layer_to_station_df.apply(
            lambda row: interpolated_layer_top_ft_AMSL_df.at[row.name, row['closest_layer_to_station_top_ele']],
            axis=1
        )
        closest_layer_to_station_df['top_elevation_m_AMSL'] = (
            closest_layer_to_station_df['top_elevation_ft_AMSL'] * 0.3048
        )

        closest_layer_to_station_df.closest_layer_to_station = closest_layer_to_station_df.closest_layer_to_station.str.split('_').str[0]
        # add the well nest name as a column to the df
        closest_layer_to_station_df['well_nest_name'] = nests_gdf['WELL_NEST_NAME']
        self.closest_layer_to_station_df = closest_layer_to_station_df

        # if there is the nearest node gdf
        if hasattr(self, 'nearest_nodes_gdf'):
            # add the closest layer to the nearest node gdf
            self.nearest_nodes_gdf['closest_layer_to_station'] = self.closest_layer_to_station_df['closest_layer_to_station']

    # def get_stratigraphy_for_nearest_nodes(self):
    #     layer_mid_elevation_gdf = self.layer_top_elevation_gdf
    #     nearest_nodes_gdf = self.nearest_nodes_gdf.copy()

    #     # if the NodeID col is nan then drop the row
    #     # these are the wells that are outside the model domain
    #     nearest_nodes_gdf = nearest_nodes_gdf.dropna(subset=['closest_layer_to_station'])

    #     # Define a function to fetch the midpoint elevation for each row
    #     def fetch_mid_elev(row):
    #         node_id = row['NodeID']
    #         closest_layer = row['closest_layer_to_station']  # e.g. 'L3'
    #         column_name = f"{closest_layer}_mid_elev_ft_AMSL"

    #         # Access the layer midpoint elevation using NodeID as the index
    #         return layer_mid_elevation_gdf.at[node_id, column_name]

    #     # Apply the function to each row in nearest_nodes_gdf
    #     nearest_nodes_gdf['layer_top_elevation_ft_AMSL'] = nearest_nodes_gdf.apply(fetch_mid_elev, axis=1)

    #     # Convert the midpoint elevation to meters
    #     nearest_nodes_gdf['layer_top_elevation_m_AMSL'] = nearest_nodes_gdf['layer_top_elevation_ft_AMSL'] * 0.3048 # I LEFT OFF HERE

    #     # Save the DataFrame as an attribute
    #     self.nearest_nodes_gdf = nearest_nodes_gdf

    def format_HydOut_head_df(self):
        '''Format the HydOut_head_df to have the same format as the nests.head_df
            Initially HydOut_head_df is provided as a multi-index dataframe with
            the first index being the well name and the second index being the
            layer number. This function will flatten the dataframe to have the
            value of the head for the layer closest to the perf zone only.
            Index: time
            Columns: well names
            Values: head for the layer closest to the perf zone in m AMSL
        '''
        # Check if the closest_layer_to_station_df has been computed and the head data import
        if not hasattr(self, 'closest_layer_to_station_df') or not hasattr(self, 'GW_HydOut_head_m_AMSL_all_layers_df'):
            print("Please run 'get_model_layer_for_each_perf(nests)' and 'get_head_Data_HydOut_Method(nests)' methods first.")
            return
        head_m_AMSL_all_layers_df = self.GW_HydOut_head_m_AMSL_all_layers_df
        closest_layer_to_station_df = self.closest_layer_to_station_df
        closest_layer_to_station_df['closest_lay_num'] = closest_layer_to_station_df.closest_layer_to_station.str.split('L').str[1].astype(int)
        head_m_AMSL_closest_layer_dict = {}
        for well in head_m_AMSL_all_layers_df.columns.get_level_values(0).unique():
            lay_num = str(closest_layer_to_station_df.loc[well, 'closest_lay_num'])
            head_m_AMSL_closest_layer_dict[well] = head_m_AMSL_all_layers_df[well][lay_num]

        # Get the layer number closest to the perf zone
        self.head_GW_HydOut_m_AMSL_df = pd.DataFrame(head_m_AMSL_closest_layer_dict)
        self.head_m_AMSL_df = pd.DataFrame(head_m_AMSL_closest_layer_dict)

    def create_label_dicts(self, VG_df):
        """
        Create dictionaries mapping head and VG column headers to human-readable labels
        for all well nests in SVSim data.

        Parameters
        ----------
        VG_df : pd.DataFrame
            DataFrame of VG time series with columns as VG identifiers in the format:
            well_nest_name-top_perf_IDto_bottom_perf_ID or well_nest_name-ToptoBottom.
        closest_layer_to_station_df : pd.DataFrame
            Must have 'STATION', 'WELL_NEST_NAME', 'closest_layer_to_station', and 'midpoint_elevation_m_AMSL'.

        Returns
        -------
        head_label_dict : dict
            Dictionary mapping STATION IDs (columns in head_m_AMSL_df) to human-readable labels.
        VG_label_dict : dict
            Dictionary mapping VG column identifiers (columns in VG_df) to human-readable labels.
        """
        # Get the closest layer to each station
        closest_layer_to_station_df = self.closest_layer_to_station_df

        # Initialize dictionaries
        head_label_dict = {}
        VG_label_dict = {}

        # Iterate over each well nest
        for well_nest_name in closest_layer_to_station_df['well_nest_name'].unique():
            head_label_dict_nest = {}
            VG_label_dict_nest = {}
            # Subset the stations for this well nest
            nest_wells = closest_layer_to_station_df[closest_layer_to_station_df['well_nest_name'] == well_nest_name]

            # Sort by depth: shallowest (highest elevation) to deepest (lowest elevation)
            nest_wells = nest_wells.sort_values('midpoint_elevation_m_AMSL', ascending=False).reset_index()
            stations_in_nest = nest_wells['STATION'].tolist()

            # Create head labels for each station
            # Format: "L{layer_num} ({elevation_m} m AMSL)"
            for station in stations_in_nest:
                mid_elev_m = nest_wells.loc[nest_wells['STATION'] == station, 'midpoint_elevation_m_AMSL'].values[0]
                layer_str = nest_wells.loc[nest_wells['STATION'] == station, 'closest_layer_to_station'].values[0]
                layer_num = layer_str.lstrip('L')
                label = f"L{layer_num} ({mid_elev_m:.0f} m AMSL)"
                head_label_dict_nest[station] = label
            head_label_dict[well_nest_name] = head_label_dict_nest

            # Create VG labels
            # Identify VG columns for this well nest
            VG_cols = [col for col in VG_df.columns if col.startswith(f'{well_nest_name}_')]

            for col in VG_cols:
                # Remove the well nest name from the column
                label_part = col.split(f'{well_nest_name}_')[1]

                if label_part == 'Top_to_Bottom':
                    VG_label = 'Top-to-Bottom'
                else:
                    # Compare the shallowest and deepest station
                    shallow_station = label_part.split('_to_')[0]
                    shallow_mid_elev_m = nest_wells.loc[nest_wells['STATION'] == shallow_station, 'midpoint_elevation_m_AMSL'].values[0]
                    shallow_lay_num = nest_wells.loc[nest_wells['STATION'] == shallow_station, 'closest_layer_to_station'].values[0]

                    deep_station = label_part.split('_to_')[1]
                    deep_mid_elev_m = nest_wells.loc[nest_wells['STATION'] == deep_station, 'midpoint_elevation_m_AMSL'].values[0]
                    deep_lay_num = nest_wells.loc[nest_wells['STATION'] == deep_station, 'closest_layer_to_station'].values[0]

                    # Make the label, format: "L{shallow_layer_num} to L{deep_layer_num} ({shallow_elev} to {deep_elev} m AMSL)"
                    VG_label = f"{shallow_lay_num} to {deep_lay_num} ({shallow_mid_elev_m:.0f} to {deep_mid_elev_m:.0f} m AMSL)"

                VG_label_dict_nest[col] = VG_label
            VG_label_dict[well_nest_name] = VG_label_dict_nest
        
        # Save dicts as attributes
        self.head_label_dict = head_label_dict
        self.VG_label_dict = VG_label_dict

    def compute_VGs_method_specific(self, nests, projection, head_extract_method='hyd_out'):
        if head_extract_method == 'hyd_out':
            self.get_head_Data_HydOut_Method(nests)
        elif head_extract_method == 'nearest_node':
            print("Specified method to extract head from this model is not implemented yet.")
            return
        else:
            print("FATAL ERROR: Specified method to extreact head from this model not recognized.")
            return
        
        # Run the methods to prepare the data
        self.import_GIS_data(projection=projection)
        self.get_stratigraphy()
        self.interpolate_stratigraphy_at_nests(nests)
        self.get_model_layer_for_each_perf(nests)

        # If using the hyd_out method, format the head data
        if head_extract_method == 'hyd_out':
            self.format_HydOut_head_df()
            head_df = self.head_GW_HydOut_m_AMSL_df

        # get the layer info data with the layer midpoints closest to the perfs
        info_df = self.closest_layer_to_station_df.reset_index() # reset the index to get the station IDs as a column
        # get a list of unique well nests
        self.well_nest_names = info_df['well_nest_name'].unique()

        # Initialize a list to store the VGs computed for each column
        VG_data_list = []
        VG_cols = []

        # Group stations by their well nest
        for well_nest, group in info_df.groupby('well_nest_name'):
            # Sort by elevation from shallowest to deepest
            group = group.sort_values('top_elevation_m_AMSL', ascending=False)
            stations = group['STATION'].tolist()
            elevations = group['top_elevation_m_AMSL'].values

            # Figure out overlapping stations in both the head DataFrame and info dict
            stations = [s for s in stations if s in head_df.columns]
            # Extract the head subset for these stations
            head_sub = head_df[stations]

            # Compute VG between adjacent pairs
            for i in range(len(stations) - 1):
                top_station = stations[i]
                bottom_station = stations[i+1]
                top_elev = elevations[i]
                bottom_elev = elevations[i+1]
                if top_elev > bottom_elev:
                    head_diff = head_sub[top_station] - head_sub[bottom_station]
                    elev_diff = top_elev - bottom_elev
                    elev_diff = np.nan if elev_diff == 0 else elev_diff

                    VG_series = head_diff / elev_diff
                    col_name = f"{well_nest}_{top_station}_to_{bottom_station}"

                    VG_data_list.append(VG_series)
                    VG_cols.append(col_name)
                else:
                    # Top station is not above the bottom station, so skip this pair
                    pass

            # If more than two stations, compute top-to-bottom VG
            if len(stations) > 2:
                top_station = stations[0]
                bottom_station = stations[-1]
                top_elev = elevations[0]
                bottom_elev = elevations[-1]

                head_diff = head_sub[top_station] - head_sub[bottom_station]
                elev_diff = top_elev - bottom_elev

                # Replace 0 with nan to avoid division by zero
                elev_diff = np.nan if elev_diff == 0 else elev_diff

                VG_series = head_diff / elev_diff
                col_name = f"{well_nest}_Top_to_Bottom"

                VG_data_list.append(VG_series)
                VG_cols.append(col_name)

        # Combine all VG Series into a DataFrame
        VG_df = pd.concat(VG_data_list, axis=1)
        VG_df.columns = VG_cols

        # Save the VG DataFrame as an attribute
        if head_extract_method == 'hyd_out':
            self.VG_HydOut_df = VG_df
            self.VG_df = VG_df
            # Create label dicts for plotting
            self.create_label_dicts(VG_df)

    def plot_head_and_VG_timeseries_at_nest(self, well_nest_name, head_extract_method='hyd_out', save_path=None, axes=None):
        # Get all the data and labels
        head_label_dict_station = self.head_label_dict[well_nest_name]
        VG_label_dict_station = self.VG_label_dict[well_nest_name]
        if head_extract_method == 'hyd_out':
            head_m = self.head_GW_HydOut_m_AMSL_df[head_label_dict_station.keys()]
            VG = self.VG_HydOut_df[VG_label_dict_station.keys()]

        # Rename cols with the labels
        head_m = head_m.rename(columns=head_label_dict_station)
        VG = VG.rename(columns=VG_label_dict_station)

        # If column names are repeated, drop the second occurrence
        # This can happen if two well perfs best match with the same model layer
        head_m = head_m.loc[:, ~head_m.columns.duplicated()]
        if axes is None:
            # Create figure with two subplots
            fig, axes = plt.subplots(1, 2, figsize=(18, 6))
            fig.suptitle(f'{well_nest_name} - SVSim Simulated Data', fontsize=16)
            # fig.suptitle(f'{well_nest_name} - SVSim Simulated Data (Head Extraction Method: {head_extract_method})', fontsize=16)

            show_save_plot = True
        else:
            show_save_plot = False

        # Plot head
        plot_well_nest_lines(head_m, axes[0])
        axes[0].set_title('SVSim Simulated Head')
        axes[0].set_ylabel('Simulated Head (m AMSL)')
        axes[0].legend(title='Layer Number & Midpoint', fontsize=10)

        # Plot VG
        plot_well_nest_lines(VG, axes[1])
        axes[1].set_title('SVSim Simulated Vertical Gradient')
        axes[1].set_ylabel('Simulated VG')
        axes[1].legend(title='VG Depth Range (Layer Numbers & Midpoints)', fontsize=10)

        # add gridlines
        axes[0].grid(True)
        axes[1].grid(True)

        if not VG.dropna(axis=0, how='all').empty:
            min_year = VG.dropna(axis=0, how='all').index.min().year - 1
            max_year = VG.dropna(axis=0, how='all').index.max().year
            # Set the x-axis limits to the min and max years
            axes[0].set_xlim(pd.Timestamp(f'{min_year}-01-01'), pd.Timestamp(f'{max_year}-12-31'))
            axes[1].set_xlim(pd.Timestamp(f'{min_year}-01-01'), pd.Timestamp(f'{max_year}-12-31'))

        if show_save_plot:
            plt.tight_layout() # Adjust layout
                
            if save_path:
                save_fig_png_pdf(plt.gcf(), os.path.join(save_path, f'{well_nest_name}_SVSim'))
                plt.close()
            else:
                plt.show()

    def plot_all_well_nests(self, head_extract_method='hyd_out', save_path=None):
        """
        Plot simulated head and VG time series for all well nests.
        """
        # Create a directory for saving plots
        if save_path:
            Path(save_path).mkdir(parents=True, exist_ok=True)

        # Loop over each well nest
        for well_nest in self.well_nest_names:
            try:
                self.plot_head_and_VG_timeseries_at_nest(well_nest, head_extract_method, save_path)
            except Exception as e:
                print(f'Error plotting {well_nest}: {e}')

class ClassyC2VSim:
    def __init__(self, C2VSim_model_dir='c2vsimfg_version1.01'):
        self.name = 'C2VSim' # name of the model
        self.C2VSim_model_dir = C2VSim_model_dir
        pass

    def import_GIS_data(self, projection):
        """
        Import the GIS data from the SVSim model output.
        """
        # Load the GIS data
        
        GIS_nodes_file = 'd:\\ympasner\\GSR_HelenDahlke\\c2vsimfg_version1.01\\C2VSimFG-V1_0_GIS\\Shapefiles\\C2VSimFG_Nodes.shp'
        nodes_gdf = gpd.read_file(GIS_nodes_file).to_crs(projection)

        GIS_elements_file = 'd:\\ympasner\\GSR_HelenDahlke\\c2vsimfg_version1.01\\C2VSimFG-V1_0_GIS\\Shapefiles\\C2VSimFG_Elements.shp'
        elements_gdf = gpd.read_file(GIS_elements_file).to_crs(projection)

        GIS_subregions_file = 'd:\\ympasner\\GSR_HelenDahlke\\c2vsimfg_version1.01\\C2VSimFG-V1_0_GIS\\Shapefiles\\C2VSimFG_Subregions.shp'
        subregions_gdf = gpd.read_file(GIS_subregions_file).to_crs(projection)

        # Save the GeoDataFrames as class attributes
        self.nodes_gdf = nodes_gdf
        self.elements_gdf = elements_gdf
        self.subregions_gdf = subregions_gdf

    def import_aquifer_params(self, projection):
        # Import aquifer parameters
        ## Aquifer Parameters in C2VSim
        # Import Aquifer parameter data
        model_name = self.C2VSim_model_dir
        aquiferParams_input_filePath = f'd:\\ympasner\\GSR_HelenDahlke\\{model_name}\\Simulation\\Groundwater\\C2VSimFG_Groundwater1974'
        # NodeID   ;   Groundwater node number
        # PKH  ;   Hydraulic conductivity; [ft/day]
        # PS   ;   Specific storage; [1/L]
        # PN   ;   Specific yield; [L/L]
        # PV   ;   Aquitard vertical hydraulic conductivity; [ft/day]
        # PL   ;   Aquifer vertical hydraulic conductivity; [ft/day]

        # Make sure the import GIS data function has been ran
        if not hasattr(self, 'nodes_gdf'):
            self.import_GIS_data(projection=projection) # run the GIS data import

        # check if the path exists in pickled format
        if os.path.exists(aquiferParams_input_filePath + '.pkl'):
            print(f"Loading data from {aquiferParams_input_filePath + '.pkl'}")
            with open(aquiferParams_input_filePath + '.pkl', 'rb') as f:
                aquiferParams_input_df = pickle.load(f)
            
        else:
            nrows_skip = 4445
            nrows = 125161 - nrows_skip
            colNames = ['NodeID','PKH','PS','PN','PV','PL']
            
            ## WARNING: Really slow using text files
            aquiferParams_input_df = pd.read_fwf(aquiferParams_input_filePath + '.dat',
                                            skiprows=nrows_skip, 
                                            infer_nrows=nrows,
                                            nrows=nrows,
                                            names=colNames
                                        )
            # pickle the data
            with open(aquiferParams_input_filePath + '.pkl', 'wb') as f:
                pickle.dump(aquiferParams_input_df, f)
                print(f"Computed VGs saved to {aquiferParams_input_filePath + '.pkl'}")
            

        # forward fill the NodeID data
        aquiferParams_input_df.NodeID = aquiferParams_input_df.NodeID.ffill()

        # add lauers (1-4 repeated for each node)
        aquiferParams_input_df['Layer'] = aquiferParams_input_df.groupby('NodeID').cumcount() + 1

        # reset index to NodeID
        aquiferParams_input_df.index = aquiferParams_input_df.NodeID

        # create a new gdf with the node ID geometry and the aquifer parameters
        nodes_gdf = self.nodes_gdf.copy()
        nodes_gdf.index = nodes_gdf.NodeID # set the NodeID as the index
        
        # Georeference the aquifer parameters using the nodes_gdf
        aquiferParams_gdf = gpd.GeoDataFrame(aquiferParams_input_df, geometry=nodes_gdf.geometry)

        # Save the GeoDataFrame as a class attribute
        self.aquiferParams_gdf = aquiferParams_gdf

    def get_head_Data_HydOut_Method(self, nests):
        # First read the C2VSimFG_Groundwater1974 file to get the hydrograph IDs and locations
        C2VSim_GW_file_path = f'{self.C2VSim_model_dir}\\Simulation\\Groundwater\\C2VSimFG_Groundwater1974.dat'
        n_row_skip_SVSim_GW_file = 183
        nrows_use = 4215 - n_row_skip_SVSim_GW_file
        col_names = ['ID', 'HYDTYP', 'IOUTHL', 'X', 'Y', 'IOUTH', 'NAME']
        # ID    ;  Sequential hydrograph ID number (1 through NOUTH)
        # HYDTYP;  Hydrograph location type
        #            0 = hydrograph location is given as x-y coordinates
        #            1 =    "          "      "   "    " groundwater node number
        # IOUTHL;  Layer number
        #            * Enter 0 to print average head for all layers
        # X     ;  The x-coordinate of the hydrograph location; [L]
        #            * Leave blank if HYDTYP = 1
        # Y     ;  The y-coordinate of the hydrograph location; [L]
        #            * Leave blank if HYDTYP = 1
        # IOUTH ;  Groundwater node number
        #            * Leave blank if HYDTYP = 0
        # NAME  ;  Name of the hydrograph print location 
        #           In this case, Name is the well name with %layer_nubmer at the end (max. 30 characters)
        C2VSim_GW_HydID_df = pd.read_csv(C2VSim_GW_file_path, skiprows=n_row_skip_SVSim_GW_file, nrows=nrows_use, 
                                        sep='\\t', names=col_names, index_col=0, engine='python')
        # Now read the SVSim_GW_Hyd.out file to get the simulated head data at each hydrograph location
        C2VSim_GW_HydOut_file_path = f'{self.C2VSim_model_dir}\\Results\\C2VSimFG_GW_Hydrographs.out'
        n_row_skip_HydOut_file = 9
        C2VSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df = pd.read_csv(C2VSim_GW_HydOut_file_path, skiprows=n_row_skip_HydOut_file, sep='\\s+', header=None, index_col=None, engine='python')
        C2VSim_time_index = pd.to_datetime(C2VSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df[0].str.replace("_24:00", ""))
        C2VSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df = C2VSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df.drop(columns=0)
        C2VSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df = C2VSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df.transpose() # transpose to add the perf IDs as cols
        C2VSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df['StationID'] = C2VSim_GW_HydID_df.NAME.str.split('%').str[0] # Leave off the % and everything after it (layer numer)
        C2VSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df['Layer'] = C2VSim_GW_HydID_df.NAME.str.split('%').str[1] # Get the layer number
        C2VSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df = C2VSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df.transpose() # transpose back to have the dates as the index
        C2VSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df.columns = pd.MultiIndex.from_arrays([C2VSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df.loc['StationID'], # make StationID and Layer the multi-index header of the df
                                                                                    C2VSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df.loc['Layer']])
        C2VSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df = C2VSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df.drop(['StationID', 'Layer']) # drop the StationID and Layer rows
        C2VSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df.index = C2VSim_time_index # set index to C2VSim_time_index
        C2VSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df.index.name = 'Date' # set the name of the index
        C2VSim_GW_HydOut_head_ft_AMSL_df = C2VSim_GW_HydOut_head_ft_AMSL_SITE_CODE_df.copy()

        # Convert from SITE_CODE to STATION
        STATION_to_SITE_CODE_dict = nests.well_nest_station_df['SITE_CODE'] # Create a dict with SITE_CODE as index and STATION as value
        STATION_to_SITE_CODE_dict = {k.strip().upper(): v.strip().upper() for k, v in STATION_to_SITE_CODE_dict.items()}
        SITE_CODE_to_STATION_dict = {v: k for k, v in STATION_to_SITE_CODE_dict.items()}

        # Check overlap since SVSim has more stations in the hydo out data than we'll analyze at here (we'll only look at nests)
        overlap_columns = [col for col in C2VSim_GW_HydOut_head_ft_AMSL_df.columns if col[0] in SITE_CODE_to_STATION_dict.keys()]

        # # Debugging: Check the actual overlaps
        # print("Columns in SVSim data (SITE_CODES):", SVSim_GW_HydOut_head_ft_AMSL_df.columns.tolist())
        # print("Keys in SITE_CODE_to_STATION_dict (SITE_CODES):", list(SITE_CODE_to_STATION_dict.keys()))
        # print("Overlap:", overlap_columns)

        # Filter and rename columns based on overlap
        C2VSim_GW_HydOut_head_ft_AMSL_df = C2VSim_GW_HydOut_head_ft_AMSL_df[overlap_columns]

        # Rename the top level header from SITE_CODE to STATION
        C2VSim_GW_HydOut_head_ft_AMSL_df.columns = pd.MultiIndex.from_tuples([(SITE_CODE_to_STATION_dict[col[0]], col[1]) for col in C2VSim_GW_HydOut_head_ft_AMSL_df.columns])
                
        self.GW_HydOut_head_ft_AMSL_all_layers_df = C2VSim_GW_HydOut_head_ft_AMSL_df

        # convert to m
        self.GW_HydOut_head_m_AMSL_all_layers_df = C2VSim_GW_HydOut_head_ft_AMSL_df * 0.3048

    def get_stratigraphy(self):
        strat_file_path = f'c2vsimfg_version1.01\\PreProcessor\\C2VSimFG_Stratigraphy.dat'
        nrows_skip = 105
        header = ['NodeID', 'GSE', 'A1', 'L1', 'A2', 'L2', 'A3', 'L3', 'A4', 'L4']
        stratigraphy_df = pd.read_csv(strat_file_path, skiprows=nrows_skip, sep='\\s+', names=header, index_col=0, engine='python')
        stratigraphy_gdf = gpd.GeoDataFrame(stratigraphy_df, geometry=self.nodes_gdf.geometry)

        layer_mid_elevation = pd.DataFrame()
        layer_top_elevation = pd.DataFrame()
        layer_mid_elevation['GSE'] = stratigraphy_gdf['GSE']
        layer_mid_elevation['L1_mid_elev_ft_AMSL'] = stratigraphy_gdf['GSE'] - stratigraphy_gdf['L1'].divide(2)
        layer_top_elevation['L1_top_elev_ft_AMSL'] = stratigraphy_gdf['GSE']
        for i in range(2, 5):
            layer_top_elevation[f'L{i}_top_elev_ft_AMSL'] = layer_top_elevation[f'L{i-1}_top_elev_ft_AMSL'] - stratigraphy_gdf[f'L{i-1}']
            layer_mid_elevation[f'L{i}_mid_elev_ft_AMSL'] = layer_mid_elevation[f'L{i-1}_mid_elev_ft_AMSL'] - stratigraphy_gdf[f'L{i-1}'].divide(2) - stratigraphy_gdf[f'L{i}'].divide(2)
        layer_mid_elevation_gdf = gpd.GeoDataFrame(layer_mid_elevation, geometry=stratigraphy_gdf.geometry)  
        layer_top_elevation_gdf = gpd.GeoDataFrame(layer_top_elevation, geometry=stratigraphy_gdf.geometry)
        self.stratigraphy_gdf = stratigraphy_gdf
        self.layer_mid_elevation_gdf = layer_mid_elevation_gdf
        self.layer_top_elevation_gdf = layer_top_elevation_gdf

    def import_head_all_nodes(self):
        C2VSim_model_name = self.C2VSim_model_dir
        headAll_input_filePath = os.path.join(C2VSim_model_name, 'Results','C2VSimFG_GW_HeadAll')
        pickle_file = headAll_input_filePath + '.pkl'

        if os.path.exists(pickle_file):
            # Load the DataFrame from the pickle file
            with open(pickle_file, 'rb') as file:
                headAll_input_df = pickle.load(file)
        else:
            # Import head data from the text file
            nrows_skip = 5
            headAll_input_df = pd.read_fwf(headAll_input_filePath+'.out', skiprows=nrows_skip, infer_nrows=2027)
            
            # Save the DataFrame to a pickle file for later
            with open(pickle_file, 'wb') as file:
                pickle.dump(headAll_input_df, file)

        # Clean head data by gathering into a DataFrame
        headIndex = headAll_input_df['*        TIME'].ffill().values
        headAll_df = pd.DataFrame(headAll_input_df.values[:,1:].astype('float'),
                                index=pd.to_datetime(headIndex, format='%m/%d/%Y_24:00'),
                                columns=np.array(range(1,30180))
                                )
        C2VSim_headAll_m_AMSL_df = headAll_df * 0.3048

        # assuming input file lists aquifer layers in order, this line lables the four aquifer layers
        C2VSim_headAll_m_AMSL_df['aquiferLayer'] = np.tile(np.array(range(1, 5)),int(len(headAll_df.index)/4))

        # Save the head data as an attribute
        self.headAll_m_AMSL_df = C2VSim_headAll_m_AMSL_df

    def compute_VGs_for_all_nodes(self):
        # Check if there's the head data for all nodes
        if not hasattr(self, 'headAll_m_AMSL_df'):
            self.import_head_all_nodes()

        # Check for stratigraphy data
        if not hasattr(self, 'layer_top_elevation_gdf'):
            self.get_stratigraphy()

        headAll_m_AMSL_df = self.headAll_m_AMSL_df
        layer_top_elevation_gdf = self.layer_top_elevation_gdf

        # subract the L4 mid elev from the L1 mid elev
        layer_top_elevation_gdf['L1_L4_diff_ft'] = layer_top_elevation_gdf['L1_top_elev_ft_AMSL'] - layer_top_elevation_gdf['L4_top_elev_ft_AMSL']
        layer_top_elevation_gdf['L1_L4_diff_m'] = layer_top_elevation_gdf['L1_L4_diff_ft'] * 0.3048

        dz_m = layer_top_elevation_gdf.L1_L4_diff_m

        head_top_lay_m_AMSL = headAll_m_AMSL_df.where(headAll_m_AMSL_df.aquiferLayer==1).dropna(how='all').drop(columns='aquiferLayer').transpose()
        head_bot_lay_m_AMSL = headAll_m_AMSL_df.where(headAll_m_AMSL_df.aquiferLayer==4).dropna(how='all').drop(columns='aquiferLayer').transpose()
        head_diff_m = head_top_lay_m_AMSL.subtract(head_bot_lay_m_AMSL)
        VG_df = head_diff_m.divide(dz_m, axis=0)

        # rewrite col names as month day
        VG_df.columns = [x.strftime('%Y_%m') for x in VG_df.columns]

        VG_L1_L4_nodes_gdf = gpd.GeoDataFrame(data=VG_df, geometry=layer_top_elevation_gdf.geometry)

        # Save the VG GeoDataFrame as an attribute
        self.VG_nodes_gdf = VG_L1_L4_nodes_gdf

        # save the shallow water table data as a gdf
        self.head_top_lay_m_AMSL_gdf = gpd.GeoDataFrame(data=head_top_lay_m_AMSL, geometry=layer_top_elevation_gdf.geometry)

    def aquifer_params_avg(self):
        # check if the aquiferParams_gdf are in the class
        if not hasattr(self, 'aquiferParams_gdf'):
            self.import_aquifer_params()

        # get aquifer params gdf
        aquiferParams_gdf= self.aquiferParams_gdf.copy()

        # Reshape the dataframe from wide to long format for the aquifer thickness (L1, L2, L3, L4)
        strat_df_long = pd.melt(
            self.stratigraphy_gdf.reset_index(),            # the dataframe to unpivot
            id_vars=['NodeID', 'GSE', 'geometry'],         # columns to keep the same for each row
            value_vars=['L1', 'L2', 'L3', 'L4'],              # columns to unpivot (the layer thicknesses)
            var_name='Layer',                                # name for the new column that will hold the layer IDs
            value_name='Aquifer_Thickness'                   # name for the new column that will hold the thickness values
        )

        # Optionally, if you want the layer number to be numeric instead of a string like "L1":
        strat_df_long['Layer'] = strat_df_long['Layer'].str.extract('(\\d+)').astype(int)
        # index by nodeID and layer
        strat_df_long = strat_df_long.set_index(['NodeID', 'Layer'])
        aquiferParams_gdf = aquiferParams_gdf.set_index(['NodeID', 'Layer'])

        # add PKH and PL to strat_df_long
        strat_df_long = strat_df_long.join(aquiferParams_gdf[['PKH', 'PL']])

        # convert everything to m from ft
        strat_df_long['Aquifer_Thickness_m'] = strat_df_long['Aquifer_Thickness']*0.3048
        strat_df_long['PKH_m_day'] = strat_df_long['PKH']*0.3048
        strat_df_long['PL_m_day'] = strat_df_long['PL']*0.3048

        # get the aquifer thickness weighted vertical average of PKH -- arithmetically
        # group by nodeID, then for each node, get the weighted average of PKH
        # weighted average is the sum of the product of PKH and thickness divided by the sum of the thickness
        strat_df_long = strat_df_long.reset_index().sort_values(by=['NodeID', 'Layer'])
        # create an aquifer params gdf with geometry from C2VSim.stratigraphy_gdf (nodes aren't repeated by layers)
        avg_aquiferParams_gdf = gpd.GeoDataFrame(geometry=self.stratigraphy_gdf['geometry'])
        # group by nodeID, summing to get total aquifer thickness
        avg_aquiferParams_gdf['total_thickness_m'] = strat_df_long.groupby('NodeID')['Aquifer_Thickness_m'].sum()
        # get the weighted sum of PKH at each node using groupby
        strat_df_long['weighted_sum_PKH'] = strat_df_long['PKH_m_day']*strat_df_long['Aquifer_Thickness_m']
        strat_df_long['inverse_weighted_sum_PL'] = strat_df_long['Aquifer_Thickness_m']/strat_df_long['PL_m_day']

        # sum the weighted PKH and inverse weighted PL over layers and divide by the total aquifer thickness, save to aquiferParams_gdf
        avg_aquiferParams_gdf['arith_avg_PKH_m_day'] = strat_df_long.groupby('NodeID')['weighted_sum_PKH'].sum()/avg_aquiferParams_gdf['total_thickness_m']
        avg_aquiferParams_gdf['harm_avg_PL_m_day'] = avg_aquiferParams_gdf['total_thickness_m']/strat_df_long.groupby('NodeID')['inverse_weighted_sum_PL'].sum()
        avg_aquiferParams_gdf['vert_anisotropy'] = avg_aquiferParams_gdf['arith_avg_PKH_m_day']/avg_aquiferParams_gdf['harm_avg_PL_m_day']

        # save to C2VSim class
        self.avg_aquiferParams_gdf = avg_aquiferParams_gdf
        return

    def interpolate_stratigraphy_at_nests(self, nests):
        nests_gdf = nests.gdf.copy()
        nests_gdf = nests_gdf.clip(self.subregions_gdf)
        layer_mid_elevation_gdf = self.layer_mid_elevation_gdf.dropna(subset=['geometry'])
        layer_top_elevation_gdf = self.layer_top_elevation_gdf.dropna(subset=['geometry'])

        # Extract coordinates of well nests and nodes from geometries
        nests_coords = np.column_stack((nests_gdf.geometry.x, nests_gdf.geometry.y))
        nodes_coords = np.column_stack((layer_mid_elevation_gdf.geometry.x, layer_mid_elevation_gdf.geometry.y))

        # Identify layer columns to interpolate (e.g., 'L1_mid_elev_ft_AMSL', 'L2_mid_elev_ft_AMSL', etc.)
        layer_columns_mids = [
            col for col in layer_mid_elevation_gdf.columns
            if col.startswith('L') and col.endswith('_mid_elev_ft_AMSL') or col.startswith('GSE')]

        # Prepare a DataFrame to store interpolated values, indexed by station
        interpolated_layer_midpoint_df = pd.DataFrame(index=nests_gdf.index)

        # Loop over each layer and perform interpolation
        for layer_col in layer_columns_mids:
            # Extract the values to interpolate
            values = layer_mid_elevation_gdf[layer_col].values
            
            # Perform linear interpolation
            interpolated_values = griddata(nodes_coords, values, nests_coords, method='linear')
            
            # Since all nests are within the model domain, we assume no NaNs are present
            # Add the interpolated values to the DataFrame
            interpolated_layer_midpoint_df[layer_col] = interpolated_values

        # Identify layer columns to interpolate (e.g., 'L1_top_elev_ft_AMSL', 'L2_top_elev_ft_AMSL', etc.)
        layer_columns_tops = [
            col for col in layer_top_elevation_gdf.columns
            if col.startswith('L') and col.endswith('_top_elev_ft_AMSL') or col.startswith('GSE')]
        
        # Prepare the DataFrame to store interpolated values, indexed by station
        interpolated_layer_top_df = pd.DataFrame(index=nests_gdf.index)

        # Loop over each layer and perform interpolation
        for layer_col in layer_columns_tops:
            # Extract the values to interpolate
            values = layer_top_elevation_gdf[layer_col].values
            
            # Perform linear interpolation
            interpolated_values = griddata(nodes_coords, values, nests_coords, method='linear')
            
            # Since all nests are within the model domain, we assume no NaNs are present
            # Add the interpolated values to the DataFrame
            interpolated_layer_top_df[layer_col] = interpolated_values

        # save the interpolated values as attributes
        self.interpolated_layer_midpoint_ft_AMSL_df = interpolated_layer_midpoint_df
        self.interpolated_layer_top_ft_AMSL_df = interpolated_layer_top_df

    def get_model_layer_for_each_perf(self, nests):
        nests_gdf = nests.gdf.copy()
        interpolated_layer_midpoint_ft_AMSL_df = self.interpolated_layer_midpoint_ft_AMSL_df
        interpolated_layer_top_ft_AMSL_df = self.interpolated_layer_top_ft_AMSL_df
        interpolated_layer_midpoint_ft_AMSL_df['Nest_SCREEN_MID_ELE_FT'] = nests_gdf['SCREEN_MID_ELE_FT']
        closest_layer_to_station_df = pd.DataFrame(interpolated_layer_midpoint_ft_AMSL_df.subtract(interpolated_layer_midpoint_ft_AMSL_df['Nest_SCREEN_MID_ELE_FT'], axis=0).drop('Nest_SCREEN_MID_ELE_FT', axis=1).abs().idxmin(axis=1),
                                                columns=['closest_layer_to_station'])
        # get the interpolated layer midpoint from the interpolated_layer_midpoint_ft_AMSL_df and the column name from the closest_layer_to_station

        # if the closest layer to station is GSE, then set the closest layer to L1_mid_elev_ft_AMSL
        closest_layer_to_station_df['closest_layer_to_station'] = closest_layer_to_station_df['closest_layer_to_station'].str.replace('GSE', 'L1_mid_elev_ft_AMSL')

        # Retrieve the midpoint elevation for the closest layer
        closest_layer_to_station_df['midpoint_elevation_ft_AMSL'] = closest_layer_to_station_df.apply(
            lambda row: interpolated_layer_midpoint_ft_AMSL_df.at[row.name, row['closest_layer_to_station']],
            axis=1
        )
        closest_layer_to_station_df['midpoint_elevation_m_AMSL'] = closest_layer_to_station_df['midpoint_elevation_ft_AMSL'] * 0.3048

        # Retrieve top elevation for the closest layer
        # first create a new column called closest_layer_to_station_top_ele (same as closest_layer_to_station but with _top_ instead of _mid_)
        closest_layer_to_station_df['closest_layer_to_station_top_ele'] = closest_layer_to_station_df['closest_layer_to_station'].str.replace('_mid_', '_top_')
        closest_layer_to_station_df['top_elevation_ft_AMSL'] = closest_layer_to_station_df.apply(
            lambda row: interpolated_layer_top_ft_AMSL_df.at[row.name, row['closest_layer_to_station_top_ele']],
            axis=1
        )
        closest_layer_to_station_df['top_elevation_m_AMSL'] = (
            closest_layer_to_station_df['top_elevation_ft_AMSL'] * 0.3048
        )

        closest_layer_to_station_df.closest_layer_to_station = closest_layer_to_station_df.closest_layer_to_station.str.split('_').str[0]
        # add the well nest name as a column to the df
        closest_layer_to_station_df['well_nest_name'] = nests_gdf['WELL_NEST_NAME']
        self.closest_layer_to_station_df = closest_layer_to_station_df

        # if there is the nearest node gdf
        if hasattr(self, 'nearest_nodes_gdf'):
            # add the closest layer to the nearest node gdf
            self.nearest_nodes_gdf['closest_layer_to_station'] = self.closest_layer_to_station_df['closest_layer_to_station']

    def format_HydOut_head_df(self):
        '''Format the HydOut_head_df to have the same format as the nests.head_df
            Initially HydOut_head_df is provided as a multi-index dataframe with
            the first index being the well name and the second index being the
            layer number. This function will flatten the dataframe to have the
            value of the head for the layer closest to the perf zone only.
            Index: time
            Columns: well names
            Values: head for the layer closest to the perf zone in m AMSL
        '''
        # Check if the closest_layer_to_station_df has been computed and the head data import
        if not hasattr(self, 'closest_layer_to_station_df') or not hasattr(self, 'GW_HydOut_head_m_AMSL_all_layers_df'):
            print("Please run 'get_model_layer_for_each_perf(nests)' and 'get_head_Data_HydOut_Method(nests)' methods first.")
            return
        head_m_AMSL_all_layers_df = self.GW_HydOut_head_m_AMSL_all_layers_df
        closest_layer_to_station_df = self.closest_layer_to_station_df
        closest_layer_to_station_df['closest_lay_num'] = closest_layer_to_station_df.closest_layer_to_station.str.split('L').str[1].astype(int)
        head_m_AMSL_closest_layer_dict = {}
        for well in head_m_AMSL_all_layers_df.columns.get_level_values(0).unique():
            lay_num = str(closest_layer_to_station_df.loc[well, 'closest_lay_num'])
            head_m_AMSL_closest_layer_dict[well] = head_m_AMSL_all_layers_df[well][lay_num]

        # Get the layer number closest to the perf zone
        self.head_GW_HydOut_m_AMSL_df = pd.DataFrame(head_m_AMSL_closest_layer_dict)
        self.head_m_AMSL_df = pd.DataFrame(head_m_AMSL_closest_layer_dict)

    def create_label_dicts(self, VG_df):
        """
        Create dictionaries mapping head and VG column headers to human-readable labels
        for all well nests in SVSim data.

        Parameters
        ----------
        VG_df : pd.DataFrame
            DataFrame of VG time series with columns as VG identifiers in the format:
            well_nest_name-top_perf_IDto_bottom_perf_ID or well_nest_name-ToptoBottom.
        closest_layer_to_station_df : pd.DataFrame
            Must have 'STATION', 'WELL_NEST_NAME', 'closest_layer_to_station', and 'midpoint_elevation_m_AMSL'.

        Returns
        -------
        head_label_dict : dict
            Dictionary mapping STATION IDs (columns in head_m_AMSL_df) to human-readable labels.
        VG_label_dict : dict
            Dictionary mapping VG column identifiers (columns in VG_df) to human-readable labels.
        """
        # Get the closest layer to each station
        closest_layer_to_station_df = self.closest_layer_to_station_df

        # Initialize dictionaries
        head_label_dict = {}
        VG_label_dict = {}

        # Iterate over each well nest
        for well_nest_name in closest_layer_to_station_df['well_nest_name'].unique():
            head_label_dict_nest = {}
            VG_label_dict_nest = {}
            # Subset the stations for this well nest
            nest_wells = closest_layer_to_station_df[closest_layer_to_station_df['well_nest_name'] == well_nest_name]

            # Sort by depth: shallowest (highest elevation) to deepest (lowest elevation)
            nest_wells = nest_wells.sort_values('midpoint_elevation_m_AMSL', ascending=False).reset_index()
            stations_in_nest = nest_wells['STATION'].tolist()

            # Create head labels for each station
            # Format: "L{layer_num} ({elevation_m} m AMSL)"
            for station in stations_in_nest:
                mid_elev_m = nest_wells.loc[nest_wells['STATION'] == station, 'midpoint_elevation_m_AMSL'].values[0]
                layer_str = nest_wells.loc[nest_wells['STATION'] == station, 'closest_layer_to_station'].values[0]
                layer_num = layer_str.lstrip('L')
                label = f"L{layer_num} ({mid_elev_m:.0f} m AMSL)"
                head_label_dict_nest[station] = label
            head_label_dict[well_nest_name] = head_label_dict_nest

            # Create VG labels
            # Identify VG columns for this well nest
            VG_cols = [col for col in VG_df.columns if col.startswith(f'{well_nest_name}_')]

            for col in VG_cols:
                # Remove the well nest name from the column
                label_part = col.split(f'{well_nest_name}_')[1]

                if label_part == 'Top_to_Bottom':
                    VG_label = 'Top-to-Bottom'
                else:
                    # Compare the shallowest and deepest station
                    shallow_station = label_part.split('_to_')[0]
                    shallow_mid_elev_m = nest_wells.loc[nest_wells['STATION'] == shallow_station, 'midpoint_elevation_m_AMSL'].values[0]
                    shallow_lay_num = nest_wells.loc[nest_wells['STATION'] == shallow_station, 'closest_layer_to_station'].values[0]

                    deep_station = label_part.split('_to_')[1]
                    deep_mid_elev_m = nest_wells.loc[nest_wells['STATION'] == deep_station, 'midpoint_elevation_m_AMSL'].values[0]
                    deep_lay_num = nest_wells.loc[nest_wells['STATION'] == deep_station, 'closest_layer_to_station'].values[0]

                    # Make the label, format: "L{shallow_layer_num} to L{deep_layer_num} ({shallow_elev} to {deep_elev} m AMSL)"
                    VG_label = f"{shallow_lay_num} to {deep_lay_num} ({shallow_mid_elev_m:.0f} to {deep_mid_elev_m:.0f} m AMSL)"

                VG_label_dict_nest[col] = VG_label
            VG_label_dict[well_nest_name] = VG_label_dict_nest
        
        # Save dicts as attributes
        self.head_label_dict = head_label_dict
        self.VG_label_dict = VG_label_dict

    def compute_VGs_method_specific(self, nests, projection, head_extract_method='hyd_out'):
        if head_extract_method == 'hyd_out':
            self.get_head_Data_HydOut_Method(nests)
        elif head_extract_method == 'nearest_node':
            print("Specified method to extract head from this model is not implemented yet.")
            return
        else:
            print("FATAL ERROR: Specified method to extreact head from this model not recognized.")
            return
        
        # Run the methods to prepare the data
        self.import_GIS_data(projection=projection)
        self.get_stratigraphy()
        self.interpolate_stratigraphy_at_nests(nests)
        self.get_model_layer_for_each_perf(nests)

        # If using the hyd_out method, format the head data
        if head_extract_method == 'hyd_out':
            self.format_HydOut_head_df()
            head_df = self.head_GW_HydOut_m_AMSL_df

        # get the layer info data with the layer midpoints closest to the perfs
        info_df = self.closest_layer_to_station_df.reset_index() # reset the index to get the station IDs as a column
        # get a list of unique well nests
        self.well_nest_names = info_df['well_nest_name'].unique()

        # Initialize a list to store the VGs computed for each column
        VG_data_list = []
        VG_cols = []

        # Group stations by their well nest
        for well_nest, group in info_df.groupby('well_nest_name'):
            # Sort by elevation from shallowest to deepest
            group = group.sort_values('top_elevation_m_AMSL', ascending=False)
            stations = group['STATION'].tolist()
            elevations = group['top_elevation_m_AMSL'].values

            # Figure out overlapping stations in both the head DataFrame and info dict
            stations = [s for s in stations if s in head_df.columns]
            # Extract the head subset for these stations
            head_sub = head_df[stations]

            # Compute VG between adjacent pairs
            for i in range(len(stations) - 1):
                top_station = stations[i]
                bottom_station = stations[i+1]
                top_elev = elevations[i]
                bottom_elev = elevations[i+1]
                if top_elev > bottom_elev:
                    head_diff = head_sub[top_station] - head_sub[bottom_station]
                    elev_diff = top_elev - bottom_elev
                    elev_diff = np.nan if elev_diff == 0 else elev_diff

                    VG_series = head_diff / elev_diff
                    col_name = f"{well_nest}_{top_station}_to_{bottom_station}"

                    VG_data_list.append(VG_series)
                    VG_cols.append(col_name)
                else:
                    # Top station is not above the bottom station, so skip this pair
                    pass

            # If more than two stations, compute top-to-bottom VG
            if len(stations) > 2:
                top_station = stations[0]
                bottom_station = stations[-1]
                top_elev = elevations[0]
                bottom_elev = elevations[-1]

                head_diff = head_sub[top_station] - head_sub[bottom_station]
                elev_diff = top_elev - bottom_elev

                # Replace 0 with nan to avoid division by zero
                elev_diff = np.nan if elev_diff == 0 else elev_diff

                VG_series = head_diff / elev_diff
                col_name = f"{well_nest}_Top_to_Bottom"

                VG_data_list.append(VG_series)
                VG_cols.append(col_name)

        # Combine all VG Series into a DataFrame
        VG_df = pd.concat(VG_data_list, axis=1)
        VG_df.columns = VG_cols

        # Drop any column that is all zeros
        VG_df = VG_df.loc[:, (VG_df != 0).any(axis=0)]

        # Save the VG DataFrame as an attribute
        if head_extract_method == 'hyd_out':
            self.VG_HydOut_df = VG_df
            self.VG_df = VG_df
            # Create label dicts for plotting
            self.create_label_dicts(VG_df)
        else:
            print("FATAL ERROR: Specified method to extreact head from this model not recognized.")
            return

    def plot_head_and_VG_timeseries_at_nest(self, well_nest_name, head_extract_method='hyd_out', save_path=None, axes=None):
        # Get all the data and labels
        head_label_dict_station = self.head_label_dict[well_nest_name]
        VG_label_dict_station = self.VG_label_dict[well_nest_name]
        if head_extract_method == 'hyd_out':
            head_m = self.head_GW_HydOut_m_AMSL_df[head_label_dict_station.keys()]
            VG = self.VG_HydOut_df[VG_label_dict_station.keys()]

        # Rename cols with the labels
        head_m = head_m.rename(columns=head_label_dict_station)
        VG = VG.rename(columns=VG_label_dict_station)

        # VG only has two cols and one is Top-to-Bottom, drop the Top-to-Bottom col
        if VG.shape[1] == 2:
            if 'Top-to-Bottom' in VG.columns:
                VG = VG.drop(columns='Top-to-Bottom') # If there is only one VG timeseries, no need for the top-to-bottom

        # If column names are repeated, drop the second occurrence
        # This can happen if two well perfs best match with the same model layer
        head_m = head_m.loc[:, ~head_m.columns.duplicated()]
        if axes is None:
            # Create figure with two subplots
            fig, axes = plt.subplots(1, 2, figsize=(18, 6))
            fig.suptitle(f'{well_nest_name} - C2VSim Simulated Data (Head Extraction Method: {head_extract_method})', fontsize=16)

        # Plot head
        plot_well_nest_lines(head_m, axes[0])
        axes[0].set_title('C2VSim Simulated Head')
        axes[0].set_ylabel('Simulated Head (m AMSL)')
        axes[0].legend(title='Layer Number & Midpoint', fontsize=10)

        # Plot VG
        plot_well_nest_lines(VG, axes[1])
        axes[1].set_title('C2VSim Simulated Vertical Gradient')
        axes[1].set_ylabel('Simulated VG')
        axes[1].legend(title='VG Depth Range (Layer Numbers & Midpoints)', fontsize=10)

        # add gridlines
        axes[0].grid(True)
        axes[1].grid(True)

        if not VG.dropna(axis=0, how='all').empty:
            min_year = VG.dropna(axis=0, how='all').index.min().year - 1
            max_year = VG.dropna(axis=0, how='all').index.max().year
            # Set the x-axis limits to the min and max years
            axes[0].set_xlim(pd.Timestamp(f'{min_year}-01-01'), pd.Timestamp(f'{max_year}-12-31'))
            axes[1].set_xlim(pd.Timestamp(f'{min_year}-01-01'), pd.Timestamp(f'{max_year}-12-31'))

        if save_path:
            plt.tight_layout()
            save_fig_png_pdf(plt.gcf(), os.path.join(save_path, f'{well_nest_name}_C2VSim'))

        if axes is None:
            # Adjust layout
            plt.tight_layout()
            plt.show()

    def plot_all_well_nests(self, head_extract_method='hyd_out', save_path=None):
        """
        Plot simulated head and VG time series for all well nests.
        """
        # Create a directory for saving plots
        if save_path:
            Path(save_path).mkdir(parents=True, exist_ok=True)

        # Loop over each well nest
        for well_nest in self.well_nest_names:
            try:
                self.plot_head_and_VG_timeseries_at_nest(well_nest, head_extract_method, save_path)
            except Exception as e:
                print(f'Error plotting {well_nest}: {e}')

class ClassyCompare:
    def __init__(self, nests, CVHM2, C2VSim, SVSim):
        # Currently the code assumes you have ran the obs and all three model instances before you init compare class
        self.nests = nests
        self.C2VSim = C2VSim
        self.SVSim = SVSim
        self.CVHM2 = CVHM2
        self.attribute_class_list = [self.nests, self.CVHM2, self.C2VSim, self.SVSim] # list of the attribute classes to loop through

        pass

    def get_shallow_deep_head_and_top_bot_VG(self):
        attribute_class_list = self.attribute_class_list # list of the attribute classes to loop through
        well_nest_station_df = self.nests.well_nest_station_df # get the well nest station df from obs nest data

        # First create dicts that store the shallow/deep perf for each well nest (nests are keys) in the observed nests object
        shallow_nest_to_perfs_dict = {}
        deep_nest_to_perfs_dict = {}
        for well_nest, station_list in well_nest_station_df.groupby('WELL_NEST_NAME'):
            shallow_perf_idx = station_list['SCREEN_MID_ELE_FT'].idxmax()
            deep_perf_idx = station_list['SCREEN_MID_ELE_FT'].idxmin()
            shallow_nest_to_perfs_dict[shallow_perf_idx] = well_nest
            deep_nest_to_perfs_dict[deep_perf_idx] = well_nest

        shallow_nest_perfs_list = list(shallow_nest_to_perfs_dict.keys())
        deep_nest_perfs_list = list(deep_nest_to_perfs_dict.keys())

        for att_class in attribute_class_list:
            head_m_df = att_class.head_m_AMSL_df # get the heads in m AMSL
            VG_df = att_class.VG_df # get the VGs

            shallow_perf_overlap_list = [x for x in shallow_nest_perfs_list if x in head_m_df.columns]
            deep_perf_overlap_list = [x for x in deep_nest_perfs_list if x in head_m_df.columns]

            shallow_head_m_df = head_m_df[shallow_perf_overlap_list]
            deep_head_m_df = head_m_df[deep_perf_overlap_list]

            # rename the cols to the well nest names
            shallow_head_m_df.columns = [shallow_nest_to_perfs_dict[x] for x in shallow_head_m_df.columns]
            deep_head_m_df.columns = [deep_nest_to_perfs_dict[x] for x in deep_head_m_df.columns]

            # Get the VGs that correspond to the top-to-bottom computation
            VG_top_bot_df = VG_df[[x for x in VG_df.columns if 'Top_to_Bottom' in x]]
            VG_top_bot_df.columns = [x.replace('_Top_to_Bottom', '') for x in VG_top_bot_df.columns]

            # Save everything as an attribute
            att_class.shallow_head_m_AMSL_df = shallow_head_m_df
            att_class.deep_head_m_AMSL_df = deep_head_m_df
            att_class.VG_top_bot_df = VG_top_bot_df

    def compute_head_VG_stats(self):
        nests = self.nests
        SVSim = self.SVSim
        CVHM2 = self.CVHM2
        attribute_class_list = self.attribute_class_list
        months_to_seasons_dict = {'wet_season': [10, 11, 12, 1, 2, 3],
                                'dry_season': [4, 5, 6, 7, 8, 9]}
        
        nests.well_nest_station_df['num_screens'] = nests.well_nest_station_df.groupby('WELL_NEST_NAME')['WELL_NEST_NAME'].transform('count')
        nests.well_nest_station_df['SCREEN_LENGTH_FT'] =  nests.well_nest_station_df['SCREEN_TOP_ELE_FT'] - nests.well_nest_station_df['SCREEN_BOT_ELE_FT']

        for att_class in attribute_class_list: # for each instance of the attribute class
            metrics_dict = {} # dictionary to store the metrics for each well nest within and attribute class
            for well_nest in nests.VG_top_bot_df.columns: # for each well nest
                if well_nest in att_class.shallow_head_m_AMSL_df: # if the well nest is in the attribute class
                    # First get basic info about the top and bottom screen elevations
                    top_perf_ele_ft =  nests.well_nest_station_df[nests.well_nest_station_df['WELL_NEST_NAME']==well_nest].SCREEN_MID_ELE_FT.max()
                    top_perf_ele_m = top_perf_ele_ft * 0.3048

                    bottom_perf_ele_ft =  nests.well_nest_station_df[nests.well_nest_station_df['WELL_NEST_NAME']==well_nest].SCREEN_MID_ELE_FT.min()
                    bottom_perf_ele_m = bottom_perf_ele_ft * 0.3048

                    if att_class == nests:
                        # Average length of the perfs in meters
                        avg_perf_length_m = nests.well_nest_station_df[nests.well_nest_station_df['WELL_NEST_NAME']==well_nest].SCREEN_LENGTH_FT.mean() * 0.3048

                        # Number of screens at each well nest
                        num_perfs = int(nests.well_nest_station_df[nests.well_nest_station_df['WELL_NEST_NAME']==well_nest].num_screens.values[0])
                        
                    else:
                        num_perfs = np.nan
                        avg_perf_length_m = np.nan

                    # Get the head and VG data for the well nest
                    shallow_head = att_class.shallow_head_m_AMSL_df[well_nest].copy() # get the shallow head
                    deep_head = att_class.deep_head_m_AMSL_df[well_nest].copy() # get the deep head
                    top_bot_VG = att_class.VG_top_bot_df[well_nest].copy() # get the top VG

                    try:
                        all_VGs = att_class.VG_df[[col for col in nests.VG_df.columns if well_nest in col]].dropna(how='all')
                    except:
                        all_VGs = pd.DataFrame()

                    # Compute the metrics at each well nest within each attribute class
                    ## Time of record info
                    earliest_date = top_bot_VG.dropna().index.min()
                    latest_date = top_bot_VG.dropna().index.max()
                    time_of_record_days = latest_date - earliest_date
                    time_of_record_years = time_of_record_days.days/(365)

                    # If attribute class is simulated data, figure out the observed earliest and latest dates and clip sim data to match
                    if att_class != nests:
                        # Get the earliest and latest dates from the observed shallow head data
                        earliest_obs_date = nests.VG_top_bot_df[well_nest].copy().dropna().index.min()
                        latest_obs_date = nests.VG_top_bot_df[well_nest].copy().dropna().index.max()

                        # Clip the sim data to the observed dates
                        top_bot_VG = top_bot_VG[top_bot_VG.index >= earliest_obs_date]
                        top_bot_VG = top_bot_VG[top_bot_VG.index <= latest_obs_date]
                        shallow_head = shallow_head[shallow_head.index >= earliest_obs_date]
                        shallow_head = shallow_head[shallow_head.index <= latest_obs_date]
                        deep_head = deep_head[deep_head.index >= earliest_obs_date]
                        deep_head = deep_head[deep_head.index <= latest_obs_date]
                        # all_VGs = all_VGs[all_VGs.index >= earliest_obs_date]
                        # all_VGs = all_VGs[all_VGs.index <= latest_obs_date]

                    ## Mean values
                    mean_shallow_head_m = shallow_head.mean()
                    mean_deep_head_m = deep_head.mean()
                    mean_top_bot_VG = top_bot_VG.mean()

                    ## Min and max values
                    min_shallow_head_m = shallow_head.min()
                    min_deep_head_m = deep_head.min()
                    min_top_bot_VG = top_bot_VG.min()
                    min_all_VG = all_VGs.min().min()

                    max_shallow_head_m = shallow_head.max()
                    max_deep_head_m = deep_head.max()
                    max_top_bot_VG = top_bot_VG.max()
                    max_all_VG = all_VGs.max().max()

                    range_top_bot_VG = max_top_bot_VG - min_top_bot_VG

                    all_VGs = all_VGs.iloc[:, :-1].stack().reset_index(drop=True)
                    VG_all_data_10th = all_VGs.quantile(0.10)
                    VG_all_data_90th = all_VGs.quantile(0.90)

                    ## Variance
                    var_shallow_head_m = shallow_head.var()
                    var_deep_head_m = deep_head.var()
                    var_top_bot_VG = top_bot_VG.var()

                    ## Correlation between shallow and deep head
                    corr_shallow_deep_head = shallow_head.corr(deep_head)

                    ## Min pairwise correlations between layers for a given well nest
                    # get the stations in the well nest
                    VG_cols = att_class.VG_df.columns
                    VG_cols = [x for x in VG_cols if well_nest in x]
                    VG_corr_df = att_class.VG_df[VG_cols].corr() # get the correlation matrix
                    min_pairwise_corr = VG_corr_df.min().min()
                    if min_pairwise_corr == 1: # probably computed between the ssme layers but different perf names
                        min_pairwise_corr = np.nan

                    # Drop NaNs for each series for trend testing
                    top_bot_VG = top_bot_VG.dropna()
                    shallow_head = shallow_head.dropna()
                    deep_head = deep_head.dropna()

                    # Initialize default values
                    VG_trend_slope, VG_trend_direction, VG_trend_p = np.nan, "insufficient data", np.nan
                    shallow_head_trend_slope, shallow_head_trend_direction, shallow_head_trend_p = np.nan, "insufficient data", np.nan
                    deep_head_trend_slope, deep_head_trend_direction, deep_head_trend_p = np.nan, "insufficient data", np.nan
                    obs_VG_trend_slope, obs_VG_trend_direction, obs_VG_trend_p = np.nan, "insufficient data", np.nan
                    obs_shallow_head_trend_slope, obs_shallow_head_trend_direction, obs_shallow_head_trend_p = np.nan, "insufficient data", np.nan
                    obs_deep_head_trend_slope, obs_deep_head_trend_direction, obs_deep_head_trend_p = np.nan, "insufficient data", np.nan

                    # VG trend test
                    if top_bot_VG.size > 3 and (top_bot_VG.index[-1] - top_bot_VG.index[0]) >= pd.Timedelta(days=365*3): # at least 3 data points spanning at least 3 years of data
                        VG_mk_test = safe_mk_test(top_bot_VG, f'{well_nest} VG')
                        VG_trend_slope = VG_mk_test.slope if VG_mk_test else np.nan
                        VG_trend_direction = VG_mk_test.trend if VG_mk_test else "insufficient data"
                        VG_trend_p = VG_mk_test.p if VG_mk_test else np.nan

                    # Shallow head trend test
                    if shallow_head.size > 3 and (shallow_head.index[-1] - shallow_head.index[0]) >= pd.Timedelta(days=365*3):
                        shallow_head_mk_test = safe_mk_test(shallow_head, f'{well_nest} Shallow Head')
                        shallow_head_trend_slope = shallow_head_mk_test.slope if shallow_head_mk_test else np.nan
                        shallow_head_trend_direction = shallow_head_mk_test.trend if shallow_head_mk_test else "insufficient data"
                        shallow_head_trend_p = shallow_head_mk_test.p if shallow_head_mk_test else np.nan

                    # Deep head trend test
                    if deep_head.size > 3 and (deep_head.index[-1] - deep_head.index[0]) >= pd.Timedelta(days=365*3):
                        deep_head_mk_test = safe_mk_test(deep_head, f'{well_nest} Deep Head')
                        deep_head_trend_slope = deep_head_mk_test.slope if deep_head_mk_test else np.nan
                        deep_head_trend_direction = deep_head_mk_test.trend if deep_head_mk_test else "insufficient data"
                        deep_head_trend_p = deep_head_mk_test.p if deep_head_mk_test else np.nan

                    # If analyzing simulated data, also test the observed time-matched trends
                    if att_class != nests:
                        latest_sim_date = {'CVHM2': pd.Timestamp('2019-09-30'),
                                           'C2VSim': pd.Timestamp('2021-09-30'), # v1.5, released 2025
                                           'SVSim': pd.Timestamp('2015-09-30')}[att_class.name]

                        obs_shallow_head = nests.shallow_head_m_AMSL_df[well_nest].copy()
                        obs_deep_head = nests.deep_head_m_AMSL_df[well_nest].copy()
                        obs_top_bot_VG = nests.VG_top_bot_df[well_nest].copy()

                        obs_shallow_head = obs_shallow_head[obs_shallow_head.index <= latest_sim_date].dropna()
                        obs_deep_head = obs_deep_head[obs_deep_head.index <= latest_sim_date].dropna()
                        obs_top_bot_VG = obs_top_bot_VG[obs_top_bot_VG.index <= latest_sim_date].dropna()

                        # only compute MK test if there is enough data (more than 3 data points) and the overlapping time span is at least 3 years
                        if obs_top_bot_VG.size > 3 and (obs_top_bot_VG.index[-1] - obs_top_bot_VG.index[0]) >= pd.Timedelta(days=365*3):
                            obs_VG_mk_test = safe_mk_test(obs_top_bot_VG, f'{well_nest} Obs VG')
                            obs_VG_trend_slope = obs_VG_mk_test.slope if obs_VG_mk_test else np.nan
                            obs_VG_trend_direction = obs_VG_mk_test.trend if obs_VG_mk_test else "insufficient data"
                            obs_VG_trend_p = obs_VG_mk_test.p if obs_VG_mk_test else np.nan

                        if obs_shallow_head.size > 3 and (obs_shallow_head.index[-1] - obs_shallow_head.index[0]) >= pd.Timedelta(days=365*3):
                            obs_shallow_head_mk_test = safe_mk_test(obs_shallow_head, f'{well_nest} Obs Shallow Head')
                            obs_shallow_head_trend_slope = obs_shallow_head_mk_test.slope if obs_shallow_head_mk_test else np.nan
                            obs_shallow_head_trend_direction = obs_shallow_head_mk_test.trend if obs_shallow_head_mk_test else "insufficient data"
                            obs_shallow_head_trend_p = obs_shallow_head_mk_test.p if obs_shallow_head_mk_test else np.nan

                        if obs_deep_head.size > 3 and (obs_deep_head.index[-1] - obs_deep_head.index[0]) >= pd.Timedelta(days=365*3):
                            obs_deep_head_mk_test = safe_mk_test(obs_deep_head, f'{well_nest} Obs Deep Head')
                            obs_deep_head_trend_slope = obs_deep_head_mk_test.slope if obs_deep_head_mk_test else np.nan
                            obs_deep_head_trend_direction = obs_deep_head_mk_test.trend if obs_deep_head_mk_test else "insufficient data"
                            obs_deep_head_trend_p = obs_deep_head_mk_test.p if obs_deep_head_mk_test else np.nan

                    ## Store the metrics in a dictionary
                    metrics_dict[well_nest] = {'top_perf_mid_ele_m': top_perf_ele_m,
                                                'bottom_perf_mid_ele_m': bottom_perf_ele_m,
                                                'earliest_date': earliest_date,
                                                'latest_date': latest_date,
                                                'earliest_date_year': earliest_date.year,
                                                'time_of_record_years': time_of_record_years,
                                                'num_perfs': num_perfs,
                                                'avg_perf_length_m': avg_perf_length_m,
                                                'mean_shallow_head_m': mean_shallow_head_m,
                                                'mean_deep_head_m': mean_deep_head_m,
                                                'mean_top_bot_VG': mean_top_bot_VG,
                                                'var_shallow_head_m2': var_shallow_head_m,
                                                'var_deep_head_m2': var_deep_head_m,
                                                'var_top_bot_VG': var_top_bot_VG,
                                                'corr_shallow_deep_head': corr_shallow_deep_head,
                                                'min_pairwise_corr': min_pairwise_corr,
                                                'min_shallow_head_m': min_shallow_head_m,
                                                'min_deep_head_m': min_deep_head_m,
                                                'min_top_bot_VG': min_top_bot_VG,
                                                'max_shallow_head_m': max_shallow_head_m,
                                                'max_deep_head_m': max_deep_head_m,
                                                'max_top_bot_VG': max_top_bot_VG,
                                                'range_top_bot_VG': range_top_bot_VG,
                                                'min_all_VG': min_all_VG,
                                                'max_all_VG': max_all_VG,
                                                'VG_all_data_10th': VG_all_data_10th,
                                                'VG_all_data_90th': VG_all_data_90th,
                                                'VG_trend_slope': VG_trend_slope,
                                                'VG_trend_direction': VG_trend_direction,
                                                'VG_trend_p': VG_trend_p,
                                                'shallow_head_trend_slope': shallow_head_trend_slope,
                                                'shallow_head_trend_direction': shallow_head_trend_direction,
                                                'shallow_head_trend_p': shallow_head_trend_p,
                                                'deep_head_trend_slope': deep_head_trend_slope,
                                                'deep_head_trend_direction': deep_head_trend_direction,
                                                'deep_head_trend_p': deep_head_trend_p
                                                # 'shallow_head_dry_season_mean': shallow_head_seasonal_means['dry_season'],
                                                # 'shallow_head_wet_season_mean': shallow_head_seasonal_means['wet_season'],
                                                # 'deep_head_dry_season_mean': deep_head_seasonal_means['dry_season'],
                                                # 'deep_head_wet_season_mean': deep_head_seasonal_means['wet_season'],
                                                # 'wet_to_dry_diff_shallow': wet_dry_diff_shallow,
                                                # 'wet_to_dry_diff_deep': wet_dry_diff_deep,
                                                # 'VG_dry_season_mean': VG_seasonal_means['dry_season'],
                                                # 'VG_wet_season_mean': VG_seasonal_means['wet_season']
                                                }          

                    # If the attribute class is not nests, also save the observed trend metrics to the metrics dict
                    if att_class != nests:
                        metrics_dict[well_nest].update({
                            'obs_VG_trend_slope': obs_VG_trend_slope,
                            'obs_VG_trend_direction': obs_VG_trend_direction,
                            'obs_VG_trend_p': obs_VG_trend_p,
                            'obs_shallow_head_trend_slope': obs_shallow_head_trend_slope,
                            'obs_shallow_head_trend_direction': obs_shallow_head_trend_direction,
                            'obs_shallow_head_trend_p': obs_shallow_head_trend_p,
                            'obs_deep_head_trend_slope': obs_deep_head_trend_slope,
                            'obs_deep_head_trend_direction': obs_deep_head_trend_direction,
                            'obs_deep_head_trend_p': obs_deep_head_trend_p
                        })

                    ## Save the metric dictionary as a class attribute
                    metrics_df = pd.DataFrame(metrics_dict).T

                    att_class.metrics_df = metrics_df

                    # Georeference the data
                    nest_gdf = nests.gdf.copy()

                    # Keep only the rows with the first instance of each well nest name
                    nest_gdf = nest_gdf.drop_duplicates(subset='WELL_NEST_NAME', keep='first')
                    nest_gdf.index = nest_gdf.WELL_NEST_NAME

                    # Add the geometry to the metrics_df
                    metrics_df['geometry'] = nest_gdf.geometry

                    # Create a gdf
                    metrics_gdf = gpd.GeoDataFrame(metrics_df, geometry='geometry')

                    # get the well nests that overlap with the SVSim model in time & space based on there being non-null values in the shallow head df
                    valid_well_nests = SVSim.shallow_head_m_AMSL_df.columns.values
                    
                    # Get the list of stations that overlap
                    overlap_stations = [x for x in metrics_gdf.index if x in valid_well_nests]

                    # Get the metrics for the overlapping stations
                    att_class.metrics_gdf = metrics_gdf.loc[overlap_stations]

                else: # these wells probably don't overlap in space or time with the specified model
                    # print(f'No data for {well_nest} in {att_class.name}')
                    continue

    def compute_sim_obs_stats(self):
        attribute_class_list = self.attribute_class_list
        nests = self.nests
        SVSim = self.SVSim

        for att_class in attribute_class_list: # for each instance of the attribute class
            sim_vs_obs_dict = {} # dictionary to store the simulated vs observed metrics for each well nest within each model attribute class
            if att_class.name == 'Observed':
                continue
            for well_nest in nests.VG_top_bot_df.columns: # for each well nest
                if well_nest in att_class.shallow_head_m_AMSL_df:

                    # First get the obs data
                    obs_shallow_head = nests.shallow_head_m_AMSL_df[well_nest].copy()
                    obs_deep_head = nests.deep_head_m_AMSL_df[well_nest].copy()
                    obs_top_bot_VG = nests.VG_top_bot_df[well_nest].copy()
                    
                    obs_shallow_head.index = obs_shallow_head.index.strftime('%Y-%m')
                    obs_deep_head.index = obs_deep_head.index.strftime('%Y-%m')
                    obs_top_bot_VG.index = obs_top_bot_VG.index.strftime('%Y-%m')

                    # The get the simulated data
                    shallow_head = att_class.shallow_head_m_AMSL_df[well_nest].copy()
                    deep_head = att_class.deep_head_m_AMSL_df[well_nest].copy()
                    top_bot_VG = att_class.VG_top_bot_df[well_nest].copy()
                    
                    shallow_head.index = shallow_head.index.strftime('%Y-%m')
                    deep_head.index = deep_head.index.strftime('%Y-%m')
                    top_bot_VG.index = top_bot_VG.index.strftime('%Y-%m')


                    ## Mean error
                    mean_error_shallow_head_m = shallow_head - obs_shallow_head # sim minus obs means positive values are overestimates
                    mean_error_shallow_head_m = mean_error_shallow_head_m.mean()

                    mean_error_deep_head_m = deep_head - obs_deep_head
                    mean_error_deep_head_m = mean_error_deep_head_m.mean()

                    mean_error_top_bot_VG = top_bot_VG - obs_top_bot_VG
                    mean_error_top_bot_VG = mean_error_top_bot_VG.mean()

                    ## RMSE
                    RMSE_shallow_head = np.sqrt(np.mean((shallow_head - obs_shallow_head)**2))
                    RMSE_deep_head = np.sqrt(np.mean((deep_head - obs_deep_head)**2))
                    RMSE_top_bot_VG = np.sqrt(np.mean((top_bot_VG - obs_top_bot_VG)**2))

                    ## Linear correlation
                    corr_shallow_head = shallow_head.corr(obs_shallow_head)
                    corr_deep_head = deep_head.corr(obs_deep_head)
                    corr_top_bot_VG = top_bot_VG.corr(obs_top_bot_VG)

                    ## Store the simulated vs observed metrics in a dictionary
                    sim_vs_obs_dict[well_nest] = {'mean_error_shallow_head_m': mean_error_shallow_head_m,
                                                'mean_error_deep_head_m': mean_error_deep_head_m,
                                                'mean_error_top_bot_VG': mean_error_top_bot_VG,
                                                'RMSE_shallow_head_m': RMSE_shallow_head,
                                                'RMSE_deep_head_m': RMSE_deep_head,
                                                'RMSE_top_bot_VG': RMSE_top_bot_VG,
                                                'corr_shallow_head': corr_shallow_head,
                                                'corr_deep_head': corr_deep_head,
                                                'corr_top_bot_VG': corr_top_bot_VG,
                                                # 'NSE_shallow_head': NSE_shallow_head,
                                                # 'NSE_deep_head': NSE_deep_head,
                                                # 'NSE_top_bot_VG': NSE_top_bot_VG
                                                }
                    
                    ## Save the simulated vs observed metric dictionary as a class attribute
                    sim_vs_obs_df = pd.DataFrame(sim_vs_obs_dict).T
                    att_class.sim_vs_obs_df = sim_vs_obs_df
                    
                    # Georeference the data
                    nest_gdf = nests.gdf.copy()

                    # Keep only the rows with the first instance of each well nest name
                    nest_gdf = nest_gdf.drop_duplicates(subset='WELL_NEST_NAME', keep='first')
                    nest_gdf.index = nest_gdf.WELL_NEST_NAME # set the index to the well nest name

                    # Add the geometry to the metrics_df
                    sim_vs_obs_df['geometry'] = nest_gdf.geometry

                    # Create a gdf
                    sim_vs_obs_gdf = gpd.GeoDataFrame(sim_vs_obs_df, geometry='geometry')

                    # get the well nests that overlap with the SVSim model in time & space based on there being non-null values in the metrics
                    valid_well_nests = SVSim.metrics_df.index

                    # Get the list of stations that overlap
                    overlap_stations = [x for x in sim_vs_obs_gdf.index if x in valid_well_nests]

                    # Get the metrics for the overlapping stations
                    att_class.sim_vs_obs_gdf = sim_vs_obs_gdf.loc[overlap_stations]

    def get_sim_obs_VGs_longform(self):
        # Get the list of attribute classes
        model_attribute_class_list = self.attribute_class_list[1:]
        nests = self.nests

        # Create a dataframe with the VGs for each model
        VG_sim_obs_pivot_df = pd.DataFrame()

        # Get the observed VGs
        obs_VG = nests.VG_top_bot_df.copy()
        obs_VG.index = obs_VG.index.strftime('%Y-%m')
        obs_VG.columns = [f'obs_{x}' for x in obs_VG.columns]

        for counter, attribute_class in enumerate(model_attribute_class_list):
            # Get the sim VGs
            sim_VG = attribute_class.VG_top_bot_df.copy()

            # Get the model name
            model_name = attribute_class.name

            # Make the time indices month and year only
            sim_VG.index = sim_VG.index.strftime('%Y-%m')

            # Rename the columns
            sim_VG.columns = [f'sim_{x}' for x in sim_VG.columns]

            # Create sim and obs VGs df
            VG_sim_obs_df = pd.concat([sim_VG, obs_VG], axis=1)

            # Create a multi-index for the columns
            new_columns = [
                (c.split('_')[0], "_".join(c.split('_')[1:]))  # creates a tuple (type, nest)
                for c in VG_sim_obs_df.columns] # for each column in the dataframe

            VG_sim_obs_df.columns = pd.MultiIndex.from_tuples(new_columns, names=["Type", "Nest"])

            # Melt the MultiIndex columns into a long format
            long_df = VG_sim_obs_df.stack(level=['Type', 'Nest'], future_stack=True).reset_index()
            long_df = long_df.rename(columns={0: 'VG'})

            # Now you have columns: ['Date', 'Type', 'Nest', 'VG']
            # Now 'long_df' has columns: 
            # Date (from the original index), Type (sim/obs), Nest (well name), VG (value)

            # Reset the index to make 'Date' a column
            long_df = long_df.reset_index().rename(columns={'level_0': 'Date'})

            # Pivot the table so that we get one column for 'sim' and one for 'obs' for each (Date, Nest)
            pivot_df = long_df.pivot_table(index=['Date', 'Nest'], columns='Type', values='VG')

            if counter == 0:
                VG_sim_obs_pivot_df['obs'] = pivot_df['obs']
            VG_sim_obs_pivot_df[f'{model_name}_sim'] = pivot_df['sim']
        
        # Save the longform VGs as an attribute
        VG_sim_obs_pivot_df = VG_sim_obs_pivot_df.dropna(subset=['SVSim_sim']).dropna(subset=['obs'])
        self.VG_sim_obs_pivot_df = VG_sim_obs_pivot_df

    def get_freeport_sim_obs_pivot(self, csv_path=r"D:\ympasner\GSR_HelenDahlke\Freeport_11447650_obs_vs_CVHM2_C2VSim_SVSim_monthly_km3.csv"):
        # Get the list of attribute classes (models only, no obs)
        model_attribute_class_list = self.attribute_class_list[1:]

        # Load the merged obs/sim monthly Freeport streamflow (km3/month)
        freeport_csv_df = pd.read_csv(csv_path, parse_dates=['Date']).set_index('Date')

        # Build the sim/obs pivot table, matching the column-naming convention used by VG_sim_obs_pivot_df
        freeport_sim_obs_pivot_df = pd.DataFrame(index=freeport_csv_df.index)
        freeport_sim_obs_pivot_df['obs'] = freeport_csv_df['Obs_km3_per_month']

        for attribute_class in model_attribute_class_list:
            model_name = attribute_class.name
            freeport_sim_obs_pivot_df[f'{model_name}_sim'] = freeport_csv_df[f'{model_name}_km3_per_month']

        # Save the Freeport sim/obs pivot table as an attribute
        self.freeport_sim_obs_pivot_df = freeport_sim_obs_pivot_df

    def get_metrics_table(self, well_nest_name):
        attribute_class_list = self.attribute_class_list
        well_nest_metrics_table = {}
        well_nest_metrics_sim_obs_table = {}
        for att_class in attribute_class_list:
            # Create a tabel for a given well nest with all the metrics
            well_nest_metrics_table[att_class.name] = att_class.metrics_df.loc[well_nest_name]

            if att_class.name != 'Observed':
                well_nest_metrics_sim_obs_table[att_class.name] = att_class.sim_vs_obs_df.loc[well_nest_name]

        return pd.DataFrame(well_nest_metrics_table), pd.DataFrame(well_nest_metrics_sim_obs_table)

    def create_wellnest_docx_metric_table(self, well_nest_name):
        nests = self.nests
        CVHM2 = self.CVHM2
        C2VSim = self.C2VSim
        SVSim = self.SVSim
        # first define the metrics to include
        performance_metrics = [
            'mean_error_shallow_head_m', 'mean_error_deep_head_m', 'mean_error_top_bot_VG',
            'corr_shallow_head', 'corr_deep_head', 'corr_top_bot_VG',
        ]

        timeseries_metrics = [
            'mean_shallow_head_m', 'mean_deep_head_m', 'mean_top_bot_VG',
            'var_shallow_head_m2', 'var_deep_head_m2', 'VG_all_data_10th', 
            'VG_all_data_90th'
        ]

        # create empty df to save the metrics: models or obs as columns, metrics as index, obs metrics are blank for performance metrics
        metrics_df = pd.DataFrame(index=timeseries_metrics + performance_metrics)

        for class_instance in [nests, CVHM2, C2VSim, SVSim]:
            timeseries_metric_data = class_instance.metrics_df.loc[nest_test].T.loc[timeseries_metrics]
            name = 'Observed' if class_instance == nests else class_instance.__class__.__name__[6:]
            if class_instance != nests:
                obs_metric_data = class_instance.sim_vs_obs_df.loc[nest_test].T.loc[performance_metrics]
                
            else:
                obs_metric_data = pd.Series(index=performance_metrics, dtype=float)

            metrics_df[name] = pd.concat([timeseries_metric_data, obs_metric_data], axis=0)

        return metrics_df

    def get_sim_obs_head_longform(self):
        """
        Creates longform pivot tables for observed vs. simulated shallow and deep head.
        The method stores two attributes:
            - self.head_shallow_sim_obs_pivot_df for shallow head
            - self.head_deep_sim_obs_pivot_df for deep head
        """
        nests = self.nests

        # Get observed shallow and deep head data and convert time index to 'YYYY-MM'
        obs_shallow = nests.shallow_head_m_AMSL_df.copy()
        obs_deep = nests.deep_head_m_AMSL_df.copy()
        obs_shallow.index = obs_shallow.index.strftime('%Y-%m')
        obs_deep.index = obs_deep.index.strftime('%Y-%m')
        # Rename columns so that we can later split them into (Type, Nest)
        obs_shallow.columns = [f'obs_{col}' for col in obs_shallow.columns]
        obs_deep.columns = [f'obs_{col}' for col in obs_deep.columns]

        # Initialize empty DataFrames for the pivot tables
        shallow_sim_obs_pivot_df = pd.DataFrame()
        deep_sim_obs_pivot_df = pd.DataFrame()

        # Loop over simulation attribute classes (assumed to be at indices 1+)
        for counter, attribute_class in enumerate(self.attribute_class_list[1:]):
            model_name = attribute_class.name

            # Process shallow head
            sim_shallow = attribute_class.shallow_head_m_AMSL_df.copy()
            sim_shallow.index = sim_shallow.index.strftime('%Y-%m')
            sim_shallow.columns = [f'sim_{col}' for col in sim_shallow.columns]

            # Combine simulated and observed shallow data
            shallow_df = pd.concat([sim_shallow, obs_shallow], axis=1)
            # Create MultiIndex columns: e.g., ('sim', 'WellNest1') and ('obs', 'WellNest1')
            new_columns = [(col.split('_')[0], "_".join(col.split('_')[1:])) for col in shallow_df.columns]
            shallow_df.columns = pd.MultiIndex.from_tuples(new_columns, names=["Type", "Nest"])
            # Convert to long format
            shallow_long_df = shallow_df.stack(level=['Type', 'Nest'], dropna=False).reset_index()
            shallow_long_df = shallow_long_df.rename(columns={'level_0': 'Date', 0: 'head'})
            # Pivot so that each (Date, Nest) has an 'obs' and 'sim' column
            shallow_pivot_df = shallow_long_df.pivot_table(index=['Date', 'Nest'], columns='Type', values='head')
            # Save the observed column once and then add the simulation column for each model
            if counter == 0:
                shallow_sim_obs_pivot_df['obs'] = shallow_pivot_df['obs']
            shallow_sim_obs_pivot_df[f'{model_name}_sim'] = shallow_pivot_df['sim']

            # Process deep head similarly
            sim_deep = attribute_class.deep_head_m_AMSL_df.copy()
            sim_deep.index = sim_deep.index.strftime('%Y-%m')
            sim_deep.columns = [f'sim_{col}' for col in sim_deep.columns]

            deep_df = pd.concat([sim_deep, obs_deep], axis=1)
            new_columns = [(col.split('_')[0], "_".join(col.split('_')[1:])) for col in deep_df.columns]
            deep_df.columns = pd.MultiIndex.from_tuples(new_columns, names=["Type", "Nest"])
            deep_long_df = deep_df.stack(level=['Type', 'Nest'], dropna=False).reset_index()
            deep_long_df = deep_long_df.rename(columns={'level_0': 'Date', 0: 'head'})
            deep_pivot_df = deep_long_df.pivot_table(index=['Date', 'Nest'], columns='Type', values='head')
            if counter == 0:
                deep_sim_obs_pivot_df['obs'] = deep_pivot_df['obs']
            deep_sim_obs_pivot_df[f'{model_name}_sim'] = deep_pivot_df['sim']

        # Optionally drop rows that lack simulated data from a key model (e.g., SVSim) or observed data
        if 'SVSim_sim' in shallow_sim_obs_pivot_df.columns:
            shallow_sim_obs_pivot_df = shallow_sim_obs_pivot_df.dropna(subset=['SVSim_sim', 'obs'])
        else:
            shallow_sim_obs_pivot_df = shallow_sim_obs_pivot_df.dropna(subset=['obs'])
        if 'SVSim_sim' in deep_sim_obs_pivot_df.columns:
            deep_sim_obs_pivot_df = deep_sim_obs_pivot_df.dropna(subset=['SVSim_sim', 'obs'])
        else:
            deep_sim_obs_pivot_df = deep_sim_obs_pivot_df.dropna(subset=['obs'])

        # Save as attributes
        self.head_shallow_sim_obs_pivot_df = shallow_sim_obs_pivot_df
        self.head_deep_sim_obs_pivot_df = deep_sim_obs_pivot_df
        
        
    ## Plotting functions
    def plot_nest_location_maps(self, well_nest_name, save_path=None):
        nests = self.nests
        CVHM2 = self.CVHM2
        C2VSim = self.C2VSim
        SVSim = self.SVSim

        well_nest = nests.gdf[nests.gdf['WELL_NEST_NAME'] == well_nest_name]

        SVSim_elemenets_gdf = SVSim.elements_gdf
        SVSim_nodes_gdf = SVSim.nodes_gdf

        C2VSim_elemenets_gdf = C2VSim.elements_gdf
        C2VSim_nodes_gdf = C2VSim.nodes_gdf

        CVHM2_gdf = CVHM2.get_gdf().copy()

        def km_formatter(x, pos):
            return f'{x/1000}'

        # Get the centroid of the well nest location (assuming it's a point geometry, or a polygon that can be centroided)
        centroid = well_nest.geometry.centroid.iloc[0]
        x_center, y_center = centroid.x, centroid.y

        # Define the half-size of the area around the well nest
        # 10 km = 10,000 meters, half of that is 5,000 meters in each direction
        half_size = 10000  # meters

        x_min = x_center - half_size
        x_max = x_center + half_size
        y_min = y_center - half_size
        y_max = y_center + half_size

        fig, axes = plt.subplots(2, 2, figsize=(6.5, 6.5), sharex=True, sharey=True)

        for ax in axes.flatten():
            well_nest.plot(ax=ax, color='red', markersize=50, label=f'{well_nest_name}', legend=True)
            # Set the map extent
            ax.set_xlim(x_min, x_max)
            ax.set_ylim(y_min, y_max)
            ax.xaxis.set_major_formatter(FuncFormatter(km_formatter))
            ax.yaxis.set_major_formatter(FuncFormatter(km_formatter))
            ax.set_xlabel('Easting (km)' if ax in axes[1,:] else '', fontsize=10)
            ax.set_ylabel('Northing (km)' if ax in axes[:,0] else '', fontsize=10)
            ax.tick_params(axis='both', labelsize=10)

        # Add the basemap
        ax=axes[0,0]
        ctx.add_basemap(ax, crs=well_nest.crs, source=ctx.providers.USGS.USImageryTopo)
        ax.set_title('USGS Imagery Topo')
        # add north arrow
        ax.legend(fontsize=10)

        ax=axes[0,1]
        SVSim_elemenets_gdf.boundary.plot(ax=ax, color='blue', zorder=0)
        SVSim_nodes_gdf.plot(ax=ax, color='blue', markersize=20, zorder=1)
        ax.set_title('SVSim Elements and Nodes')

        ax=axes[1,0]
        C2VSim_elemenets_gdf.boundary.plot(ax=ax, color='green', zorder=0)
        C2VSim_nodes_gdf.plot(ax=ax, color='green', markersize=20, zorder=1)
        ax.set_title('C2VSim Elements and Nodes')

        ax=axes[1,1]
        # Clip the CVHM2 cells to the extent of the well nest
        CVHM2_gdf = CVHM2_gdf.cx[x_min:x_max, y_min:y_max]
        CVHM2_gdf.boundary.plot(ax=ax, color='purple', markersize=20)
        ax.set_title('CVHM2 Cells')

        # # label the row and col numbers of the CVHM2 cells at the centroids
        # # Clip CVHM2_gdf again to be half the size
        # CVHM2_gdf = CVHM2_gdf.cx[x_min+2500:x_max-2500, y_min+2500:y_max-2500]
        # for idx, row in CVHM2_gdf.iterrows():
        #     row_n = int(row.ROW) + 1
        #     col_n = int(row.COLUMN_) + 1 # convert to one-based indexing for the plot (since that's how the original data are)
        #     # if row and col are even
        #     if row_n % 2 == 0 and col_n % 2 == 0:
                # ax.text(row.geometry.centroid.x, row.geometry.centroid.y, f'row {row_n}\ncol {col_n}', fontsize=4.5, ha='center', va='center')


        fig.suptitle(f'{well_nest_name} Location')
        fig.tight_layout(rect=[0, 0, 1, 0.96])  # Reduce white space, preserve title
        if save_path:
            save_fig_png_pdf(plt.gcf(), os.path.join(save_path, f'{well_nest_name}_Location'))
            plt.close()
        else:
            plt.show()

    def plot_all_nest_location_maps(self, save_path=None):
        nests = self.nests
        well_nest_names = nests.gdf['WELL_NEST_NAME'].unique()
        for well_nest_name in well_nest_names:
            try:
                self.plot_nest_location_maps(well_nest_name, save_path)
            except Exception as e:
                print(f'Error plotting {well_nest_name}: {e}')
  
    def plot_head_VGs_sim(self, well_nest_name, save_path=None):
        CVHM2 = self.CVHM2
        C2VSim = self.C2VSim
        SVSim = self.SVSim

        fig, axes = plt.subplots(3, 2, figsize=(14,10), sharey='col', sharex=True)
        fig.suptitle('Simulated head and VG Monthly Timeseries at ' + well_nest_name.replace("_", " ") + ' Nest')

        # Plotting for each row
        row_ax = axes[0]
        SVSim.plot_head_and_VG_timeseries_at_nest(well_nest_name=well_nest_name, axes=row_ax)

        row_ax = axes[1]
        C2VSim.plot_head_and_VG_timeseries_at_nest(well_nest_name=well_nest_name, axes=row_ax)

        row_ax = axes[2]
        CVHM2.plot_head_and_vg_timeseries(well_nest_name=well_nest_name, axes=row_ax)

        # Force the right column axes to show y-axis labels and ticks on the right side
        for ax in axes[:, 1]:
            ax.axhline(y=0, color='black', linewidth=2, linestyle='--', zorder=0) # add a black line at zero
            ax.yaxis.set_ticks_position('right')
            ax.yaxis.set_label_position('right')
            ax.tick_params(axis='y', which='both', labelleft=False, labelright=True)
            # Manually annotate the ylabel on the right side
            ax.annotate('VG', xy=(1.09, 0.5), xycoords='axes fraction',
                        xytext=(0, 0), textcoords='offset points', rotation=270,
                        size='medium', ha='center', va='center')

        # label (a), (b), (c), (d), etc. for each plot
        for i, ax in enumerate(axes.flatten()):
            ax.text(0, 1.02, f'({chr(97+i)})', transform=ax.transAxes, fontsize=12)

        # Set the min date for all plots to be Oct. 2010
        for ax in axes.flatten():
            ax.set_xlim(left=pd.Timestamp('2010-10-01'))

        fig.subplots_adjust(right=0.9)
        plt.tight_layout()
        if save_path:
            save_fig_png_pdf(plt.gcf(), os.path.join(save_path, f'{well_nest_name}_head_VG'))
        plt.show()

    def plot_head_VGs_obs_and_sim(self, well_nest_name, max_plot_date=None, save_path=None, show_fig=True, fig_fmt='png', save_formats=None):
        """
        Plots observed and simulated head and VG monthly timeseries at a given well nest.
        Skips plotting and raises ValueError if any model has no data for the well nest.

        save_formats: optional explicit tuple of extensions (e.g. ('png',)) to save exactly
        those formats instead of the default png+pdf (used e.g. by the docx report, which
        only needs png for its embedded temp figures).
        """
        import matplotlib.pyplot as plt

        # Retrieve model objects
        nests = self.nests
        SVSim = self.SVSim
        C2VSim = self.C2VSim
        CVHM2 = self.CVHM2

        fig, axes = plt.subplots(nrows=4, ncols=2, figsize=(16, 12), sharey='col', sharex=True)
        # fig.suptitle(f'Observed and Simulated Head and VG Monthly Timeseries at {well_nest_name.replace("_", " ")} Nest', fontsize=20)

        # Helper to check if a row of subplots is empty (no plotted data)
        def is_row_empty(row_axes):
            return all(len(ax.lines) == 0 and len(ax.collections) == 0 for ax in row_axes)

        # Row 0: Observed
        row_ax = axes[0]
        nests.plot_head_and_vg_timeseries(well_nest_name=well_nest_name, axes=row_ax)
        if is_row_empty(row_ax):
            raise ValueError(f"No observed data for {well_nest_name}")

        # Row 1: SVSim
        row_ax = axes[1]
        SVSim.plot_head_and_VG_timeseries_at_nest(well_nest_name=well_nest_name, axes=row_ax)
        if is_row_empty(row_ax):
            raise ValueError(f"No SVSim data for {well_nest_name}")

        # Row 2: C2VSim
        row_ax = axes[2]
        C2VSim.plot_head_and_VG_timeseries_at_nest(well_nest_name=well_nest_name, axes=row_ax)
        if is_row_empty(row_ax):
            raise ValueError(f"No C2VSim data for {well_nest_name}")

        # Row 3: CVHM2
        row_ax = axes[3]
        CVHM2.plot_head_and_vg_timeseries(well_nest_name=well_nest_name, axes=row_ax)
        if is_row_empty(row_ax):
            raise ValueError(f"No CVHM2 data for {well_nest_name}")

        # Annotate VG column
        for ax in axes[:, 1]:
            ax.axhline(y=0, color='black', linewidth=2, linestyle='--', zorder=0)
            ax.yaxis.set_ticks_position('right')
            ax.yaxis.set_label_position('right')
            ax.tick_params(axis='y', labelleft=False, labelright=True)
            # Each row's own plotting call already set a ylabel (e.g. 'VG' or
            # 'Simulated VG'); clear it so it doesn't overlap the shared
            # right-side annotation below.
            ax.set_ylabel('')
            ax.annotate('VG (unitless)', xy=(1.09, 0.5), xycoords='axes fraction',
                        rotation=270, size='medium', ha='center', va='center')

        # Label subplots (a), (b), ...)
        for i, ax in enumerate(axes.flatten()):
            ax.text(0, 1.02, f'({chr(97+i)})', transform=ax.transAxes, fontsize=12)

        # Set consistent x-limits
        for ax in axes.flatten():
            if max_plot_date is None:
                max_plot_date = max(nests.shallow_head_m_AMSL_df[well_nest_name].dropna().index.max(),
                                    C2VSim.shallow_head_m_AMSL_df[well_nest_name].dropna().index.max())
            
            min_plot_date = min(nests.shallow_head_m_AMSL_df[well_nest_name].dropna().index.min(), 
                                SVSim.shallow_head_m_AMSL_df[well_nest_name].dropna().index.max() - pd.DateOffset(years=5) # If model data don't overlap with obs, set min date to 5 years before end date of model data
                                )
            ax.set_xlim(left=min_plot_date - pd.DateOffset(months=1),
                        right=max_plot_date + pd.DateOffset(months=1))

        # A single tight_layout(rect=...) call reserves the right margin for the
        # VG annotation; a separate subplots_adjust(right=...) call before/after
        # tight_layout() fights with it and produces inconsistent spacing.
        plt.tight_layout(rect=[0, 0, 0.9, 1])

        if save_path:
            if save_formats is not None:
                save_figure_agu(plt.gcf(), os.path.join(save_path, f'{well_nest_name}_head_VG'), formats=save_formats)
            else:
                save_fig_png_pdf(plt.gcf(), os.path.join(save_path, f'{well_nest_name}_head_VG'), extra_fmt=fig_fmt)
        if show_fig:
            plt.show()
        else:
            plt.close()

    def plot_head_VGs_obs_sim_all_nests(self, save_path=None):
        CVHM2 = self.CVHM2
        well_nest_names = CVHM2.shallow_head_m_AMSL_df.columns
        for well_nest_name in well_nest_names:
            try:
                self.plot_head_VGs_obs_and_sim(well_nest_name, save_path)
            except Exception as e:
                print(f'Error plotting {well_nest_name}: {e}')

    def plot_sim_obs_head_scatter(self, save_path=None, axs=None):
        """
        Plots scatter plots comparing simulated versus observed head on a single row.
        For each simulation model (each column), shallow head (red) and deep head (blue)
        are plotted together, and their Pearson correlation coefficients are annotated.
        """
        # Ensure that the longform pivot tables have been created first!
        try:
            shallow_df = self.head_shallow_sim_obs_pivot_df
            deep_df = self.head_deep_sim_obs_pivot_df
        except AttributeError:
            self.get_sim_obs_head_longform()

        # Get list of simulation model columns (assumes same models exist in both shallow and deep)
        sim_model_list = [col for col in shallow_df.columns if col != 'obs']
        n_models = len(sim_model_list)
        
        # Create subplots: one row and one column per simulation model
        if axs is None:
            fig, axs = plt.subplots(nrows=1, ncols=n_models, figsize=(5 * n_models, 6),
                                    sharex=True, sharey=True)
            fig.suptitle('Scatter Plot of Simulated vs. Observed Head', fontsize=20)
        else:
            fig = plt.gcf()

        # Loop through each simulation model column
        for i, model in enumerate(sim_model_list):
            # Select the appropriate axis (if only one column, axs might not be subscriptable)
            if n_models == 1:
                ax = axs
            else:
                ax = axs[i]
            
            # Plot shallow head scatter (red)
            ax.scatter(shallow_df['obs'], shallow_df[model], color='blue', alpha=0.25, label='Shallow Head', zorder=1)
            # Plot deep head scatter (blue)
            ax.scatter(deep_df['obs'], deep_df[model], color='red', alpha=0.25, label='Deep Head', zorder=0)
            
            # Set title and axis labels
            ax.set_title(f'{model.split("_")[0]}', fontsize=16)
            ax.set_xlabel('Observed Head (m AMSL)', fontsize=14)
            ax.set_ylabel('Simulated Head (m AMSL)', fontsize=14)
            ax.grid(True)
            
            # Add 1:1 line based on the combined range of observed values from both shallow and deep data
            min_obs = min(shallow_df['obs'].min(), deep_df['obs'].min())
            max_obs = max(shallow_df['obs'].max(), deep_df['obs'].max())
            ax.plot([min_obs, max_obs], [min_obs, max_obs], color='black', linestyle='--', label='1:1 line')
            
            # Compute Pearson correlations for shallow and deep data separately
            corr_shallow = shallow_df['obs'].corr(shallow_df[model])
            corr_deep = deep_df['obs'].corr(deep_df[model])
            
            # Annotate the Pearson correlations using different colors
            ax.annotate('Shallow $r$: '+ f'{corr_shallow:.2f}', xy=(0.95, 0.1), xycoords='axes fraction',
                        fontsize=12, ha='right', va='bottom', color='blue')
            ax.annotate('Deep $r$: '+ f'{corr_deep:.2f}', xy=(0.95, 0.03), xycoords='axes fraction',
                        fontsize=12, ha='right', va='bottom', color='red')
            
            # Add a legend (only once per axis to avoid duplicate labels)
            if i == 0:
                ax.legend(loc='best', fontsize=12)
        
        plt.tight_layout(rect=[0, 0, 1, 0.95])
        if save_path:
            save_fig_png_pdf(plt.gcf(), os.path.join(save_path, 'head_scatter_plot'))
        plt.show()

    def plot_sim_obs_VG_scatter(self, save_path=None, axs=None):
        VG_sim_obs_pivot_df = self.VG_sim_obs_pivot_df
        model_name_list = [col for col in VG_sim_obs_pivot_df.columns if col != 'obs']

        if axs is None:
            # Create a scatter plot of the VGs with three cols, one for each model
            fig, axs = plt.subplots(1, 3, figsize=(20, 8), sharex=True, sharey=True)
            fig.suptitle('Scatter Plot of Simulated vs. Observed Top-to-Bottom Monthly VGs', fontsize=24)

        for i, model in enumerate(model_name_list):
            ax = axs[i]
            VG_sim_obs_pivot_df.plot.scatter(x='obs', y=model, ax=ax, alpha=0.5)
            ax.set_title(model.split('_')[0], fontsize=20)
            ax.set_xlabel('Observed VG', fontsize=16)
            ax.set_ylabel('Simulated VG', fontsize=16)
            ax.grid()
            # Make the tick labels bigger
            ax.tick_params(axis='both', which='major', labelsize=14)
            # Add 1:1 line using the min and max of the observed VGs
            min_obs = VG_sim_obs_pivot_df['SVSim_sim'].min()
            max_obs = VG_sim_obs_pivot_df['SVSim_sim'].max()
            ax.plot([min_obs, max_obs], [min_obs, max_obs], color='black', linestyle='--', label='1:1 line')
            # Add black lines at zero
            ax.axhline(0, color='black', zorder=0)
            ax.axvline(0, color='black', zorder=0)
            
            corr = VG_sim_obs_pivot_df['obs'].corr(VG_sim_obs_pivot_df[model]) # Compute the pearson correlation coefficient
            ax.annotate(f'Pearson $r$ Correlation:\n{corr:.2f}', xy=(0.95, 0.0425),
                        xycoords='axes fraction', fontsize=16, ha='right')

        axs[0].legend(fontsize=16)

        if save_path:
            plt.tight_layout()
            save_fig_png_pdf(plt.gcf(), f'{save_path}\\VG_scatter_plot')

        if axs is None:
            plt.tight_layout()
            plt.show()

    def plot_sim_obs_VG_hist(self, save_path=None, axs=None):
        VG_sim_obs_pivot_df = self.VG_sim_obs_pivot_df
        model_name_list = [col for col in VG_sim_obs_pivot_df.columns if col != 'obs']

        if axs is None:
            # Create a figure to show the histograms of the VGs
            fig, axs = plt.subplots(1, 3, figsize=(20, 6))
            fig.suptitle('Histogram Plot of Simulated vs. Observed Top-to-Bottom Monthly VGs', fontsize=24)

        for i, model_name in enumerate(model_name_list):
            ax=axs[i]
            VG_sim_obs_pivot_df['obs'].plot.hist(ax=ax, bins=75, alpha=0.5, color='red', label='Observed')
            VG_sim_obs_pivot_df[model_name].plot.hist(ax=ax, bins=75, alpha=0.5, color='blue', label='Simulated')
            ax.set_title(model_name.split('_')[0], fontsize=16)
            ax.set_xlabel('VG', fontsize=16)
            ax.set_ylabel('')
            ax.tick_params(axis='x', labelsize=14)
            ax.tick_params(axis='y', labelsize=14)
            ax.grid()
            if i == 0:
                ax.legend(fontsize=14, loc='lower right')
            else:
                ax.legend().remove()

            # Add a line for the mean of the VGs
            obs_mean = VG_sim_obs_pivot_df['obs'].mean()
            sim_mean = VG_sim_obs_pivot_df[model_name].mean()
            ax.axvline(x=obs_mean, color='red', linestyle='--')
            ax.axvline(x=sim_mean, color='k', linestyle='--')

            # Annotation for the simulated mean
            ax.annotate(f'Simulated Mean: {sim_mean:.1e}', xy=(0.95, 0.935), xycoords='axes fraction', fontsize=14, color='k', ha='right')
            ax.annotate(f'Observed Mean: {obs_mean:.1e}', xy=(0.95, 0.85), xycoords='axes fraction', fontsize=14, color='red', ha='right')

        axs[0].set_ylabel('Frequency', fontsize=16)

        if save_path:
            plt.tight_layout()
            save_fig_png_pdf(plt.gcf(), f'{save_path}\\VG_histograms')

        if axs is None:
            plt.tight_layout()
            plt.show()

    def plot_sim_obs_VG_scatter_and_hist(self, save_path=None):
        """
        Creates a 2x3 figure:
        - Top row: Scatter plots of Observed vs. Simulated VG for each model.
        - Bottom row: Histograms of Observed and Simulated VG for each model.
        Subplots are labeled (a), (b), (c), etc.
        """

        # Get the DataFrame and model list
        VG_sim_obs_pivot_df = self.VG_sim_obs_pivot_df
        model_name_list = [col for col in VG_sim_obs_pivot_df.columns if col != 'obs']

        # Create a 2x3 figure
        fig, axs = plt.subplots(nrows=2, ncols=3, figsize=(20, 14))
        fig.suptitle('Simulated vs. Observed Top-to-Bottom Monthly VGs: Scatter Plot and Histogram\n',
                    fontsize=24)

        # --- Top row: Scatter Plots ---
        for i, model in enumerate(model_name_list):
            ax = axs[0, i]

            # (a), (b), (c), ...
            label_letter = chr(97 + i)  # 97 is 'a' in ASCII
            ax.set_title(f"({label_letter}) {model.split('_')[0]}", fontsize=20, loc='left')

            # Plot the scatter
            VG_sim_obs_pivot_df.plot.scatter(x='obs', y=model, ax=ax, alpha=0.5)

            # Axis labels and styling
            ax.set_xlabel('Observed VG', fontsize=16)
            ax.set_ylabel('Simulated VG' if i == 0 else '', fontsize=16)
            ax.tick_params(axis='both', which='major', labelsize=14)
            ax.grid(True)

            # 1:1 line (using min/max of SVSim_sim to match your original code)
            min_val = VG_sim_obs_pivot_df['SVSim_sim'].min()
            max_val = VG_sim_obs_pivot_df['SVSim_sim'].max()
            ax.plot([min_val, max_val], [min_val, max_val], color='black',
                    linestyle='--', label='1:1 line')

            # Black lines at zero
            ax.axhline(0, color='black', zorder=0)
            ax.axvline(0, color='black', zorder=0)

            # Pearson correlation annotation
            corr = VG_sim_obs_pivot_df['obs'].corr(VG_sim_obs_pivot_df[model])
            ax.annotate(f'Pearson $r$:\n{corr:.2f}',
                        xy=(0.95, 0.04), xycoords='axes fraction',
                        fontsize=14, ha='right')

            # Put legend on the first scatter plot
            if i == 0:
                ax.legend(fontsize=14)

        # --- Bottom row: Histograms ---
        for i, model_name in enumerate(model_name_list):
            ax = axs[1, i]

            # (d), (e), (f), ...
            label_letter = chr(97 + i + 3)  # i+3 because we've labeled (a),(b),(c) on top
            ax.set_title(f"({label_letter}) {model_name.split('_')[0]}", fontsize=20, loc='left')

            # Plot histograms
            VG_sim_obs_pivot_df['obs'].plot.hist(ax=ax, bins=75, alpha=0.5,
                                                color='red', label='Observed')
            VG_sim_obs_pivot_df[model_name].plot.hist(ax=ax, bins=75, alpha=0.5,
                                                    color='blue', label='Simulated')

            # Formatting
            ax.set_xlabel('VG', fontsize=16)
            ax.tick_params(axis='both', which='major', labelsize=14)
            ax.grid(True)
            ax.legend(fontsize=14, loc='lower right')

            # Means and vertical lines
            obs_mean = VG_sim_obs_pivot_df['obs'].mean()
            sim_mean = VG_sim_obs_pivot_df[model_name].mean()
            ax.axvline(x=obs_mean, color='red', linestyle='--')
            ax.axvline(x=sim_mean, color='k', linestyle='--')
            ax.annotate(f'Observed Mean: {obs_mean:.1e}',
                        xy=(0.95, 0.9), xycoords='axes fraction',
                        fontsize=14, color='red', ha='right')
            ax.annotate(f'Simulated Mean: {sim_mean:.1e}',
                        xy=(0.95, 0.81), xycoords='axes fraction',
                        fontsize=14, color='k', ha='right')

        # Set a y-label for the first histogram
        axs[1, 0].set_ylabel('Frequency', fontsize=16)
        # turn off the ylabel of the other two histograms
        axs[1, 1].set_ylabel('')
        axs[1, 2].set_ylabel('')

        plt.tight_layout()

        # Save if desired
        if save_path:
            save_fig_png_pdf(plt.gcf(), f'{save_path}\\VG_scatter_and_hist')

        # Show
        plt.show()

    def plot_combined_head_VG_scatter_and_hist(self, save_path=None, fig_fmt='pdf'):
        """
        Creates a combined figure with four rows (one column per simulation model):
        - Row 1: Scatter plots of Observed vs. Simulated head, with shallow (blue) and deep (red)
            plotted on the same axis.
        - Row 2: Scatter plots of Observed vs. Simulated VG.
        - Row 3: Histograms of Observed and Simulated VG.
        - Row 4: Scatter plots of Observed vs. Simulated Freeport streamflow.
        Subplots are labeled sequentially (a), (b), (c), ... across rows.
        """

        # Ensure that the longform pivot tables for head exist; if not, create them.
        try:
            shallow_df = self.head_shallow_sim_obs_pivot_df
            deep_df = self.head_deep_sim_obs_pivot_df
        except AttributeError:
            self.get_sim_obs_head_longform()
            shallow_df = self.head_shallow_sim_obs_pivot_df
            deep_df = self.head_deep_sim_obs_pivot_df

        # Ensure that the VG pivot table exists.
        try:
            VG_df = self.VG_sim_obs_pivot_df
        except AttributeError:
            raise AttributeError("VG_sim_obs_pivot_df not found. Please create it before plotting.")

        # Ensure that the Freeport streamflow pivot table exists.
        try:
            freeport_df = self.freeport_sim_obs_pivot_df
        except AttributeError:
            raise AttributeError("freeport_sim_obs_pivot_df not found. Please create it before plotting.")

        # Get simulation model list (assumes same models exist in both pivot tables)
        model_name_list = [col for col in VG_df.columns if col != 'obs']
        n_models = len(model_name_list)

        # Create a figure with 4 rows and n_models columns
        fig, axs = plt.subplots(nrows=4, ncols=n_models, figsize=(5 * n_models, 24))
        # fig.suptitle('Head and VG Scatter Plots and Histograms', fontsize=24)

        # --- Row 1: head Scatter Plots (Shallow and Deep) ---
        for i, model in enumerate(model_name_list):
            ax = axs[0, i]
            # Label subplot: letter based on its overall order
            letter = chr(97 + i)  # row 0: letters a, b, c, ...
            ax.set_title(f"({letter}) {model.split('_')[0]} Heads", fontsize=20, loc='left')
            
            # Plot shallow head (blue) and deep head (red)
            ax.scatter(shallow_df['obs'], shallow_df[model], color='blue', alpha=0.25,
                    label='Shallow Head', zorder=2)
            ax.scatter(deep_df['obs'], deep_df[model], color='red', alpha=0.25,
                    label='Deep Head', zorder=1)
            
            # Set axis labels and grid
            ax.set_xlabel('Observed Head (m AMSL)', fontsize=14)
            ax.set_ylabel('Simulated Head (m AMSL)' if i == 0 else '', fontsize=14)
            ax.grid(True)
            
            # Add 1:1 line based on the combined range of observed values
            min_obs = min(shallow_df['obs'].min(), deep_df['obs'].min())
            max_obs = max(shallow_df['obs'].max(), deep_df['obs'].max())
            ax.plot([min_obs, max_obs], [min_obs, max_obs], color='black', linestyle='--',
                    label='1:1 line')
            
            # Compute Pearson correlations for shallow and deep head
            corr_shallow = shallow_df['obs'].corr(shallow_df[model])
            corr_deep = deep_df['obs'].corr(deep_df[model])

            # Compute the slope & intercept for the regression line for shallow and deep
            slope_shallow, intercept_shallow = np.polyfit(shallow_df['obs'].astype('float'), shallow_df[model].astype('float'), 1)
            slope_deep, intercept_deep = np.polyfit(deep_df['obs'].astype('float'), deep_df[model].astype('float'), 1)

            # Compute mean error
            mean_error_shallow = (shallow_df[model] - shallow_df['obs']).mean()
            mean_error_deep = (deep_df[model] - deep_df['obs']).mean()

            # Annotate in blue and red respectively
            ax.annotate('Shallow $r$: ' + f'{format_sigfig(corr_shallow)}\n'
                                        f'Shallow Slope: {format_sigfig(slope_shallow)}\n'
                                        f'Shallow Intercept: {format_sigfig(intercept_shallow)} m\n'
                                        f'Shallow Mean Error: {format_sigfig(mean_error_shallow)} m',
                        xy=(0.95, 0.25), xycoords='axes fraction',
                        fontsize=12, ha='right', va='bottom', color='blue')

            ax.annotate('Deep $r$: ' + f'{format_sigfig(corr_deep)}\n'
                                    f'Deep Slope: {format_sigfig(slope_deep)}\n'
                                    f'Deep Intercept: {format_sigfig(intercept_deep)} m\n'
                                    f'Deep Mean Error: {format_sigfig(mean_error_deep)} m',
                        xy=(0.95, 0.035), xycoords='axes fraction',
                        fontsize=12, ha='right', va='bottom', color='red')
            # Add legend only to the first subplot to avoid repetition
            if i == 0:
                ax.legend(loc='best', fontsize=12)

        # --- Row 2: VG Scatter Plots ---
        for i, model in enumerate(model_name_list):
            ax = axs[1, i]
            # Label subplot: continue lettering (row 1 letters start at n_models)
            letter = chr(97 + n_models + i)
            ax.set_title(f"({letter}) {model.split('_')[0]} VGs", fontsize=20, loc='left')
            
            # Plot VG scatter using the VG pivot table
            VG_df.plot.scatter(x='obs', y=model, ax=ax, alpha=0.5)
            
            # Axis labels and grid
            ax.set_xlabel('Observed Top-to-Bottom VG', fontsize=16)
            ax.set_ylabel('Simulated Top-to-Bottom VG' if i == 0 else '', fontsize=16)
            ax.tick_params(axis='both', which='major', labelsize=14)
            ax.grid(True)
            
            # Add 1:1 line by computing the min and max values
            min_val = min(VG_df['SVSim_sim'].min(), VG_df['obs'].min())
            max_val = max(VG_df['SVSim_sim'].max(), VG_df['obs'].max())

            ax.plot([min_val, max_val], [min_val, max_val], color='black',
                    linestyle='--', label='1:1 line')
            
            # Annotate Pearson correlation for VG
            corr_vg = VG_df['obs'].corr(VG_df[model])
            corr_vg = f'{corr_vg:.3f}' if corr_vg < 0.1 else f'{corr_vg:.2f}'

            # Get the slope & intercept for the regression line for VG using linregress
            # extract as floats
            x = VG_df['obs'].astype(float)
            y = VG_df[model].astype(float)

            # mask out any pairs where either is NaN
            mask = x.notna() & y.notna()

            # run linregress on the clean data
            res = linregress(x[mask], y[mask])

            # pull slope & intercept
            intercept_vg = res.intercept

            slope_vg = f'{res.slope:.3f}' if res.slope < 0.1 else f'{res.slope:.2f}'

            # Annotate the correlation, slope, and intercept
            ax.annotate('Pearson $r$: ' + f'{corr_vg}\nSlope: {slope_vg}\nIntercept: {intercept_vg:.1e}', xy=(0.95, 0.01), xycoords='axes fraction',
                        fontsize=12, ha='right', va='bottom')
            
            # Add legend on the first scatter plot of this row
            if i == 0:
                ax.legend(fontsize=14)


        # --- Row 3: VG Histograms ---
        for i, model in enumerate(model_name_list):
            ax = axs[2, i]
            # Label subplot: continue lettering (row 2 letters start at 2*n_models)
            letter = chr(97 + 2 * n_models + i)
            ax.set_title(f"({letter}) {model.split('_')[0]} VG Histogram", fontsize=20, loc='left')
            
            # Plot histograms: Observed in red and Simulated in blue
            VG_df['obs'].plot.hist(ax=ax, bins=75, alpha=0.5, color='red', label='Observed')
            VG_df[model].plot.hist(ax=ax, bins=75, alpha=0.5, color='blue', label='Simulated')
            
            # Formatting
            ax.set_xlabel('Top-to-Bottom VG', fontsize=16)
            ax.tick_params(axis='both', which='major', labelsize=14)
            ax.grid(True)
            if i == 0:
                ax.legend(fontsize=14, loc='lower right')
            
            # Plot vertical lines for means and annotate
            obs_mean = VG_df['obs'].mean()
            sim_mean = VG_df[model].mean()
            ax.axvline(x=obs_mean, color='red', linestyle='--')
            ax.axvline(x=sim_mean, color='k', linestyle='--')
            ax.annotate(f'Obs Mean: {obs_mean:.1e}', xy=(0.95, 0.9), xycoords='axes fraction',
                        fontsize=12, color='red', ha='right')
            ax.annotate(f'Sim Mean: {sim_mean:.1e}', xy=(0.95, 0.81), xycoords='axes fraction',
                        fontsize=12, color='k', ha='right')
        
        # Set a y-label for the first histogram only
        axs[2, 0].set_ylabel('Frequency', fontsize=16)
        # Turn off the ylabel for the other histograms
        for j in range(1, n_models):
            axs[2, j].set_ylabel('')

        # --- Row 4: Freeport Streamflow Scatter Plots ---
        for i, model in enumerate(model_name_list):
            ax = axs[3, i]
            # Label subplot: continue lettering (row 3 letters start at 3*n_models)
            letter = chr(97 + 3 * n_models + i)
            ax.set_title(f"({letter}) {model.split('_')[0]} Freeport Streamflow", fontsize=20, loc='left')

            # Plot Freeport streamflow scatter using the Freeport pivot table
            ax.scatter(freeport_df['obs'], freeport_df[model], color='purple', alpha=0.5,
                    s=15, label='Monthly streamflow')

            # Axis labels and grid
            ax.set_xlabel('Observed Streamflow (km$^3$/month)', fontsize=14)
            ax.set_ylabel('Simulated Streamflow (km$^3$/month)' if i == 0 else '', fontsize=14)
            ax.grid(True)

            # Add 1:1 line based on the combined range of observed and simulated values
            min_val = min(freeport_df['obs'].min(), freeport_df[model].min())
            max_val = max(freeport_df['obs'].max(), freeport_df[model].max())
            ax.plot([min_val, max_val], [min_val, max_val], color='black', linestyle='--',
                    label='1:1 line')

            # if model.split('_')[0] == 'CVHM2':
            # # Hard-wired annotation for CVHM2 (overrides the data-derived stats)
            # corr_str, slope_str, intercept_str = '0.9', '1.3', '-0.28'
            # else:
            # Compute Pearson correlation
            corr_freeport = freeport_df['obs'].corr(freeport_df[model])

            # Compute the slope & intercept for the regression line
            slope_freeport, intercept_freeport = np.polyfit(freeport_df['obs'].astype('float'),
                                                            freeport_df[model].astype('float'), 1)

            corr_str = format_sigfig(corr_freeport)
            slope_str = format_sigfig(slope_freeport)
            intercept_str = format_sigfig(intercept_freeport)

            # Annotate the correlation, slope, and intercept
            ax.annotate('Pearson $r$: ' + f'{corr_str}\n'
                                        f'Slope: {slope_str}\n'
                                        f'Intercept: {intercept_str} km$^3$/mo',
                        xy=(0.95, 0.01), xycoords='axes fraction',
                        fontsize=12, ha='right', va='bottom')

            # Add legend on the C2VSim subplot, upper left
            if i == 1:
                ax.legend(loc='upper left', fontsize=12)

        plt.tight_layout(rect=[0, 0, 1, 0.96])
        if save_path:
            save_fig_png_pdf(plt.gcf(), os.path.join(save_path, 'combined_head_VG_scatter_and_hist'), extra_fmt=fig_fmt)
        plt.show()
        
    def plot_sim_obs_VG_timeseries(self, save_path=None, axs=None, fig_fmt='png'):
        VG_sim_obs_pivot_df = self.VG_sim_obs_pivot_df.copy().reset_index()
        model_name_list = [col for col in VG_sim_obs_pivot_df.columns if col.endswith('_sim')]

        if axs is None:
            # Create a figure to show the timeseries of the VGs
            fig, axs = plt.subplots(1, 3, figsize=(20, 6))
            fig.suptitle('Timeseries Plot of Simulated vs. Observed Top-to-Bottom Monthly VGs', fontsize=24)

        l = 0 # legend flag
        for i, model_name in enumerate(model_name_list):
            ax=axs[i]
            for well_nest_name in VG_sim_obs_pivot_df.Nest.unique():
                try:
                    nest_df = VG_sim_obs_pivot_df[VG_sim_obs_pivot_df['Nest']==well_nest_name].copy()
                    nest_df.Date = pd.to_datetime(nest_df.Date)
                    nest_df.index = nest_df.Date
                    nest_df.obs.plot(ax=ax, alpha=0.35, color='red', label='Observed', legend=True if l==0 else False, zorder=0)                            
                    nest_df[model_name].plot(ax=ax, alpha=0.15, color='blue', label='Simulated', legend=True if l==0 else False)
                    l=1
                except:
                    continue
            ax.set_title(model_name.split('_')[0], fontsize=16)
            ax.set_ylabel('')
            ax.tick_params(axis='x', labelsize=14)
            ax.tick_params(axis='y', labelsize=14)
            ax.grid()
            ax.set_xlabel('', fontsize=16)
            ax.set_xlim(left=pd.to_datetime('1990-01-01')) # set the xmin to be 1990
        axs[0].set_ylabel('VG', fontsize=16)
        if save_path:
            plt.tight_layout()
            save_fig_png_pdf(plt.gcf(), f'{save_path}\\VG_timeseries', extra_fmt=fig_fmt)
        
        if axs is None:
            plt.tight_layout()
            plt.show()

    def plot_sim_obs_metric_boxplots(self, save_path=None):
        """
        Create a multi-row figure showing horizontal boxplots:
        1. Errors (mean error) along the horizontal axis for shallow, deep, and VG.
        2. Pearson correlations (sim vs obs) along the horizontal axis.
        3. Variance metrics along the horizontal axis (including observed).
        4. Internal correlations along the horizontal axis (including observed).
        
        Metrics are displayed along the y-axis.
        """
        attribute_class_list = self.attribute_class_list
        # Separate observed from models
        models = [att_class for att_class in attribute_class_list if att_class.name != 'Observed']

        # Metrics of interest
        error_metrics = ['mean_error_shallow_head_m', 'mean_error_deep_head_m']
        corr_metrics_sim_obs = ['corr_shallow_head', 'corr_deep_head', 'corr_top_bot_VG']
        variance_metrics = ['min_top_bot_VG', 'max_top_bot_VG']
        internal_corr_metrics = ['var_shallow_head_m2', 'var_deep_head_m2']
        # internal_corr_metrics = ['corr_shallow_deep_head', 'min_pairwise_corr']

        # Make a dict of lables for the metrics
        metric_dict = {'mean_error_shallow_head_m': 'Shallow Head',
                        'mean_error_deep_head_m': 'Deep Head',
                        'corr_shallow_head': 'Shallow Head',
                        'corr_deep_head': 'Deep Head',
                        'corr_top_bot_VG': 'Top-to-Bottom VG',
                        'corr_shallow_deep_head': 'Shallow-Deep\nHead Correlation',
                        'min_pairwise_corr': 'Min Layer Pairwise\nVG Correlation',
                        # 'wet_to_dry_diff_shallow': 'Shallow Head',
                        # 'wet_to_dry_diff_deep': 'Deep head',
                        # 'VG_all_data_10th': '10th Percentile',
                        # 'VG_all_data_90th': '90th Percentile',
                        'var_shallow_head_m2': 'Variance\nShallow Head',
                        'var_deep_head_m2': 'Variance\nDeep Head',
                        'min_top_bot_VG': 'Min Top-to-Bottom VG',
                        'max_top_bot_VG': 'Max Top-to-Bottom VG',
                        }
        
        # Prepare sim_vs_obs data (from models only)
        error_data = []
        corr_data = []
        for att_class in models:
            if not hasattr(att_class, 'sim_vs_obs_df'):
                continue
            df = att_class.sim_vs_obs_df
            # Errors
            for m in error_metrics:
                if m in df.columns:
                    for well_nest, val in df[m].dropna().items():
                        error_data.append((att_class.name, m, val))
            # Sim vs obs correlations
            for m in corr_metrics_sim_obs:
                if m in df.columns:
                    for well_nest, val in df[m].dropna().items():
                        corr_data.append((att_class.name, m, val))

        error_df = pd.DataFrame(error_data, columns=['Model', 'Metric', 'Value'])
        corr_sim_obs_df = pd.DataFrame(corr_data, columns=['Model', 'Metric', 'Value'])

        # Prepare metrics data (variance and internal correlation) for all models including observed
        variance_data = []
        internal_corr_data = []
        for att_class in attribute_class_list:
            if not hasattr(att_class, 'metrics_df'):
                continue
            df = att_class.metrics_df
            # Variance
            for m in variance_metrics:
                if m in df.columns:
                    for well_nest, val in df[m].dropna().items():
                        variance_data.append((att_class.name, m, val))
            # Internal correlations
            for m in internal_corr_metrics:
                if m in df.columns:
                    for well_nest, val in df[m].dropna().items():
                        internal_corr_data.append((att_class.name, m, val))

        variance_df = pd.DataFrame(variance_data, columns=['Model', 'Metric', 'Value'])
        internal_corr_df = pd.DataFrame(internal_corr_data, columns=['Model', 'Metric', 'Value'])

        # Plotting
        sns.set_style("whitegrid")
        fig, axes = plt.subplots(nrows=4, ncols=1, figsize=(12, 12))

        model_names = sorted(set(error_df['Model']).union(set(corr_sim_obs_df['Model']),
                                                        set(variance_df['Model']),
                                                        set(internal_corr_df['Model'])))
        palette = sns.color_palette("colorblind", n_colors=len(model_names))
        model_palette = dict(zip(model_names, palette))
        hatch_dict = {m: BOXPLOT_HATCH_CYCLE[i % len(BOXPLOT_HATCH_CYCLE)] for i, m in enumerate(model_names)}

        # 1. Error metrics (horizontal)
        sns.boxplot(data=error_df, y='Metric', x='Value', hue='Model', orient='h', palette=model_palette, saturation=1, showfliers=False, ax=axes[0], legend=False, whis=[10, 90])
        style_boxplot_hue_patches(axes[0], model_palette, hatch_dict)
        axes[0].set_title('Mean Error (Simulated - Observed)')
        axes[0].set_xlabel('Mean Error (m)')
        axes[0].set_ylabel('')

        # 2. Sim vs Obs correlation (horizontal)
        sns.boxplot(data=corr_sim_obs_df, y='Metric', x='Value', hue='Model', orient='h', palette=model_palette, saturation=1, showfliers=False, ax=axes[1], whis=[10, 90])
        style_boxplot_hue_patches(axes[1], model_palette, hatch_dict)
        axes[1].set_title('Correlation Between Simulated & Observed Timeseries Data')
        axes[1].set_xlabel('Correlation Coefficient ($r$)')
        axes[1].set_ylabel('')
        _, _labels = axes[1].get_legend_handles_labels()
        axes[1].legend(handles=[Patch(facecolor=model_palette[lbl], hatch=hatch_dict[lbl],
                                       edgecolor='black', label=lbl) for lbl in _labels],
                        labels=_labels, loc='best')

        # 3. Variance metrics (horizontal, including Observed)
        sns.boxplot(data=variance_df, y='Metric', x='Value', hue='Model', orient='h', palette=model_palette, saturation=1, showfliers=False, ax=axes[2], whis=[10, 90])
        style_boxplot_hue_patches(axes[2], model_palette, hatch_dict)
        axes[2].set_title('Minimum & Maximum Top-to-Bottom VGs (Observed & Simulated)')
        axes[2].set_xlabel('VG')
        axes[2].set_ylabel('')
        _, _labels = axes[2].get_legend_handles_labels()
        axes[2].legend(handles=[Patch(facecolor=model_palette[lbl], hatch=hatch_dict[lbl],
                                       edgecolor='black', label=lbl) for lbl in _labels],
                        labels=_labels, loc='best', ncols=2)

        # 4. Internal correlations (horizontal, including Observed)
        sns.boxplot(data=internal_corr_df, y='Metric', x='Value', hue='Model', orient='h', palette=model_palette, saturation=1, showfliers=False, ax=axes[3], legend=False, whis=[10, 90])
        style_boxplot_hue_patches(axes[3], model_palette, hatch_dict)
        axes[3].set_title('Variance of Shallow & Deep Head Timeseries (Observed & Simulated)')
        axes[3].set_xlabel('Variance ($m^2$)')
        # axes[3].set_title('Internal Correlations: Shallow to Deep & Minimum Pairwise VG (Observed & Simulated)')
        # axes[3].set_xlabel('Correlation Coefficient ($r$)')
        # log scale the x-axis
        axes[3].set_xscale('log')
        axes[3].set_ylabel('')

        for ax_count, axes_row in enumerate(axes):
            axes_row.grid(axis='both')
            # add a horizontal line for each boxplot and metric
            for i, metric in enumerate(axes_row.get_yticklabels()):
                axes_row.axhline(i, color='0.88', linewidth=0.5, zorder=0)
            # rename the y-axis labels
            axes_row.set_yticklabels([metric_dict.get(tick.get_text(), tick.get_text()) for tick in axes_row.get_yticklabels()])
            axes_row.grid(axis='both', zorder=0)
            # add line at zero
            if ax_count < 3:
                axes_row.axvline(0, color='black', linewidth=0.5, zorder=1)

        # Add subplot labels (a), (b), (c), (d)
        subplot_labels = ['(a)', '(b)', '(c)', '(d)']
        for idx, ax in enumerate(axes):
            ax.text(-0.01, 1.05, subplot_labels[idx], transform=ax.transAxes,
                    fontsize=14, fontweight='bold', va='top', ha='right')

        plt.tight_layout(h_pad=3)
        if save_path:
            save_fig_png_pdf(plt.gcf(), f'{save_path}\\metric_boxplots')
        plt.show()

    def plot_observed_boxplots(self, save_path=None):
        """
        Create a multi-row figure showing horizontal boxplots for the nests object only (observed data):
        1. Seasonal head difference metrics
        2. Seasonal VG metrics
        3. Internal correlation metrics

        Annotates median values and adds subplot labels (a), (b), (c).
        """
        nests = self.nests
        seasonal_head_metrics = ['wet_to_dry_diff_shallow', 'wet_to_dry_diff_deep']
        internal_corr_metrics = ['corr_shallow_deep_head', 'min_pairwise_corr']
        seasonal_VG_metrics = ['VG_all_data_10th',
                               'mean_top_bot_VG',
                                'VG_all_data_90th']

        # Metric labels
        metric_dict = {
            'wet_to_dry_diff_shallow': 'Shallow Head',
            'wet_to_dry_diff_deep': 'Deep Head',
            'corr_shallow_deep_head': 'Shallow-Deep\nHead Correlation',
            'min_pairwise_corr': 'Min Layer Pairwise\nVG Correlation',
            'VG_dry_season_mean': 'Dry Season\n(April - September)',
            'VG_wet_season_mean': 'Wet Season\n(October - March)',
            'mean_top_bot_VG': 'Mean Top-to-Bottom VG',
            'VG_all_data_10th': 'Layer-Pair VG\n10th Percentile',
            'VG_all_data_90th': 'Layer-Pair VG\n90th Percentile'
        }

        # Attempt to retrieve data from nests
        seasonal_VG_data = []
        seasonal_head_data = []
        internal_corr_data = []
        if hasattr(nests, 'metrics_gdf'):
            df_metrics = nests.metrics_gdf
            for m in seasonal_head_metrics:
                if m in df_metrics.columns:
                    for _, val in df_metrics[m].dropna().items():
                        seasonal_head_data.append(('Observed', m, val))
            for m in internal_corr_metrics:
                if m in df_metrics.columns:
                    for _, val in df_metrics[m].dropna().items():
                        internal_corr_data.append(('Observed', m, val))
            for m in seasonal_VG_metrics:
                if m in df_metrics.columns:
                    for _, val in df_metrics[m].dropna().items():
                        seasonal_VG_data.append(('Observed', m, val))

        seasonal_head_df = pd.DataFrame(seasonal_head_data, columns=['Model', 'Metric', 'Value']) if seasonal_head_data else pd.DataFrame(columns=['Model', 'Metric', 'Value'])
        internal_corr_df = pd.DataFrame(internal_corr_data, columns=['Model', 'Metric', 'Value']) if internal_corr_data else pd.DataFrame(columns=['Model', 'Metric', 'Value'])
        seasonal_VG_df = pd.DataFrame(seasonal_VG_data, columns=['Model', 'Metric', 'Value']) if seasonal_VG_data else pd.DataFrame(columns=['Model', 'Metric', 'Value'])

        sns.set_style("whitegrid")
        fig, axes = plt.subplots(nrows=3, ncols=1, figsize=(16, 6))
        # set title with the number of wells
        # fig.suptitle(f'Observed Metrics for {len(nests.metrics_gdf.index)} Well Nests', fontsize=16)
        obs_palette = {'Observed': 'c'}

        # Helper function to annotate medians
        def annotate_medians(ax, df, round_decimals=2, unit=''):
            if df.empty:
                return
            # Compute median by metric
            medians = df.groupby('Metric')['Value'].median()
            # Get the order of metrics from the axis
            yticks = ax.get_yticklabels()
            # yticks are in reverse order if vert=False; 
            # Generally, the first label corresponds to top. We'll trust seaborn ordering.
            
            for i, tick in enumerate(yticks):
                metric_name = tick.get_text()
                median_val = medians.get(metric_name, None)
                if median_val is not None:
                    # Get the position (y-coordinate) of the box on the plot
                    # Since it's a horizontal boxplot, we place text to the right of the median line

                    # Percentage of axis range to offset from the median line (e.g., 1% to the left)
                    offset_percent = 0.025

                    # Get the current axis limits
                    xmin, xmax = ax.get_xlim()
                    xrange = xmax - xmin

                    # Compute the offset (negative to shift to the left, positive for right)
                    offset = -offset_percent * xrange

                    ax.text(median_val + offset, i, f"Median {median_val:.{round_decimals}f}{unit}",
                            va='center', ha='center', fontsize=8, color='black', fontweight='bold',
                            bbox=dict(facecolor='white', edgecolor='black', boxstyle='round,pad=0.2'))
        # 1. Seasonal head metrics
        if not seasonal_head_df.empty:
            sns.boxplot(data=seasonal_head_df, y='Metric', x='Value', hue='Model', orient='h', palette=obs_palette, showfliers=False, ax=axes[0], legend=False,whis=[5, 95]
                        )
        axes[0].set_title('Observed Change in Average head from Wet to Dry Seasons')
        axes[0].set_xlabel('Change in head (m)')
        axes[0].set_ylabel('')
        annotate_medians(axes[0], seasonal_head_df, unit=' m', round_decimals=1)

        # 2. Seasonal VG metrics
        if not seasonal_VG_df.empty:
            sns.boxplot(data=seasonal_VG_df, y='Metric', x='Value', hue='Model', orient='h', palette=obs_palette, showfliers=False, ax=axes[1], legend=False, whis=[10, 90])
        axes[1].set_title('Range of Observed VGs')
        axes[1].set_xlabel('VG')
        axes[1].set_ylabel('')
        annotate_medians(axes[1], seasonal_VG_df, round_decimals=3)

        # 3. Internal correlations
        if not internal_corr_df.empty:
            sns.boxplot(data=internal_corr_df, y='Metric', x='Value', hue='Model', orient='h', palette=obs_palette, showfliers=False, ax=axes[2], legend=False, whis=[10, 90])
        axes[2].set_title('Internal Correlations')
        axes[2].set_xlabel('Correlation Coefficient')
        axes[2].set_ylabel('')
        annotate_medians(axes[2], internal_corr_df)

        # Format each axes
        subplot_labels = ['(a)', '(b)', '(c)']
        for idx, axes_row in enumerate(axes):
            axes_row.grid(axis='both')
            # Add a horizontal line per metric
            for i, _ in enumerate(axes_row.get_yticklabels()):
                axes_row.axhline(i, color='0.88', linewidth=0.5, zorder=0)
            # Rename y-axis labels
            axes_row.set_yticklabels([metric_dict.get(tick.get_text(), tick.get_text()) for tick in axes_row.get_yticklabels()])
            # Add vertical line at zero if appropriate
            axes_row.axvline(0, color='black', linewidth=0.5, zorder=1)
            # Add subplot label
            # Place label in the upper-left corner inside the subplot
            axes_row.text(-0.001, 1.09, subplot_labels[idx], transform=axes_row.transAxes, fontsize=14, fontweight='bold', va='top', ha='right')
            # agrid
            axes_row.grid()
        plt.tight_layout()
        if save_path:
            save_fig_png_pdf(plt.gcf(), f'{save_path}\\observed_boxplots')
        plt.show()

    def plot_metric_maps(self, save_path=None, fig_fmt='pdf'):
        # Get the attribute class list
        attribute_class_list = self.attribute_class_list
        project_crs = self.nests.projection
        SVSim = self.SVSim

        # Specify the metrics to plot
        basic_well_nest_metrics = [
            'time_of_record_years',
            'earliest_date_year',
            'num_perfs',
            'avg_perf_length_m',
            'top_perf_mid_ele_m',
            'bottom_perf_mid_ele_m',
            # 'mean_shallow_head_m',
            # 'mean_deep_head_m',
            # 'range_top_bot_VG',
            # 'mean_top_bot_VG',
        ]

        analysis_specfic_well_nest_metrics = [
                                            'mean_shallow_head_m',                                            
                                            # 'wet_to_dry_diff_shallow',
                                            # 'wet_to_dry_diff_deep',
                                            # 'range_top_bot_VG',
                                            'var_shallow_head_m2',
                                            'var_deep_head_m2',
                                            # 'corr_shallow_deep_head',
                                            # 'min_pairwise_corr',
                                            'mean_top_bot_VG',
                                            'VG_all_data_10th',
                                            'VG_all_data_90th',
                                            # 'min_all_VG',
                                            # 'max_all_VG'
                                            # 'min_top_bot_VG',
                                            # 'max_top_bot_VG',
                                            ]

        sim_obs_well_nest_metrics = ['mean_error_shallow_head_m',
                                        'mean_error_deep_head_m',
                                        'mean_error_top_bot_VG',
                                        'corr_shallow_head',
                                        'corr_deep_head',
                                        'corr_top_bot_VG',
                                    ]

        # Set up dicts for all the bins and cmaps and lables
        metric_label_dict = { 'time_of_record_years': 'Timespan of Data Record',
                                'top_perf_mid_ele_m': 'Top Screen Midpoint',
                                'bottom_perf_mid_ele_m': 'Bottom Screen Midpoint',
                                'num_perfs': 'Number of Screens',
                                'avg_perf_length_m': 'Average Screen Length',
                                'earliest_date_year': 'Earliest Record Year',
                                'mean_shallow_head_m': 'Mean Shallow Head',
                                'mean_deep_head_m': 'Mean Deep Head',
                                'mean_top_bot_VG': 'Mean Top-to-Bottom VG',
                                'var_shallow_head_m2': 'Variance Shallow Head',
                                'var_deep_head_m2': 'Variance Deep Head',
                                'corr_shallow_deep_head': 'Shallow to Deep Head Correlation',
                                'min_pairwise_corr': 'Min. Pairwise Layer VG Correlation',
                                'mean_error_shallow_head_m': 'Mean Error Shallow Head',
                                'mean_error_deep_head_m': 'Mean Error Deep Head',
                                'mean_error_top_bot_VG': 'Mean Error Top-Bottom VG',
                                'corr_shallow_head': 'Shallow Head Correlation',
                                'corr_deep_head': 'Deep Head Correlation',
                                'corr_top_bot_VG': 'Top-to-Bottom VG Correlation',
                                'min_top_bot_VG': 'Min. Top-to-Bottom VG',
                                'max_top_bot_VG': 'Max Top-to-Bottom VG',
                                'min_all_VG': 'Min. Layer-Pair VG',
                                'max_all_VG': 'Max. Layer-Pair VG',
                                'VG_all_data_10th': '10th Percentile Layer-Pair VG',
                                'VG_all_data_90th': '90th Percentile Layer-Pair VG',
                                'range_top_bot_VG': 'VG Range',
                                'wet_to_dry_diff_shallow': 'Avg. Shallow Head Wet-Dry Diff.',
                                'wet_to_dry_diff_deep': 'Avg. Deep Head Wet-Dry Diff.'
                            }

        cbar_label_dict = { 'time_of_record_years': 'Years',
                            'top_perf_mid_ele_m': 'Screen\nMidpoint\n($m$ AMSL)',
                            'bottom_perf_mid_ele_m': 'Screen\nMidpoint\n($m$ AMSL)',
                            'num_perfs': 'Number\n of Screens',
                            'avg_perf_length_m': 'Avg. Screen\nLength\n($m$)',
                            'earliest_date_year': 'Date',
                            'mean_shallow_head_m': 'Head\n($m$ AMSL)',
                            'mean_deep_head_m': 'Head\n($m$ AMSL)',
                            'mean_top_bot_VG': 'VG',
                            'var_shallow_head_m2': 'Variance\n($m^2$)',
                            'var_deep_head_m2': 'Variance\n($m^2$)',
                            'corr_shallow_deep_head': 'Pearson $r$',
                            'min_pairwise_corr': 'Pearson $r$',
                            'mean_error_shallow_head_m': 'Error ($m$)',
                            'mean_error_deep_head_m': 'Error ($m$)',
                            'mean_error_top_bot_VG': 'Error (-)',
                            'corr_shallow_head': 'Pearson $r$',
                            'corr_deep_head': 'Pearson $r$',
                            'corr_top_bot_VG': 'Pearson $r$',
                            'min_top_bot_VG': 'VG',
                            'max_top_bot_VG': 'VG',
                            'min_all_VG': 'VG',
                            'max_all_VG': 'VG',
                            'VG_all_data_10th': 'VG',
                            'VG_all_data_90th': 'VG',
                            'range_top_bot_VG': 'VG',
                            'wet_to_dry_diff_shallow': '$\\Delta$ Head\n($m$)',
                            'wet_to_dry_diff_deep': '$\\Delta$ Head\n($m$)'
                        }
        
        bins_dict = {
            'time_of_record_years': [0, 10, 15, 20, 25, 30, 40],
            'top_perf_mid_ele_m': [-406, -300, -200, -100, -50, 0, 25, 50, 100, 125],
            'bottom_perf_mid_ele_m': [-406, -300, -200, -100, -50, 0, 25, 50, 100, 125],
            'num_perfs': [3, 4, 5, 6],
            'avg_perf_length_m': [2, 3, 4, 5, 10, 20, 30, 60],
            'earliest_date_year': [1990, 1995, 2000, 2005, 2010, 2015, 2020],
            'mean_shallow_head_m': [-3, 0, 25, 50, 75, 100, 130],
            'mean_deep_head_m': [-10, -5, 0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 120, 130],
            'var_shallow_head_m2': [0.1, 1, 5, 10, 50, 100, 140],
            'var_deep_head_m2': [0.1, 1, 5, 10, 50, 100, 140],
            'corr_shallow_deep_head': [-1, -0.9, -0.8, -0.7, -0.5, -0.2, 0, 0.2, 0.5, 0.7, 0.8, 0.9, 1],
            'min_pairwise_corr': [-1, -0.9, -0.8, -0.7, -0.5, -0.2, 0, 0.2, 0.5, 0.7, 0.8, 0.9, 1],
            'mean_error_shallow_head_m': [-30, -20, -10, -5, -2, -1, 0, 1, 2, 5, 10, 20, 30],
            'mean_error_deep_head_m': [-50, -30, -20, -10, -5, -2, -1, 0, 1, 2, 5, 10, 20, 30, 50],
            'mean_error_top_bot_VG': [-0.2, -0.15, -0.1, -0.05, -0.01, 0, 
                                    0.01, 0.1, 0.2],
            'corr_shallow_head': [-1, -0.9, -0.8, -0.7, -0.5, -0.2, 0, 0.2, 0.5, 0.7, 0.8, 0.9, 1],
            'corr_deep_head': [-1, -0.9, -0.8, -0.7, -0.5, -0.2, 0, 0.2, 0.5, 0.7, 0.8, 0.9, 1],
            'corr_top_bot_VG': [-1, -0.9, -0.8, -0.7, -0.5, -0.2, 0, 0.2, 0.5, 0.7, 0.8, 0.9, 1],
            'mean_top_bot_VG': [-0.13, -0.1, -0.05, -0.02, -0.01, -0.001,
                    0.001, 0.01, 0.02, 0.05, 0.1, 0.54],
            'VG_all_data_10th': [-0.13, -0.1, -0.05, -0.02, -0.01, -0.001,
                    0.001, 0.01, 0.02, 0.05, 0.1, 0.54],
            'VG_all_data_90th': [-0.13, -0.1, -0.05, -0.02, -0.01, -0.001,
                    0.001, 0.01, 0.02, 0.05, 0.1, 0.54],
            'min_all_VG':  [-1.1, -0.1, -0.05, -0.02, -0.01, -0.001,
                    0.001, 0.01, 0.02, 0.05, 0.1, 0.92],
            'max_all_VG': [-1.1, -0.1, -0.05, -0.02, -0.01, -0.001,
                    0.001, 0.01, 0.02, 0.05, 0.1, 0.92],
            # 'mean_top_bot_VG': [-0.25, -0.1, -0.05, -0.03, -0.02, -0.01, 0,
            #         0.01, 0.05, 0.1, 0.2, 0.5, 0.75],
            # 'VG_all_data_10th': [-0.25, -0.1, -0.05, -0.03, -0.02, -0.01, 0,
            #         0.01, 0.05, 0.1, 0.2, 0.5, 0.75],
            # 'VG_all_data_90th': [-0.25, -0.1, -0.05, -0.03, -0.02, -0.01, 0,
            #         0.01, 0.05, 0.1, 0.2, 0.5, 0.75],
            'range_top_bot_VG': [0, 0.001, 0.01, 0.05, 0.1, 0.2, 0.25, 0.3],
            'wet_to_dry_diff_shallow': [-2, -1.5, -1, -0.75, -0.5, -0.25, 0, 0.5, 1, 2, 5, 10, 20],
            'wet_to_dry_diff_deep': [-2, -1.5, -1, -0.75, -0.5, -0.25, 0, 0.5, 1, 2, 5, 10, 20]
                    }
        
        cmap_dict = {
            'time_of_record_years': 'viridis',
            'top_perf_mid_ele_m': 'viridis',
            'bottom_perf_mid_ele_m': 'viridis',
            'num_perfs': 'viridis',
            'avg_perf_length_m': 'viridis',
            'earliest_date_year': 'viridis',
            'mean_shallow_head_m': 'viridis',
            'mean_deep_head_m': 'viridis',
            'mean_top_bot_VG': 'RdBu_r',
            'var_shallow_head_m2': 'viridis',
            'var_deep_head_m2': 'viridis',
            'corr_shallow_deep_head': 'RdBu_r',
            'min_pairwise_corr': 'RdBu_r',
            'mean_error_shallow_head_m': 'RdBu_r',
            'mean_error_deep_head_m': 'RdBu_r',
            'mean_error_top_bot_VG': 'RdBu_r',
            'corr_shallow_head': 'RdBu_r',
            'corr_deep_head': 'RdBu_r',
            'corr_top_bot_VG': 'RdBu_r',
            'min_top_bot_VG': 'RdBu_r',
            'max_top_bot_VG': 'RdBu_r',
            'min_all_VG': 'RdBu_r',
            'max_all_VG': 'RdBu_r',
            'VG_all_data_10th': 'RdBu_r',
            'VG_all_data_90th': 'RdBu_r',
            'range_top_bot_VG': 'viridis',
            'wet_to_dry_diff_shallow': 'RdBu_r',
            'wet_to_dry_diff_deep': 'RdBu_r'
        }
                        
        title_dict = {'Well Nest Information': basic_well_nest_metrics,
                        'Analysis-Specific Metrics Evaluated at Each Well Nest': analysis_specfic_well_nest_metrics,
                        'Performance Metrics Evaluated at Each Well Nest': sim_obs_well_nest_metrics}
        
        # function that decides how to present the number to have 2 significant figures
        def sig_fig_values_formatter(x):
            if x < -99:
                return f'{x:.1e}'  # two significant figures in scientific notation
            if x <= -10:
                return f'{x:.0f}' # no decimals for values less than -10
            if x <= -1:
                return f'{x:.1f}'  # one decimal for values between -1 and -10
            if x >= 2099:
                return f'{x:.1e}'  # two significant figures in scientific notation
            if x >= 10:
                return f'{x:.0f}'  # no decimals for values greater than 10
            if x >= 1:
                return f'{x:.1f}'
            return f'{x:.1e}'  # for values between 0.01 and 10, .2g gives two significant figures

        for class_att in attribute_class_list:
            for plot_title, metric_list in title_dict.items():
                if metric_list == sim_obs_well_nest_metrics and class_att.name == 'Observed':
                    continue  # Skip the simulated vs. observed metrics for the observed class
                if metric_list == basic_well_nest_metrics and class_att.name != 'Observed':
                    continue  # Skip the basic well nest metrics for the simulated classes

                metrics_gdf = class_att.sim_vs_obs_gdf if metric_list == sim_obs_well_nest_metrics else class_att.metrics_gdf
                figshape_y = 2 if len(metric_list) > 4 else 1
                figshape_x = int(np.ceil(len(metric_list) / 2)) if figshape_y == 2 else len(metric_list)
                fig, axs = plt.subplots(figshape_y, figshape_x, figsize=(12, 16), sharex=True, sharey=True)
                # fig.suptitle(f'{class_att.name} {plot_title}', fontsize=20)

                for i, metric in enumerate(metric_list):
                    metrics_gdf[metric] = pd.to_numeric(metrics_gdf[metric], errors='coerce')

                    # Apply binning if required
                    if metric in bins_dict:
                        bins = bins_dict[metric]
                        # # if the min val is less than the first bin, add it to the bins
                        # if metrics_gdf[metric].min() < bins[0]:
                        #     bins = [np.round(metrics_gdf[metric].min(), 2)] + bins
                        # # if the max val is greater than the last bin, add it to the bins
                        # if metrics_gdf[metric].max() > bins[-1]:
                        #     bins = bins + [np.round(metrics_gdf[metric].max(), 2)]
                        n_bins = len(bins) - 1  # Number of bins
                        # Generate discrete colors from the colormap
                        cmap = colormaps[cmap_dict[metric]] # Get the colormap

                        colors = cmap(np.linspace(0, 1, n_bins))  # Generate `n_bins` evenly spaced colors
                        discrete_cmap = ListedColormap(colors)  # Create a ListedColormap from the discrete colors
                        norm = BoundaryNorm(bins, n_bins)  # Map bin edges to colors
                        
                    else:
                        discrete_cmap = cmap_dict[metric]
                        norm = None

                    ax = axs.flatten()[i]

                    # Plot the metric data
                    # For signed VG metrics, split by sign so +/- survive greyscale printing
                    # and colorblind viewing (RdBu_r color is retained, but shape now
                    # carries sign as a redundant encoding).
                    sign_marker_metrics = {'mean_top_bot_VG', 'VG_all_data_10th', 'VG_all_data_90th'}
                    if metric in sign_marker_metrics:
                        # Values within the near-zero bin (matches the bins_dict -0.001/0.001
                        # edge) get a neutral circle rather than a triangle, since they're
                        # neither meaningfully positive nor negative.
                        neutral_mask = metrics_gdf[metric].abs() <= 0.001
                        pos_gdf = metrics_gdf[~neutral_mask & (metrics_gdf[metric] > 0)]
                        neg_gdf = metrics_gdf[~neutral_mask & (metrics_gdf[metric] < 0)]
                        neutral_gdf = metrics_gdf[neutral_mask]
                        if not pos_gdf.empty:
                            pos_gdf.plot(column=metric, ax=ax, cmap=discrete_cmap, norm=norm,
                                        legend=False, zorder=10, markersize=45, marker='v',
                                        edgecolor='black', linewidth=0.4)
                        if not neg_gdf.empty:
                            neg_gdf.plot(column=metric, ax=ax, cmap=discrete_cmap, norm=norm,
                                        legend=False, zorder=10, markersize=45, marker='^',
                                        edgecolor='black', linewidth=0.4)
                        if not neutral_gdf.empty:
                            neutral_gdf.plot(column=metric, ax=ax, cmap=discrete_cmap, norm=norm,
                                        legend=False, zorder=10, markersize=35, marker='o',
                                        edgecolor='black', linewidth=0.4)
                        # Only annotate the bottom-right panel (last metric in this row),
                        # since the marker legend applies to all three VG panels equally.
                        if metric == 'VG_all_data_90th':
                            ax.annotate('▼ > 0.001\n● |VG| ≤ 0.001\n▲ < -0.001',
                                        xy=(0.05, 0.06), xycoords='axes fraction', fontsize=8,
                                        ha='left', va='bottom', multialignment='left')
                    else:
                        metrics_gdf.plot(
                            column=metric,
                            ax=ax,
                            cmap=discrete_cmap,
                            legend=False,
                            zorder=10,
                            norm=norm,
                            markersize=25
                        )

                    # annotate min and max values in the upper right
                    min_metric_val = metrics_gdf[metric].min()
                    max_metric_val = metrics_gdf[metric].max()

                    # Format the min and max values
                    min_metric_val = sig_fig_values_formatter(min_metric_val)
                    max_metric_val = sig_fig_values_formatter(max_metric_val)


                    # if the metric is average length, plot all zero values with a black dot and lable that as "Only Screen Midpoint Info Provided"
                    if metric == 'avg_perf_length_m':
                        metrics_gdf[metrics_gdf[metric] == 0].plot(ax=ax, color='black', zorder=10, markersize=15)

                        # Plot along the bottom: "Wells with only screen midpoints provided shown in black"
                        ax.annotate('Wells with only screen midpoint\ndata are shown in black', xy=(0.6, 0.03), xycoords='axes fraction', fontsize=8, ha='center')

                        # replace the min with the next smallest that's not zero
                        min_metric_val = metrics_gdf[metrics_gdf[metric] != 0][metric].min()
                        min_metric_val = sig_fig_values_formatter(min_metric_val)
                        
                    ax.annotate(f'Min: {min_metric_val}', xy=(0.95, 0.965), xycoords='axes fraction', fontsize=10, ha='right')
                    ax.annotate(f'Max: {max_metric_val}', xy=(0.95, 0.925), xycoords='axes fraction', fontsize=10, ha='right')


                    # Add a colorbar
                    sm = plt.cm.ScalarMappable(cmap=discrete_cmap, norm=norm)
                    sm.set_array([])  # No data needed for ScalarMappable
                    cbar = fig.colorbar(sm, ax=ax, shrink=0.7, pad=0.1)

                    # Label the bin edges if bins are defined
                    if metric in bins_dict:
                        cbar.set_ticks(bins)  # Place ticks at bin edges
                        cbar.set_ticklabels([f"{edge}" for edge in bins])  # Use bin edges as labels

                    # Add colorbar label
                    cbar.ax.set_ylabel(cbar_label_dict[metric], rotation=0, verticalalignment='bottom')
                    cbar.ax.yaxis.set_label_coords(0.5, 1.01)  # Adjust label position

                    # Set title and axis properties
                    ax.set_title(metric_label_dict[metric], fontsize=16)
                    # ax.set_axis_off()
                    # label northings and eastings
                    # use the formatter to change from m to km
                    def km_formatter(x, pos):
                        return f'{x/1000:.0f}'
                    ax.xaxis.set_major_formatter(FuncFormatter(km_formatter))
                    ax.yaxis.set_major_formatter(FuncFormatter(km_formatter))
                    ax.set_xlabel('Easting (km)' if i >= figshape_x else '')                                  
                    ax.set_ylabel('Northing (km)' if i % figshape_x == 0 else '')
                    ctx.add_basemap(ax, source=ctx.providers.OpenStreetMap.Mapnik, crs=project_crs)
                    SVSim.subregions_gdf.plot(ax=ax, color='grey',
                                                edgecolor='black',
                                                linewidth=0.5,
                                                alpha=0.4)

                axs.flatten()[-2].annotate('COL 10A', xy=(self.nests.gdf.loc[self.nests.gdf.WELL_NEST_NAME == 'COL 10A Well'].geometry.x[0],
                            self.nests.gdf.loc[self.nests.gdf.WELL_NEST_NAME == 'COL 10A Well'].geometry.y[0]),
                                xytext=(30, 15), textcoords='offset points', zorder=20,
                arrowprops=dict(facecolor='black', arrowstyle='->', edgecolor='black', linewidth=0.5))

                # on the last subplot, add a path with the outline that correseponds to the subregion boundaries
                legend_elements = [Patch(facecolor='grey', edgecolor='k', label='SVSim Subregions', linewidth=0.5, alpha=0.4)]
                axs.flatten()[-1].legend(handles=legend_elements, loc='lower right', fontsize=8)

                # Add lables (a), (b), (c), etc.
                subplot_labels = ['(a)', '(b)', '(c)', '(d)', '(e)', '(f)', '(g)', '(h)', '(i)', '(j)', '(k)', '(l)']
                for idx, ax in enumerate(axs.flatten()):
                    # annotate the subplot with the subplot label
                    ax.text(-0.03, 0.99, subplot_labels[idx], transform=ax.transAxes,
                            fontsize=14, fontweight='bold', va='top', ha='right')
                                                        

                # Turn off unused subplots
                if len(axs.flatten()) > len(metric_list):
                    for j in range(len(metric_list), len(axs.flatten())):
                        axs.flatten()[j].axis('off')

                plt.tight_layout()

                # Save the plot if a save path is provided
                if save_path:
                    save_fig_png_pdf(fig, f'{save_path}\\{class_att.name}_well_nest_metrics_map_{plot_title}', extra_fmt=fig_fmt)
                plt.show()

    def plot_water_table_vg_node_maps(self, date_plot='2015_09', save_path=None, fig_fmt='pdf'):
        # Get the model data from the attribute class list
        CVHM2 = self.CVHM2
        C2VSim = self.C2VSim
        SVSim = self.SVSim
        project_crs = self.nests.projection

        # -------------------------------
        # Set up color binning for water table plots
        # -------------------------------
        water_table_bins = [-13, 0, 25, 50, 75, 100, 125, 150, 520]
        WT_cmap = plt.get_cmap('viridis', len(water_table_bins) - 1)
        WT_norm = colors.BoundaryNorm(boundaries=water_table_bins, ncolors=len(water_table_bins)-1)

        # -------------------------------
        # Set up color binning for VG plots
        # -------------------------------
        VG_bins = [-0.47, -0.1, -0.02, -0.01, -0.001, 0.001, 0.01, 0.02, 0.1, 1.3]
        VG_cmap = plt.get_cmap('coolwarm', len(VG_bins) + 1)
        VG_norm = colors.BoundaryNorm(boundaries=VG_bins, ncolors=len(VG_bins) + 1)

        # -------------------------------
        # Common date and ensuring numeric data
        # -------------------------------

        # Convert time-indexed columns to string format if needed:
        C2VSim.head_top_lay_m_AMSL_gdf.columns = [
            col.strftime('%Y_%m') if isinstance(col, pd.Timestamp) else col 
            for col in C2VSim.head_top_lay_m_AMSL_gdf.columns
        ]
        SVSim.WT_head_elev_m_gdf.columns = [
            col.strftime('%Y_%m') if isinstance(col, pd.Timestamp) else col 
            for col in SVSim.WT_head_elev_m_gdf.columns
        ]

        # Ensure water table data are numeric
        CVHM2.WT_head_elev_m_gdf[date_plot] = CVHM2.WT_head_elev_m_gdf[date_plot].apply(pd.to_numeric)
        C2VSim.head_top_lay_m_AMSL_gdf[date_plot] = C2VSim.head_top_lay_m_AMSL_gdf[date_plot].apply(pd.to_numeric)
        SVSim.WT_head_elev_m_gdf[date_plot] = SVSim.WT_head_elev_m_gdf[date_plot].apply(pd.to_numeric)

        # -------------------------------
        # Create the overall figure: 2 rows x 3 columns
        # Top row: Water Table maps; Bottom row: VG maps
        # -------------------------------
        fig, axes = plt.subplots(nrows=2, ncols=3, figsize=(12, 15), sharex=True, sharey=True)

        # -------------------------------
        # Top row: Water Table maps
        # -------------------------------
        # CVHM2 Water Table
        ax = axes[0, 0]
        CVHM2.WT_head_elev_m_gdf.clip(SVSim.subregions_gdf).plot(
            date_plot, ax=ax, zorder=10, 
            norm=WT_norm,
            legend=False, cmap=WT_cmap,
            edgecolor='none', linewidth=0
        )
        ax.set_title('CVHM2 Water Table')
        # annnotate the min and max in the clipped area
        ax.annotate(f'Min: {CVHM2.WT_head_elev_m_gdf.clip(SVSim.subregions_gdf)[date_plot].min():0.0f}',
                    (0.97, 0.97), xycoords='axes fraction', ha='right')
        ax.annotate(f'Max: {CVHM2.WT_head_elev_m_gdf.clip(SVSim.subregions_gdf)[date_plot].max():0.1e}',
                    (0.97, 0.95), xycoords='axes fraction', ha='right')

        # C2VSim Water Table
        ax = axes[0, 1]
        C2VSim.head_top_lay_m_AMSL_gdf.clip(SVSim.subregions_gdf).plot(
            date_plot, ax=ax, zorder=10, 
            norm=WT_norm,
            markersize=1.5,
            legend=False, 
            cmap=WT_cmap,
        )

        ax.set_title('C2VSim Water Table')
        ax.annotate(f'Min: {C2VSim.head_top_lay_m_AMSL_gdf.clip(SVSim.subregions_gdf)[date_plot].min():0.0f}',
                    (0.97, 0.97), xycoords='axes fraction', ha='right')
        ax.annotate(f'Max: {C2VSim.head_top_lay_m_AMSL_gdf.clip(SVSim.subregions_gdf)[date_plot].max():0.1e}',
                    (0.97, 0.95), xycoords='axes fraction', ha='right')
        

        # SVSim Water Table
        ax = axes[0, 2]
        SVSim.WT_head_elev_m_gdf.clip(SVSim.subregions_gdf).plot(
            date_plot, ax=ax, zorder=10, 
            norm=WT_norm,
            legend=False, cmap=WT_cmap,
            markersize=1.5,
        )
        ax.set_title('SVSim Water Table')
        ax.annotate(f'Min: {SVSim.WT_head_elev_m_gdf.clip(SVSim.subregions_gdf)[date_plot].min():0.0f}',
                    (0.97, 0.97), xycoords='axes fraction', ha='right')
        ax.annotate(f'Max: {SVSim.WT_head_elev_m_gdf.clip(SVSim.subregions_gdf)[date_plot].max():0.1e}',
                    (0.97, 0.95), xycoords='axes fraction', ha='right')

        # Common formatting for top row axes
        for ax in axes[0, :]:
            ax.set_aspect('equal', 'box')
            SVSim.subregions_gdf.plot(ax=ax, color='none', edgecolor='0.2', linewidth=0.6, zorder=11)
            ctx.add_basemap(ax, source=ctx.providers.OpenStreetMap.Mapnik, crs=project_crs, zorder=0)

        # Instead of passing `ax=axes[0, :]`, create a new axis for the top colorbar.
        # The coordinates are in [left, bottom, width, height] in figure normalized units.
        cax0 = fig.add_axes([0.92, 0.55, 0.02, 0.35])  # adjust these values as needed
        fig.colorbar(axes[0, 0].collections[0],
                    cax=cax0,
                    orientation='vertical',
                    label='Water Table (m AMSl)')


        # -------------------------------
        # Bottom row: VG maps
        # -------------------------------
        # CVHM2 VG map
        ax = axes[1, 0]
        CVHM2.VG_nodes_gdf.clip(SVSim.subregions_gdf).plot(
            column=date_plot,
            cmap=VG_cmap,
            norm=VG_norm,
            legend=False,
            ax=ax,
            zorder=10,
            edgecolor='none',
            linewidth=0,
        )
        ax.set_title('CVHM2 VGs (Water Table to L13)')
        ax.annotate(f'Min: {CVHM2.VG_nodes_gdf.clip(SVSim.subregions_gdf)[date_plot].min():0.2f}', 
                    (0.97, 0.97), xycoords='axes fraction', ha='right')
        ax.annotate(f'Max: {CVHM2.VG_nodes_gdf.clip(SVSim.subregions_gdf)[date_plot].max():0.2f}', 
                    (0.97, 0.95), xycoords='axes fraction', ha='right')
        ax.annotate(f'Date: {date_plot}', (0.99, 0.02), xycoords='axes fraction', ha='right')

        # C2VSim VG map
        ax = axes[1, 1]
        C2VSim.VG_nodes_gdf.clip(SVSim.subregions_gdf).plot(
            column=date_plot,
            cmap=VG_cmap,
            norm=VG_norm,
            legend=False,
            ax=ax,
            markersize=1.5,
            zorder=10
        )
        ax.set_title('C2VSim VGs (L1 to L4)')
        ax.annotate(f'Min: {C2VSim.VG_nodes_gdf.clip(SVSim.subregions_gdf)[date_plot].min():0.1e}', 
                    (0.97, 0.97), xycoords='axes fraction', ha='right')
        ax.annotate(f'Max: {C2VSim.VG_nodes_gdf.clip(SVSim.subregions_gdf)[date_plot].max():0.2f}', 
                    (0.97, 0.95), xycoords='axes fraction', ha='right')

        # SVSim VG map
        ax = axes[1, 2]
        SVSim.VG_nodes_gdf.plot(
            column=date_plot,
            cmap=VG_cmap,
            norm=VG_norm,
            legend=False,
            ax=ax,
            markersize=1.5,
            zorder=10
        )
        ax.set_title('SVSim VGs (L1 to L9)')
        ax.annotate(f'Min: {SVSim.VG_nodes_gdf[date_plot].min():0.2f}', 
                    (0.97, 0.97), xycoords='axes fraction', ha='right')
        ax.annotate(f'Max: {SVSim.VG_nodes_gdf[date_plot].max():0.1f}', 
                    (0.97, 0.95), xycoords='axes fraction', ha='right')


        # Define a formatter that converts meters to km
        km_formatter = FuncFormatter(lambda x, pos: f"{x/1000:.0f}")

        # Apply the formatter to the x-axis of the bottom row subplots
        for ax in axes[1, :]:
            ax.set_aspect('equal', 'box')
            SVSim.subregions_gdf.plot(ax=ax, color='none', edgecolor='0.2', linewidth=0.6, zorder=11)
            ctx.add_basemap(ax, source=ctx.providers.OpenStreetMap.Mapnik, crs=project_crs, zorder=0)
            
            ax.xaxis.set_major_formatter(km_formatter)
            ax.set_xlabel('Easting (km)')

        # Apply the formatter to the y-axis of the left column subplots
        for ax in axes[:, 0]:
            ax.yaxis.set_major_formatter(km_formatter)
            ax.set_ylabel('Northing (km)')

        # for the middle and right cols, add subregion background white color
        for ax in axes[1, 1:]:
            SVSim.subregions_gdf.plot(ax=ax, color='white', edgecolor='none', linewidth=0.6, zorder=1)

        # Add point and annotations for cities
        city_gdf = make_city_gdf(project_crs)
        for ax in axes.flatten():
        # for ax in axes[1, :]:
            ax.set_aspect('equal', 'box')
            city_gdf.plot(ax=ax, color='k', edgecolor="white", markersize=15, zorder=14) # Plot the cities of interest
            for x, y, label in zip(city_gdf.geometry.x, city_gdf.geometry.y, city_gdf["City"]):
                ax.annotate(label, xy=(x, y), xytext=(3, 3), # Annotate each city
                            textcoords="offset points", fontsize=7, zorder=13,
                            bbox=dict(boxstyle="round,pad=0.3", edgecolor='none', facecolor='white', alpha=0.65), # white box around the text
                            ) 

        # label the subregions on the final plot
        legend_elements = [Patch(facecolor='white', edgecolor='0.2', label='SVSim Subregions')]
        axes[1, 2].legend(handles=legend_elements, loc='lower right')

        # Create a scalar mappable for the VG colorbar
        sm = plt.cm.ScalarMappable(norm=VG_norm, cmap=VG_cmap)
        sm.set_array([])

        # Create a dedicated axis for the bottom colorbar
        cax1 = fig.add_axes([0.92, 0.1, 0.02, 0.35])  # adjust these values as needed
        fig.colorbar(sm,
                    cax=cax1,
                    orientation='vertical',
                    label='VG').set_ticks(VG_bins)
        
        # cax1.yaxis.set_major_formatter(FuncFormatter('%.2f'))
                    

        # # Add a point and annotation to point out where the COL 10A well nest is
        # axes.flatten()[-2].annotate('COL 10A', xy=(self.nests.gdf.loc[self.nests.gdf.WELL_NEST_NAME == 'COL 10A Well'].geometry.x[0]+5,
        #             self.nests.gdf.loc[self.nests.gdf.WELL_NEST_NAME == 'COL 10A Well'].geometry.y[0]+5),
        #                 xytext=(60, 15), textcoords='offset points', zorder=12,
        # arrowprops=dict(facecolor='black', arrowstyle='->'))
        # axes.flatten()[-2].plot(self.nests.gdf.loc[self.nests.gdf.WELL_NEST_NAME == 'COL 10A Well'].geometry.x[0],
        #             self.nests.gdf.loc[self.nests.gdf.WELL_NEST_NAME == 'COL 10A Well'].geometry.y[0], 'ko', zorder=12,
        #             markersize=3
        #             )
        

        # -------------------------------
        # Label each subplot with letters (a) to (f)
        # -------------------------------
        labels = ['(a)', '(b)', '(c)', '(d)', '(e)', '(f)']
        for ax, lab in zip(axes.flatten(), labels):
            ax.annotate(lab, (0.0, 1.01), xycoords='axes fraction', ha='left', fontsize=12)

        plt.tight_layout(rect=[0, 0, 0.9, 1])  # adjust the right margin for the added colorbars
        if save_path:
            save_fig_png_pdf(fig, f'{save_path}\\water_table_vg_node_maps', extra_fmt=fig_fmt)
        plt.show()

    def plot_effective_K_aniso_maps(self, save_fig_path=None, cmap = 'inferno'):
        # Get the model data from the attribute class list
        CVHM2 = self.CVHM2
        C2VSim = self.C2VSim
        SVSim = self.SVSim
        project_crs = self.nests.projection

        # Define bin boundaries, colormaps, and norms
        Kh_bins = [0, 0.1, 0.5, 1, 5, 10, 15, 20, 68]  # m/d
        Kv_bins = [0, 0.0001, 0.001, 0.01, 0.02, 0.03, 0.04, 0.05, 0.1, 0.5, 1, 5.3]  # m/d
        Kh_over_Kv_bins = [0, 1, 10, 50, 100, 250, 500, 1e3, 1e4, 1e5, 1e6, 2e7]  # unitless

        cmap_Kh = plt.get_cmap(cmap, len(Kh_bins) - 1)
        cmap_Kv = plt.get_cmap(cmap, len(Kv_bins) - 1)
        cmap_Kh_over_Kv = plt.get_cmap(cmap, len(Kh_over_Kv_bins) - 1)
        norm_Kh = colors.BoundaryNorm(boundaries=Kh_bins, ncolors=len(Kh_bins) - 1)
        norm_Kv = colors.BoundaryNorm(boundaries=Kv_bins, ncolors=len(Kv_bins) - 1)
        norm_Kh_over_Kv = colors.BoundaryNorm(boundaries=Kh_over_Kv_bins, ncolors=len(Kh_over_Kv_bins) - 1)

        # Ensure that averaged aquifer parameters are computed
        if not hasattr(C2VSim, 'avg_aquiferParams_gdf'):
            C2VSim.aquifer_params_avg()
        if not hasattr(SVSim, 'avg_aquiferParams_gdf'):
            SVSim.aquifer_params_avg()

        # Create a 3x3 grid of subplots
        fig, axes = plt.subplots(nrows=3, ncols=3, figsize=(9, 17), sharex=True, sharey=True)

        ####################################
        # CVHM2 Plots
        ####################################
        # (a) CVHM2 Kh
        ax = axes[0, 0]
        clipped = CVHM2.parameter_gdf.clip(SVSim.subregions_gdf)
        clipped.plot('Kh_Vertical_Avg_m_d', ax=ax, zorder=10, linewidth=0,
                    edgecolor=None, legend=False, cmap=cmap_Kh, norm=norm_Kh)
        ax.set_title('CVHM2 Effective $K_h$')
        v = clipped['Kh_Vertical_Avg_m_d']
        ax.text(0.98, 0.98,
                f"Min: {v.min():.1e}\nMedian: {v.median():.1f}\nMax: {v.max():.0f}",
                transform=ax.transAxes, ha='right', va='top', fontsize=8,
                bbox=dict(facecolor='white', alpha=0.5, edgecolor='none'))

        # (b) CVHM2 Kv
        ax = axes[1, 0]
        clipped = CVHM2.parameter_gdf.clip(SVSim.subregions_gdf)
        clipped.plot('Kv_Vertical_Avg_m_d', ax=ax, zorder=10, linewidth=0,
                    edgecolor=None, legend=False, cmap=cmap_Kv, norm=norm_Kv)
        ax.set_title('CVHM2 Effective $K_v$')
        v = clipped['Kv_Vertical_Avg_m_d']
        ax.text(0.98, 0.98,
                f"Min: {v.min():.1e}\nMedian: {v.median():.1e}\nMax: {v.max():.1f}",
                transform=ax.transAxes, ha='right', va='top', fontsize=8,
                bbox=dict(facecolor='white', alpha=0.5, edgecolor='none'))

        # (c) CVHM2 Anisotropy
        ax = axes[2, 0]
        clipped = CVHM2.parameter_gdf.clip(SVSim.subregions_gdf)
        clipped.plot('Kv_Kh_Vertical_Anisotropy_Avg', ax=ax, zorder=10, linewidth=0,
                    edgecolor=None, legend=False, cmap=cmap_Kh_over_Kv, norm=norm_Kh_over_Kv)
        ax.set_title('CVHM2 Anisotropy')
        v = clipped['Kv_Kh_Vertical_Anisotropy_Avg']
        ax.text(0.98, 0.98,
                f"Min: {v.min():.2f}\nMedian: {v.median():.0f}\nMax: {v.max():.1e}",
                transform=ax.transAxes, ha='right', va='top', fontsize=8,
                bbox=dict(facecolor='white', alpha=0.5, edgecolor='none'))

        ####################################
        # C2VSim Plots
        ####################################
        # (d) C2VSim Kh
        ax = axes[0, 1]
        clipped = C2VSim.avg_aquiferParams_gdf.clip(SVSim.subregions_gdf)
        clipped.plot('arith_avg_PKH_m_day', ax=ax, zorder=10, legend=False,
                    cmap=cmap_Kh, norm=norm_Kh, markersize=0.4)
        ax.set_title('C2VSim Effective $K_h$')
        v = clipped['arith_avg_PKH_m_day']
        ax.text(0.98, 0.98,
                f"Min: {v.min():.2f}\nMedian: {v.median():.1f}\nMax: {v.max():.0f}",
                transform=ax.transAxes, ha='right', va='top', fontsize=8,
                bbox=dict(facecolor='white', alpha=0.5, edgecolor='none'))

        # (e) C2VSim Kv
        ax = axes[1, 1]
        clipped = C2VSim.avg_aquiferParams_gdf.clip(SVSim.subregions_gdf)
        clipped.plot('harm_avg_PL_m_day', ax=ax, zorder=10, legend=False,
                    cmap=cmap_Kv, norm=norm_Kv, markersize=0.4)
        ax.set_title('C2VSim Effective $K_v$')
        v = clipped['harm_avg_PL_m_day']
        ax.text(0.98, 0.98,
                f"Min: {v.min():.1e}\nMedian: {v.median():.1e}\nMax: {v.max():.1f}",
                transform=ax.transAxes, ha='right', va='top', fontsize=8,
                bbox=dict(facecolor='white', alpha=0.5, edgecolor='none'))

        # (f) C2VSim Anisotropy
        ax = axes[2, 1]
        clipped = C2VSim.avg_aquiferParams_gdf.clip(SVSim.subregions_gdf)
        clipped.plot('vert_anisotropy', ax=ax, zorder=10, legend=False,
                    cmap=cmap_Kh_over_Kv, norm=norm_Kh_over_Kv, markersize=0.4)
        ax.set_title('C2VSim Anisotropy')
        v = clipped['vert_anisotropy']
        ax.text(0.98, 0.98,
                f"Min: {v.min():.1f}\nMedian: {v.median():.0f}\nMax: {v.max():.1e}",
                transform=ax.transAxes, ha='right', va='top', fontsize=8,
                bbox=dict(facecolor='white', alpha=0.5, edgecolor='none'))

        ####################################
        # SVSim Plots
        ####################################
        # (g) SVSim Kh
        ax = axes[0, 2]
        clipped = SVSim.avg_aquiferParams_gdf.clip(SVSim.subregions_gdf)
        clipped.plot('arith_avg_PKH_m_day', ax=ax, zorder=10, legend=False,
                    cmap=cmap_Kh, norm=norm_Kh, markersize=0.4)
        ax.set_title('SVSim Effective $K_h$')
        v = clipped['arith_avg_PKH_m_day']
        ax.text(0.98, 0.98,
                f"Min: {v.min():.1f}\nMedian: {v.median():.0f}\nMax: {v.max():.0f}",
                transform=ax.transAxes, ha='right', va='top', fontsize=8,
                bbox=dict(facecolor='white', alpha=0.5, edgecolor='none'))

        # (h) SVSim Kv
        ax = axes[1, 2]
        clipped = SVSim.avg_aquiferParams_gdf.clip(SVSim.subregions_gdf)
        clipped.plot('harm_avg_PL_m_day', ax=ax, zorder=10, legend=False,
                    cmap=cmap_Kv, norm=norm_Kv, markersize=0.4)
        ax.set_title('SVSim Effective $K_v$')
        v = clipped['harm_avg_PL_m_day']
        ax.text(0.98, 0.98,
                f"Min: {v.min():.1e}\nMedian: {v.median():.1e}\nMax: {v.max():.1f}",
                transform=ax.transAxes, ha='right', va='top', fontsize=8,
                bbox=dict(facecolor='white', alpha=0.5, edgecolor='none'))

        # (i) SVSim Anisotropy
        ax = axes[2, 2]
        clipped = SVSim.avg_aquiferParams_gdf.clip(SVSim.subregions_gdf)
        clipped.plot('vert_anisotropy', ax=ax, zorder=10, legend=False,
                    cmap=cmap_Kh_over_Kv, norm=norm_Kh_over_Kv, markersize=0.4)
        ax.set_title('SVSim Anisotropy')
        v = clipped['vert_anisotropy']
        ax.text(0.98, 0.98,
                f"Min: {v.min():.0f}\nMedian: {v.median():.1e}\nMax: {v.max():.1e}",
                transform=ax.transAxes, ha='right', va='top', fontsize=8,
                bbox=dict(facecolor='white', alpha=0.5, edgecolor='none'))

        ####################################
        # Common Formatting and Basemaps
        ####################################
        for ax in axes.flatten():
            ax.set_aspect('equal', 'box')
            SVSim.subregions_gdf.plot(ax=ax, color='none', edgecolor='k', linewidth=0.2, zorder=11)
            SVSim.subregions_gdf.plot(ax=ax, color='white', edgecolor='none', linewidth=0.2, zorder=1)
            ctx.add_basemap(ax, source=ctx.providers.OpenStreetMap.Mapnik, crs=project_crs, zorder=0)

        for ax in axes[2, :]:
            # convert x-axis to km
            xticks = [tick.get_position()[0] for tick in ax.get_xticklabels()] # get xtick positions
            xtick_labels = [f'{t/1000:0.0f}' for t in xticks] # convert to km
            ax.set_xticklabels(xtick_labels) # set xtick labels
            ax.set_xlabel('Easting (km)')
        for ax in axes[:, 0]:
            # convert y-axis to km
            yticks = [tick.get_position()[1] for tick in ax.get_yticklabels()] # get ytick positions
            ytick_labels = [f'{t/1000:0.0f}' for t in yticks] # convert to km
            ax.set_yticklabels(ytick_labels) # set ytick labels
            ax.set_ylabel('Northing (km)')
            

        legend_elements = [Patch(facecolor='none', edgecolor='k', label='SVSim Subregions', linewidth=0.2)]
        axes[2, 2].legend(handles=legend_elements, loc='lower right', fontsize=8)

        # reduce whitespace vertically between suplots
        plt.subplots_adjust(hspace=0.001)

        ####################################
        # Colorbars
        ####################################
        plt.subplots_adjust(right=0.85)
        cbar_ax_Kh = fig.add_axes([0.87, 0.66, 0.01, 0.2])
        cbar_Kh = fig.colorbar(plt.cm.ScalarMappable(norm=norm_Kh, cmap=cmap_Kh),
                            cax=cbar_ax_Kh, ticks=Kh_bins)
        cbar_Kh.set_label('Effective $K_h$ (m/d)')
        cbar_Kh.ax.set_yticklabels([str(t) for t in Kh_bins])

        cbar_ax_Kv = fig.add_axes([0.87, 0.4, 0.01, 0.2])
        cbar_Kv = fig.colorbar(plt.cm.ScalarMappable(norm=norm_Kv, cmap=cmap_Kv),
                            cax=cbar_ax_Kv, ticks=Kv_bins)
        cbar_Kv.set_label('Effective $K_v$ (m/d)')
        cbar_Kv.ax.set_yticklabels([f'{t:0.1e}' if (t<0.01) and (t>0) else str(t) for t in Kv_bins])

        cbar_ax_Kh_over_Kv = fig.add_axes([0.87, 0.14, 0.01, 0.2])
        cbar_Kh_over_Kv = fig.colorbar(plt.cm.ScalarMappable(norm=norm_Kh_over_Kv, cmap=cmap_Kh_over_Kv),
                                        cax=cbar_ax_Kh_over_Kv, ticks=Kh_over_Kv_bins)
        cbar_Kh_over_Kv.set_label('Vertical Anisotropy (eff $K_h$ / eff $K_v$)')
        anisotropy_tick_lables = [f'{t:0.1e}' if t>999 else str(t) for t in Kh_over_Kv_bins]
        cbar_Kh_over_Kv.ax.set_yticklabels(anisotropy_tick_lables)

        # # Add an annotation for the well nest location
        # axes.flatten()[-5].annotate('COL 10A', xy=(nests.gdf.loc[nests.gdf.WELL_NEST_NAME == 'COL 10A Well'].geometry.x[0]+5,
        #         nests.gdf.loc[nests.gdf.WELL_NEST_NAME == 'COL 10A Well'].geometry.y[0]+5),
        #         xytext=(40, 15), textcoords='offset points', zorder=12,
        # arrowprops=dict(facecolor='black', arrowstyle='->'))
        # axes.flatten()[-5].plot(nests.gdf.loc[nests.gdf.WELL_NEST_NAME == 'COL 10A Well'].geometry.x[0],
        #         nests.gdf.loc[nests.gdf.WELL_NEST_NAME == 'COL 10A Well'].geometry.y[0], 'o', color='k', zorder=12,
        #         markersize=1.5)

        ####################################
        # Subplot Letter Labels
        ####################################
        labels = ['(a)', '(b)', '(c)', '(d)', '(e)', '(f)', '(g)', '(h)', '(i)']
        for ax, lab in zip(axes.flatten(), labels):
            ax.text(-0.09, 1.06, lab, transform=ax.transAxes, fontsize=12, 
                    va='top', ha='left')

        # plt.tight_layout()
        if save_fig_path is not None:
            save_fig_png_pdf(plt.gcf(), f'{save_fig_path}\\Kh_Kv_anisotropy_maps')
        plt.show()

    def plot_all_param_hists(self, save_fig_path=None):

        ## Interpretation for Aquifer Parameter GDF Column Names for IWFM Models
        # NodeID   ;   Groundwater node number
        # PKH  ;   Hydraulic conductivity; [ft/day]
        # PS   ;   Specific storage; [1/ft]
        # PN   ;   Specific yield; [L/L]
        # PV   ;   Aquitard vertical hydraulic conductivity; [ft/day]
        # PL   ;   Aquifer vertical hydraulic conductivity; [ft/day]
        # Layer  ; Vertical model layer

        CVHM2 = self.CVHM2 
        C2VSim = self.C2VSim
        SVSim = self.SVSim
        SV_subregions_gdf = SVSim.subregions_gdf

        # --- Extract & convert parameters ---
        def clean(data): return np.array(data)[(np.array(data) > 0) & ~np.isnan(data)]

        # Check to make sure the aquiferParams_gdf exist and are not empty
        if not hasattr(C2VSim, 'aquiferParams_gdf') or C2VSim.aquiferParams_gdf.empty:
            C2VSim.aquifer_params_avg()
        if not hasattr(SVSim, 'aquiferParams_gdf') or SVSim.aquiferParams_gdf.empty:
            SVSim.aquifer_params_avg()
        if not hasattr(CVHM2, 'parameter_gdf') or CVHM2.parameter_gdf.empty:
            CVHM2.aquifer_params_avg()

        c2vsim_gdf = C2VSim.aquiferParams_gdf.copy().clip(SV_subregions_gdf)
        sy_c2vsim = clean(c2vsim_gdf['PN'].values * 100)
        ss_c2vsim = clean(c2vsim_gdf['PS'].values / 0.3048)
        kh_c2vsim = clean(c2vsim_gdf['PKH'].values * 0.3048)
        kv_c2vsim = clean(c2vsim_gdf['PL'].values * 0.3048)
        aniso_c2vsim = clean(kh_c2vsim / kv_c2vsim)

        svsim_gdf = SVSim.aquiferParams_gdf.copy()
        sy_svsim = clean(svsim_gdf['PN'].values * 100) # convert from L/L to %
        ss_svsim = clean(svsim_gdf['PS'].values / 0.3048) # convert from 1/ft to 1/m
        kh_svsim = clean(svsim_gdf['PKH'].values * 0.3048) # convert from ft/day to m/day
        kv_svsim = clean(svsim_gdf['PL'].values * 0.3048) # convert from ft/day to m/day
        aniso_svsim = clean(kh_svsim / kv_svsim) # divide kh by kv to get anisotropy, unitless

        cvhm2_gdf = CVHM2.parameter_gdf.copy().clip(SV_subregions_gdf)
        cvhm2_gdf = cvhm2_gdf[cvhm2_gdf['active'] == 1] # drop any row where the 'active' column is not 1
        sy_cvhm2, ss_cvhm2, kh_cvhm2, kv_cvhm2 = [], [], [], []
        for lay in range(1, 14):
            if lay in [5, 6, 7]: continue
            kh_vals = clean(cvhm2_gdf[f'Kh_Layer_{lay}_m_d'].values)
            kv_vals = clean(cvhm2_gdf[f'Kv_Layer_{lay}_m_d'].values)
            kh_cvhm2.extend(kh_vals)
            kv_cvhm2.extend(kv_vals)
            if lay in [1, 2, 3, 4, 5]:
                sy_series = cvhm2_gdf[f'Sy_Layer_{lay}_dimensionless']
                sy_vals = clean(sy_series.values * 100)
                sy_cvhm2.extend(sy_vals)
            if lay in [4, 5, 9, 10, 11, 12, 13]:
                ss_vals = clean(cvhm2_gdf[f'Ss_Layer_{lay}_1_per_m'].values)
                ss_cvhm2.extend(ss_vals)
        aniso_cvhm2 = clean(np.array(kh_cvhm2) / np.array(kv_cvhm2))

        # --- Organize data ---
        param_data = {
            'Specific Yield (%)': [sy_c2vsim, sy_svsim, sy_cvhm2],
            'Specific Storage (1/m)': [ss_c2vsim, ss_svsim, ss_cvhm2],
            'Horizontal $K$ (m/day)': [kh_c2vsim, kh_svsim, kh_cvhm2],
            'Vertical $K$ (m/day)': [kv_c2vsim, kv_svsim, kv_cvhm2],
            'Anisotropy ($K_h/K_v$)': [aniso_c2vsim, aniso_svsim, aniso_cvhm2]
        }

        model_labels = ['C2VSim', 'SVSim', 'CVHM2']
        model_colors = ['grey', 'dodgerblue', 'yellow']
        hatch_patterns = ['//', '\\\\', '']

        fig, axs = plt.subplots(5, 1, figsize=(9, 12))

        for ax, (param_name, data_sets) in zip(axs, param_data.items()):
            all_data = np.concatenate(data_sets)
            bin_min, bin_max = np.nanmin(all_data), np.nanmax(all_data)
            # bin_min, bin_max = np.nanpercentile(all_data, 0.5), np.nanpercentile(all_data, 99.5)
            if ('K' in param_name) or ('Specific Storage' in param_name):
                ax.set_xscale('log') # log scale x-axis for K values
                bins = np.logspace(np.log10(bin_min), np.log10(bin_max), 80)
            else:
                bins = np.linspace(bin_min, bin_max, 80)

            for data, label, color, pattern in zip(data_sets, model_labels, model_colors, hatch_patterns):
                median_val = np.nanmedian(data)
                counts, edges = np.histogram(data, bins=bins, density=True)
                percent = counts * 100 * np.diff(edges)
                ax.hist(
                    edges[:-1],
                    bins=edges,
                    weights=percent,
                    alpha=0.5,
                    edgecolor='black',
                    label=f'{label} (median: {median_val:.2g})',
                    color=color,
                    hatch=pattern
                )

            ax.set_title(param_name, fontsize=13)
            ax.set_xlabel(param_name, fontsize=11)
            ax.grid(True, linestyle='--', alpha=0.7)
            ax.legend(fontsize=9)
            ax.set_ylabel('Percent of Values (%)', fontsize=11)

        for i, ax in enumerate(axs): # add (a), (b), (c) labels to the subplots
            ax.annotate(f'({chr(97 + i)})', xy=(-0.02, 1.05), xycoords='axes fraction', fontsize=12)
        fig.suptitle('Aquifer Property Distributions by Model (Sacramento Valley)', fontsize=16)
        plt.tight_layout()

        if save_fig_path:
            save_fig_png_pdf(plt.gcf(), f'{save_fig_path}/Aquifer_Properties_Histograms_SacValley_Cleaned')

        plt.show()

    def plot_well_nest_locations_by_basin(self, basin, save_fig_path="D:\\ympasner\\GSR_HelenDahlke\\VG_result_figures\\well_nest_location_plots"):
        # Prep well nest data
        all_wells = self.nests.gdf.copy()
        # Limit only to wells that where WELL_NEST_NAME is in SVSim.metric_df.index
        all_wells = all_wells[all_wells["WELL_NEST_NAME"].isin(self.SVSim.metrics_df.index)]
        basin_wells = all_wells[all_wells["BASIN_NAME"] == basin]
        other_wells = all_wells[all_wells["BASIN_NAME"] != basin]
        well_nests = sorted(basin_wells["WELL_NEST_NAME"].unique())

        # Colormap
        cmap = colormaps['tab20'].resampled(len(well_nests))
        colors = {nest: mcolors.to_hex(cmap(i)) for i, nest in enumerate(well_nests)}
        
        fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 6))

        # --- Left Panel: Overview of All SVSim Subregions ---
        self.SVSim.subregions_gdf.plot(ax=ax1, facecolor='none', edgecolor='gray', linewidth=1)
        # add legend to lable the subregions
        ax1.legend(handles=[mpatches.Patch(color='gray', label='SVSim Subregions')],
                loc='upper right', fontsize=8, title_fontsize=9)

        # Highlight basin wells by color (no labels here)
        for nest in well_nests:
            gdf = basin_wells[basin_wells["WELL_NEST_NAME"] == nest]
            gdf.plot(ax=ax1, color=colors[nest], markersize=40, edgecolor='black')
        try:
            ctx.add_basemap(ax1, crs=self.SVSim.subregions_gdf.crs, source=ctx.providers.USGS.USTopo)
        except Exception as e:
            try:
                ctx.add_basemap(ax2, crs=self.SVSim.subregions_gdf.crs, source=ctx.providers.OpenStreetMap.Mapnik)
            except Exception as e:
                print(f"Error adding basemap: {e}")
        ax1.set_xlabel("Easting (km)")
        ax1.set_ylabel("Northing (km)")

        # adjust x and y tick lables to be in km
        xticks = [tick.get_position()[0] for tick in ax1.get_xticklabels()] # get xtick positions
        xtick_labels = [f'{t/1000:0.0f}' for t in xticks] # convert to km
        ax1.set_xticklabels(xtick_labels) # set xtick labels

        yticks = [tick.get_position()[1] for tick in ax1.get_yticklabels()] # get ytick positions
        ytick_labels = [f'{t/1000:0.0f}' for t in yticks] # convert to km
        ax1.set_yticklabels(ytick_labels) # set ytick labels

        # --- Right Panel: Zoom-In with Number Labels ---

        for i, nest in enumerate(well_nests):
            gdf = basin_wells[basin_wells["WELL_NEST_NAME"] == nest]
            for pt in gdf.geometry:
                # Outer ring
                ax2.plot(pt.x, pt.y, marker='o', markersize=12,
                        markerfacecolor='1', markeredgecolor=colors[nest], markeredgewidth=3)
                # Center number
                ax2.text(
                        pt.x, pt.y, str(i + 1),
                        fontsize=8, ha='center', va='center', weight='light',
                        bbox=dict(boxstyle="circle,pad=0.25", facecolor='white', edgecolor=colors[nest], linewidth=1)
                    )

        # --- enforce a minimum 10 km × 10 km extent on ax2 ---
        minx, miny, maxx, maxy = basin_wells.total_bounds
        cx, cy = (minx + maxx)/2, (miny + maxy)/2
        span_x = max(maxx - minx, 100_000)
        span_y = max(maxy - miny, 100_000)
        ax2.set_xlim(cx - span_x/2, cx + span_x/2)
        ax2.set_ylim(cy - span_y/2, cy + span_y/2)
        ax2.set_aspect('equal')

        try:
            ctx.add_basemap(ax2, crs=self.SVSim.subregions_gdf.crs, source=ctx.providers.USGS.USTopo)
        except Exception as e:
            try:
                ctx.add_basemap(ax2, crs=self.SVSim.subregions_gdf.crs, source=ctx.providers.OpenStreetMap.Mapnik)
            except Exception as e:
                print(f"Error adding basemap: {e}")
        ax2.set_xlabel("Easting (km)")
        ax2.set_ylabel("Northing (km)")

        # adjust x and y tick lables to be in km
        xticks = [tick.get_position()[0] for tick in ax2.get_xticklabels()] # get xtick positions
        xtick_labels = [f'{t/1000:0.0f}' for t in xticks] # convert to km
        ax2.set_xticklabels(xtick_labels) # set xtick labels

        yticks = [tick.get_position()[1] for tick in ax2.get_yticklabels()] # get ytick positions
        ytick_labels = [f'{t/1000:0.0f}' for t in yticks] # convert to km
        ax2.set_yticklabels(ytick_labels) # set ytick labels

        # # add (a) and (b) labels
        # ax1.text(-0.1, 1.05, '(a)', transform=ax1.transAxes, fontsize=12, va='top', ha='left')
        # ax2.text(-0.1, 1.05, '(b)', transform=ax2.transAxes, fontsize=12, va='top', ha='left')

        # --- Shared Legend ---
        legend_handles = [
            mpatches.Patch(color=colors[nest], label=f"{i + 1}: {nest}")
            for i, nest in enumerate(well_nests)
        ]
        ax2.legend(handles=legend_handles, loc='upper left', bbox_to_anchor=(1.02, 1),
                title=f'{basin} Basin Well Nests', fontsize=8, title_fontsize=9)

        plt.tight_layout()
        # Save the figure. save_fig_path is sometimes passed in with an image
        # extension already attached (e.g. by create_wellnest_docx_report) and
        # sometimes without; save_fig_png_pdf expects an extension-less base
        # and appends its own, so strip one off first if present.
        out_basepath = os.path.splitext(save_fig_path)[0] if os.path.splitext(save_fig_path)[1] else save_fig_path
        save_fig_png_pdf(plt.gcf(), out_basepath)
        plt.close()

    def create_wellnest_docx_report(self, save_path="D:\\ympasner\\GSR_HelenDahlke\\VG_result_figures\\SI_WellNest_Report",
                                        docx_name="WellNest_Supplement.docx"):
            """
            Creates a supplemental Word document where each page contains a report for one well nest,
            including location info, perforation table, 4 maps, and 4x2 timeseries figures.
            """

            # Ensure output directory exists
            os.makedirs(save_path, exist_ok=True)
            temp_fig_dir = os.path.join(save_path, "temp_figs")
            os.makedirs(temp_fig_dir, exist_ok=True)

            # Create document
            doc = Document()
            # Get unique well nest names
            well_nest_list = sorted(self.nests.well_nest_station_df["WELL_NEST_NAME"].unique())
            # Init Fig & Table Numbers
            figure_num = 5
            table_num = 2

            basin_groups = self.nests.well_nest_station_df.groupby("BASIN_NAME")

            for basin, basin_df in basin_groups:
                # check to make sure there are well nests in this basin and those well nests are also in the SVSim data
                basin_df = basin_df[basin_df["WELL_NEST_NAME"].isin(self.SVSim.VG_top_bot_df.columns)]
                # drop na
                basin_df = basin_df.dropna(subset=["WELL_NEST_NAME"])
                # drop duplicates
                basin_df = basin_df.drop_duplicates(subset=["WELL_NEST_NAME"])
                if basin_df.empty:
                    print(f"No well nests found for basin: {basin}. Skipping.")
                else:
                    print(f"Creating report for {basin} Basin with {len(basin_df)} well nests...")
                    # doc.add_heading(f"{basin} Basin", level=2)
                    # doc.add_paragraph(f"Total Number of Well Nests: {len(basin_df)}")
                    # doc.add_paragraph(f"Well Nest(s): {', '.join(sorted(basin_df['WELL_NEST_NAME'].unique()))}\n\n")

                    # Add basin-level map
                    basin_map_path = os.path.join(temp_fig_dir, f'{basin}_BasinMap.png')
                    # check if the map already exists
                    if not os.path.exists(basin_map_path):
                        # If it doesn't exist, use plot_well_nest_locations_by_basin method to create the map
                        try:
                            print(f"    Creating basin map for {basin}...")
                            self.plot_well_nest_locations_by_basin(basin, save_fig_path=basin_map_path)
                        except Exception as e:
                            print(f"Error creating basin map for {basin}: {e}")
                            continue
                    # doc.add_picture(basin_map_path, width=Inches(6.5))
                    p_fig = doc.add_paragraph(style='No Spacing')
                    p_fig.alignment = WD_ALIGN_PARAGRAPH.CENTER  # optional
                    p_fig.add_run().add_picture(basin_map_path, width=Inches(6.5))

                    p_figdoc = doc.add_paragraph(style='Caption')

                    run_bold = p_figdoc.add_run(f"Figure S{figure_num}. ")
                    run_bold.bold = True

                    run_normal = p_figdoc.add_run(f"Map of well nest locations in {basin} Basin, shown with respect to the SVSim model domain (left), and at the basin scale (right)." if len(basin_df) > 1 else f"Map of well nest in {basin} Basin, shown with respect to the SVSim model domain (left), and at the basin scale (right).")
                    run_normal.bold = False   # <-- THIS is the key
                    figure_num += 1
                    # doc.add_paragraph("\n")
                    # doc.add_page_break()

                for well_nest in sorted(basin_df["WELL_NEST_NAME"].unique()):
                        if well_nest in self.SVSim.VG_top_bot_df.columns:
                            print(f'     Working on Well Nest {well_nest}...')
                            try:
                                # Get meta info (county, basin)
                                subset = self.nests.well_nest_station_df[self.nests.well_nest_station_df["WELL_NEST_NAME"] == well_nest]
                                county = subset["COUNTY_NAME"].iloc[0]
                                basin = subset["BASIN_NAME"].iloc[0]
                                # depth = subset.SCREEN_TOP_DEPTH_FT.min() * 0.3048
                                ground_ele = subset.ELEV.mean() * 0.3048

                                # Sort subset so highest screen top ele is first
                                subset = subset.sort_values(by='SCREEN_TOP_ELE_FT', ascending=False)

                                # Title
                                # title = doc.add_heading(well_nest, level=2)
                                # title.alignment = WD_ALIGN_PARAGRAPH.LEFT
                                # doc.add_paragraph(f"Located in {county} County, {basin} Basin, CA")
                                # doc.add_paragraph(f"Ground Surface Elevation: {ground_ele:.1f} m AMSL")
                                # doc.add_paragraph(f"Depth Below Ground Surface of Top Screen: {depth:.1f} m\n\n")

                                # 1. Timeseries plot (head & VG)
                                ts_path = os.path.join(temp_fig_dir, f'{well_nest}_head_VG.png')
                                # check if the timeseries plot already exists
                                if not os.path.exists(ts_path):
                                    # If it doesn't exist, use plot_head_VGs_obs_and_sim method to create the plot
                                    print(f"        Creating head & VG timeseries plot for {well_nest}...")
                                    self.plot_head_VGs_obs_and_sim(well_nest, max_plot_date=pd.to_datetime('2024-09-30'), save_path=temp_fig_dir, show_fig=False, save_formats=('png',))
                                # doc.add_paragraph("\nHead and Vertical Gradient Timeseries:")
                                # doc.add_picture(ts_path, width=Inches(6.5))
                                # # Add figure caption with dynamic microsoft word caption numbering (field codes)
                                # p = doc.add_paragraph(style='Caption')

                                p_fig = doc.add_paragraph(style='No Spacing')
                                p_fig.alignment = WD_ALIGN_PARAGRAPH.CENTER  # optional
                                p_fig.add_run().add_picture(ts_path, width=Inches(6.5))

                                p_figdoc = doc.add_paragraph(style='Caption')

                                # Bold part
                                run_bold = p_figdoc.add_run(f"Figure S{figure_num}. ")
                                run_bold.bold = True

                                # Normal part
                                run_normal = p_figdoc.add_run(
                                    f"Simulated and observed head and VG timeseries at {well_nest}."
                                )
                                run_normal.bold = False

                                # add spacing after figure
                                # doc.add_paragraph("\n")

                                figure_num += 1
                                
                                # 2. Table of perforations
                                table = doc.add_table(rows=1, cols=4, style='Table Grid')
                                hdr_cells = table.rows[0].cells
                                hdr_cells[0].text = 'Station ID'
                                hdr_cells[1].text = 'Screen Top Elevation\n(m AMSL)'
                                hdr_cells[2].text = 'Screen Bottom Elevation\n(m AMSL)'
                                hdr_cells[3].text = 'Total Screen Length\n(m)'

                                for idx, row in subset.iterrows():
                                    cells = table.add_row().cells
                                    cells[0].text = idx
                                    cells[1].text = f"{row['SCREEN_TOP_ELE_FT'] * 0.3048:.2f}"
                                    cells[2].text = f"{row['SCREEN_BOT_ELE_FT'] * 0.3048:.2f}"
                                    cells[3].text = f"{(row['SCREEN_TOP_ELE_FT'] - row['SCREEN_BOT_ELE_FT']) * 0.3048:.2f}"

                                # make the text in the table style to be "No Spacing"
                                for row in table.rows:
                                    for cell in row.cells:
                                        for paragraph in cell.paragraphs:
                                            paragraph.style = 'No Spacing'
                                            # center align the text in the table
                                            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER

                                p = doc.add_paragraph(style='Caption')
                                run_bold = p.add_run(f"Table S{table_num}. ")
                                table_num += 1
                                run_bold.bold = True
                                
                                # create a version of the well nest name without "Well" or "well" in it
                                run_normal = p.add_run(f"Perforation summary for {well_nest} which is located in {basin} Basin, {county} County, California. Ground surface elevation at {well_nest} is {ground_ele:.1f} m AMSL.")

                                run_normal.bold = False
                                # doc.add_paragraph("\n")

                                print(f'        Done! Moving on.\n')
                                # doc.add_page_break()

                            except Exception as e:
                                print(f"        Skipping due to error: {e}\n")
                                continue

            # Save document
            final_docx_path = os.path.join(save_path, docx_name)
            doc.save(final_docx_path)

            ## Optionally clean up temp figs (delete the temp figure folder)
            # shutil.rmtree(temp_fig_dir)

            print(f"Word document saved to: {final_docx_path}")

    def plot_model_aquifer_params_by_layer(model_obj, model_name, output_dir='VG_result_figures\\AquiferParameterMaps'):
        """
        Plots Sy, Ss, Kh, Kv, and anisotropy for a single model by layer.
        Assumes:
        - CVHM2 uses 'Kh_Layer_{n}_m_d', etc. (already in m)
        - C2VSim & SVSim use 'PKH', 'PL', 'PS', 'PN' with ft/day and 1/ft units
        Saves plots to output_dir/model_name/*.png
        """
        os.makedirs(os.path.join(output_dir, model_name), exist_ok=True)

        # Detect which type of model we have
        is_grid_model = hasattr(model_obj, 'parameter_gdf')
        gdf = model_obj.parameter_gdf.copy() if is_grid_model else model_obj.aquiferParams_gdf.copy()

        if gdf is None or gdf.empty:
            print(f"No parameter GDF found for {model_name}.")
            return

        if is_grid_model:
            # CVHM2 style
            layers = list(range(1, 14))
            param_map = {
                'Sy': ('Sy_Layer_{}_dimensionless', '%', lambda x: x * 100),
                'Ss': ('Ss_Layer_{}_1_per_m', '1/m', lambda x: x),
                'Kh': ('Kh_Layer_{}_m_d', 'm/day', lambda x: x),
                'Kv': ('Kv_Layer_{}_m_d', 'm/day', lambda x: x),
            }
        else:
            # SVSim or C2VSim
            layers = sorted(gdf['Layer'].unique())
            param_map = {
                'Sy': ('PN', '%', lambda x: x * 100),
                'Ss': ('PS', '1/m', lambda x: x / 0.3048),  # 1/ft to 1/m
                'Kh': ('PKH', 'm/day', lambda x: x * 0.3048),
                'Kv': ('PL', 'm/day', lambda x: x * 0.3048),
            }

        for param, (col_template, unit, transform) in param_map.items():
            for lay in layers:
                if is_grid_model:
                    col = col_template.format(lay)
                    if col not in gdf.columns:
                        continue
                    gdf['val'] = transform(gdf[col])
                    plot_gdf = gdf.copy()
                else:
                    subset = gdf[gdf['Layer'] == lay].copy()
                    if subset.empty:
                        continue
                    subset['val'] = transform(subset[col_template])
                    plot_gdf = subset

                fig, ax = plt.subplots(figsize=(7, 6))
                plot_gdf.plot(
                    column='val',
                    ax=ax,
                    cmap='viridis',
                    legend=True,
                    scheme='NaturalBreaks',
                    k=5,  # You can tweak this number of bins
                    legend_kwds={'title': f"{param} ({unit})"},
                    missing_kwds={'color': 'lightgrey'},
                    markersize=1 if model_name != 'CVHM2' else None
                )
                ax.set_title(f"{model_name} – {param} – Layer {lay}")
                ax.axis('off')

                fname = f"{param}_Layer{lay}"
                save_fig_png_pdf(plt.gcf(), os.path.join(output_dir, model_name, fname))
                plt.close()

        # Handle anisotropy
        for lay in layers:
            if is_grid_model:
                kh_col = f'Kh_Layer_{lay}_m_d'
                kv_col = f'Kv_Layer_{lay}_m_d'
                if kh_col in gdf.columns and kv_col in gdf.columns:
                    with np.errstate(divide='ignore', invalid='ignore'):
                        gdf['val'] = gdf[kh_col] / gdf[kv_col]
                    plot_gdf = gdf.copy()
                else:
                    continue
            else:
                subset = gdf[gdf['Layer'] == lay].copy()
                if subset.empty:
                    continue
                with np.errstate(divide='ignore', invalid='ignore'):
                    subset['val'] = (subset['PKH'] * 0.3048) / (subset['PL'] * 0.3048)
                plot_gdf = subset

            fig, ax = plt.subplots(figsize=(7, 6))
            plot_gdf.plot(
                column='val',
                ax=ax,
                cmap='viridis',
                legend=True,
                scheme='NaturalBreaks',
                k=5,
                legend_kwds={'title': 'Anisotropy (Kh/Kv)'},
                missing_kwds={'color': 'lightgrey'},
                markersize=1 if model_name != 'CVHM2' else None
            )
            ax.set_title(f"{model_name} – Anisotropy – Layer {lay}")
            ax.axis('off')

            fname = f"Anisotropy_Layer{lay}"
            save_fig_png_pdf(plt.gcf(), os.path.join(output_dir, model_name, fname))
            plt.close()

    def plot_all_models_aquifer_params_by_layer(self, output_dir='VG_result_figures\\AquiferParameterMaps'):
        """
        Wrapper to run plot_model_aquifer_params_by_layer for CVHM2, C2VSim, SVSim
        """

        model_dict = {
            'SVSim': self.SVSim,
            'CVHM2': self.CVHM2,
            'C2VSim': self.C2VSim,
        }
        for name, model in model_dict.items():
                print(f"Plotting parameters for {name}...")
                plot_model_aquifer_params_by_layer(model, name, output_dir=output_dir)