# Watershed Delineation in QGIS (V2)

A PyQGIS script for DEM-based watershed delineation using GRASS GIS. It supports multiple outlet locations without recalculating flow rasters or overwriting previous watershed results.

## Requirements

- QGIS with the GRASS, GDAL and Native Processing providers enabled.
- Python dependencies: PyQGIS, NumPy and GDAL (available in a typical QGIS installation).
- DEM in GeoTIFF format, covering the entire potential upstream drainage area.
- ZIP file containing one point shapefile with exactly one point feature and its associated `.shx`, `.dbf` and `.prj` files.
- Current script requires EPSG:2283 (NAD83 / Virginia North, US survey feet) for the DEM. The point is reprojected automatically if necessary.

## Configuration

Open `Watershed_Delineation_V2.py` and update the input settings:

```python
DEM = Path(r'C:\GIS\DEM.tif')
POINT_ZIP = Path(r'C:\GIS\Outlet.zip')
OUT = POINT_ZIP.parent / 'Watershed_Delineation'
SEARCH_FT = 100
```

`SEARCH_FT` controls the initial candidate outlet search radius, not the watershed size.

## Workflow

1. In QGIS, open **Plugins > Python Console > Show Editor**. Open the script and click **Run Script**.
2. Run `prepare()` to calculate D8 flow accumulation and drainage direction using GRASS `r.watershed`. The script identifies the highest positive accumulation cell within the search radius and creates a candidate outlet.
3. Review `Outlet_Candidate` against the flow accumulation raster, terrain and drainage infrastructure. Move the point if necessary, save edits and turn off editing.
4. Run the watershed delineation:

   ```python
   delineate(approved=True, name="Watershed_01")
   ```

   GRASS `r.water.outlet` identifies the upstream contributing area. The script converts the watershed raster to a polygon, dissolves it and calculates its area.
5. To generate another watershed, move and save `Outlet_Candidate`, then run:

   ```python
   delineate(approved=True, name="Watershed_02")
   ```

   Omit `name` for automatic numbering. Do not rerun `prepare()` when using the same DEM and existing flow rasters.

## Main Commands

After loading the script in the QGIS Python Console Editor, run these commands individually in the console:

| Command | Purpose |
| --- | --- |
| `prepare()` | Calculate flow rasters and suggest an initial outlet. |
| `delineate(approved=True)` | Generate a watershed with automatic numbering. |
| `delineate(approved=True, name="Watershed_01")` | Generate the first named watershed. |
| `delineate(approved=True, name="Watershed_02")` | Generate another watershed after moving and saving the outlet. |

```python
# Run once for a new project.
prepare()

# Review the candidate outlet and save any edits before running.
delineate(approved=True, name="Watershed_01")

# Move the candidate outlet and save edits before running again.
delineate(approved=True, name="Watershed_02")
```

Reuse the existing flow rasters for additional outlets. Do not rerun `prepare()` unless the hydrological inputs need to be recalculated.

## Outputs

```text
Watershed_Delineation/
├── Flow_Accumulation.tif
├── Flow_Direction.tif
├── Outlet_Original.shp
├── Outlet_Candidate.shp
└── Watershed_01/
    ├── Watershed_01_Outlet.shp
    ├── Watershed_01_Raster.tif
    └── Watershed_01.shp
```

Each watershed polygon includes drainage area in square feet, acres and square miles. Each delineation uses a separate output folder.

## Quality Control and Limitations

- Compare polygon area with the expected area from positive D8 flow accumulation, reported in the Python Console.
- Verify the outlet location, DEM coverage, raster alignment and watershed boundary. Negative accumulation values may indicate underestimated contributing areas.
- The 10,000-cell GRASS threshold does not limit the final watershed size.
- DEM-derived drainage may not represent culverts, storm drains or underground pipes. Review infrastructure and terrain conditioning before using results for engineering design.
