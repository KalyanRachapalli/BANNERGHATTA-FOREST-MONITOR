"""Read-only Streamlit views for the three-year forecast."""
from __future__ import annotations

import json
import os
from pathlib import Path

import folium
import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
import streamlit as st
from rasterio.enums import Resampling
from rasterio.vrt import WarpedVRT
from streamlit_folium import st_folium

from config import CACHE_DIR
from forecast_data import NODATA, SCHEMA
from forecast_exports import export_zones
from forecast_pipeline import MAIN, MANIFEST

TAB_NAMES = ("3-Year Future Forecast (2026–2029)", "Model Accuracy & 2021–2026 Proof",
             "Field Patrol Priorities & Exports")
DRIVERS = {"d_road": "Distance to roads", "d_edge": "Distance to forest edge",
           "d_built": "Distance to built land", "slope": "Slope", "hist_loss_rate": "Past forest loss"}
RANK_COLORS = np.asarray([(59, 122, 87), (217, 130, 43), (184, 58, 45)], dtype="uint8")
BIVARIATE_COLORS = np.asarray([
    [(30, 77, 59), (71, 122, 97), (165, 197, 183)],
    [(158, 81, 19), (217, 130, 43), (241, 197, 139)],
    [(130, 26, 18), (184, 58, 45), (231, 165, 153)],
], dtype="uint8")


def _mtime(path):
    return path.stat().st_mtime_ns


@st.cache_data(show_spinner=False)
def _reports(root, manifest_version, report_version):
    manifest = json.loads((root / MANIFEST).read_text(encoding="utf-8"))
    report = json.loads((root / "model/forecast_evaluation.json").read_text(encoding="utf-8"))
    if (manifest["schema"] != SCHEMA or manifest["cache_key"] != report["cache_key"]
            or manifest["provenance"] != report["provenance"] or manifest["provenance"] not in {"REAL", "SYNTHETIC"}):
        raise ValueError("The forecast manifest and evaluation report do not match.")
    return manifest, report


@st.cache_data(show_spinner=False)
def _zones(path, version):
    return gpd.read_file(path)


@st.cache_data(show_spinner=False)
def _overlay(path, version, uncertainty_path, uncertainty_version, key, layer):
    with rasterio.open(path) as source, WarpedVRT(source, crs="EPSG:4326", nodata=NODATA) as geo:
        if source.tags().get("CACHE_KEY") != key:
            raise ValueError("Forecast raster generation differs from the completion manifest.")
        ratio = min(1., 900 / max(geo.width, geo.height))
        sizes = (max(1, round(geo.height * ratio)), max(1, round(geo.width * ratio)))
        band = 1 if layer == "Calibrated probability" else 2
        values = geo.read(band, out_shape=sizes, resampling=Resampling.nearest)
        bounds = geo.bounds
    rgba = np.zeros((*values.shape, 4), dtype="uint8")
    valid = np.isfinite(values) & (values != NODATA)
    if layer == "Calibrated probability":
        # The displayed opacity increases with absolute probability from 0 to 100%.
        probability = np.clip(values[valid], 0, 1)
        rgba[valid, :3] = RANK_COLORS[2]
        rgba[valid, 3] = (40 + probability * 200).astype("uint8")
    else:
        tier = np.digitize(values, [80, 90])
        if layer == "Risk × uncertainty":
            with rasterio.open(uncertainty_path) as source, WarpedVRT(source, crs="EPSG:4326", nodata=NODATA) as geo:
                if source.tags().get("CACHE_KEY") != key:
                    raise ValueError("Forecast uncertainty generation differs from its manifest.")
                uncertainty = geo.read(1, out_shape=sizes, resampling=Resampling.nearest)
            valid &= np.isfinite(uncertainty) & (uncertainty != NODATA)
            spread = np.digitize(uncertainty, [.05, .15])
            rgba[valid, :3] = BIVARIATE_COLORS[tier[valid], spread[valid]]
        else:
            rgba[valid, :3] = RANK_COLORS[tier[valid]]
        rgba[valid, 3] = 209
    return rgba, [[bounds.bottom, bounds.left], [bounds.top, bounds.right]]


