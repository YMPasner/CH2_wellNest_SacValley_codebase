# The basics
import numpy as np
import matplotlib.pyplot as plt
import pandas as pd
import geopandas as gpd

# system imports
import sys
import os

# Special imports
import flopy
import pickle
import imageio.v2 as imageio
from shapely.geometry import Point
from fpdf import FPDF
from matplotlib import patches as mpatches

# Add the directory containing your scripts to sys.path
script_dir = os.path.abspath('C:\\Users\\ympasner\\GSR_HelenDahlke\\pythonScripts\\MAIN_VG_codeBase\\custom_scripts')  # or specify the full path
if script_dir not in sys.path:
    sys.path.append(script_dir)

# Custom imports
from dynamicConnectivity_metrics import *
from VG_metrics import *

# Set working directory
os.chdir('d:\\ympasner\\GSR_HelenDahlke')
print(f'Current working directory: {os.getcwd()}')

# Set paths for multi-model VG results
save_fig_path = f'VG_result_figures\\'

# Set paths for CVHM2 model
CVHM2_model_name = 'CVHM\\CVHM2'
CVHM2_workspace_dir = f'{CVHM2_model_name}'
CVHM2_model_dir = f'{CVHM2_model_name}\\model\\model\\'
CVHM2_output_dir = f'{CVHM2_model_name}\\output\\'

# Set paths for C2VSim model
C2VSim_model_name = 'c2vsimfg_version1.01'
C2VSim_output_dir = os.path.join(C2VSim_model_name, 'Results')

# Set paths for pre-processed well nest data
well_nest_file_dir = 'Obs_WellNest_Data\\nested_wells.shp'

# check if save_fig_path & model_runsexists, if not create them
if not os.path.exists(save_fig_path):
    os.makedirs(save_fig_path)



def read_headsout(file_path, nlay, nrow, ncol, nper):
    pkl_file = file_path.replace('.txt', '.pkl')
    
    # Check if the pickled file exists
    if os.path.exists(pkl_file):
        print(f"Loading data from {pkl_file}")
        with open(pkl_file, 'rb') as f:
            heads_data = pickle.load(f)
    else:
        heads_data = np.zeros((nper, nlay, nrow, ncol), dtype=float)
        i = 0

        with open(file_path, 'r') as file:
            for line in file:
                # Check if the line is a header
                if 'HEAD' in line.split():
                    _, time_step, _, _, _, _, _, layer = line.split()[:8]  # the header data also has nrow and ncol and info on days since start of simulation
                    # print(f'time_step: {time_step}, layer: {layer}')
                    row_counter = 0
                    ele_counter = 0
                else:
                    # get the len of the line
                    line_len = len(line.split())
                    heads_data[int(time_step)-1, int(layer)-1, row_counter, ele_counter:ele_counter+line_len] = line.split()
                    ele_counter += line_len
                    if ele_counter == ncol:
                        ele_counter = 0
                        row_counter += 1

        # replace -999 with nan
        heads_data[heads_data == -9999] = np.nan

        # Save the numpy array to a pickle file for future use
        with open(pkl_file, 'wb') as f:
            pickle.dump(heads_data, f)
            print(f"Data saved to {pkl_file}")

    return heads_data




NLAY,NROW,NCOL,NPER,ITMUNI,LENUNI  = 13,   441,   98,   702,    'DAY',    'METER'  #  from DIS.txt file
DELR = DELC = 1.609330E+03 # grid size from DIS file in meters (equal to one mile)

head_file = os.path.join(CVHM2_output_dir, 'output_modflow', 'headsout.txt')

# Read the data
heads_data = read_headsout(head_file, NLAY, NROW, NCOL, NPER)
# heads_data # shape is timestep, layer, row, col

# # plot head from layer 1, time step 1
# time_step = 0
# layer = 9
# plt.imshow(heads_data[time_step, layer, :, :])
# plt.colorbar()
# plt.title(f'Heads for layer {layer+1} at time step {time_step+1}')
# plt.show()


# create an empty 3D array to store the K values
vertK_array = np.zeros((NLAY, NROW, NCOL))
colK_array = np.zeros((NLAY, NROW, NCOL))
rowK_array = np.zeros((NLAY, NROW, NCOL))
Ss_array = np.zeros((NLAY, NROW, NCOL))

# Load in the K data
for layer in range(NLAY):
    vertK_file = os.path.join(CVHM2_output_dir, 'output_model_arrays', f'PARAM_VKA_G1_L{layer+1}.txt')
    colK_file = os.path.join(CVHM2_output_dir, 'output_model_arrays', f'PARAM_HKC_G1_L{layer+1}.txt')
    rowK_file = os.path.join(CVHM2_output_dir, 'output_model_arrays', f'PARAM_HKR_G1_L{layer+1}.txt')
    Ss_file = os.path.join(CVHM2_output_dir, 'output_model_arrays', f'PARAM_Ss_G1_L{layer+1}.txt')

    vertK_array[layer] = pd.read_csv(vertK_file, sep='\\s+', header=None, skiprows=1).values
    colK_array[layer] = pd.read_csv(colK_file, sep='\\s+', header=None, skiprows=1).values
    rowK_array[layer] = pd.read_csv(rowK_file, sep='\\s+', header=None, skiprows=1).values
    Ss_array[layer] = pd.read_csv(Ss_file, sep='\\s+', header=None, skiprows=1).values

latK_arithMean_array = (colK_array + rowK_array) / 2

lat_vert_K_ratio_array = latK_arithMean_array / vertK_array

# layer_plot = 9
# plt.imshow(np.log10(np.nanmean(lat_vert_K_ratio_array, axis=0)))
# plt.colorbar()
CVHM_GIS_filepath = os.path.join( 'CVHM', 'CVHM2_Setup_Files', 'CVHM2_DIS', 'CVHM2_DIS.shp')

CVHM_GIS = gpd.read_file(CVHM_GIS_filepath)
# project CRS
project_CRS = CVHM_GIS.crs

# Import subregions
CVHM_GIS_Subregion_filepath = os.path.join( 'CVHM', 'CVHM2_Setup_Files', 'CVHM2_21subregion', 'CVHM2_21subregion.shp')
CVHM_GIS_Subregion = gpd.read_file(CVHM_GIS_Subregion_filepath)
CVHM_GIS_Subregion = CVHM_GIS_Subregion.to_crs(project_CRS)

CVHM_GIS_Subregion = CVHM_GIS_Subregion.loc[1:]

# create a 3D array of the elevation of the top of the layers
layer_top_m = np.zeros((NLAY, NROW, NCOL), dtype=float)
for layer_number in range(NLAY):
    dis_top_lay_filepath = f'd:\\ympasner\\GSR_HelenDahlke\\CVHM\\CVHM2\\model\\model\\model_arrays\\lay{layer_number+1}t_m.txt' # elevation of the top of the layer (m)
    dis_top_lay = np.loadtxt(dis_top_lay_filepath) # load the data
    layer_top_m[layer_number, :, :] = dis_top_lay # assign the data to the layer_top_m array

# create 3D arrays of the x and y coordinates of the cells
x = np.arange(0, NCOL * DELR, DELR)
y = np.arange(0, NROW * DELC, DELC)


def VGs_1D_from_heads_elevation_specified_layer_CVHM2(heads_array, layer_ele_array, layer_1='water_table', layer_2=-1):
    # heads_array: 4D array of heads data, [timestep, layer, row, col] (layer is 0 indexed)
    # layer_ele_array: 3D array of the elevation of the top of the layers (or center or bot, just needs to be consistant), [layer, row, col]
    # layer_1: the first layer to calculate the VG for
    # if layer_1 is 'water_table', the to saturated layer for each cell will be used
    # layer_2: the second layer to calculate the VG for
    # if layer_2 is -1, the bottom layer will be used
    # returns: 3D array of the VGs between the two layers, [timestep, row, col]

    pkl_file_path = os.path.join(CVHM2_output_dir, 'VG_analysis_outputs',
                                  f'VG_water_table_to_L{layer_2+1}.pkl' if layer_1 == 'water_table' else f'VG_L{layer_1+1}_to_L{layer_2+1}.pkl')

    if os.path.exists(pkl_file_path): # Check if the pickled file exists and if so, load it
        print(f"Loading data from {pkl_file_path}")
        with open(pkl_file_path, 'rb') as f:
            top_bot_VG_3d = pickle.load(f)

    else: # if the data aren't already saved, do the computation & save the results
        top_bot_VG_3d = np.zeros((heads_array.shape[0], heads_array.shape[2], heads_array.shape[3]), dtype=float) # create an empty 3D array to store the VGs
        for timestep in range(heads_array.shape[0]):
            head_3d_array = heads_array[timestep, :, :, :] # isolate the heads for the timestep
            if layer_1 == 'water_table':
                # create a 2D array of the head of the water table at this timestep (top non-nan value)
                top_lay_head_m = np.array([[head_3d_array[:, row, col][~np.isnan(head_3d_array[:, row, col])][0] if ~np.isnan(head_3d_array[:, row, col]).all() else np.nan 
                                        for col in range(NCOL)] 
                                    for row in range(NROW)])
                
                # create a 2D array of the layer elevation at the water table for this timestep
                top_lay_ele_m = np.array([[layer_ele_array[:, row, col][~np.isnan(head_3d_array[:, row, col])][0] if ~np.isnan(head_3d_array[:, row, col]).all() else np.nan 
                                        for col in range(NCOL)] 
                                    for row in range(NROW)])
            else:
                top_lay_head_m = head_3d_array[layer_1, :, :]
                top_lay_ele_m = layer_ele_array[layer_1, :, :]  

            # create a 2D array of the VGs between the two layers
            change_in_head = top_lay_head_m - head_3d_array[layer_2, :, :]
            change_in_ele = top_lay_ele_m - layer_ele_array[layer_2, :, :]
            top_bot_VG_2d = change_in_head / change_in_ele
            top_bot_VG_3d[timestep, :, :] = top_bot_VG_2d

            # pickle the data
            with open(pkl_file_path, 'wb') as f:
                pickle.dump(top_bot_VG_3d, f)
                print(f"Computed VGs saved to {pkl_file_path}")
    return top_bot_VG_3d


