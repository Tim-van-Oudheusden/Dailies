import datetime as dt
import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check_popularity.py"
# A Monday's nightly run, before that Monday's popularity run.
NOW = dt.datetime(2026, 11, 30, 3, 23, tzinfo=dt.UTC)


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_popularity", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cp = load_script()


def checkout(tmp_path: Path, document: object) -> Path:
    data = tmp_path / "data" / "v1"
    data.mkdir(parents=True)
    text = document if isinstance(document, str) else json.dumps(document)
    (data / "popularity.json").write_text(text, encoding="utf-8")
    return tmp_path


def week(valid_until: str) -> dict[str, object]:
    return {"week": "2026-W48", "generated_at": "2026-11-23T04:17:00Z", "valid_until": valid_until}


def check(tmp_path: Path, document: object, now: dt.datetime = NOW) -> int:
    return cp.main(["--repo", str(checkout(tmp_path, document))], now=lambda: now)


def test_a_normal_week_passes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # The shortest time left a normal week shows the nightly run: last Monday's file, before this Monday's run.
    assert check(tmp_path, week("2026-12-03T04:17:00Z")) == 0
    assert "popularity.json: week 2026-W48 is valid until 2026-12-03T04:17:00Z (3 days left)" in capsys.readouterr().out


def test_less_than_two_days_left_fails_with_the_runbook(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # The Wednesday after a missed Monday.
    assert check(tmp_path, week("2026-12-03T04:17:00Z"), now=NOW + dt.timedelta(days=2)) == 1
    out = capsys.readouterr().out
    assert "popularity.json: week 2026-W48 expires at 2026-12-03T04:17:00Z (in 1 day)" in out
    assert 'after that the app shows its shelves "as of" the week' in out
    assert "docs/runbooks/popularity.md" in out


def test_two_days_left_still_passes(tmp_path: Path) -> None:
    assert check(tmp_path, week("2026-12-02T03:23:00Z")) == 0


def test_an_expired_week_fails(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert check(tmp_path, week("2026-11-27T04:17:00Z")) == 1
    out = capsys.readouterr().out
    assert "popularity.json: week 2026-W48 expired at 2026-11-27T04:17:00Z (2 days ago)" in out
    assert '"as of"' in out
    assert "docs/runbooks/popularity.md" in out


def test_hours_are_shown_under_a_day(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert check(tmp_path, week("2026-11-30T08:23:00Z")) == 1
    assert "(in 5 hours)" in capsys.readouterr().out


def test_minutes_are_shown_under_an_hour(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert check(tmp_path, week("2026-11-30T03:24:00Z")) == 1
    assert "(in 1 minute)" in capsys.readouterr().out


def test_the_defaults_check_this_repository_against_the_clock_in_utc(tmp_path: Path) -> None:
    # nightly-compliance.sh runs the script with no arguments, so --repo and the clock come from the defaults.
    document = json.loads((ROOT / cp.PATH).read_text(encoding="utf-8"))
    expiry = dt.datetime.fromisoformat(document["valid_until"])
    assert cp.main([], now=lambda: expiry - dt.timedelta(days=3)) == 0

    # valid_until carries an offset, so the default clock must too, or the subtraction raises.
    now = dt.datetime.now(dt.UTC)
    assert cp.main(["--repo", str(checkout(tmp_path / "valid", week((now + dt.timedelta(days=10)).isoformat())))]) == 0
    assert cp.main(["--repo", str(checkout(tmp_path / "expired", week((now - dt.timedelta(days=1)).isoformat())))]) == 1


def test_a_file_that_is_not_utf_8_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    data = tmp_path / "data" / "v1"
    data.mkdir(parents=True)
    (data / "popularity.json").write_bytes(b'{"week": "2026-W48\xff"}')
    assert cp.main(["--repo", str(tmp_path)], now=lambda: NOW) == 2
    assert "check_popularity: data/v1/popularity.json is malformed: not JSON" in capsys.readouterr().err


def test_a_missing_file_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert cp.main(["--repo", str(tmp_path)], now=lambda: NOW) == 2
    assert "check_popularity: could not read data/v1/popularity.json" in capsys.readouterr().err


@pytest.mark.parametrize(
    "document",
    [
        "{not json",
        [],
        {"week": "2026-W48"},
        week("next Thursday"),
        week("2026-12-03T04:17:00"),
        {**week("2026-12-03T04:17:00Z"), "week": 48},
        week(None),  # type: ignore[arg-type]
    ],
)
def test_a_malformed_file_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str], document: object) -> None:
    assert check(tmp_path, document) == 2
    assert "check_popularity: data/v1/popularity.json" in capsys.readouterr().err
