# Metrics

The repository's metrics: what is measured about the codebase and the work landing in it (agent-authored and
otherwise), where each number is published, and how to reproduce it locally. Every metric here comes from a script,
workflow or documented query in the repo; nothing is collected from the app or its users.

Results are published as GitHub Actions **job summaries** (open the workflow run on the Actions tab) and, where noted,
as a downloadable **run artifact**. Thresholds that gate merges live in version control, so changes to them are
reviewed like code. Scripts print Markdown to stdout and diagnostics to stderr, and run the same locally as in CI.

## Format

Each metric has a row in the index below and a section of its own that says what it measures, what a change in it
means, and the command that reproduces it locally.

To add a metric:

1. Compute it in a script under `scripts/` (Markdown to stdout, diagnostics to stderr) so it runs the same locally and
   in CI, and cover it with a test under `tests/scripts/`.
2. Publish it from a workflow to the job summary, plus an artifact if it is worth downloading. Give the workflow a
   reviewed token scope in `tests/tooling/test_workflows.py`.
3. Add a row to the index and a section describing what it measures and how to reproduce it.

## Index

| Metric | Measures | Source | Cadence | Published as |
| --- | --- | --- | --- | --- |
| [Quality gates](#quality-gates) | Pass/fail of each `Build, lint, test` gate | `scripts/quality-report.sh` via `quality-report.yml` | Push to `main`, weekly (Mon 06:17 UTC), manual | Job summary + `quality-report` artifact |
| [Unit-test coverage](#unit-test-coverage) | Line and branch coverage of `core` and `scripts` | `scripts/quality-report.sh` via `quality-report.yml` | Same as above | Job summary + `quality-report` artifact |
| [Coverage floors](#coverage-floors) | Minimum coverage each module must keep | `.github/auto-qa-tuning.json`, enforced by `coverage-gate.yml` | Every PR and push to `main` | `Unit-test coverage floors` check; proposed floors as `auto-qa-tuning` artifact |
| [Mutant survivors](#mutant-survivors) | Mutants of `dailies/core` that `tests/core` and `tests/data` let through, beyond the reviewed baseline | `scripts/mutants_report.py` via `mutants.yml` | Weekly (Mon 06:47 UTC), manual | Job summary + `mutants-report` artifact; proposed baseline as `mutants-baseline` artifact |
| [PR acceptance rate](#pr-acceptance-rate) | Merged vs. closed-unmerged PRs, agent vs. other | `scripts/pr-metrics.sh` via `pr-metrics.yml` | Weekly (Mon 06:17 UTC), manual | Job summary |
| [Strategy report](#strategy-report) | Issue and PR flow, open backlog per stage and milestone, ACMM gaps per level | `scripts/strategy-report.sh` via `strategy-report.yml` | Weekly (Mon 06:17 UTC), manual | Job summary |
| [Nightly compliance](#nightly-compliance) | Checks that can go stale without a code change | `scripts/nightly-compliance.sh` via `nightly-compliance.yml` | Nightly (03:23 UTC), manual | Job summary + `nightly-compliance` artifact; failing checks open the `ci: nightly compliance` issue (`auto-issues.yml`) |
| [Risk tier](#risk-tier) | Review risk of each PR from the paths it changes | `scripts/tier-classify.sh` via `tier-classifier.yml` | Every PR | `Risk tier` job summary |
| [Popularity report](#popularity-report) | Weekly popularity run success, stale weeks, data PRs merged unchanged vs edited | `scripts/popularity-report.sh` via `pr-metrics.yml`, over `popularity.yml` runs, `data/popularity` PRs and `data/v1/popularity.json` history | Weekly (Mon 06:17 UTC), manual | Job summary |
| [AI audit trail](#ai-audit-trail) | Every PR merged into `main`: source (Hive agent and model, Claude Code in CI, Dependabot, other), author, merger | `scripts/ai-audit-report.sh` via `ai-audit.yml` | Weekly (Mon 06:17 UTC, past 7 days), manual | Job summary + `ai-audit` artifact (report and raw PR data, kept 90 days) |

## Quality gates

Runs the gates of CI's `Build, lint, test` job (`ruff check`, `ruff format --check`, `pytest`, `check-jsonschema` on
both data files) one by one and reports each as pass/fail. Every gate runs even when an earlier one fails, so one report
shows the full state. The workflow fails if any gate fails.

```sh
scripts/quality-report.sh > quality-report.md
```

## Unit-test coverage

Part of the same report: pytest-cov runs the unit tests with `--cov --cov-report=xml` (the roots in
`[tool.coverage.run] source` in `pyproject.toml`), and the report records each group's line and branch percentages from
the Cobertura file. A failing test run reports `n/a` rather than
a misleading number. See [`docs/testing.md`](../testing.md#coverage-floors) for the coverage tooling.

## Coverage floors

`.github/auto-qa-tuning.json` holds a line and a branch floor per group
(`{"margin": 2, "floors": {"<group>": {"lines": N, "branches": M}}}`), starting at 70 % lines and 50 % branches for `core`
and `scripts`. The `Unit-test coverage floors` job of `coverage-gate.yml` fails a PR or push
that drops a module below its floor:

```sh
pytest --cov --cov-report=xml
scripts/coverage-check.sh coverage.xml .github/auto-qa-tuning.json
```

The floors ratchet: on each quality-report run, `scripts/auto-qa-tuner.sh` proposes raising each floor to observed
coverage minus the file's `margin` (floors are never lowered), appends the proposal to the report, and uploads the
tuned file as the `auto-qa-tuning` artifact. Floors change only when that proposal is committed.

```sh
scripts/auto-qa-tuner.sh --report quality-report.md          # propose
scripts/auto-qa-tuner.sh --report quality-report.md --write  # apply to .github/auto-qa-tuning.json
```

## Mutant survivors

mutmut changes `dailies/core` one small edit at a time and runs `tests/core` and `tests/data` against each mutant; a
mutant no test fails on is a survivor. The report counts the mutants per status and lists the survivors that are not in
`.github/mutants-baseline.json`, and the baseline entries that are now killed or gone. New survivors or a failed run
leave a warning on the run; the job stays green and is not a required check. With `--write` the run's survivors replace
the baseline, uploaded as the `mutants-baseline` artifact, and change only when that proposal is committed. See
[`docs/testing.md`](../testing.md#python-mutants) for the settings and the baseline key.

```sh
python -m pip install mutmut==3.8.1
scripts/mutants_report.py > mutants-report.md          # report
scripts/mutants_report.py --write > mutants-report.md  # also rewrite .github/mutants-baseline.json
```

## PR acceptance rate

Of the PRs closed in the reporting window (default 28 days), how many were merged vs. closed without merging. Split
into agent-authored and other. Agent-authored means the **Hive** and **Claude Code (CI)** sources of the
[AI audit trail](#ai-audit-trail); `scripts/lib/pr-source.jq` holds that one definition, so the two reports agree. A
falling agent acceptance rate is the signal to revisit agent instructions, prompts or skills.

Run it with a different window from the Actions tab (**PR metrics → Run workflow → days**), or locally with an
authenticated `gh`:

```sh
since="$(date -u -d '28 days ago' +%Y-%m-%d)"
gh pr list -R Tim-van-Oudheusden/Dailies --base main --state closed --limit 1000 --search "closed:>=${since}" \
  --json number,mergedAt,headRefName,author,body | scripts/pr-metrics.sh --since "$since" --days 28
```

## AI audit trail

A record of what reached `main` and who was behind it. Each PR merged in the window (default 7 days) is attributed to
one source, checked in this order:

- **Hive**: the PR body has a Hive signature line, `-- hive: agent=<name> … model=<model> …` (PRs merged before
  2026-11-20 used an em-dash, `— hive: …`, and contributor runs signed `— omp (Claude Code), model=<model>`), from
  which the agent and model are taken (contributor runs, such as the maintainer's local agent, sign without `agent=`,
  shown as `—`), or the PR is authored by the `hive-worker-bee` GitHub App (formerly `hive-forge-app`).
- **Claude Code (CI)**: head branch `claude/*`.
- **Dependabot**: head branch `dependabot/*`.
- **Other**: anything else, such as the maintainer's own PRs or the data PRs `github-actions` opens
  ([`multi-agent.md`](../multi-agent.md)).

The report counts merges per source and per merging account (a merge with no recorded merger is listed last as
unknown), then lists every merge oldest first with its source, agent, model, author, merger, branch and title. The
weekly run covers the past 7 days, so consecutive runs leave no gap. The `ai-audit` artifact keeps the report and the
raw `gh pr list` output for 90 days.

Run it with a different window from the Actions tab (**AI audit trail → Run workflow → days**), or locally with an
authenticated `gh`:

```sh
since="$(date -u -d '7 days ago' +%Y-%m-%d)"
gh pr list -R Tim-van-Oudheusden/Dailies --base main --state merged --limit 1000 --search "merged:>=${since}" \
  --json number,title,author,headRefName,mergedAt,mergedBy,body | scripts/ai-audit-report.sh --since "$since"
```

## Strategy report

The strategic dashboard: where the project is heading rather than how one change fared. Four tables:

- **Flow:** issues opened and closed and PRs merged in the reporting window (default 28 days), the net change in the
  backlog, and how many issues are open now. A backlog that grows week on week is outrunning the agents working it.
- **Backlog by stage:** open issues per `stage/*` label, the pipeline Hive moves issues through
  ([`docs/multi-agent.md`](../multi-agent.md)), in pipeline order; open issues with no stage label are counted last.
  Issues piling up in one stage show where work stalls.
- **Backlog by milestone:** open issues per `milestone::M*` label, in milestone order; open issues with no milestone
  label are counted last. Work piling up in an early milestone is what delays the later releases.
- **ACMM progress:** per maturity level, the `acmm` issues the Hive ACMM evaluation filed
  (`[ACMM L<level>] Add <criterion>`, with or without a `[dashboard]` prefix), closed and still open, naming the open
  ones. It counts only the gaps the evaluation filed, not every criterion of a level.

`scripts/strategy-report.sh` computes them from the JSON of `gh issue list` and `gh pr list`. The `Strategy report`
workflow publishes the tables to its job summary every Monday at 06:17 UTC; **Strategy report → Run workflow → days**
runs it with another window. To reproduce it locally with an authenticated `gh`:

```sh
since="$(date -u -d '28 days ago' +%Y-%m-%d)"
gh issue list -R Tim-van-Oudheusden/Dailies --state all --limit 10000 \
  --json number,title,state,labels,createdAt,closedAt > issues.json
gh pr list -R Tim-van-Oudheusden/Dailies --base main --state merged --limit 1000 --search "merged:>=${since}" \
  --json mergedAt > prs.json
scripts/strategy-report.sh --since "$since" --issues issues.json --prs prs.json
```

## Nightly compliance

Checks that can go stale without a code change, run every night so drift shows up before the next PR trips over it:
Dependabot alerts, advisories in the CI tools, the GNOME runtime's end of life, the ACMM self-check, a newer
`flatpak-external-data-checker` image than the pinned one, GitHub Pages serving data older than `main`, popularity
shelves that are about to expire, a `Dockerfile.sandbox` base image that quay.io no longer serves, and on Sundays the
liveness of every game link. The checks and when each fails are listed in
[`docs/testing.md`](../testing.md#nightly-compliance). A failing check also opens, or updates, the one
`ci: nightly compliance: N failing checks` issue, and the first passing run closes it
([`docs/testing.md`](../testing.md#the-nightly-compliance-issue)).

```sh
scripts/nightly-compliance.sh > nightly-compliance.md
```

## Risk tier

Classifies each PR as low, medium, or high risk from its changed paths; the highest tier of any file wins.
Informational only; it never fails the run. The path rules live in `.github/risk-assessment.yml`; tiers and the
review each expects are defined in [`docs/risk-tiers.md`](../risk-tiers.md).

```sh
git diff -z --name-only --no-renames origin/main...HEAD | scripts/tier-classify.sh -z
```

`--no-renames` lists a file moved out of a high-risk path under its old path too, as `tier-classifier.yml` does;
without it, the move reads as a change to its new path only.

## Popularity report

How well the weekly [`popularity.yml`](../../.github/workflows/popularity.yml) pipeline runs without the maintainer:

- **Run success rate:** finished runs that succeeded, of all finished runs (cancelled and skipped runs excluded). A
  failure published nothing, so last week's shelves stayed.
- **Stale weeks:** files whose `generated_at` came after the previous file's `valid_until`, i.e. the shelves had
  already expired (the app showed "as of") when the next run produced new ones.
- **Merged unchanged vs edited:** merged `data/popularity` pull requests with only the workflow's single commit, vs
  ones the maintainer pushed to before merging (a branch update counts as an edit too). A rising edit count means the
  computed shelves need a method change or a `data/v1/domain_weights.json` change instead of hand fixes.

`scripts/popularity-report.sh` computes all three from three files and prints a Markdown table. The `Popularity report`
job of [`pr-metrics.yml`](../../.github/workflows/pr-metrics.yml) collects the files and publishes the table to its job
summary every Monday at 06:17 UTC, two hours after `popularity.yml`; **PR metrics → Run workflow** runs it on demand.
To reproduce it locally, collect the files with an authenticated `gh` in a clone of `main`:

```sh
gh run list -R Tim-van-Oudheusden/Dailies --workflow popularity.yml --limit 100 --json conclusion > runs.json
gh pr list -R Tim-van-Oudheusden/Dailies --state merged --head data/popularity --limit 49 --json commits > prs.json
git log --reverse --format=%H -- data/v1/popularity.json | while read -r commit; do
  git show "$commit:data/v1/popularity.json" | jq -r '[.generated_at, .valid_until] | @tsv'
done > weeks.tsv
scripts/popularity-report.sh --runs runs.json --prs prs.json --weeks weeks.tsv
```

The stale-week check compares the timestamps as text, which is correct only for the `YYYY-MM-DDTHH:MM:SSZ` form
`compute.py` writes, so the script fails on any other form rather than miscounting a hand-edited file.

`--limit 49` is the most pull requests GitHub's GraphQL node limit allows with their commits, about a year of weeks.
When a week went wrong, the [popularity runbook](../runbooks/popularity.md) says what to do.
