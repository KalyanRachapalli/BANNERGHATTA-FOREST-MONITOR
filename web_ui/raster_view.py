"""Reproject saved pixels for Leaflet without changing the source files."""

from functools import lru_cache
from io import BytesIO

import numpy as np
import rasterio
from PIL import Image
from rasterio.features import geometry_mask
from rasterio.transform import array_bounds
from rasterio.warp import (
    Resampling,
    calculate_default_transform,
    reproject,
    transform,
    transform_geom,
)

from web_ui.catalog import ANNUAL, ARCHIVE_BANDS, read_json

RANK = np.array([(59, 122, 87), (217, 130, 43), (184, 58, 45)], dtype=np.uint8)
BIVARIATE = np.array([
    [(30, 77, 59), (71, 122, 97), (165, 197, 183)],
    [(158, 81, 19), (217, 130, 43), (241, 197, 139)],
    [(130, 26, 18), (184, 58, 45), (231, 165, 153)],
], dtype=np.uint8)
HISTORICAL_BIVARIATE = np.array([
    [(40, 110, 82), (91, 155, 116), (179, 210, 191)],
    [(180, 94, 22), (225, 142, 51), (241, 198, 139)],
    [(135, 31, 25), (187, 59, 47), (232, 161, 150)],
], dtype=np.uint8)
SPECTRAL = {"ndvi_past", "ndvi_present", "ndbi_past", "ndbi_present", "dndvi", "dndbi"}
WEB_CRS = "EPSG:3857"


def feature_collection(path):
    obj = read_json(path)
    if obj.get("type") != "FeatureCollection" or not isinstance(obj.get("features"), list):
        raise ValueError("Expected a GeoJSON FeatureCollection.")
    crs = obj.pop("crs", None)
    if crs:
        source = crs["properties"]["name"]
        if source.endswith("CRS84"):
            source = "OGC:CRS84"
        for feature in obj["features"]:
            if feature.get("geometry"):
                feature["geometry"] = transform_geom(source, "EPSG:4326", feature["geometry"])
    return obj


def recorded_file(run, relative):
    path = run.file(relative)
    return path, path.stat().st_mtime_ns


def render(run, key, threshold, medium, high):
    path = run.raster(key)
    sources = [recorded_file(run, path)]
    generation = ""
    if run.kind == "forecast" and not ANNUAL.fullmatch(key):
        generation = run.manifest()["cache_key"]
    if key in SPECTRAL and not run.archive_screening:
        sources.append(recorded_file(run, "input/aoi_stack.tif"))
    elif key == "forecast-bivariate":
        sources.append(recorded_file(run, run.raster("forecast-rank")))
    elif key == "quality" and run.vector("park"):
        sources.append(recorded_file(run, run.vector("park")))
    return _render(tuple(sources), key, threshold, medium, high, generation)


def source_band(source, band):
    return source.read(band, masked=True).astype("float32").filled(np.nan)


def projected_grid(source):
    if not source.crs:
        raise ValueError("The raster has no coordinate reference system.")
    ratio = min(1, 1100 / max(source.width, source.height))
    return calculate_default_transform(
        source.crs, WEB_CRS, source.width, source.height, *source.bounds,
        dst_width=max(1, round(source.width * ratio)), dst_height=max(1, round(source.height * ratio)),
    )


def project(source, values, grid):
    affine, width, height = grid
    output = np.full((height, width), np.nan, dtype="float32")
    reproject(values.astype("float32", copy=False), output, src_transform=source.transform,
              src_crs=source.crs, src_nodata=np.nan, dst_transform=affine, dst_crs=WEB_CRS,
              dst_nodata=np.nan, resampling=Resampling.nearest, num_threads=1)
    return output


def check_generation(source, generation):
    if generation and source.tags().get("CACHE_KEY") != generation:
        raise ValueError("The forecast raster does not match the selected manifest.")