def _metric(value, style=".3f"):
    return format(value, style) if value is not None else "Unavailable"


def _forecast_tab(root, manifest, report):
    st.write("This map ranks standing forest by estimated chance of conversion to built land by 2029. "
             "Compare rank with the probability and tree disagreement before choosing patrol locations.")
    stats = manifest["stats"]
    if stats.get("execution", {}).get("forecast_model") == "refit_through_2026":
        st.caption("The map uses a forecast refit with outcomes through 2026. Held-out scores and driver importance use the separate model fitted through 2021.")
    left, zones, confidence, boundary = st.columns(4)
    left.metric("High-Risk Standing Forest (ha)", f"{stats['high_risk_ha']:,.1f}")
    zones.metric("Top Priority Patrol Zones", f"{stats['high_priority_zones']:,}")
    confidence.metric("Average Forecast Confidence", f"{stats['average_tree_agreement']:.0%}",
                      help="Average tree agreement, computed as 1 minus twice the tree-score standard deviation. It measures ensemble spread.")
    boundary.metric("Official ESZ Mask Status", "Applied" if manifest["official_esz_mask_applied"] else "5 km proxy")
    choice = st.radio("Map layer", ["Forecast risk rank", "Calibrated probability", "Risk × uncertainty"], horizontal=True)
    path, uncertainty_path = (root / name for name in ("forecast_3yr_2026_2029.tif", "forecast_3yr_uncertainty.tif"))
    rgba, bounds = _overlay(path, _mtime(path), uncertainty_path, _mtime(uncertainty_path), manifest["cache_key"], choice)
    center = [(bounds[0][i] + bounds[1][i]) / 2 for i in range(2)]
    fmap = folium.Map(location=center, tiles="OpenStreetMap", control_scale=True)
    folium.raster_layers.ImageOverlay(image=rgba, bounds=bounds, pixelated=True).add_to(fmap)
    fmap.fit_bounds(bounds)
    st_folium(fmap, height=400, use_container_width=True, returned_objects=[], key="forecast_map")
    with st.expander("How to Read This Forecast", expanded=True):
        st.write("Risk rank compares forest pixels on a 0–100 scale. Ochre marks ranks 80–89 and red marks ranks 90 and above. "
                 "On the probability layer, darker red means higher estimated probability. In the combined layer, "
                 "lighter shades within each risk tier show greater disagreement among trees.")
        st.caption(manifest["disclaimer"])
    importance = {DRIVERS[key]: report["driver_importance"][key] for key in DRIVERS if key in report["driver_importance"]}
    st.subheader("Which drivers the forest model used most")
    frame = pd.DataFrame({"Driver": list(importance), "Model importance": list(importance.values())})
    st.vega_lite_chart(frame, {"mark": {"type": "bar", "color": "#3B7A57"},
                              "encoding": {"y": {"field": "Driver", "type": "nominal", "sort": "-x"},
                                           "x": {"field": "Model importance", "type": "quantitative"}}}, use_container_width=True)
    if "d_road" not in report["driver_importance"]:
        st.caption("Road distance is unavailable as a training feature without dated OSM snapshots.")


def _table_row(label, metrics):
    row = {"Cohort or model": label, "Observed pixels": metrics.get("pixels"), "Conversions": metrics.get("positives"),
           "PR-AUC": metrics.get("pr_auc"), "ROC-AUC": metrics.get("roc_auc"), "Brier score": metrics.get("brier_score")}
    for percent, values in metrics.get("top_area", {}).items():
        row[f"Precision at {percent}%"] = values["precision"]
        row[f"Capture at {percent}%"] = values["capture"]
    return row


