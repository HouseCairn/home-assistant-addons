"""Tests of the update of the app to a new Housecairn release (.github/scripts/app_update.py).

Standard library only, no network: python3 -m unittest discover -s tests -v
The workflow's dry run (lint.yaml, "App update (dry run)") does the same against
the real release, registry and attestations.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SCRIPT = REPO / ".github/scripts/app_update.py"
_spec = importlib.util.spec_from_file_location("housecairn_app_update", SCRIPT)
assert _spec and _spec.loader
update = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(update)

OLD = "sha256:" + "a" * 64
NEW = "sha256:" + "b" * 64


def release(tag: str, **extra: object) -> dict[str, object]:
    return {
        "tag_name": tag,
        "html_url": f"https://github.com/HouseCairn/housecairn/releases/tag/{tag}",
        "draft": False,
        "prerelease": False,
        **extra,
    }


def releases(*items: dict[str, object]) -> list[dict[str, object]]:
    return list(items)


def beta(tag: str, **extra: object) -> dict[str, object]:
    return release(tag, prerelease=True, **extra)


class Tree:
    """A copy of the app's three files, on the image 0.3.1 (or `tag`)."""

    def __init__(self, unreleased: bool = False, config_version: str = "0.3.1", tag: str = "0.3.1") -> None:
        self.dir = Path(tempfile.mkdtemp())
        for name in ("Dockerfile", "config.yaml", "CHANGELOG.md"):
            shutil.copy(REPO / "housecairn" / name, self.dir / name)
        text = self.dockerfile.read_text(encoding="utf-8")
        version, digest = update.current(self.dockerfile)
        self.dockerfile.write_text(
            text.replace(f":{version}@{digest}", f":{tag}@{OLD}"), encoding="utf-8"
        )
        config = self.config.read_text(encoding="utf-8")
        self.config.write_text(
            update.CONFIG_VERSION.sub(f'version: "{config_version}"', config), encoding="utf-8"
        )
        changelog = self.changelog.read_text(encoding="utf-8")
        changelog = update.UNRELEASED.sub("", changelog)
        if unreleased:
            first = update.FIRST_ENTRY.search(changelog)
            assert first
            changelog = (
                changelog[: first.start()]
                + "## Unreleased\n\n- A change of the app itself.\n\n"
                + changelog[first.start() :]
            )
        self.changelog.write_text(changelog, encoding="utf-8")

    @property
    def dockerfile(self) -> Path:
        return self.dir / "Dockerfile"

    @property
    def config(self) -> Path:
        return self.dir / "config.yaml"

    @property
    def changelog(self) -> Path:
        return self.dir / "CHANGELOG.md"

    def apply(self, version: str = "0.4.0", digest: str = NEW) -> None:
        update.apply(
            version,
            digest,
            f"https://github.com/HouseCairn/housecairn/releases/tag/v{version}",
            self.dockerfile,
            self.config,
            self.changelog,
        )

    def cleanup(self) -> None:
        shutil.rmtree(self.dir)


class CheckTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tree = Tree()
        self.addCleanup(self.tree.cleanup)

    def check(self, data: dict[str, object] | list[dict[str, object]]) -> dict[str, str]:
        path = self.tree.dir / "releases.json"
        path.write_text(json.dumps(data if isinstance(data, list) else [data]), encoding="utf-8")
        return update.check(path, self.tree.dockerfile)

    def test_the_repository_dockerfile_is_read(self) -> None:
        version, digest = update.current()
        self.assertRegex(version, r"^\d+\.\d+\.\d+(-beta\.\d+)?$")
        self.assertRegex(digest, r"^sha256:[0-9a-f]{64}$")

    def test_same_version_is_up_to_date(self) -> None:
        result = self.check(release("v0.3.1"))
        self.assertEqual((result["current"], result["latest"], result["newer"]), ("0.3.1", "0.3.1", "false"))

    def test_newer_versions(self) -> None:
        for tag in ("v0.3.2", "v0.4.0", "v1.0.0", "v0.3.10"):
            with self.subTest(tag=tag):
                result = self.check(release(tag))
                self.assertEqual(result["newer"], "true")
                self.assertEqual(result["release_url"], f"https://github.com/HouseCairn/housecairn/releases/tag/{tag}")

    def test_older_version_is_not_newer(self) -> None:
        # Compared as numbers: 0.3.1 is not newer than 0.3.10, nor 0.2.9 than 0.3.1.
        self.assertEqual(self.check(release("v0.2.9"))["newer"], "false")

    def test_refused_releases(self) -> None:
        for data in (
            release("v0.4.0", draft=True),
            release("v0.4.0", prerelease=True),  # the flag and the tag disagree
            release("v0.4.0-beta.1"),  # likewise
            release("0.4.0"),
            release("v0.4"),
            release("v0.4.0.1"),
            release("v04.0.0"),
            beta("v0.4.0-rc.1"),
            beta("v0.4.0-alpha.1"),
            beta("v0.4.0-beta"),
            beta("v0.4.0-beta.01"),
            beta("v0.4.0-beta.1.1"),
            release("v0.4.0", html_url="https://example.com/notes"),
            release("vbeta"),
            [],
        ):
            with self.subTest(data=data), self.assertRaises(update.UpdateError):
                self.check(data)

    def test_not_a_list_is_refused(self) -> None:
        path = self.tree.dir / "releases.json"
        path.write_text(json.dumps(release("v0.4.0")), encoding="utf-8")
        with self.assertRaisesRegex(update.UpdateError, "not a list"):
            update.check(path, self.tree.dockerfile)

    def test_a_dockerfile_without_a_pinned_base_is_refused(self) -> None:
        self.tree.dockerfile.write_text("FROM ghcr.io/housecairn/housecairn:latest\n", encoding="utf-8")
        with self.assertRaises(update.UpdateError):
            update.current(self.tree.dockerfile)


class BetaTests(unittest.TestCase):
    """The app follows HouseCairn's betas: the newest release or beta pre-release, in SemVer order."""

    def setUp(self) -> None:
        self.tree = Tree(tag="0.7.0", config_version="0.7.0")
        self.addCleanup(self.tree.cleanup)

    def check(self, *items: dict[str, object], tree: Tree | None = None) -> dict[str, str]:
        tree = tree or self.tree
        path = tree.dir / "releases.json"
        path.write_text(json.dumps(releases(*items)), encoding="utf-8")
        return update.check(path, tree.dockerfile)

    def test_a_beta_is_newer_than_the_last_final_release(self) -> None:
        # The order of the API: newest first, a beta before the final release it follows.
        result = self.check(beta("v1.0.0-beta.2"), beta("v1.0.0-beta.1"), release("v0.7.0"), release("v0.6.0"))
        self.assertEqual(
            (result["latest"], result["tag"], result["prerelease"], result["newer"]),
            ("1.0.0-beta.2", "v1.0.0-beta.2", "true", "true"),
        )
        self.assertEqual(result["release_url"], "https://github.com/HouseCairn/housecairn/releases/tag/v1.0.0-beta.2")

    def test_the_highest_version_wins_whatever_the_order_of_the_list(self) -> None:
        items = [release("v0.7.0"), beta("v1.0.0-beta.10"), beta("v1.0.0-beta.2"), beta("v1.0.0-beta.9")]
        for order in (items, items[::-1]):
            with self.subTest(order=[i["tag_name"] for i in order]):
                self.assertEqual(self.check(*order)["latest"], "1.0.0-beta.10")

    def test_the_final_release_comes_after_its_betas(self) -> None:
        result = self.check(beta("v1.0.0-beta.3"), release("v1.0.0"), beta("v1.0.0-beta.2"))
        self.assertEqual((result["latest"], result["prerelease"]), ("1.0.0", "false"))
        # And the beta of the next version after it.
        self.assertEqual(self.check(release("v1.0.0"), beta("v1.0.1-beta.1"))["latest"], "1.0.1-beta.1")

    def test_drafts_and_other_pre_releases_are_left_out(self) -> None:
        result = self.check(
            release("v2.0.0", draft=True),
            beta("v1.0.0-beta.9", draft=True),
            beta("v1.0.0-rc.1"),
            beta("v1.0.0-alpha.1"),
            release("v1.0.0-beta.4"),  # not marked as a pre-release
            beta("v1.0.0-beta.2"),
            release("v0.7.0"),
        )
        self.assertEqual(result["latest"], "1.0.0-beta.2")

    def test_the_app_on_a_beta(self) -> None:
        tree = Tree(tag="1.0.0-beta.2", config_version="1.0.0-beta.2")
        self.addCleanup(tree.cleanup)
        self.assertEqual(update.current(tree.dockerfile), ("1.0.0-beta.2", OLD))
        for items, latest, newer in (
            ((beta("v1.0.0-beta.2"), release("v0.7.0")), "1.0.0-beta.2", "false"),
            ((beta("v1.0.0-beta.1"), release("v0.7.0")), "1.0.0-beta.1", "false"),
            ((beta("v1.0.0-beta.3"), beta("v1.0.0-beta.2")), "1.0.0-beta.3", "true"),
            ((release("v1.0.0"), beta("v1.0.0-beta.2")), "1.0.0", "true"),
        ):
            with self.subTest(latest=latest):
                result = self.check(*items, tree=tree)
                self.assertEqual((result["current"], result["latest"], result["newer"]), ("1.0.0-beta.2", latest, newer))

    def test_semver_order(self) -> None:
        ordered = [
            "0.7.0", "1.0.0-beta.0", "1.0.0-beta.1", "1.0.0-beta.2", "1.0.0-beta.10",
            "1.0.0", "1.0.1-beta.1", "1.0.1", "1.1.0-beta.1", "10.0.0",
        ]  # fmt: skip
        self.assertEqual(sorted(ordered, key=update.parse_version), ordered)
        self.assertEqual(len({update.parse_version(v) for v in ordered}), len(ordered))
        self.assertEqual([update.is_prerelease(v) for v in ("1.0.0-beta.2", "1.0.0")], [True, False])

    def test_the_moving_beta_tag_is_never_a_version(self) -> None:
        # `beta` and `latest` move: the app pins the tag of the version, X.Y.Z-beta.N.
        for moving in ("beta", "latest", "edge", "1.0", "sha-0123456"):
            with self.subTest(tag=moving):
                for call in (
                    lambda: update.resolve(moving),  # refused before any request
                    lambda: update.verify_command(moving, NEW),
                    lambda: update.image_state(moving, "", None),
                    lambda: update.apply(moving, NEW, "https://example.com/", self.tree.dockerfile, self.tree.config, self.tree.changelog),
                ):
                    with self.assertRaises(update.UpdateError):
                        call()
                self.tree.dockerfile.write_text(f"FROM ghcr.io/housecairn/housecairn:{moving}@{NEW}\n", encoding="utf-8")
                with self.assertRaises(update.UpdateError):
                    update.current(self.tree.dockerfile)


