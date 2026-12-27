# Contributing

Contributions to this repository follow HouseCairn's
[CONTRIBUTING.md](https://github.com/HouseCairn/housecairn/blob/main/CONTRIBUTING.md):
the [Contributor License Agreement](https://github.com/HouseCairn/housecairn/blob/main/CLA.md)
and a `Signed-off-by` line on each commit. The design choices of the app are in
[docs/decisions.md](docs/decisions.md).

## A new HouseCairn release

Nobody needs to move the app to a new HouseCairn release by hand: the **App
update** workflow ([`app-update.yaml`](.github/workflows/app-update.yaml),
[D13](docs/decisions.md#d13-a-pull-request-for-each-housecairn-release)) opens
the pull request.

- **When**: every hour. It does nothing until the newest release of
  HouseCairn, a final release or a beta pre-release (`X.Y.Z-beta.N`), is newer
  than the app, and until HouseCairn's image workflow has published its image (a
  release comes before its image). Drafts and other pre-releases (`-rc.N`,
  `-alpha.N`) are never taken.
- **What it checks**: the digest of the image's multi-architecture index on
  ghcr.io, and its signed build provenance (`gh attestation verify`): built by
  HouseCairn's `image.yml` from the release's tag, on a GitHub-hosted runner.
  Anything that does not verify turns the run red, and nothing is opened.
- **What it opens**: one pull request, from the branch `app-update/housecairn`,
  that changes `housecairn/Dockerfile` (tag and digest), `version` in
  `housecairn/config.yaml` and adds a dated entry to `housecairn/CHANGELOG.md`
  that links to the release notes. It is opened by the project's GitHub App, so
  the checks run on it. A release whose pull request was closed without merging
  is not proposed again.
- **Before merging**: read the release notes and complete the pull request when
  the release needs a change of the app (an option, `run.py`, `DOCS.md`).

To run it now, without waiting: **Actions**, **App update**, **Run workflow** on
`main`. A run with nothing to do ends green with "Already up to date" in its log
and its summary. `.github/scripts/app-update-dry-run.sh` runs the same checks
locally, without opening anything (it needs `gh` and a `GH_TOKEN`).

When GitHub disables the hourly run after 60 days without activity in the
repository, the dry run of the next pull request fails and says so; enable it
again from the same Actions page.
