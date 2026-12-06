"""Read-only local UI. Launch with the repository's Python environment."""

from __future__ import annotations

import argparse
import json
import logging
import math
import mimetypes
import os
import re
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from types import SimpleNamespace
from urllib.parse import parse_qs, unquote, urlsplit

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(1, str(HERE.parent))
os.environ["MPLCONFIGDIR"] = str(HERE / "generated" / "matplotlib")

from slack_integration.config import health_status
from web_ui.catalog import REPORTS, ROOT, Catalog, read_json, safe
from web_ui.raster_view import feature_collection, render

LOG = logging.getLogger("bannerghatta.web")
EXPORT_LOCK = Lock()
STATIC = {
    "index.html", "styles.css", "app.js", "map.js", "components.js", "assets/forest.svg",
    "assets/map-theme.js", "assets/map-theme.css", "assets/local-map-context.geojson",
}
VENDOR = HERE / "assets/vendor/leaflet"
FORMATS = {
    "geojson": "application/geo+json", "kml": "application/vnd.google-earth.kml+xml",
    "gpx": "application/gpx+xml", "pdf": "application/pdf", "csv": "text/csv",
}


def json_bytes(obj):
    return json.dumps(obj, allow_nan=False, ensure_ascii=False, separators=(",", ":")).encode()


def patrol(run, tier):
    import geopandas as gpd

    key = "forecast-zones" if run.kind == "forecast" else "historic-zones"
    relative = run.vector(key)
    if relative is None:
        raise FileNotFoundError(key)
    zones = gpd.read_file(run.checked_file(relative)).to_crs("EPSG:4326")
    if zones.empty:
        return zones
    if run.kind == "forecast":
        return zones.loc[zones["tier"] == tier].head(20)
    projected = zones.geometry.to_crs("EPSG:32643").centroid.to_crs("EPSG:4326")
    zones["longitude"], zones["latitude"] = projected.x, projected.y
    zones = zones.sort_values("mean_rank", ascending=False)
    zones["priority"] = range(1, len(zones) + 1)
    return zones


def export(run, tier, kind):
    if kind == "csv" and run.kind == "historical":
        import geopandas as gpd

        from app import _change_summary_csv

        layers = {attr: gpd.read_file(run.file(run.vector(key)))
                  for attr, key in (("vegetation_loss", "loss"), ("new_built_up", "built"))}
        return _change_summary_csv(SimpleNamespace(**layers), run.manifest()), "change_summary.csv"
    zones = patrol(run, tier)
    if zones.empty:
        raise FileNotFoundError("No patrol zones are saved for this tier.")
    with EXPORT_LOCK:
        if run.kind == "forecast" and kind in {"geojson", "gpx", "kml", "pdf"}:
            from forecast_exports import DISCLAIMER, export_zones

            period = "_".join(map(str, run.period))
            label = kind.upper() if kind != "geojson" else "GeoJSON"
            disclaimer = run.manifest().get("disclaimer", DISCLAIMER)
            return export_zones(zones, run.provenance, label, run.period, disclaimer=disclaimer), (
                f"bannerghatta_{period}_{run.provenance.lower()}_{tier.split()[0].lower()}.{kind}")
        from field_exports import patrol_brief_pdf, zones_to_gpx, zones_to_kml

        functions = {"gpx": zones_to_gpx, "kml": zones_to_kml, "pdf": patrol_brief_pdf}
        return functions[kind](zones), f"bannerghatta_field_review.{kind}"


def evidence(run, priority):
    if run.kind != "historical":
        raise FileNotFoundError("Historical evidence")
    from app import _polygon_ndvi_series

    zones = patrol(run, "High Risk")
    geometry = zones.loc[zones["priority"] == priority, "geometry"]
    if geometry.empty or not run.annual():
        return []
    safe_paths = run.annual()
    annual_directory = run.file(next(iter(safe_paths.values()))).parent
    # The helper reads annual_*.tif from its directory; refuse escaped symlink paths.
    for match in annual_directory.glob("annual_*.tif"):
        if not match.resolve().is_relative_to(annual_directory):
            raise ValueError("An annual image is outside the saved input folder.")
    return _polygon_ndvi_series(geometry.iloc[0], annual_directory).to_dict("records")