class IndexTests(unittest.TestCase):
    def index(self, platforms: list[tuple[str, str]], media_type: str = update.INDEX_TYPES[0]) -> bytes:
        return json.dumps(
            {
                "schemaVersion": 2,
                "mediaType": media_type,
                "manifests": [
                    {"digest": "sha256:" + "c" * 64, "platform": {"os": os_, "architecture": arch}}
                    for os_, arch in platforms
                ],
            }
        ).encode()

    def test_index_with_both_platforms(self) -> None:
        body = self.index([("linux", "amd64"), ("linux", "arm64"), ("unknown", "unknown")])
        digest = "sha256:" + hashlib.sha256(body).hexdigest()
        self.assertEqual(update.check_index(body, digest, update.INDEX_TYPES[0]), digest)

    def test_digest_must_match_the_body(self) -> None:
        body = self.index([("linux", "amd64"), ("linux", "arm64")])
        with self.assertRaises(update.UpdateError):
            update.check_index(body, NEW, update.INDEX_TYPES[0])

    def test_single_platform_or_manifest_is_refused(self) -> None:
        for body in (
            self.index([("linux", "amd64")]),
            self.index([("linux", "amd64"), ("linux", "arm64")], "application/vnd.oci.image.manifest.v1+json"),
        ):
            digest = "sha256:" + hashlib.sha256(body).hexdigest()
            with self.subTest(body=body), self.assertRaises(update.UpdateError):
                update.check_index(body, digest, "")


