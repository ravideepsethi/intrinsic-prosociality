# Who Gives up a Free Win?

**December 8 status:** Read the [publication caveats and pending checks](docs/research_updates_20261208/STATUS.md), including the badge-tenure control omission. The December 6 numerical results are preserved; this documentation correction does not complete the pending analyses.

Replication code, aggregate results and documentation for **Who Gives up a Free
Win? Concessions Among Competitors in Online Chess**, by Ravideep Sethi.
The paper previously circulated as *The Structure of Intrinsic Prosociality:
Field Evidence from Online Chess*. The repository name is retained for stable links.

## Current analysis update — December 6, 2026

Start with the [December release index](docs/research_updates_20261206/README.md).
It publishes the verified shorter run list: the three-region position/stage
regression, full-cohort adjusted persistence, badge tenure check with the available controls,
primary-sample IV comparisons, primary matched interval profile, three counts,
and the ordinary-draw placebo frame confirmation. The
[paper change map](docs/research_updates_20261206/PAPER_CHANGE_MAP.md) identifies
the tables and claims these outputs replace. Earlier dated results remain
available as historical evidence; their presence does not make them current.

The analysis panel contains **41,513,719 opportunities** and **570,422 conceded
draws**. Section 6 uses a primary frame of **9,736,412 exposures**. The IV estimate
is **0.322 percentage points (SE 0.056)**; the matched association is **0.309
(SE 0.030)**. Matching retains 9,495,968 common-support rows and has a weighted
control mean of **1.810%**; the raw untreated primary mean is approximately
**1.709%**. These are distinct denominators. See the index for exact estimates,
inference, and the limits of each comparison.

Verify the public inventory, source syntax and aggregate result reconciliations
without private data or third-party Python packages:

```bash
python3 operations/research_updates_20261206/verify_release.py
python3 operations/research_updates_20261206/test_prepare_package.py
```

Expected verification time: **5–30 seconds**. The completed December repair took
**49 minutes 33 seconds** on the author's Mac with earlier checkpoints intact;
it is not a fresh-run benchmark. A fresh run is provisionally **4–12 hours**
with the required private inputs already prepared. Public source snapshots
preserve the algorithms and expose privacy substitutions; they are not a
standalone raw-data replication. No manuscript or rendered figure is changed
by this publication.

## November 2 results and repair update (historical)

The [November release index](docs/research_updates_20261102/README.md) adds the
material-corrected analysis sources and aggregate returns, the completed receipt
censor repair, the nullable-integer audit, and corrected-frame rating validation.
The consolidated [package hashes](manifests/research_updates_20261102/checksums.txt)
and [censor reconciliation](manifests/research_updates_20261102/RECONCILIATION.csv)
bind the returned evidence. No manuscript or figure is updated in this release.

The corrected conditional censored receipt row is **1.121584 percentage points
(SE 0.159006), N=625,066**; it supersedes 1.025175 (SE 0.213562), N=314,639.
The zero-coded censored row remains **0.315239 points, N=2,112,426**.
Use the dated index to distinguish current results, retained comparisons, and
historical source snapshots; old numerical results do not fill current cells.

Verify this historical publication in a checkout of commit `d54991e`:

```bash
python3 operations/research_updates_20261102/verify_release.py
```

## October 22 source update

The [October source index](docs/research_updates_20261022/README.md) now covers
107 recovered packages, including author exclusion, the Uniform90 receipt-IV
resume and Model5 supplement, all-time-five and placebo construction, R7–R13,
countdown estimation, Patron migration, robustness analyses and figure code.

This is a **code-only publication**. It preserves original algorithms and hashes,
uses privacy templates where necessary, and documents the required local assets.
It does not certify the latest full-data runs or replace old numerical results.
Use that index for the October code, preparation instructions and limitations.

## September 11 sample and results (historical baseline)

**41,534,331 pool/observed-nonadjacent opportunities**, November 1, 2023 through
October 31, 2025 UTC. This historical sample contains **570,091 kind draws**;
the competitive subset contains **15,207,423 opportunities and 419,463 grants**. The previous
47,587,020-opportunity sample is historical comparison only.

Selection: `source = 'pool' AND previous_classification_status =
'not_mutually_adjacent_observed'`. This jointly restricts source and observed
adjacency; changes relative to the old sample do not identify the contribution of
either restriction separately. Observed nonadjacency is not proof that players
never met or never recognized each other.

