import http.client
import importlib.util
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check_sandbox_base.py"
PINNED = "sha256:" + "a" * 64
CURRENT = "sha256:" + "b" * 64
MANIFESTS = "https://quay.io/v2/gnome_infrastructure/gnome-build-meta/manifests/"
DOCKERFILE = f"""# sdk-51 as of 2026-11-30.
FROM quay.io/gnome_infrastructure/gnome-build-meta:sdk-51@{PINNED}

RUN true
"""


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("check_sandbox_base", SCRIPT)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


csb = load_script()


class FakeQuay:
    """Answers a HEAD of manifests/<reference> from `answers` (status, Docker-Content-Digest), or raises `fail`."""

    def __init__(self, answers: Mapping[str, tuple[int, str]], fail: OSError | None = None) -> None:
        self.answers = answers
        self.fail = fail
        self.requests: list[tuple[str, dict[str, str]]] = []

    def __call__(self, url: str, headers: dict[str, str]) -> tuple[int, Mapping[str, str]]:
        self.requests.append((url, headers))
        if self.fail is not None:
            raise self.fail
        assert url.startswith(MANIFESTS), url
        status, digest = self.answers.get(url.removeprefix(MANIFESTS), (404, ""))
        return status, {"Docker-Content-Digest": digest} if digest else {}


def check(tmp_path: Path, quay: FakeQuay, text: str = DOCKERFILE) -> int:
    dockerfile = tmp_path / "Dockerfile.sandbox"
    dockerfile.write_text(text, encoding="utf-8")
    return csb.main(["--dockerfile", str(dockerfile)], head=quay)


