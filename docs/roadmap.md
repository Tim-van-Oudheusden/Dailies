# Roadmap

Where Dailies goes after the MVP. The original plan, M0 to M5, is §16 of the
[MVP-first proposal](proposals/mvp-first.md#16-roadmap), tracked by #1; it stays there as the record. This page picks
up from it: where the project stands, the next milestone, where effort goes when nothing on that milestone is ready,
and what is deliberately left off. Every number below comes from `main`, the GitHub releases, FlatPark's install stats
or the issues named next to it, as of 2026-11-17; the M4 state is as of 2026-11-20, the v0.3.3 baseline row as of
2026-11-30 and the FlatPark installs row as of 2026-12-03.

## Where things stand

| Milestone | Epic | State |
| --- | --- | --- |
| M0 Scaffold | #2 | done |
| M1 Usable launcher → v0.1.0 | #3 | done |
| M2 Data pipeline → v0.2.0 | #4 | done |
| M3 Agentic report and hygiene → v0.3.0 | #5 | done |
| M4 Distribution | #6 | done: on FlatPark since 2026-11-20 (#206) |
| M5 Growth | #7 | done (12 of 12 sub-issues) |

**M4 is done.** Dailies is [on FlatPark](https://flatpark.org/apps/io.github.tim_van_oudheusden.Dailies/), listed by
its developer in [flatpark/flatpark#1397](https://github.com/flatpark/flatpark/pull/1397) (merged 2026-11-20) with the
developer-approved shield, pinned to v0.3.3 for x86_64 and aarch64. FlatPark re-pins `Dailies-flatpark.tar.xz` from
each new release by itself, so a release needs no step for it.

**Baseline**, to measure the launch against:

| Signal | Value |
| --- | --- |
| Stars / forks | 0 / 0 |
| Release downloads (both bundles plus the FlatPark payload) | v0.3.0: 4, v0.3.1: 8, v0.3.2: 4 |
| v0.3.3 downloads before the announcement (2026-11-30), the release FlatPark pinned at launch | FlatPark payload: 34, x86_64 bundle: 3, aarch64 bundle: 1 |
| FlatPark installs before the announcement (through 2026-12-03, [`totals.json`](https://dl.flatpark.org/stats/totals.json)) | installs: 5, updates: 2, active: 5; all x86_64 |
| Catalog | 117 games, all `active` |
| Games added after 2026-10-16 | 1: Mapcade (#469, 2026-11-15), submitted through the form by an outside contributor |
| Candidate backlog (`scripts/catalog_candidates.py`, #313) | about 650 games The Dles has and the catalog lacks (October 2026); none added from it yet |

The GitHub counter on `Dailies-flatpark.tar.xz` counts FlatPark's own fetches too: its pin sweep, unpack check and
publish download each new payload. FlatPark's stats saw 2 user pulls of v0.3.4 against 17 GitHub downloads of its
payload, so read the payload row as an upper bound and the FlatPark row as the user count. Those stats are FlatPark's
daily rollup of pulls from its repository, by app: `installs` and `updates` count pulls, and `active` is a floor on
installations in use ([`rollup-install-stats.mjs`](https://github.com/flatpark/flatpark/blob/main/scripts/rollup-install-stats.mjs)).
Per-day figures are under `https://dl.flatpark.org/stats/daily/<YYYY-MM-DD>.json`.

**Where the work went.** Of the 127 commits on `main` from `v0.3.0` (2026-10-29) to 2026-11-17, 34 are `test`, 29
`ci`, 21 `docs`, 26 `fix` (about half of them user-visible) and 1 `feat`. With M5 closed and M4 out of reach, nothing
said what came next, so the hardening work filled the gap.

## M6 Launch and catalog

**Goal:** a user who finds Dailies can install it with one command, keeps getting updates, and finds the games that
are being played now.

| Track | Work | Who |
| --- | --- | --- |
| Launch | Dailies is on FlatPark (#206), and the repository homepage points at its FlatPark page. Next, the launch checklist in #259: the website's Dailies page, the announcement | Owner posts; an agent drafts the website and announcement text |
| Catalog | Each month, run `scripts/catalog_candidates.py` with `--since` the previous run's day ([Growing the catalog](runbooks/catalog-link.md#growing-the-catalog)), pick the games that meet the [submission rules](data-format.md#submission-rules), and file each through the **Add a game** form, with a description and tags written fresh. Stage A and B and the maintainer's `approved` label stay as they are | Run and file: an agent or the owner. Approve and merge: the maintainer |
| Releases | Cut a patch release once user-visible fixes are waiting on `main` that no release carries, following the contributing guide's "Releasing" section. A catalog change needs no release: the app picks it up from Pages | Owner tags |

**Exit criteria**

- [x] `flatpak install flatpark io.github.tim_van_oudheusden.Dailies` installs the newest release (v0.3.3 on
  2026-11-20). This was also M4's exit criterion, and meeting it closed M4.
- [ ] The catalog has grown by at least 20 active games since 2026-11-17, across at least two monthly candidate runs.
- [ ] Two weeks after the announcement, the stars, release downloads and FlatPark's `installs`, `updates` and
  `active` for `io.github.tim_van_oudheusden.Dailies` in [`totals.json`](https://dl.flatpark.org/stats/totals.json) are
  recorded on #259, next to the baseline above.

### Catalog runs

One row per monthly run of the [candidate script](runbooks/catalog-link.md#growing-the-catalog), added in the same
pull request as the run or right after it. The next run passes the newest row's day as `--since`.

| Run | Day | Games filed and merged | Submissions | Pull requests |
| --- | --- | --- | --- | --- |
| 1 | 2026-11-18 | 12, by the owner: Movie to Movie, Spellcheck, Puckdoku, More/less, Disorderly, Juxtastat, Catfishing, Cutle, Kinda Hard Golf, Daily orbs, Krillion, Halfsies | #495-#500, #507-#509, #511-#513 | #501-#506, #514-#519 |

Outside the runs, the form brought in Pips Hints (#486, #493) from an outside contributor on the same day, and Warmer
Warmer (#590, #591) on 2026-12-01.

**Toward the exit criterion,** as of 2026-12-01: 14 of 20 games since 2026-11-17 (131 active games in
`data/v1/games.json`), 1 of 2 runs. **Next run:** from 2026-12-18, with `--since 2026-11-18`.

## Where effort goes between milestone items

When nothing on M6 can move, for example while the launch waits on the owner, effort goes to these, in order:

1. **User-visible fixes:** reported bugs first, then problems found by using the app: keyboard-only navigation,
   narrow windows, slow or failed catalog refreshes.
2. **Catalog upkeep:** the weekly link-check issue and `data/link-status` pull requests, hijacked or moved games
   ([runbook](runbooks/catalog-link.md)), and the monthly candidate run.
3. **Release readiness:** the metainfo `<release>` notes and screenshots for the next tag.
4. **CI, tests and tooling,** when a failure, a report or a review points at a specific gap. The suite already has
   coverage floors, mutation testing and nightly compliance, so a new test needs a defect it would have caught, not
   only a survivor count to bring down.

## Not on this roadmap

Each of these has a trigger that puts it back on.

| Item | Why not now | Trigger |
| --- | --- | --- |
| Flathub (#207) | Flathub's policy bars AI-assisted manifests and AI-opened submissions, so it is owner-authored | The owner decides to submit |
| Self-hosted OSTree remote and `.flatpakref` (#73) | The fallback for FlatPark; it also needs a GPG key held as repository secrets | FlatPark rejects or de-lists Dailies, or users ask for a first-party remote |
| Windows release assets | The experimental build (`windows.yml`) is a CI artifact only, never tried on real hardware | Someone runs it on Windows and reports back |
| More translations | Only Dutch (`po/LINGUAS`) exists; a translation needs a speaker | A translator offers one ([Translations](../CONTRIBUTING.md#translations)) |
| New app features beyond M5 | No user has asked for one yet | A feature request from a user, or a gap the launch feedback shows |
