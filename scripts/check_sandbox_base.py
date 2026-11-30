#!/usr/bin/env python3
"""Check that quay.io still serves the gnome-build-meta digest Dockerfile.sandbox pins.

Dockerfile.sandbox builds the agent sandbox `FROM quay.io/gnome_infrastructure/gnome-build-meta:<tag>@sha256:…`.
GNOME pushes that tag every week or two, and some days later quay.io drops the digest it moved away from: from then on
`podman build` fails with "manifest unknown" (#582). Nothing in CI builds the image, so scripts/nightly-compliance.sh
runs this each night and the row fails the first night the pin is gone. The script asks quay.io anonymously (a HEAD of
manifests/<digest>, which needs no token) and, when the pin is gone, reads the tag's current digest so the report says
what to pin. The standard library is enough.

Usage:
    python3 -I scripts/check_sandbox_base.py [--dockerfile FILE]

Exits 0 while quay.io serves the pinned digest, 1 once it answers 404 for it, and 2 when the Dockerfile holds no single
pin or quay.io answered anything else.
"""

import argparse
import http.client
import re
import sys
import urllib.parse
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

REPOSITORY = "gnome_infrastructure/gnome-build-meta"
DOCKERFILE = Path(__file__).resolve().parents[1] / "Dockerfile.sandbox"
MANIFESTS_URL = f"https://quay.io/v2/{REPOSITORY}/manifests/"
# The pin is a single-arch OCI image; quay.io answers 404 to a HEAD whose Accept leaves out the manifest's type.
ACCEPT = (
    "application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json, "
    "application/vnd.oci.image.manifest.v1+json, application/vnd.docker.distribution.manifest.v2+json"
)
DIGEST = r"sha256:[0-9a-f]{64}"
PIN = re.compile(rf"^FROM quay\.io/{re.escape(REPOSITORY)}:([\w.-]+)@({DIGEST})\s*$", re.MULTILINE)
TIMEOUT = 30

# (url, headers) -> (status, response headers) of a HEAD request. Raises OSError when no answer arrives.
Head = Callable[[str, dict[str, str]], tuple[int, Mapping[str, str]]]


class PinError(Exception):
    """The Dockerfile does not pin the base image exactly once; the message says why."""


def https_head(url: str, headers: dict[str, str]) -> tuple[int, Mapping[str, str]]:
    """Send one HTTPS HEAD request and return its status and headers, whatever the status; the default Head."""
    parts = urllib.parse.urlsplit(url)
    connection = http.client.HTTPSConnection(parts.netloc, timeout=TIMEOUT)
    try:
        connection.request("HEAD", parts.path, headers=headers)
        response = connection.getresponse()
        response.read()
    except http.client.HTTPException as error:
        msg = f"HEAD {url}: {error!r}"
        raise OSError(msg) from error
    finally:
        connection.close()
    return response.status, dict(response.getheaders())


def pinned_base(dockerfile: str) -> tuple[str, str]:
    """The tag and the sha256 digest of the one gnome-build-meta FROM line."""
    pins = PIN.findall(dockerfile)
    if len(pins) != 1:
        msg = f"expected one FROM quay.io/{REPOSITORY}:<tag>@sha256 line, found {len(pins)}"
        raise PinError(msg)
    return pins[0]


def current_digest(head: Head, tag: str) -> str:
    """The digest quay.io serves for `tag` now. Raises OSError when it cannot be read."""
    url = MANIFESTS_URL + tag
    status, headers = head(url, {"Accept": ACCEPT})
    if status != http.HTTPStatus.OK:
        msg = f"HTTP {status}"
        raise OSError(msg)
    digest = next((value for key, value in headers.items() if key.lower() == "docker-content-digest"), "")
    if not re.fullmatch(DIGEST, digest):
        msg = f"Docker-Content-Digest {digest!r} is not a sha256 digest"
        raise OSError(msg)
    return digest


def main(argv: Sequence[str] | None = None, head: Head = https_head) -> int:
    """Check the pinned base image on quay.io; return the exit code."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dockerfile", type=Path, default=DOCKERFILE, help="the Dockerfile that pins the image")
    args = parser.parse_args(argv)
    try:
        tag, pinned = pinned_base(args.dockerfile.read_text(encoding="utf-8"))
    except (OSError, PinError) as error:
        sys.stderr.write(f"check_sandbox_base: could not read the pin from {args.dockerfile}: {error}\n")
        return 2
    image = f"gnome-build-meta:{tag}@{pinned}"
    url = MANIFESTS_URL + pinned
    try:
        status, _ = head(url, {"Accept": ACCEPT})
    except OSError as error:
        sys.stderr.write(f"check_sandbox_base: could not read quay.io: {error}\n")
        return 2
    if status == http.HTTPStatus.OK:
        sys.stdout.write(f"Dockerfile.sandbox: quay.io serves the pinned {image}\n")
        return 0
    if status != http.HTTPStatus.NOT_FOUND:
        sys.stderr.write(f"check_sandbox_base: could not read quay.io: HEAD {url}: HTTP {status}\n")
        return 2
    sys.stdout.write(f"Dockerfile.sandbox: quay.io no longer serves the pinned {image}, so the sandbox cannot build.\n")
    try:
        digest = current_digest(head, tag)
    except OSError as error:
        sys.stdout.write(f"It could not read the current {tag} digest: {error}. Pin it by hand (CONTRIBUTING.md).\n")
        return 1
    sys.stdout.write(f"Pin the tag's current digest and update the `{tag} as of <date>` comment above it:\n")
    sys.stdout.write(f"FROM quay.io/{REPOSITORY}:{tag}@{digest}\n")
    return 1


if __name__ == "__main__":
    sys.exit(main())
