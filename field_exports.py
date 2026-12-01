"""Small field-oriented exports for ranked susceptibility polygons."""
from __future__ import annotations

import xml.etree.ElementTree as ET
from io import BytesIO
from pathlib import Path

import geopandas as gpd
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from shapely.geometry import MultiPolygon, Polygon


def enrich_patrol_zones(zones: gpd.GeoDataFrame, roads_path: Path | None,
                        boundaries_path: Path | None) -> gpd.GeoDataFrame:
    """Attach centroid-to-nearest-road and analysis-boundary distances in meters."""
    result = zones.copy()
    if result.empty:
        result["nearest_road_distance_m"] = []
        result["analysis_boundary_distance_m"] = []
        return result
    if result.crs is None:
        raise ValueError("Patrol zones need a CRS to calculate distances.")
    projected = result.to_crs("EPSG:32643")
    centroids = projected.geometry.centroid

    road_geometries = []
    if roads_path is not None and Path(roads_path).is_file():
        roads = gpd.read_file(roads_path)
        if roads.crs is not None and not roads.empty:
            road_geometries = [geom for geom in roads.to_crs("EPSG:32643").geometry
                               if geom is not None and not geom.is_empty]
    if road_geometries:
        result["nearest_road_distance_m"] = [
            float(min(point.distance(road) for road in road_geometries)) for point in centroids
        ]
    else:
        result["nearest_road_distance_m"] = None

    edge = None
    if boundaries_path is not None and Path(boundaries_path).is_file():
        boundaries = gpd.read_file(boundaries_path)
        if boundaries.crs is not None and not boundaries.empty:
            if "name" in boundaries:
                named = boundaries[boundaries["name"].astype(str).str.contains("analytical_buffer", case=False, na=False)]
                if not named.empty:
                    boundaries = named
            edge = boundaries.to_crs("EPSG:32643").geometry.union_all().boundary
    result["analysis_boundary_distance_m"] = (
        [float(point.distance(edge)) for point in centroids] if edge is not None else None
    )
    result["distance_note"] = "Centroid distances in EPSG:32643; road source is current OSM and boundary is the 5 km analytical proxy."
    return result


def _ranked(zones: gpd.GeoDataFrame, limit: int) -> gpd.GeoDataFrame:
    if zones.empty:
        return zones.copy()
    if limit < 1:
        raise ValueError("Export limit must be positive.")
    ranked = zones.to_crs("EPSG:4326").copy()
    ranked["_rank"] = ranked.get("mean_rank", 0.0)
    return ranked.sort_values("_rank", ascending=False).head(limit)


def zones_to_kml(zones: gpd.GeoDataFrame, limit: int = 20) -> bytes:
    """Serialize ranked polygons as a portable KML document."""
    root = ET.Element("kml", xmlns="http://www.opengis.net/kml/2.2")
    document = ET.SubElement(root, "Document")
    ET.SubElement(document, "name").text = "Bannerghatta field-review zones"
    for index, row in _ranked(zones, limit).iterrows():
        placemark = ET.SubElement(document, "Placemark")
        ET.SubElement(placemark, "name").text = f"Priority {len(document)-1}"
        description = "; ".join(
            f"{key}: {row[key]}" for key in ("mean_rank", "area_ha", "nearest_road_distance_m", "analysis_boundary_distance_m")
            if key in row and row[key] is not None
        )
        ET.SubElement(placemark, "description").text = description + ". Relative screening rank only; verify in the field."
        geometry = row.geometry
        polygons = list(geometry.geoms) if isinstance(geometry, MultiPolygon) else [geometry]
        multi = ET.SubElement(placemark, "MultiGeometry") if len(polygons) > 1 else placemark
        for polygon in polygons:
            if not isinstance(polygon, Polygon):
                continue
            polygon_node = ET.SubElement(multi, "Polygon")
            outer = ET.SubElement(ET.SubElement(polygon_node, "outerBoundaryIs"), "LinearRing")
            ET.SubElement(outer, "coordinates").text = " ".join(f"{x},{y},0" for x, y, *_ in polygon.exterior.coords)
            for interior in polygon.interiors:
                inner = ET.SubElement(ET.SubElement(polygon_node, "innerBoundaryIs"), "LinearRing")
                ET.SubElement(inner, "coordinates").text = " ".join(f"{x},{y},0" for x, y, *_ in interior.coords)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def zones_to_gpx(zones: gpd.GeoDataFrame, limit: int = 20) -> bytes:
    """Serialize ranked zone centroids as GPX waypoints for mobile GPS apps."""
    root = ET.Element("gpx", version="1.1", creator="Bannerghatta screening aid",
                      xmlns="http://www.topografix.com/GPX/1/1")
    for priority, (_index, row) in enumerate(_ranked(zones, limit).iterrows(), start=1):
        centroid = row.geometry.centroid
        point = ET.SubElement(root, "wpt", lat=f"{centroid.y:.7f}", lon=f"{centroid.x:.7f}")
        ET.SubElement(point, "name").text = f"Priority {priority}"
        ET.SubElement(point, "desc").text = (
            f"Relative rank {row.get('mean_rank', 'NA')}; area {row.get('area_ha', 'NA')} ha. "
            "Screening candidate; verify in field."
        )
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)


def patrol_brief_pdf(zones: gpd.GeoDataFrame, limit: int = 10) -> bytes:
    """Create a one-page summary PDF of the highest-ranked field-review zones."""
    ranked = _ranked(zones, limit)
    buffer = BytesIO()
    figure = plt.figure(figsize=(8.27, 11.69))
    figure.text(0.08, 0.95, "Bannerghatta field review brief", fontsize=19, weight="bold", color="#1E4D3B")
    figure.text(0.08, 0.915, "Highest relative susceptibility ranks · screening aid", fontsize=10)
    y = 0.87
    if ranked.empty:
        figure.text(0.08, y, "No polygons meet the current high-priority cutoff.", fontsize=11)
    else:
        for priority, (_index, row) in enumerate(ranked.iterrows(), start=1):
            centroid = row.geometry.centroid
            text = (f"{priority}. Rank {float(row.get('mean_rank', 0)):.1f} · {float(row.get('area_ha', 0)):.2f} ha · "
                    f"{centroid.y:.5f}, {centroid.x:.5f}\n"
                    f"   Nearest current OSM road: {row.get('nearest_road_distance_m', 'unavailable')} m · "
                    f"analysis-boundary edge: {row.get('analysis_boundary_distance_m', 'unavailable')} m")
            figure.text(0.08, y, text, fontsize=9, va="top")
            y -= 0.064
    figure.text(0.08, 0.09,
                "Relative ranking only; not a calibrated probability, confirmed encroachment, or legal finding. "
                "The 5 km boundary is an analytical proxy, not the notified ESZ. Verify every location in the field.",
                fontsize=8, wrap=True, color="#8A2E24")
    figure.savefig(buffer, format="pdf", bbox_inches="tight")
    plt.close(figure)
    return buffer.getvalue()
