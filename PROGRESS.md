# Work progress

Last updated: 2026-12-02

- [x] T1 Repair `app.py` — **DONE** (2026-12-02). Evidence: `test_synthetic_completed_review_report_requires_matching_digest`, `test_streamlit_synthetic_tabs_render_without_exceptions`; final full pytest `32 passed, 9930 warnings in 126.50s`; full-project Ruff `All checks passed!`; CI-target Mypy `Success: no issues found in 2 source files`. Reviewer report and digest paths are now defined before the in-app save workflow. The headless synthetic app exercises all four tab bodies, saved-model loading, priority-polygon card, bivariate download and field exports without an app exception. Full initial Ruff findings (45 diagnostics) are recorded in `T1_INITIAL_RUFF_ERRORS.md`; all were fixed.
- [x] T2 Artifact-only app on cache hits — **DONE** (2026-12-02). Evidence: `test_app_cache_hit_reads_saved_screening_artifacts_only` verifies cached `ScreeningResult` is reconstructed from `screening_arrays.npz` and saved GeoJSON with both pipeline and screening calls mocked to fail; `test_streamlit_synthetic_tabs_render_without_exceptions` covers a cache miss through the shared core runner. Full pytest `33 passed in 82.67s`; full-project Ruff `All checks passed!`; CI-target Mypy `Success: no issues found in 2 source files`. Core now persists screening arrays; app cache-hit code only loads required core artifacts. Missing artifacts trigger `core.run_pipeline`. High-zone GeoJSON is created by the core model stage at the selected high cutoff.
- [x] T3 Official ESZ boundary — **DONE** (2026-12-02). Evidence: `test_validate_official_esz_fixture_checks_crs_area_and_overlap`, `test_validate_official_esz_rejects_invalid_or_nonoverlapping_geometry`, `test_validate_official_esz_rejects_missing_crs`, and `test_run_metadata_records_applied_official_esz_hash`; final `pytest -q` → `37 passed in 112.16s`, Ruff `All checks passed!`, CI-target Mypy `Success: no issues found in 2 source files`. Upload and configured files share CRS/geometry/area/overlap validation; metadata reflects the saved mask and hashes it only when applied; proxy wording is explicit in sidebar and run output.
- [ ] T4 TOA-fallback stratification — TODO
- [ ] T5 Cause evidence — TODO
- [ ] T6 Hansen precision-gap diagnostics — TODO
- [ ] T7 Estimator and consistency checks — TODO
- [ ] T8 Documentation — TODO

Git history recovered: T1 (`7972ecd`) and T2 (`bc8dc06`) are committed; T3 boundary changes were present as uncommitted work.
