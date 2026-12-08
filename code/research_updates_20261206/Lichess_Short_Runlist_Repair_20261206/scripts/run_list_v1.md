# Run list

Based on a full re-read of the working copy (main text and Appendices A–F, including table notes).
Each item gives what to run, where the result appears, and the number it replaces.

Common rule for every instrument item (A1–A12): the primary sample (9,736,412 exposures, 1,877,413 recipients; every eligible exposure, no spacing), recipient history over the 90 days ending at the game's start, the primary controls and fixed effects of Table 6 Panel A, the all-time score in units of 0.0498, and the shared-player-or-date covariance. Where two subsamples or two scores are compared, estimate them jointly so the difference has a standard error.

---

## A. Instrument: move everything to the primary sample

### Needed by the main text

**A1. Exposures with a final material difference below four points.**
Two-stage estimate and first stage on the primary exposures that meet the restriction.
Appears in: Section 6.2; Table 6 Panel C; Table D.8 Panel B.
Replaces: 0.313 (0.099) on 2,832,584 spaced exposures; first stage 7.13 (0.03).

**A2. Score built only from the opponent's decisions before the exposure game began.**
On the primary exposures whose opponent has at least five earlier decisions: the earlier-only score, the all-time score on the same rows, their paired difference, and both first stages.
Appears in: Section 6.2; Table 6 Panel C; Table D.4 Panel B.
Replaces: 0.231 (0.119) against 0.240 (0.106), difference 0.010 (0.052), on 2,629,215 spaced exposures; first stages 6.11 and 7.59.

**A3. With and without the opponent-environment controls.**
First stage, reduced form, two-stage estimate, and the joint balance test on the eight 90-day traits (history controls omitted), each with and without the environment controls. Also the share of primary exposures whose opponent lacks a supported environment history.
Appears in: Section 6.2; Table 6 Panel C; Appendix D.3; Table D.8 Panel A.
Replaces: 0.367 (0.096) without and 0.358 (0.096) with; balance p = 0.005 and 0.024 (seven recent traits); 11.2 percent lacking a history.

**A4. First stages by subgroup.**
Game speed, recipient rating, prior 90-day competitive choices, and exposure month, each refitting cells, time effects and controls within the subgroup; raw and adjusted. The number of supported subgroups may change from 30, because the primary sample's calendar is longer.
Also the first stages on the subsamples the paper splits on: material difference below four; recipients who had and had not faced a chooser-side competitive decision, ever and within 90 days.
Appears in: Section 6.2; Appendix D.2 (monotonicity); Table F.7.
Replaces: 6.3 to 8.3 across subgroups; 7.13; 7.33 and 6.76; 7.42 and 6.89.

**A5. Split by prior experience of the choice.**
Two-stage estimates for recipients who had and had not faced a chooser-side competitive decision earlier in the panel, each group's later-concession rate, and the difference under a shared covariance. Repeat with the 90-day definition.
Appears in: Section 6.2 (the learning paragraph); Section 3.6 points to it.
Replaces: 0.44 (0.13) on 2.13 million against 0.21 (0.15) on 976,000, difference 0.24 (0.20), p = 0.24; base rates 1.77 and 1.27 percent; 0.47 (0.15) and 0.27 (0.12).

**A6. Receipt effect by the recipient's board position.**
The interacted model of Appendix D.4: four bands (slightly behind, slightly ahead, ahead, well ahead) and the two stakes, instrumented with the score interacted with the same variables; band estimates, the well-ahead-minus-near-equal contrast, and the smallest conditional first-stage F.
Appears in: Section 6.3; Table D.9 Panel B.
Replaces: 0.43, 0.23, 0.47, 0.41 (standard errors 0.16 to 0.23); contrast 0.09 (0.25); F = 77.

### Needed only if you keep the result

