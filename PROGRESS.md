# Work progress

Last updated: 2026-12-02

- [x] T1 Repair `app.py` — **DONE** (2026-12-02). Evidence: `test_synthetic_completed_review_report_requires_matching_digest`, `test_streamlit_synthetic_tabs_render_without_exceptions`; final full pytest `32 passed, 9930 warnings in 126.50s`; full-project Ruff `All checks passed!`; CI-target Mypy `Success: no issues found in 2 source files`. Reviewer report and digest paths are now defined before the in-app save workflow. The headless synthetic app exercises all four tab bodies, saved-model loading, priority-polygon card, bivariate download and field exports without an app exception. Full initial Ruff findings (45 diagnostics) are recorded in `T1_INITIAL_RUFF_ERRORS.md`; all were fixed.
- [x] T2 Artifact-only app on cache hits — **DONE** (2026-12-02). Evidence: `test_app_cache_hit_reads_saved_screening_artifacts_only` verifies cached `ScreeningResult` is reconstructed from `screening_arrays.npz` and saved GeoJSON with both pipeline and screening calls mocked to fail; `test_streamlit_synthetic_tabs_render_without_exceptions` covers a cache miss through the shared core runner. Full pytest `33 passed in 82.67s`; full-project Ruff `All checks passed!`; CI-target Mypy `Success: no issues found in 2 source files`. Core now persists screening arrays; app cache-hit code only loads required core artifacts. Missing artifacts trigger `core.run_pipeline`. High-zone GeoJSON is created by the core model stage at the selected high cutoff.
- [ ] T3 Official ESZ boundary — **IN PROGRESS** (2026-12-02). Existing uncommitted implementation is under review; baseline before T3 completion: `.venv` `pytest -q` → `37 passed, 6808 warnings in 117.86s`.
- [ ] T4 TOA-fallback stratification — TODO
- [ ] T5 Cause evidence — TODO
- [ ] T6 Hansen precision-gap diagnostics — TODO
- [ ] T7 Estimator and consistency checks — TODO
- [ ] T8 Documentation — TODO

Git history recovered: T1 (`7972ecd`) and T2 (`bc8dc06`) are committed; T3 boundary changes were present as uncommitted work.