L2_for_VG = 8 # zero-indexed layer number for the second (deeper) layer in the VG calculation
VG_all_times = VGs_1D_from_heads_elevation_specified_layer_CVHM2(heads_data, layer_top_m, layer_1='water_table', layer_2=L2_for_VG)


# # timestep = 0
# start_date = pd.Timestamp('1961-04-01') # model begins in 1961-04-01
# for timestep in range(VG_all_times.shape[0]):
#     time_stamp = start_date + pd.DateOffset(months=timestep)
#     fig, ax = plt.subplots(figsize=(10, 10))
#     plt.imshow(VG_all_times[timestep], cmap='coolwarm', vmin=-1, vmax=1)
#     plt.colorbar(extend='both', shrink=0.8)
#     plt.xticks([])
#     plt.yticks([])
#     plt.title(f'VGs from Water Table to L{L2_for_VG+1}\n{time_stamp.strftime("%Y-%m")}')
#     fig.savefig(os.path.join(CVHM2_output_dir, 
#                              'VG_analysis_outputs',
#                                'VG_gif_figures', 
#                                f'VG_water_table_to_L{L2_for_VG+1}_{time_stamp.strftime("%Y-%m")}.jpeg'))
#     # plt.show()
#     plt.close()

# # create a gif from the images
# images = []
# for filename in os.listdir(os.path.join(CVHM2_output_dir, 'VG_analysis_outputs', 'VG_gif_figures')):
#     if filename.endswith('.jpeg'):
#         images.append(imageio.imread(os.path.join(CVHM2_output_dir, 'VG_analysis_outputs', 'VG_gif_figures', filename)))
# imageio.mimsave(os.path.join(CVHM2_output_dir, 'VG_analysis_outputs', f'VG_water_table_to_L{L2_for_VG+1}.gif'), images, duration=0.5)


# import data
path_to_GIS_file = os.path.join(C2VSim_model_name, 'C2VSimFG-V1_0_GIS','Shapefiles','C2VSimFG_Nodes.shp')
node_gdf = gpd.read_file(path_to_GIS_file)
node_gdf = node_gdf.to_crs(project_CRS)

# clean the dataframe up
node_gdf.index = node_gdf.NodeID
node_gdf = node_gdf.drop(['NodeID','X','Y'], axis=1)


path_to_GIS_file = os.path.join(C2VSim_model_name, 'Preprocessor', 'C2VSimFG_Stratigraphy.dat')
colNames = [ 'NodeID','GSE','A1','L1','A2','L2','A3','L3','A4','L4']
# A is aquiclude thickness [feet]
# L is aquifer thickness [feet]

stratigraphy_df = pd.read_csv(path_to_GIS_file,skiprows=104, sep='\t\t', names=colNames, engine='python', index_col='NodeID')
stratigraphy_df = stratigraphy_df.dropna(how='all', axis=0)
stratigraphy_df.index = stratigraphy_df.index.astype('int')

# Compute distance between aquifer midpoints [feet]
## Includes aquicludes, which are zero everywhere but between L1 & L2 (A2)
stratigraphy_df['deltaZ_L1_and_L2'] = (stratigraphy_df.L1 + stratigraphy_df.L2)/2 + stratigraphy_df.A2
stratigraphy_df['deltaZ_L2_and_L3'] = (stratigraphy_df.L2 + stratigraphy_df.L3)/2 + stratigraphy_df.A3
stratigraphy_df['deltaZ_L3_and_L4'] = (stratigraphy_df.L3 + stratigraphy_df.L4)/2 + stratigraphy_df.A4

# geo-locate the stratigraphy data
stratigraphy_gdf = node_gdf.join(stratigraphy_df)
stratigraphy_gdf = stratigraphy_gdf.dropna(subset=['deltaZ_L1_and_L2'])

# d:\ympasner\GSR_HelenDahlke\c2vsimfg_version1.01\C2VSimFG-V1_0_GIS\Shapefiles\C2VSimFG_Subregions.shp
C2VSim_subregions_filepath = os.path.join(C2VSim_model_name, 'C2VSimFG-V1_0_GIS', 'Shapefiles', 'C2VSimFG_Subregions.shp')
C2VSim_subregions = gpd.read_file(C2VSim_subregions_filepath)
C2VSim_subregions = C2VSim_subregions.to_crs(project_CRS)

# Import aquifer parameters
## Aquifer Parameters in C2VSim
# Import Aquifer parameter data
aquiferParams_input_filePath = 'd:\ympasner\GSR_HelenDahlke\c2vsimfg_version1.01\Simulation\Groundwater\C2VSimFG_Groundwater1974'
# NodeID   ;   Groundwater node number
# PKH  ;   Hydraulic conductivity; [ft/day]
# PS   ;   Specific storage; [1/L]
# PN   ;   Specific yield; [L/L]
# PV   ;   Aquitard vertical hydraulic conductivity; [ft/day]
# PL   ;   Aquifer vertical hydraulic conductivity; [ft/day]

# check if the path exists in pickled format
if os.path.exists(aquiferParams_input_filePath + '.pkl'):
    print(f"Loading data from {aquiferParams_input_filePath + '.pkl'}")
    with open(aquiferParams_input_filePath + '.pkl', 'rb') as f:
        aquiferParams_input_df = pickle.load(f)
    
else:
    nrows_skip = 54957
    nrows = 175674 - 54958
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
aquiferParams_gdf = node_gdf.join(aquiferParams_input_df)

# aquiferParams_input_df

# PKH  ;   Hydraulic conductivity; [ft/day]
# PS   ;   Specific storage; [1/L]
# PN   ;   Specific yield; [L/L]
# PV   ;   Aquitard vertical hydraulic conductivity; [ft/day]
# PL   ;   Aquifer vertical hydraulic conductivity; [ft/day]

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

# assuming input file lists aquifer layers in order, this line lables the four aquifer layers
headAll_df['aquiferLayer'] = np.tile(np.array(range(1, 5)),int(len(headAll_df.index)/4))

# for now, I'm only looking in the first layer, but I'll need to check that all wells are in this layer
head1_df = headAll_df.where(headAll_df.aquiferLayer == 1).dropna(axis = 0, how='all').drop('aquiferLayer', axis=1).astype('f')
head2_df = headAll_df.where(headAll_df.aquiferLayer == 2).dropna(axis = 0, how='all').drop('aquiferLayer', axis=1).astype('f')
head3_df = headAll_df.where(headAll_df.aquiferLayer == 3).dropna(axis = 0, how='all').drop('aquiferLayer', axis=1).astype('f')
head4_df = headAll_df.where(headAll_df.aquiferLayer == 4).dropna(axis = 0, how='all').drop('aquiferLayer', axis=1).astype('f')

springTime_head1_input_df = head1_df.copy()

# Transpose head data to index by node
head1_df.index = head1_df.index.strftime('%Y_%m')
head1_df = head1_df.transpose()

head2_df.index = head2_df.index.strftime('%Y_%m')
head2_df = head2_df.transpose()

head3_df.index = head3_df.index.strftime('%Y_%m')
head3_df = head3_df.transpose()

head4_df.index = head4_df.index.strftime('%Y_%m')
head4_df = head4_df.transpose()

## Note: Positive gradient means down flow, negative means up flow
### Head is in units of feet above mean sea level, and sub is equivalent to (head in layer n) - (head in layer n+1)
vertical_headGrad_L1_L2 = head1_df.sub(head2_df).divide(stratigraphy_df.deltaZ_L1_and_L2, axis=0)
vertical_headGrad_L2_L3 = head2_df.sub(head3_df).divide(stratigraphy_df.deltaZ_L2_and_L3, axis=0)
vertical_headGrad_L3_L4 = head3_df.sub(head4_df).divide(stratigraphy_df.deltaZ_L3_and_L4, axis=0)

# Add geometry to head data by layer
head1_gdf = gpd.GeoDataFrame(head1_df, crs=node_gdf.crs, geometry=node_gdf.geometry)
head2_gdf = gpd.GeoDataFrame(head2_df, crs=node_gdf.crs, geometry=node_gdf.geometry)
head3_gdf = gpd.GeoDataFrame(head3_df, crs=node_gdf.crs, geometry=node_gdf.geometry)
head4_gdf = gpd.GeoDataFrame(head4_df, crs=node_gdf.crs, geometry=node_gdf.geometry)


# Creat vertical head gradient gdf for each layer pair
vertical_headGrad_L1_L2_gdf = gpd.GeoDataFrame(vertical_headGrad_L1_L2, crs=node_gdf.crs, geometry=node_gdf.geometry)
vertical_headGrad_L2_L3_gdf = gpd.GeoDataFrame(vertical_headGrad_L2_L3, crs=node_gdf.crs, geometry=node_gdf.geometry)
vertical_headGrad_L3_L4_gdf = gpd.GeoDataFrame(vertical_headGrad_L3_L4, crs=node_gdf.crs, geometry=node_gdf.geometry)


# for time_stamp in vertical_headGrad_L1_L2_gdf.columns:
#   fig, ax = plt.subplots(figsize=(10, 10))
#   plt.title(f'Vertical Head Gradient L1-L2, {time_stamp}')  # title
#   vertical_headGrad_L1_L2_gdf.plot(time_stamp,
#                                     ax=ax, 
#                                     legend=True,
#                                       cmap='coolwarm', 
#                                       vmin=-1, vmax=1,
#                                       markersize=1)

