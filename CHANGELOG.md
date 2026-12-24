# Changelog

Generated from the changelog of the packages. Do not edit by hand.

## 0.0.4 — 24 Dec 2026 01:24:10 +0100

- Fewer refusals that nothing justified: a name that grows under the pointer, a prompt that turns, a label projected through a slot, an editable area without a role and a name made by an icon are accepted; a name that changes into another action is still refused.
- observe returns a page whose body has no height, costs less on long pages and takes a role filter; an editor whose label makes it sensitive is masked everywhere.
- A clickable card that holds its own text and one button has its own mark.
- save_page says incomplete when a line it read is missing from the file, keeps a counter that runs on the page once, reads a conversation that opens at its end, masks a sensitive editable area inside a block of code, keeps the spaces around links, takes a region, and says why a wheel goes unanswered.
- A send says what the site answered (server.answer, the status code of each write), and not_sent is said only when no other way could have sent.
- Seventeenth tool, hand_over: give a tab to the operator for a step that is theirs.
- mcp-server-diwall-browser-setup permissions --example account-that-matters: the named sites only, a window before each send, no bound lifted. A new installation is unchanged.
- Security: a credential is not typed when a form, one of its buttons or an open WebSocket of the page leads to a site its file does not name, whatever the writing of the address; while the document lasts, its forms, new windows included, its new WebSockets and the shared workers of the site reach only the sites of the file. A shared worker that the browser refuses to limit is closed.
- Security: a form sent to a new window is decided before the gesture; a write that a site sends on to another site (307, 308) is decided for that site; a form that changes while the window is open does not go out.
- Security: a POST passes as a read only with the keys of GraphQL and nothing else, the keys of Meta count on the sites of Meta only, and read_only has no such tolerance elsewhere. The browser that setup starts has no fetchLater.
- effect says unknown, with the notice unseen_send, when something may have left by a WebSocket, a shared worker or a window opened by a script.
- The confirmation window names the other sites that receive something, and shows the whole question of a page. For the Enter key, it names the site that the default button of the form sends to.
- A field is masked when its label alone says it is sensitive, in five languages, unless its type says that it holds something else, such as an e-mail address; a security code that a site sends you no longer passes for the one of a card; a token inside an address carried by another address is redacted, encoded twice too; a word cut by an invisible character or written letter by letter locks the action like the word itself.
- A file that you download yourself between two gestures is not told to the model, and downloads close when the encrypted directory does. upload_dir refuses the saved pages and any directory that holds those of the server.
- A launch of the server no longer writes a warning of a dependency on the error output.

## 0.0.3 — 18 Dec 2026 12:00:00 +0100

- A new installation is free: mcp-server-diwall-browser-setup create writes a profile that opens every site, this machine and its network included, opens no confirmation window and sets no ceiling. An installation in place keeps its behaviour: an update does not rewrite a profile, and a key that a profile does not hold keeps the meaning it had.
- No bound of its own stays: every limit of size, count, duration or width is a key of limits in the profile, 0 lifts it, and a new installation writes those of size and count open (it keeps a few protections: free disk space, the pause between two actions, the wait for a frozen browser, the steps of a page without an end, the five seconds of the file chooser and the shortening of very long texts in the confirmation window). A file of any size is attached, a download of any size arrives, a page image keeps its width, scroll and save_page follow a long page to its end, deeply nested pages are read. An installation in place keeps its former values.
- The confirmation window and the window of a new site offer four answers: Do not allow, This time only, While the browser is open and Always. Always writes the rule of the site in the profile, after a backup.
- mcp-server-diwall-browser-setup permissions offers three choices: Free, Ask me before acting and Read only.
- New profile keys: open_local, check_destinations and permissions.require_ack. A ceiling set to 0 means none. The maximum numbers of allowed origins and of rules are gone.
- Complete example profiles come with the packages: free, as version 0.0.2 and as version 0.0.1.
- limits.download_window_ms keeps a download that a page starts after a click, such as a receipt prepared after a payment (a new installation sets no deadline; 0, no window, when the key is missing).
- The commands that the server proposes (browser, open, permissions, allow, check) name its profile when it is not the standard one, so that a second browser is not started on another profile. browser does not open a second window while the port of a running browser is not open yet.
- Python 3.11 is accepted: the .deb installs on Debian 12.
- scroll: when the browser does not answer the mouse wheel within 5 seconds, the view is moved without it, in the block that scrolls at the centre of the screen, instead of failing with browser_unreachable.
- setup check and the messages of the assistant name the designated profile in the commands they propose.
- Security: a request sent by a frame of another site embedded in a page is held like the requests of the page; in 0.0.2 it left without the confirmation window.
- setup normal --remove stops when the volume stays mounted and never deletes across a mount point.
- status: the count of omitted deposit files follows the ceiling of the profile.

## 0.0.2-3 — 28 Nov 2026 12:00:00 +0100

- A refusal that falls after the gesture reached the page, because the operator or the setting refuses what it sends, says that the gesture reached the page and that the writes it started did not go out; it no longer says that nothing was executed.
- While a permission setting is not acknowledged, a refusal and status name the mode that really decides: dont_ask and read_only stay themselves. The button that refuses the setting reads Refuse (open nothing).
- The notice of a changed permission setting names the rule that was added, removed or moved, not every rule that the change shifts.
- When the audit journal cannot be written after a gesture has reached the page, the refusal says that the gesture reached it and that what it sends did not go out.

