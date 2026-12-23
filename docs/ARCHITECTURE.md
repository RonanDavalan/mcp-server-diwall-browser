# Architecture

Why the server is built the way it is. How to install and run it is in
[OPERATOR_GUIDE.md](OPERATOR_GUIDE.md).

## Two layers

```
language model, through its MCP client       reads, decides, explains to the operator
        │  MCP over standard input and output: 17 tools
mcp-server-diwall-browser                    eyes and hands: observes, acts, refuses
        │  Chrome DevTools Protocol, 127.0.0.1 only
the operator's browser                       dedicated profile, authenticated sessions

beside the server:  encrypted directory      credentials in; journal, evidence, downloads out
                    confirmation window      kdialog or zenity, answered by the operator
```

The model brings the judgement; the server brings what the model cannot have alone: the same
image and accessibility tree the operator sees, gestures in the operator's own session, and the
refusals that do not depend on the model's judgement.

## One step

1. `open_tab` or `navigate` loads a page in a tab the server owns, once the origin policy has admitted the address.
2. `observe` reads the page: the server takes a snapshot, numbers the elements it can act on with
   marks, draws the marks and the masks on the image, and returns the image, the tree, the
   elements and a `snapshot_id`.
3. The model names a mark of that snapshot in `click`, `fill`, `select_option` or `press_key`.
4. The server counts the action against the ceilings, finds the browser node behind the mark,
   checks that it is the same node, still in the page, at the point it will touch, and that the
   page is on an origin that the origin policy admits. The gate decides whether the action is locked (payment, deletion,
   secret change). A locked action is journaled and captured first, then, when the operator's permission setting asks, the confirmation window
   asks the operator; the identity is checked again, the gesture is made, the server waits for the
   load it started, and captures again.
5. The result leaves through the single exit point, which redacts it and separates what the server
   states (`server`) from what the page contains (`page_content`). It goes out as text and as `structuredContent`, which the
   schema of the tool describes. The journal gets one line.

## Modules

| Module | Role |
|---|---|
| `__main__` | entry point: hardening, logging to standard error through redaction, the server over standard streams |
| `hardening` | core files off, umask 077 |
| `origin` | parsing, normalising and comparing addresses and origins; the subdomain wildcard, a type of its own |
| `origin_policy` | the one place that decides whether an origin is read, acted on or gone to: the list, the `strict`, `discovery` or `open` policy, the window of an origin the list does not hold, what a session admitted or refused |
| `output` | the single exit point: redaction, envelope, `server` and `page_content` kept apart |
| `sensitive_field` | the predicate that says a field is sensitive |
| `confusables` | the one folding of a text of the page before it is compared with a word: lowercase, no accents, the letters of another alphabet that look like a Latin letter read as that letter |
| `mount` | whether the encrypted directory is mounted as expected, and every path inside it |
| `credentials` | reading credential files, resolving one for an exact origin, the origins a value may leave toward, and the schema other code may ask |
| `credential_create` | an operator command, outside the server: writes a credential file whose password it generates, showing it nowhere |
| `credential_import` | an operator command, outside the server: converts an old credential file, or a directory of them, to the schema, showing no value |
| `setup` | an operator program, outside the server and imported by none of its modules: reads the machine, creates or opens the gocryptfs volume, writes the operator profile, sets its permission modes, adds a site to its list of allowed sites (`allow`), starts the browser on its profile, waits for its port and closes both; the terminal goes to gocryptfs, which alone reads the password |
| `isolation` | part of the operator program `setup`, outside the server: tries from the account of the model, read-only, the ten routes to a secret and gives the level reached |
| `normal` | part of the operator program `setup`, outside the server: puts the normal level in place from the starting workstation (account `diwall-mcp`, its encrypted directory, access to the screen, bridge, rule of the debugging port, browser), step by step, each read from the real state so that a second run changes nothing, and takes it away on `--retirer`; the commands, the files and the state of the workstation are given to it, so each step is tested without touching the system |
| `journal` | the audit journal, one JSON line per call |
| `operator_profile` | reading the operator profile; with `confirm`, the only modules of the server that read the environment |
| `profile_watch` | the trace of a change of the origin lists, of the origin policy or of the permissions of the profile: the comparison, the origins last seen, the notice |
| `cdp` | the DevTools client, its list of allowed methods and its constant scripts |
| `browser` | attachment checks, tabs the server owns, navigation, dialogs |
| `browser_product` | the family the profile declares against the product found (Opera by its user agent) and the mark a profile directory carries |
| `focus` | where the keyboard focus is: role, mark and the name the browser reads, for `observe` |
| `perception` | snapshot, marks, tree, image, masks, what is kept under the caps, waiting for a text or an element |
| `observation_filter` | the optional `region`, `contains` and `role` of `observe`: they shrink the tree and the elements, reading only lines already redacted |
| `page_sites` | the sites whose conversation `save_page` reads turn by turn and the marks of each, measured on the real page: constants of the code, never a selector of the model |
| `page_markup` | the visible text of a page as blocks (paragraphs, headings, lists, tables, code), by turn or for the whole page, never a field value or a hidden text, and its two renderings, `markdown` and `html` |
| `page_saver` | the walk of a page from top to bottom for `save_page`: the readings merged, each turn kept once in the order of the page, the ceilings, `complete` and its reason, the file written |
| `reading` | the whole visible text of a page for `observe` with `include: ["text"]`: blocks with their line breaks, never a field value, under the profile ceiling; the text of the frames of the same origin |
| `bounds` | the limits of the profile that the operator may set, read where each one applies; it imports nothing of the package |
| `gate` | the locked categories, their detection, the ceilings |
| `confirm` | the confirmation: text of the window, native window or client's request |
| `permissions` | what the server does with a gesture it detects: the six modes, the rules by site, the acknowledgement of a setting, the accords of the session and the ceiling of gestures without a window |
| `actions` | click, fill, select an option, keys, scroll, dialogs, through one pipeline |
| `tab_state` | the file of the tabs the server holds, so that the next run can close those a stopped run left open |
| `evidence` | captures and downloads written in the encrypted directory |
| `upload` | the deposit of files that `upload_file` may send: its directory, its checks, its listing |
| `version` | the version of the installed package, read in one place: `status` says it, and so does the message of a profile that holds a key this version does not know |
| `write_guard` | holds the requests of a tab for the time of a gesture, so that what the gesture makes the page send is decided once: the writes wait, the reads go on; and, while a credential is typed in a document, fails every write of that document toward an origin the file does not name; it also reads the status code of the answer to each write it releases, and nothing else of that answer; the document also receives a content policy for its forms and its WebSockets, and the shared workers of the site are confined to the origins of the file |
| `guide` | the text the model reads when the session opens |
| `gestures` | what holds between calls: one gesture per tab, and the activations that are not made again before an observation |
| `result_schema` | the output schema of each tool, short because some clients show it to the model |
| `server` | the factory of the server, its dependencies, the browser session, the journal of every call |
| `tools/` | one file per tool, each through the exit point |
| `i18n/` | the sentences the operator reads, one file per language, and the choice of the language; it reads nothing and starts nothing |

