#!/usr/bin/env python3
"""Check whether a local Docker image is up to date with Docker Hub."""

import argparse
import json
import re
import subprocess
import sys
import urllib.error
import urllib.request
from typing import Optional, Tuple

DEFAULT_IMAGE = "jderobot/robotics-backend:latest"
AUTH_URL = (
    "https://auth.docker.io/token?service=registry.docker.io&scope=repository:{repo}:pull"
)
MANIFEST_URL = "https://registry-1.docker.io/v2/{repo}/manifests/{tag}"
TAGS_URL = "https://hub.docker.com/v2/repositories/{repo}/tags?page_size=25"
MANIFEST_ACCEPT = ", ".join(
    [
        "application/vnd.docker.distribution.manifest.list.v2+json",
        "application/vnd.oci.image.index.v1+json",
        "application/vnd.docker.distribution.manifest.v2+json",
        "application/vnd.oci.image.manifest.v1+json",
    ]
)
SEMVER_RE = re.compile(r"^v?(\d+)\.(\d+)\.(\d+)$")


def parse_image_ref(image: str) -> Tuple[str, str]:
    """Split a Docker image reference into (repository, tag)."""
    if ":" in image.rsplit("/", 1)[-1]:
        repo, tag = image.rsplit(":", 1)
        return repo, tag
    return image, "latest"


def get_dockerhub_token(repo: str, timeout: int = 10) -> str:
    """Fetch a read-only bearer token from Docker Hub auth service."""
    req = urllib.request.Request(AUTH_URL.format(repo=repo))
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    token = data.get("token")
    if not token:
        raise RuntimeError("Docker Hub auth response did not include a token")
    return token


def get_remote_digest(repo: str, tag: str, token: str, timeout: int = 10) -> str:
    """Query Docker Registry v2 for the remote manifest digest of repo:tag."""
    req = urllib.request.Request(
        MANIFEST_URL.format(repo=repo, tag=tag),
        method="HEAD",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": MANIFEST_ACCEPT,
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        digest = resp.headers.get("Docker-Content-Digest")
    if not digest:
        raise RuntimeError(f"Missing Docker-Content-Digest header for {repo}:{tag}")
    return digest


def get_local_digests(image: str) -> list[str]:
    """Return sha256 repo digests stored locally for the given Docker image."""
    proc = subprocess.run(
        ["docker", "image", "inspect", "--format", "{{json .RepoDigests}}", image],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or f"Local image '{image}' not found")
    raw = json.loads(proc.stdout.strip() or "[]")
    return [entry.split("@", 1)[1] for entry in raw if "@" in entry]


def get_newest_semver_tag(repo: str, timeout: int = 10) -> Optional[str]:
    """Return the highest semver tag published on Docker Hub for repo, if any."""
    req = urllib.request.Request(TAGS_URL.format(repo=repo))
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    best_version: Optional[Tuple[int, int, int]] = None
    best_tag: Optional[str] = None
    for item in data.get("results", []):
        name = item.get("name", "")
        match = SEMVER_RE.match(name)
        if not match:
            continue
        version = tuple(int(part) for part in match.groups())
        if best_version is None or version > best_version:
            best_version = version
            best_tag = name
    return best_tag


def check_image(image: str, check_latest_tag: bool = False) -> int:
    """Compare local Docker image digest against Docker Hub.

    Returns 0 if up to date, 1 if outdated, 2 on error or missing local image.
    """
    repo, tag = parse_image_ref(image)
    try:
        token = get_dockerhub_token(repo)
        remote_digest = get_remote_digest(repo, tag, token)
    except (urllib.error.URLError, RuntimeError, ValueError) as exc:
        print(f"Error querying remote image {repo}:{tag}: {exc}", file=sys.stderr)
        return 2

    if check_latest_tag and tag == "latest":
        try:
            newest = get_newest_semver_tag(repo)
            if newest:
                newest_digest = get_remote_digest(repo, newest, token)
                if newest_digest != remote_digest:
                    print(
                        f"Warning: remote '{repo}:latest' ({remote_digest}) differs from newest version tag '{newest}' ({newest_digest})."
                    )
        except (urllib.error.URLError, RuntimeError, ValueError):
            pass

    try:
        local_digests = get_local_digests(image)
    except (FileNotFoundError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"Local image check failed for '{image}': {exc}", file=sys.stderr)
        print(f"Remote digest for {repo}:{tag} is {remote_digest}. Run: docker pull {image}")
        return 2

    if remote_digest in local_digests:
        print(f"Image '{image}' is up to date ({remote_digest}).")
        return 0

    print(
        f"Image '{image}' is outdated.\n"
        f"  Local digest(s): {', '.join(local_digests) or 'none'}\n"
        f"  Remote digest:   {remote_digest}\n"
        f"Run 'docker pull {image}' to update."
    )
    return 1


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Check if a local Docker image is up to date with Docker Hub."
    )
    parser.add_argument(
        "image",
        nargs="?",
        default=DEFAULT_IMAGE,
        help=f"Docker image reference to check (default: {DEFAULT_IMAGE})",
    )
    parser.add_argument(
        "--check-latest-tag",
        action="store_true",
        help="Also verify whether the remote 'latest' tag matches the newest semver tag on Docker Hub.",
    )
    args = parser.parse_args()
    return check_image(args.image, check_latest_tag=args.check_latest_tag)


if __name__ == "__main__":
    sys.exit(main())
