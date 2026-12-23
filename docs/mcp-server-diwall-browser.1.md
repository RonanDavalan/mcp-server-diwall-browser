% MCP-SERVER-DIWALL-BROWSER(1) mcp-server-diwall-browser | User Commands
% Ronan Davalan
% 2026-10-18

# NAME

mcp-server-diwall-browser - MCP server that gives a language model the eyes and hands of an operator in the operator's own browser

# SYNOPSIS

**mcp-server-diwall-browser**

**mcp-server-diwall-browser-credential-create** **\--name** *NAME* **\--origin** *ORIGIN*... **\--username** *VALUE* **\--generate-password**

**mcp-server-diwall-browser-credential-import** **\--source** *FILE* **\--name** *NAME* [**\--origin** *ORIGIN*...]

**mcp-server-diwall-browser-credential-import** **\--source-dir** *DIR*

**mcp-server-diwall-browser-setup** [**check** [**\--json**]]

**mcp-server-diwall-browser-setup** **isolation** [*ACCOUNT*] [**\--port** *PORT*] [**\--json**]

**mcp-server-diwall-browser-setup** **normal** [**\--retirer** | **\--remove**] [**\--pause**]

**mcp-server-diwall-browser-setup** **create** [**\--temporary** | **\--crypt-dir** *DIR* **\--mount-dir** *DIR*] [**\--browser** *FAMILY*]

**mcp-server-diwall-browser-setup** **permissions** [**\--show** | **\--mode** *MODE* | **\--site** *ORIGIN* **\--mode** *MODE* | **\--example** **account-that-matters**]

**mcp-server-diwall-browser-setup** **allow** *ADDRESS*

**mcp-server-diwall-browser-setup** **language** *CODE*

**mcp-server-diwall-browser-setup** {**open** | **browser** | **close**}

# DESCRIPTION

## Before first use

The server does not work without an encrypted directory: the profile of the browser it attaches to keeps the
signed-in sessions of the operator, and they must not sit on the disk in clear. There is no mode without
encryption. The installation of the package ends on a message that names the two ways to the normal level, the menu entry “Diwall MCP: secure my workstation” and **mcp-server-diwall-browser-setup normal** (see **SETUP ASSISTANT**). To try the server first, the first command, run by the operator in a terminal, is
**mcp-server-diwall-browser-setup**: with no argument it reads the machine, changes nothing, says whether the normal level is in place and ends on the next
command to type.

**mcp-server-diwall-browser-setup create \--temporary** makes a trial volume in memory, destroyed by **close**, by
the stop of the machine or by the end of the session; the signed-in sessions of the sites, the audit journal and
the evidence are lost with it. **mcp-server-diwall-browser-setup create** makes a durable volume. The operator types
the password at the prompt of **gocryptfs**(1), which the assistant never reads, and signs in to the sites in the
browser that **mcp-server-diwall-browser-setup browser** starts. After adding the server to an MCP client, restart
the client: a session that was already open does not see the new server.

## The server

**mcp-server-diwall-browser** is a Model Context Protocol (MCP) server. It attaches to a
browser of the Chromium family (Google Chrome, Chromium, Brave or Opera) that the operator has
started, through the Chrome DevTools Protocol, and gives the language model that the MCP
client runs the same screenshot and the same accessibility tree as the operator, and the
means to act in the same signed-in session.

The program takes no option. An MCP client starts it as a child process and talks to it on its
standard input and output; it opens no listening port and ends when the client closes its
input. It connects only to the debugging port of the browser, on the loopback interface. It
never starts or closes the browser, and never mounts or unmounts the encrypted directory.

The browser must run on a profile of its own, never on the usual profile of the operator:

    google-chrome --user-data-dir=DIR --remote-debugging-port=9222

