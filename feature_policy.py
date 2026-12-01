"""Temporal feature metadata and leakage checks."""
from collections.abc import Iterable, Mapping
from datetime import date


def assert_features_precede_labels(features: Iterable[Mapping[str, str | None]], label_start: str, label_end: str) -> None:
    """Fail if any feature observation window overlaps the labeled interval."""
    first, last = date.fromisoformat(label_start), date.fromisoformat(label_end)
    if first > last:
        raise ValueError("Label start must not follow label end.")
    for feature in features:
        start_text, end_text = feature.get("start"), feature.get("end")
        if start_text is None and end_text is None and feature.get("temporal_scope") == "static":
            continue
        if not start_text or not end_text:
            raise ValueError(f"Feature {feature['name']} must have both dates or be explicitly marked static.")
        start, end = date.fromisoformat(start_text), date.fromisoformat(end_text)
        if end < start:
            raise ValueError(f"Invalid period for feature {feature['name']}.")
        if start <= last and end >= first:
            raise ValueError(f"Feature {feature['name']} period {start}..{end} overlaps labels {first}..{last}.")


def assert_features_precede_t0(features: Iterable[Mapping[str, str | None]], t0: str) -> None:
    """Enforce the forecasting rule that every dated predictor ends before t0.

    Static covariates must be explicitly marked ``temporal_scope='static'``.
    A feature that ends on t0 is considered contemporaneous and is rejected.
    """
    cutoff = date.fromisoformat(t0)
    for feature in features:
        start_text, end_text = feature.get("start"), feature.get("end")
        if start_text is None and end_text is None and feature.get("temporal_scope") == "static":
            continue
        if not start_text or not end_text:
            raise ValueError(f"Feature {feature['name']} must have both dates or be explicitly marked static.")
        start, end = date.fromisoformat(start_text), date.fromisoformat(end_text)
        if end < start:
            raise ValueError(f"Invalid period for feature {feature['name']}.")
        if end >= cutoff:
            raise ValueError(f"Feature {feature['name']} ends {end}, which is not strictly before t0 {cutoff}.")