class VerifyTests(unittest.TestCase):
    def test_identity_of_the_image_workflow(self) -> None:
        self.assertEqual(
            update.verify_command("0.4.0", NEW),
            [
                "gh", "attestation", "verify", f"oci://ghcr.io/housecairn/housecairn@{NEW}",
                "--repo", "HouseCairn/housecairn",
                "--signer-workflow", "HouseCairn/housecairn/.github/workflows/image.yml",
                "--source-ref", "refs/tags/v0.4.0",
                "--deny-self-hosted-runners",
            ],
        )  # fmt: skip

    def test_bad_arguments(self) -> None:
        for version, digest in (("0.4", NEW), ("0.4.0", "sha256:abc"), ("0.4.0", "b" * 64)):
            with self.subTest(version=version, digest=digest), self.assertRaises(update.UpdateError):
                update.verify_command(version, digest)


class ApplyTests(unittest.TestCase):
    def test_three_files_change_together(self) -> None:
        tree = Tree()
        self.addCleanup(tree.cleanup)
        before = tree.dockerfile.read_text(encoding="utf-8")
        tree.apply()
        after = tree.dockerfile.read_text(encoding="utf-8")
        self.assertEqual(update.current(tree.dockerfile), ("0.4.0", NEW))
        self.assertEqual(before.replace(f":0.3.1@{OLD}", f":0.4.0@{NEW}"), after)
        self.assertEqual(update.CONFIG_VERSION.findall(tree.config.read_text(encoding="utf-8")), ["0.4.0"])
        changelog = tree.changelog.read_text(encoding="utf-8")
        self.assertIn(
            "## 0.4.0\n\nBuilt from `ghcr.io/housecairn/housecairn:0.4.0`, a release of HouseCairn. Read\n"
            "its [release notes](https://github.com/HouseCairn/housecairn/releases/tag/v0.4.0)\n",
            changelog,
        )
        self.assertLess(changelog.index("## 0.4.0"), changelog.index("## 0.3.1"))
        self.assertTrue(changelog.startswith("# Changelog\n"))

    def test_unreleased_entries_move_under_the_new_version(self) -> None:
        tree = Tree(unreleased=True)
        self.addCleanup(tree.cleanup)
        tree.apply()
        changelog = tree.changelog.read_text(encoding="utf-8")
        self.assertNotIn("## Unreleased", changelog)
        new = changelog.index("## 0.4.0")
        self.assertLess(new, changelog.index("- A change of the app itself."))
        self.assertLess(changelog.index("- A change of the app itself."), changelog.index("## 0.3.1"))

    def test_not_newer_or_bad_digest_is_refused_and_changes_nothing(self) -> None:
        tree = Tree()
        self.addCleanup(tree.cleanup)
        files = {path: path.read_text(encoding="utf-8") for path in (tree.dockerfile, tree.config, tree.changelog)}
        for version, digest in (("0.3.1", NEW), ("0.3.0", NEW), ("0.4.0", "latest")):
            with self.subTest(version=version, digest=digest), self.assertRaises(update.UpdateError):
                tree.apply(version, digest)
        for path, text in files.items():
            self.assertEqual(path.read_text(encoding="utf-8"), text)


