#!/usr/bin/env python3
"""Check that the checkout's popularity.json has at least MIN_LEFT before its valid_until.

`valid_until` is `generated_at` plus 10 days. Once it passes, every installed app shows the Popular and Trending shelves
"as of" their week (Popularity.is_stale in dailies/core/popularity.py). The weekly run (popularity.yml, Mondays 04:17
UTC) replaces the file before that, unless it failed closed, failed a check or its pull request never merged, and
nothing else tells the maintainer (#570). scripts/nightly-compliance.sh runs this each night on main, so that case
fails a row and opens the nightly compliance issue.

The nightly run (03:23 UTC) comes before the Monday run, so on a normal week it sees at least 3 days left: 10 days of
validity less the 7 days since the last Monday run. Less than MIN_LEFT means a Monday was missed; the row then fails on
the Wednesday nightly run, about a day before users see "as of", and never on a normal week. The Pages copy is
compared with this one by scripts/check_pages.py. The standard library is enough.

Usage:
    python3 -I scripts/check_popularity.py [--repo DIR]

Exits 0 when at least MIN_LEFT is left, 1 when less is left or the week has expired, and 2 when the file cannot be
read or its `week` or `valid_until` is malformed.
"""

import argparse
import datetime as dt
import json
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

PATH = "data/v1/popularity.json"
MIN_LEFT = dt.timedelta(days=2)
RUNBOOK = "docs/runbooks/popularity.md"

Clock = Callable[[], dt.datetime]


def span_text(span: dt.timedelta) -> str:
    """`span` in whole days, or hours or minutes under a day, rounded down."""
    if span.days:
        return f"{span.days} day{'s' * (span.days != 1)}"
    hours, minutes = span.seconds // 3600, span.seconds // 60
    if hours:
        return f"{hours} hour{'s' * (hours != 1)}"
    return f"{minutes} minute{'s' * (minutes != 1)}"


def read_week(path: Path) -> tuple[str, str, dt.datetime] | str:
    """Return the file's `week` and its `valid_until` as written and parsed, or why they cannot be read.

    Raises OSError when the file cannot be read.
    """
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:  # json.JSONDecodeError and UnicodeDecodeError are ValueErrors
        return f"not JSON: {error}"
    if not isinstance(document, dict):
        return "the top level is not an object"
    week, valid_until = document.get("week"), document.get("valid_until")
    if not isinstance(week, str) or not isinstance(valid_until, str):
        return "`week` or `valid_until` is missing or not a string"
    try:
        parsed = dt.datetime.fromisoformat(valid_until)
    except ValueError:
        return f"`valid_until` {valid_until!r} is not a timestamp"
    if parsed.utcoffset() is None:
        return f"`valid_until` {valid_until!r} has no UTC offset"
    return week, valid_until, parsed


def main(argv: Sequence[str] | None = None, now: Clock = lambda: dt.datetime.now(dt.UTC)) -> int:
    """Check the time left before the checkout's popularity.json expires; return the exit code."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1], help="the checkout")
    args = parser.parse_args(argv)
    try:
        read = read_week(args.repo / PATH)
    except OSError as error:
        sys.stderr.write(f"check_popularity: could not read {PATH}: {error}\n")
        return 2
    if isinstance(read, str):
        sys.stderr.write(f"check_popularity: {PATH} is malformed: {read}\n")
        return 2
    week, valid_until, expiry = read
    left = expiry - now()
    if left >= MIN_LEFT:
        sys.stdout.write(f"popularity.json: week {week} is valid until {valid_until} ({span_text(left)} left)\n")
        return 0
    if left > dt.timedelta(0):
        sys.stdout.write(f"popularity.json: week {week} expires at {valid_until} (in {span_text(left)})")
        sys.stdout.write('; after that the app shows its shelves "as of" the week.\n')
    else:
        sys.stdout.write(f"popularity.json: week {week} expired at {valid_until} ({span_text(-left)} ago)")
        sys.stdout.write('; the app shows its shelves "as of" the week.\n')
    sys.stdout.write(f"No newer week has merged into main; see {RUNBOOK}.\n")
    return 1


if __name__ == "__main__":
    sys.exit(main())
