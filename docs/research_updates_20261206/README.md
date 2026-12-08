# Completed short run list — 6 December 2026

This update supplies analysis source snapshots and reviewed aggregate results for
**Who Gives up a Free Win? Concessions Among Competitors in Online Chess**,
previously circulated as *The Structure of Intrinsic Prosociality: Field Evidence
from Online Chess*. It follows repository commit
`d54991eeac7e36a471be0e410d5e07135e292056`.

All ten analyses retained in the revised short run list, three descriptive
counts, and the ordinary-draw frame confirmation are complete. The remaining
work on that list is manuscript editing. This publication adds no manuscript or
rendered figure and runs no private-data regression. A completed source snapshot
and aggregate return are not a fresh end-to-end reproduction from raw games.

## Results and retained scope

The [manuscript change map](PAPER_CHANGE_MAP.md) records the replacements,
interpretation limits, and planned cuts. Full precision, standard errors, sample
counts and diagnostic results are in the [aggregate report](../../results/research_updates_20261206/report).
Units in the following table are percentage points unless stated otherwise.

| Retained work | Reviewed result | Aggregate authority |
|---|---|---|
| 1. Three-region descriptive regression | Adjusted position rates run from 0.567% to 3.555%; clearly-better minus clearly-worse is 2.989 (SE 0.015). | [Position](../../results/research_updates_20261206/report/b/B1_PANEL_A.csv), [stage](../../results/research_updates_20261206/report/b/B1_PANEL_B.csv), [gap](../../results/research_updates_20261206/report/b/B1_PANEL_C.csv), [clocks](../../results/research_updates_20261206/report/b/B1_CLOCKS.csv) |
| 2. Condition-adjusted persistence | Among the full 665,720-account cohort, equal-account correlation is 0.546758 adjusted versus 0.545773 raw. | [Persistence](../../results/research_updates_20261206/report/e/E1_PERSISTENCE.csv) |
| 3. Tenure check with available controls | On 462,569 accounts, merited concessions: +0.519255 (HC1 SE 0.039249); unmerited: −0.258168 (0.044288). Five profile count fields are missing throughout; full Table 4B control equivalence is not established (see below). | [Stored tenure results](../../results/research_updates_20261206/report/d/D2_FULL_CONTROLS.json) |
| 4. Opponent-environment controls | IV is 0.321762 (0.056368) with these controls and 0.329847 (0.056353) without them. Both independent eight-trait balance tests reject. | [Environment comparison](../../results/research_updates_20261206/report/iv/RUN4_ENVIRONMENT_COMPARISON.csv), [joint balance tests](../../results/research_updates_20261206/report/iv/IV_BALANCE_JOINT.csv) |
| 5. Earlier-only score | On the same 8,292,308 supported rows: 0.285680 (0.066865) for earlier-only and 0.286752 (0.060977) for all-time; paired difference 0.001071 (0.029055). | [Estimates](../../results/research_updates_20261206/report/iv/RUN5_EARLIER_SCORE.csv), [paired contrast](../../results/research_updates_20261206/report/iv/RUN5_EARLIER_SCORE_CONTRASTS.csv) |
| 6. Absolute material difference below four | 8,888,150 exposures; IV 0.303809 (0.057926). This restriction conditions on a post-assignment state. | [Material restriction](../../results/research_updates_20261206/report/iv/RUN6_MATERIAL_LT4.csv) |
| 7. Subgroup first stages | 31 supported groups; all raw and adjusted first stages are positive, as are all adjusted 95% lower bounds. Adjusted range: 6.361113–8.191445 per common score unit. | [First stages](../../results/research_updates_20261206/report/iv/RUN7_SUBGROUP_FIRST_STAGES.csv) |
| 8. Prior experience in the observed panel | Prior-choice IV 0.348261 (0.064695), no-prior-choice 0.225965 (0.127273); difference 0.122295 (0.145974), p=0.4021. | [Groups](../../results/research_updates_20261206/report/iv/RUN8_EVER_PRIOR_EXPERIENCE.csv), [contrast](../../results/research_updates_20261206/report/iv/RUN8_EVER_PRIOR_CONTRASTS.csv) |
| 9. Two recipient-position groups | Near equal [−100,+100): 0.277585 (0.069236); ahead [+100,∞): 0.403882 (0.091712); difference 0.126297 (0.112896), p=0.2633. No stake interactions. | [Groups](../../results/research_updates_20261206/report/iv/RUN9_POSITION_GROUPS.csv), [contrast](../../results/research_updates_20261206/report/iv/RUN9_POSITION_CONTRASTS.csv) |
| 10. Interval profile on the primary frame | Matched associations: 1.121, 0.576, 0.709, 0.346 and 0.182 across 0–6 hours, 6–24 hours, 1–7 days, 7–30 days and 30–90 days. The sequence is not monotonic. | [Intervals](../../results/research_updates_20261206/report/interval/RUN10_INTERVAL_PROFILE.csv), [joint covariance](../../results/research_updates_20261206/report/interval/RUN10_INTERVAL_COVARIANCE.json) |