class ModuleVersionTests(unittest.TestCase):
    """D4: the app's version is the image tag, or the tag and a fourth number."""

    def test_the_repository_is_consistent(self) -> None:
        version = update.consistent()
        tag, _ = update.current()
        self.assertTrue(version == tag or version.startswith(f"{tag}."))

    def test_accepted(self) -> None:
        for version in ("0.5.1", "0.5.1.1", "0.5.1.2", "0.5.1.10"):
            with self.subTest(version=version):
                self.assertTrue(update.module_version_matches(version, "0.5.1"))

    def test_refused(self) -> None:
        for version in (
            "0.5.2",  # another tag
            "0.5.2.1",
            "0.5",
            "0.5.1.0",  # the plain tag has no ".0"
            "0.5.1.01",
            "0.5.1.1.1",
            "0.5.10",  # a prefix of the tag is not the tag
            "0.5.1.",
            "0.5.1.x",
            "v0.5.1",
            "0.5.1.1 ",
            "",
        ):
            with self.subTest(version=version):
                self.assertFalse(update.module_version_matches(version, "0.5.1"))
        self.assertFalse(update.module_version_matches("0.5.11", "0.5.1"))

    def test_a_beta_takes_no_fourth_number(self) -> None:
        # AwesomeVersion (the Supervisor, Home Assistant's update entity) orders
        # 1.0.0-beta.2.1 neither after 1.0.0-beta.2 nor before 1.0.0-beta.3 (D4).
        self.assertTrue(update.module_version_matches("1.0.0-beta.2", "1.0.0-beta.2"))
        for version in (
            "1.0.0-beta.2.1", "1.0.0-beta.2-1", "1.0.0-beta.2+1", "1.0.0-beta.21",
            "1.0.0-beta.3", "1.0.0", "1.0.0.1", "1.0.0-beta.2 ",
        ):  # fmt: skip
            with self.subTest(version=version):
                self.assertFalse(update.module_version_matches(version, "1.0.0-beta.2"))

    def test_consistent_on_a_beta(self) -> None:
        for config_version, ok in (("1.0.0-beta.2", True), ("1.0.0-beta.2.1", False), ("1.0.0", False)):
            tree = Tree(tag="1.0.0-beta.2", config_version=config_version)
            self.addCleanup(tree.cleanup)
            with self.subTest(config_version=config_version):
                if ok:
                    self.assertEqual(update.consistent(tree.dockerfile, tree.config), config_version)
                else:
                    with self.assertRaisesRegex(update.UpdateError, "pre-release takes no fourth number"):
                        update.consistent(tree.dockerfile, tree.config)

    def test_from_a_final_release_to_a_beta_and_on(self) -> None:
        tree = Tree(tag="0.7.0", config_version="0.7.0.1")
        self.addCleanup(tree.cleanup)
        for version in ("1.0.0-beta.2", "1.0.0-beta.3", "1.0.0", "1.0.1-beta.1"):
            with self.subTest(version=version):
                tree.apply(version)
                self.assertEqual(update.current(tree.dockerfile), (version, NEW))
                self.assertEqual(update.CONFIG_VERSION.findall(tree.config.read_text(encoding="utf-8")), [version])
                self.assertEqual(update.consistent(tree.dockerfile, tree.config), version)
        changelog = tree.changelog.read_text(encoding="utf-8")
        self.assertIn(
            "## 1.0.0-beta.2\n\nBuilt from `ghcr.io/housecairn/housecairn:1.0.0-beta.2`, a beta pre-release of HouseCairn.",
            changelog,
        )
        self.assertIn("## 1.0.0\n\nBuilt from `ghcr.io/housecairn/housecairn:1.0.0`, a release of HouseCairn.", changelog)
        self.assertIn("releases/tag/v1.0.0-beta.2)", changelog)
        order = [changelog.index(f"## {v}\n") for v in ("1.0.1-beta.1", "1.0.0", "1.0.0-beta.3", "1.0.0-beta.2")]
        self.assertEqual(order, sorted(order))
        self.assertLess(order[-1], changelog.index("## 0.7.0"))

    def test_an_older_beta_is_refused_and_changes_nothing(self) -> None:
        for tag, version in (("1.0.0-beta.2", "1.0.0-beta.1"), ("1.0.0-beta.2", "1.0.0-beta.2"), ("1.0.0", "1.0.0-beta.9"), ("0.7.0", "0.7.0-beta.1")):
            tree = Tree(tag=tag, config_version=tag)
            self.addCleanup(tree.cleanup)
            files = {path: path.read_text(encoding="utf-8") for path in (tree.dockerfile, tree.config, tree.changelog)}
            with self.subTest(tag=tag, version=version), self.assertRaisesRegex(update.UpdateError, "not newer"):
                tree.apply(version)
            for path, text in files.items():
                self.assertEqual(path.read_text(encoding="utf-8"), text)

    def test_consistent_reads_both_files(self) -> None:
        for config_version, ok in (("0.3.1", True), ("0.3.1.4", True), ("0.3.2", False), ("0.3.1.0", False), ("0.4.0.1", False)):
            tree = Tree(config_version=config_version)
            self.addCleanup(tree.cleanup)
            with self.subTest(config_version=config_version):
                if ok:
                    self.assertEqual(update.consistent(tree.dockerfile, tree.config), config_version)
                else:
                    with self.assertRaises(update.UpdateError):
                        update.consistent(tree.dockerfile, tree.config)

    def test_the_next_image_resets_the_fourth_number(self) -> None:
        tree = Tree(config_version="0.3.1.2")
        self.addCleanup(tree.cleanup)
        tree.apply("0.4.0")
        self.assertEqual(update.CONFIG_VERSION.findall(tree.config.read_text(encoding="utf-8")), ["0.4.0"])
        self.assertEqual(update.consistent(tree.dockerfile, tree.config), "0.4.0")

    def test_a_release_not_newer_than_the_image_is_refused_whatever_the_fourth_number(self) -> None:
        tree = Tree(config_version="0.3.1.2")
        self.addCleanup(tree.cleanup)
        before = tree.config.read_text(encoding="utf-8")
        with self.assertRaises(update.UpdateError):
            tree.apply("0.3.1")
        self.assertEqual(tree.config.read_text(encoding="utf-8"), before)

    def test_the_changelog_section_of_the_app_alone_stays_under_the_new_entry(self) -> None:
        tree = Tree(config_version="0.3.1.1")
        self.addCleanup(tree.cleanup)
        tree.apply("0.4.0")
        changelog = tree.changelog.read_text(encoding="utf-8")
        self.assertLess(changelog.index("## 0.4.0"), changelog.index("## 0.3.1"))