Each security check exists in one module only; a second module that needs it calls the first.
Tests check this, and that no tool bypasses the exit point.

## Safeguards

- Loopback: the server attaches only if every socket on the debugging port listens on loopback
  (read in `/proc/net` at each attachment), if the declared profile is not the browser's default
  one, and if the browser announces a debugging address on that same loopback port.
- Allowed origins and origin policy: under `strict`, an address outside the list is not opened, and a page outside it is neither read nor acted on; only its
  origin is returned. Under `discovery` the operator answers a window for each new origin, and under `open` every
  public origin is admitted, local addresses and names too only with `open_local`. A new installation writes `open` with `open_local`, the `bypass` mode and no ceiling; a profile without those keys behaves as `strict` and `manual`. An entry is an origin or a subdomain wildcard (`https://*.example.invalid`), written by the
  operator; a wildcard widens reading and acting, never typing. A credential is typed only on the
  exact origin its file names, and a file that lists a wildcard is refused.
- Locked actions: payment, irreversible deletion and secret change are detected from a vocabulary
  written in the code in five languages, Chinese among them, and from card fields. Heuristics and the model's `intent_category` can only
  add a lock; nothing removes one, and the operator profile cannot configure them.
- Confirmation: when the permission setting asks, an action waits for the operator's answer in a window the server opens.
- Typing: for the time of a text, a password or an Enter key, the frames of the document are hidden with `display: none` and shown again as they were, and an input that no listener of the document saw reach its field is refused with `element_obscured`, never answered `ok`.
- A step that is the operator's: `hand_over` asks in a window of the server, brings the tab to the front on the operator's click only, and the tab registry refuses that tab, and the windows it opens, to every tool until the operator answers; the answer says how it ended and never what was typed.
- Files: `upload_file` sends a file only from a deposit that the operator fills inside the encrypted directory, one file per call, after the window that the permission setting asks for, which names the file and the site; the model never reads the file and never gets its path.
- Fail closed: an unreadable mount table, a mask that cannot be drawn or a journal that cannot be
  written ends in a refusal, never in a weaker check.
- Between calls, which matters when a client runs code over the tools: one gesture at a time in a tab, one window open at a time, a call that the client abandons does nothing more, and a click or a key that may have sent something is not made again before the tab is observed.

