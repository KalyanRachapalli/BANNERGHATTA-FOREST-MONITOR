"""Render approved fields from saved runs into Slack cards and coarse patrol exports."""
from __future__ import annotations

import hashlib
import json
import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path

from .config import Settings, dashboard_base
from .delivery import Delivery
from .outbox import Job

FORECAST = "forecast_manifest.json"
ARCHIVE = "period_summary.json"
LIVE = "run_manifest.json"
PATROL = "forecast_patrol_zones.geojson"
EVALUATION = "model/forecast_evaluation.json"
EVENTS = {"failed": "Run failed", "cancelled": "Run cancelled", "stalled": "Run timed out",
          "stopped": "Run stopped", "unexpected": "Run ended unexpectedly"}

STAGES = {
    "worker_setup": "Worker setup",
    "data_acquisition": "Data acquisition",
    "ingest": "Satellite data ingestion",
    "Earth Engine initialization": "Earth Engine initialization",
    "tile export": "Satellite tile export",
    "mosaicking": "Satellite tile mosaicking",
    "raster export validation": "Raster validation",
    "Sentinel-2 composite": "Satellite compositing",
    "screening": "Historical change screening",
    "screen_validation": "Historical inputs and dates",
    "screen_raster": "Historical raster comparison",
    "screen_vectors": "Historical polygon export",
    "validation": "Input validation",
    "train_samples": "Training sample selection",
    "forest_fit": "Random Forest fitting",
    "fit_primary": "Primary model fitting",
    "fit_benchmarks": "Benchmark model fitting",
    "select_forest": "Random Forest selection",
    "calibrate": "Model calibration",
    "calibration_oof": "Out-of-fold calibration",
    "block_sensitivity": "Spatial sensitivity evaluation",
    "evaluate": "Model evaluation",
    "raster_writing": "Raster export",
    "zone_writing": "Patrol zone creation",
    "driver stack": "Driver preparation",
    "sampling": "Training sample selection",
    "spatial CV": "Spatial cross-validation",
    "fit": "Model fitting",
    "model": "Model fitting",
    "forecast_inference": "Forecast inference",
    "zone_serialization": "Patrol zone export",
    "metadata": "Run metadata",
    "publish": "Result publication",
}


def years(values) -> tuple[int, ...]:
    if not isinstance(values, (list, tuple)) or len(values) != 2:
        return ()
    parsed = []
    for value in values:
        if type(value) is int:
            year = value
        elif isinstance(value, str) and re.fullmatch(r"\d{4}(?:-\d{2}-\d{2})?", value):
            year = int(value[:4])
        else:
            return ()
        if not 2000 <= year <= 2100:
            return ()
        parsed.append(year)
    return tuple(parsed) if parsed[0] <= parsed[1] else ()


def _object(value) -> dict:
    return value if isinstance(value, dict) else {}


def _number(value, low=0, high=1e10) -> float | None:
    return float(value) if type(value) in (int, float) and low <= value <= high else None


def _read(root: Path, name: str, *, expected=None):
    path = (root / name).resolve()
    if not path.is_relative_to(root):
        raise ValueError("Artifact is outside the run.")
    with path.open("rb") as stream:
        content = stream.read(64 * 1024 * 1024 + 1)
    if len(content) > 64 * 1024 * 1024:
        raise ValueError("Artifact exceeds the size limit.")
    if expected and hashlib.sha256(content).hexdigest() != expected:
        raise ValueError("Artifact does not match its manifest.")
    return json.loads(content)


def _optional(root: Path, name: str, *, expected=None):
    try:
        return _read(root, name, expected=expected)
    except (OSError, ValueError):
        return None


def _text(value: str, style="plain_text") -> dict:
    return {"type": style, "text": value}


def _section(value: str, style="plain_text") -> dict:
    return {"type": "section", "text": _text(value, style)}


def _button(label: str, url: str, action: str) -> dict:
    return {"type": "button", "text": _text(label), "url": url, "action_id": action}


def _card(title, sections, context, button=None) -> dict:
    blocks = [{"type": "header", "text": _text(title)}, *sections]
    blocks.append({"type": "context", "elements": [_text(context)]})
    if button:
        blocks.append({"type": "actions", "elements": [button]})
    return {"text": f"{title}. {context}", "blocks": blocks}


def _context(workflow: str, source: dict) -> str:
    prefix = "Synthetic demonstration. " if source.get("provenance") == "SYNTHETIC" else ""
    label = "Forecast scenario estimate" if workflow == "forecast" else "Historical screening"
    return f"{prefix}{label}. Verify on the ground."