#   plt.axis('off')
#   plt.savefig(os.path.join(C2VSim_output_dir, 'VG_Figures','GIF', f'Vertical_Head_Gradient_L1_L2_{time_stamp}.jpeg'))
# #   plt.show()
#   plt.close()

# # make a gif of the vertical head gradient images for C2VSim
# images = []
# for filename in os.listdir(os.path.join(C2VSim_output_dir, 'VG_Figures')):
#     if filename.endswith('.jpeg'):
#         images.append(imageio.imread(os.path.join(C2VSim_output_dir, 'VG_Figures', filename)))
# imageio.mimsave(os.path.join(C2VSim_output_dir, 'VG_Figures', 'Vertical_Head_Gradient_L1_L2.gif'), images, duration=0.5)

CVHM2_index_array = np.arange(0, NROW*NCOL).astype(int)
CVHM_GIS_sorted = CVHM_GIS.sort_values(by=['ROW', 'COLUMN_'])

# create empty geodataframe with the same geometry as CVHM2
VG_CVHM2_gdf = gpd.GeoDataFrame(geometry=CVHM_GIS_sorted.geometry)

start_date = pd.Timestamp('1961-04-01') # model begins in 1961-04-01
for timestep in range(VG_all_times.shape[0]):
    time_stamp = start_date + pd.DateOffset(months=timestep)
    time_stamp = time_stamp.strftime("%Y_%m")
    VG_values_flat = VG_all_times[timestep].flatten()
    VG_CVHM2_gdf[time_stamp] = VG_values_flat

# also create gdfs for the K and Ss values
Kv_CVHM2_gdf = gpd.GeoDataFrame(geometry=CVHM_GIS_sorted.geometry) 
Kh_CVHM2_gdf = gpd.GeoDataFrame(geometry=CVHM_GIS_sorted.geometry)
Ss_CVHM2_gdf = gpd.GeoDataFrame(geometry=CVHM_GIS_sorted.geometry)

Kv_CVHM2_gdf['Kv'] = np.nanmean(vertK_array, axis=0).flatten() # make a gdf of the KV over the entire model
Kh_CVHM2_gdf['Kh'] = np.nanmean(latK_arithMean_array, axis=0).flatten()
Ss_CVHM2_gdf['Ss'] = np.nanmean(Ss_array, axis=0).flatten()

Kh_over_Kv_CVHM2_gdf = gpd.GeoDataFrame(geometry=CVHM_GIS_sorted.geometry)
Kh_over_Kv_CVHM2_gdf['Kh_over_Kv'] = Kh_CVHM2_gdf['Kh'] / Kv_CVHM2_gdf['Kv']

# Add cols that convert from m/d to ft/d
Kh_CVHM2_gdf['Kh_ft_d'] = Kh_CVHM2_gdf['Kh'] * 3.28084
Kv_CVHM2_gdf['Kv_ft_d'] = Kv_CVHM2_gdf['Kv'] * 3.28084
Ss_CVHM2_gdf['Ss_ft'] = Ss_CVHM2_gdf['Ss'] * (1/3.28084)

# VG_CVHM2_gdf.plot(time_stamp, cmap='coolwarm', vmin=-1, vmax=1)

# # plot the Kh/Kv ratio in log 10
# Kh_over_Kv_CVHM2_gdf['Kh_over_Kv_log10'] = np.log10(Kh_over_Kv_CVHM2_gdf['Kh_over_Kv'])
# im = Kh_over_Kv_CVHM2_gdf.plot('Kh_over_Kv_log10', cmap='coolwarm')
# # colorbar
# cbar = im.get_figure().colorbar(im.collections[0], ax=im, orientation='vertical')
# cbar.set_label('log10(Kh/Kv)')

# Set paths for folder that holds the data
obs_well_nest_data_path = f'Obs_WellNest_Data\\'

daily_well_nest_df = pd.read_csv(obs_well_nest_data_path + 'gwl-daily.csv', index_col='STATION')
monthly_well_nest_df = pd.read_csv(obs_well_nest_data_path + 'gwl-monthly.csv', index_col='STATION') # Water Surface Elevation in feet above Mean Sea Level (NAVD88) WLM_GSE

quality_codes_df = pd.read_csv(obs_well_nest_data_path + 'gwl-quality_codes.csv', index_col='QUALITY_CODE')
all_stations_df = pd.read_csv(obs_well_nest_data_path + 'gwl-stations.csv', index_col='STATION')
well_nest_stations_df = pd.read_csv(obs_well_nest_data_path + 'gwl-stations_EDITED.csv', index_col='STATION')

# strip off any extra spaces or the word "well" from the station names
well_nest_stations_df['STATION_NAME'] = well_nest_stations_df['WELL_NEST_NAME'].str.strip().str.replace('Well', '').str.strip()

# drop the WELL_NEST_NAME column
well_nest_stations_df = well_nest_stations_df.drop('WELL_NEST_NAME', axis=1)

# use top & bottom of screen data to derive a screen midpoint
well_nest_stations_df['SCREEN_MIDPOINT_ELEV'] = well_nest_stations_df.ELEV - (well_nest_stations_df['SCREEN_TOP_DEPTH_FT'] + well_nest_stations_df['SCREEN_BOT_DEPTH_FT']) / 2

# also calculate the screen top and bottom elevation
well_nest_stations_df['SCREEN_TOP_ELEV'] = well_nest_stations_df.ELEV - well_nest_stations_df['SCREEN_TOP_DEPTH_FT']
well_nest_stations_df['SCREEN_BOT_ELEV'] = well_nest_stations_df.ELEV - well_nest_stations_df['SCREEN_BOT_DEPTH_FT']

# upload the data dictionary to interpret variables
daily_data_dict = pd.read_csv(obs_well_nest_data_path + 'daily-data-dictionary.csv', index_col='column')

# Filter out the nested wells
nested_wells_station_df = well_nest_stations_df[well_nest_stations_df['WELL_TYPE'] == 'Part of a nested/multi-completion well']
monthly_well_nest_df = monthly_well_nest_df[monthly_well_nest_df.index.isin(nested_wells_station_df.index)]

# GeoDataFrame of the nested wells fro LATITUDE and LONGITUDE
nested_wells_gdf = gpd.GeoDataFrame(nested_wells_station_df,
                                     geometry=gpd.points_from_xy(nested_wells_station_df.LONGITUDE, nested_wells_station_df.LATITUDE),
                                     crs='EPSG:4269')
## TODO: Adjust for different lat long datums!

# pivot df to have columns as dates and rows as stations
monthly_well_nest_df['STATION'] = monthly_well_nest_df.index
obs_well_nest_WSE_df = monthly_well_nest_df.pivot(index='STATION', columns='MSMT_DATE', values='WSE')

# Add obs depth to the nested wells
well_nest_gdf = gpd.GeoDataFrame(index=nested_wells_gdf.index, 
                                 geometry=[Point(x, y, z) for x, y, z in zip(nested_wells_gdf.geometry.x, nested_wells_gdf.geometry.y, nested_wells_gdf.SCREEN_MIDPOINT_ELEV)], crs=nested_wells_gdf.crs)

# convert to project CRS
well_nest_gdf = well_nest_gdf.to_crs(project_CRS)

# pivot df to have columns as dates and rows as stations
monthly_well_nest_df['STATION'] = monthly_well_nest_df.index
monthly_well_nest_df['WSE'] = monthly_well_nest_df['WSE'].astype(float) # Make sure the WSE is a float
obs_well_nest_WSE_df = monthly_well_nest_df.pivot(index='STATION', columns='MSMT_DATE', values='WSE')

# Add obs depth to the nested wells data
obs_well_nest_WSE_df['SCREEN_MIDPOINT_ELEV_FT'] = nested_wells_gdf.SCREEN_MIDPOINT_ELEV
obs_well_nest_WSE_df['SCREEN_TOP_ELEV_FT'] = nested_wells_gdf.SCREEN_TOP_ELEV
obs_well_nest_WSE_df['SCREEN_BOT_ELEV_FT'] = nested_wells_gdf.SCREEN_BOT_ELEV

# create gdf
obs_well_nest_WSE_gdf = gpd.GeoDataFrame(obs_well_nest_WSE_df, geometry=well_nest_gdf.geometry)

# covert to project CRS
obs_well_nest_WSE_gdf = obs_well_nest_WSE_gdf.to_crs(project_CRS)

# export the well nest data to a shapefile
nested_wells_gdf.to_file(os.path.join(obs_well_nest_data_path, 'nested_wells.shp'))

CVHM_GIS_Subregion.to_file(os.path.join(obs_well_nest_data_path, 'CVHM_GIS_Subregion.shp'))

fig, axes = plt.subplots(1,2, figsize=(6,5), sharex=True, sharey=True)
# CVHM2
ax = axes[0]
ax.set_title('CVHM2 Subregions')
CVHM_GIS_Subregion.plot(ax=ax, color='lightgrey', edgecolor='black', linewidth=0.5)
obs_well_nest_WSE_gdf.plot(c='m', ax=ax, markersize=1.5, marker='*', alpha=0.8)

# C2VSim
ax = axes[1]
ax.set_title('C2VSim-FG Subregions')
C2VSim_subregions.plot(ax=ax, color='lightgrey', edgecolor='black', linewidth=0.5)
obs_well_nest_WSE_gdf.plot(c='m', ax=ax, markersize=1.5, marker='*', alpha=0.8)

# add legend for well nests
well_nest_patch = mpatches.Patch(color='m', label='Well Nest\nStation Locations', alpha=0.8)
axes[0].legend(handles=[well_nest_patch], loc='lower left', fontsize=8)
# turn off ticks
axes[0].set_xticks([])
axes[0].set_yticks([])
plt.savefig(os.path.join(save_fig_path, 'CVHM2_C2VSimFG_Subregions_with_WellNests.png'))

