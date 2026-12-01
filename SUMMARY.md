# Project implementation ledger

This file consolidates the former `PLAN.md`, `CHANGELOG.md`, and prior implementation summaries. For full usage and interpretation, see `README.md`; model scope and evaluation limits are in `MODEL_CARD.md`.

## Preserved contract and live-ingestion finding

- Core artifact contract is unchanged: `aoi_stack.tif` (8 bands), `aoi_boundaries.geojson`, `osm_roads.geojson`, and `rainfall_context.json`.
- The stale live tiles in `work/gee_full_probe`, `work/live_fixed_probe`, and `work/live_retry` contained constant-zero reflectance, while fresh Earth Engine data had nonconstant values. Cache reuse checked only that files opened and had non-nodata pixels. Cached tiles are now checked for valid, nonconstant reflectance; stack health checks report per-band count/range and require at least 50% valid pixels in the analysis polygon.
- Synthetic mode remains offline and is labeled as illustrative throughout the app and outputs.
- The five-kilometre buffer is explicitly an analytical ESZ proxy. Screening candidates and model rankings are not legal findings or validated forecasts.

## Completion status (all 35 original items)

| Item | Status | Evidence / remaining limit |
|---:|---|---|
| 1 | Done | Live cached constant-zero tile root cause identified; stale cache validation fixed. |
| 2 | Done | Empty pixels use `-9999` nodata rather than zero. |
| 3 | Done | `assert_stack_healthy()` checks six reflectance bands and records counts/ranges/coverage. |
| 4 | Done | Tiny real-live bundle fixture exists under `tests/fixtures/real_live_bundle/`; offline tests use it without network calls. |
| 5 | Done | Precomputed local artifact bundle mode does not require Earth Engine credentials. |
| 6 | Done | Synthetic banner/watermarks and provenance metadata are shown in the app and outputs. |
| 7 | Done | Separate vegetation-loss and built-up models; each prediction raster is masked to its training domain. |
| 8 | Done | `feature_policy.py` rejects dated predictors overlapping labels or ending at/after `t0`; tests enumerate pair-feature periods. |
| 9 | Done | OSM road use is configurable; road/no-road results are compared and temporal models exclude undated current roads. |
| 10 | Done | Persistence from `annual_YYYY.tif`; live 2023–2026 flags reduced 73.7% (loss) and 70.6% (built-up). This is disappearance under a rule, not an estimate of true noise. |
| 11 | Partial | Per-year SR/TOA pixel and scene coverage plus SR-only vs fallback temporal metrics are reported. A separate performance table binned by numeric fallback-share strata is not implemented. |
| 12 | Done | Optional stable-pixel median/MAD thresholds and 2.0/2.5/3.0 sensitivity sweep; fixed thresholds remain unchanged by default. |
| 13 | Done | Synthetic generator now gives distinct vegetation-loss and built-up areas; tests assert they differ. |
| 14 | Done | Spatial block size is data-derived; buffer gap and repeated GroupKFold are recorded. |
| 15 | Done | 5k–20k sample choices and spatial thinning; folds missing a class after purge are skipped and recorded. |
| 16 | Done | Main and domain RF estimators persist as joblib with schema/feature/version/training-data metadata; app loads and checks the model artifact. |
| 17 | Done | Randomized search occurs inside grouped folds; HistGradientBoosting is a same-fold comparator. |
| 18 | Done | 0–100 values are labeled empirical relative percentile ranks, not calibrated probabilities. |
| 19 | Done | Schema/dataset cache versions included; key output writes use same-directory temporary files and atomic replacement. |
| 20 | Done | 2023–2024 Hansen dataset comparison runs with full live raster coverage; it is explicitly not field truth. Current precision 1.8%, recall 57.5%. |
| 21 | Done | Gain/lift and precision/capture at top 5%, 10%, and 20% exported and shown. |
| 22 | Done | 1/2/5 km block sensitivity with spatial-group bootstrap 95% intervals. |
| 23 | Done | Applicable no-road, no-buffer-edge, no-spectral, no-terrain, no-historical-clearing and leave-one-feature-out comparisons are included. |
| 24 | Done | Road-only and forest-edge-only baselines are in the comparison table. |
| 25 | Done | Real 2023→2026 temporal holdout with relaxed pair spacing and `t0` leakage guard. Two eligible training pairs mean exploratory metrics; live AUC 0.497/0.489, near random. |
| 26 | Partial | GeoJSON cause fields are low confidence and explain their available evidence. FIRMS fire detections and B12/dNBR quarry evidence are not integrated, so causes are not reliably distinguished. |
| 27 | Done | In-app point review, annual image chips, saved reviewer labels, matching-design digest, and area-adjusted report; “not independently validated” stays until a current report exists. No labels were supplied. |
| 28 | Done | Folium side-by-side before/after comparison map. |
| 29 | Done | Polygon evidence cards include area/rank/uncertainty, annual NDVI, cause note, and review status. |
| 30 | Done | 3×3 relative-rank × tree-vote-spread GeoTIFF is generated and downloadable. |
| 31 | Done | KML, GPX, and one-page PDF field exports include nearest-current-road and analysis-boundary distance. |
| 32 | Partial | Live sidebar accepts a supplied official ESZ GeoJSON and records official-mask metadata. No legal ESZ file was supplied or validated; proxy remains default. |
| 33 | Partial | Shared `core.run_pipeline(settings)` is used by app and CLI for new runs. On cache hits, the app still runs screening and may re-vectorize; it is not yet a strictly read-only artifact viewer. |
| 34 | Done | `.gitignore` covers generated/local artifacts; GitHub Actions runs pytest, synthetic verify, Ruff and Mypy checks. |
| 35 | Done | `PLAN.md` and `CHANGELOG.md` were consolidated into this ledger; README and MODEL_CARD reflect current behavior and limits. |

