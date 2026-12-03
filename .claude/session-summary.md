# Session summary

Hand-off notes for agent work in this repository, so the next session starts from where the last one stopped instead
of cold (AGENTS.md "Session Completion" step 7). Keep it short: overwrite the "Latest session" section at the end of
each session, in the issue's own commit; durable lessons belong in `.claude/memory/corrections.tsv` or
`docs/reflections/`, not here.

Format: date, issue/PR worked, outcome, open follow-ups, gotchas for next time.

## Latest session

2026-12-03. #600 on `ci/600-sandbox-digest` (nightly compliance: quay.io no longer served the pinned
`gnome-build-meta:sdk-51` digest `a18be142…`).

- **Outcome:** `Dockerfile.sandbox` re-pinned to `sha256:8618cd74…` (sdk-51 as of 2026-12-03), verified against the
  quay.io tag API.
- **Open follow-ups:** expect the row to fail again within days to weeks; re-pin by hand from the report each time.