def overview_stats(run):
    if run.kind != "historical":
        return {}
    result = {}
    zones = run.vector("historic-zones")
    if zones:
        result["high_zone_count"] = len(feature_collection(run.file(zones))["features"])
    files = ("input/aoi_boundaries.geojson", "input/aoi_stack.tif", "screening/screening_arrays.npz")
    if all(run.has(path) for path in files):
        import numpy as np

        from app import _usable_coverage_percent

        boundary, stack, arrays = map(run.file, files)
        with np.load(arrays, allow_pickle=False) as saved:
            result["usable_coverage"] = _usable_coverage_percent(
                SimpleNamespace(boundaries_path=boundary, stack_path=stack),
                SimpleNamespace(valid_mask=saved["valid_mask"]))
    return result


def viewer_identity():
    try:
        commit = subprocess.check_output(
            ["git", "rev-parse", "--short=7", "HEAD"], cwd=ROOT,
            stderr=subprocess.DEVNULL, timeout=2, text=True,
        ).strip()
    except (OSError, subprocess.SubprocessError):
        commit = ""
    return {"commit": commit if re.fullmatch(r"[0-9a-f]{7,12}", commit) else "unknown",
            "started_at": datetime.now(UTC).isoformat(timespec="seconds")}


class Handler(BaseHTTPRequestHandler):
    server_version = "BannerghattaLocal"

    def do_GET(self):
        if self.headers.get("Host") not in {f"127.0.0.1:{self.server.server_port}",
                                             f"localhost:{self.server.server_port}"}:
            self.problem(403, "Use the local address printed by the server.")
            return
        parsed = urlsplit(self.path)
        path = unquote(parsed.path)
        try:
            if path.startswith("/api/"):
                self.api(path.strip("/").split("/")[1:], parse_qs(parsed.query))
                return
            self.static(path)
        except (FileNotFoundError, KeyError):
            self.problem(404, "This saved output is unavailable.")
        except (ValueError, TypeError, AttributeError, IndexError, OSError) as exc:
            if isinstance(exc, (BrokenPipeError, ConnectionResetError, ConnectionAbortedError)):
                return
            LOG.warning("Could not use saved artifact (%s)", type(exc).__name__)
            self.problem(422, "The selected artifact is malformed, incomplete, or incompatible.")
        except Exception:
            LOG.exception("Unexpected viewer error")
            self.problem(500, "The local viewer could not read this output.")

    def log_message(self, pattern, *args):
        LOG.debug(pattern, *args)

    def headers_for(self, length, mime, name=None, bounds=None, status=200):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data: "
                         "https://basemaps.cartocdn.com https://server.arcgisonline.com "
                         "https://tile.opentopomap.org https://tile.openstreetmap.org; "
                         "object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
        if name:
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
        if bounds:
            self.send_header("X-Map-Bounds", json.dumps(bounds))
        self.end_headers()

    def bytes(self, payload, mime, *, name=None, bounds=None, status=200):
        self.headers_for(len(payload), mime, name, bounds, status)
        self.wfile.write(payload)

    def json(self, obj, *, name=None, status=200):
        self.bytes(json_bytes(obj), "application/json; charset=utf-8", name=name, status=status)

    def problem(self, status, message):
        self.json({"error": message}, status=status)

    def send_file(self, path, mime, name=None):
        with path.open("rb") as stream:
            self.headers_for(os.fstat(stream.fileno()).st_size, mime, name)
            shutil.copyfileobj(stream, self.wfile)

    def static(self, path):
        relative = "index.html" if path == "/" else path.lstrip("/")
        if relative in STATIC:
            target = HERE / relative
        elif relative.startswith("assets/vendor/leaflet/"):
            target = (HERE / relative).resolve()
            if not target.is_relative_to(VENDOR) or target.suffix not in {".css", ".js", ".png"}:
                raise FileNotFoundError(relative)
        else:
            raise FileNotFoundError(relative)
        self.send_file(target, mimetypes.guess_type(target)[0] or "application/octet-stream")

    def api(self, parts, query):
        if parts == ["health"]:
            self.json({**self.server.identity, "slack": health_status()})
            return
        if parts == ["map-config"]:
            self.json({"cartoKey": os.environ.get("BANNERGHATTA_CARTO_BASEMAP_KEY", "").strip()})
            return
        if parts == ["guide"]:
            self.send_file(ROOT / "VALIDATION_REVIEW_GUIDE.md", "text/markdown", "VALIDATION_REVIEW_GUIDE.md")
            return
        runs, issues = self.server.catalog.discover()
        if parts == ["runs"]:
            self.json({"runs": [run.summary() for run in runs], "skipped": issues})
            return
        if len(parts) < 2 or parts[0] != "runs":
            raise KeyError(parts)
        run = next((row for row in runs if row.id == parts[1]), None)
        if run is None:
            raise FileNotFoundError("Run")
        action = parts[2:]
        if not action:
            self.json(run.details())
        elif action == ["overview"]:
            self.json(safe(overview_stats(run)))
        elif action == ["reports"]:
            names = query.get("name", [])
            if any(name not in REPORTS for name in names):
                raise KeyError(names)
            data, errors = run.get_reports(names)
            self.json({"reports": data, "errors": errors})
        elif len(action) == 2 and action[0] == "vector":
            key = action[1]
            relative = run.vector(key)
            if relative is None:
                raise FileNotFoundError(key)
            self.json(safe(feature_collection(run.checked_file(relative))))
        elif len(action) == 2 and action[0] == "raster":
            values = [float(query.get(name, [default])[0]) for name, default in
                      (("threshold", 0), ("medium", 40), ("high", 70))]
            threshold, medium, high = values
            if not all(math.isfinite(n) for n in values) or not (0 <= threshold <= 1 and 0 <= medium < high <= 100):
                raise ValueError("Invalid display thresholds.")
            png, bounds = render(run, action[1], threshold, medium, high)
            self.bytes(png, "image/png", bounds=bounds)
        elif action == ["patrol"]:
            frame = patrol(run, self.tier(query))
            self.json(safe(json.loads(frame.to_json(drop_id=True))))
        elif action == ["evidence"]:
            self.json(safe(evidence(run, int(query["priority"][0]))))
        elif len(action) == 2 and action[0] == "export" and action[1] in FORMATS:
            data, name = export(run, self.tier(query), action[1])
            self.bytes(data, FORMATS[action[1]], name=name)
        elif action == ["download"]:
            relative = query["file"][0]
            if relative not in run.downloads():
                raise FileNotFoundError(relative)
            path = run.checked_file(relative)
            if path.suffix == ".json":
                self.json(safe(read_json(path)), name=path.name)
            else:
                self.send_file(path, mimetypes.guess_type(path)[0] or "application/octet-stream", path.name)
        else:
            raise KeyError(parts)

    @staticmethod
    def tier(query):
        tier = query.get("tier", ["High Risk"])[0]
        if tier not in {"High Risk", "Medium Risk"}:
            raise ValueError("Unknown saved tier.")
        return tier


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, action="append",
                        help="Approved output folder to scan. Repeat to include more folders.")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    roots = ([folder.resolve() for folder in args.output] if args.output else
             [ROOT / name for name in (".cache", "outputs", "work")])
    if args.output and any(not folder.is_dir() or folder == ROOT or folder.parent == folder
                           for folder in roots):
        parser.error("--output must name a specific saved-output directory.")
    logging.basicConfig(level=logging.INFO)
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        server.catalog = Catalog(tuple(roots))
        server.identity = viewer_identity()
        print(f"Local URL http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