## Latest verification

- Offline tests after the final atomic-write and domain-model assertions: **29 passed in 76.35 s**.
- Ruff passed for `config.py`, `feature_policy.py`, and `screening.py`; Mypy passed for `config.py` and `feature_policy.py`; 15 application/pipeline/core modules compiled successfully.
- Synthetic verifier at 20 m completed successfully to `.cache/final-synthetic-atomic/`. Results (including high areas and model scores) are software checks only, not real-world findings.
- Live 20 m verifier rerun against authenticated project `argon-depot-515614-t3`, reusing the validated annual/input bundle and refreshing Hansen, wrote `.cache/live-final-20m/`.
- Live screening candidates: 1,413.20 ha vegetation loss and 1,683.48 ha built-up. Under the 2023→2026 retrospective persistence rule, 371.72 ha and 494.20 ha remained; 1,041.48 ha and 1,189.28 ha disappeared.
- Live main spatial holdout: ROC-AUC 0.749; top-5/10/20% capture 8.6/18.0/32.4%, versus random 5/10/20%. Spatial CV mean ROC-AUC 0.629 (SD 0.040). These are tests against screening-generated labels, not independent ground truth.
- Live temporal holdout: ROC-AUC 0.497 (SR+TOA) and 0.489 (SR-only), effectively random. Both use only two eligible training pairs and are exploratory.
- Hansen 2023–2024 full-coverage dataset comparison: agreement 90.5%, precision 1.8%, recall 57.5%. The no-loss majority drives agreement; Hansen is not an independent validation set.

## Inputs still needed / unresolved limitations

- Reviewer-completed labels plus the matching `validation_sample_design.json` and date-matched independent imagery/field reference.
- Legally notified ESZ GeoJSON if the user wants an official mask rather than the 5 km proxy.
- FIRMS access and B12/dNBR implementation/reference rules for stronger cause screening.
- More independent temporal events and training periods to assess a true future forecast; current temporal holdout is near random.
- A dated historical road dataset before using road distance in temporal models.
- A Git checkout if commit-level provenance is required; this workspace is not currently inside a Git repository.