The three-region regression uses 41,513,719 opportunities from 3,223,436 choosers,
including 570,422 concessions. Competitive, modestly worse and clearly worse
positions have separate stage, gap and clock terms. All five position bins stay
in Panel A; stage/gap/clock paper tables show competitive and clearly worse
columns. The modestly-worse terms remain fitted and their additional results are
in reserve. Only the old model for verification and the new main model are fit;
there are no new no-controls or pooled-gap companion specifications.

The clearly-worse late-stage change is **+0.018887 (0.005457)**, not a continued
decline. The competitive late change is much larger, +0.539180 (0.031254).
Changes relative to the old table combine the three-region definition and
region-specific clock terms; they cannot be attributed to the region boundary
alone. These regressions remain descriptive.

Persistence adjustment leaves out all observations of the focal account from
each period × position × stage × speed reference cell. It uses the full
665,720-account cohort, with no age restriction and no new bootstrap. The tenure
check uses the original 462,569-account cohort and matching cells, applies the
Table 4B control-building procedure, and adds baseline account age. However,
`count_all`, `count_win`, `count_loss`, `count_draw` and `count_rated` are missing
for every account in every matching cell. The stored model drops
`log1p_count_all`, `log1p_count_rated` and their missingness indicators after
fixed-effect absorption. It therefore does not establish a tenure check with
all Table 4B controls available. The required specification comparison and any
rerun remain pending; see the [December 8 status](../research_updates_20261208/STATUS.md).
The result values above are unchanged. Concession histories and three
opportunity counts use post-365-day opportunities; other behavioral controls
use the full panel and available profile controls use the August snapshot.

## Receipt: common frame, distinct effective rows and baselines

The primary frame has **9,736,412 eligible exposures from 1,877,413 recipients**.
It retains every eligible exposure, with histories over the 90 days immediately
before the game's start. The primary IV controls and fixed effects apply to the
retained IV analyses. The later competitive choice must be against an opponent
different from the exposure opponent; this need not be a never-before-met player.
A complete 90-day window without such a choice is coded zero for the main outcome.

| Main estimate | Estimate (SE), pp | Effective exposures | Relevant baseline |
|---|---:|---:|---|
| Coarsened exact matching (CEM) | 0.309007 (0.029839) | 9,495,968 common-support rows in 22,460 cells | Weighted untreated mean 1.810048%: about a 17.1% increase |
| Least squares, existing primary result | 0.269554 (0.027980) | 9,736,412 | Overall primary outcome mean 1.719668% |
| Instrumental variables | 0.321762 (0.056368) | 9,736,412 | Raw untreated mean about 1.709%: about an 18.8% increase |

The IV first stage is 7.253784 (0.024029) and the reduced form is 0.023340
(0.004092) per score unit. The exact common unit is `0.04979005187533171`, printed
as 0.0498. The matched and IV estimates use the same primary exposure frame;
matching retains 257,898 of 258,601 treated exposures on common support. They do
not have identical effective rows or identical comparison baselines.

CEM uses treated/control ratios within month, exact time control, 200-point mean
rating, 100-point signed gap, evaluation-bin and draw-payoff-sign cells. It adds
no IV regression controls and has no programmed weight cap. For each interval,
the first qualifying choice **inside that interval** is selected, only exposures
reaching a choice are included, and support and weights are recomputed. An
exposure may contribute to several intervals. This is an association profile,
not an identified causal decay rate.

The new IV and CEM estimates use shared-player-in-either-role **or** exposure-date
CR0 covariance. This convention does not replace the other analyses' inference:
the structural model clusters by chooser, the badge models report their specified
HC1 and cell-clustered results, and the retained ordinary-draw comparison uses
its original shared-account HC1 covariance without date clustering.

Both the prior-experience and two-position contrasts are imprecise. Neither
establishes equal effects or identifies a mechanism. Prior experience means
earlier in the observed panel, not lifetime experience. Position is determined
after assignment, so the position comparison requires assumptions beyond the
headline IV design.

## Three counts and one frame confirmation

| Item | Result and scope | Authority |
|---|---|---|
| August badge prevalence | Account-level inverse-original-sampling-probability Hájek estimate: **0.267104%**, rounded to 0.27%, among study choosers within acquisition support and observed-profile response. | [Badge prevalence and coverage](../../results/research_updates_20261206/report/d/D1_BADGE_POPULATION.json) |
| Opponent score histories | Exposure-weighted median **42** other decisions; mean **61.9263**. About half of decision-to-exposure links are after exposure. Links reuse decisions and are not unique games. | [Donor histories](../../results/research_updates_20261206/report/iv/COUNTS_OPPONENT_SCORE_HISTORY.json) |
| Environment-history availability | **1,137,037 / 9,736,412 = 11.6782%** lack supported environment history; round to 11.7%. | [Availability](../../results/research_updates_20261206/report/iv/A3_ENVIRONMENT_SUPPORT.json) |
| Ordinary draw versus loss | Already uses primary eligibility/history rules without spacing. The retained estimate is **−0.004586 (0.014339)** on 11,398,826 overlap-supported games. No rerun was needed. | [Frame confirmation](../../results/research_updates_20261206/report/RESOLVED_FRAME_AUDITS.json) |