plt.show()


from sklearn.linear_model import LinearRegression

# get the outline of C2VSim using subregion gdf
C2VSim_subregions['trash'] = 1
C2VSim_outline = C2VSim_subregions.dissolve(by='trash')

# get all the well nests that are in the CVHM2 model using a spatial intersect
obs_well_nest_WSE_in_C2Sim_gdf = obs_well_nest_WSE_gdf.clip(C2VSim_outline)


# creat linear models for each of the stratigraphy layers
# Extract coordinates and GSE values from stratigraphy_gdf
x = stratigraphy_gdf.geometry.x.values
y = stratigraphy_gdf.geometry.y.values

# Combine x and y into a single array of coordinate pairs
points = np.column_stack((x, y))

# create a linear model OLS for GSE
model_GSE = LinearRegression()
model_GSE.fit(points, stratigraphy_gdf['GSE'].values)

# repeat for L1, A1, L2, A2, L3, A3, L4
model_L1 = LinearRegression()
model_L1.fit(points, stratigraphy_gdf['L1'].values)
model_L2 = LinearRegression()
model_L2.fit(points, stratigraphy_gdf['L2'].values)
model_A1 = LinearRegression()
model_A1.fit(points, stratigraphy_gdf['A1'].values)
model_A2 = LinearRegression()
model_A2.fit(points, stratigraphy_gdf['A2'].values)
model_L3 = LinearRegression()
model_L3.fit(points, stratigraphy_gdf['L3'].values)
model_A3 = LinearRegression()
model_A3.fit(points, stratigraphy_gdf['A3'].values)
model_L4 = LinearRegression()
model_L4.fit(points, stratigraphy_gdf['L4'].values)

# Plots obs_well_nest_WSE_in_C2Sim_gdf

fig, ax = plt.subplots(1,1, figsize=(10,10))
C2VSim_subregions.plot(ax=ax, color='lightgrey', edgecolor='black', alpha=0.5)
obs_well_nest_WSE_gdf.plot(ax=ax, color='blue', markersize=2)
obs_well_nest_WSE_in_C2Sim_gdf.plot(ax=ax, color='red', markersize=2)
plt.title('Nested Wells in C2VSim')
plt.axis('off')

# Initialize the results dictionary
results_dict = {}

# Loop over each well nest ID
for well_nest_ID in well_nest_stations_df.STATION_NAME.unique():
    # Get all station IDs associated with the current well nest ID
    station_IDs_temp_list = well_nest_stations_df[well_nest_stations_df.STATION_NAME == well_nest_ID].index.tolist()
    
    screen_data_list = []
    # Collect screen data for each station ID
    for station_ID in station_IDs_temp_list:
        if station_ID in obs_well_nest_WSE_in_C2Sim_gdf.index:
            try:
                # Get screen top and bottom elevations
                screen_top_elev = obs_well_nest_WSE_in_C2Sim_gdf.loc[station_ID, 'SCREEN_TOP_ELEV_FT']
                screen_bot_elev = obs_well_nest_WSE_in_C2Sim_gdf.loc[station_ID, 'SCREEN_BOT_ELEV_FT']
                # Calculate screen midpoint elevation
                screen_mid_elev = (screen_top_elev + screen_bot_elev) / 2
                screen_data_list.append({
                    'station_ID': station_ID,
                    'screen_top_elev': screen_top_elev,
                    'screen_bot_elev': screen_bot_elev,
                    'screen_mid_elev': screen_mid_elev
                })
            except Exception as e:
                print(f'Error getting screen elevations for {station_ID}: {e}')
                continue
        else:
            # Station ID not found in the GeoDataFrame
            continue
    
    if len(screen_data_list) == 0:
        # No valid screens for this well nest ID
        continue
    
    # Use the location of one of the station IDs for interpolation
    station_ID_for_coords = screen_data_list[0]['station_ID']
    well_nest_geometry = obs_well_nest_WSE_in_C2Sim_gdf.loc[station_ID_for_coords, 'geometry']
    well_nest_coords = np.array([well_nest_geometry.x, well_nest_geometry.y]).reshape(1, -1)
    
    # Interpolate the GSE and layer thicknesses at the well nest location
    interp_GSE = model_GSE.predict(well_nest_coords)[0]
    interp_L1 = model_L1.predict(well_nest_coords)[0]  # Thickness of aquifer layer 1
    interp_A1 = model_A1.predict(well_nest_coords)[0]  # Thickness of aquiclude layer 1
    interp_L2 = model_L2.predict(well_nest_coords)[0]  # Thickness of aquifer layer 2
    interp_A2 = model_A2.predict(well_nest_coords)[0]  # Thickness of aquiclude layer 2
    interp_L3 = model_L3.predict(well_nest_coords)[0]  # Thickness of aquifer layer 3
    interp_A3 = model_A3.predict(well_nest_coords)[0]  # Thickness of aquiclude layer 3
    interp_L4 = model_L4.predict(well_nest_coords)[0]  # Thickness of aquifer layer 4
    
    # Compute the layer elevations
    layer_thicknesses = [
        interp_L1 + interp_A1,  # Layer 1 thickness (L1 + A1)
        interp_L2 + interp_A2,  # Layer 2 thickness (L2 + A2)
        interp_L3 + interp_A3,  # Layer 3 thickness (L3 + A3)
        interp_L4               # Layer 4 thickness (L4)
    ]
    layer_names = ['L1', 'L2', 'L3', 'L4']
    layer_numbers = [1, 2, 3, 4]
    
    layer_top = interp_GSE
    layers = []
    
    for i, (thickness, name) in enumerate(zip(layer_thicknesses, layer_names)):
        layer = {}
        layer['layer_number'] = layer_numbers[i]
        layer['layer_name'] = name
        layer['layer_top_elevation'] = layer_top
        layer['layer_bottom_elevation'] = layer_top - thickness
        layer['layer_mid_elevation'] = (layer['layer_top_elevation'] + layer['layer_bottom_elevation']) / 2
        layers.append(layer)
        # Update layer_top for the next layer
        layer_top = layer['layer_bottom_elevation']
    
    # For each layer, find the best-fitting well screen
    layer_screen_mapping = []
    for layer in layers:
        layer_mid_elev = layer['layer_mid_elevation']
        # Calculate the absolute difference between layer midpoint and screen midpoints
        screen_diffs = [
            (abs(layer_mid_elev - screen['screen_mid_elev']), screen['station_ID'], screen['screen_mid_elev'])
            for screen in screen_data_list
        ]
        # Find the screen with the minimal difference
        min_diff, best_station_ID, best_screen_mid_elev = min(screen_diffs, key=lambda x: x[0])
        # If the minimal difference is within the layer boundaries, include the layer
        if layer['layer_bottom_elevation'] <= best_screen_mid_elev <= layer['layer_top_elevation']:
            layer_screen_mapping.append({
                'layer_number': layer['layer_number'],
                'layer_name': layer['layer_name'],
                'layer_mid_elev': layer_mid_elev,
                'layer_top_elev': layer['layer_top_elevation'],
                'layer_bot_elev': layer['layer_bottom_elevation'],
                'station_ID': best_station_ID,
                'screen_mid_elev': best_screen_mid_elev
            })
        else:
            # No screen overlaps with this layer; do not save the layer
            continue
    
    # Only save layers that have an overlapping screen
    if layer_screen_mapping:
        results_dict[well_nest_ID] = {
            'layer_screen_mapping': layer_screen_mapping
        }
    
# # Optionally, print or inspect the results dictionary
# for well_nest_ID, data in results_dict.items():
#     print(f"Well Nest ID: {well_nest_ID}")
#     for mapping in data['layer_screen_mapping']:
#         layer_number = mapping['layer_number']
#         layer_name = mapping['layer_name']
#         layer_mid_elev = mapping['layer_mid_elev']
#         station_ID = mapping['station_ID']
#         screen_mid_elev = mapping['screen_mid_elev']
#         print(f"  Layer {layer_number} ({layer_name}), Layer Midpoint: {layer_mid_elev:.2f}")
#         print(f"    Best-Fitting Station ID: {station_ID}, Screen Midpoint: {screen_mid_elev:.2f}")
#     print()

# Interpolate the water surface elevations (WSE) at the well nests
from sklearn.linear_model import LinearRegression

# Initialize lists to hold the data and column information
WSE_time_series_list = []  # List to hold WSE Series
columns_tuples = []        # List to hold tuples for MultiIndex columns
columns_tuples_stationID = []        # List to hold tuples for MultiIndex columns

# Mapping of layer names to their corresponding head GeoDataFrames
head_layer_name_mapping_dict = {
    'L1': head1_gdf,
    'L2': head2_gdf,
    'L3': head3_gdf,
    'L4': head4_gdf
}