The server refuses a default profile (`profile_dir_is_default`) and a debugging port that is
reachable beyond the loopback interface (`debug_endpoint_not_loopback`) or held by another account than its own (`debug_endpoint_other_account`). Credentials, captures,
downloads and the audit journal are kept in an encrypted directory (gocryptfs) that the
operator opens; while it is closed, the server writes nothing. Every tool but `status` first writes a line `started` in the journal: when it cannot be written (journal not writable, `journal/` read-only, encrypted directory closed or not confirmed), the call is refused (`journal_unavailable`) and nothing reaches the page; `status` then says `journal.state: unavailable` and the command `mcp-server-diwall-browser-setup check`.

Installing the program does not configure it. **mcp-server-diwall-browser-setup create** writes the operator
profile (see *Before first use* and **OPERATOR PROFILE**); then connect the server to an MCP client; with
Claude Code:

    claude mcp add --scope user diwall-browser -- mcp-server-diwall-browser

The installation, the browser, the encrypted directory and every refusal code are described in
the operator guide (see **FILES**).

# TOOLS

The server offers seventeen tools to the model.

**status**
:   What is configured, open, attached and allowed, and what blocks. It works with nothing configured. When something blocks, `next_command` names the setup sub-command that lifts it (a profile that is missing or unreadable, the encrypted directory, the browser, a setting not yet accepted).

**list_tabs**, **open_tab**, **close_tab**
:   The tabs of this server. The server works only in the tabs it opened, never in a tab of the operator.

**navigate**
:   Load an http or https address in one of its tabs. An address of a site that the origin policy does not admit is refused before any request leaves (`origin_not_allowed`); with `discovery`, the operator is asked first.

**observe**
:   Return the image with numbered marks, the accessibility tree and the list of elements. The marks hold for that observation only.

**click**, **fill**, **select_option**, **press_key**, **scroll**, **handle_dialog**
:   Act on an element named by its mark. A sensitive field is filled only from a credential file (**fill** with *credential_ref*), never from a text, and a password enters only a sensitive field. A click, a key and a text are cancelled if the page changes the target at the last instant. Accepting a **confirm** or **prompt** dialog asks the operator for confirmation. The *intent_category* `submit`, declared on the last click or Enter that sends something to a third party, opens the confirmation window too. A refused click names its cause in *server.cause* (the tab is behind another or the window is reduced, the page moved under the pointer, something covers the element); in a tab behind another, **scroll** moves the view without the wheel and says so. **fill** with *typing* `keys` sends each character as a key press, for an editor that saves only after real keys; *at_focus*, on **fill** and on **press_key** with Enter, targets the element that has the focus when no mark exists for it (never a frame); **scroll** with *hover* rests the pointer on a marked element so that what the page draws on hover gets marks.

**wait**
:   Wait for the load of the page, a text or an element. Like **scroll**, it is refused on a tab that shows a site the operator has not admitted, whatever is waited for.

**save_evidence**
:   Keep a capture in the encrypted directory.

**save_page**
:   Keep the whole content of a page, or a conversation of AI Studio or Qwen, in the encrypted directory: the server scrolls the page from top to bottom and writes a file, `markdown` by default or `html`, without the text passing through the model. `region`, with the values of `observe`, keeps one landmark of the page: `main` leaves a site's menu and history out. The result gives the path, the size, the number of turns and whether the file is whole (with the reason and the count of missing characters when it is not), never the text. The value of a field, a hidden text and the content of a frame of another origin are never written.

**upload_file**
:   Put one file of the operator's deposit (`depot/` of the encrypted directory) into a file field of a page, after a confirmation window that names the file, its size, the start of its digest, the site and the destination of the form. The model never reads the file and never gets its path; one file per call (`limits.upload_max_bytes` may cap its size).

**hand_over**
:   Give a tab to the operator for a step that is theirs (a code they received, a visual challenge, a consent). A window of the server names the site and the reason the model gives; the browser comes to the front only when the operator presses **Show the tab**. Until the operator answers, every tool refuses that tab. The answer is `done`, `declined` or `timeout`, never what was typed. It needs `kdialog` or `zenity` and a screen.

Every result comes as text and as `structuredContent`, which the output schema of the tool describes. One gesture runs at a time in a tab (`gesture_in_progress`) and one confirmation window is open at a time; a call that the client abandons does nothing more; a click or a key that may have sent something is not made again on that element before the tab is observed (`gesture_already_executed`). A client that runs code over the tools is described in section 2.2 of the operator guide.

