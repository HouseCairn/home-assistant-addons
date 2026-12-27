"""Keep the Housecairn app on the newest Housecairn release or beta (docs/decisions.md, D13).

Run by .github/workflows/app-update.yaml, and by the tests (tests/test_app_update.py).
Standard library only.

  app_update.py check [--releases-json FILE]
      Compare the newest published release of HouseCairn/housecairn (public API),
      a final release vX.Y.Z or a beta pre-release vX.Y.Z-beta.N, in SemVer order
      (drafts and other pre-releases are left out), with the tag in
      housecairn/Dockerfile. Prints a JSON object and, under GitHub Actions,
      writes the same keys to $GITHUB_OUTPUT. `--releases-json` reads the list of
      releases from a file instead of the API (tests, dry runs).
  app_update.py image-state <version> [--published-at TIME] [--runs-json FILE]
      Whether HouseCairn's image workflow has published the image of the tag
      v<version>: `ready` when its last run on that tag succeeded, `pending` while
      there is none or it is still running (a release is published before its
      image is built), an error when it failed, or when it is still pending six
      hours after the release's publication time. Writes `state` to $GITHUB_OUTPUT.
  app_update.py resolve <version>
      The digest of the multi-architecture index of
      ghcr.io/housecairn/housecairn:<version> (anonymous pull token), checked: the
      registry's digest is the SHA-256 of the index it sent, and the index holds
      linux/amd64 and linux/arm64. Prints the digest.
  app_update.py consistent
      Check that `version` in housecairn/config.yaml is the tag of the FROM line of
      housecairn/Dockerfile or, on a final release only, that tag followed by a
      fourth number (D4).
  app_update.py apply <version> <digest> <release url> [<release date>]
      Change, together (D4), the tag and digest in housecairn/Dockerfile, `version`
      in housecairn/config.yaml (back to the plain tag, whatever fourth number it
      had), and add the entry of the changelog that points to
      the release notes, headed with the release date (YYYY-MM-DD) when given.
      Entries already under "Unreleased" move under the new version.

  app_update.py verify <version> <digest>
      Check the signed build provenance of that digest with `gh attestation
      verify` (Sigstore): built by the image workflow of HouseCairn/housecairn, from
      the tag v<version>, on a GitHub-hosted runner. The same identity as in the
      main repository's docs/security/verify-image.md. Needs GH_TOKEN (any token:
      the attestations of a public repository are public).
  app_update.py schedule <owner/repo> [--workflow-json FILE]
      Fail when GitHub has disabled the scheduled run of app-update.yaml (it does
      so for a public repository without activity for 60 days, and the cron then
      stops without a word). Public API, no token needed. A workflow that is not on the
      default branch yet, or an API that does not answer, is not a failure.

The calls to api.github.com send GH_TOKEN when it is set (any token: the data is
public), so that a run is not refused by the anonymous rate limit of the runner's
address, shared with other jobs; ghcr.io gets its own anonymous pull token.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
DOCKERFILE = ROOT / "housecairn" / "Dockerfile"
CONFIG = ROOT / "housecairn" / "config.yaml"
CHANGELOG = ROOT / "housecairn" / "CHANGELOG.md"

APP_REPOSITORY = "HouseCairn/housecairn"
IMAGE = "ghcr.io/housecairn/housecairn"
REGISTRY = "ghcr.io"
IMAGE_PATH = "housecairn/housecairn"
API = "https://api.github.com/"
# Newest first, by creation date: the highest version is on this page. Not
# `releases/latest`, which never returns a pre-release.
RELEASES = f"{API}repos/{APP_REPOSITORY}/releases?per_page=100"
IMAGE_WORKFLOW = "image.yml"
IMAGE_RUNS = f"{API}repos/{APP_REPOSITORY}/actions/workflows/{IMAGE_WORKFLOW}/runs"
RELEASE_DATE = re.compile(r"^(?P<date>\d{4}-\d{2}-\d{2})T\d{2}:\d{2}:\d{2}Z$")
# The image workflow takes well under an hour (its publish job stops at 45 minutes).
PENDING_LIMIT = timedelta(hours=6)
PLATFORMS = ("linux/amd64", "linux/arm64")
INDEX_TYPES = (
    "application/vnd.oci.image.index.v1+json",
    "application/vnd.docker.distribution.manifest.list.v2+json",
)
TIMEOUT = 30

# The versions the app follows: those of the `beta` image tag of HouseCairn
# (its scripts/image_tags.py), a final release X.Y.Z or a beta pre-release
# X.Y.Z-beta.N. The image tag is the version itself, never the moving `beta`.
_NUMBER = r"(?:0|[1-9]\d*)"
VERSION = re.compile(rf"^({_NUMBER})\.({_NUMBER})\.({_NUMBER})(?:-beta\.({_NUMBER}))?$")
DIGEST = re.compile(r"^sha256:[0-9a-f]{64}$")
FROM_LINE = re.compile(
    rf"^FROM ghcr\.io/housecairn/housecairn:(?P<version>{_NUMBER}\.{_NUMBER}\.{_NUMBER}(?:-beta\.{_NUMBER})?)"
    r"@(?P<digest>sha256:[0-9a-f]{64})$",
    re.MULTILINE,
)
CONFIG_VERSION = re.compile(r'^version: "(?P<version>[^"]*)"$', re.MULTILINE)
MODULE_VERSION = re.compile(r"^(?P<tag>\d+\.\d+\.\d+)(\.(?P<n>[1-9]\d*))?$")
UNRELEASED = re.compile(r"^## Unreleased\n", re.MULTILINE)
FIRST_ENTRY = re.compile(r"^## ", re.MULTILINE)


class UpdateError(Exception):
    """Something that must stop the update; the message says what."""


def parse_version(text: str) -> tuple[int, int, int, int, int]:
    """The order of a version, SemVer's: 1.0.0-beta.2 < 1.0.0-beta.10 < 1.0.0 < 1.0.1-beta.1."""
    match = VERSION.fullmatch(text)
    if not match:
        raise UpdateError(f"{text!r} is not a version X.Y.Z or X.Y.Z-beta.N")
    major, minor, patch = (int(part) for part in match.groups()[:3])
    beta = match.group(4)
    # A final release comes after every pre-release of the same X.Y.Z.
    return (major, minor, patch, 0, int(beta)) if beta is not None else (major, minor, patch, 1, 0)