@lru_cache(maxsize=28)
def _render(sources, key, threshold, medium, high, generation):
    archive_band = ARCHIVE_BANDS.get(key) if len(sources) == 1 else None
    if key in SPECTRAL and archive_band is None:
        with rasterio.open(sources[1][0]) as source, np.load(sources[0][0], allow_pickle=False) as arrays:
            values = arrays[key]
            if values.shape != (source.height, source.width):
                raise ValueError("Saved indices and reference raster do not share a grid.")
            grid = projected_grid(source)
            values = project(source, values, grid)
    else:
        with rasterio.open(sources[0][0]) as source:
            check_generation(source, generation)
            grid = projected_grid(source)
            if key in {"before", "after"} or ANNUAL.fullmatch(key):
                first = 4 if key == "after" else 1
                values = np.stack([project(source, source_band(source, band), grid)
                                   for band in (first + 1, first, first + 2)], axis=-1)
            elif key == "quality":
                first = source_band(source, 2)
                second = source_band(source, 5)
                values = (first > .5) | (second > .5)
                if len(sources) > 1:
                    features = feature_collection(sources[1][0])["features"]
                    masks = [row for row in features if row.get("geometry") and
                             row.get("properties", {}).get("name") == "official_esz_boundary"]
                    if not masks:
                        masks = [row for row in features if row.get("geometry") and
                                 row.get("properties", {}).get("name") == "analytical_buffer_5km"]
                    if masks:
                        geometries = [transform_geom("EPSG:4326", source.crs, row["geometry"]) for row in masks]
                        inside = geometry_mask(geometries, (source.height, source.width), source.transform, invert=True)
                        values = (values | ~np.isfinite(first) | ~np.isfinite(second)) & inside
                values = project(source, values, grid)
            else:
                band = archive_band or (2 if key == "forecast-rank" else 1)
                values = project(source, source_band(source, band), grid)
    affine, width, height = grid
    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    valid = np.isfinite(values)
    if values.ndim == 3:
        valid = valid.all(axis=-1)
        bounds = (.05, .50)
        rgba[valid, :3] = np.round(np.clip((values[valid] - bounds[0]) / (bounds[1] - bounds[0]), 0, 1) * 255)
        rgba[valid, 3] = 255
    elif key == "forecast-bivariate":
        with rasterio.open(sources[1][0]) as rank_source:
            check_generation(rank_source, generation)
            rank = project(rank_source, source_band(rank_source, 2), grid)
        valid &= np.isfinite(rank)
        rgba[valid, :3] = BIVARIATE[np.digitize(rank[valid], [80, 90]), np.digitize(values[valid], [.05, .15])]
        rgba[valid, 3] = 255
    elif key == "historical-bivariate":
        valid &= (values >= 1) & (values <= 9)
        rgba[valid, :3] = HISTORICAL_BIVARIATE.reshape(-1, 3)[values[valid].astype(int) - 1]
        rgba[valid, 3] = 255
    elif key == "quality":
        rgba[valid & (values > .5)] = (114, 86, 143, 255)
    elif key == "forecast-observed":
        rgba[valid & (values == 1)] = (53, 148, 218, 255)
    elif key == "probability":
        valid &= (values >= threshold) & (values <= 1)
        rgba[valid, :3] = RANK[2]
        rgba[valid, 3] = (40 + values[valid] * 200).astype(np.uint8)
    elif key.endswith("rank") or key == "rank":
        valid &= (values >= 0) & (values <= 100)
        rgba[valid, :3] = RANK[np.digitize(values[valid], [80, 90] if key == "forecast-rank" else [medium, high])]
        rgba[valid, 3] = 255
    else:
        # Continuous display palette with a fixed domain across the comparison.
        low, upper = (0., 50.) if key == "spread" else (-1., 1.)
        for channel, colors in enumerate(((157, 247, 34), (69, 240, 106), (50, 215, 75))):
            rgba[valid, channel] = np.interp(values[valid], [low, (low + upper) / 2, upper], colors)
        rgba[valid, 3] = 255
    west, south, east, north = array_bounds(height, width, affine)
    lng, lat = transform(WEB_CRS, "EPSG:4326", [west, east], [south, north])
    stream = BytesIO()
    Image.fromarray(rgba).save(stream, format="PNG")
    return stream.getvalue(), [[lat[0], lng[0]], [lat[1], lng[1]]]
