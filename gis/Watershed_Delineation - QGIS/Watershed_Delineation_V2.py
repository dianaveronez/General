"""Run in QGIS Python Console editor, then call prepare() and delineate()."""
from pathlib import Path
import zipfile
import math
import re
import numpy as np
from osgeo import gdal
import processing
from qgis.core import *

# 1. INPUTS: change these for another project.
DEM = Path(r'C:\Users\dveronez\OneDrive - WH Gordon Associates\Documents\Diana\GIS\DEM\USGS-DEM-FT-VA-NF.tif')
POINT_ZIP = Path(r'C:\Users\dveronez\OneDrive - WH Gordon Associates\Documents\Diana\General_projects\GIS - Theresa parking lot\Theresa_Parking_Lot_Point.zip')
OUT = POINT_ZIP.parent / 'Watershed_Delineation2'
SEARCH_FT = 200  # Candidate search radius, not an engineering criterion.
ACC = OUT / 'Flow_Accumulation.tif'
DIR = OUT / 'Flow_Direction.tif'
CANDIDATE = OUT / 'Outlet_Candidate.shp'

# 2. Small helper functions.
def algorithm(name):
    for prefix in ('grass:', 'grass7:'):
        if QgsApplication.processingRegistry().algorithmById(prefix + name):
            return prefix + name
    raise RuntimeError('GRASS algorithm unavailable: ' + name)

def one_point(layer, crs):
    if not layer.isValid() or not layer.crs().isValid():
        raise ValueError('Invalid point layer or missing CRS.')
    features = list(layer.getFeatures())
    if len(features) != 1:
        raise ValueError('The point layer must contain exactly one feature.')
    geom = features[0].geometry()
    if geom.isEmpty() or geom.type() != QgsWkbTypes.PointGeometry or geom.isMultipart():
        raise ValueError('A single, nonempty point is required.')
    transform = QgsCoordinateTransform(layer.crs(), crs, QgsProject.instance())
    return transform.transform(QgsPointXY(geom.asPoint()))

def save_point(point, crs, path):
    layer = QgsVectorLayer('Point', 'point', 'memory')
    layer.setCrs(crs)
    feature = QgsFeature()
    feature.setGeometry(QgsGeometry.fromPointXY(point))
    layer.dataProvider().addFeatures([feature])
    layer.updateExtents()
    processing.run('native:savefeatures', {'INPUT': layer, 'OUTPUT': str(path)})
    return iface.addVectorLayer(str(path), path.stem, 'ogr')

# 3. Calculate flow rasters and suggest a nearby outlet.
def prepare():
    OUT.mkdir(parents=True, exist_ok=True)
    dem = QgsRasterLayer(str(DEM), 'DEM')
    if not dem.isValid() or dem.crs().authid() != 'EPSG:2283':
        raise ValueError('DEM missing or CRS differs from expected EPSG:2283.')
    with zipfile.ZipFile(POINT_ZIP) as z:
        shapes = [n for n in z.namelist() if n.lower().endswith('.shp')]
        if len(shapes) != 1:
            raise ValueError('ZIP must contain exactly one shapefile.')
        z.extractall(OUT / 'Input_Point')
    source = QgsVectorLayer(str(OUT / 'Input_Point' / shapes[0]), 'Address', 'ogr')
    p = one_point(source, dem.crs())
    if not dem.extent().contains(p):
        raise ValueError('Address is outside DEM extent.')
    print('DEM dimensions:', dem.width(), dem.height())
    print('Calculating D8 flow accumulation and direction...')
    params = {'elevation': str(DEM), '-s': True, 'threshold': 10000,
              'accumulation': str(ACC), 'drainage': str(DIR)}
    for name in ('basin','stream','half_basin','length_slope','slope_steepness','tci','spi'):
        params[name] = None
    processing.run(algorithm('r.watershed'), params)
    for path in (ACC, DIR):
        raster = iface.addRasterLayer(str(path), path.stem)
        if not raster or not raster.isValid():
            raise RuntimeError('Raster not generated: ' + str(path))
    # Read only the neighborhood around the address, not the whole raster.
    ds = gdal.Open(str(ACC)); gt = ds.GetGeoTransform()
    if gt[2] or gt[4] or gt[1] <= 0 or gt[5] >= 0:
        raise ValueError('Expected north-up raster.')
    col = math.floor((p.x()-gt[0])/gt[1]); row = math.floor((p.y()-gt[3])/gt[5])
    rx = math.ceil(SEARCH_FT/gt[1])+1; ry = math.ceil(SEARCH_FT/abs(gt[5]))+1
    x0=max(0,col-rx); y0=max(0,row-ry)
    x1=min(ds.RasterXSize,col+rx+1); y1=min(ds.RasterYSize,row+ry+1)
    band=ds.GetRasterBand(1)
    a=band.ReadAsArray(x0,y0,x1-x0,y1-y0).astype(float)
    yy,xx=np.indices(a.shape)
    east=gt[0]+(xx+x0+0.5)*gt[1]; north=gt[3]+(yy+y0+0.5)*gt[5]
    distance=np.hypot(east-p.x(),north-p.y())
    valid=np.isfinite(a)&(a>0)&(distance<=SEARCH_FT)
    nodata=band.GetNoDataValue()
    if nodata is not None: valid &= a!=nodata
    if not valid.any(): raise ValueError('No positive accumulation cell in search radius. Review DEM and outlet manually.')
    best=np.max(a[valid]); ties=valid&(a==best)
    i,j=np.unravel_index(np.argmin(np.where(ties,distance,np.inf)),a.shape)
    q=QgsPointXY(float(east[i,j]),float(north[i,j]))
    save_point(p,dem.crs(),OUT/'Outlet_Original.shp')
    layer=save_point(q,dem.crs(),CANDIDATE)
    print(f'Candidate moved {distance[i,j]:.1f} ft; accumulation {best:.0f} cells.')
    iface.setActiveLayer(layer)
    iface.mapCanvas().setExtent(QgsRectangle(q.x()-200,q.y()-200,q.x()+200,q.y()+200) if iface.mapCanvas().mapSettings().destinationCrs()==dem.crs() else layer.extent()) if iface.mapCanvas().mapSettings().destinationCrs()==dem.crs() else None
    iface.mapCanvas().refresh()
    print('STOP: Review/edit Outlet_Candidate, save edits, then call delineate(approved=True).')

