import ee
import os
from dotenv import load_dotenv
from pathlib import Path
import pandas as pd

load_dotenv()
project_id = os.getenv('PROJECT_ID')

ee.Authenticate()
ee.Initialize(project=project_id)

SHAPE_ASSET= f'projects/{project_id}/assets/land_repurposing_app/openet_geodatabase_v2_clipped'

START_WATER_YEAR = 2018
END_WATER_YEAR = 2024
START_DATE=f'{START_WATER_YEAR - 1}-10-01' 
END_DATE=f'{END_WATER_YEAR}-10-01' 

DRIVE_FOLDER='cal_i08_stats'
FILENAME='cal_i08_ensemble_pr_2018_2024'
ID_PROP='OPENET_ID' 
SHARD_COUNT=250 # Originally 20
FIELD_ID=None

OPENET_ASSET='projects/openet/assets/ensemble/conus/gridmet/monthly/v2_1'

# Fallow/Idle fields should use mad_min for more accuracy
OPENET_BAND_AG='et_ensemble_mad'
OPENET_BAND_FALLOW='et_ensemble_mad_min'

GRIDMET_ASSET='IDAHO_EPSCOR/GRIDMET' 
GRIDMET_BAND='pr'

bridge_path = Path(__file__).resolve().parent.parent / 'bridge_table.csv'
bridge = pd.read_csv(bridge_path)

fallow_fields_dict = {}
for year in range(START_WATER_YEAR, END_WATER_YEAR + 1):
    fallow_fields_dict[str(year)] = bridge[bridge[f'crop_{year}'] == 'Fallow/Idle']['OPENET_ID'].unique().tolist()
fallow_fields_ee_dict = ee.Dictionary(fallow_fields_dict)

def month_seq(start,end):
    start_d=ee.Date(start).update(day=1)
    end_d=ee.Date(end).update(day=1)
    n=end_d.difference(start_d,'month').round().int()
    return ee.List.sequence(0,n.subtract(1)).map(lambda i:start_d.advance(i,'month'))

def make_row(openet_id,dataset,month,value):
    return ee.Feature(None,{'OPENET_ID':openet_id,'dataset':dataset,'month':month,'value':value})

def build_fc_base():
    fc=ee.FeatureCollection(SHAPE_ASSET)
    if FIELD_ID is None:
        return fc
    if isinstance(FIELD_ID,list):
        return fc.filter(ee.Filter.inList(ID_PROP,FIELD_ID))
    return fc.filter(ee.Filter.eq(ID_PROP,FIELD_ID))

def get_aoi(fc):
    return fc.geometry().bounds()

def to_water_year(month: ee.Date) -> ee.Number:
    '''Calculate water year from ee.Date'''
    year = month.get('year')
    month = month.get('month')

    water_year = ee.Algorithms.If(month.gte(10), year.add(1), year)
    return ee.Number(water_year)

