# Model card: Bannerghatta change screening and relative susceptibility

## Purpose and limits

This project screens satellite imagery for vegetation-loss and built-up change candidates and estimates relative spatial susceptibility for field-review prioritization. It is not a legal boundary product, a finding of encroachment, calibrated probability, or a validated future forecast. The five-kilometre analysis buffer is a proxy for the ESZ, not the legally notified boundary. A user-supplied official ESZ GeoJSON can replace the proxy for a live run; no official boundary file has been supplied for the current outputs.

## Data, labels, and predictors

The live comparison stack uses Sentinel-2 harmonized surface reflectance, with an SR-first/TOA annual fallback recorded in `annual_coverage.json`. Annual Jan–Apr rasters cover 2016–2026. Other sources include current OpenStreetMap roads, NASADEM terrain/elevation, WDPA geometry, Hansen forest-loss year codes, and CHIRPS rainfall. The stable core remains `aoi_stack.tif` with eight bands; annual composites, image quality, Hansen reference, and provenance are sidecars.

Vegetation-loss screening uses NDVI change and built-up screening uses NDBI plus NDVI change, followed by small-patch cleanup. Optional robust thresholds use median/MAD from the selected stable-pixel reference and emit a sensitivity sweep; fixed thresholds remain the default. Annual persistence retains candidates detected in the endpoint year and in at least two annual votes between baseline and endpoint. This is retrospective persistence, not post-event confirmation. For 2023–2026 live flags, persistence retained 9,293 of 35,330 vegetation-loss candidates (26.3%) and 12,355 of 42,087 built-up candidates (29.4%); therefore 73.7% and 70.6% disappeared under this rule. These are reductions in algorithmic flags, not verified noise rates.

The combined spatial RF uses current comparison-period screening labels. Separate domain models are also fitted: vegetation loss inside baseline-forest pixels and built-up change outside the pre-existing built-up domain. Their prediction rasters are masked to their training domains. Spatial predictors include current road distance (optional), forest-edge and built-up proximity, analytical-buffer-edge distance, slope, baseline spectral indices, and historical-loss proximity. The historical model comparator includes no-road and leave-one-feature-out ablations, road-only and edge-only baselines, logistic regression, a random control, and HistGradientBoosting.

Temporal models use 1-, 2-, or 3-year rolling transition lengths, with candidate predictors ending strictly before each transition's baseline `t0`. They omit present-period spectral change and current OSM roads. The held-out target is 2023→2026; validation uses 2020→2022, while training pairs end by 2020. There is no extra full-year gap, and adjacent training pairs can share annual endpoint imagery. SR-only and SR+TOA variants are reported separately. Fewer than three usable training pairs makes temporal evaluation exploratory.

## Evaluation design

Spatial block size is estimated from spatial structure, train/validation samples are separated by a buffer gap, and repeated GroupKFold plus a held-out set report ROC-AUC, PR-AUC, precision, recall, F1, confusion matrix, gain/lift, and top-k capture/precision. Sample sizes are configurable from 5,000 to 20,000 and spatially thinned. Folds missing either class after purging are skipped and recorded. Small randomized search is performed only inside grouped training folds. Block-size sensitivity includes group-bootstrap intervals. These measures assess agreement with screening-derived labels, not independent ecological truth.

On the current live 20 m run, spatial holdout ROC-AUC was 0.749. Top-5/10/20% captured 8.6/18.0/32.4% of positive screening labels versus 5/10/20% expected under random ranking. Spatial CV mean ROC-AUC was 0.629 (SD 0.040). The temporal holdout ROC-AUCs were 0.497 (SR+TOA) and 0.489 (SR-only), effectively random, based on only two eligible training pairs; these temporal results are exploratory. Balanced sampling and rule-generated labels limit all of these metrics.

The Hansen 2023–2024 sidecar comparison covers 100% of the current valid screen raster. Agreement was 90.5%, precision 1.8%, and recall 57.5% against Hansen loss-year codes 2023–2024. This is a dataset-agreement diagnostic only; the no-loss majority inflates agreement, Hansen does not identify all spectral changes, and the comparison is not independent field validation.

## Output interpretation and review

The main 0–100 layer is an empirical percentile rank from the model scores, not calibrated probability. The uncertainty raster is across-tree vote spread, not a confidence interval. A 3×3 bivariate rank×uncertainty layer combines relative rank and vote spread for prioritization. High-zone polygons have area, rank, uncertainty, per-polygon cause notes, and current road/boundary-distance context. KML, GPX, and PDF outputs aid field checks only.

The app supports stratified reviewer sampling, point review with annual image chips, completed-label upload, and area-adjusted accuracy/area reports with uncertainty intervals. Until labels and the matching design sidecar produce a report, the app states “Change map not independently validated.” No independent reviewer labels are currently included.

Cause fields are intentionally low-confidence. They currently combine spectral screening, persistence, and rainfall context. FIRMS fire detections, B12/dNBR quarry evidence, and independent causal review are not connected; the output cannot distinguish fire, drought, clearing, construction, and quarrying reliably.

## Saved model and reproducibility

Spatial estimators are stored as `random_forest.joblib`, `vegetation_loss_model.joblib`, and `built_up_model.joblib`; `model_artifact_metadata.json` records feature order, package version, sample count, parameters, and the sampled-array hash. Raster/vector outputs use atomic replacement where applicable. Each run writes `run_config.json` and `run_manifest.json` with settings, source identifiers, dates, quality summaries, disclaimers, validation status, and artifact hashes. The GitHub Actions workflow runs offline tests and the synthetic pipeline.

## Data and validation requirements still outstanding

- A legally notified ESZ GeoJSON is required to replace the proxy boundary in the current live results.
- Reviewers need date-matched reference imagery or field observations and must complete the generated sample/design files for independent accuracy estimates.
- Historical road-network snapshots are needed before road proximity can be used as a dated temporal predictor.
- FIRMS access and added spectral bands/reference rules are needed for cause attribution beyond low-confidence candidate notes.
- Temporal skill needs more eligible transitions and independent temporal reference labels; the current held-out result is near random.
- Synthetic runs are strictly offline software checks and must never be reported as Bannerghatta findings.