See [the September release and analysis status](docs/pool_main_reanalysis_v100/README.md),
[the detailed rewrite handoff](docs/pool_main_reanalysis_v100/Lichess_New_Main_Sample_Handoff_v1_0_2.md),
and [the runnable package index](operations/pool_main_reanalysis_v100/README.md).
The governing [sample report](results/pool_main_reanalysis_v100/sample/MAIN_SAMPLE_REPORT.json)
and [sample decision](manifests/pool_main_reanalysis_v100/SAMPLE_DECISION.json) provide
the exact authority.

## September 11 reanalysis status (historical)

The repository now includes the new-sample core results, crossing/equality
diagnostics, rebuilt dynamics, C7R covariance-based contrasts, C6/C10/C12, fresh
C9 randomization and ply checks, the chooser IV and selection addendum, and the
completed Patron analysis sequence. The C7X parent support gate fails, so there is
no adjusted main-sample targeted-memory estimate.

The later C13 report has now been recovered (16 estimated attempts, three
retained model failures); the October source index records this correction.
Exact full Campaign family-D reconciliation remains incomplete in that report
because C1/C2/C5 inputs are missing. Conservative five-slot C6/C9 decisions are
available. These September result trees retain their original sample identities;
they are not automatically author-excluded or updated to the later IV design.
The October publication does not certify an integrated manuscript or final
figure/table reproduction. Old estimates must not fill missing current cells.

The Patron analyses use a fixed current-profile snapshot and estimate conditional
associations; they do not identify Patron adoption effects. Failed or unsupported
models remain documented in their own report ledgers.

## Repository structure

- `code/research_updates_20261206/`: December source snapshots and privacy templates.
- `results/research_updates_20261206/report/`: completed aggregate results and replay checks.
- `docs/research_updates_20261206/`: current release index and paper change map.
- `manifests/research_updates_20261206/`: original/public hashes, omissions and release inventory.
- `operations/research_updates_20261206/`: offline checks and authenticated local restoration.

- `code/research_updates_20261022/`: October source snapshots and privacy templates.
- `docs/research_updates_20261022/`: historical source index and release boundaries.
- `manifests/research_updates_20261022/`: archive/source hashes and omitted assets.
- `operations/research_updates_20261022/`: source verifier and original-package preparation.

- `code/`: original numbered replication stages and versioned extensions;
  `code/pool_main_reanalysis_v100/` adds the 16 pool-main/IV source packages.
- `operations/pool_main_reanalysis_v100/`: 32 immutable source archives, sidecars,
  package instructions, and an offline release verifier.
- `results/pool_main_reanalysis_v100/`: 15 new-sample report groups with aggregate
  estimates, plots, source bindings and execution receipts.
- `docs/pool_main_reanalysis_v100/`: historical status, corrected detailed handoff,
  selected results, and the manuscript change map.
- `manifests/pool_main_reanalysis_v100/`: sample decision, original archive checks,
  exact publication inventory, omitted-log record and release hashes.
- Existing `docs/`, `results/`, `provenance/` and source paths retain the historical
  replication lineage. Dates, hashes and sample identities determine authority.

## Data and reproduction

Full raw/derived datasets, PGNs, API responses, user profiles and private
checkpoints are held outside Git. The small Parquet files in the new public
results are audited aggregate count/coefficient/plot/model-metadata tables; their
schemas and hashes are inventoried separately. Large research datasets remain
excluded. Public source packages also include small aggregate input certificates.

Production packages retain their original source bindings, input contracts,
checkpoints and runtime guidance. They require the authenticated local inputs;
publishing this repository does not rerun the models or certify an unavailable
raw-data reconstruction. Source acquisition starts with the existing numbered
replication stages. The paper-facing board evaluation is Stockfish 18 at 100,000
nodes. Other exploratory extensions retain their own status and prerequisites.

Verify the historical October source publication in a checkout of commit `5615909`:

```bash
python3 operations/research_updates_20261022/verify_release.py
```

Expected time: **10–60 seconds**. The historical September verifier binds the
September README and should be run in a checkout of commit `bf3b2bf`, not against
the updated root README. Its result and provenance files remain unchanged.