# SETUP ASSISTANT

**mcp-server-diwall-browser-setup** is a program of its own, run by the operator in a terminal. The server never
mounts, unmounts or creates anything; no module of the server imports the assistant. The assistant hands the
terminal to **gocryptfs**(1) and never reads, keeps or passes on the password. Its messages follow the *language* key of the operator profile, then the locale of the session; its codes
in English. With no sub-command it runs **check**. The package installation ends on a message, in the language of the system (English when it is none of French, German, Spanish and simplified Chinese), that names the two ways to the normal level: the menu entry “Diwall MCP: secure my workstation” and **mcp-server-diwall-browser-setup normal**. That message only says: the script of the end of the installation runs without a user or a screen, opens nothing and changes nothing on the workstation.

**check** [**\--json**]
:   Reads the machine and changes nothing; it needs neither a terminal nor a password. Reports the mechanism
    (**gocryptfs** on Linux), **fusermount3**, `/dev/fuse`, the install command of the package manager (`apt`, `dnf`,
    `zypper` or `pacman`) when something is missing, the closed **gocryptfs** volumes found in the usual places, the
    mounted volumes of another kind (LUKS, eCryptfs, EncFS, CryFS), which the server does not support, the operator
    profile and the state of its volume, the browsers found (with the install command of one when none is found), the swap area, present or absent (its encryption is not determined), the
    terminal and the screen, says in one line whether the normal level is in place (the account `diwall-mcp` exists or not) with the command and the menu entry that put it in place, and ends on the next command. **\--json** prints the same report on one line, the level under `level`.

**isolation** [*ACCOUNT*] [**\--port** *PORT*] [**\--json**]
:   Run from the account of the model, read-only: tries the ten routes by which a model reaches a secret (encrypted
    directory, browser profile, debugging port, a listener in place of the browser, server profile and unit, journal,
    confirmation window, memory, keyboard and startup files, administration) and says for each `closed by the kernel`,
    `closed by the server`, `open`, `not measurable from here` or `not applicable`, then the level reached. *ACCOUNT* is the
    account the server runs under (`diwall-mcp` if it exists, else the current account). It writes nothing, asks for no
    password, starts no **sudo**.

**normal** [**\--retirer** | **\--remove**] [**\--pause**]
:   Puts the normal level in place from a starting workstation, or takes it away. It needs a terminal, an administrator
    account and a Debian, Ubuntu or derived system; it says in three lines the level you have, the level aimed at and what it
    changes day to day, lists what it will create (the account `diwall-mcp`, its encrypted directory, the access of that
    account to your screen, the bridge to the server, the rule that closes the debugging port to every other account, its
    browser), asks for your agreement, then runs eight announced steps and ends on the report of **isolation** and the line
    to give to the MCP client. **sudo** and **gocryptfs** ask for their passwords themselves; the command reads, keeps and
    passes on none. Run again it resumes where it stopped. **\--retirer** undoes exactly what it made, after you type a word
    that it gives, the encrypted directory being deleted. **\--pause** waits for Enter at the end. The messages follow the
    language of the profile, then of the system (English, French, German, Spanish, simplified Chinese), and the command writes the language of your session into the profile of the reserved account. The menu entry “Diwall MCP: secure my workstation” runs it.

**create** [**\--temporary**]
:   Makes a volume, the directories of the server in mode 700 and the operator profile, written only once the volume
    is seen mounted, with the settings of a new installation (every site, no confirmation window, no ceiling: see **OPERATOR PROFILE**). **\--temporary** makes the volume under `$XDG_RUNTIME_DIR`, which must be
    memory, and refuses otherwise. Without it the volume is `~/Vaults/Main.enc`, opened on `~/Vaults/Main`. On a processor without AES instructions the volume is created with the `-xchacha` option of **gocryptfs**.

