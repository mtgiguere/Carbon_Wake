# Rigor — how this project earns (and audits) its own trust

> Written 2026-08-24, after the first full vertical slice (raw data → PostGIS →
> API → cited CO2 range) went end to end; updated 2026-08-27 after the second
> retrospective (the map-page slice and its first-contact failures). This is
> the document for anyone — collaborator, reviewer, journalist, skeptical
> scientist — who wants to know not *what* the tool says but *why they should
> believe how it was built*. It includes the failures. Documented failures are
> rigor evidence; a project that reports only its successes is advertising.

## The one-paragraph claim

Every number this tool serves traces to a primary published source or to a
derivation that names itself as one; every load-bearing behavior was specified
in a failing test before the code existed; the honesty rules are enforced by
machines (type constructors, database constraints, HTTP-contract tests), not
by good intentions; and the known flaws are printed on the product, not
footnoted behind it.

## Where everything lives

| Question | Document |
|---|---|
| What are we building, and why these tools? | `PROJECT_SPEC.md` |
| How is it built; what are the layers and rules? | `docs/ARCHITECTURE.md` |
| Why is TDD non-negotiable here? (real bugs, real evidence) | `TDD_CONTRACT.md` |
| Every irreversible decision, with context and consequences | `docs/DECISIONS.md` |
| The provenance of every scientific number, flag by flag | `docs/SCIENCE_BASIS.md` |
| What the data spike verified about sources and licenses | `docs/DATA_SPIKE.md` |
| How this is presented honestly to non-experts | `docs/SHOWCASE_SPIKE.md` |
| The mechanical gates and how to run them | `CONTRIBUTING.md` |

## The verification discipline

**Quoted vs derived, always.** A figure is either verified against a primary
source on a stated date, or flagged. The reactivity presets carry a
`derivation` field: Hiddink's fractions are labeled *inferred* in the data
model itself, because Hiddink published a factor, not a number. Sala's methods
were verified from the publisher's own PDF — which is how we caught that his
29.7% efficiency already includes resettlement, preventing a silent
double-count of the 0.87 factor.

**Real-format fixtures, committed.** Unit tests with self-authored fixtures
only prove a parser agrees with itself (TDD_CONTRACT.md, Blind spot A). So the
repo carries verbatim samples of the real published inputs — a byte-for-byte
head of a GFW fleet-daily CSV, windowed copies of the real Diesing rasters —
with attribution and provenance READMEs, and integration tests pin them to
ground truth computed *independently of the code under test* (plain dicts and
raw rasterio at fixture-creation time).

**Reality decides parser semantics.** GFW's schema marks every field NULLABLE;
a 385,000-row scan of the real product found zero empty values — so an empty
value is treated as format drift (loud stop), never guessed into a zero.

**Independent recomputation before pinning.** Every "the answer is X" test
value was computed by a separate script path before the pipeline was asked to
reproduce it. This caught a real error: a pinned count of 22 measured "cells
with both gears" when the assertion meant "cells with any dredge record" (33)
— the recount corrected the *test*; the pipeline was right.

## The honesty rules are structural

- **Types:** a `CarbonDensity` cannot exist without its uncertainty; NaN, the
  raster nodata sentinel, and negative masses are impossible to construct.
- **Database:** CHECK constraints refuse half a carbon pair, negative hours,
  and effort rows with no gear; the per-cell total is a GENERATED column that
  cannot disagree with its parts. Tests prove *PostgreSQL* rejects the bad
  rows, not our Python.
- **API:** tests require the word "midwater" in the effort-layer label,
  `null` (never 0) where Sala said "unknown", derivation notes on inferred
  fractions, and the model caveats inside every estimate payload.
- **Absence ≠ zero, everywhere:** an unmapped cell is `None`/`NULL`, never a
  0; a recorded zero survives as 0.0; the distinction reaches the schema.
- **Unmapped effort is a first-class result** — counted, stored, served —
  because a map that quietly discards what it cannot color lies by omission.