def _link(settings, period, workflow, page, label):
    base = dashboard_base(settings.dashboard_url)
    if base and period:
        start, end = period
        return _button(label, f"{base}/?workflow={workflow}&start={start}&end={end}#{page}", "open_dashboard")
    return None


def _title(value, period):
    return f"{value} · {period[0]}–{period[1]}" if period else value


def _duration(root: Path, payload: dict) -> str:
    seconds = _number(payload.get("seconds"))
    if seconds is None:
        seconds = _number(_object(_optional(root, "run_timings.json")).get("elapsed_seconds"))
    if seconds is None:
        rows = _optional(root, "stage_timings.json")
        if isinstance(rows, list) and rows:
            elapsed = [_number(_object(row).get("seconds"), low=-0.001) for row in rows]
            if all(value is not None for value in elapsed):
                seconds = sum(value for value in elapsed if value is not None)
    return f"Duration {seconds:,.1f} s" if seconds is not None else "Duration unavailable"


def _stats(source, fields):
    lines = []
    for key, label, unit, precision in fields:
        value = _number(source.get(key))
        if value is not None:
            lines.append(f"{label}  {value:,.{precision}f}{unit}")
    return lines


_UNVALIDATED = "Independent holdout metrics are unavailable. Model validation is unavailable."


def _has_holdout(root: Path, source: dict) -> bool:
    hashes = _object(source.get("artifacts"))
    report = _object(_optional(root, EVALUATION, expected=hashes.get(EVALUATION) or
                               hashes.get(EVALUATION.replace("/", "\\"))))
    cohorts = report.get("cohorts")
    return (all(report.get(key) == source.get(key) for key in ("schema", "cache_key", "provenance"))
            and isinstance(cohorts, list) and any(
                _number(_object(model).get("pr_auc"), high=1) is not None
                for cohort in cohorts for model in _object(_object(cohort).get("models")).values()
            ))


def _forecast_warnings(root: Path, source: dict) -> list[str]:
    warnings = [] if _has_holdout(root, source) else [_UNVALIDATED]
    coverage = [_number(_object(band).get("valid_fraction"), high=1)
                for year in _object(source.get("annual_health")).values()
                for band in _object(_object(year).get("reflectance")).values()]
    if any(value is not None and value < 0.8 for value in coverage):
        warnings.append("At least one reflectance band has low valid coverage.")
    if not coverage or all(value is None for value in coverage):
        warnings.append("Reflectance coverage was not recorded.")
    source_info = _object(source.get("input_sources"))
    counts = _object(source_info.get("scene_counts"))
    if any(_object(count).get("sr_scenes") == 0 and _object(count).get("matched_toa_scenes") == 0
           for count in counts.values()):
        warnings.append("At least one season recorded no usable Sentinel-2 scene matches.")
    if not (root / PATROL).is_file():
        warnings.append("The saved patrol layer is missing.")
    return warnings


def _complete(root: Path, payload: dict, source: dict, workflow: str, period, settings: Settings) -> Delivery:
    if workflow == "forecast":
        lines = _stats(_object(source.get("stats")), (
            ("standing_forest_ha", "Standing forest", " ha", 1),
            ("high_risk_ha", "Area in the highest risk decile", " ha", 1),
            ("high_priority_zones", "High Risk zones", "", 0),
        ))
        warnings = _forecast_warnings(root, source)
    elif payload["artifact"] == ARCHIVE:
        lines = _stats(source, (
            ("conversion_ha", "Tree-to-built candidates", " ha", 2),
            ("polygons", "Candidate patches", "", 0),
            ("paired_land_cover_ha", "Area observed in both periods", " ha", 1),
        ))
        warnings = ["Independent field validation metrics are unavailable."]
    else:
        lines = _stats(_object(source.get("screening_summary")), (
            ("vegetation_loss_area_ha", "Vegetation loss candidates", " ha", 1),
            ("new_built_up_area_ha", "Built-up candidates", " ha", 1),
            ("vegetation_loss_polygons", "Vegetation loss patches", "", 0),
            ("new_built_up_polygons", "Built-up patches", "", 0),
        ))
        warnings = ["Independent field validation metrics are unavailable."] if source.get("validation_status") != "validated" else []
        if _object(source.get("warnings")).get("low_coverage_warning") is True:
            warnings.append("The saved run flagged low clear-observation coverage.")
    title = _title("Forecast completed" if workflow == "forecast" else "Historical screening completed", period)
    summary = _section("\n".join([_duration(root, payload), *(lines or ["Headline statistics unavailable."])]))
    sections = [summary, *([_section("\n".join(warnings))] if warnings else [])]
    return Delivery(_card(title, sections, _context(workflow, source),
                          _link(settings, period, workflow, workflow, "Open in dashboard")))


