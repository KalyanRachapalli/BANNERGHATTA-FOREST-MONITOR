# Evaluation summary

## Hansen comparison diagnostics (real saved live data)

The controlled comparisons use the saved 20 m live bundle at `.cache/live-final-20m`; the original bundle was read only. The baseline rasterization reproduces the saved Hansen result: precision **1.77%** and recall **57.47%** for vegetation-loss candidates against Hansen 2023–2024 loss-year codes.

| Comparison | Precision | Change vs baseline | Recall | Change vs baseline |
|---|---:|---:|---:|---:|
| Baseline, all valid optical pixels | 1.77% | — | 57.47% | — |
| Baseline-forest domain (past NDVI ≥ 0.4) | 1.77% | 0.00 pp | 74.11% | +16.64 pp |
| Retrospective persistence filter | 3.85% | +2.08 pp | 32.81% | −24.66 pp |
| One-pixel spatial tolerance | 3.26% | +1.49 pp | 65.35% | +7.88 pp |

The baseline-forest subset removes Hansen loss pixels outside the spectral baseline-forest proxy, while leaving the screening candidates unchanged because the candidate rule already requires baseline NDVI ≥ 0.4. The persistence filter reduces the candidate count and raises precision while lowering recall. The one-pixel comparison counts a prediction as matched when it is within one 8-neighbour pixel of a Hansen pixel and vice versa; the many-to-one spatial match is descriptive.

These results compare different datasets and definitions, not field truth. Date-window and definition mismatches cannot be separated with the available labels. Baseline forest is a past-composite NDVI proxy rather than an independent forest map, and persistence is retrospective and reuses annual imagery. See `model/hansen_diagnostics.json` and `.csv` for counts and definitions.