## The testing discipline

Tests are written RED-first, and CI shows how many there are today; 100%
line+branch coverage of the Python is held as a *floor, not a verification
claim* (see TDD_CONTRACT.md on why coverage proves execution, not behavior);
Hypothesis property tests on every pure module. Properties have caught real
issues twice: an IEEE-float underflow that falsified a naive "nonzero in,
nonzero out" claim (the test now pins the exact algebraic identity), and the
grid round-trip guarantee that float noise can never split a cell.

Two structural properties deserve mention: CO2 uncertainty flows through the
same reactivity-core functions as the mean, so the pair cannot drift apart; and
the one piece of science repeated in JavaScript, for the static site, is tested
against the live API's answers.

## Mutation audit — 2026-09-10 (the project's first)

TDD_CONTRACT.md's rule: run a scoped mutation audit on correctness-critical
pure code periodically, read every survivor, kill the real ones with a test,
and satisfy yourself the rest are equivalent. Tool: `mutatest` 3.1.0, full
mode, every location, fixed seed, each module checked against the unit suites
that exercise it (~1–8 min per module). Ten pure-core modules, 738 mutants.

| module | pass 1 detected / survived | after new tests | survivors left, all equivalent |
|---|---|---|---|
| reactivity/presets | 96 / 21 | 105 / 12 → 10 | `frozen=True` ×3, `-> None` ×1 (defaults pinned last) |
| disturbance | 120 / 10 | 122 / 8 | `frozen` ×2, annotations ×2 |
| estimates | 17 / 8 | — | `frozen` ×3, annotation ×1 |
| footprint | 85 / 14 | 87 / 12 | `frozen` ×4, annotations ×2 |
| anchors | 15 / 6 | — | `frozen` ×2, annotation ×1 |
| zones | 85 / 12 | 89 / 8 → 7 | `frozen` ×2, string `==` on geometry type ×2, `== 0.0`→`<=` on a non-negative density |
| effort/grid | 106 / 19 | 126 / 5 | `frozen`, annotation, `>`→`>=` at a float snap tolerance, error-message arithmetic |
| effort/aggregate | 16 / 4 | — | `frozen` ×1, annotation ×1 |
| carbon/density | 8 / 4 | — | `frozen` ×1, annotation ×1 |
| overlap | 9 / 4 | — | `frozen` ×2 |

**Real gaps found (each now a test, each named "Mutation audit 2026-09-10"
in its docstring):**

1. **Every preset's honesty flags were unpinned.** Flipping any preset's
   `atmospheric_fraction` from None to a number — fabricating an outgassing
   figure the source never gave — or its `accounts_for_additionality` (the
   crux of the dispute, printed on the panel) survived the whole suite. The
   catalog's flags are now asserted per preset from SCIENCE_BASIS, and a
   minimal preset's defaults (unknown atmospheric, no additionality credit,
   quoted not derived) are pinned as a contract.
2. **Four "fails loudly" guards were deletable.** The uncovered-year guard
   (disturbance), the year and gear guards (footprint), and the empty-range
   guard (presets) each sat in front of a lookup that raises KeyError or
   ValueError anyway; tests matched only the offending value, which the bare
   exception also names. Each now pins the guard's own message.
3. **Boundaries untested at the edge**, the TDD contract's field-drift class:
   the 1 m penetration ceiling (exactly 1.0 m accepted, the first value past
   it refused naming centimetres); the zone-region bounds (a vertex exactly
   on the corner counts as inside — and the first version of that test
   itself leaked through one mutant via a vertex on the latitude edge, fixed
   on the verification pass); negative areas in the zone contrast; a
   degenerate bounding box with equal bounds.
4. **Message arithmetic**: the grid's "valid range is [−90.0, 89.99]" text
   was never checked; it is now, so the limit in the message cannot drift
   from the limit in the check.