# 4. Delineate only after explicit approval.
def delineate(approved=False, name=None):
    if not approved:
        print('Review and save the candidate outlet first. Then call delineate(approved=True).'); return
    direction=QgsRasterLayer(str(DIR),'Flow Direction')
    if not direction.isValid(): raise ValueError('Run prepare() first.')
    for loaded in QgsProject.instance().mapLayers().values():
        if isinstance(loaded, QgsVectorLayer) and Path(loaded.source().split('|')[0]) == CANDIDATE and loaded.isEditable():
            raise ValueError('Save outlet edits and turn off editing first.')
    layer=QgsVectorLayer(str(CANDIDATE),'Approved outlet','ogr')
    p=one_point(layer,direction.crs())
    if not direction.extent().contains(p): raise ValueError('Outlet outside DEM.')
    value,ok=direction.dataProvider().sample(p,1)
    if not ok or not math.isfinite(value) or abs(value) not in range(1,9):
        raise ValueError('Outlet is not on a valid drainage direction cell.')
    # Each run gets its own folder. Never overwrite a previous watershed.
    if name is None:
        n = 1
        while (OUT / f'Watershed_{n:02d}').exists():
            n += 1
        name = f'Watershed_{n:02d}'
    if not re.fullmatch(r'[A-Za-z0-9_-]+', name):
        raise ValueError('Use only letters, numbers, underscores or hyphens in name.')
    run_folder = OUT / name
    if run_folder.exists():
        raise FileExistsError('Choose a new name: ' + str(run_folder))
    run_folder.mkdir()
    raster = run_folder / f'{name}_Raster.tif'
    save_point(p, direction.crs(), run_folder / f'{name}_Outlet.shp')
    processing.run(algorithm('r.water.outlet'), {'input':str(DIR),'coordinates':f'{p.x()},{p.y()}','output':str(raster)})
    result=QgsRasterLayer(str(raster),'Watershed Raster')
    if not result.isValid(): raise RuntimeError('Watershed raster not generated.')
    # Polygonize and retain only watershed cells (value 1).
    polygons=processing.run('gdal:polygonize',{'INPUT':str(raster),'BAND':1,'FIELD':'DN','EIGHT_CONNECTEDNESS':False,'OUTPUT':'TEMPORARY_OUTPUT'})['OUTPUT']
    inside=processing.run('native:extractbyexpression',{'INPUT':polygons,'EXPRESSION':'"DN" = 1','OUTPUT':'memory:'})['OUTPUT']
    if inside.featureCount()==0: raise RuntimeError('No watershed cells found.')
    basin=processing.run('native:dissolve',{'INPUT':inside,'FIELD':[],'OUTPUT':'memory:'})['OUTPUT']
    for field,formula in [('Area_ft2','area($geometry)'),('Area_ac','area($geometry)/43560'),('Area_mi2','area($geometry)/27878400')]:
        basin=processing.run('native:fieldcalculator',{'INPUT':basin,'FIELD_NAME':field,'FIELD_TYPE':0,'FIELD_LENGTH':20,'FIELD_PRECISION':6,'FORMULA':formula,'OUTPUT':'memory:'})['OUTPUT']
    path=run_folder / f'{name}.shp'
    processing.run('native:savefeatures',{'INPUT':basin,'OUTPUT':str(path)})
    iface.addRasterLayer(str(raster), name + '_Raster')
    iface.addVectorLayer(str(path), name, 'ogr')
    actual = sum(f['Area_ac'] for f in basin.getFeatures())
    print('Drainage area (acres):', actual)
    acc = QgsRasterLayer(str(ACC), 'Accumulation')
    if acc.isValid() and acc.crs() == direction.crs():
        count, valid = acc.dataProvider().sample(p, 1)
        if valid and math.isfinite(count) and count > 0:
            expected = count * abs(acc.rasterUnitsPerPixelX() * acc.rasterUnitsPerPixelY()) / 43560
            print(f'Expected area from D8 accumulation: {expected:.4f} acres')
            print(f'Area difference: {100 * (actual - expected) / expected:.2f}%')
        else:
            print('QC: Invalid or potentially underestimated accumulation:', count)
    print('Saved:',path)
    print('QC: Check watershed against DEM edges, streams, culverts and storm drains.')

print('Script V2 loaded.')
print('Existing flow rasters and candidate: run delineate(approved=True).')
print('New project only: run prepare() first.')

# delineate(approved=True, name="Watershed_01")