def is_prerelease(version: str) -> bool:
    return parse_version(version)[3] == 0


def module_version_matches(module_version: str, tag: str) -> bool:
    """D4: the app's version is the image tag, or the tag and a fourth number (1, 2...).

    No fourth number after a pre-release tag: AwesomeVersion, with which the
    Supervisor and Home Assistant's update entity compare versions, orders
    1.0.0-beta.2.1 neither after 1.0.0-beta.2 nor before 1.0.0-beta.3 (D4).
    """
    if module_version == tag:
        return True
    if VERSION.fullmatch(tag) and is_prerelease(tag):
        return False
    match = MODULE_VERSION.fullmatch(module_version)
    return bool(match) and match.group("tag") == tag


def consistent(dockerfile: Path = DOCKERFILE, config: Path = CONFIG) -> str:
    """The version of config.yaml against the tag of the Dockerfile (D4); returns it."""
    tag, _ = current(dockerfile)
    found = CONFIG_VERSION.findall(config.read_text(encoding="utf-8"))
    if len(found) != 1:
        raise UpdateError(f'{config}: expected one line version: "X.Y.Z"')
    if not module_version_matches(found[0], tag):
        if is_prerelease(tag):
            raise UpdateError(
                f"version {found[0]!r} of {config.name} is not the image tag {tag}: a pre-release "
                "takes no fourth number (docs/decisions.md, D4)"
            )
        raise UpdateError(
            f"version {found[0]!r} of {config.name} is neither the image tag {tag} "
            f"nor {tag}.<n> (docs/decisions.md, D4)"
        )
    return found[0]


def current(dockerfile: Path = DOCKERFILE) -> tuple[str, str]:
    """The version and digest the Dockerfile is built from."""
    matches = FROM_LINE.findall(dockerfile.read_text(encoding="utf-8"))
    if len(matches) != 1:
        raise UpdateError(f"{dockerfile}: expected one FROM {IMAGE}:<X.Y.Z[-beta.N]>@sha256:<digest> line")
    version, digest = matches[0]
    return version, digest


def _headers(url: str, headers: dict[str, str]) -> dict[str, str]:
    """The headers of a request; GH_TOKEN goes to api.github.com, and nowhere else."""
    out = {"User-Agent": "housecairn-app-update", **headers}
    token = os.environ.get("GH_TOKEN", "").strip()
    if token and url.startswith(API):
        out["Authorization"] = f"Bearer {token}"
    return out


