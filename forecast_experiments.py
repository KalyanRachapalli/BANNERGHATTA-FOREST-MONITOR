"""TRAIN-only diagnostics. These helpers never accept TEST rows or outputs."""
from time import perf_counter

import numpy as np

from forecast_model import CANDIDATES, buffered_folds, crossfit, forest, objective_summary


def forward_folds(data, *, gap=1, last_year=2021):
    if data.anchor is None:
        raise ValueError("Forward CV needs a start year per training row.")
    endpoint = data.anchor + data.horizon
    if np.any(endpoint > last_year):
        raise ValueError("Forward CV cannot read outcomes beyond the TRAIN cutoff.")
    folds = []
    for cutoff in range(int(data.anchor.min()), last_year) if len(data.y) else ():
        train = np.flatnonzero(endpoint <= cutoff)
        valid = np.flatnonzero(data.anchor >= cutoff + gap + 1)
        if np.unique(data.y[train]).size == 2 and np.unique(data.y[valid]).size == 2:
            folds.append((cutoff, train, valid))
    return folds


def temporal_cv(data, block_size, workers, fast=False):
    # Use a prespecified candidate, because a candidate tuned on all TRAIN periods
    # has already seen the later cohorts that this diagnostic must reserve.
    start = perf_counter()
    params = {**CANDIDATES[0]}
    if fast:
        params["n_estimators"] = 100
    folds = forward_folds(data)
    spatial_started = perf_counter()
    spatial_folds = buffered_folds(data, block_size)
    _, _, spatial_rows = crossfit(forest(params, n_jobs=1), data, spatial_folds, fold_jobs=workers)
    spatial = {"status": "ok", **objective_summary(spatial_rows), "seconds": perf_counter() - spatial_started}
    if not folds:
        return {"status": "insufficient_forward_folds", "gap_years": 1, "matched_spatial": spatial,
                "params": params, "seconds": perf_counter() - start}
    splits = [(train, valid) for _, train, valid in folds]
    _, _, rows = crossfit(forest(params, n_jobs=workers), data, splits)
    for row, (cutoff, train, valid) in zip(rows, folds, strict=True):
        row.update(cutoff=cutoff, last_training_outcome=int((data.anchor[train] + data.horizon[train]).max()),
                   first_validation_anchor=int(data.anchor[valid].min()))
    return {"status": "ok", "gap_years": 1, "params": params, **objective_summary(rows),
            "matched_spatial": spatial,
            "seconds": perf_counter() - start}