## 0.0.2-2 — 27 Nov 2026 12:00:00 +0100

- Sixteenth tool, save_page: it keeps the whole text of a page or of a long conversation in the encrypted directory, without the text passing through the model. The server scrolls the page itself, merges its readings and says whether the page was read from its first turn to its last. It writes Markdown or HTML, never a field value, hidden text or the content of a frame of another site.
- The confirmation window says in its first line who wants what, the consequence and the site, and offers Later, No and Yes. It waits without a deadline, alerts when it opens, and every decision leaves a line in the journal.
- Six permission modes, from read_only to bypass, rules per site where the most restrictive wins, a session grant and an hourly ceiling on gestures that left without a window. The command mcp-server-diwall-browser-setup permissions, and permissions --site, write them after a backup of the profile.
- Every write says where it goes: the result, the journal and status give the destination of each write the gesture made the page send, and whether it left. A write to a site the list does not admit asks for a window in every mode.
- observe returns the whole text of a page, gives a mark to the choices of a menu or a list that a gesture opened, to the image cells of a thumbnail grid and to a choice hidden behind its label, and says where the focus is. A click reaches a tab role carried by any label inside a link whose label does not take the pointer.
- Clicks, keys and choices stop on a target whose name changes under the press. A refused click says its cause. Enter follows a link as the click does. press_key accepts the Space key. fill types key by key on request. upload_file reaches the entry of a menu.
- mcp-server-diwall-browser-setup normal puts the machine at the normal isolation level in one command, and --retirer removes it; the menu of applications offers the same. The end of the installation says the entry and the command, and the report of the assistant says the level.
- setup browser starts the browser from a session without a terminal, waits for its debugging port and tells the two windows of a first launch. setup allow ADDRESS adds a site without editing the profile. The browser starts with a basic password store: the first page of a new profile loads in under a second instead of 25 seconds.
- Opera is a browser family of the server. On a processor without AES the encrypted volume is created with XChaCha20.
- Two independent audits found 29 findings: 24 confirmed and corrected with their neighbours, 5 already covered. The click checks run in a world of their own, one gesture at a time per tab, downloads have a size ceiling, names from the local network are local, recopies of a secret are masked.
- Ceilings of actions and pages per session accept 0 for no ceiling.
- Everything the operator reads is in English, French, German, Spanish or simplified Chinese: the windows, the permission setting, the refusals, the assistant and the end of the installation. The profile key language and the command mcp-server-diwall-browser-setup language choose it. The words that lock an action and the names of sensitive fields are also read in Chinese.
- Made for a client that runs code over the tools: every result is also structured content with a published schema, one gesture runs at a time in a tab and one window is open at a time, an abandoned call runs nothing more and is journaled, and an element whose activation may have sent something is refused until an observation begun after that gesture ended.
- A Chinese field name cut by an invisible sign or a punctuation mark is still masked, and the program that lists the fonts is taken only from a trusted directory.
- The guides, the READMEs, the man pages and the PDF manuals are in the five languages.

## 0.0.2 — 31 Oct 2026 14:00:00 +0100

- New subcommand mcp-server-diwall-browser-setup isolation: read-only, run from the account of the model, it tries ten routes from that account to a secret or an action, reports a verdict for each and the isolation level reached. Under a Wayland session it also tries the Wayland socket of the operator's session.
- The server refuses to attach to a debugging port held by another account, and says so with the code debug_endpoint_other_account. The setup commands browser and check no longer take any answer on the port for the browser.
- mcp-server-diwall-browser-setup close finds the main process of a Chromium whose command line was rewritten as one string.
- Fifteenth tool, upload_file: it sends files from a deposit directory of the encrypted volume, with a confirmation window on every call. A click can declare a send with the category submit, which asks for a confirmation; after a click, a key press or a navigation the server reports the origin the tab is on when it changed.
- Ceilings of 1000 actions and 200 pages per session. The guide the model reads when a session opens has seventeen rules.
- The operator guide describes the window of additional terms of service that Google Chrome opens on a new profile.
- The zenity confirmation window starts with the Cairo renderer, so that it shows when the server runs under another account than the session.

## 0.0.1 — 18 Oct 2026 16:00:00 +0200

- First packaged release: the MCP server with its fourteen tools, the credential import command, the first-launch assistant mcp-server-diwall-browser-setup, and a manual page in English, French, German and Spanish.
- The installation ends on a notice: the server does not work without an encrypted directory, the first command is mcp-server-diwall-browser-setup, a trial volume lives in memory and is lost when it is closed, the MCP client is restarted after the server is added, and the user types the password and signs in to the sites.
- An origin policy in the operator profile, strict (the default), discovery (a window asks the operator for each new origin) or open (every public site), instead of a list that only the operator edits.
- Installs under /usr/lib/mcp-server-diwall-browser/ with a private virtual environment whose dependencies are installed by pip at configuration time, at the versions the project tested. Python 3.12 or later is required.
- Removal deletes what can be rebuilt (the virtual environment and the Python bytecode). The operator profile and the encrypted directory belong to the operator and are never touched.