def _accuracy_tab(report, manifest):
    st.subheader("Data source")
    provenance = manifest.get("provenance", report.get("provenance", "Unknown"))
    settings = manifest.get("stats", {}).get("execution", report.get("execution", {}))
    label = settings.get("training_label_rule", {})
    threshold = label.get("threshold", settings.get("built_prob_threshold"))
    rule = f"Built probability at least {threshold:g}" if threshold is not None else "Dynamic World argmax"
    if label.get("require_persistence", settings.get("persistent_labels", False)):
        rule += " with persistence where follow-up is available"
    st.write(f"**{provenance}** | TRAIN labels use {rule} | TRAIN negative-to-positive ratio {settings.get('neg_ratio', 1)}:1.")
    st.caption("TEST labels use Dynamic World argmax.")
    features = manifest.get("feature_names", report.get("feature_names", []))
    st.write("Forecast predictors")
    st.write(", ".join(features) if features else "Feature names unavailable.")
    st.write("The model was fitted using only outcomes through 2021. Testing covers unseen 3-year periods "
             "2021–2024, 2022–2025, and 2023–2026. Shared locations may appear in multiple test periods.")
    execution = report.get("execution", {})
    if execution.get("fast"):
        st.caption("Development run with reduced sample and tree counts.")
    if execution.get("eval_negative_fraction", 1) < 1:
        st.caption("Metrics estimate full area using a weighted sample of negative pixels.")
    pooled = report["pooled"][MAIN]
    a, b, c = st.columns(3)
    a.metric("Top-10% Area Capture Rate", _metric(pooled.get("top_area", {}).get("10", {}).get("capture"), ".1%"))
    b.metric("PR-AUC", _metric(pooled.get("pr_auc")))
    c.metric("ROC-AUC", _metric(pooled.get("roc_auc")))
    uncertainty = report.get("test_uncertainty", {})
    if uncertainty.get("status") == "ok":
        bounds = uncertainty["models"][MAIN]
        capture = " to ".join(f"{x:.1%}" for x in bounds["capture_top_10"])
        pr = " to ".join(f"{x:.3f}" for x in bounds["pr_auc"])
        roc = " to ".join(f"{x:.3f}" for x in bounds["roc_auc"])
        st.caption(f"95% spatial-block intervals | Capture {capture} | PR-AUC {pr} | ROC-AUC {roc}")
    st.caption("Capture is the fraction of observed conversions found in the highest ranked 10% of evaluated forest area. Cards pool all three periods.")
    st.dataframe([_table_row(row["cohort"], row["models"][MAIN]) for row in report["cohorts"]], hide_index=True)
    with st.expander("Compare Models & Baselines"):
        if execution.get("benchmarks") == "skipped":
            st.info("Benchmark models were skipped for this run.")
        st.dataframe([_table_row(name, scores) for name, scores in report["pooled"].items()
                      if not name.startswith("without_")], hide_index=True)
        st.caption("The Random Forest horizon models and optional ensemble use calibrated probabilities. The standalone benchmarks report raw scores.")
        if report["comparisons_unavailable"]:
            st.caption("Road-only and road-exclusion comparisons require dated historical OSM input.")
    with st.expander("Multi-Horizon vs. 3-Year-Only Gain"):
        st.dataframe([_table_row(name, report["pooled"][name])
                      for name in ("multi_horizon_rf", "three_year_only_rf")], hide_index=True)
        st.write("Calibration reliability")
        st.dataframe(pooled.get("reliability", []), hide_index=True)
        st.write("Gain and lift")
        st.dataframe(pooled.get("gain_lift", []), hide_index=True)
    with st.expander("Feature Ablations & SR/TOA Data Quality"):
        if execution.get("ablations") == "skipped":
            st.info("Feature ablations were skipped for this run.")
        st.dataframe([_table_row(name, scores) for name, scores in report["pooled"].items()
                      if name.startswith("without_")], hide_index=True)
        st.dataframe(report["toa_fallback"], hide_index=True)
        st.write("Spatial block sensitivity with 95% block bootstrap intervals")
        if execution.get("block_sensitivity") == "skipped":
            st.info("Block sensitivity was skipped for this run.")
        st.dataframe([{"Block (m)": row["block_m"], "Status": row["status"],
                       "PR-AUC interval": str((row.get("cluster_bootstrap_ci95") or {}).get("pr_auc", "Unavailable"))}
                      for row in report["block_size_sensitivity"]], hide_index=True)