def _location(point: dict) -> tuple[float, float] | None:
    lat = _number(point.get("latitude"), low=-80, high=84)
    lon = _number(point.get("longitude"), low=72, high=78)
    return (lat, lon) if lat is not None and lon is not None else None


def _coarse(location, forward, inverse) -> tuple[str, str] | None:
    lat, lon = location
    x, y = forward.transform(lon, lat)
    if not (math.isfinite(x) and math.isfinite(y)):
        return None
    lon, lat = inverse.transform(math.floor(x / 1000) * 1000 + 500,
                                 math.floor(y / 1000) * 1000 + 500)
    # Restrict the stored point to the grid centre to sub-metre serialization precision.
    return f"{lat:.6f}", f"{lon:.6f}"


def _road_band(value) -> str:
    metres = _number(value)
    if metres is None:
        return "Unavailable"
    if metres < 100:
        return "Under 100 m"
    if metres <= 500:
        return "100–500 m"
    return "Over 500 m"


def _exports(waypoints, *, exact=False) -> list[dict]:
    if not waypoints:
        return []
    gpx = ET.Element("gpx", version="1.1", creator="Bannerghatta Forest Monitor", xmlns="http://www.topografix.com/GPX/1/1")
    kml = ET.Element("kml", xmlns="http://www.opengis.net/kml/2.2")
    document = ET.SubElement(kml, "Document")
    for lat, lon in waypoints:
        label = "Exact patrol point" if exact else "Patrol grid centre"
        ET.SubElement(ET.SubElement(gpx, "wpt", lat=lat, lon=lon), "name").text = label
        placemark = ET.SubElement(document, "Placemark")
        ET.SubElement(placemark, "name").text = label
        ET.SubElement(ET.SubElement(placemark, "Point"), "coordinates").text = f"{lon},{lat},0"
    stem = "patrol-exact" if exact else "patrol-1km"
    title = "Exact patrol points" if exact else "Coarse patrol points"
    return [{"filename": f"{stem}.{extension}", "title": f"{title} ({extension.upper()})",
             "content": ET.tostring(root, encoding="unicode", xml_declaration=True)}
            for extension, root in (("gpx", gpx), ("kml", kml))]


def _patrol(root: Path, source, period, settings: Settings) -> Delivery:
    data = _object(_read(root, PATROL, expected=_object(source.get("artifacts")).get(PATROL)))
    features = data.get("features")
    if not isinstance(features, list):
        raise TypeError("Saved patrol features are missing.")
    selected = {}
    for feature in features:
        props = _object(_object(feature).get("properties"))
        rank = props.get("priority")
        if props.get("tier") == "High Risk" and type(rank) is int and 0 < rank <= 1_000_000_000:
            selected.setdefault(rank, props)
    exact = settings.privacy == "exact"
    coarse = settings.privacy == "coarse"
    if exact and not settings.allow_exact:
        raise ValueError("Exact Slack coordinates require explicit authorization.")
    entries = [([(rank, selected[rank])], None) for rank in sorted(selected)]
    if coarse:
        from pyproj import Transformer

        forward = Transformer.from_crs(4326, 32643, always_xy=True)
        inverse = Transformer.from_crs(32643, 4326, always_xy=True)
        cells = {}
        for group, _ in entries:
            location = _location(group[0][1])
            if location is not None and (point := _coarse(location, forward, inverse)) is not None:
                cells.setdefault(point, []).extend(group)
        # Entries arrived in priority order, so insertion order is best priority per cell.
        entries = [(group, point) for point, group in cells.items()]

    rows, waypoints = [], []
    geographical = coarse or exact
    fmt = "{:>8}" + ("  {:>9}  {:>10}  {:>12}  {}" if geographical else "")
    fields = ("Area (ha)", "Score", "Road band", "Exact coordinates" if exact else "1 km grid centre")
    header = fmt.format("Priority", *(fields if geographical else ()))
    for group, point in entries[:settings.top_n]:
        rank, props = group[0]
        fields = ()
        if geographical:
            if exact and (location := _location(props)) is not None:
                point = tuple(map(str, location))
            if point:
                waypoints.append(point)
            probability = _number(props.get("mean_probability"), high=1)
            percentile = _number(props.get("mean_rank"), high=100)
            areas = [_number(zone.get("area_ha")) for _, zone in group]
            combined = f"{sum(areas):.1f}" if None not in areas else "-"
            score = f"{probability:.0%}" if probability is not None else f"P{percentile:.1f}" if percentile is not None else "-"
            fields = (combined, score, _road_band(props.get("nearest_road_distance_m")), ", ".join(point) if point else "-")
        count = f"  {len(group)} zones in this cell" if len(group) > 1 else ""
        rows.append(fmt.format(rank, *fields) + count)
    sections = [_section("```\n" + "\n".join([header, *rows[i:i + 15]]) + "\n```", "mrkdwn")
                for i in range(0, len(rows), 15)] or [_section("No High Risk zones were recorded.")]
    if coarse and entries:
        sections.append(_section("Each row shows a distinct grid cell. Areas are combined. Scores and road bands use the best-priority zone."))
    elif coarse and selected:
        sections = [_section("No High Risk zones have a usable location.")]
    if exact:
        sections.insert(0, _section("Privacy warning. Exact locations are included in this Slack card and its exports."))
    elif waypoints:
        sections.append(_section("Coordinates and GPX/KML use 1 km grid centres. Scores are saved scenario estimates."))
    if not _has_holdout(root, source):
        sections.append(_section(_UNVALIDATED))
    return Delivery(_card(_title("High Risk patrol digest", period), sections, _context("forecast", source),
                          _link(settings, period, "forecast", "patrol", "Open map")), _exports(waypoints, exact=exact))