**Equivalent, left alive on purpose:** `frozen=True` (immutability is a
design rule, so it gets one invariant test across the core dataclasses rather
than per-module scoring); `-> None` annotations; string equality on geometry
type names (no realistic input distinguishes `==` from `>=` there); a `<=`
on a density that cannot be negative; a `>` vs `>=` at a floating-point snap
tolerance no test can hit exactly.

**Process lessons, both now in the contract's tooling note:** `mutatest`
needs `setuptools` and a two-line `random.sample(list(...))` fix on Python
3.12, and downgrades `coverage` to 5.x (restored to 7 afterwards, suite
re-confirmed). And **never edit a suite the audit is currently reading** — a
concurrent test edit failed one module's clean baseline and its run had to
be repeated.

## Second mutation audit: the browser code, 2026-12-31

The coverage floor measures Python only. The page, the tour and the static
site's calculator are JavaScript, about a quarter of our code, and no number
said how well they were tested. So thirteen breaks were made by hand in a
throwaway copy, aimed where gaps were suspected (this is not a random sample),
and the browser tests covering each were run.

| code | caught | missed |
|---|---|---|
| Python (cell keys, static export) | 2 | 1 |
| JavaScript (map, tour, `cells.js`) | 1 | 9 |

The worst miss: unmapped seabed painted as light trawling, on the map and in
the tour, which is this project's first honesty rule. Also missed: column
height as raw hours instead of h/km2, the color ramp's top moved, the unmapped
share inverted, both car figures taken from the low end, the quietest square
named the busiest, a dead Back button, a failed download never retried, and
export files that differ on every run. None of these faults was in the
product; nothing would have stopped one.

The cause is Blind spot B in a new form: the pixel tests asked whether
something was drawn, not whether what was drawn meant the right thing. The
missing tests are `tests/web/test_map_meaning.py` and one each in
`test_static_cells.py` and `test_static_site.py`. All ten breaks were put back
and each was caught.

## The incident log (failures, honestly)