def test_a_pin_quay_still_serves_passes(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    quay = FakeQuay({PINNED: (200, PINNED)})
    assert check(tmp_path, quay) == 0
    assert f"quay.io serves the pinned gnome-build-meta:sdk-51@{PINNED}" in capsys.readouterr().out
    # The pinned manifest is a single-arch OCI image; quay.io answers 404 to a HEAD that does not accept its type.
    url, headers = quay.requests[0]
    assert url == MANIFESTS + PINNED
    assert "application/vnd.oci.image.manifest.v1+json" in headers["Accept"]


def test_a_pin_quay_dropped_fails_with_the_tags_current_digest(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # #582: quay.io drops a digest some days after the tag moves on, and `podman build` then fails.
    assert check(tmp_path, FakeQuay({"sdk-51": (200, CURRENT)})) == 1
    out = capsys.readouterr().out
    assert f"quay.io no longer serves the pinned gnome-build-meta:sdk-51@{PINNED}" in out
    assert f"FROM quay.io/gnome_infrastructure/gnome-build-meta:sdk-51@{CURRENT}" in out
    assert "`sdk-51 as of <date>`" in out


def test_the_tag_comes_from_the_from_line(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # A runtime bump changes the tag in Dockerfile.sandbox only.
    quay = FakeQuay({"sdk-52": (200, CURRENT)})
    assert check(tmp_path, quay, DOCKERFILE.replace("sdk-51", "sdk-52")) == 1
    assert quay.requests[1][0] == MANIFESTS + "sdk-52"
    assert f"gnome-build-meta:sdk-52@{CURRENT}" in capsys.readouterr().out


def test_the_tags_digest_is_read_with_the_oci_types_accepted(tmp_path: Path) -> None:
    # Asked without them, quay.io answers a HEAD of the tag with a converted schema-1 manifest and its digest
    # (sdk-51 on 2026-12-01: sha256:e721d788… instead of the image's sha256:a18be142…), which the report would then
    # offer as the pin.
    quay = FakeQuay({"sdk-51": (200, CURRENT)})
    assert check(tmp_path, quay) == 1
    url, headers = quay.requests[1]
    assert url == MANIFESTS + "sdk-51"
    assert "application/vnd.oci.image.manifest.v1+json" in headers["Accept"]


def test_a_dropped_pin_still_fails_when_the_tag_cannot_be_read(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert check(tmp_path, FakeQuay({"sdk-51": (503, "")})) == 1
    out = capsys.readouterr().out
    assert "quay.io no longer serves the pinned" in out
    assert "could not read the current sdk-51 digest: HTTP 503" in out


def test_a_tag_answer_that_is_not_a_sha256_digest_is_not_offered_as_the_pin(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert check(tmp_path, FakeQuay({"sdk-51": (200, "sha256:nope")})) == 1
    out = capsys.readouterr().out
    assert "FROM " not in out
    assert "'sha256:nope' is not a sha256 digest" in out


@pytest.mark.parametrize("status", [401, 429, 500])
def test_any_other_answer_for_the_pin_is_an_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], status: int
) -> None:
    assert check(tmp_path, FakeQuay({PINNED: (status, "")})) == 2
    assert f"check_sandbox_base: could not read quay.io: HEAD {MANIFESTS}{PINNED}: HTTP {status}" in (
        capsys.readouterr().err
    )


def test_an_unreachable_quay_is_an_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert check(tmp_path, FakeQuay({}, fail=OSError("timed out"))) == 2
    assert "check_sandbox_base: could not read quay.io: timed out" in capsys.readouterr().err


@pytest.mark.parametrize(
    "text",
    [
        "FROM quay.io/gnome_infrastructure/gnome-build-meta:sdk-51\n",
        DOCKERFILE + DOCKERFILE,
        DOCKERFILE.replace(PINNED, "sha256:abc"),
    ],
)
def test_a_dockerfile_without_exactly_one_pin_is_an_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], text: str
) -> None:
    quay = FakeQuay({})
    assert check(tmp_path, quay, text) == 2
    assert "check_sandbox_base: could not read the pin from" in capsys.readouterr().err
    assert quay.requests == []


def test_a_missing_dockerfile_is_an_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert csb.main(["--dockerfile", str(tmp_path / "missing")], head=FakeQuay({})) == 2
    assert "check_sandbox_base: could not read the pin from" in capsys.readouterr().err


def test_the_default_dockerfile_is_the_repositorys(capsys: pytest.CaptureFixture[str]) -> None:
    # nightly-compliance.sh runs the script with no arguments.
    quay = FakeQuay({})
    tag, digest = csb.pinned_base((ROOT / "Dockerfile.sandbox").read_text(encoding="utf-8"))
    quay.answers = {digest: (200, digest)}
    assert csb.main([], head=quay) == 0
    assert f"gnome-build-meta:{tag}@{digest}" in capsys.readouterr().out


class FakeConnection:
    """Replaces http.client.HTTPSConnection: answers `status` with `headers`, or raises `fail`; records the request."""

    def __init__(self, status: int, headers: list[tuple[str, str]], fail: Exception | None = None) -> None:
        self.status, self.headers, self.fail = status, headers, fail
        self.made: list[tuple[str, int]] = []
        self.sent: list[tuple[str, str, dict[str, str]]] = []
        self.closed = False

    def __call__(self, host: str, timeout: int) -> "FakeConnection":
        self.made.append((host, timeout))
        return self

    def request(self, method: str, path: str, headers: dict[str, str]) -> None:
        self.sent.append((method, path, headers))
        if self.fail is not None:
            raise self.fail

    def getresponse(self) -> "FakeConnection":
        return self

    def read(self) -> bytes:
        return b""

    def getheaders(self) -> list[tuple[str, str]]:
        return self.headers

    def close(self) -> None:
        self.closed = True


def test_https_head_returns_the_status_and_headers_of_any_answer(monkeypatch: pytest.MonkeyPatch) -> None:
    connection = FakeConnection(404, [("Content-Type", "application/json")])
    monkeypatch.setattr(csb.http.client, "HTTPSConnection", connection)
    status, headers = csb.https_head(MANIFESTS + PINNED, {"Accept": "x"})
    assert (status, headers) == (404, {"Content-Type": "application/json"})
    assert connection.made == [("quay.io", csb.TIMEOUT)]
    assert connection.sent == [
        ("HEAD", "/v2/gnome_infrastructure/gnome-build-meta/manifests/" + PINNED, {"Accept": "x"})
    ]
    assert connection.closed


def test_https_head_raises_oserror_when_the_connection_breaks(monkeypatch: pytest.MonkeyPatch) -> None:
    connection = FakeConnection(200, [], fail=http.client.RemoteDisconnected("gone"))
    monkeypatch.setattr(csb.http.client, "HTTPSConnection", connection)
    with pytest.raises(OSError, match="RemoteDisconnected"):
        csb.https_head(MANIFESTS + PINNED, {})
    assert connection.closed
