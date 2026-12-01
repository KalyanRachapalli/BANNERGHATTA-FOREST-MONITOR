# Work progress

Last updated: 2026-12-02

- [x] T1 Repair `app.py` — **DONE** (2026-12-02). Evidence: `test_synthetic_completed_review_report_requires_matching_digest`, `test_streamlit_synthetic_tabs_render_without_exceptions`; final full pytest `32 passed, 9930 warnings in 126.50s`; full-project Ruff `All checks passed!`; CI-target Mypy `Success: no issues found in 2 source files`. Reviewer report and digest paths are now defined before the in-app save workflow. The headless synthetic app exercises all four tab bodies, saved-model loading, priority-polygon card, bivariate download and field exports without an app exception. Full initial Ruff findings (45 diagnostics) are recorded in `T1_INITIAL_RUFF_ERRORS.md`; all were fixed.
- [ ] T2 Artifact-only app on cache hits — TODO
- [ ] T3 Official ESZ boundary — TODO
- [ ] T4 TOA-fallback stratification — TODO
- [ ] T5 Cause evidence — TODO
- [ ] T6 Hansen precision-gap diagnostics — TODO
- [ ] T7 Estimator and consistency checks — TODO
- [ ] T8 Documentation — TODO

Git note: the workspace had no Git history. Git was initialized for the explicitly requested per-task commits; the first commit will establish the existing project snapshot with T1 changes.
