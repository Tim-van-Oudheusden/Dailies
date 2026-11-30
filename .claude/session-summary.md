# Session summary

Hand-off notes for agent work in this repository, so the next session starts from where the last one stopped instead
of cold (AGENTS.md "Session Completion" step 7). Keep it short: overwrite the "Latest session" section at the end of
each session, in the issue's own commit; durable lessons belong in `.claude/memory/corrections.tsv` or
`docs/reflections/`, not here.

Format: date, issue/PR worked, outcome, open follow-ups, gotchas for next time.

## Latest session

2026-11-30. #576 on `chore/576-release-0.3.4` (cut 0.3.4 so the #557 log warnings the README describes ship, and so
FlatPark's automatic re-pin runs for the first time). Also merged #575 and brought #567 up to date with `main`.

- **Outcome:** `meson.build` and the metainfo say 0.3.4 (one release note for #557); the screenshot URLs moved to
  v0.3.3. Release steps as for 0.3.3: this PR, then `build(flatpak): pin release manifest to 0.3.4` pinning this PR's
  merge commit, then tag `v0.3.4` on the pin PR's merge commit, with nothing merged in between.
- **Open follow-ups:** within a day of the tag, check that FlatPark shows 0.3.4
  (`flatpak remote-info flatpark io.github.tim_van_oudheusden.Dailies`); if not, its re-pin failed.
- **Gotchas:**
  - #567's only conflict was this file; the merge kept `main`'s hand-off.
