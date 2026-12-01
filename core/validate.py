"""Run metadata and output provenance stage."""
from run_metadata import write_run_metadata


def record_run(output_directory, parameters, bundle, screening, pipeline_settings):
    return write_run_metadata(output_directory, parameters, bundle, screening, pipeline_settings)