**A7. Within-recipient estimate.** Recipients with at least two primary exposures: pooled and with recipient fixed effects on identical rows, plus the balance test with fixed effects.
Appears in: Section 6.2; Table F.4; Table F.6 column 6.
Replaces: 0.337 (0.121) pooled and 0.266 (0.139) with fixed effects, on 1,967,889 spaced exposures of 700,223 recipients.
Recommended: with no spacing, a referee will ask for this on the primary sample.

**A8. Competitive-only and non-competitive-only scores.** Each score against the pooled score on the same rows, at thresholds of five and three decisions. Report first stages in the common 0.0498 unit, not per own standard deviation.
Appears in: Section 6.2; Table F.8.
Replaces: 0.313 (0.100) against 0.297 (0.102); 0.352 (0.095) against 0.332 (0.098); non-competitive score 0.256 (0.154) against 0.293 (0.100), first stage 4.75 per own standard deviation.

**A9. Complier characteristics.** Instrument-weighted means with the comparison columns for all primary exposures and their draw recipients.
Appears in: Section 6.2; Table D.7.

**A10. Implied-bias calibration.** Project later concessions on the eight 90-day traits, regress the fitted component on the residualized score; same for receipt.
Appears in: Appendix D.2; Appendix F.5.
Replaces: 0.0005 per score unit (0.0002), 2.0 percent of the reduced form, from fifteen traits on spaced rows.

**A11. Decisions behind each opponent's score.** Median, mean, and the share falling after the exposure, on primary rows.
Appears in: Appendix D.2.
Replaces: 41, 61, one half.

**A12. Score from earlier decisions only against later decisions only**, on exposures whose opponent has five on each side; and the minimum-decisions variants (3, 5, 10, 20).
Appears in: Table D.4 Panels C and D.
Suggested: drop instead of rerunning.

### Drop, no rerun

- Table D.2 (the spaced design against the primary sample).
- Table F.6 (spaced-design balance), apart from the fixed-effects column if you keep A7.
- Table F.4 rows for 30-day spacing, no spacing, and first exposures.
- Table D.3 Panel C (jackknife estimator on the spaced and first-exposure samples).
- Table 6 Panel C row "same rows, with the 90-day histories of Panel A".
- The hour-fixed-effects variants in Appendix D.2.

Optional keep: the spaced estimate itself, 0.358 (0.096), as a single robustness row. It is already computed.

### Check one frame

**A13. Second placebo (ordinary draws against ordinary losses).** It uses 11,398,826 games from a frame of 11,432,259. The spaced design's ordinary-ending frame has 11,410,402 games and the primary's has 21,025,404. If this frame was built under the spaced design's eligibility and history rules, rebuild it under the primary rule and rerun the three rows.
Appears in: Section 6.3; Table 6 Panel D; Table D.9 Panel A.
Replaces: −0.005 (0.014), −0.032 (0.014), 0.000 (0.014).

---

## B. Section 4: the lower region

**B1. Re-estimate equation (4) with the lower region defined as clearly worse.**
The paper defines unmerited as clearly worse (at most −300) and sets the modestly worse bin aside. The regression instead splits at −100, so "Not competitive" pools modestly worse and clearly worse positions. Give the stage profile, the gap function and the two clock terms separate forms in three regions: competitive, modestly worse, clearly worse.
Appears in: Table 2 Panels B and C; Table B.1; Table B.2; Sections 4.4 and 4.5; the introduction ("When"); Section 3.4; the opening of Section 5.
Replaces, for the lower region: stage declines 0.66, 1.23, 1.56 and the 60 percent share; late change −0.07 (0.005); gap contrast 0.04 (0.01) and the difference 0.98 (0.02); about 0.3 at both extremes; clocks −0.14 (0.005) and 0.15 (0.005).
Note: Panel A's adjusted rates (0.63 to 3.67, difference 3.04) come from the same model and may move slightly. They are quoted in the introduction.
Your own Appendix F.2 shows the definition matters: the implied correlation of the two propensities is 0.40 to 0.46 with clearly worse and 0.57 to 0.62 with all non-competitive positions.
Alternative without a rerun: keep the model and change the three passages to "below the competitive region".