## Why a DevTools client written by hand, with a list of allowed methods

With a general automation library, what the server can send to the browser is what the library can
send. With its own client, it is a list of 43 methods in one module, and a test compares it with
every method name in the code. Scripts are sent only from a table of constant texts, and they run in a world of their own that the page cannot reach (an isolated
world: a page that redefines `matches` or `contains` changes nothing for them); the arguments
of a tool travel in the protocol's `arguments` field and are never formatted into a script.

## Why a mark is the browser's node, not a rank

A mark is bound to the browser's node for that element in that snapshot. A rank ("the third
button") moves when the page inserts a banner or a line, and the same number then designates
another element, possibly a payment button. Bound to the node, a moved or replaced element is
refused (`element_stale`) and the model observes again.

## Why masks and marks are drawn on the image by the server

Drawn inside the page, an overlay can be moved, hidden or read by the page's own scripts. Drawn on
the captured pixels, a mask covers what the server measured, and a value under it cannot be
recovered from the image; if one mask cannot be drawn, no image is published. The marks match the
boxes of the snapshot the server checks against when the model acts. Every box is in CSS pixels:
the snapshot's device pixels are divided by the ratio of the browser's two viewports, so a mask
sits on its field at any screen scale; with no such ratio the page is refused, not read at scale 1.

## Why a layer above the page is kept first

Where `limits.max_marks` or `limits.max_tree_lines` is set, an observation holds no more than that. A consent banner fixed over the view
comes late in the document: in document order it was cut, and the elements under it were offered
as if a click could reach them. Under the caps the server keeps, in order: what belongs to a layer
above the page (a dialog, a modal node, a fixed or sticky node painting over content in view); what
is in view and clear; what is in view under a layer (`covered`); the rest. The layer's tree lines
come first under an overlay line. Layers are told from the snapshot alone, by paint order and
pointer events, with no call per element; a fixed container around the whole page is not one.

## Why the confirmation is a native window

The MCP client acts for the model and may answer a request by itself. A `kdialog` or `zenity`
window, started by the server without a shell, shows the state read in the browser at that moment
and is answered by a person. Its first line says what is validated; its default answer, given by Enter, Escape and a
closed window, is `Do not allow`, which does nothing; it waits for the answer unless the operator's profile sets a
deadline, and a call that the client gives up closes it. The client's own request (elicitation) is used only when the operator declares
that the client never answers it by itself.

## Decisions set aside, and what would reopen them

- A tool of the server that runs code written by the model (Code Mode inside the server): one call would cover gestures that the gate judges one by one, beside authenticated sessions. Would reopen it: nothing; the client may run the code, and the server judges each call.
- Playwright or a similar library: the list of what the server sends would be the library's.
  Would reopen it: a browser whose debugging protocol the hand-written client can no longer speak.
- A tool that runs a script: it would bypass marks, identity checks, the gate and the masks, and
  read anything a page holds. Would reopen it: an operator task the tools cannot do, and then as a
  new constant script in the client, not as a script chosen by the model.
- Reading a frame of another origin: it is another site, often a payment or an advertising one, and a card field inside it must stay out of sight; reading it would send the model a page outside the allowed origins, and the image could not place its masks. Its area stays masked and its content unread, whatever the allowed origins. Reading the text of a frame of the same origin is done, apart and without marks: on Chrome 157.0.8103.78, the snapshot of the browser holds the document of a frame of the same site (even on another port) and does not hold that of a frame of another site, whose content is another process. Acting inside a frame (marks, clicks, fills, masks placed with the frame's offset) is not done. Would reopen it: a site of the allowed origins whose needed action lives in a frame of the same origin.
- A network transport: a listening port can be reached by any local process; standard streams tie
  the server to the client that started it. Would reopen it: an MCP client the operator needs that
  reaches servers over the network only.
- Raising the caps: they keep what the model receives bounded. Would reopen it: a page whose only
  layer is cut under the present ranking.
- The old credential format read by the server: its schema is strict so that a file is never read
  as something it is not. Would reopen it: a format the operator cannot convert once.
- A tool that converts credentials: the model would be handed the path of a file of secrets, and its
  answers go to its provider; the command runs in the operator's shell. Would reopen it: an
  operator with no shell, and a way to keep the values out of the model's session there.
- A second path of resolution, for the old format: two rules binding a credential to an origin are
  two places to fix. Would reopen it: nothing; `resolve` stays the only reader of the one schema.
- A browser context of the server's own, so that the download refusal stays in the server's tabs:
  its tabs would not share the operator's authenticated session, which is the reason for the
  project. So while the server is attached, the operator's own downloads are refused too. Would
  reopen it: a browser that accepts the download setting for one tab alone, which is not confirmed.
