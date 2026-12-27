# HouseCairn

HouseCairn is the upkeep logbook for your home: it tracks what each room and
appliance needs, reminds the household when it's due, and tells you what to buy.
Projects, quotes and budget too. This app runs it next to Home Assistant. HouseCairn's own documentation: <https://docs.housecairn.app>.

**Experimental.** HouseCairn opens inside Home Assistant, and can be added to
the sidebar. A port of its own is off by default (see [The port](#the-port)).

## Install

1. **Settings** > **Apps** > **Install app**, top-right menu,
   **Repositories**, then add
   `https://github.com/HouseCairn/home-assistant-addons`.
2. Select **HouseCairn**, then **Install**. It takes about a minute.
3. On the **Info** tab, select **Start**, then **Open web UI**. Turn on
   **Show in sidebar** to keep it at hand. Nothing to configure first.
4. Create the first administrator: see [First start](#first-start).

64-bit systems only: `amd64` (most PCs and mini PCs) and `aarch64`
(Raspberry Pi 4 and 5, Home Assistant Green and Yellow).

## Options

No option is required. An empty option keeps HouseCairn's default, and stays
editable in HouseCairn when it has that setting. A set option locks the field
in HouseCairn: change it here.

| Option | Details |
| --- | --- |
| Host names (`allowed_hosts`) | Only used, and then required, when [the port](#the-port) is open. One name or address per line, remote access included: `homeassistant.local`, `192.0.2.10`, `ha.example.com`. IPv6 in brackets: `[2001:db8::1]`. `*` is refused. See [Host names](#host-names). |
| Default language (`default_language`) | `en` or `fr`. Empty: English, editable in HouseCairn. |
| Time zone (`time_zone`) | Decides what "today" is. Empty: the time zone of Home Assistant. |
| Open sign-up (`signup_open`) | Leave it off. HouseCairn does not start with it on and no outgoing email, which is set in HouseCairn once there is an administrator. Through the port, it also needs HTTPS (see [Limits](#limits)). |
| Public address (`site_url`) | An address that reaches HouseCairn without Home Assistant, such as [the port](#the-port), without a path. See [Links meant for outside](#links-meant-for-outside-home-assistant). |
| Trusted origins (`trusted_origins`) | Only behind a reverse proxy in front of Home Assistant. The address of Home Assistant in the browser, scheme, name and port only, such as `https://ha.example.com`, one per line. No path, no wildcard. See [Session expired on every form](#session-expired-on-every-form). |
| Single sign-on (`oidc_*`) | The issuer is an `https://` address; the client ID is then required. Button name, empty: Single sign-on. See [Single sign-on](https://docs.housecairn.app/administration/oidc/). |
| First administrator (`bootstrap_admin_email`) | With single sign-on: only this address, verified by the provider, can become the first administrator. |

Outgoing email and the other settings are in HouseCairn, once you are signed
in. The secret key is not an option: HouseCairn creates it on first start.

## Ingress

**Open web UI** and the sidebar show HouseCairn inside Home Assistant, under
an address such as `/api/hassio_ingress/<token>/`.

- **HouseCairn keeps its own sign-in.** Home Assistant's sign-in only lets you
  reach it. Users who are not Home Assistant administrators see the sidebar
  entry too.
- **HTTP or HTTPS, as Home Assistant.** Through HTTPS, the connection is
  encrypted up to Home Assistant.
- **The address stays the same** across restarts and updates. It changes if the
  app is uninstalled and installed again.

### Session expired on every form

**Up to version 0.3.1, for everyone.** If the **Log** tab reads
`Origin checking failed - null does not match any trusted origins.`, update the
app: fixed in 0.3.2. **Trusted origins** does not help with it.

**Behind a reverse proxy in front of Home Assistant** (nginx, a tunnel), every
form can answer **Session expired** (403), and the **Log** tab shows:

```text
Forbidden (Origin checking failed - https://ha.example.com does not match any trusted origins.): /api/hassio_ingress/<token>/setup/
```

The proxy replaces the `Host` header, or terminates HTTPS without
`X-Forwarded-Proto`. Fix one of the two:

- make the proxy pass `Host` and set `X-Forwarded-Proto` (nginx:
  `proxy_set_header Host $host;` and
  `proxy_set_header X-Forwarded-Proto $scheme;`);
- or put the address of that line, `https://ha.example.com`, in **Trusted
  origins**, then restart the app.

### Links meant for outside Home Assistant

Calendar feeds, QR labels, invitations and the links of emails are opened
outside Home Assistant: a calendar app, a phone that scans a label, a mail
client. The ingress address does not work there.

1. Turn on [the port](#the-port), or use another address that reaches the app
   without Home Assistant.
2. Set **Public address** to it, such as `http://192.0.2.10:8000`. With the
   port open, add its name or address to **Host names** too.
3. Restart the app.

Without a public address, these links do not work outside Home Assistant.
Reminders and report alerts carry no link.

## The HouseCairn integration

The [HouseCairn integration](https://github.com/HouseCairn/home-assistant-housecairn)
brings HouseCairn's tasks into Home Assistant. **It finds the app by itself**:
Home Assistant offers to set it up under **Settings** > **Devices & services**.

- The app gives Home Assistant its internal address at each start, such as
  `http://a0d7b954-housecairn:8000`. It never leaves the device, works with the
  port closed, and is always accepted. It is not for a browser.
- The **Log** tab shows `announced to Home Assistant at http://<name>:8000`, or
  the address to give the integration by hand. HouseCairn starts either way.
- An older version of the integration asks for an address: give it this
  internal address, not the address of the sidebar.

## The port

HouseCairn can also be opened on a port of the host, in plain HTTP: for the
[links meant for outside](#links-meant-for-outside-home-assistant), or from a
device without Home Assistant. It is off by default.

1. On the **Configuration** tab, under **Network**, give `8000/tcp` a port
   number, such as `8000`.
2. In **Host names**, list every name and address you use, for Home Assistant
   and for the port.
3. Save, restart the app, then open `http://<address of Home Assistant>:8000`.

- **Use another address than Home Assistant's**, such as its IP address when
  you reach Home Assistant by name. Otherwise the browser mixes the sign-ins of
  the port and of ingress.
- **Plain HTTP**: passwords and session cookies cross your network in clear. Do
  not expose this port to the Internet.

### Host names

At each start, the **Log** tab says which names HouseCairn accepts:

- **Port closed** (the default): every name. **Host names** is not used.
- **Port open**: only the names of **Host names**, through ingress as on the
  port, and its internal address. The app does not start while the list is
  empty.
- **Supervisor not reached at start**: as if the port were open.

A name missing from the list gets **Bad request** (400), and the **Log** tab
shows `Invalid HTTP_HOST header: '<name>'`. Add that name to **Host names**,
then restart the app.

## First start

HouseCairn has no default account and no default password. Create the first
administrator in one of three ways.

**The first-account screen**, the usual way:

1. On the **Log** tab, find `HouseCairn has no administrator yet.` and copy the
   **First-account code** (such as `7QKF-3MZB-XJ2D-...`).
2. Open the web UI, follow the link of the sign-in page to the first-account
   screen, and give the code, your name, your email address and a password.

The code works once, for an hour; restart the app for a new one. Through
ingress, use the link of the sign-in page, not the address written in the
log. Only Home Assistant administrators can read the log.

**Single sign-on**, through [the port](#the-port):

1. Set the single sign-on options, preferably with **First administrator**,
   and restart the app.
2. Register this redirect address at the provider, with your address and port:
   `http://192.0.2.10:8000/accounts/oidc/oidc/login/callback/`. Many providers
   only accept `https://` outside `localhost`.
3. The first person to sign in through the provider becomes the administrator.

The first of these two ways used closes the other.

**From the command line**, with a shell that has access to Docker on the host
(such as the SSH app with protection mode off). Find the container whose name
ends with `housecairn` with `docker ps`, then:

```sh
docker exec -it <container> /usr/local/bin/python3 -I \
  /usr/local/lib/housecairn-app/run.py manage createsuperuser
```

Go through the app's start script as shown: it runs the command as
HouseCairn's user, not as root.

## Data and backups

Everything HouseCairn writes is in the app's data folder: the database, the
photos and files, and the secret key. A Home Assistant backup that includes the
app holds all of it.

- **HouseCairn is unavailable during a backup**: the app stops, then starts
  again.
- **Uninstalling the app deletes its data**, unless you choose to keep it. Back
  it up first.

## Update

1. Read the changelog of the app, and the release notes it links to.
2. Make a backup that includes the app.
3. Update the app.

The database is migrated at start. Going back to an older version needs that
backup.

## Limits

- **Links meant for outside Home Assistant** need a **Public address**: see
  [Links meant for outside](#links-meant-for-outside-home-assistant).
- **Plain HTTP** on the port, and through ingress when Home Assistant is
  reached in plain HTTP. Use it on a network you trust.
- **No passkeys and no open sign-up on the port**: both need HTTPS. Sign in
  with a password or single sign-on.
- **Through ingress, failed sign-ins count for everyone**: HouseCairn sees all
  of them come from Home Assistant, and slows every ingress user for a while.
- **SQLite only**: no PostgreSQL.
- **No AppArmor profile of its own yet**: Docker's default profile.

## Help and source

Report a problem in the
[issues of this repository](https://github.com/HouseCairn/home-assistant-addons/issues),
or of [HouseCairn](https://github.com/HouseCairn/housecairn/issues) when it is
not about the app. The design choices of the app:
[docs/decisions.md](https://github.com/HouseCairn/home-assistant-addons/blob/main/docs/decisions.md).

## License

HouseCairn, by Robvred. This app is licensed under the GNU Affero General
Public License, version 3 only, with the additional terms of
[NOTICE](https://github.com/HouseCairn/home-assistant-addons/blob/main/NOTICE).