---

## C. Section 6.1: the matched comparison

**C1. Require a different opponent at the later choice.**
The claim is giving to a third player, and the instrument's outcome requires one. The matched comparison's does not (Appendix D.1). Add the requirement and rerun every row that uses the outcome.
Appears in: the introduction; Section 6.1; Table 5; Table D.1; Table F.3 (interval profile).
Replaces: 0.404 (0.058) on a control mean of 1.567 percent; 0.315 (0.047) censored; reach −0.204 (0.194); 0.893 (0.123) conditional on a mean of 3.338; 0.40 and 0.39 with hour effects; intervals 1.61 and 0.50.
No rerun needed for the bridge: Table D.10 already has a matched estimate on the primary rows with the instrument's outcome, 0.309 (0.030), beside least squares at 0.270 (0.028).

**C2. Check the wording "non-tournament".** Section 6.1, Table 5 and Appendix D.1 select "non-tournament" disconnections; the rest of the paper says "pool games". If the sets are the same, use "pool". If the matched comparison includes lobby or challenge games, restrict it to pool games and rerun with C1.

---

## D. Section 5.2: the supporter badge

**D1. A population badge rate.**
The 0.38 percent is 4,180 of 1,101,025 collected profiles: every conceding player plus up to three matched non-conceders each. Compute the badge rate with the inverse sampling weights already used in Appendix D.6.
Appears in: the introduction; Appendix E.1.
Replaces: 0.38 percent. For reference, the weighted rate among recipients in the instrument sample is 0.165 percent.

**D2. Tenure check with Panel B's controls.**
The check keeps opportunities faced after the account was a year old (462,569 players) but uses a smaller control set than the result it checks. Rerun with the full control set of Table 4 Panel B.
Appears in: Section 5.2; Appendix E.3.
Replaces: +0.605 (0.044) and −0.272 (0.045).

**D3. One inclusion rule for Panels A and B (low priority).**
Panel A imposes the frozen-roster requirements; Panel B does not. With them, Panel B is 596,569 players and the coefficients are already computed: +0.388 (0.028), −0.194 (0.031), difference 0.582 (0.046). What needs running on those players: the raw rates of Panel C, the three-history comparison (Table E.1), and the counts of each kind (Table E.3).

---

## E. Section 5.1: persistence

**E1. Adjustment for game conditions on the full cohort.**
The adjustment subtracts each opportunity's leave-own-out cell rate (period by position bin by stage by speed). It is run on 16,472 players borrowed from the account-age sample, but needs no account ages. Run it on the 665,720-player cohort of Table 3 Panel A, with the unadjusted correlation on the same players.
Appears in: Section 5.1; Appendix F.1.
Replaces: 0.526 adjusted and unadjusted.

---

## F. Optional

**F1. Deliberate-departure proxies on a larger sample.**
The check uses a uniform sample of 20,000 choosers (72,460 competitive opportunities after ply ten). It is consistent, since it compares specifications on identical rows, but it is the main defense of the merit reading and it is imprecise: the baseline rise from +300 to +500 is 1.42 there against 1.02 in the full sample, and the blunder coefficient has a standard error of 0.19. It requires replaying games and evaluating earlier positions, so the cost is engine time.
Appears in: Section 4.3; Appendix B.7; Table B.8.

---

## Checked and consistent

Sample construction and the engine evaluation (Appendix A); the continuous position profile (B.3); material and the late upturn (B.5); stage by time format (B.6); the countdown threshold (B.8); tenure, arena, repeat meetings and audience proxies (B.9 to B.14); the rating reconstruction (C); persistence by kind of concession (Table 3 Panels B and C, which use clearly worse); entry, the ordinary-ending placebo, the jackknife comparison, receipt by kind and receipt and the badge (all on the primary sample).