# Loop over each well nest in the results dictionary
for nest_ID, data in results_dict.items():
    # Get the list of layer-screen mappings for this well nest
    layer_screen_mappings = data.get('layer_screen_mapping', [])
    
    if not layer_screen_mappings:
        # Skip if there are no layers associated with this well nest
        continue
    
    # For each layer-screen mapping
    for mapping_dict in layer_screen_mappings:
        station_ID = mapping_dict['station_ID']
        layer_number = mapping_dict['layer_number']
        layer_name = mapping_dict['layer_name']
        midpoint_ele = mapping_dict['screen_mid_elev']  # Screen midpoint elevation
        lay_top_ele = mapping_dict['layer_top_elev']
        lay_bot_ele = mapping_dict['layer_bot_elev']

        # Get the head data GeoDataFrame for the corresponding layer
        head_temp_gdf = head_layer_name_mapping_dict.get(layer_name)
        if head_temp_gdf is None:
            print(f"No head data found for layer {layer_name}")
            continue
        
        # Get the coordinates of the well station
        try:
            well_nest_geometry = obs_well_nest_WSE_gdf.loc[station_ID, 'geometry']
        except KeyError:
            print(f"Station ID {station_ID} not found in obs_well_nest_WSE_gdf")
            continue
        well_nest_coords = np.array([[well_nest_geometry.x, well_nest_geometry.y]])
        
        # Extract model node coordinates from the head GeoDataFrame
        x = head_temp_gdf.geometry.x.values
        y = head_temp_gdf.geometry.y.values
        points = np.column_stack((x, y))
        
        # Prepare a dictionary to store interpolated head values for this station
        interpolated_heads = {}
        
        # Loop over each time stamp (excluding non-time columns)
        for time_stamp in head_temp_gdf.columns:
            if time_stamp == 'geometry':
                continue  # Skip the geometry column
            
            # Get the head values at the current time step
            head_values = head_temp_gdf[time_stamp].values
                   
            # Build the linear regression model
            model_head = LinearRegression()
            model_head.fit(points, head_values)
            
            # Predict the head at the well station
            interp_head = model_head.predict(well_nest_coords)[0]
            
            # Store the interpolated head value
            interpolated_heads[time_stamp] = interp_head
        
        # Convert the interpolated heads to a Pandas Series, indexed by time stamps
        interpolated_heads_series = pd.Series(interpolated_heads)
        
        # Create a tuple for the MultiIndex column
        col_tuple = (
            nest_ID,
            f"{layer_name} ({lay_top_ele:.0f} to {lay_bot_ele:.0f})"
        )

        col_tuple_stationID = (
            nest_ID,
            station_ID,
        )
        
        # Append the interpolated heads series and the corresponding column tuple
        WSE_time_series_list.append(interpolated_heads_series)
        columns_tuples.append(col_tuple)
        columns_tuples_stationID.append(col_tuple_stationID)
    
# After processing, create the DataFrame using the list of Series and the MultiIndex columns
WSE_time_series_C2VSim_df = pd.concat(WSE_time_series_list, axis=1)
WSE_time_series_C2VSim_df_by_stations = pd.concat(WSE_time_series_list, axis=1)

# Create the MultiIndex for the columns
columns = pd.MultiIndex.from_tuples(columns_tuples, names=['nest_ID', 'WSE_info'])
columns_stationID = pd.MultiIndex.from_tuples(columns_tuples_stationID, names=['nest_ID', 'station_ID'])

# Assign the MultiIndex to the DataFrame columns
WSE_time_series_C2VSim_df.columns = columns
WSE_time_series_C2VSim_df_by_stations.columns = columns_stationID

# Display or save the final DataFrame as needed
# print(WSE_time_series_C2VSim_df)
print(WSE_time_series_C2VSim_df_by_stations)

# Create a dict with lay midpoint for each screen
station_to_layer_mid_elev_dict = {} # Dictionary to store the layer mid elevations for each station, stations are cols, layers are rows, values are mid elevations in ft
station_to_layer_number_dict = {}
for nest_ID, data in results_dict.items():
    # Get the list of layer-screen mappings for this well nest
    layer_screen_mappings = data.get('layer_screen_mapping', [])
    temp_dict_elevations = {}
    temp_dict_layer_numbers = {}
    
    if not layer_screen_mappings:
        # Skip if there are no layers associated with this well nest
        continue
    
    # For each layer-screen mapping
    for mapping_dict in layer_screen_mappings:
        if len(layer_screen_mappings) > 1:
            station_ID = mapping_dict['station_ID']
            layer_number = mapping_dict['layer_number']
            layer_name = mapping_dict['layer_name']
            screen_mid_elev = mapping_dict['screen_mid_elev']
            temp_dict_elevations[station_ID] = screen_mid_elev
            temp_dict_layer_numbers[station_ID] = layer_number

    if temp_dict_elevations != {}:
        station_to_layer_mid_elev_dict[nest_ID] = temp_dict_elevations
        station_to_layer_number_dict[nest_ID] = temp_dict_layer_numbers
        

# Compute the vertical gradients (VG) for each well nest using the WSE and layer information

# Initialize lists to hold the data and column information
VG_time_series_list = []  # List to hold VG Series
columns_tuples = []       # List to hold tuples for MultiIndex columns

# Loop over each nest_ID
for nest_ID in station_to_layer_mid_elev_dict.keys():
    station_ID_list = [x for x in station_to_layer_mid_elev_dict[nest_ID].keys()]
    
    # Optionally, sort the station_ID_list by screen_mid_elev descending
    station_ID_list.sort(key=lambda x: station_to_layer_mid_elev_dict[nest_ID][x], reverse=True)
    
    for i, station_ID_top in enumerate(station_ID_list[:-1]):
        station_ID_bot = station_ID_list[i+1]

        layer_number_top = station_to_layer_number_dict[nest_ID][station_ID_top]
        layer_number_bottom = station_to_layer_number_dict[nest_ID][station_ID_bot]

        screen_mid_elev_top = station_to_layer_mid_elev_dict[nest_ID][station_ID_top] # midpoint of the shallower screen
        screen_mid_elev_bottom = station_to_layer_mid_elev_dict[nest_ID][station_ID_bot] # midpoint of the deeper screen

        dz = screen_mid_elev_top - screen_mid_elev_bottom
        if dz == 0:
            print(f"Zero dz between {station_ID_top} and {station_ID_bot} in nest {nest_ID}. Skipping.")
            continue  # Avoid division by zero

        dh = WSE_time_series_C2VSim_df_by_stations[nest_ID][station_ID_top] - WSE_time_series_C2VSim_df_by_stations[nest_ID][station_ID_bot]
        VG = dh / dz

        # Create a tuple for the MultiIndex column
        col_tuple = (
            nest_ID,
            f'L{layer_number_top} to L{layer_number_bottom} ({screen_mid_elev_top:.0f} to {screen_mid_elev_bottom:.0f})'
        )
        
        # Append the VG Series and the corresponding column tuple
        VG_time_series_list.append(VG)
        columns_tuples.append(col_tuple)

# Create a DataFrame from the list of VG Series
VG_time_series_C2VSim_df = pd.concat(VG_time_series_list, axis=1)

# Create a MultiIndex for the columns
VG_time_series_C2VSim_df.columns = pd.MultiIndex.from_tuples(columns_tuples, names=['nest_ID', 'VG_info'])

# Display the resulting DataFrame
print(VG_time_series_C2VSim_df)


# add column colled "Top to Bottom" which computes the VG using the WSE of the shallowest and deepest screens that match with a layer to VG_time_series_C2VSim_df
for nest_ID in WSE_time_series_C2VSim_df.columns.get_level_values(0).unique():
    station_list = WSE_time_series_C2VSim_df_by_stations[nest_ID].columns
    if len(station_list) > 2:
        nest_info_dict_temp = {}
        for mapping in results_dict[nest_ID]['layer_screen_mapping']:
            layer_mid_elev = mapping['layer_mid_elev']
            station_ID = mapping['station_ID']
            nest_info_dict_temp[station_ID] = layer_mid_elev
        top_head = WSE_time_series_C2VSim_df_by_stations[nest_ID][station_list[0]]
        bot_head = WSE_time_series_C2VSim_df_by_stations[nest_ID][station_list[-1]]
        top_screen = nest_info_dict_temp[station_list[0]]
        bot_screen = nest_info_dict_temp[station_list[-1]]
        dz = top_screen - bot_screen
        dh = top_head - bot_head
        VG = dh / dz
        VG_time_series_C2VSim_df[(nest_ID, 'Top to Bottom')] = VG


# save WSE_time_series_C2VSim_df to dir VG_WSE_Obs_CVHM2_WellNest_Formatted_Data
with open (os.path.join('VG_WSE_Obs_C2VSim_WellNest_Formatted_Data', 'WSE_time_series_C2VSim_df.pickle'), 'wb') as handle:
    pickle.dump(WSE_time_series_C2VSim_df, handle, protocol=pickle.HIGHEST_PROTOCOL)

# save VG_time_series_C2VSim_df to dir VG_WSE_Obs_CVHM2_WellNest_Formatted_Data
with open (os.path.join('VG_WSE_Obs_C2VSim_WellNest_Formatted_Data', 'VG_time_series_C2VSim_df.pickle'), 'wb') as handle:
    pickle.dump(VG_time_series_C2VSim_df, handle, protocol=pickle.HIGHEST_PROTOCOL)

    CVHM_GIS_repeat = pd.concat([CVHM_GIS] * NLAY, ignore_index=True)
CVHM_GIS_repeat['LAY'] = np.repeat(np.arange(1, NLAY+1), NROW*NCOL).astype(int)
CVHM_GIS_repeat['ROW'] = CVHM_GIS_repeat['ROW'].astype(int)
CVHM_GIS_repeat['COLUMN_'] = CVHM_GIS_repeat['COLUMN_'].astype(int)
CVHM_GIS_repeat = CVHM_GIS_repeat.rename(columns={'COLUMN_': 'COL'})
CVHM_GIS_repeat['layer_top_elev_m'] = [layer_top_m[layer-1, row-1, col-1] for layer, row, col in zip(CVHM_GIS_repeat.LAY, CVHM_GIS_repeat.ROW, CVHM_GIS_repeat.COL)]
CVHM_GIS_repeat['layer_top_elev_ft'] = CVHM_GIS_repeat['layer_top_elev_m'] * 3.28084

# Use the same CRS as the original GIS data
use_cols = ['LAY', 'ROW', 'COL', 'layer_top_elev_ft', 'geometry']
CVHM2_3D_gdf = gpd.GeoDataFrame(CVHM_GIS_repeat[use_cols], geometry=CVHM_GIS_repeat.geometry, crs=CVHM_GIS_repeat.crs)