class ScheduleStateTests(unittest.TestCase):
    """GitHub disables the cron of a public repository after 60 days without activity."""

    def state(self, state: str) -> str:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "workflow.json"
            path.write_text(json.dumps({"state": state}), encoding="utf-8")
            return update.schedule_state("HouseCairn/home-assistant-addons", path)

    def test_an_active_workflow_is_fine(self) -> None:
        self.assertEqual(self.state("active"), "active")

    def test_a_forks_default_is_no_failure(self) -> None:
        self.assertEqual(self.state("disabled_fork"), "disabled_fork")

    def test_a_disabled_workflow_fails_visibly(self) -> None:
        for state in ("disabled_inactivity", "disabled_manually"):
            with self.subTest(state=state), self.assertRaisesRegex(update.UpdateError, state):
                self.state(state)

    def test_no_answer_is_no_failure(self) -> None:
        # No network, rate limit, or a workflow not on the default branch yet (404).
        def refuse(url: str, headers: dict[str, str]) -> tuple[bytes, object]:
            raise OSError("no answer")

        real = update._get
        update._get = refuse  # type: ignore[assignment]
        self.addCleanup(setattr, update, "_get", real)
        self.assertTrue(update.schedule_state("HouseCairn/home-assistant-addons").startswith("unknown"))


def image_run(tag: str, status: str = "completed", conclusion: str | None = "success", **extra: object) -> dict[str, object]:
    return {
        "head_branch": tag,
        "event": "push",
        "path": ".github/workflows/image.yml",
        "status": status,
        "conclusion": conclusion,
        "created_at": "2026-12-01T10:00:01Z",
        "run_attempt": 1,
        **extra,
    }


class ReleaseDateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tree = Tree()
        self.addCleanup(self.tree.cleanup)

    def check(self, data: dict[str, object]) -> dict[str, str]:
        path = self.tree.dir / "releases.json"
        path.write_text(json.dumps([data]), encoding="utf-8")
        return update.check(path, self.tree.dockerfile)

    def test_the_publication_date_is_read(self) -> None:
        result = self.check(release("v0.4.0", published_at="2026-12-01T10:00:00Z"))
        self.assertEqual((result["released"], result["published_at"]), ("2026-12-01", "2026-12-01T10:00:00Z"))

    def test_no_or_odd_date_is_left_empty(self) -> None:
        for extra in ({}, {"published_at": None}, {"published_at": "2026-12-01\nnewer=true"}):
            with self.subTest(extra=extra):
                result = self.check(release("v0.4.0", **extra))
                self.assertEqual((result["released"], result["published_at"]), ("", ""))