def _patrol_tab(root, manifest):
    path = root / "forecast_patrol_zones.geojson"
    zones = _zones(path, _mtime(path))
    if zones.empty:
        st.info("There are no priority zones in this forecast.")
        return
    tier = st.radio("Risk tier", ["High Risk", "Medium Risk"], horizontal=True)
    selected = zones.loc[zones["tier"] == tier].head(20)
    st.caption(f"Up to 20 areas in the selected tier. {manifest['disclaimer']}")
    if selected.empty:
        st.info("There are no zones in this tier.")
        return
    table = pd.DataFrame({
        "Rank": selected["priority"],
        "Coordinates": [f"{lat:.5f}, {lon:.5f}" for lat, lon in zip(selected["latitude"], selected["longitude"], strict=True)],
        "3-Year Risk Score": selected["mean_rank"].round(1),
        "Calibrated Probability": selected["mean_probability"].map("{:.2%}".format),
        "Uncertainty": selected["mean_uncertainty"].round(4),
        "Distance to Nearest Road (m)": selected["nearest_road_distance_m"],
        "Distance to Boundary (m)": selected["analysis_boundary_distance_m"].round(0),
    })
    st.dataframe(table, hide_index=True)
    columns = st.columns(4)
    provenance = manifest["provenance"]
    for column, kind, mime in zip(columns, ("GeoJSON", "KML", "GPX", "PDF"), ("application/geo+json",
                                   "application/vnd.google-earth.kml+xml", "application/gpx+xml", "application/pdf"), strict=True):
        label = "1-Page PDF Patrol Brief" if kind == "PDF" else kind
        column.download_button(label, export_zones(selected, provenance, kind),
                               file_name=f"bannerghatta_2026_2029_{provenance.lower()}.{kind.lower()}", mime=mime)


def render_forecast_tabs(tabs=None):
    """Serve precomputed artifacts without importing a fitted model or training in the UI."""
    if tabs is None:
        tabs = st.tabs(TAB_NAMES)
    with tabs[0]:
        value = st.text_input("Forecast results folder", value=os.environ.get("BANNERGHATTA_FORECAST_DIR",
                                                                           str(CACHE_DIR / "forecast-2026-2029")),
                              key="forecast_folder")
    root = Path(value).expanduser()
    try:
        manifest, report = _reports(root, _mtime(root / MANIFEST), _mtime(root / "model/forecast_evaluation.json"))
    except FileNotFoundError:
        for tab in tabs:
            with tab:
                st.info("Choose a results folder containing a completed 2026–2029 forecast to view this tab.")
        return
    except (OSError, ValueError, KeyError) as exc:
        for tab in tabs:
            with tab:
                st.error(f"Forecast files could not be opened: {exc}")
        return
    for tab, render in zip(tabs, (lambda: _forecast_tab(root, manifest, report), lambda: _accuracy_tab(report, manifest),
                                  lambda: _patrol_tab(root, manifest)), strict=True):
        with tab:
            if manifest["provenance"] == "SYNTHETIC":
                st.warning("SYNTHETIC DATA · Demonstration only. These are simulated observations and results.")
            else:
                st.caption("REAL satellite inputs · Results use satellite-derived reference labels.")
            try:
                render()
            except (OSError, ValueError, KeyError) as exc:
                st.error(f"Forecast layer could not be displayed: {exc}")