def render(job: Job, settings: Settings) -> Delivery:
    payload = job.payload
    workflow = payload["workflow"]
    if workflow not in ("historical", "forecast"):
        raise ValueError("Unsupported Slack workflow.")
    if job.event in EVENTS:
        stage = STAGES.get(payload.get("stage"), "Analysis")
        guidance = {
            "failed": "The stage stopped with an error. See the local run log for details.",
            "cancelled": "The run was stopped before publication. See the local run log for details.",
            "stopped": "The dashboard stopped the process before publication.",
            "unexpected": "The live worker exited without recording an outcome. See the local worker log.",
            "stalled": "The job exceeded its runtime limit. See the local worker log and timing report.",
        }
        if not re.fullmatch(r"[0-9a-f]{20}", job.run_id):
            raise ValueError("Invalid run ID.")
        root = Path(payload["directory"]).resolve()
        period = years(payload.get("period"))
        source = _object(_optional(root, FORECAST if workflow == "forecast" else payload.get("artifact", LIVE)))
        if not period:
            period = years(source.get("inference") if workflow == "forecast"
                           else [source.get("start_year"), source.get("end_year")])
        title = _title(EVENTS[job.event], period)
        reference = "Local log reference unavailable in preview." if payload.get("preview") else f"Local log reference  {job.run_id}"
        sections = [_section(f"Workflow  {workflow.title()}\nStage  {stage}\n{guidance[job.event]}\n{reference}")]
        if workflow == "forecast" and not _has_holdout(root, source):
            sections.append(_section(_UNVALIDATED))
        return Delivery(_card(title, sections, _context(workflow, source or payload)))
    root = Path(payload["directory"]).resolve()
    artifact = payload["artifact"]
    if artifact not in (FORECAST, ARCHIVE, LIVE):
        raise ValueError("Unsupported run artifact.")
    if artifact == LIVE:
        _read(root, LIVE)
        source = _object(_read(root, "run_config.json"))
        dates = _object(source.get("actual_comparison_dates"))
        period = years([dates.get("first"), dates.get("second")])
        if not period:
            parameters = _object(source.get("parameters"))
            period = years([parameters.get("past_date"), parameters.get("current_date")])
        if source.get("synthetic") is True or _object(source.get("parameters")).get("synthetic") is True:
            source = {**source, "provenance": "SYNTHETIC"}
    else:
        source = _object(_read(root, artifact))
        period = years(source.get("inference") if artifact == FORECAST else
                       [source.get("start_year"), source.get("end_year")])
    if job.event == "patrol" and artifact == FORECAST:
        return _patrol(root, source, period, settings)
    if job.event == "finished":
        return _complete(root, payload, source, workflow, period, settings)
    raise ValueError("Unsupported Slack event.")