**create** **\--crypt-dir** *DIR* **\--mount-dir** *DIR* [**\--browser** *FAMILY*]
:   The same, for other absolute paths. A *DIR* that already holds a **gocryptfs** volume is opened, not initialised.
    *FAMILY* is `chrome`, `chromium`, `brave` or `opera`; by default the first one found. A profile whose volume is open,
    closed but present or unreadable is never replaced; the volume paths of a profile whose volume is gone or is not
    **gocryptfs** are replaced, and its sites kept.

**open**
:   Opens the volume of the operator profile.

**browser**
:   Starts the browser on the profile kept in the open volume, detached from the terminal, with
    `--user-data-dir` and `--remote-debugging-port`. It refuses unless the volume is open, and it refuses (`profile_dir_of_another_browser`) a profile directory that carries the mark of another product than the declared family, such as the `Local State` of Opera in a directory declared `chromium`. It needs no terminal and reads no password, so a model that has a shell launches it itself. It then waits for the debugging port (ten seconds, forty on a new Google Chrome profile) and says when it answers or why it may not: on a new profile Google Chrome shows its terms of use first and keeps the port closed until the operator accepts them, and the server never accepts for the operator. The browser starts with `--password-store=basic`. The output ends on the two steps that remain.

**close**
:   Stops the browser, waits for it to end, then unmounts with `fusermount3 -u`, never lazily; with Opera it also stops the update helper that Opera starts when it exits. A trial volume is
    destroyed.

**permissions** [**\--show** | **\--mode** *MODE* | **\--site** *ORIGIN* **\--mode** *MODE* | **\--example** **account-that-matters**]
:   Says the permission setting in force in plain words and sets it. With no option, in a terminal, it offers three choices, `Free`, `Ask me before acting` and `Read only`, for every site and then site by site, or "like the rest"; it copies the profile to `profile.json.bak-<date>`, writes it by replacement and says again what will pass without a window. `Free` writes what a new installation writes, acknowledgement included. **\--show** writes nothing and needs no terminal. **\--mode** *MODE* (`manual`, `read_only` or `dont_ask`) tightens without a question. The one form without a terminal that opens anything is **\--site** *ORIGIN* **\--mode** `accept_submits` or `session`, for one exact origin: it writes that site's rule after copying the profile to `profile.json.bak-<date>`, writes no acknowledgement (the server stays in `manual` until the operator accepts the window that the first concerned gesture opens) and refuses `bypass`, `"*"`, a wildcard, more than one site and a profile that would let a payment, a deletion or a change of secret through without a window (`site_not_exact`, `one_site_only`, `red_list_open`). **\--example** **account-that-matters**, in a terminal, asks for the sites to allow, says in one sentence each what changes and, when the operator types the word it asks for, copies the profile and writes it: those sites only, a window before each send, question of a page, file, payment, deletion and change of secret, with two answers, and no `limits` block, so that every bound goes back to the value of a profile that does not write it (`no_terminal`, `example_no_site`).

**allow** *ADDRESS*
:   Adds one site to `allowed_origins` of the operator profile, for a profile under `strict` or `discovery`, without editing JSON. A whole address is cut down to its origin, a site already listed is not written twice, a subdomain wildcard, a user name or a scheme other than `http` and `https` are refused (`invalid_origin`). It needs a terminal (`no_terminal` otherwise), rewrites nothing else of the profile and leaves the origin policy as it is; the server reads the site at its next call.

**language** *CODE*
:   Writes the *language* key of the operator profile (`auto`, `en`, `fr`, `de`, `es` or `zh`), the language of the assistant, of the refusals of the server, of the marks of a saved page and of the help of **mcp-server-diwall-browser-credential-create**. Said again, a profile that already has it is not rewritten; the file is replaced atomically in mode 600 and the server reads it at its next call.

**create**, **open**, **close** and **allow** refuse with `no_terminal` when they have no terminal, and so does **permissions** with no option. A refusal is one
line, `refused CODE: message`, on the error output; the codes are in the operator guide.

# OPERATOR PROFILE

