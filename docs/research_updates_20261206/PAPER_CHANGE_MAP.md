# Manuscript changes supported by the completed short run list

This is an editing map for *Who Gives up a Free Win? Concessions Among Competitors
in Online Chess*. It does not claim that the manuscript or figures have already
been updated. Table/appendix numbers refer to the revised run list and may change
when the planned cuts are applied. The [release index](README.md) gives provenance,
sample and covariance conventions; the aggregate CSV/JSON files retain precision.
The [December 8 status](../research_updates_20261208/STATUS.md) identifies pending
output verification and additional analyses; this map does not certify their completion.

## Main text and tables

| Location | Replace or remove | Replacement and interpretation |
|---|---|---|
| Abstract/introduction: matched receipt result | Old first-exposure 0.40-point estimate on a 1.57% base | 0.309 (SE 0.030), with CEM weighted control mean 1.810%; relative increase about 17.1%. The IV remains 0.322 (0.056), about 18.8% of the raw untreated 1.709% base. “About a fifth” is reasonable; the exact denominators differ. |
| Introduction: position profile | 0.63–3.67%; gap 3.04 points | 0.57–3.56%; gap 2.99 points. |
| Introduction: stage decline | 2.3 points at plies 41–80 | 2.37 points, or 2.4 rounded to one decimal, in competitive positions. |
| Introduction: supporter prevalence | Selected-sample 0.38% presented as prevalence | Estimated 0.27% among the study's chooser accounts, using original acquisition weights. Retain 0.38% only when explicitly describing the selected sample. This is badge holding, not necessarily payment by the holder or prevalence among all platform users. |
| Section 4 model and Table 2 | Two stage/gap regions, competitive versus all other positions; common clock terms | Three distinct regions: competitive ≥−100, modestly worse −299 to −101, clearly worse ≤−300. Give each its own stage, gap and clock terms. Preserve all five position bins and common premium/RD controls, chooser, speed and month effects. |
| Table 2 Panel A | Old adjusted levels and adjacent steps | Levels 0.567, 1.144, 2.015, 2.294, 3.555%; adjacent steps 0.577, 0.871, 0.279, 1.261 points. Regenerate uncertainty from the returned joint covariance. Counterfactual position changes reset all region interactions, including clocks. |
| Table 2 Panel B | “Not competitive” lower-region column | Show competitive and clearly worse only. Modestly-worse interactions remain fitted; their extra estimates stay in reserve. Do not paste old pooled-lower-region estimates into the clearly-worse column. |
| Section 4 late-stage sentence | Clearly-lost concessions “continue down” at 81+ plies | Late change is +0.019 (0.005) in clearly-worse positions, versus +0.539 (0.031) competitive; difference +0.520 (0.032). The former is small and positive, not zero or negative. |
| Section 4 early-stage proportional profile | 56% versus 60%; three quarters of each decline by ply 20 | About 56% of each region's raw early rate by plies 41–80; the clearly-worse ratio has SE 0.077. About 74% of the competitive decline and 66% of the clearly-worse decline occurs by ply 20. The first three clearly-worse stage contrasts are not significant at 5%. |
| Table 2 Panel C and rating-gap prose | Old lower-region and competitive coefficients | +100 versus −100: 0.984 (0.018) competitive and 0.005 (0.007) clearly worse; difference 0.979 (0.019). Use the returned full table for other contrasts. The clearly-worse near-equality segments form a small U-shape; do not describe exact flatness. |
| Clock prose | Common-clock or pooled-lower-region coefficients; “log seconds” | Per unit of log(1+seconds), opponent +1.407 (0.016) competitive and −0.178 (0.005) clearly worse; chooser −1.233 (0.014) and +0.191 (0.005). Lower-region relationships are smaller and reversed, not absent. |
| Section 5.1 game-conditions paragraph / Appendix F.1 | 0.526 adjusted and raw on established-player subsample | Full 665,720-account cohort: 0.547 adjusted versus 0.546 raw; opportunity-weighted 0.619 versus 0.618. Adjustment leaves the entire focal account out of each reference cell. No new SE/bootstrap was computed. |
| Section 5.2 tenure / Appendix E.3 | +0.605 (0.044), −0.272 (0.045), “smaller control set” | With available controls: +0.519 (HC1 SE 0.039), −0.258 (0.044) on the same 462,569 accounts. Original matching cells and baseline age are retained, but `count_all`, `count_win`, `count_loss`, `count_draw` and `count_rated` are missing for all accounts; the stored model drops the all-games/rated-games count terms and their missingness indicators. Do not describe this as a completed full-Table-4B-controls check. Confirm the required fields and rerun if needed, or state the omission. Report HC1 consistently; keep cell-clustered inference as sensitivity. |
| Section 6.1 / old Table 5 | First competitive non-tournament exposure; 2.112 million rows; old matching/13-control/opponent-clustering description | Begin with the primary frame of 9,736,412 exposures from 1,877,413 recipients. Matching uses 9,495,968 common-support rows in 22,460 cells. Fold the matched row into Table 6 Panel A and describe the CEM cells and weights; it adds no IV regression controls. |
| Section 6.1 outcome definition | An unrestricted later choice | First later competitive choice against an opponent different from the exposure opponent, within 90 days; complete windows without a choice are zero. “Third player” does not require a stranger never met before. |
| Section 6.1 interval profile / Table F.3 | Old 1.61 at six hours, 0.50 at 30–90 days; fixed exposure weights | 1.121 (0.292), 0.576 (0.205), 0.709 (0.080), 0.346 (0.052), 0.182 (0.045) over the five intervals. Recompute matching support and weights separately among exposures reaching a choice within each interval. |
| Interval interpretation | Monotonic decay; causal decay; intervals grouped by overall first-choice time | Largest association within six hours, smallest at 30–90 days, with a nonmonotonic intervening profile. Each row selects the first choice inside its own interval; exposures may enter several rows. Neither interval N column sums to distinct exposures or recipients. |
| CEM weighting notes | Explicit weight cap of two | There is no programmed cap. Two was the realized full-horizon maximum; interval maxima are 3, 2, 2, 4 and 3. |
| Section 6.2 / Table 6C: environment | Old spaced with/without 0.358/0.367 | Primary with/without 0.322 (0.056)/0.330 (0.056). Eight-trait balance tests, omitting history controls, reject both with and without environment controls: χ²(8)=39.434 and 200.812. Similar receipt estimates do not establish balance. |
| Section 6.2 / Table 6C: earlier score | 0.231 against 0.240 on old supported spaced rows | 0.286 (0.067) earlier-only and 0.287 (0.061) all-time on identical 8,292,308 supported primary rows; paired difference 0.001 (0.029), p=0.971. |
| Section 6.2 / Table 6C: material | 0.313 (0.099) on spaced rows | 0.304 (0.058) on 8,888,150 primary exposures with absolute material difference strictly below four. Donor history is unchanged. The restriction is post-assignment. |
| Section 6.2 / Table F.7: first stages | 30 supported groups, range 6.3–8.3 | 31 supported groups: 4 speeds, 4 rating bands, 3 prior-choice groups and 20 months. Adjusted range 6.361–8.191; every adjusted lower 95% bound is positive. These implications do not prove individual monotonicity or exclusion. |
| Section 6.2: experience | Spaced estimates / two experience-window variants | Retain observed-panel-ever experience only: 0.348 (0.065) with prior choice, 0.226 (0.127) without; difference 0.122 (0.146), p=0.402. Group outcome means are overall rates, not untreated bases. No detected difference is not proof of equal proportional effects. |
| Section 6.3 / Table D.9B: position | Four bands with stake interactions | Two separately fitted groups: near equal [−100,+100), 0.278 (0.069); ahead [+100,∞), 0.404 (0.092). Shared-covariance difference 0.126 (0.113), p=0.263. No stake interactions; post-assignment conditioning limits interpretation. |
| Opponent score-history description | Median 41, mean 61, half after | Median 42, mean 61.9 other decisions; about half after. The 602.9 million donor links reuse decisions and are not that many distinct games. |
| Missing environment history | 11.2% on spaced rows | 11.7% on the primary frame: 1,137,037 of 9,736,412. |