# adjust crs
CVHM2_3D_gdf = CVHM2_3D_gdf.to_crs(project_CRS)

# # Plot the first layer
# CVHM2_3D_gdf.where(CVHM2_3D_gdf.LAY == 1).dropna().plot(column='layer_top_elev_ft', legend=True)

def find_closest_layer(screen_top_elev, screen_bot_elev, cell_GIS_info_at_well_nest_gdf):
    # Shift the layer top elevations to get the bottom elevation of each layer
    cell_GIS_info_at_well_nest_gdf['layer_bot_elev_ft'] = cell_GIS_info_at_well_nest_gdf['layer_top_elev_ft'].shift(-1).fillna(-99999)  # A large negative value for the last layer
    cell_GIS_info_at_well_nest_gdf['screen_thickness_ft'] = screen_top_elev - screen_bot_elev
    
    cell_GIS_info_at_well_nest_gdf['overlap_ft'] = np.minimum(screen_top_elev, cell_GIS_info_at_well_nest_gdf['layer_top_elev_ft']) - np.maximum(screen_bot_elev, cell_GIS_info_at_well_nest_gdf['layer_bot_elev_ft'])
    cell_GIS_info_at_well_nest_gdf['overlap_fraction'] = cell_GIS_info_at_well_nest_gdf['overlap_ft'] / cell_GIS_info_at_well_nest_gdf['screen_thickness_ft']

    if cell_GIS_info_at_well_nest_gdf.overlap_fraction.max() <= 0:
        return None, None, None, None, None
    else:    
        # get the layer with the maximum overlap
        closest_layer_df = cell_GIS_info_at_well_nest_gdf.loc[cell_GIS_info_at_well_nest_gdf['overlap_fraction'].idxmax()]
        closest_layer = closest_layer_df.LAY
        # layer midpoint
        layer_top_elev_ft = closest_layer_df['layer_top_elev_ft']
        layer_bot_elev_ft = closest_layer_df['layer_bot_elev_ft']
        layer_midpoint_elev_ft = (layer_top_elev_ft + layer_bot_elev_ft )/ 2
        return closest_layer, layer_top_elev_ft, layer_bot_elev_ft, layer_midpoint_elev_ft, cell_GIS_info_at_well_nest_gdf['overlap_fraction']

## Create CVHM2 dataframe with sim head at well nests locations and depths
CVHM2_time_series = pd.date_range(pd.Timestamp('1961-04-01'), periods=NPER, freq='ME') # create CVHM2 timeseries starting at 1961-04-01
# create an empty dataframe with the CVHM2 time series as the index
CVHM2_sim_WSE_at_well_nest_locs_and_depths_df = pd.DataFrame()
CVHM2_sim_WSE_at_well_nest_locs_and_depths_timeseries_df= pd.DataFrame(index=CVHM2_time_series)

nests_in_CVHM2_domain = []
nests_outside_CVHM2_domain = []
for station_name in well_nest_stations_df.STATION_NAME.unique():
    for well_ID in well_nest_stations_df.where(well_nest_stations_df.STATION_NAME == station_name).dropna(how='all').index:
        # first get the observed data
        try:
            obs_head_data = obs_well_nest_WSE_gdf.loc[well_ID].dropna().iloc[:-4]
            obs_head_data.index = pd.to_datetime(obs_head_data.index)
            # screen_mid_elev = obs_well_nest_WSE_gdf.loc[well_ID].SCREEN_MIDPOINT_ELEV_FT
            screen_top_elev = obs_well_nest_WSE_gdf.loc[well_ID].SCREEN_TOP_ELEV_FT
            screen_bot_elev = obs_well_nest_WSE_gdf.loc[well_ID].SCREEN_BOT_ELEV_FT

            # then get the CVHM2 data
            cell_GIS_info_at_well_nest_gdf = CVHM2_3D_gdf[CVHM2_3D_gdf.intersects(obs_well_nest_WSE_gdf.loc[well_ID].geometry)] # isolate only cells that intersect with the well
            if not cell_GIS_info_at_well_nest_gdf.empty: # if there are cells that intersect with the well
                # get the earliest date in the obs head data
                # earliest_obs_month = obs_head_data.index.min()
                # latest_obs_month = obs_head_data.index.max()

                # if (earliest_obs_month >= pd.Timestamp('2016-09-30')) & (latest_obs_month >= pd.Timestamp('2016-09-30')): # if the earliest & latest obs data is after WY2017
                #     earliest_obs_month = pd.Timestamp('2016-09-30') # We will look at WY2017 and after in the model

                # # create a monthly timeseries between these dates
                # CVHM2_time_series_overlap = pd.date_range(start=earliest_obs_month, end=CVHM2_time_series.max(), freq='ME')
                # # CVHM2_time_series_overlap = CVHM2_time_series[CVHM2_time_series.strftime('%Y-%m').isin(obs_head_data.index.strftime('%Y-%m'))] # list of dates in both CVHM2 and well nest data

                # get the sim head data for the well loc
                sim_head_data = heads_data[:, :, np.nanmin(cell_GIS_info_at_well_nest_gdf.ROW), np.nanmax(cell_GIS_info_at_well_nest_gdf.COL)] # shape is timestep, layer
                # if not np.isnan(CVHM2_time_series_overlap).all(): # if there is overlap between the two time series
                closest_layer, layer_top_elev_ft, layer_bot_elev_ft, layer_midpoint_elev_ft, overlap_fraction = find_closest_layer(screen_top_elev, screen_bot_elev, cell_GIS_info_at_well_nest_gdf) # find the layer with the greatest overlap with the well screens (1-indexed)
                if closest_layer is not None:
                    sim_head_data_m = sim_head_data[:, closest_layer]
                    sim_head_data_ft = sim_head_data_m * 3.28084 # convert to feet from meters
                    sim_head_data_ft_series = pd.Series(sim_head_data_ft, index=CVHM2_time_series)
                    CVHM2_sim_WSE_at_well_nest_locs_and_depths_timeseries_df.loc[:, well_ID] = sim_head_data_ft_series.astype('float') # save simulated head data to the dataframe
                    
                    CVHM2_sim_WSE_at_well_nest_locs_and_depths_df.loc['LAY_MID_ELEV', well_ID] = layer_midpoint_elev_ft # save the layer top elevation to the dataframe
                    CVHM2_sim_WSE_at_well_nest_locs_and_depths_df.loc['LAY_TOP_ELEV', well_ID] = layer_top_elev_ft # save the layer top elevation to the dataframe
                    CVHM2_sim_WSE_at_well_nest_locs_and_depths_df.loc['LAY_BOT_ELEV', well_ID] = layer_bot_elev_ft # save the layer top elevation to the dataframe
                    CVHM2_sim_WSE_at_well_nest_locs_and_depths_df.loc['LAY_NUM', well_ID] = int(closest_layer) # save the layer number to the dataframe

                    # CVHM2_sim_WSE_at_well_nest_locs_and_depths_df.loc['screen_mid_elev_ft_AMSL', well_ID] = screen_mid_elev # save the screen midpoint elevation to the dataframe
                    CVHM2_sim_WSE_at_well_nest_locs_and_depths_df.loc['screen_top_elev_ft_AMSL', well_ID] = screen_top_elev
                    CVHM2_sim_WSE_at_well_nest_locs_and_depths_df.loc['screen_bot_elev_ft_AMSL', well_ID] = screen_bot_elev

                    CVHM2_sim_WSE_at_well_nest_locs_and_depths_df.loc['screen_overlap_fraction', well_ID] = overlap_fraction.max() # save the overlap fraction to the dataframe
                    CVHM2_sim_WSE_at_well_nest_locs_and_depths_df.loc['station_name', well_ID] = station_name
        except Exception as e:
            print(f'Error with well {well_ID}: {e}')

# create dicts with min and max values for C2VSim and CVHM2
c2vsim_min_max = {'min': vertical_headGrad_L1_L2_gdf.drop('geometry', axis=1, inplace=False).min().min(), 'max': vertical_headGrad_L1_L2_gdf.drop('geometry', axis=1, inplace=False).max().max()}
cvhm2_min_max = {'min': np.nanmin(VG_all_times), 'max': np.nanmax(VG_all_times)}

# print
print(f'C2VSim min and max: {c2vsim_min_max}')
print(f'CVHM2 min and max: {cvhm2_min_max}')


plot_min = -0.3
plot_max = 0.3
domain_CVHM_gdf = CVHM_GIS_Subregion.to_crs(project_CRS).where(CVHM_GIS_Subregion.CVHM2_zone <= 9).dropna()
domain_CVHM_gdf['Trash'] = 1
domain_CVHM_gdf = domain_CVHM_gdf.dissolve(by='Trash')

domain_C2VSim_gdf = C2VSim_subregions.to_crs(project_CRS).where(C2VSim_subregions.SubRegion < 10).dropna()
domain_C2VSim_gdf['Trash'] = 1
domain_C2VSim_gdf = domain_C2VSim_gdf.dissolve(by='Trash')