The server reads the operator profile on every call, so a change takes effect without a
restart. It is a JSON file found at `$XDG_CONFIG_HOME/mcp-server-diwall-browser/profile.json`,
or `~/.config/mcp-server-diwall-browser/profile.json` when `XDG_CONFIG_HOME` is not set, or at
the absolute path named by the variable `MCP_DIWALL_BROWSER_PROFILE`. The file is in mode 600
and its directory in mode 700; the server refuses it otherwise (`profile_invalid`). The file
holds no secret. A key that this version does not know is refused too, never ignored: the message names the key and its place, the version of the server, that the key may come from a newer version, and the command **mcp-server-diwall-browser-setup check**, which prints the complete schema that this version reads.

`schema_version`
:   Always `1`.

`secrets_dir`
:   Where the encrypted directory is open (absolute path).

`secrets_crypt_dir`
:   The encrypted directory on disk (optional).

`allowed_origins`
:   The sites the server reads, acts on and goes to: origins, or subdomain wildcards such as `https://*.example.invalid`. Under the `strict` policy, no other address is opened, and of any other page only the origin is returned.

`origin_policy`
:   `strict` (what a profile without the key does; a new installation writes `open`), `discovery` (the operator answers a window for each origin the list does not hold: `Do not allow`, `This time only`, `While the browser is open` or `Always`) or `open` (every public site; local addresses and names stay on the list unless `open_local` is `true`; the debugging port of the browser stays refused). `check_destinations` (`true` when missing): a write of a page to a site outside the list asks for a window; with `false` your decision is about the site of the tab. With `discovery` the window comes before the model goes to an address, and a refusal holds for the session. Any other value is refused.

`confirm_each_change`
:   Origins of `allowed_origins` where every change asks for a confirmation.

`local_model_origins`, `declarations`
:   Statements of the operator, shown by **status** and used for nothing else.

`browser`
:   `family` (`chrome`, `chromium`, `brave` or `opera`), `profile_dir` (the `--user-data-dir` of the dedicated profile) and `debug_port` (from 1024 to 65535, 9222 by default).

`limits`
:   `min_action_delay_ms` (250 by default), `max_actions_per_session` (1000), `max_pages_per_session` (200) and `max_unprompted_per_hour` (30: the gestures other than `edit` that go through without a window in a sliding hour); the values in brackets apply when the key is missing, `0` means no ceiling, and a new installation writes `0` for the three. A ceiling that is reached names the key to raise in `server.error.limit_key`; raising it acts at the next call. Every other bound of size, count, duration or width is a key of `limits` too: a new installation sets none on size or count and keeps a few protections; the operator guide, section 5, lists them all.

`upload_dir`
:   The deposit of files that **upload_file** may send: an absolute path inside the encrypted directory, `depot/` of the server's directory by default (optional).

`label`
:   The name of the profile, lower-case letters, digits or `-`, at the end of every window title and in the refusals and **status** (optional).

`permissions`
:   `mode`, what the server does with a gesture it detects: `read_only`, `manual` (when missing; a new installation writes `bypass`), `accept_submits`, `session`, `dont_ask` or `bypass`; `rules`, rules that give a site its own mode (`origins`, then `mode`, or lists of categories `allow`, `ask`, `ask_once` and `deny`); a setting that removes windows acts only after the operator acknowledges it (the guide, section 5), unless `require_ack` is `false`, as a new installation writes; `wait_s`, how long a confirmation window waits, from 0 to 86400 seconds (0, the default: until the operator answers); `notify_command`, a program started when a window opens, as a list whose first element is an absolute path (optional). The program must belong to the operator or to root, and neither it nor its directory may be writable by the group or others.

A key that would configure the locked actions (payment, deletion) is refused: only the code
decides what is locked. A complete example is in the operator guide.

# CONFIRMATION

The window opens for the gestures that the permission setting asks about: a profile without the `permissions` key, `Ask me before acting`, or a rule. A new installation asks nothing.

