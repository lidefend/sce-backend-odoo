# Frontend readiness protocol transition

P4 frontend verification. Product control starts at main, with measurement bytes taken from the candidate.

The measurement uses the existing project intake and payment amount Locators with a 40 ms bounded polling interval and a 45-second deadline. Browser frame time remains diagnostic. The measured product revision stays in `git_sha`; `measurement.harness_sha256` hashes the installed verification files listed in `scripts/verify/frontend_performance_harness.paths`. The control checkout reads each harness file from the exact candidate Git object. Its product files stay at the requested ancestor revision. Restoration removes staged verification overlays before switching back to the candidate.

The branch forks directly from main at `4ed02411ca8d52acb9815d4d527372f8ee625b0b`. The paired diagnostic browser runs remain the evidence for choosing the interval. Focused checks passed for the old-product checkout and restoration, a denied overlay of a product path, protocol mismatch, harness digest mismatch and failure isolation, plus the payment amount guard and release-tool suite. Remote first-transition browser measurement remains pending while full release dispatch is paused.

The owner-dispatched performance diagnostic takes an exact ancestor SHA and is limited to non-main branches. It runs the payment amount guard and the matched browser measurement, and emits a distinct diagnostic artifact. Ordinary release runs retain their existing frontend audit and managed ORM steps.