## Confirmed comparisons and inference distinctions

The ordinary-draw-versus-loss placebo already uses the corrected primary history
and eligibility rules without receipt spacing. Its 11,398,826 overlap-supported
games are drawn from 11,432,259 eligible draw/loss games; the ordinary-ending
leniency placebo has 21,025,404 games and includes wins. Retain the existing
−0.004586 (0.014339) estimate. No rerun is needed merely because its count resembles
the old spaced ordinary-ending frame. Retain its actual shared-account HC1
covariance, without date clustering; the new IV/CEM shared-player-or-date CR0
description does not apply to it. Generic draw status does not distinguish every
agreed draw from draws reached by play, so the audit does not justify a stronger
claim that all such draws occur without any intentional act.

The primary headline, least-squares result, existing entry/balance/ordinary-ending
diagnostics, retained jackknife panels, receipt-by-kind results and receipt/badge
results keep their own verified authorities. The short run does not refit every
analysis in the paper. Source and sample identities must remain attached to rows.

The badge prevalence count uses a broader acquisition domain than the manuscript's
selected matched cohorts. It does not replace the selected-cohort 4,180/1,101,025
or their corresponding rates and counts. Missing profiles are not coded as
non-Patrons, and the count is not a causal support/adoption result.

## Planned cuts and reserve status

Remove D.1, D.2, D.4, D.7, D.8, F.4, F.6 and F.8, and Panel C of D.3, as specified
in the final handoff. This removes the bridging table, spaced balance table,
spacing/first-exposure/recipient-FE variants, before/after and donor-threshold
grids, alternative-state scores, complier characteristics and implied-bias
calibration. Remove the old hour-fixed-effects variants and the 90-day experience
variant. Do not retain four-band stake-interacted heterogeneity in addition to
the new two-group comparison. Fold old Table 5 into Table 6 rather than preserving
two competing matched designs.

Existing computed variants remain dated reserve material where available. Their
removal from the shorter paper does not invalidate or erase their historical
provenance, and it does not authorize calling them current primary estimates.
No additional raw-data run is needed to complete this retained list.
