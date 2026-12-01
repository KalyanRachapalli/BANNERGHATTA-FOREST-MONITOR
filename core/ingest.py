"""Input bundle loading for synthetic, precomputed, and live runs."""
from __future__ import annotations

from pathlib import Path

from config import PipelineSettings
from gee_pipeline import build_gee_bundle, refresh_hansen_reference
from synthetic_data import (
    ArtifactBundle,
    generate_synthetic_bundle,
    load_precomputed_bundle,
)


def load_inputs(mode: str, output_directory: Path, pipeline_settings: PipelineSettings,
                past_date, current_date, same_season: bool = False,
                precomputed_directory: Path | None = None, reuse_live_input: bool = False) -> ArtifactBundle:
    """Load or build the common artifact contract for one run."""
    directory = Path(output_directory) / "input"
    if mode == "synthetic":
        return generate_synthetic_bundle(directory, pipeline_settings)
    if mode == "precomputed":
        if precomputed_directory is None:
            raise ValueError("A precomputed local bundle directory is required.")
        return load_precomputed_bundle(precomputed_directory)
    if mode == "live":
        if reuse_live_input:
            bundle = load_precomputed_bundle(directory)
            refresh_hansen_reference(bundle, pipeline_settings)
            return bundle
        return build_gee_bundle(directory, pipeline_settings, past_date, current_date, same_season=same_season)
    raise ValueError("mode must be synthetic, precomputed, or live.")
