# Land Repurposing App
This app is intended to make visualization of regional ET data simple and accessible, primarily for the purpose of identifying alternative land use options to fit water allocation limits.

## Setup
An environment file (.env) is required for a single value: PROJECT_ID.
The PROJECT_ID should be the project id of a Google Earth Engine project with the appropriate assets.

## Usage
- Run the following command in the terminal: shiny run --reload main.py
- Visit http://127.0.0.1:8000 in your browser of choice



# Land Repurposing App - Data Preparation
These tools are set up to prepare the data required to run the Land Repurposing app. This workflow needs to be followed to provide the necessary data before the app can be used.
Following the workflow in this order is recommended, even though some steps aren't necessarily order-dependent.


## ENV File
An environment file (.env) is required for a single value: PROJECT_ID.
The PROJECT_ID should be the project id of a Google Earth Engine project with the appropriate assets.


# Data to get
ETo data, crop translation stuff


## Retrieving Spatial Data
The app uses four spatial datasets for non-field boundaries (hydrologic regions, subbasins, critically overdrafted subbasins, and groundwater sustainability agencies).
The Google Earth Engine project (the one who's ID is in the .env file) has assets for these.

Running the *data_prep/get_geojsons.py* script will retrieve these assets as Feature Collections, convert them to GeoPandas GeoDataFrames, and save them as GeoJSONs in the **geodata** directory.


## Building the Bridge Table
The bridge table is a CSV file that connects a field's OPENET_ID to it's hydrologic region, subbasin, GSA, and annual crop types. Running *data_prep/bridge_tables.py* builds **bridge_table.csv**, the bridge table later used for generating data summaries and is also used by the application directly.


## Downloading OpenET Data
The app uses OpenET for ET data combined with gridMET precipitation data. This can be downloaded to Google Drive running the *data_prep/full_data_builder_2.py* file. Changing the SHARD_COUNT constant near the beginning of the file can help optimize downloading, as the data is very large. After downloading to Google Drive, copy and paste all shards (note that some shards may be downloaded in different folders in Google Drive, so double check all shards are present) into the **geodata/shards** directory. 
Then, running *data_prep/combine_shards.py* combines the shards into one DataFrame, merges in ETo data (dropping any fields with no ETo data), and does some preprocessing before saving as **geodata/data.csv**. Note that fallow fields use a different data band than normal ag fields when querying the data using Earth Engine, so it's important that the bridge table is build first so the crop data is available.


## Generating Summaries
The application uses lots of data, but having the individual data for every field is unnecessary. The summary generation files aggregate the field data by region (hydrologic region, subbasin, and GSA) so the application just needs to use the small CSV summary instead of the massive data CSV. The *data_prep/summary_generation.py* file generates the following CSVs:
- **hydrologic_summary.csv**, **subbasin_summary.csv**, and **gsa_summary.csv**: provides the sum and weighted mean of ET, precipitation, and Net ET for each region. 
- **hydrologic_boxplot.csv**, **subbasin_boxplot.csv**, and **gsa_boxplot.csv**: provides boxplot data (whiskers, median, Q1, Q3, etc.) to manually build boxplots in the app. 
The *data_prep/summary_crop_generation.py* file generates the following files: 
- **hydrologic_crop_summary.csv**, **subbasin_crop_summary.csv**, and **gsa_crop_summary.csv**: provides the weighted mean of ET, precipitation, and Net ET for each region-crop combo.
- **hydrologic_crop_coverage.csv**, **subbasin_crop_coverage.csv**, and **gsa_crop_coverage.csv**: provides the average percentage of a regions acreage each crop uses over all years, used for filtering out rare, unusual crop combos. 