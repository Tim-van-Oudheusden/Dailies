# Session summary

Hand-off notes for agent work in this repository, so the next session starts from where the last one stopped instead
of cold (AGENTS.md "Session Completion" step 7). Keep it short: overwrite the "Latest session" section at the end of
each session, in the issue's own commit; durable lessons belong in `.claude/memory/corrections.tsv` or
`docs/reflections/`, not here.

Format: date, issue/PR worked, outcome, open follow-ups, gotchas for next time.

## Latest session

2026-11-30. #582 on `fix/582-sandbox-base-digest` (the agent sandbox no longer built: quay.io had dropped the pinned
`gnome-build-meta:sdk-51` digest).

- **Outcome:** `Dockerfile.sandbox` pins `sha256:a18be142…` (sdk-51 since 2026-11-21); new nightly compliance row
  "Agent sandbox base image on quay.io" (`scripts/check_sandbox_base.py`) fails once quay.io answers 404 for the pin
  and prints the tag's current digest.
- **Open follow-ups:** expect the row to fail within a few weeks: the tag moved to a new digest 7 times from 10-25 to
  11-21, and the 11-21 predecessor (`dc388c84…`) was already 404 on 11-30. Re-pin by hand from the report each time.
- **Gotchas:**
  - No podman or skopeo on the agent host; quay.io answers an anonymous `HEAD /v2/<repo>/manifests/<ref>` with no
    token, and its tag history is at `quay.io/api/v1/repository/<repo>/tag/?specificTag=<tag>&onlyActiveTags=false`.