# timestep = 0
start_date = pd.Timestamp('1961-04-01') # CVHM2 begins in 1961-04-01
for timestep in [653]:
# for timestep in range(VG_all_times.shape[0]):
    time_stamp = start_date + pd.DateOffset(months=timestep)
    time_stamp = time_stamp.strftime("%Y_%m")
    # print(time_stamp)
    if time_stamp in vertical_headGrad_L1_L2_gdf.columns:
        fig, axes = plt.subplots(1, 2, figsize=(10,8), sharex=True, sharey=True)
        fig.suptitle('Well Nest Locations & Simulated VGs from Water Table to bottom of CClay', fontsize=16)

        # annotate info about the layers used in the subtitle
        fig.text(0.5, 0.05, f'Layers Used for VG Computation -- CVHM2: Water Table to L9, C2VSim-FG: L1 to L2', ha='center', va='center', fontsize=12)


        ##### LEFT PLOT #####
        ax = axes[0]
        ax.set_title('CVHM2')
        # plot well nest locations
        # domain_CVHM_gdf.plot(ax=ax, color='lightgrey', edgecolor='black', alpha=0.5)
        VG_CVHM2_gdf.to_crs(project_CRS).clip(domain_C2VSim_gdf).plot(time_stamp,
                           ax=ax, cmap='coolwarm',
                             vmin=plot_min, vmax=plot_max)

        ##### RIGHT PLOT #####
        ax = axes[1]
        ax.set_title('C2VSim-FG')
        vertical_headGrad_L1_L2_gdf.to_crs(project_CRS).clip(domain_C2VSim_gdf).plot(time_stamp,
                                ax=ax, 
                                cmap='coolwarm', 
                                vmin=plot_min, vmax=plot_max,
                                markersize=1)

        for ax in axes:
            ax.axis('off')
            obs_well_nest_WSE_in_C2Sim_gdf.to_crs(project_CRS).plot(ax=ax, color='k', markersize=2, zorder=10)
            domain_C2VSim_gdf.plot(ax=ax, color='lightgrey', edgecolor='black', alpha=0.5, zorder=0)

        
        # add a color bar on it's own to the right
        cax = fig.add_axes([0.92, 0.2, 0.02, 0.6])
        sm = plt.cm.ScalarMappable(cmap='coolwarm', norm=plt.Normalize(vmin=plot_min, vmax=plot_max))
        sm._A = []
        cbar = fig.colorbar(sm, cax=cax)
        cbar.set_label('Vertical Gradient [m/m]')


        # annotate the time stamp
        plt.annotate(f'Time: {time_stamp}', (0.075, 0.075), xycoords='figure fraction', ha='center', va='center')

        plt.savefig(os.path.join(save_fig_path,f'Vertical_Head_Gradient_C2VSim_vs_CVHM2_{time_stamp}_VG_SacValley.jpeg'), transparent=True)

        plt.show()
        # plt.close()
# Average Aquifer Parameters for the top three layers of the C2VSim model & re-georeference
C2VSim_node_geo_series = aquiferParams_gdf.geometry
C2VSim_node_geo_series = C2VSim_node_geo_series[~C2VSim_node_geo_series.index.duplicated(keep='first')] # drop rows with duplicate index
aquiferParams_gdf.loc[aquiferParams_gdf.PV == 0, 'PV'] = np.nan # for any PV value that is 0, set it to nan
aquiferParams_top_three_lays_gdf = aquiferParams_gdf.where(aquiferParams_gdf.Layer.isin([1,2,3])).dropna(how='all')
aquiferParams_top_three_lays_gdf = aquiferParams_top_three_lays_gdf.reset_index(drop=True) # rest the index so it's not the node id

# group by the layer and get the mean value for each parameter
aquiferParams_top_three_lays_avg_gdf = aquiferParams_top_three_lays_gdf[['PKH','PS',	'PN', 'PV','PL','NodeID']].groupby(['NodeID']).mean()
aquiferParams_top_three_lays_avg_gdf = gpd.GeoDataFrame(aquiferParams_top_three_lays_avg_gdf, geometry=C2VSim_node_geo_series, crs=aquiferParams_gdf.crs)

def annotate_min_max(ax, gdf, column_name, units='', transform_crs=True, log_scale=False):
    # Get the data being plotted
    if transform_crs:
        plot_data = gdf.to_crs(project_CRS).clip(domain_CVHM_gdf)
    else:
        plot_data = gdf.clip(domain_CVHM_gdf)
    # Extract the data column
    data = plot_data[column_name].dropna()
    # Calculate min, max, median values
    min_value = data.min()
    max_value = data.max()
    median_value = data.median()
    if log_scale:
        # If data is log-transformed, convert back to original scale for annotation
        min_value_annot = 10 ** min_value
        max_value_annot = 10 ** max_value
        median_value_annot = 10 ** median_value
    else:
        min_value_annot = min_value
        max_value_annot = max_value
        median_value_annot = median_value
    
    # Format numbers: float unless smaller than 1e-3, then use scientific notation
    def format_number(value):
        if abs(value) >= 1000:
            return f"{value:,.0f}"
        elif abs(value) < 1e-3:
            return f"{value:.2e}"
        elif abs(value) < 10:
            return f"{value:.2f}"
        else:
            return f"{value:.0f}"
     
    min_text = f"Min: {format_number(min_value_annot)} {units}"
    median_text = f"Median: {format_number(median_value_annot)} {units}"
    max_text = f"Max: {format_number(max_value_annot)} {units}"
    
    # Get axis limits
    xlim = ax.get_xlim()
    ylim = ax.get_ylim()
    # Place text annotations
    # Min text
    ax.text(
        0.75,
        0.98,
        min_text,
        transform=ax.transAxes,
        verticalalignment='top',
        horizontalalignment='left',
        fontsize=9,
        bbox=dict(facecolor='white', alpha=0.7),
    )

    # Median text
    ax.text(
        0.75,
        0.9,
        median_text,
        transform=ax.transAxes,
        verticalalignment='top',
        horizontalalignment='left',
        fontsize=9,
        bbox=dict(facecolor='white', alpha=0.7),
    )

    # Max text
    ax.text(
        0.75,
        0.82,
        max_text,
        transform=ax.transAxes,
        verticalalignment='top',
        horizontalalignment='left',
        fontsize=9,
        bbox=dict(facecolor='white', alpha=0.7),
    )


    # 1. Define variables for the third ratio-based plot
cmap = 'plasma'
cbar_min = min(Kh_CVHM2_gdf['Kh_ft_d'].min(), aquiferParams_top_three_lays_avg_gdf['PKH'].min())
cbar_max = max(Kh_CVHM2_gdf['Kh_ft_d'].max(), aquiferParams_top_three_lays_avg_gdf['PKH'].max())
    

# Calculate vertical anisotropy (Kh / Kv)
Kh_CVHM2_gdf['anisotropy_CVHM2'] = Kh_CVHM2_gdf['Kh_ft_d'] / Kv_CVHM2_gdf['Kv_ft_d']
Kh_CVHM2_gdf['anisotropy_CVHM2_log'] = np.log10(Kh_CVHM2_gdf['anisotropy_CVHM2'])

aquiferParams_top_three_lays_avg_gdf['anisotropy_C2VSim'] = (
    aquiferParams_top_three_lays_avg_gdf['PKH'] / aquiferParams_top_three_lays_avg_gdf['PL']
)
aquiferParams_top_three_lays_avg_gdf['anisotropy_C2VSim_log'] = np.log10(
    aquiferParams_top_three_lays_avg_gdf['anisotropy_C2VSim']
)

# 2. Set up the colorbar range for the vertical anisotropy plot
cbar_min_anisotropy = min(
    Kh_CVHM2_gdf['anisotropy_CVHM2_log'].min(),
    aquiferParams_top_three_lays_avg_gdf['anisotropy_C2VSim_log'].min(),
)
cbar_max_anisotropy = max(
    Kh_CVHM2_gdf['anisotropy_CVHM2_log'].max(),
    aquiferParams_top_three_lays_avg_gdf['anisotropy_C2VSim_log'].max(),
)

# 3. Set up the log scale for vertical K and colorbar range
Kh_CVHM2_gdf['log10_Kv'] = np.log10(Kv_CVHM2_gdf['Kv_ft_d'])
aquiferParams_top_three_lays_avg_gdf['log10_PL'] = np.log10(
    aquiferParams_top_three_lays_avg_gdf['PL']
)

cbar_min_logK = min(
    Kh_CVHM2_gdf['log10_Kv'].min(), aquiferParams_top_three_lays_avg_gdf['log10_PL'].min()
)
cbar_max_logK = max(
    Kh_CVHM2_gdf['log10_Kv'].max(), aquiferParams_top_three_lays_avg_gdf['log10_PL'].max()
)

# 4. Create the superplot with six subplots (2 models x 3 variables)
fig, axes = plt.subplots(3, 2, figsize=(10, 13), sharex=True, sharey=True)

# 1st row - Horizontal K
# CVHM2
ax = axes[0, 0]
ax.set_title('CVHM2 - Horizontal K')
Kh_CVHM2_plot = Kh_CVHM2_gdf.to_crs(project_CRS).clip(domain_CVHM_gdf)
Kh_CVHM2_plot.plot(
    column='Kh_ft_d', ax=ax, vmin=cbar_min, vmax=cbar_max, cmap=cmap
)
ax.axis('off')
annotate_min_max(ax, Kh_CVHM2_plot, 'Kh_ft_d', units='[m/day]')

# C2VSim
ax = axes[0, 1]
ax.set_title('C2VSim-FG - Horizontal K')
C2VSim_Kh_plot = aquiferParams_top_three_lays_avg_gdf.to_crs(project_CRS).clip(
    domain_CVHM_gdf
)
C2VSim_Kh_plot.plot(
    column='PKH', ax=ax, vmin=cbar_min, vmax=cbar_max, cmap=cmap, markersize=0.1
)
ax.axis('off')
annotate_min_max(ax, C2VSim_Kh_plot, 'PKH', units='[m/day]')

# 2nd row - Vertical K (log-scaled)
# CVHM2
ax = axes[1, 0]
ax.set_title('CVHM2 - Vertical K (log)')
Kh_CVHM2_plot.plot(
    column='log10_Kv', ax=ax, vmin=cbar_min_logK, vmax=cbar_max_logK, cmap=cmap
)
ax.axis('off')
annotate_min_max(ax, Kh_CVHM2_plot, 'log10_Kv', units='[m/day]', log_scale=True)