Before a payment, an irreversible deletion or a change of secret, before a send that the model declares (`submit`), before every file that **upload_file** sends, and before every change on an
origin of `confirm_each_change`, the server opens a window titled `Diwall MCP` and the category (and the `label` of the profile), by **kdialog** or **zenity**. Its first line says the site the assistant wants to act on. Its answers are `Do not allow` (the default: Enter, Escape, a closed window; `confirmation_denied`), `This time only`, `While the browser is open` (every gesture on that site goes without a window until the browser or the server stops) and `Always` (the server writes the rule `{"origins": ["…"], "always": true}` of that site in the profile, after a backup; no tool that the model calls writes it). Only the first two are offered when a list `ask` of a rule or `confirm_each_change` keeps the window, at the hourly ceiling, while a setting waits for its acknowledgement, and by the client's own form. The window waits until the operator answers, or `permissions.wait_s` seconds when the profile sets it (`confirmation_expired`); a call the client gives up closes it. A mode or a rule can let a gesture through without a window, or refuse it without one (`permission_denied`); the operator guide gives the modes. `permissions.notify_command` is started when a window opens, with `DIWALL_MCP_LABEL`, `DIWALL_MCP_ORIGIN`, `DIWALL_MCP_CATEGORY` and `DIWALL_MCP_WAIT_S`. It needs a display in the
environment of the server (`DISPLAY` or `WAYLAND_DISPLAY`); **status** reports the channel in
`confirmation_channel`.

The server also holds, from just before a click, a key, the choice of an option or the answer to a dialog until half a second after the page falls silent (three seconds at most), the requests that write (any method other than **GET**, **HEAD** and **OPTIONS**, a beacon, a form that posts): they receive one decision for the gesture, as a declared send (`submit`), whether or not the model declared it, and they fail on the browser's side when the operator refuses. A write to an origin outside `allowed_origins` asks for a window in every mode, `bypass` included (`The page also sends information to: …`, which names its host), except for a site the operator answered `While the browser is open` or `Always`, and with `check_destinations` `false`. The result and the journal carry `write_detected`, `write_to_unlisted_origin` and `declared_category_contradicted`, and `destinations`, which names where the writes go (`unlisted`, `listed`, `more`: the origins only, at most four, the others counted), also under `permissions.last_request` of **status**. A request **GET** is not held, nor is a request **POST** that only reads (a GraphQL query that the page declares and sends to its own origin, outside a site set to `read_only`); **fill**, **scroll** and **wait** are not held either. The result of a gesture says whether it reached the page (`executed`) and, when it did, what left the browser (`effect`: `sent`, `not_sent`, `partial`, `unknown` or `none_seen`) and what the site answered (`answer`: `answered`, `rejected`, `failed` or `none_seen`); each line of `write_detail` ends with the state of its requests, `sent`, `failed` or `interrupted`, and the status code of the answer when it was seen. A write that a service worker sends itself is neither held nor seen; what leaves by a WebSocket or a shared worker is not held, and `effect` then says `unknown`.

# CREDENTIAL IMPORT

**mcp-server-diwall-browser-credential-import** converts a credential file of another format,
kept in the open encrypted directory, into a file the server reads, inside its own process and
without showing any value. Run it yourself, in your shell, with the encrypted directory open.

**\--source** *FILE*
:   Absolute path of the old file, under the encrypted directory. Required with **\--name** unless **\--source-dir** is given.

**\--name** *NAME*
:   Label of the new file, which becomes `NAME.json` in the `credentials/` directory.

**\--origin** *ORIGIN*
:   A full origin (`https://host`, with a port if it is not the default one). May be repeated. Without it, each host of the old file becomes `https://host`.

**\--source-dir** *DIR*
:   Absolute path of a directory of old files; each file ending in `.json` is converted in turn. Excludes the three options above.

It prints one line of JSON per file on its standard output. Only the user name and the password
are carried over; a second factor is not. It overwrites nothing and deletes nothing.

# CREDENTIAL CREATION

**mcp-server-diwall-browser-credential-create** writes a credential file whose password it generates, inside its own
process, and shows it nowhere. Run it yourself, in your shell, with the encrypted directory open.

**\--name** *NAME*
:   Label of the new file, which becomes `NAME.json` in the `credentials/` directory. A name already taken is refused.

**\--origin** *ORIGIN*
:   A full and exact origin (`https://host`, with a port if it is not the default one, no path). Required; may be repeated.

