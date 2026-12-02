"""Input bundle loading for synthetic, precomputed, and live runs."""
from __future__ import annotations

from pathlib import Path

from config import PipelineSettings
from gee_pipeline import build_gee_bundle, refresh_hansen_reference
from performance import timed
from synthetic_data import (
    ArtifactBundle,
    generate_synthetic_bundle,
    load_precomputed_bundle,
)


@timed('ingest')
def load_inputs(mode: str, output_directory: Path, pipeline_settings: PipelineSettings,
                past_date, current_date, same_season: bool = False,
                precomputed_directory: Path | None = None, reuse_live_input: bool = False) -> ArtifactBundle:
    """Load or build the common artifact contract for one run."""
    directory = Path(output_directory) / "input"
    if mode == "synthetic":
        bundle = generate_synthetic_bundle(directory, pipeline_settings)
    elif mode == "precomputed":
        if precomputed_directory is None:
            raise ValueError("A precomputed local bundle directory is required.")
        bundle = load_precomputed_bundle(precomputed_directory)
    elif mode == "live":
        if reuse_live_input:
            bundle = load_precomputed_bundle(directory)
            refresh_hansen_reference(bundle, pipeline_settings)
        else:
            bundle = build_gee_bundle(directory, pipeline_settings, past_date, current_date, same_season=same_season)
    else:
        raise ValueError("mode must be synthetic, precomputed, or live.")
    return bundle