| When | What happened | Root cause | Fix |
|---|---|---|---|
| 2026-08-23 | Full-region ETL hung twice, ~1h lost; first diagnosis wrong (blamed a task timeout) | psycopg `executemany` stalled indefinitely at ~371k rows (server waiting in ClientRead) | Bulk load rewritten as COPY + staged INSERT; loads in seconds; incident recorded in the commit |
| 2026-08-24 | Two local commits landed with a failing test | piping pytest through `tail` masked its exit code | squashed to green before push; exit codes now checked explicitly |
| 2026-08-24 | The stored 2012 run vanished | **db test fixtures truncated the WORKING database between tests — shipped in PR #8, live through five PRs** | tests moved to their own `carbon_atlas_test` database, schema rebuilt fresh each session |
| 2026-08-24 | Foreseeable rework: per-gear effort (PR #12) | first ETL slice aggregated gear-blind even though ADR-0009 said classes would be priced differently | redesigned end to end; lesson: read your own ADRs' consequences forward |
| 2026-08-27 | Pixel test passed locally, failed on CI (`signal=0`) | waiting on a stale idle flag raced the renderer — local runs passed on timing luck ("green is a claim, not evidence", again) | deterministic settle: reset the flag and force a repaint in one evaluate; the guard caught its own test |
| 2026-08-27 | `runserver` refused to start on first human contact | DEBUG=False + empty ALLOWED_HOSTS default; tests never see it (the harness appends `testserver` itself) | localhost defaults, regression-tested with the incident in the docstring |
| 2026-08-27 | **The white map**: page shell rendered, map stuck at "loading…" for the owner | bare runserver serves no `/static/` with DEBUG=False → maplibre-gl.js 404'd. The page test had checked assets EXIST via finders, not that they are SERVED over HTTP — Blind spot A's self-referential pattern in infrastructure clothing. Three static-serving paths (test client / live_server / runserver) each differed from the user's in exactly the failing dimension | WhiteNoise unifies all serving paths; the new test requests assets over real HTTP and was RED exactly the way the browser was |
| 2026-08-27 | Exit-code masking, SECOND occurrence — a red suite slipped a commit through `pytest \| tail` | repeated a lesson already in this log | never pipe the gate; explicit `rc=$?` before any commit. A documented lesson repeated is worse than a new mistake |
| 2026-08-27 | Three essential fixes pushed to a branch whose PR was already merged — no CI ran, main silently carried the white-map bug for fresh clones | never checked PR state before pushing follow-ups | PR #19 opened for the stranded commits; rule: after any merge, verify PR state — post-merge fixes get a fresh branch and their own PR immediately |
| 2026-09-08/10 | **The backfill that could not verify itself**: byte-count checks passed corrupt zips (byte-range resumes stitched Zenodo error pages into archives; two years' ETLs failed on bad members); the MD5 list then fetched carried Windows carriage returns, so every checksum "failed" for over an hour and a valid 2016 file was declared bad; curl saved 504 error bodies as downloads | the download/ETL driver was an untested scratchpad shell script — the only code in the project outside the TDD discipline, and the only code that failed three different ways | MD5 verification, fresh re-download on mismatch; rule 7 below: data-ops code is product code |
| 2026-09-08 | An orphaned ETL process hung 22 hours; a "killed" loop survived and ran a duplicate; a process sweep killed the harness's own log monitor; a spike query without a bounding-box prefilter ran a full day while the machine slept | long-running work launched casually (tool timeouts, broad kill filters, unbounded geography joins) | detached processes with recorded PIDs; targeted kills; `&&` bbox prefilter before any geography operation over the cell table |
| 2026-09-10 | Spike figures for the wind-farm contrast were written into the ADR, SCIENCE_BASIS, README, and IDEAS an hour before the product computed its own — which differed (UK ratio 0.48 → 0.81) once unknown-year and under-construction farms were excluded | numbers entered the record from an exploratory query, not from the product's stored computation | all four documents corrected the same day, both figures kept with the reason they differ; rule 8 below |
| 2026-09-08 | Playwright page tests could see each other's seeded runs and summaries — benign until a "no summary computed" test met the previous test's summary | Django's transactional flush covers Django-managed tables only; the ETL-owned raw tables were never emptied between tests (latent since the first page test) | `tests/web/conftest.py` empties every ETL-owned table before each transactional page test — rule 1 again: the boundary tests must own their own state |
| 2026-09-10 | Rule 6, REPEATED: a follow-up commit (CLI progress flushing) was pushed to `feat/data-ops-cli` after its PR had been merged — no CI ran on it | worked for hours on a branch without re-checking its PR state; the merge happened while the follow-up was being written | cherry-picked onto a fresh branch with its own PR; the rule now reads: before ANY push, check the branch's PR state, not only after a merge you saw |
| 2026-12-31 | **One year's CO2 figures beside another year's map**: moving the year slider quickly could leave the panel on whichever year's answer arrived last (same for drawn boxes). Live since the year axis shipped on 2026-08-27; found by reading the code, not by a test or a user. How often anyone saw it is unknown | the page rendered every answer that arrived without asking whether it was still wanted; cell details had this guard, years and boxes did not | an answer for a year or box no longer on screen is dropped; `tests/web/test_late_answers.py` holds requests back to force the wrong order |

## Current scientific status — read this before citing any number

The **encoding** of the published science is strong (verified sources,
faithful parameter lineage). The **derived layer** has known limitations,
fully listed in SCIENCE_BASIS.md ("Known limitations of the v1 derived
layer"). The one that gates everything:

> **The saturation flaw is FIXED (2026-08-26, ADR-0014).** Disturbance is now
> bounded per cell by the Poisson footprint estimator (1 − e^(−SAR), Amoroso
> et al. 2018), and the honest before/after is on record: **the naive model
> had overstated 2012 North Sea disturbed carbon by 3.41×** (12.47 Mt →
> 3.66 Mt ± 2.02 Mt; the served CO2 range became 3,982 t – 3.98 Mt aqueous).
> The bound's own assumption (random tow placement, which still overstates
> fresh area versus real aggregated trawling) is disclosed in every payload,
> as is the unmodeled year-to-year depletion.

A skeptical climate scientist should also note: the headline is Sala's
assumptions transplanted onto regional data (a composition Sala never
published); midwater trawling contaminates the effort class (ADR-0009,
labeled); the uncertainty band is a stated linear-propagation convention, not
a confidence interval; and 2012 AIS coverage undercounts effort. All of this
is printed on the product.

## Standing rules the retrospectives added

The incident log is only worth its ink if it changes behavior. Rules adopted
so far, each traceable to a row above:

1. **Test at the boundary the user crosses, not the boundary that's
   convenient** (2026-08-27). The contract's blind spots are not a closed
   list — they are instances of this law. "The asset exists" is not "the
   asset is served"; "the layer loaded" is not "the layer is visible";
   "the schema allows NULL" is not "the data contains NULL".
2. **First-run before publish** (2026-08-27). Any instruction addressed to a
   human — a README quickstart, a "try it" in a PR body — is executed once,
   as written, before it ships. A UI slice is not done until its author has
   run the app and looked at it.
3. **Prefer unifying divergent paths over testing each one** (2026-08-27).
   Three static-serving code paths invited the white-map bug; one middleware
   closed the class, not just the instance.
4. **JIT never defers the current slice's definition of done** (2026-08-27).
   JIT defers what nobody needs *yet*. "A human can follow the README to a
   working page" was part of the map-page slice, not a later deployment
   concern — deferring it shipped a broken first contact.
5. **A visual guard must be seen failing** (2026-08-26, Blind spot C): every
   pixel test gets a RED demo before it counts as protection.
6. **Before ANY push, verify the branch's PR state** (2026-08-27, tightened
   2026-09-10 after a repeat): a merge can happen while a follow-up is being
   written, so the check is per push, not per merge you happened to see.
   Post-merge fixes get a fresh branch and their own PR.
7. **Data-ops code is product code** (2026-09-10). Anything that downloads,
   verifies, or loads source data lives in the repo, under TDD, with
   checksum verification against the publisher's manifest built in. No
   scratchpad script for anything that runs longer than a minute or touches
   the working database. The backfill driver was the first thing this rule
   applied to (see the 2026-09-08/10 incident): `python -m carbon_atlas`
   (`carbon_atlas.dataops` + `carbon_atlas.cli`, 2026-09-10) replaced it.
8. **Numbers enter the record only from the product's own stored
   computation** (2026-09-10). A spike's figures may appear in a spike note,
   labeled as such; an ADR, README, or SCIENCE_BASIS section quotes only what
   the product computed and stored, with the run/summary it came from.
9. **A repeated mistake gets an automated check, not another paragraph**
   (2026-12-31). Rules 1, 6 and 7 were each broken again after being written
   down. What stopped a repeat was always something that runs.
10. **Versions are pinned and change only in their own pull request**
   (2026-12-31, ADR-0020). Three of the first four CI failures were a
   dependency changing under us.
11. **Every number, color and control on screen has a test that has been seen
   to fail when it is wrong** (2026-12-31). Rule 5 asked whether something was
   drawn; this asks whether it means the right thing. See the second mutation
   audit.
12. **Nothing publishes unless CI passed** (2026-12-31, ADR-0020).
13. **Documents carry no counts and no "we are here"** (2026-12-31). A fact that
   moves belongs where it is computed. `tests/tools/test_docs.py` enforces
   this, and that every file, decision and API route the documents name is real.

## What's deliberately NOT here

No new oceanographic science. No point estimates of a disputed quantity. No
CO2 figure without a citation trail. No uncertainty silently dropped, and no
map layer named for something the data cannot support.

## What comes next

Nothing is scheduled. Options, each with its cost and risk, are in
`docs/IDEAS.md`; the largest is `docs/VALIDATION_SPIKE.md`. Whatever is picked
is its own set of RED→GREEN cycles, and this document gets updated when reality
contradicts it.