**\--username** *VALUE*
:   The user name of the account.

**\--generate-password**
:   Required. Generates a 32-character password. No password is ever given on the command line.

**\--help**
:   Prints the usage and exits with 0.

It prints `created: NAME` on its standard output, opens no connection and writes the file in mode 600.

# ENVIRONMENT

`MCP_DIWALL_BROWSER_PROFILE`
:   Absolute path of the operator profile, in place of the standard place.

`XDG_RUNTIME_DIR`
:   Where the setup assistant keeps a trial volume: memory, destroyed at the stop of the machine.

`XDG_CONFIG_HOME`
:   Base of the standard place of the operator profile.

`DISPLAY`, `WAYLAND_DISPLAY`
:   The display on which the confirmation window opens.

# PACKAGES

The server ships as native packages, installed from the folder that holds the downloaded file:

Debian 12, 13 and 14, Ubuntu 24.04 and 26.04
:   `sudo apt install ./mcp-server-diwall-browser_0.0.3-1_all.deb`

Fedora 44
:   `sudo dnf install ./mcp-server-diwall-browser-0.0.3-1.fc44.noarch.rpm`

openSUSE Leap 16.0
:   `sudo zypper install --allow-unsigned-rpm ./mcp-server-diwall-browser-0.0.3-1.leap160.noarch.rpm`

Arch Linux
:   `sudo pacman -U ./mcp-server-diwall-browser-0.0.3-1-any.pkg.tar.zst`

The package of this version was installed and tried in a virtual machine with its desktop on Debian 12, 13 and 14, Fedora 44, openSUSE Leap 16.0 and Arch Linux, and on a Raspberry Pi 4 (64-bit ARM, Debian 13); on Ubuntu 24.04 and 26.04, installation and removal are checked in a container. Ubuntu 22.04 is not supported: its Python is older than 3.11.

# FILES

`/usr/bin/mcp-server-diwall-browser`, `/usr/bin/mcp-server-diwall-browser-credential-create`, `/usr/bin/mcp-server-diwall-browser-credential-import`, `/usr/bin/mcp-server-diwall-browser-setup`
:   The four commands.

`/usr/lib/mcp-server-diwall-browser`
:   The program and its Python virtual environment, created by the package at installation, which needs a network connection for that step.

`/usr/share/doc/mcp-server-diwall-browser/examples/`
:   Complete example profiles: free, as version 0.0.2, as version 0.0.1, and for an account where a mistake costs something.

`/usr/share/doc/mcp-server-diwall-browser/OPERATOR_GUIDE.md`
:   The operator guide: installation, browser, encrypted directory, profile, credentials and refusal codes.

`~/.config/mcp-server-diwall-browser/profile.json`
:   The operator profile.

*secrets_dir*`/mcp-server-diwall-browser/`
:   Written by the server in the open encrypted directory only: `credentials/`, `browser-profile/`, `journal/operations.jsonl`, `evidence/`, `downloads/` and `run/tabs.json`. It creates `depot/` there too: you put in it the files that **upload_file** may send.

# EXIT STATUS

**mcp-server-diwall-browser** exits with 0 when the MCP client closes its input. A refusal of a
tool is a result returned to the client, with a code, not an exit status.

**mcp-server-diwall-browser-credential-create** exits with 0 when the file is written and with 1 otherwise, after printing
one line `error: CODE` on its error output.

**mcp-server-diwall-browser-credential-import** exits with 0 when every file is carried over and
with 1 otherwise, after printing one line `error: CODE` on its error output.

**mcp-server-diwall-browser-setup** exits with 0 when the command is done, with 1 after a refusal, which it prints as
one line `refused CODE: message` on its error output, and with 2 when its command line is not understood.

# SEE ALSO

**gocryptfs**(1), **fusermount3**(1), **kdialog**(1), **zenity**(1)

Project: <https://github.com/RonanDavalan/mcp-server-diwall-browser> and
<https://mcp-diwall.davalan.fr>

# AUTHOR

Ronan Davalan. The other contributors are listed in `CONTRIBUTORS.md`.
