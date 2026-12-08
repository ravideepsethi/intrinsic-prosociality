# Publication status — December 8, 2026

This update corrects documentation and records outstanding work. It preserves
all December 6 numerical results and research source files. Publishing them
does not mean the pending checks below have been completed, or that the paper
has been fully compiled with its bibliography and figures.

| Item | Status and required next step |
|---|---|
| Primary entry frame and ordinary-ending leniency placebo | Locate and inspect the underlying primary-rule output files, verify their sample definitions, and return the outputs supporting the manuscript's entry, placebo and balance rows. This is separate from the ordinary-draw-versus-loss frame check documented in the December 6 release. |
| Jackknife estimate | Confirm the manuscript's 0.358 percentage-point estimate, SE 0.0649 (displayed 0.065), and interval [0.231, 0.486] against the underlying output. These values are not newly verified by this documentation update. |
| Upper bound on wait-outs | Run the proposed count of pool games ending on the clock where the flagging player's last recorded time exceeds the applicable countdown, accounting for format, date and countdown reductions. No bound is reported here; its scope and assumptions must accompany the result. |
| Badge-tenure controls | The stored tenure result is +0.519255 (HC1 SE 0.039249) and −0.258168 (0.044288) on 462,569 accounts. Five profile fields are missing for every account: `count_all`, `count_win`, `count_loss`, `count_draw`, `count_rated`. The model drops `log1p_count_all`, `log1p_count_rated` and their missingness indicators as zero after fixed-effect absorption. Confirm the Table 4B specification and restore required fields for a rerun, or explicitly describe the omitted controls. Full-control equivalence is not established. |
| Persistence uncertainty | Compute player-bootstrap standard errors for the condition-adjusted correlations (reported as 0.547 and 0.619) and hash-group benchmark correlations (reported as 0.642 and 0.729). The supplied result file has point estimates only; no new standard errors are supplied here. |

The tenure omission is directly documented by the `imputation` and model
`coefficients` fields in [D2_FULL_CONTROLS.json](../../results/research_updates_20261206/report/d/D2_FULL_CONTROLS.json).
Its filename and historical model labels are retained for provenance; they do
not supersede the caveat above. The count fields for wins, losses and draws are
missing inputs, not separately named dropped coefficients in the stored model.

The first stage without recipient-history controls is already present in the
companion output, 7.254 (0.024); it is not an outstanding analysis.

Before submission, separately resolve the missing bibliography entries,
compile with the actual bibliography and figures, and settle the two prose
roundings from unrounded estimates. None of those tasks is completed by this
GitHub publication. Appendix and table numbering may change across manuscript
versions; match outputs by sample and specification as well as table number.