# C2VSim
ax = axes[1, 1]
ax.set_title('C2VSim-FG - Vertical K (log)')
C2VSim_Kv_plot = aquiferParams_top_three_lays_avg_gdf.to_crs(project_CRS).clip(
    domain_CVHM_gdf
)
C2VSim_Kv_plot.plot(
    column='log10_PL',
    ax=ax,
    vmin=cbar_min_logK,
    vmax=cbar_max_logK,
    cmap=cmap,
    markersize=0.1,
)
ax.axis('off')
annotate_min_max(ax, C2VSim_Kv_plot, 'log10_PL', units='[m/day]', log_scale=True)

# 3rd row - Vertical Anisotropy (Kh/Kv)
# CVHM2
ax = axes[2, 0]
ax.set_title('CVHM2 - Vertical Anisotropy (Kh/Kv)')
Kh_CVHM2_plot.plot(
    column='anisotropy_CVHM2_log',
    ax=ax,
    vmin=cbar_min_anisotropy,
    vmax=cbar_max_anisotropy,
    cmap=cmap,
)
ax.axis('off')
annotate_min_max(ax, Kh_CVHM2_plot, 'anisotropy_CVHM2_log', units='', log_scale=True)

# C2VSim
ax = axes[2, 1]
ax.set_title('C2VSim-FG - Vertical Anisotropy (Kh/Kv)')
C2VSim_aniso_plot = aquiferParams_top_three_lays_avg_gdf.to_crs(project_CRS).clip(
    domain_CVHM_gdf
)
C2VSim_aniso_plot.plot(
    column='anisotropy_C2VSim_log',
    ax=ax,
    vmin=cbar_min_anisotropy,
    vmax=cbar_max_anisotropy,
    cmap=cmap,
    markersize=0.1,
)
ax.axis('off')
annotate_min_max(
    ax, C2VSim_aniso_plot, 'anisotropy_C2VSim_log', units='', log_scale=True
)

# 5. Add colorbars
# Horizontal K colorbar
cax_hor = fig.add_axes([0.92, 0.7, 0.02, 0.2])
sm_hor = plt.cm.ScalarMappable(cmap=cmap, norm=plt.Normalize(vmin=cbar_min, vmax=cbar_max))
sm_hor._A = []
fig.colorbar(sm_hor, cax=cax_hor, label='Horizontal K [m/day]')

# Vertical K (log) colorbar
cax_ver = fig.add_axes([0.92, 0.4, 0.02, 0.2])
sm_ver = plt.cm.ScalarMappable(
    cmap=cmap, norm=plt.Normalize(vmin=cbar_min_logK, vmax=cbar_max_logK)
)
sm_ver._A = []
fig.colorbar(
    sm_ver, cax=cax_ver, format='10$^{%.0f}$', label='Vertical K [m/day]'
)

# Vertical anisotropy colorbar
cax_anisotropy = fig.add_axes([0.92, 0.1, 0.02, 0.2])
sm_anisotropy = plt.cm.ScalarMappable(
    cmap=cmap,
    norm=plt.Normalize(vmin=cbar_min_anisotropy, vmax=cbar_max_anisotropy),
)
sm_anisotropy._A = []
fig.colorbar(
    sm_anisotropy,
    cax=cax_anisotropy,
    format='10$^{%.0f}$',
    label='Vertical Anisotropy (Kh/Kv)',
)

plt.tight_layout()
# svae plot
plt.savefig(
    os.path.join(
        save_fig_path, f"PubFigs\\Anisotropy_Kh_Kv_C2VSim_vs_CVHM2_SacValley.jpeg"
    ),
    transparent=True,
)
plt.show()

# print the min and max values for each dataset
print(f'CVHM2 min and max: {cbar_min, cbar_max}')


# plot_min = -0.3
# plot_max = 0.3
# # timestep = 0
# start_date = pd.Timestamp('1961-04-01') # CVHM2 begins in 1961-04-01
# for timestep in [500]:
# # for timestep in range(VG_all_times.shape[0]):
#     time_stamp = start_date + pd.DateOffset(months=timestep)
#     time_stamp = time_stamp.strftime("%Y_%m")
#     if time_stamp in vertical_headGrad_L1_L2_gdf.columns:
#         fig, axes = plt.subplots(1, 2, figsize=(10,8))
#         fig.suptitle('VGs from Water Table to bottom of CClay', fontsize=16)

#         ##### LEFT PLOT #####
#         ax = axes[0]
#         ax.set_title('CVHM2')
#         VG_CVHM2_gdf.plot(time_stamp,
#                            ax=ax, cmap='coolwarm',
#                              vmin=plot_min, vmax=plot_max)

#         ##### RIGHT PLOT #####
#         ax = axes[1]
#         ax.set_title('C2VSim-FG')
#         vertical_headGrad_L1_L2_gdf.plot(time_stamp,
#                                 ax=ax, 
#                                 cmap='coolwarm', 
#                                 vmin=plot_min, vmax=plot_max,
#                                 markersize=1)
        
#         ##### COLORBAR #####
#         extend_min = False
#         extend_max = False
#         extend = 'neither'
#         if (c2vsim_min_max['max'] > 1) or (cvhm2_min_max['max'] > plot_max):
#             extend_max = True
#             extend = 'max'
#         if (cvhm2_min_max['min'] < -1) or (c2vsim_min_max['min'] < plot_min):
#             extend_min = True
#             extend = 'min'
#         if extend_max and extend_min:
#             extend = 'both'

#         cbar = fig.colorbar(ax.collections[0], ax=axes, orientation='vertical', shrink=0.6, extend=extend)
#         cbar.set_label('Vertical Gradient')

#         for ax in axes:
#             ax.axis('off')

        
#         # annotate the time stamp
#         plt.annotate(time_stamp, (0.15, 0.15), xycoords='figure fraction', ha='center', va='center')
#         # plt.savefig(os.path.join(save_fig_path,'GIF_cut', f'Vertical_Head_Gradient_C2VSim_vs_CVHM2_{time_stamp}_VG_cut_0.3.jpeg'), transparent=True)

#         # plt.savefig(os.path.join(save_fig_path,'GIF_cut', f'Vertical_Head_Gradient_C2VSim_vs_CVHM2_{time_stamp}_VG_cut_0.3.jpeg'), transparent=True)
#         plt.show()
#         # plt.close()



# Archive plots: CVHM2 vs. observed well nest water elevation timeseries plots
# create CVHM2 timeseries starting at 1961-04-01
CVHM2_time_series = pd.date_range(pd.Timestamp('1961-04-01'), periods=NPER, freq='ME')
for station_name in well_nest_stations_df.STATION_NAME.unique():
    try:
        fig, axes = plt.subplots(1,2,figsize=(15,5), sharey=True, sharex=True)
        fig.suptitle(f'Observed Well Nest Data vs. Simulated Head & VGs at {station_name}')

        ax = axes[0]
        ax.set_title('Observed')
        screen_mid_elev_list = []
        for well_ID in well_nest_stations_df.where(well_nest_stations_df.STATION_NAME == station_name).dropna(how='all').index:
            obs_head_data = obs_well_nest_WSE_gdf.loc[well_ID].dropna().iloc[:-2]
            obs_head_data.index = pd.to_datetime(obs_head_data.index)
            screen_mid_elev = obs_well_nest_WSE_gdf.loc[well_ID].SCREEN_MIDPOINT_ELEV_FT
            screen_mid_elev_list = np.append(screen_mid_elev_list, screen_mid_elev)
            ax.plot(obs_head_data.index, obs_head_data, label=f'{screen_mid_elev:0.0f} ft AMSL')

        ax.legend(title=f'Screen Midpoint')

        ax = axes[1]
        ax.set_title('CVHM2')

        # isolate only cells that intersect with the well
        cell_GIS_info_at_well_nest_gdf = CVHM2_3D_gdf[CVHM2_3D_gdf.intersects(obs_well_nest_WSE_gdf.loc[well_ID].geometry)]

        if not cell_GIS_info_at_well_nest_gdf.empty:
            # find the overlap between the two time series
            CVHM2_time_series_overlap = CVHM2_time_series[CVHM2_time_series.strftime('%Y-%m').isin(obs_head_data.index.strftime('%Y-%m'))]

            boolTime_array = [True if b_val in list(CVHM2_time_series_overlap) else False for b_val in list(CVHM2_time_series)]

            # get the sim head data for the well loc
            sim_head_data = heads_data[:, :, np.nanmin(cell_GIS_info_at_well_nest_gdf.ROW), np.nanmax(cell_GIS_info_at_well_nest_gdf.COL)] # shape is timestep, layer
            if not np.isnan(CVHM2_time_series_overlap).all():
                closest_layers = find_closest_layers(screen_mid_elev_list, cell_GIS_info_at_well_nest_gdf)
                for lay in closest_layers:
                    lay_top_ele_ft_at_well_nest = cell_GIS_info_at_well_nest_gdf.where(cell_GIS_info_at_well_nest_gdf.LAY == lay+1).layer_top_elev_ft.dropna().values[0]
                    sim_head_data_m = sim_head_data[:, lay]
                    sim_head_data_ft = sim_head_data_m * 3.28084
                    ax.plot(CVHM2_time_series[boolTime_array], sim_head_data_ft[boolTime_array], label=f'L{lay+1} ({lay_top_ele_ft_at_well_nest:0.0f} ft AMSL)')
                    ax.legend(title='Layer Number (Layer Top Elevation)')
                    ax.set_ylabel('Head (ft)')

            plt.savefig(os.path.join(save_fig_path, 'Well_Nest_vs_Models', f'Obs_vs_CVHM2_Head_{station_name}_timeOverlap.png'))
            plt.show()
            plt.close()

    except Exception as e:
        print(f'Error with station {station_name}: {e}')
        continue

