"""Historical screening and persistence stages."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from screening import (
    compare_hansen_reference,
    export_persistence_diagnostics,
    export_screening_vectors,
    run_screening,
    save_screening_artifacts,
)


def run_screen_stage(bundle, output_directory: Path, dndvi: float, dndbi: float,
                     robust_mad: bool, baseline_date: date, comparison_date: date):
    """Screen, export vectors, persistence diagnostics, and Hansen comparison."""
    screening = run_screening(bundle.stack_path, dndvi, dndbi, robust_mad=robust_mad)
    save_screening_artifacts(screening, output_directory)
    vectors = export_screening_vectors(screening, output_directory)
    if bundle.annual_directory.is_dir() and baseline_date.year < comparison_date.year:
        export_persistence_diagnostics(
            screening, bundle.annual_directory, output_directory, baseline_date.year, comparison_date.year,
            minimum_observations=min(2, comparison_date.year - baseline_date.year),
            dndvi_threshold=screening.effective_dndvi_threshold,
            dndbi_threshold=screening.effective_dndbi_threshold,
            rainfall_path=bundle.rainfall_path,
        )
    hansen = compare_hansen_reference(screening, bundle.hansen_2023_24_path,
                                      Path(output_directory) / "hansen_comparison.json")
    return screening, vectors, hansen
