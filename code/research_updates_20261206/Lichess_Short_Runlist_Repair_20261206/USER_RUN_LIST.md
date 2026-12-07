# Revised short manuscript run list

This supersedes scripts/run_list_v1.md. One direct analysis per claim; primary
exposure universe throughout Section 6. Removed variants are reserved, not refit.

1. Three-region equation (4): competitive, modestly worse, clearly worse.
   Five-position Panel A; competitive/clearly-worse columns for stage/gap/clocks.
   Modestly-worse terms remain in the model and notes. No no-x/pooled-gap variants.
2. Game-condition-adjusted persistence on the full 665,720-account cohort,
   with unadjusted correlation on identical accounts; whole-account leaveout.
3. Fixed 462,569-account tenure check with full Table 4B controls plus log age.
4. Primary IV without opponent-environment controls, first stage, and eight-trait
   balance without recipient-history controls. Compare to primary with controls.
5. Earlier-only score, pooled score on identical supported rows, paired difference.
6. Final material difference below four points: IV and first stage.
7. First stages by speed/rating/prior90-choice/month subgroup, refitting within each.
8. Prior choice experience EVER in the panel: estimates, bases, paired difference.
   No 90-day split.
9. Optional claim retained by default: recipient position [-100,100) vs >=100,
   same separate-group primary fits as run8, one paired contrast, no stakes.
   --skip-position-split omits it if Section3.6's second implication is removed.
10. Five matched interval associations on primary exposures, first qualifying
    third-player choice within each interval. Exact TableD10 CEM estimator.

Three counts: account-population badge IPW within support; opponent donor-count
median/mean/share after exposure on primary rows; environment-history missing share.

Confirm ordinary-draw placebo source frame; source audit already confirms primary.

Section6.1 uses existing primary matched 0.309(0.030), OLS0.270(0.028), and the
primary outcome. The old first-exposure design, censoring, conditional outcomes,
hour variants, and engagement rows are removed. Primary reach already exists.

No reruns of FE, spacing/first-exposure variants, earlier-vs-later or donor-threshold
grid, competitive-only scores, compliers, bias calibration, UJIVE small samples,
D3 additional badge models, or expanded departure proxies. Tables D1,D2,D4,D7,D8,
F4,F6,F8 leave the paper; Table5 folds into6. Existing results remain reserve.

Implementation notes: interval-specific common support/weights are recomputed
among players reaching a qualifying choice in that interval. This is a descriptive
matched association; neither changing follow-up composition nor board-position
conditioning gains causal identification from the headline IV assumptions.