def openet_monthly_long(fc):
    months=month_seq(START_DATE,END_DATE)
    aoi=get_aoi(fc)

    def per_month(m0):
        d0=ee.Date(m0)
        d1=d0.advance(1,'month')
        month=d0.format('YYYY-MM')

        water_year = to_water_year(d0).format('%d')
        fallow_fields = ee.List(fallow_fields_ee_dict.get(water_year))


        ic_ag=(ee.ImageCollection(OPENET_ASSET)
            .filterDate(d0,d1)
            .filterBounds(aoi)
            .select(OPENET_BAND_AG))
        ic_fallow=(ee.ImageCollection(OPENET_ASSET)
            .filterDate(d0,d1)
            .filterBounds(aoi)
            .select(OPENET_BAND_FALLOW))

        im_ag=ee.Image(ee.Algorithms.If(
            ic_ag.size().gt(0),
            ic_ag.mosaic().toFloat(),
            ee.Image.constant(-999).toFloat()
        )).rename('ensemble')
        im_fallow=ee.Image(ee.Algorithms.If(
            ic_fallow.size().gt(0),
            ic_fallow.mosaic().toFloat(),
            ee.Image.constant(-999).toFloat()
        )).rename('ensemble')

        fc_ag = fc.filter(ee.Filter.inList('OPENET_ID', fallow_fields))
        fc_fallow = fc.filter(ee.Filter.Not(ee.Filter.inList('OPENET_ID', fallow_fields)))

        stats_ag=im_ag.reduceRegions(
            collection=fc_ag,
            reducer=ee.Reducer.mean(),
            scale=30
        )
        stats_fallow=im_fallow.reduceRegions(
            collection=fc_fallow,
            reducer=ee.Reducer.mean(),
            scale=30
        )

        result_ag = stats_ag.map(lambda f:make_row(
            ee.Feature(f).get(ID_PROP),
            'ensemble',
            month,
            ee.Feature(f).get('mean')
        ))
        result_fallow = stats_fallow.map(lambda f:make_row(
            ee.Feature(f).get(ID_PROP),
            'ensemble',
            month,
            ee.Feature(f).get('mean')
        ))

        return result_ag.merge(result_fallow)

    return ee.FeatureCollection(months.map(per_month)).flatten()

def gridmet_pr_monthly_long(fc):
    months=month_seq(START_DATE,END_DATE)
    aoi=get_aoi(fc)

    ref=(ee.ImageCollection(GRIDMET_ASSET)
         .first()
         .select(GRIDMET_BAND))

    proj=ref.projection()
    scale=proj.nominalScale()

    def per_month(m0):
        d0=ee.Date(m0)
        d1=d0.advance(1,'month')
        month=d0.format('YYYY-MM')

        im=(ee.ImageCollection(GRIDMET_ASSET)
            .filterDate(d0,d1)
            .filterBounds(aoi)
            .select(GRIDMET_BAND)
            .sum()
            .rename('gridmet_pr')
            .toFloat())

        stats=im.reduceRegions(
            collection=fc,
            reducer=ee.Reducer.mean(),
            scale=scale,
            crs=proj
        )

        return stats.map(lambda f:make_row(
            ee.Feature(f).get(ID_PROP),
            'gridmet_pr',
            month,
            ee.Feature(f).get('mean')
        ))

    return ee.FeatureCollection(months.map(per_month)).flatten()

def tidy_long(fc):
    return fc.map(lambda f:ee.Feature(None,{
        'OPENET_ID':ee.Feature(f).get('OPENET_ID'),
        'dataset':ee.Feature(f).get('dataset'),
        'month':ee.Feature(f).get('month'),
        'value':ee.Feature(f).get('value')
    }))

def shard_fc_by_table_order(fc,shard_count,shard_index):
    size=ee.Number(fc.size())
    start=size.multiply(shard_index).divide(shard_count).floor()
    end=size.multiply(shard_index+1).divide(shard_count).floor()
    return ee.FeatureCollection(fc.toList(size).slice(start,end))

def export_long(fc,shard_index):
    tag=f'_{shard_index+1}_{SHARD_COUNT}'
    desc=f'{FILENAME}{tag}'
    task=ee.batch.Export.table.toDrive(
        collection=fc,
        description=desc,
        folder=DRIVE_FOLDER,
        fileNamePrefix=desc,
        fileFormat='CSV',
        selectors=['OPENET_ID','dataset','month','value']
    )
    task.start()
    print('Started export:',desc)

base_fc=build_fc_base()

for s in range(SHARD_COUNT):
    print(f'Building shard {s+1}/{SHARD_COUNT}')
    fc_shard=shard_fc_by_table_order(base_fc,SHARD_COUNT,s)
    et_long=openet_monthly_long(fc_shard)
    pr_long=gridmet_pr_monthly_long(fc_shard)
    tidy=tidy_long(ee.FeatureCollection([et_long,pr_long]).flatten())
    export_long(tidy,s)