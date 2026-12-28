# HouseCairn apps for Home Assistant

**Your home's upkeep, remembered for you.**

[HouseCairn](https://github.com/HouseCairn/housecairn) remembers the recurring
upkeep of each room and appliance, keeps your repairs and projects with their
quotes and contractors, and shows what your home costs you in a year. Free
software, no telemetry, no outside account.

This repository runs HouseCairn as a Home Assistant app (formerly "add-on"),
opened from Home Assistant's sidebar: no other server to keep, and its data in
your Home Assistant backups. For Home Assistant OS or any installation with the
Supervisor.

**[Add it to Home Assistant](#install)** (button below) &nbsp;·&nbsp;
**[Try the demo first](https://demo.housecairn.app)** (in a browser, public accounts)

[![Lint](https://github.com/HouseCairn/home-assistant-addons/actions/workflows/lint.yaml/badge.svg?branch=main)](https://github.com/HouseCairn/home-assistant-addons/actions/workflows/lint.yaml?query=branch%3Amain)
[![Release](https://img.shields.io/github/v/release/HouseCairn/home-assistant-addons)](https://github.com/HouseCairn/home-assistant-addons/releases)
![status: beta](https://img.shields.io/badge/status-beta-orange.svg)
![Supports aarch64](https://img.shields.io/badge/aarch64-yes-green.svg)
![Supports amd64](https://img.shields.io/badge/amd64-yes-green.svg)
[![License: AGPL-3.0-only](https://img.shields.io/badge/license-AGPL--3.0--only-blue.svg)](LICENSE)

[![Open your Home Assistant instance and show the add app repository dialog with a specific repository URL pre-filled.](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FHouseCairn%2Fhome-assistant-addons)

> [!WARNING]
> HouseCairn is beta software. Expect bugs and breaking changes between versions.
> Back up your data before every upgrade: a Home Assistant backup includes this app's data.

<p align="center">
  <img src="docs/images/ingress-test-frame.png" width="720"
       alt="HouseCairn's Living room page, with its paint colour, floor and wall coverings, shown in a frame under the path /api/hassio_ingress/&lt;token&gt;/ of a test page that says it is not Home Assistant.">
</p>

<sub>HouseCairn under an ingress path, in a test frame that does what Home
Assistant does, on made-up data.</sub>

Documentation: the app's [DOCS.md](housecairn/DOCS.md) (its **Documentation**
tab in Home Assistant), and HouseCairn's at <https://docs.housecairn.app>.

## What it does

- Installs HouseCairn on Home Assistant OS, or any installation with the
  Supervisor, on `amd64` and `aarch64` (64-bit only).
- Opens it inside Home Assistant, with an optional **sidebar** entry for every
  user; HouseCairn keeps its own sign-in.
- Keeps everything (database, photos, files) in the app's folder, **included in
  Home Assistant backups**.
- Creates the **first administrator** from a code in the app's **Log** tab: no
  shell needed.
- Runs with **least privilege**: no host network, no Home Assistant API access,
  no access to other folders.

## Install

1. In Home Assistant, go to **Settings** > **Apps** and select **Install app**.
2. In the top-right menu, select **Repositories**, enter
   `https://github.com/HouseCairn/home-assistant-addons` and select **Add**
   (or use the button above).
3. Select **HouseCairn**, then **Install**: about a minute.
4. On the **Info** tab, select **Start**, then **Open web UI**. Turn on
   **Show in sidebar** to keep it at hand. Nothing to configure first.
5. On the **Log** tab, copy the **First-account code**. In the web UI, follow
   the link of the sign-in page to the first-account screen, and give the code,
   your name, your email address and a password.

Each step is detailed in [DOCS.md](housecairn/DOCS.md#install).

## Integrations

- **Tasks in Home Assistant**: the
  [HouseCairn integration](https://github.com/HouseCairn/home-assistant-housecairn)
  shows the tasks of a home as sensors and a to-do list, with a HouseCairn API
  token, never a Home Assistant token. It finds the app by itself
  ([details](housecairn/DOCS.md#the-housecairn-integration)).
- HouseCairn's own integrations (notifications, calendar feeds, API) work as in
  any other installation: see <https://docs.housecairn.app>.

## Known limits

Each is explained in [DOCS.md](housecairn/DOCS.md#limits):

- Calendar feeds, QR labels, invitations and emails need a **public address**
  that reaches the app without Home Assistant, such as its port.
- The port is **plain HTTP**, and so is ingress when Home Assistant itself is.
- **No passkeys and no open sign-up on the port**: both need HTTPS.
- Through ingress, **failed sign-ins count for everyone**, not per device.
- **SQLite only**: no PostgreSQL.
- **No AppArmor profile of its own yet**: Docker's default profile.

## Project status

**Beta: 1.0.0-beta.2**, built from the HouseCairn image of the same version.
The app follows HouseCairn's beta pre-releases as well as its final releases.
The app's version is the version of the HouseCairn image it is built from
(`1.0.0-beta.2`, `1.0.0`), plus a fourth number when only the app changes on a
final release. Updates may change behaviour: read the [changelog](housecairn/CHANGELOG.md) and make a backup
first.

## Privacy and security

- **Self-hosted**: the data stays on your Home Assistant machine and in its
  backups.
- **No telemetry, no tracker**: HouseCairn makes no outgoing connection you
  have not configured.
- The design choices are in [docs/decisions.md](docs/decisions.md).
- Report a vulnerability as described in HouseCairn's
  [SECURITY.md](https://github.com/HouseCairn/housecairn/blob/main/SECURITY.md),
  not in a public issue.

## Contributing

Issues and pull requests are welcome. Contributions follow HouseCairn's
[CONTRIBUTING.md](https://github.com/HouseCairn/housecairn/blob/main/CONTRIBUTING.md):
the [Contributor License Agreement](https://github.com/HouseCairn/housecairn/blob/main/CLA.md)
and a `Signed-off-by` line on each commit. AI coding agents start with
HouseCairn's [AGENTS.md](https://github.com/HouseCairn/housecairn/blob/main/AGENTS.md)
and this repository's [docs/decisions.md](docs/decisions.md).

HouseCairn is developed with an AI coding agent, under human review; each pull
request states which AI tool and model were used.

## The HouseCairn repositories

- [housecairn](https://github.com/HouseCairn/housecairn): the web application, to install first.
- [home-assistant-addons](https://github.com/HouseCairn/home-assistant-addons): HouseCairn as a Home Assistant app (add-on) (this repository).
- [home-assistant-housecairn](https://github.com/HouseCairn/home-assistant-housecairn): the Home Assistant integration (HACS).
- [housecairn-mobile](https://github.com/HouseCairn/housecairn-mobile): the phone app for iOS and Android, iPhone beta on TestFlight, not on the stores yet.
- [housecairn-relay](https://github.com/HouseCairn/housecairn-relay): the relay for the end-to-end encrypted household sync of the phone app, in development.
- [website](https://github.com/HouseCairn/website): the site <https://housecairn.app>.

Website: <https://housecairn.app>. Documentation, in English and French:
<https://docs.housecairn.app>.

## License

HouseCairn, by Robvred. This repository is licensed under the GNU Affero
General Public License, version 3 only (`AGPL-3.0-only`), with the additional
terms of [NOTICE](NOTICE). The name and the logo of HouseCairn are not covered
by the license (see `NOTICE`).