The badge domain has 3,223,436 chooser accounts, 3,223,435 with original sampling
support; 1,231,645 selected profiles were observed, including 4,680 badges, and
183 selected profiles are missing. The 0.27% estimate is not a rate for all
Lichess users, and a gifted badge need not identify its payer. The raw observed
rate is 0.379980%; older selected-cohort counts remain valid for their own samples.

The ordinary-draw comparison has 11,432,259 games before overlap and excludes
ordinary wins. The separate ordinary-ending leniency placebo includes wins and
has 21,025,404 games. Similarity to the old spaced frame's 11.41 million games
does not imply a common sample. Generic draw status still does not identify
exact exclusion of agreed draws; the frame confirmation does not resolve that
separate limitation.

## Provenance and verification

The completed return reports `REQUESTED_CHECKS_COMPLETE`. All five families are
complete; B and E were reused only after verification, and their 26 report files
match the preceding partial return byte for byte. Primary IV, old structural
model, reduced tenure, raw persistence and matched-outcome replay gates passed,
including row-by-row first-choice chronology. The 75 retained IV estimate rows
and nine paired contrasts match the prior primary-companions return. The
two-position split was newly computed.

These SHA-256 values identify the original archives and handoff, not a rewritten
public ZIP or an internal package configuration digest:

| Original artifact | SHA-256 |
|---|---|
| `LICHESS_SHORT_RUNLIST_cb48ee47fd1da35d_REPAIR1_COMPLETE.zip` | `1f2bf0d06b4674767632fde6b831a6962a5fdbaf542666d34486b4c0aacf90e3` |
| `Lichess_Short_Runlist_Repair_20261206.zip` | `d829d1b2f2bf4311f366e31557ff6bb3cd429ec950558a1f85d14199c52881e3` |
| `Lichess_Primary_Companions_20261205.zip` (nested original source) | `66565cb473a17c38a7cc92ed6f3be33588d5ed15400db9d4feab7cc6224be752` |
| `Lichess_Completed_Run_Review_20261206.zip` | `af024321a2377ab61b74878b6932798fba2df355e825161fc7a1ebcdc8f98917` |
| `Lichess_Short_Runlist_Final_Handoff_20261206.txt` | `928bd4ae3f4c796f436c23d40e23400044e29d74cc27d0e0f0a459a947a19bab` |

The [release manifests](../../manifests/research_updates_20261206) separately
record original and public file hashes, any literal privacy substitutions, and
omitted assets. Unchanged analysis sources retain their original bytes. Sources
requiring private literals are published as templates; these
reviewable snapshots are not complete runnable bundles. Private games, accounts,
profile snapshots, caches, logs, and environment dumps are not published.

The release's Git attributes preserve original line endings so byte-level hashes
survive checkout settings. Original snapshots retain their own heading dividers
and trailing blank lines; publication does not reformat authenticated source or
CSV bytes merely to satisfy a whitespace linter.

Verify the public inventory from the repository root, without private data:

```bash
python3 operations/research_updates_20261206/verify_release.py
```

Holders of an original source archive can use
[`prepare_package.py`](../../operations/research_updates_20261206/prepare_package.py)
to restore a verified original package outside this checkout. It checks the
original archive, member inventory and public-source bindings; it does not run
an analysis or supply missing research inputs. Preserve the original numerical
replay gates and dependency pins. Follow the restored package's instructions with
the authenticated local inputs; do not run incomplete privacy templates directly.

The source package's original 77-test validation record is preserved as a dated
receipt, not described as 77 newly executed publication tests. Public inventory,
source identity, privacy-template, syntax and helper checks are separate from
private-data replay. The November verifier binds its historical root README;
run it at commit `d54991eeac7e36a471be0e410d5e07135e292056`, rather than against
this updated checkout. October and September verifiers likewise retain their
original commit boundaries.

## Runtime and historical scope

The observed repair took **49 minutes 33 seconds** (2,973.17 seconds):
authentication 28.82 seconds, IV 9 minutes 24 seconds, badge work 49 seconds, and
intervals 38 minutes 27 seconds, with B/E reused. This is a measured continuation
on one computer, not a benchmark for a fresh run. The source package's **4–12
hours** for a first run without completed caches is a provisional planning range;
storage, memory and cache availability can move runtime outside it. Environment
setup is separate. The verification command above does not run that workload.

Earlier September, October and November releases remain dated historical
evidence. They are not rewritten into the new sample or silently substituted
for retained December analyses. The shorter paper drops the old first-exposure,
hour, spacing, recipient-fixed-effects, alternative-state-score, complier,
bias-calibration and donor-threshold variants, plus the four-band stake-interacted
heterogeneity model. Existing results remain reserve material where available.
The reserve index records its actual coverage; it does not certify recovery of
every historical analysis. No new figure or manuscript is included in this update.