class ImageStateTests(unittest.TestCase):
    """A release is published before its image: wait for it, green, then go."""

    def state(self, runs: list[dict[str, object]], published_at: str = "", now: str = "2026-12-01T10:30:00Z") -> str:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "runs.json"
            path.write_text(json.dumps({"workflow_runs": runs}), encoding="utf-8")
            when = update.datetime.strptime(now, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=update.timezone.utc)
            return update.image_state("0.4.0", published_at, path, now=when)

    def test_a_successful_run_of_the_tag_is_ready(self) -> None:
        self.assertEqual(self.state([image_run("v0.4.0")]), "ready")

    def test_no_run_or_a_running_one_is_pending(self) -> None:
        self.assertEqual(self.state([]), "pending")
        for status in ("queued", "in_progress", "waiting"):
            with self.subTest(status=status):
                self.assertEqual(self.state([image_run("v0.4.0", status, None)]), "pending")

    def test_other_tags_workflows_and_events_do_not_count(self) -> None:
        for run in (
            image_run("v0.3.9"),
            image_run("main"),
            image_run("v0.4.0", event="pull_request"),
            image_run("v0.4.0", path=".github/workflows/ci.yml"),
        ):
            with self.subTest(run=run):
                self.assertEqual(self.state([run]), "pending")

    def test_a_failed_image_is_an_error(self) -> None:
        for conclusion in ("failure", "cancelled", "timed_out"):
            with self.subTest(conclusion=conclusion), self.assertRaisesRegex(update.UpdateError, conclusion):
                self.state([image_run("v0.4.0", conclusion=conclusion)])

    def test_the_last_attempt_decides(self) -> None:
        failed = image_run("v0.4.0", conclusion="failure")
        rerun = image_run("v0.4.0", run_attempt=2)
        self.assertEqual(self.state([failed, rerun]), "ready")
        later = image_run("v0.4.0", conclusion="failure", created_at="2026-12-01T11:00:00Z")
        with self.assertRaises(update.UpdateError):
            self.state([rerun, later])

    def test_pending_for_too_long_is_an_error(self) -> None:
        self.assertEqual(self.state([], "2026-12-01T10:00:00Z", now="2026-12-01T15:59:00Z"), "pending")
        with self.assertRaisesRegex(update.UpdateError, "still not published"):
            self.state([], "2026-12-01T10:00:00Z", now="2026-12-01T16:01:00Z")

    def test_bad_version_is_refused(self) -> None:
        with self.assertRaises(update.UpdateError):
            update.image_state("0.4", "", None)

    def test_the_run_of_a_beta_tag(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "runs.json"
            path.write_text(json.dumps({"workflow_runs": [image_run("v1.0.0-beta.2")]}), encoding="utf-8")
            self.assertEqual(update.image_state("1.0.0-beta.2", "", path), "ready")
            # The run of another beta, or of the final release, is not this one's.
            self.assertEqual(update.image_state("1.0.0-beta.3", "", path), "pending")
            self.assertEqual(update.image_state("1.0.0", "", path), "pending")
        self.assertEqual(
            update.verify_command("1.0.0-beta.2", NEW)[-2], "refs/tags/v1.0.0-beta.2"
        )


class DatedEntryTests(unittest.TestCase):
    def test_the_entry_is_headed_with_the_release_date(self) -> None:
        tree = Tree(unreleased=True)
        self.addCleanup(tree.cleanup)
        update.apply(
            "0.4.0", NEW, "https://github.com/HouseCairn/housecairn/releases/tag/v0.4.0",
            tree.dockerfile, tree.config, tree.changelog, released="2026-12-01",
        )  # fmt: skip
        changelog = tree.changelog.read_text(encoding="utf-8")
        self.assertIn("\n## 0.4.0 - 2026-12-01\n\nBuilt from `ghcr.io/housecairn/housecairn:0.4.0`", changelog)
        self.assertIn("releases/tag/v0.4.0", changelog)
        self.assertNotIn("## Unreleased", changelog)

    def test_a_bad_date_is_refused_and_changes_nothing(self) -> None:
        tree = Tree()
        self.addCleanup(tree.cleanup)
        files = {path: path.read_text(encoding="utf-8") for path in (tree.dockerfile, tree.config, tree.changelog)}
        for released in ("2026-12-1", "1 Dec 2026", "2026-12-01\n## 9.9.9"):
            with self.subTest(released=released), self.assertRaises(update.UpdateError):
                update.apply(
                    "0.4.0", NEW, "https://github.com/HouseCairn/housecairn/releases/tag/v0.4.0",
                    tree.dockerfile, tree.config, tree.changelog, released=released,
                )  # fmt: skip
        for path, text in files.items():
            self.assertEqual(path.read_text(encoding="utf-8"), text)

    def test_applying_the_same_release_twice_is_refused(self) -> None:
        # Idempotence: once moved to 0.4.0, a second run finds nothing newer.
        tree = Tree()
        self.addCleanup(tree.cleanup)
        tree.apply()
        files = {path: path.read_text(encoding="utf-8") for path in (tree.dockerfile, tree.config, tree.changelog)}
        with self.assertRaisesRegex(update.UpdateError, "not newer"):
            tree.apply()
        for path, text in files.items():
            self.assertEqual(path.read_text(encoding="utf-8"), text)
        path = tree.dir / "releases.json"
        path.write_text(json.dumps([release("v0.4.0")]), encoding="utf-8")
        self.assertEqual(update.check(path, tree.dockerfile)["newer"], "false")


class VerifyRefusalTests(unittest.TestCase):
    """A provenance that does not verify stops the run: no digest, no pull request."""

    def run_verify(self, returncode: int) -> list[list[str]]:
        calls: list[list[str]] = []

        def fake_run(command: list[str], check: bool = False) -> object:
            calls.append(command)
            return update.subprocess.CompletedProcess(command, returncode)

        real = update.subprocess.run
        update.subprocess.run = fake_run  # type: ignore[assignment]
        self.addCleanup(setattr, update.subprocess, "run", real)
        with contextlib.redirect_stdout(io.StringIO()):
            update.verify("0.4.0", NEW)
        return calls

    def test_a_verified_provenance_passes(self) -> None:
        self.assertEqual(self.run_verify(0), [update.verify_command("0.4.0", NEW)])

    def test_a_provenance_that_does_not_verify_is_refused(self) -> None:
        with self.assertRaisesRegex(update.UpdateError, "does not verify"):
            self.run_verify(1)

    def test_the_command_line_fails(self) -> None:
        real = update.subprocess.run
        update.subprocess.run = lambda command, check=False: update.subprocess.CompletedProcess(command, 1)  # type: ignore[assignment]
        self.addCleanup(setattr, update.subprocess, "run", real)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(update.main(["verify", "0.4.0", NEW]), 1)
        self.assertIn("does not verify", err.getvalue())


class TokenTests(unittest.TestCase):
    """GH_TOKEN lifts the API's anonymous rate limit, and goes nowhere else."""

    def setUp(self) -> None:
        real = os.environ.get("GH_TOKEN")
        os.environ["GH_TOKEN"] = "test-token"
        self.addCleanup(lambda: os.environ.pop("GH_TOKEN", None) if real is None else os.environ.update(GH_TOKEN=real))

    def test_the_api_gets_the_token(self) -> None:
        self.assertEqual(update._headers(update.RELEASES, {})["Authorization"], "Bearer test-token")
        self.assertIn("Authorization", update._headers(update.IMAGE_RUNS, {}))

    def test_other_hosts_do_not(self) -> None:
        for url in ("https://ghcr.io/token", "https://api.github.com.example.com/", "https://github.com/"):
            with self.subTest(url=url):
                self.assertNotIn("Authorization", update._headers(url, {}))
        # The registry keeps its own pull token.
        self.assertEqual(update._headers("https://ghcr.io/v2/x", {"Authorization": "Bearer pull"})["Authorization"], "Bearer pull")

    def test_a_redirect_to_another_host_drops_the_token(self) -> None:
        handler = update._SameHostRedirects()
        request = update.urllib.request.Request(update.RELEASES, headers=update._headers(update.RELEASES, {}))
        moved = handler.redirect_request(request, None, 302, "Found", {}, "https://objects.example.com/x")
        self.assertIsNotNone(moved)
        self.assertFalse(moved.has_header("Authorization"))
        same = handler.redirect_request(request, None, 301, "Moved", {}, update.API + "repositories/1/releases/latest")
        self.assertTrue(same.has_header("Authorization"))


class CommandLineTests(unittest.TestCase):
    def test_up_to_date_says_so(self) -> None:
        version, _ = update.current()
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "releases.json"
            tag = f"v{version}"
            path.write_text(json.dumps([release(tag, prerelease=update.is_prerelease(version))]), encoding="utf-8")
            real = os.environ.pop("GITHUB_OUTPUT", None)
            self.addCleanup(lambda: real is not None and os.environ.update(GITHUB_OUTPUT=real))
            with contextlib.redirect_stdout(io.StringIO()) as out, contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertEqual(update.main(["check", "--releases-json", str(path)]), 0)
        self.assertIn(f"Already up to date: the app is on {version}", err.getvalue())
        # stdout is the JSON object alone: the dry run parses it.
        self.assertEqual(json.loads(out.getvalue())["newer"], "false")


if __name__ == "__main__":
    unittest.main()