class _SameHostRedirects(urllib.request.HTTPRedirectHandler):
    """urllib keeps the Authorization header on a redirect; drop it for another host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and urllib.parse.urlsplit(newurl).netloc != urllib.parse.urlsplit(req.full_url).netloc:
            new.remove_header("Authorization")
        return new


_OPENER = urllib.request.build_opener(_SameHostRedirects)


def _get(url: str, headers: dict[str, str]) -> tuple[bytes, Any]:
    request = urllib.request.Request(url, headers=_headers(url, headers))
    with _OPENER.open(request, timeout=TIMEOUT) as response:  # noqa: S310 (https only)
        return response.read(), response.headers


SCHEDULED_WORKFLOW = "app-update.yaml"


def schedule_state(repository: str, workflow_json: Path | None = None) -> str:
    """The state GitHub gives the scheduled workflow; raises when it is disabled.

    `disabled_inactivity` is the 60-day rule of public repositories: the cron
    stops, nothing tells anyone, and the app falls behind. `disabled_fork` is a
    fork's default and is no failure. Without an answer (no network, rate limit,
    or a workflow still to be merged: 404) there is nothing to say: the dry run
    must not turn red for an outage that is not the pull request's.
    """
    if workflow_json is not None:
        state = str(json.loads(workflow_json.read_text(encoding="utf-8")).get("state", ""))
    else:
        url = f"https://api.github.com/repos/{repository}/actions/workflows/{SCHEDULED_WORKFLOW}"
        try:
            body, _ = _get(url, {"Accept": "application/vnd.github+json"})
            state = str(json.loads(body).get("state", ""))
        except (OSError, ValueError) as exc:  # HTTPError is an OSError
            return f"unknown ({exc.__class__.__name__}: {exc})"
    if state.startswith("disabled") and state != "disabled_fork":
        raise UpdateError(
            f"GitHub has disabled the scheduled run of {SCHEDULED_WORKFLOW} ({state}): "
            "no new Housecairn release will open a pull request until it is enabled again "
            f"(Actions, App update, Enable workflow; docs/decisions.md, D13)"
        )
    return state


def followed(release: dict[str, Any]) -> bool:
    """Whether the app follows this release: published, vX.Y.Z or vX.Y.Z-beta.N.

    Drafts are left out (the API lists them only to those who can push there;
    checked anyway), and so are other pre-releases (`-rc.N`, `-alpha.N`), which
    HouseCairn's `beta` image tag does not follow either, and a release whose
    pre-release flag says otherwise than its tag: the app moves only to what
    both call a final release or a beta.
    """
    tag = str(release.get("tag_name", ""))
    if release.get("draft") or not tag.startswith("v") or not VERSION.fullmatch(tag[1:]):
        return False
    return bool(release.get("prerelease")) == is_prerelease(tag[1:])


def newest_release(releases_json: Path | None = None) -> dict[str, str]:
    """The newest release the app follows, in SemVer order: its version and notes.

    Not GitHub's `releases/latest`, which never returns a pre-release: the app
    follows HouseCairn's betas too (D13).
    """
    if releases_json is not None:
        releases = json.loads(releases_json.read_text(encoding="utf-8"))
    else:
        body, _ = _get(RELEASES, {"Accept": "application/vnd.github+json"})
        releases = json.loads(body)
    if not isinstance(releases, list):
        raise UpdateError("the list of releases is not a list")
    found = [release for release in releases if isinstance(release, dict) and followed(release)]
    if not found:
        raise UpdateError(f"no published release vX.Y.Z or vX.Y.Z-beta.N of {APP_REPOSITORY}")
    release = max(found, key=lambda release: parse_version(str(release["tag_name"])[1:]))
    tag = str(release["tag_name"])
    version = tag[1:]
    url = str(release.get("html_url", ""))
    expected = f"https://github.com/{APP_REPOSITORY}/releases/tag/{tag}"
    if url != expected:
        raise UpdateError(f"release notes at {url!r}, expected {expected}")
    # The day it was published (UTC), for the heading of the changelog entry.
    published_at = str(release.get("published_at") or "")
    published = RELEASE_DATE.fullmatch(published_at)
    return {
        "version": version,
        "tag": tag,
        "url": url,
        "released": published["date"] if published else "",
        "published_at": published_at if published else "",
    }


def check(releases_json: Path | None = None, dockerfile: Path = DOCKERFILE) -> dict[str, str]:
    version, digest = current(dockerfile)
    release = newest_release(releases_json)
    newer = parse_version(release["version"]) > parse_version(version)
    return {
        "current": version,
        "current_digest": digest,
        "latest": release["version"],
        "prerelease": "true" if is_prerelease(release["version"]) else "false",
        "tag": release["tag"],
        "release_url": release["url"],
        "released": release["released"],
        "published_at": release["published_at"],
        "newer": "true" if newer else "false",
    }


def image_state(
    version: str,
    published_at: str = "",
    runs_json: Path | None = None,
    now: datetime | None = None,
) -> str:
    """`ready`, `pending`, or an error: has the image workflow published v<version>?

    The release is published when its tag is pushed, and the tag starts the image
    workflow, which pushes the image and its attestations some minutes later: a
    run in between must neither open a pull request nor turn red. Still pending
    PENDING_LIMIT after the release (no run started, a run stuck) is an error.
    """
    parse_version(version)
    state = _image_state(version, runs_json)
    if state == "pending" and RELEASE_DATE.fullmatch(published_at):
        since = datetime.strptime(published_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        if (now or datetime.now(timezone.utc)) - since > PENDING_LIMIT:
            raise UpdateError(
                f"v{version} was published at {published_at} and its image is still not "
                f"published by {IMAGE_WORKFLOW}: look at the Actions of {APP_REPOSITORY}"
            )
    return state


def _image_state(version: str, runs_json: Path | None) -> str:
    tag = f"v{version}"
    if runs_json is not None:
        runs = json.loads(runs_json.read_text(encoding="utf-8"))
    else:
        query = urllib.parse.urlencode({"event": "push", "branch": tag, "per_page": "10"})
        body, _ = _get(f"{IMAGE_RUNS}?{query}", {"Accept": "application/vnd.github+json"})
        runs = json.loads(body)
    # Only the runs of the tag itself, by the image workflow (the API filters
    # already; checked again, as everything this script reads).
    found = [
        run
        for run in runs.get("workflow_runs", [])
        if run.get("head_branch") == tag
        and run.get("event") == "push"
        and run.get("path") == f".github/workflows/{IMAGE_WORKFLOW}"
    ]
    if not found:
        return "pending"
    last = max(found, key=lambda run: (str(run.get("created_at", "")), int(run.get("run_attempt") or 1)))
    if last.get("status") != "completed":
        return "pending"
    if last.get("conclusion") != "success":
        raise UpdateError(
            f"the image workflow of {tag} ended in {last.get('conclusion')!r} "
            f"({last.get('html_url', IMAGE_WORKFLOW)}): no image to move to"
        )
    return "ready"


def resolve(version: str) -> str:
    """The checked digest of the multi-architecture index of IMAGE:<version>."""
    parse_version(version)
    token_body, _ = _get(
        f"https://{REGISTRY}/token?scope=repository:{IMAGE_PATH}:pull&service={REGISTRY}", {}
    )
    token = json.loads(token_body)["token"]
    body, headers = _get(
        f"https://{REGISTRY}/v2/{IMAGE_PATH}/manifests/{version}",
        {"Authorization": f"Bearer {token}", "Accept": ", ".join(INDEX_TYPES)},
    )
    return check_index(body, headers.get("Docker-Content-Digest", ""), headers.get("Content-Type", ""))


def check_index(body: bytes, registry_digest: str, content_type: str) -> str:
    digest = "sha256:" + hashlib.sha256(body).hexdigest()
    if registry_digest != digest:
        raise UpdateError(f"the registry says {registry_digest!r}, the index it sent is {digest}")
    index = json.loads(body)
    media_type = index.get("mediaType") or content_type.partition(";")[0].strip()
    if media_type not in INDEX_TYPES:
        raise UpdateError(f"{media_type!r} is not a multi-architecture index")
    found = {
        f"{m.get('platform', {}).get('os')}/{m.get('platform', {}).get('architecture')}"
        for m in index.get("manifests", [])
    }
    missing = [platform for platform in PLATFORMS if platform not in found]
    if missing:
        raise UpdateError(f"the index has no image for {', '.join(missing)}")
    return digest


def verify_command(version: str, digest: str) -> list[str]:
    parse_version(version)
    if not DIGEST.fullmatch(digest):
        raise UpdateError(f"{digest!r} is not a sha256 digest")
    return [
        "gh",
        "attestation",
        "verify",
        f"oci://{IMAGE}@{digest}",
        "--repo",
        APP_REPOSITORY,
        "--signer-workflow",
        f"{APP_REPOSITORY}/.github/workflows/image.yml",
        "--source-ref",
        f"refs/tags/v{version}",
        "--deny-self-hosted-runners",
    ]


def verify(version: str, digest: str) -> None:
    command = verify_command(version, digest)
    print("+ " + " ".join(command), flush=True)
    if subprocess.run(command, check=False).returncode != 0:  # noqa: S603
        raise UpdateError(f"the provenance of {IMAGE}@{digest} does not verify")
    print(f"provenance verified: {IMAGE}:{version} = {digest}", flush=True)


def changelog_entry(version: str, url: str) -> str:
    kind = "a beta pre-release" if is_prerelease(version) else "a release"
    return (
        f"Built from `{IMAGE}:{version}`, {kind} of HouseCairn. Read\n"
        f"its [release notes]({url})\n"
        "before updating, and make a backup that includes the app, as for every update.\n"
    )


def apply(
    version: str,
    digest: str,
    url: str,
    dockerfile: Path = DOCKERFILE,
    config: Path = CONFIG,
    changelog: Path = CHANGELOG,
    released: str = "",
) -> None:
    parse_version(version)
    if not DIGEST.fullmatch(digest):
        raise UpdateError(f"{digest!r} is not a sha256 digest")
    if released and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", released):
        raise UpdateError(f"{released!r} is not a date YYYY-MM-DD")
    heading = f"## {version} - {released}" if released else f"## {version}"
    old_version, _ = current(dockerfile)
    if parse_version(version) <= parse_version(old_version):
        raise UpdateError(f"{version} is not newer than {old_version}")

    text = dockerfile.read_text(encoding="utf-8")
    dockerfile.write_text(
        FROM_LINE.sub(f"FROM {IMAGE}:{version}@{digest}", text, count=1), encoding="utf-8"
    )

    text = config.read_text(encoding="utf-8")
    if len(CONFIG_VERSION.findall(text)) != 1:
        raise UpdateError(f'{config}: expected one line version: "X.Y.Z"')
    # The plain tag of the new image, whatever fourth number the app had (D4).
    config.write_text(CONFIG_VERSION.sub(f'version: "{version}"', text, count=1), encoding="utf-8")

    text = changelog.read_text(encoding="utf-8")
    entry = changelog_entry(version, url)
    if UNRELEASED.search(text):
        # The changes of the app made since the last version ship with this one.
        text = UNRELEASED.sub(f"{heading}\n\n{entry}\n", text, count=1)
    else:
        first = FIRST_ENTRY.search(text)
        if not first:
            raise UpdateError(f"{changelog}: no entry to put the new one before")
        text = f"{text[: first.start()]}{heading}\n\n{entry}\n{text[first.start():]}"
    changelog.write_text(text, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = parser.add_subparsers(dest="command", required=True)
    p_check = sub.add_parser("check")
    p_check.add_argument("--releases-json", type=Path)
    p_resolve = sub.add_parser("resolve")
    p_resolve.add_argument("version")
    p_verify = sub.add_parser("verify")
    p_verify.add_argument("version")
    p_verify.add_argument("digest")
    p_schedule = sub.add_parser("schedule")
    p_schedule.add_argument("repository")
    p_schedule.add_argument("--workflow-json", type=Path)
    sub.add_parser("consistent")
    p_apply = sub.add_parser("apply")
    p_apply.add_argument("version")
    p_apply.add_argument("digest")
    p_apply.add_argument("url")
    p_apply.add_argument("released", nargs="?", default="")
    p_state = sub.add_parser("image-state")
    p_state.add_argument("version")
    p_state.add_argument("--published-at", default="")
    p_state.add_argument("--runs-json", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            result = check(args.releases_json)
            print(json.dumps(result, indent=1))
            # For the log; stdout stays the JSON object, which the dry run parses.
            if result["newer"] == "true":
                line = f"Housecairn {result['latest']} is newer than the app's {result['current']}."
            else:
                line = (
                    f"Already up to date: the app is on {result['current']}, "
                    f"the newest release or beta is {result['latest']}."
                )
            print(line, file=sys.stderr)
            _output(result)
        elif args.command == "image-state":
            state = image_state(args.version, args.published_at, args.runs_json)
            print(f"image of v{args.version}: {state}")
            _output({"state": state})
        elif args.command == "resolve":
            print(resolve(args.version))
        elif args.command == "verify":
            verify(args.version, args.digest)
        elif args.command == "consistent":
            print(f"version {consistent()} matches the image tag (D4)")
        elif args.command == "schedule":
            print(f"{SCHEDULED_WORKFLOW}: {schedule_state(args.repository, args.workflow_json)}")
        else:
            apply(args.version, args.digest, args.url, released=args.released)
    except UpdateError as exc:
        print(f"app_update: {exc}", file=sys.stderr)
        return 1
    except OSError as exc:  # HTTPError and URLError are OSErrors
        print(f"app_update: no answer from GitHub or ghcr.io: {exc}", file=sys.stderr)
        return 1
    return 0


def _output(values: dict[str, str]) -> None:
    """Under GitHub Actions, the step's outputs."""
    output = os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output, "a", encoding="utf-8") as fh:
            fh.writelines(f"{key}={value}\n" for key, value in values.items())


if __name__ == "__main__":
    sys.exit(main())
