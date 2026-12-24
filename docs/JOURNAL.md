# Journal

## 2026-10-02 — Repository skeleton and security foundation (no browser)

Done:

- Project skeleton: `pyproject.toml` (Python >= 3.12, `mcp==1.25.0`, `websockets==15.0.1`,
  `pillow==12.0.0`, `pydantic==2.12.5`, dev extras `pytest==9.1.1`, `pytest-asyncio==1.4.0`,
  build backend `setuptools==84.0.0`), `.gitignore`, placeholder `README.md`, `requirements.lock`.
- Entry point that refuses to start until the tools are wired: `python -m mcp_server_diwall_browser`
  exits with code 2 (`tests/test_main.py`).
- Security modules, each with its tests and counter-proofs: `hardening`, `origin`, `output`,
  `sensitive_field`, `mount`, `credentials`, `journal`, `operator_profile`.
- Code-base invariants in `tests/test_invariants.py`: core dumps disabled before a credential file
  is opened, single definition of each security function, no write outside `mount.py`, private and
  link-refusing journal files.

Proof:

```
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/python -m pytest -q          # 400 passed (Python 3.13.14 and 3.12.3)
.venv/bin/python -m compileall -q src  # no output, exit code 0
```

Remaining:

- CDP client, browser attachment, perception, gate, confirmation, actions, evidence, tools and
  server wiring; until then the entry point exits with code 2.
- `profile_dir_is_default` and the other browser-related error codes are declared but not raised
  by any code yet.

## 2026-10-02 — CDP client, attachment to the operator's browser, tab ownership (P2)

Done:

- `cdp.py`: the only module that talks to the browser. `CdpConnection` over `websockets`
  (single reader task, answers matched by integer id, events dispatched without blocking an
  answer, `wait_event` that listens from its creation). `ALLOWED_METHODS` is checked before a
  byte is sent (`DisallowedMethodError`); `Runtime.evaluate` and `Runtime.callFunctionOn` only
  go through `call_internal`, with the exact text of `INTERNAL_SCRIPTS` (empty, read-only) and
  values passed as protocol arguments. `Page.navigate` and `Target.createTarget` refuse any
  address that is not http, https or `about:blank`. Only method names, ids and error codes are
  logged; the library's frame log (which carries parameters) is held above DEBUG; the
  environment proxy is never used (`proxy=None`).
- `browser.py`: `/proc/net/tcp` and `tcp6` parsing and loopback verification, dedicated profile
  check (also under `$XDG_CONFIG_HOME`), `BrowserAttachment.attach` in the required order
  (loopback, profile, `/json/version` on 127.0.0.1 in a worker thread, announced WebSocket host
  and port, connection, `Browser.getVersion`, `Target.setDiscoverTargets`), `TabRegistry`
  (ownership, adoption of windows opened by an owned page, navigation, frame info read on every
  call, dialogs).
- Test doubles in `tests/fixtures/`: `fake_cdp.py` (WebSocket and `/json/version` on one
  loopback port, records every message), `page_server.py`, `browser_launcher.py`,
  `pages/basic.html`.
- Invariants: page scripts written only in `cdp.py` and never formatted (INV-2 extended), the
  WebSocket and the unchecked transport used only by `cdp.py`, new single definitions.

Proof:

```
.venv/bin/python -m pytest -q                       # 585 passed, 11 skipped: no browser on PATH
PATH=<dir with a chromium link>:$PATH .venv/bin/python -m pytest -q   # 596 passed, browser tests included
```

Measured against Chromium 141.0.7390.37 (headless, test profile):

- `Browser.getVersion` reports `Chrome/141.0.7390.37` (not `HeadlessChrome`).
- `Accessibility.getFullAXTree`: `frameId` is only on the `RootWebArea` node; `InlineTextBox`
  nodes have no `backendDOMNodeId`; ignored nodes have no `name` nor `properties`; the tree of
  the main frame does not include the `srcdoc` frame.
- A window opened with `noopener` still carries `openerId` (with `canAccessOpener` false); a
  window opened from a same-origin `srcdoc` frame carries the tab's target as `openerId`;
  `window.open` without a user gesture is blocked.
- A call on a vanished session answers `-32001`; the main frame id equals the target id.

Remaining:

- The kernel of the test container has no IPv6 (`/proc/net/tcp6` absent): a missing `tcp6` is
  read as an empty table only when the kernel refuses `AF_INET6` sockets.
- `ALLOWED_METHODS` was rebuilt from the needs named in the P2 prompt: the operator compares it
  with section 5 of the common base.

## 2026-10-02 — Perception: snapshot, marks, tree, image, masks (P3)

Done:

- `perception.py`: one observation reads the main document twice
  (`Accessibility.getFullAXTree`, `DOMSnapshot.captureSnapshot` of `documents[0]` only), merged
  by backend node id. A node is shown only if the tree does not ignore it and its box passes
  the five visibility conditions (box, visibility, effective opacity over element ancestors,
  2 px, on the page); a hidden node takes its subtree with it and counts once in
  `omitted_not_visible`. Elements by role (or clickable `generic`), numbered in document order,
  150 at most (viewport first); `ElementRef` for the gate, a cleaned public view for the model.
  Every `input`, `textarea` and `select` goes through `sensitive_field.is_sensitive` (via
  `ATTRIBUTE_ARGUMENTS`); a sensitive value is emptied before leaving the module; nothing under a
  field is read. Text tree of 400 lines at most. Frames are never read and are masked.
- Image: masks drawn on the full capture, reduction to 1600 px (`LANCZOS`), masks laid again,
  marks on a separate layer erased over the masks. Fail closed (no image, `capture_unavailable`)
  when a mask fails, a shown sensitive field has no usable box, or a mask box moved between the
  snapshot and the capture. `capture_masked_png` for the evidence.
- Origin gate before any read and second reading of origin and loader after; one retry, then
  `page_changed_during_capture`. Reads give up at once when a dialog opens (`browser.read`).
- `wait_for` (`load`, `text`, `element`) by light readings every 300 ms; snapshot store of three
  per tab (`snapshot_stale`).
- `browser.py`: `read`, `DialogBlocking`, `wait_loaded`, `Tab.dialog_url`, `Tab.loading`.
- Test pages `visibility`, `visibility-limit`, `sensitive`, `hostile`, `iframe`, `long`,
  `crowded`, `fields`, `drift`, `dialog`; `page_model.py` (simulated pages), a hand-written
  snapshot in `snapshots/login.json`, `raw_cdp.py` for the test-side scripts; INV-2 test
  (no detection spelling in `perception.py`).

Proof:

```
.venv/bin/python -m pytest -q                                          # 671 passed, 30 skipped
PATH=<dir with a chromium link>:$PATH .venv/bin/python -m pytest -q    # 701 passed
```

Measured against Chromium 141.0.7390.37:

- An element with `display: none` has no node at all in the accessibility tree; an
  `aria-hidden` one is there, ignored (`ariaHiddenElement`). A text node carries its parent's
  computed style. Layout bounds are in document coordinates.
- A password field shows bullets in the tree and its value in clear in `inputValue`.
- While a JavaScript dialog is open, every call on the page session waits, `Page.getFrameTree`
  included.
- `Autofill.trigger` fills a card field in headless mode; there is no protocol trigger for the
  password manager.
- `long.html`: 100 marks, 304 tree lines. A full observation of `basic.html` takes 70 ms (median
  of 10); its 2400×1200 capture weighs 23 033 bytes, 19 929 once reduced to 1600×800.

Remaining:

- Colour contrast and clipping by `overflow` or `clip-path` are not computed (known limit,
  frozen by `test_known_limits_colour_and_clipping_are_not_computed`).

## Decisions

Each entry: what is decided, why, the test that would fail if it stopped holding, and what was
set aside.

### A refused path inside the volume has its own error code

- Decided: a link leading out of the volume, a link inside it, and a directory or file of the
  volume that is not private are refused with the new code `volume_path_refused`; the precise
  reason stays in `server.mount_reason` (`path_outside_volume`, `symlink`, `dir_not_private`,
  `bad_mode`, `bad_owner`, `not_regular_file`). `mount_not_gocryptfs` keeps its meaning: the
  mounted file system is not a gocryptfs volume of the server's user.
- Why: these refusals were reported as `mount_not_gocryptfs`, which tells the operator to look
  at the mount when the mount is fine and one path inside it is wrong. Error codes are stable and
  never renamed, so a code is added rather than an existing one changed.
- Control: `test_refused_paths_inside_a_mounted_volume_have_their_own_code`, with
  `test_path_code_check_catches_refusals_reported_as_a_wrong_volume` (a volume that reports them
  the old way fails it); `test_a_volume_of_the_wrong_kind_keeps_its_own_code`.
- Set aside: reusing `mount_unreadable` or `encrypted_dir_undetermined`, which describe the state
  of the volume, not one path in it.

### camelCase names are cut into words before the sensitive-field comparison

- Decided: `sensitive_field` cuts camelCase names (`userPin` into `user pin`, `BICCode` into
  `bic code`) before comparing words, and `codedeverification` joins the compact substrings.
  The cases `userPin`, `pinCode`, `otpCode` and `Code de vérification`, which were listed as
  misses, are now positive rows of the field table, with `smsOTP`, `userPWD`, `BICCode` and
  `accountIBAN`. The remaining misses (`codepin`, `numcarte`, `N° de carte`) stay listed.
- Why: a secret that reaches a tool output goes to a third party, while an ordinary field masked
  by mistake only costs one value; the misses were on the dangerous side.
- Control: the field table (`test_field_table_row`, `test_field_table_holds_for_the_real_predicate`),
  `test_camel_case_check_catches_a_predicate_that_does_not_cut_words` (the predicate without the
  cut fails the table), `test_false_positive_rate_on_one_hundred_common_field_names` still at zero,
  and `test_tricky_names_are_not_masked` (`pinterest`, `spinner`, `shipping` and their camelCase
  forms, `passportNumber`, `bypassCache`, `opinion`, `bicycle`, `nirvana`, …).
- Set aside: matching sensitive words as substrings of whole names, which would mask `spinner`,
  `shipping` and `opinion`; adding `carte` as a word, which would mask `carte_cadeau`-like fields
  without a measured need.

### A non-Latin host that the two IDNA versions could read differently is refused

- Decided: a non-ASCII host is accepted only if its IDNA 2003 conversion comes back unchanged
  (after NFC); otherwise `invalid_host`. The README tells the operator to write non-Latin hosts
  in punycode in the profile.
- Why: measured before the change, the parser was not closed on these names. `faß.test` became
  `fass.test` (the browser, under IDNA 2008, opens `xn--fa-hia.test`), `ς.test` became the sigma
  form `xn--4xa.test`, and a zero-width joiner was dropped (`a‍b.test` became `ab.test`): a profile
  allowing `faß.test` allowed another domain. The IDNA 2008 punycode `xn--fa-hia.test` was already
  refused. The safer option for a security component was taken over keeping the behaviour.
- Control: `test_a_host_the_two_idna_versions_read_differently_is_refused` (refusal of `faß.test`,
  `straße.example.test`, `ς.test`, the joiners, a full-width letter and `xn--fa-hia.test`;
  acceptance of `café.test`, its decomposed spelling, `MÜNCHEN.test`, `bücher.example.test`),
  with `test_host_check_catches_a_parser_that_trusts_idna_2003`.
- Set aside: an IDNA 2008 implementation (not in the standard library, and the dependency list is
  closed); mapping `ß` to `ss` like IDNA 2003 (it designates another domain).

### The profile's rights are checked before its content is read

- Decided: the order stays: rights of the file and its directory on the open descriptor (owner,
  mode 600, directory 700) before any byte is read, then the red-list keys, then the schema. The
  order is written in the docstring of `load_profile` and in the README.
- Why: the profile lists the allowed sites; content that someone else may write must not be read,
  let alone quoted in an error. No sentence of the module or the README stated another order
  (the original prompt text that it contradicted is not in the repository).
- Control: `test_content_of_a_profile_with_wrong_rights_never_appears_in_the_error` (a file
  readable by others, a directory open to others, a file of another user: the refusal is
  `permissions` and no byte of the content is in it), with
  `test_rights_check_catches_a_loader_that_reads_the_content_first`; the existing
  `test_redlist_key_is_refused_before_any_other_validation`.
- Set aside: validating the schema first to give a richer message; it reads content that may
  have been written by someone else.

### Everything in the repository is in English except operator messages

- Decided: comments, docstrings, the README, `docs/`, commit messages and test names are in
  English. In French: the `message` field of results meant for the operator, the text of the
  confirmation window, and the operator-facing notices (`server.notices`, whose example in the
  specification of the tab registry is French) and the notice drawn in a frame mask
  (`cadre non montré au modèle`, specified in French). The rule that a file never mixes two
  languages applies to comments and docstrings, not to these strings.
- Why: the operator's rule, restated; measured, no comment or docstring of `src/` or `tests/` was
  in French, nor any prose line of the README or the journal outside quoted code.
- Control: `test_comments_docstrings_and_documentation_are_in_english` (comments and docstrings of
  every Python file, and the prose of `README.md` and `docs/` with code spans removed), with
  `test_language_check_catches_french_prose` (a French comment, a French docstring, a French
  documentation line, each on a copy, make it fail).
- Set aside: translating the notices into English, which the specification wrote in French.

### Four protections added beyond the first specification are kept

- Decided: kept, each with a test and its counter-proof:
  - duplicate JSON keys are refused in the profile and in credential files (which value would win
    is a parser detail the operator cannot see): `test_a_duplicated_key_in_the_profile_is_refused`
    and `test_a_duplicated_key_in_a_credential_file_is_refused`, against a parser where the last
    value wins (`test_duplicate_check_catches_a_parser_where_the_last_value_wins`,
    `test_duplicate_check_catches_a_credential_parser_where_the_last_value_wins`);
  - the profile is capped at 256 KiB (a file that should hold a few lines is read whole in memory
    on every check): `test_a_profile_larger_than_the_cap_is_refused`, against a loader without the
    cap (`test_size_check_catches_a_loader_without_a_cap`);
  - `Origin.__post_init__` refuses a hand-built origin the parser would refuse (an origin built in
    code must not bypass the parser): `test_hand_built_origins_are_checked`, against a class
    without the checks (`test_origin_check_catches_a_class_without_validation`);
  - `output.current_operation_id()` gives the tool's operation identifier to the journal, so a
    journal line and a tool result can be matched: `test_the_operation_identifier_inside_a_tool_is_the_one_returned`,
    against a decorator that hands out two identifiers
    (`test_operation_identifier_check_catches_two_identifiers`).
- Why: each closes a hole or carries a fact another module needs; removing one would weaken a
  check, which the operator's rules forbid.
- Set aside: merging the two identical duplicate-key hooks of `operator_profile` and
  `credentials` into one; they read different files with different refusals, and both are now
  pinned by a test.

### The HTTP stack that comes with the MCP library is never imported by the package

- Decided: the `mcp` dependency stays (its interface is the decided SDK), and no module of the
  package imports `starlette`, `uvicorn` or `sse_starlette`, directly or through
  `importlib.import_module` or `__import__`.
- Why: the server speaks over standard input and output and opens no listening port; importing
  the HTTP stack is the first step towards serving over it.
- Control: `test_no_module_imports_an_http_server_stack`, with
  `test_http_stack_check_catches_an_import` (four forms of import, each on a copy).
- Set aside: removing the dependency, which would mean leaving the decided SDK.

### Credential file names stay in the error messages (maintained)

- Decided: a refused credential file is named in the operator message (`service.json`,
  `chmod 600 service.json`, the two names of an ambiguous binding); its keys and values never
  are.
- Why: the specification of the credential files asks for it; the name is the label the
  operator gave to the file they must fix, while the keys and values stay out (unknown keys are
  refused without being named).
- Control: `test_old_format_file_is_refused_loudly` in `tests/test_credentials.py`
  (`"legacy.json" in error.message`), `test_file_readable_by_others_is_refused_with_the_fix`,
  `test_two_files_bound_to_the_same_origin_are_ambiguous`, and on the other side
  `test_unknown_key_is_refused_without_naming_it` and
  `test_not_bound_message_names_only_the_origin_and_the_expected_name`.
- Set aside: replacing names by numbers, which would leave the operator unable to find the file
  to fix.

### The list of allowed DevTools methods holds what the code sends, nothing more

- Decided: `cdp.ALLOWED_METHODS` holds 26 methods. Added for the actions:
  `Accessibility.getPartialAXTree` (identity of an element at the moment of acting),
  `DOM.getContentQuads` and `DOM.scrollIntoViewIfNeeded` (where to click),
  `Input.dispatchMouseEvent` (clicks and wheel), `Browser.setDownloadBehavior` (downloads into
  the volume). Kept although not in the initial list: `Inspector.enable`, without which the
  browser never sends `Inspector.targetCrashed` and a crashed tab stays listed as usable. Not
  added although in the initial list: `Target.activateTarget`, `DOM.getDocument`,
  `DOM.resolveNode`, `DOM.getBoxModel`, which no code sends.
- Why: an allowed method that nothing uses is a capability offered for nothing to whoever finds a
  way to make the server send it. The test-side raw client (`tests/fixtures/raw_cdp.py`) is the
  only way the tests reach other methods; no method is added for a test.
- Control: `test_the_list_of_allowed_methods_is_exactly_the_one_the_code_needs` (equality of
  sets), with `test_list_check_catches_one_more_method` (each of the four unused methods, and
  `Target.getTargets`) and `test_list_check_catches_one_method_less`.
- Set aside: adding the 29 methods of the initial list at once.

### The origin label helper keeps its public name; reads that stop on a dialog stay a keyword

- Decided: `browser.origin_label` stays public (the perception uses it to name a refused origin),
  and `main_frame_info(tab, *, stop_on_dialog=False)` keeps its keyword. Both changes were made by
  the perception against the rule of adding only; they are kept because the private name was
  used by a second module, and the keyword defaults to the former behaviour, so every caller
  written before it reads the same. Any later change to these modules is an addition.
- Why: neither identifier is fixed by the specification (they are not a module, a tool, a
  parameter of a tool, an error code nor a profile key); renaming back would make the
  perception import a private name.
- Control: `test_the_origin_label_helper_is_only_used_by_its_public_name` (no module or test uses
  `_origin_label`), with `test_rename_check_catches_the_old_name`; the browser and perception
  tests that call `main_frame_info` with and without the keyword.
- Set aside: a second, private copy of the helper in the perception (two copies of one rule).

### `counters.redacted_fields` counts the filled sensitive fields

- Decided: the counter counts the visible sensitive fields whose value was not empty and was
  withheld; an empty sensitive field is marked `sensitive` in its element reference but adds
  nothing. Written in the docstring of `perception.build`.
- Why: the perception specification asked both that every sensitive field increment the counter
  and that it be 1 on `sensitive.html`, which holds three sensitive fields of which one is filled;
  only this reading satisfies the measured case, and it tells the model that a value exists and
  was withheld.
- Control: `test_redacted_fields_counts_the_filled_sensitive_fields` (three sensitive fields, two
  filled, one plain field: the counter is 2), with
  `test_redacted_count_check_catches_a_count_of_every_sensitive_field`; the browser test
  `test_a_password_filled_by_the_page_never_leaves` (1 on `sensitive.html`).
- Set aside: counting every sensitive field (3 on `sensitive.html`).

### Tree nodes are read as measured: frame on the root only, DOM identifier sometimes absent

- Decided: no code change. Measured on Chromium 141, `Accessibility.getFullAXTree` puts `frameId`
  on the `RootWebArea` node only, and `InlineTextBox` nodes have no `backendDOMNodeId`. The
  perception never reads `frameId` from a tree node (the `frameId` read by the browser module
  comes from page events, not from the tree), and reads `backendDOMNodeId` with a type check, so
  a node without it is passed over (its children still count).
- Why: a design that relied on a per-node frame or identifier would break on the measured
  browser; the fact was written down by the browser tests, and the operator's browser
  (Chrome 154) may differ.
- Control: `test_the_perception_never_reads_the_frame_of_a_tree_node`, with
  `test_frame_check_catches_a_reading_of_frame_id`; `test_tree_nodes_without_a_dom_identifier_are_skipped_without_error`
  (text runs, a paragraph and a generic node without identifier), with
  `test_identifier_check_catches_a_builder_that_trusts_every_node`.
- Set aside: requesting the tree frame by frame to get identifiers everywhere (frames are not
  read at all).

### An open dialog stops every action but answering it, at once

- Decided: while a dialog is open in a tab, `TabRegistry.ensure_no_dialog` refuses any action at
  once with `element_obscured` (the dialog covers the whole page) and `action_expected` set to
  `handle_dialog`, with a message asking to handle the dialog first; every page call of the
  identity check and of the gestures goes through `TabRegistry.read`, which gives up as soon as a
  dialog opens. Answering the dialog needs no page read: its origin comes from the address in the
  opening event (`Tab.dialog_url`), its message from the same event.
- Why: measured on Chromium 141, while a JavaScript dialog is open every call on the page session
  waits, `Page.getFrameTree` included; only `Page.handleJavaScriptDialog` answers. An action that
  read the page as usual would wait for the whole call delay and fail as an unreachable browser.
  No new error code: `element_obscured` is the existing code of an element covered by something
  else.
- Control: `test_an_action_while_a_dialog_is_open_is_refused_at_once` on a fake that leaves every
  page call but the dialog answer unanswered, with `test_dialog_check_catches_a_direct_frame_read`
  (a version that reads the frame tree directly times out);
  `test_a_read_gives_up_and_the_dialog_can_still_be_answered`.
- Set aside: a new error code; `snapshot_stale`, which tells the model to observe again, while
  observing is exactly what cannot be done until the dialog is answered.

### Three checks written outside their module are moved back to it

- Decided: read again as a third party's code, three pieces of logic of the attachment and the
  perception were not in their single module. They now are, by additions:
  `origin.split_host_port` (the browser module had its own copy to read the announced WebSocket
  address), `origin.origin_allowed` (the perception tested membership of the allowed list inline,
  and the actions need the same test), `output.bounded_text` (the perception had its own removal
  of control and format characters and length bound).
- Why: each security rule exists in one place; two copies drift and one is forgotten.
- Control: `test_security_definitions_exist_once_in_their_module` now lists the three functions;
  `test_an_origin_is_allowed_only_when_equal_to_one_of_the_list` with
  `test_allowance_check_catches_a_prefix_comparison`; `test_split_host_port` and
  `test_split_host_port_refuses_what_a_browser_could_read_otherwise`;
  `test_page_text_is_cleaned_and_bounded` with
  `test_text_check_catches_a_cleaner_that_keeps_format_characters`. A malformed bracket in the
  announced address is now `debug_endpoint_undetermined` (it was reported as not loopback).
- Set aside: leaving the copies with a cross-reference comment.

### No specification label in the code

- Decided: two section comments of the invariant tests named an invariant by its specification
  label; they now describe the check. A test keeps labels of the specification, session numbers
  and words of project history out of comments, docstrings and test names. The earlier entries of
  this journal that carry such labels are left as they are, the journal being append-only.
- Why: the operator's conventions keep those labels out of the code; they belong to the reports.
- Control: `test_no_specification_label_in_comments_docstrings_or_test_names`, with
  `test_label_check_catches_a_label` (a requirement label in a comment, an invariant label in a
  docstring, a session number in a test name, a history word in a comment).
- Set aside: rewriting past journal entries.

### Page scripts reach a node through `DOM.resolveNode`

- Decided: `DOM.resolveNode` joins the allowed methods. The scripts of the fixed table that work
  on a node (`is_connected`, `contains`, `select_text`, `set_select_option`) run with
  `Runtime.callFunctionOn` on the page object of that node, and the browser gives that object only
  through this method. The list now holds 27 methods, frozen by an equality test.
- Why: the actions need the object of a marked node to check it is still in the page, that the
  node under the pointer or the focused node is inside it, and to select its text or an option;
  `backendNodeId` alone is not accepted by `Runtime.callFunctionOn`.
- Control: `test_the_list_of_allowed_methods_is_exactly_the_one_the_code_needs`, with
  `test_list_check_catches_one_more_method` (the four other methods of the initial list that no
  code sends still make it fail).
- Set aside: `DOM.getDocument` with a selector query (a selector would come from page data) and a
  script that finds the node by itself (a script formed with a value).

### The identity check also asks whether the node is still in the page

- Decided: between `DOM.describeNode` and `Accessibility.getPartialAXTree`, the check resolves the
  node and runs `is_connected` on it; a detached node is `element_stale` like a vanished one. The
  order of the four specified checks is kept, and all of them run again after a granted
  confirmation, just before the gesture.
- Why: a node removed from the document can still be described for a while; acting on it would
  act on nothing the human sees.
- Control: `test_a_target_replaced_by_a_clone_is_stale_and_nothing_is_clicked` (fake and real
  browser), `test_a_change_of_the_element_during_the_question_stops_the_click`.
- Set aside: checking only the role and name, which a clone keeps.

### Enter gives the focus only after the identity check

- Decided: for `press_key` with `Enter`, the mark is verified first, then the element gets the
  focus, then the gate is asked, then the key is sent. The specification lists the focus first.
- Why: giving the focus runs the page's own handlers; it is an effect on the page, and it must
  not reach an element that changed since the snapshot.
- Control: `test_enter_on_a_changed_element_gives_it_no_focus`, with
  `test_counter_proof_a_focus_before_the_check_reaches_the_changed_element`.
- Set aside: the order as written, which focuses an unverified element.

### Enter in a field of a form is a possible submission for the gate

- Decided: the gate counts `Enter` as a submission when the element is a submit control or any
  field inside a form (`form_backend_id` set); `is_submit_like` keeps its meaning for a click.
- Why: the browser submits a form on Enter from any of its text fields; a payment form whose card
  field is focused would otherwise be submitted without confirmation.
- Control: `test_enter_in_a_payment_form_is_armed` (fake and real browser),
  `test_a_card_field_in_the_form_arms_its_submission`.
- Set aside: widening `is_submit_like` itself, which the perception computes for clicks.

### A gesture that opens a dialog counts as done

- Decided: when a dialog opens during a gesture (after its first event), the gesture is reported
  as done, with `dialog_open` true and a notice that asks for `handle_dialog`; no settling is
  waited for. A dialog already open before the first event refuses the action at once.
  `handle_dialog` with no open dialog is `unsupported_element`.
- Why: measured on Chromium 141, the mouse release that opens a `confirm()` is not answered until
  the dialog is closed; waiting for it would block the action until the call delay.
- Control: `test_a_dialog_opened_by_the_click_is_said_and_left_to_the_dialog_tool`,
  `test_dialogs_opened_by_a_click_are_answered_through_the_gate`,
  `test_handling_a_dialog_when_none_is_open_is_refused`.
- Set aside: a new error code for a missing dialog.

### Accepting an armed dialog is refused: no evidence can be taken while it is open

- Decided: an `accept` whose dialog message arms the gate journals its request, then fails with
  `capture_unavailable` before any question: the evidence before the action cannot be taken while
  the dialog blocks the page, and an irreversible action without evidence does not leave. Dismissing
  stays always possible; an unarmed dialog is accepted without question.
- Why: measured on Chromium 141, `Page.captureScreenshot` waits like every other page call while
  a dialog is open; the specification refuses an armed action whose evidence cannot be taken.
- Control: `test_a_dialog_saying_delete_permanently_arms_the_gate`,
  `test_dialogs_opened_by_a_click_are_answered_through_the_gate` (real browser).
- Set aside: using the image of the last snapshot as evidence (taken before the dialog, it does
  not show the state at the time of the action); accepting without evidence.

### Settling waits for a load the gesture started, never for a quiet network

- Decided: after the gesture, the action waits up to 0.5 s for the main frame to start loading
  (the loading state is kept from the browser's events at all times), then, if it is loading, up
  to 10 s for it to stop; past that, a notice says the page had not finished loading. Both delays
  are parameters of `ActionContext`.
- Why: the specification gives three seconds for a load started by the gesture and ten seconds
  for the load event; waiting three seconds after every click that starts no load would slow every
  action without protecting anything.
- Control: `test_a_load_started_by_the_click_is_waited_for`, `test_a_quiet_page_is_not_waited_for`,
  `test_a_load_that_never_ends_is_said_in_a_notice`.
- Set aside: waiting for network silence, which never comes on many pages.

### `unavailable` is a confirmation state of the journal

- Decided: the journal accepts `unavailable` in `gates.confirmation`, and the `gate` of an action
  outcome carries it when no window could be opened.
- Why: the final journal line must say why an armed action did not leave; `denied` would claim a
  human said no.
- Control: `test_without_consent_pay_now_does_nothing` (three refusals, each with its state).
- Set aside: folding it into `denied` or `expired`.

### Confirmations asked by the operator's setting are journaled first, without evidence

- Decided: an unarmed change on an origin of `confirm_each_change` writes its `requested` line
  (with `red_list` false) before asking, like an armed action; the evidence before and after is
  kept only for armed actions.
- Why: a question asked to the operator is an event worth a trace; the evidence is required for
  irreversible actions, and keeping images of every ordinary change would fill the volume.
- Control: `test_the_operator_setting_asks_for_an_unarmed_change_on_its_origin_only`.
- Set aside: evidence for every confirmed change.

### A credential is resolved before any question, and again at typing time

- Decided: `fill` with `credential_ref` resolves the credential against the origin read in the
  browser before the gate is asked, then resolves it again from the origin read right after the
  focus, just before typing. Only the second value is typed.
- Why: a credential on an origin it is not bound to is refused without any confirmation; asking
  the operator first would offer consent where none can apply. The second reading binds the value
  to the page that receives the keys.
- Control: `test_a_credential_on_a_neighbouring_origin_is_refused_without_confirmation` (other
  port, other scheme, sub-domain; implicit and by name), `test_the_credential_origin_is_the_one_read_at_typing_time`
  with `test_counter_proof_an_origin_taken_from_the_snapshot_types_on_the_wrong_site`.
- Set aside: reading the origin once, at the start of the action.

### The download setting is given before every gesture, and measured to end with its connection

- Decided: `DownloadManager.prepare` runs before every click and every Enter, as specified, and
  the notices of settled downloads are added to the outcome of the action that is finishing (a
  download that ends later is said by the next action).
- Why: measured on Chromium 141, `Browser.setDownloadBehavior` ends with the connection that set
  it (after a reconnection, a download goes to the browser's default directory), and the browser
  creates the download directory, parents included, when it does not exist.
- Control: `test_the_download_setting_ends_with_the_connection_that_set_it` (real browser),
  `test_a_click_prepares_downloads_into_the_volume`, `test_a_click_with_the_volume_closed_forbids_downloads`.
- Set aside: setting the behaviour once at attachment, which a reconnection silently undoes.

### The download setting is closed when the action ends

- Decided: `DownloadManager.forbid` sends `Browser.setDownloadBehavior` with `deny` in a `finally`
  at the end of every click and every Enter, refused or not, and forgets the directory. When the
  gesture started a load, the action first waits at most `settle_download_start_s` (0.5 s) for a
  download to begin, because the download a load turns into begins a moment after the load ends.
  A download already begun is left to end: it is tracked by its identifier and settled by the
  next action's notices as before. The server still has to call `forbid` once at attachment
  (server wiring).
- Why: the setting given before a gesture names a directory of the volume and stayed active
  after it. A page can start a download without any gesture; with the volume closed in between,
  the browser creates the missing directory, parents included, under the mount point (measured
  earlier), so a file of the page would be written outside the volume, in clear. Measured on
  Chrome 154 and Chromium 141 behaviour of the real browser tests: `deny` sent once a download
  has begun does not cancel it (it ends in the volume); `deny` sent before the download has begun
  refuses it, so a download that begins after the grace window is refused (closed on failure).
- Control: `test_downloads_are_forbidden_again_when_the_action_ends`,
  `test_downloads_are_forbidden_again_when_the_gesture_is_refused`,
  `test_a_page_download_between_two_actions_goes_nowhere` (real browser: the volume directories
  are removed after the action, a page download then creates nothing anywhere),
  `test_a_download_begun_by_the_click_ends_in_the_volume_after_the_setting_is_closed` (real
  browser, a download that takes 1.5 s). Counter-proofs: `test_counter_proof_a_setting_left_open_is_seen_by_the_checks`,
  `test_counter_proof_a_setting_left_open_writes_outside_the_volume` (real browser: the directory
  is recreated and a file lands in it), `test_counter_proof_without_the_wait_a_download_that_begins_late_is_refused`.
- Set aside: waiting for every running download to end before closing (not needed, `deny` does
  not cancel a begun download); closing the setting only on success (a refused gesture leaves it
  open); a timer that closes it later (a window in which a page download still lands).
- Limit: a download that a page starts more than the grace window after a gesture, for example
  after a script fetches the file first, is refused. The operator downloads it by hand.

### Three requirements without a mechanical check get one

- Decided: `tests/test_dependencies.py` (every dependency pinned to one exact version, the only
  extra is the development one, the installed versions are the pinned ones);
  `test_only_the_confirmation_module_starts_a_process` (the server never starts a browser: the one
  process it starts is the confirmation window); `test_no_module_listens_on_a_port_or_relays_one`
  (no server module, no `bind` or `listen`, so the debug port is not relayed).
- Why: a review of the specification labels cited by the first four prompts against the tests
  found these three held by the absence of code, with nothing that would fail if code appeared.
- Control: each has a counter-proof that copies the package, adds the forbidden code to one
  module and sees the check name it.
- Set aside: forbidding the `socket` import, which `browser.py` (IPv6 support probe) and
  `journal.py` (host name) use legitimately.

### The simulated page never gives the identity of a removed node to a new one

- Decided: the page model of the tests keeps the highest identity it gave and numbers new nodes
  above it.
- Why: a browser never reuses a node identity within a document; a fake that did made a replaced
  node look like the original and hid the stale-element case.
- Control: `test_a_target_replaced_by_a_clone_is_stale_and_nothing_is_clicked`.
- Set aside: none.

### The download setting is closed at attachment, and given back when the server stops

- Decided: the server's connection to the browser is built in one place (`server.ServerState`),
  which calls `DownloadManager.forbid()` right after attaching, before any action, and again on
  every new attachment after a lost connection. When the server stops (end of its input), the
  same place calls `restore_default()` and closes the connection; the tabs it opened stay open.
- Why: between the attachment and the first action, a page download would follow the browser's
  own setting, outside the volume. Measured on Chromium 141: `deny` is the browser's setting, not
  a tab's; while the server is attached, a download the operator starts in a tab of their own is
  refused too, and works again once the server's connection has ended.
- Control: `test_downloads_are_forbidden_from_the_attachment_on`, with
  `test_counter_proof_a_wiring_that_never_forbids_leaves_the_setting_open`;
  `test_a_lost_connection_is_replaced_and_the_setting_closed_again`;
  `test_when_its_input_closes_the_process_gives_downloads_back_and_leaves_tabs_open` (the real
  process); `test_while_the_server_is_attached_the_operators_own_downloads_are_refused_too` (real
  browser, the measured fact frozen).
- Set aside: a setting scoped to the server's tabs (the protocol's setting is the browser's or a
  browser context's, and the server's tabs share the operator's context).
- Review of the two commits this relies on: no defect found in the closing of the setting. The
  checks of the second commit match their words anywhere in a module's text, comments included,
  which errs on the side of refusing.

### The server checks the arguments of a tool itself; a refused one has its own code

- Decided: each tool declares its arguments as a strict model that refuses unknown keys; the
  server validates them before the tool runs. A refusal leaves through the single exit point,
  with the new code `invalid_arguments` and the names of the refused parameters (never their
  values), and is journaled like any call.
- Why: measured on the SDK in use (1.25.0), a tool registered the plain way drops a parameter it
  does not know and runs, and its own validation error leaves as a text outside the exit point.
  No existing code says that a parameter was wrong.
- Control: `test_an_invented_approval_parameter_is_refused_and_does_nothing` (`approved`,
  `confirm`, `override`), `test_a_malformed_parameter_is_refused_through_the_exit_point`,
  `test_the_sdk_alone_would_ignore_an_unknown_parameter`.
- Set aside: the SDK's own refusal (outside the exit point, values of the arguments in its text);
  `internal_error` (says nothing useful).

### Every call is journaled once, from the server, after its result

- Decided: the registered tool of the server writes the final line of every call, `status` and
  `observe` included, from the finalized result: `origin` from `server.origin` (actions now say
  the origin they checked), `result`, `mutating` from the operator's table, `intent` with the
  typed marker, the gate state the action reports, the client's name and version from the
  session. An armed action's `requested` line, written by the action before asking, is never
  written again. Without a profile there is no volume to write in: such calls are counted in
  `operations_not_journaled` with the ones the journal could not write.
- Why: one place, so no tool can forget it; the line describes what was returned.
- Control: `test_a_session_of_ten_tools_writes_ten_lines_without_any_credential`,
  `test_an_armed_action_writes_its_request_then_its_result_and_every_state_is_journaled` (the six
  confirmation states), `test_with_the_volume_closed_calls_are_counted_as_not_journaled`,
  `test_the_client_name_cannot_break_a_journal_line`.
- Set aside: a line written before the call (it could not say the result).

### The parameters are exactly the operator's table

- Decided: `press_key` takes no `intent_category` and `handle_dialog` takes no `intent`, as in the
  table, although the actions accept them; `wait` takes `for` under that name.
- Why: no parameter is added to a fixed surface.
- Control: `test_the_parameters_are_those_of_the_operators_table`.
- Set aside: exposing the extra parameters the actions have.

### The environment is read in the profile module only

- Decided: the browser module asked the process environment for the home and configuration
  directories itself; it now asks `operator_profile.environment_dirs`. Only the profile module and
  the confirmation window read the environment.
- Why: a variable read anywhere is a switch nobody reviews.
- Control: `test_no_environment_option_or_flag_turns_a_check_off`, with
  `test_switch_check_catches_an_environment_option_or_flag` (an environment read, a command-line
  option, an option string that turns something off, a test flag).
- Set aside: none.

### A tab with an open dialog is listed at once

- Decided: listing the tabs stops on an open dialog and takes the tab's origin from the address
  of the dialog's opening event.
- Why: the page answers no call while a dialog is open; the listing waited for the whole call
  delay on such a tab.
- Control: `test_a_tab_with_an_open_dialog_is_listed_at_once`, with
  `test_counter_proof_a_listing_that_reads_the_frame_as_usual_waits_behind_the_dialog`.
- Set aside: none.

### What the decisions on dialogs and downloads change for the model

- Decided: the descriptions of `click`, `fill`, `select_option`, `press_key` and `scroll` say that
  an open dialog refuses them at once (`element_obscured`, `action_expected` `handle_dialog`); the
  description of `handle_dialog` and the guide's limits say that accepting an armed dialog is
  refused with `capture_unavailable` and that the operator answers it; the description of `click`
  and the guide's limits say that a download a page starts more than half a second after a load
  ends is refused, and that the operator downloads it.
- Why: the model must know the outcome before it meets it, and what to say to the operator.
- Control: `test_the_descriptions_say_what_a_dialog_and_a_late_download_mean`,
  `test_the_limits_say_what_the_dialogs_and_the_downloads_cannot_do`,
  `test_a_dialog_open_in_the_tab_refuses_every_other_action_at_once`,
  `test_accepting_an_armed_dialog_is_refused_and_dismissing_it_works`.
- Set aside: none.

### Attempts that never reach the browser are not counted

- Decided: the ceilings count an action at the entry of the action pipeline, after the server is
  attached; a call refused before (no profile, no browser) is not counted.
- Why: the pipeline of the actions counts first thing, and the tools call it as it is; a call that
  cannot reach a page cannot loop on one.
- Control: `test_the_ceilings_hold_through_the_tools`.
- Set aside: counting twice to count those too.

### The operator's own downloads stay refused while the server is attached

- Decided: the download setting given at attachment stays the browser's, not a tab's. To download
  a file of their own, the operator stops the server or the MCP client; downloads work again as
  soon as the server's connection ends. The operator guide says it (dedicated profile, known
  limits), and so do the architecture (decisions set aside) and the README.
- Why: leaving the browser's setting open between two actions lets a page write a file outside the
  encrypted directory.
- Control: `test_while_the_server_is_attached_the_operators_own_downloads_are_refused_too`
  (Chromium 141 here, Chrome 154 on the operator's machine).
- Set aside: a browser context of the server's own, whose tabs would not share the operator's
  authenticated session. Would reopen it: a browser that accepts the setting for one tab alone,
  which is not confirmed.

### The version announced when a session opens stays the SDK's

- Decided: the server keeps announcing the SDK's version at initialization (`1.25.0`); its own
  version is `server_version` in `status`. The operator guide sends the operator to `status`.
- Why: the announcement can only be changed by writing a private attribute of the SDK, and a tool
  already gives the version.
- Control: `test_the_server_version_comes_from_status_not_from_the_announcement` (the real
  process).
- Set aside: writing the SDK's private attribute.

### The documentation says that a call refused before reaching the browser is not counted

- Decided: the operator guide states it as it is: "a call refused before reaching the browser does
  not count against the ceilings" (operator profile, troubleshooting, known limits).
- Why: the decision on counting stays; the operator must know it to read the counters of `status`.
- Control: `test_the_ceilings_hold_through_the_tools`.
- Set aside: none.

### An observation says which document and which view it describes

- Decided: the `server` part of `observe` carries `loader_id`, the document the snapshot was taken
  from, and `viewport` with `x`, `y`, `width`, `height` and `scale`. `counters` keeps its seven
  keys.
- Why: the new checks of each tool's result found that the tool returned neither, although the
  perception's specification lists them. Without them, the model cannot tell that two observations
  describe two documents, nor which part of the page the image shows. The specification of the
  checks names six counters; the seven exist and none is removed.
- Control: `test_observe_states_exactly_what_the_perception_specifies`, with
  `test_observe_check_catches_a_result_without_counters`.
- Set aside: none.

### Names under the reserved suffixes pass the check for real data

- Decided: the check of tracked files for real data allows `example.invalid`, `example.test`, any
  name under `.test` or `.invalid`, loopback and the documentation networks; an address literal is
  judged by the private-address check, and a test vector that is no host name passes.
- Why: these names can never designate a real host, and the tests of the address parser need
  several of them.
- Control: `test_no_tracked_file_holds_real_data`, with
  `test_real_data_check_catches_a_name_a_private_address_or_a_real_host` and
  `test_real_data_check_leaves_the_example_values_alone`.
- Set aside: allowing the two example domains only, which the parser's tests do not follow.

### The demo image is the only capture the repository tracks

- Decided: `docs/images/observe-demo.png`, written by `scripts/smoke_test.py --save-image` from the
  local demo page, is tracked for the README; any other tracked image is refused.
- Why: the README shows what the model receives; the image comes from a page whose whole content
  is in the repository, so it holds nothing of the operator's.
- Control: `test_no_forbidden_file_is_tracked`, with `test_forbidden_file_check_catches_each_kind`.
- Set aside: a README without an image.

### The lock lists the test tools too

- Decided: `requirements.lock` is the list of the packages installed in the tested environment,
  test tools included, the package itself excluded.
- Why: the lock lists everything installed, transitive dependencies included.
- Control: `test_every_dependency_is_pinned_and_locked_at_the_same_version`, with
  `test_lock_check_catches_a_loose_pin_and_a_lock_that_differs`.
- Set aside: a lock of the runtime dependencies only.

### The boxes of a snapshot are read in CSS pixels, whatever the screen scale

- Measured before the correction (Chromium 141.0.7390.37, headless, `--force-device-scale-factor`
  at 1, 1.5 and 2, window 1280 x 800, blank profile, pages served on 127.0.0.1). The box of the
  password field of the demo page, in CSS pixels as `getBoundingClientRect` and
  `DOM.getContentQuads` give it, and as the server held it:

  | scale | browser, CSS pixels | server before | `viewport.height` / `content_height` before | image |
  |---|---|---|---|---|
  | 1 | (98.7, 153.4, 252.0 x 27.0) | same | 713.0 / 713.0 | 1280 x 713 |
  | 1.5 | (98.7, 154.1, 252.0 x 27.3) | (148.0, 231.2, 378.0 x 41.0) | 713.33 / 1070.0 | 1600 x 892 |
  | 2 | (98.7, 154.4, 252.0 x 27.5) | (197.4, 308.9, 504.0 x 55.0) | 713.0 / 1426.0 | 1600 x 891 |

  A long page scrolled by 500 CSS pixels (document height 3092): `content_height` was 3092, 4637 and
  6184 at the three scales, the marks in view were 25, 17 and 12, and at 1.5 the box of
  "Link number 9" was (54.0, 475.3, 152.1 x 27.0) where the browser's is (36.0, 316.9, 101.4 x 18.0).
- Cause, as suspected and now measured: `DOMSnapshot.captureSnapshot` gives `bounds`, `contentWidth`
  and `contentHeight` in device pixels (the numbers above are the CSS ones times the scale), while
  `Page.getLayoutMetrics` gives `cssVisualViewport` in CSS pixels and `visualViewport` and
  `contentSize` in device pixels. The perception read the first as if they were the second: a mask
  laid with those numbers did not cover its field, and the image was published as masked.
- Decided: the scale is the ratio of `visualViewport.clientWidth` to `cssVisualViewport.clientWidth`,
  both already in the answer the perception reads; `Dom` takes it (`device_scale`) and divides the
  boxes and the content size by it, so that everything the class exposes is in CSS pixels, where
  the viewport, the image mapping and the clicks already were. Measured with a pinch zoom of 2
  (`Emulation.setPageScaleFactor`) at a scale of 1.5: the snapshot's boxes do not move, the two
  viewports become 960 x 535 and 640 x 356.67, and their ratio stays 1.5. A browser that gives
  neither viewport, or a ratio outside 0.1 to 20, is refused with `SnapshotFormatError`: reading it
  as a scale of 1 would put a mask in the wrong place without a sign. After the correction the
  demo page at 1.5 gives (98.7, 154.1, 252.0 x 27.3) for the password field and 713.3 for
  `content_height`; the long page gives 3091.3, 3092 and 3092 and 25 marks in view at the three scales.
- Not measured: the page zoom of the browser (Ctrl and +), which the ratio is meant to follow as
  well, and the reading on the operator's own screen (Opera 136 at 1.5), which was not repeated here.
- Control: `test_boxes_masks_and_sizes_are_in_css_pixels_at_every_scale` (simulated browser at 1, 1.5
  and 2), `test_the_marks_and_the_mask_of_the_demo_page_are_where_the_browser_has_the_elements`,
  `test_the_marks_of_a_scrolled_long_page_are_where_the_browser_has_the_elements`,
  `test_the_password_field_of_the_demo_page_is_covered_by_its_mask_and_the_mask_goes_no_further` and
  `test_the_viewport_and_the_content_are_in_css_pixels` (real browser at the three scales, the boxes
  read apart from the server and the marks and the mask looked for in the published image within
  two pixels), `test_every_snapshot_read_in_the_perception_is_given_its_factor`. Counter-proofs:
  `test_scale_check_catches_a_perception_that_ignores_the_factor` and the three
  `test_audit_catches_*` tests, which run the old reading and fail at 1.5 and 2 only.
- Set aside: `window.devicePixelRatio` read by a script (one more constant script and one more
  round trip, and it would not follow a pinch zoom the way the snapshot does); the ratio of
  `contentSize` to `cssContentSize` (rounded to whole pixels: 1070 / 713 = 1.5007); refusing the
  image whenever the scale is not 1 (the operator's screen is at 1.5: the tool would be unusable).

### Under the caps, what is above the page is kept first, and what it covers says so

- Measured before the change, on `tests/fixtures/pages/dense-banner.html` (643 things to click: a
  sticky header, a menu of 96 links, a menu of 132 and eight filters under a banner fixed over the
  lower 300 pixels of the view, 400 results below; the three buttons of the banner last in the
  document), Chromium 141.0.7390.37, window 1280 x 800. With the choice of the time (the view
  first, then document order): 150 marks and 400 tree lines, both truncated; none of the banner's
  four elements marked or in the tree, so "Refuse" could not be named; the same after a scroll of
  500 pixels. With the new choice: the four elements of the banner are marked (marks 147 to 150)
  and are the first lines of the tree under the overlay line; 47 elements carry `covered` (the
  eight filters and 39 of the menu behind the banner); after the scroll the sticky header joins
  the overlay lines. Nothing from below the view is marked while elements of the view are left out.
- Decided: when marks exceed 150 or tree lines exceed 400, the server keeps, in this order, what
  belongs to a layer above the page, with all it holds; what is in view and not covered; what is in
  view and covered, which carries `covered: true` (the key is there only when true); the rest in
  document order. The marks kept are numbered from 1 in document order. In the tree the layer
  comes first under `overlay "layer above the page"`, indented under it from the shallowest of its
  lines, then the rest in document order. The caps do not change; the overlay line is one of the
  400 lines. A page under the caps is read as before: no `covered`, no overlay line.
- What is a layer, and what is covered, written out because the specification leaves it to the
  code: a layer is a node of role `dialog` or `alertdialog`, a node with `aria-modal`, or a node of
  computed position `fixed` or `sticky`, visible, with its box in view, with something to read or
  act on in view outside it, under its box, painted before it. The last condition keeps out a
  fixed node that hides nothing, and above all a fixed container around the whole application,
  which would otherwise take every element and end the rule that the view comes first. An element
  in view is covered when the centre of its box lies in a box of a layer that is not its own,
  painted after it, and that takes the pointer: the boxes of a layer are those of its topmost
  nodes whose computed `pointer-events` is not `none`, so a transparent wrapper that lets clicks
  through covers nothing.
- Measured on the dense page: the boxes of a fixed node in the snapshot are in document
  coordinates (the banner's top is at 411 with no scroll and 911 after a scroll of 500), and the
  paint order the snapshot gives puts the fixed banner (8) and the sticky header (7) after the
  positioned menu (5). The snapshot now also asks for the computed `position` and `pointer-events`
  of each node, and uses the paint order it already asked for; with none, the document order
  stands in. A page with more than 100 positioned nodes has the first 100 examined.
- Not decided by the text, taken by the session: `covered` and the overlay line follow the caps,
  as PER-46 puts them under the ranking. The alternative is to state `covered` on every
  observation; it would change the shape of `elements` on pages that never reach a cap.
- Control: `tests/test_perception_ranking.py` on a simulated page (the buttons of a banner marked
  and last, `covered` on the elements behind it and nowhere else, the overlay line and its
  indentation, a sticky header that is a layer only once content is under it, a dialog by its role,
  a modal node, a dialog out of view, a fixed node painted behind the content, a wrapper that lets
  the pointer through and one that takes it, nothing changed under the caps, the order of the
  choice itself) and `tests/test_ranking_integration.py` in a real browser (the same, plus a
  click on "Refuse" by its mark that takes the banner away, clicks on three covered filters refused
  as `element_obscured`, the page scrolled). Counter-proofs: the choice of the time is kept in the
  tests as a function passed in place of the real one, and with it the banner has no mark, no
  overlay line and "Refuse" cannot be named (`test_ranking_check_catches_the_old_choice_that_dropped_the_banner`,
  `test_tree_check_catches_the_old_choice_that_dropped_the_banner_lines`,
  `test_ranking_check_catches_the_old_choice_on_the_dense_page`,
  `test_banner_check_catches_the_old_choice_that_left_no_mark_on_refuse`,
  `test_ranking_check_catches_the_old_choice_on_the_scrolled_page`); a perception that never looks
  under the banner flags nothing (`test_covered_check_catches_a_perception_that_never_looks_under_the_banner`
  in both files); a rank that puts the covered with the clear is caught
  (`test_choice_check_catches_a_rank_that_puts_the_covered_with_the_clear`).
- Set aside: raising the caps; a search by text in `observe` (the surface of the tools is fixed);
  one `DOM.getNodeForLocation` per element to know what is covered (a round trip per element, and
  the snapshot already holds what is needed); taking every fixed or sticky node for a layer.
- Limits, written in the guide: a banner that overlaps nothing in view is not a layer, so it is
  cut like any element if the view holds more than the cap; the cover is the box of the layer, not
  the pixels it paints, so an element under a transparent part of a layer's box is flagged covered;
  the colour and the transparency of a layer are not computed.

### An old credential file is carried over by a command of the operator, not read by the server

- Decided: `python -m mcp_server_diwall_browser.credential_import --source <absolute path>
  --name <label> [--origin <origin> ...]` converts one file of the old format (keys
  `origines_autorisees`, `username`, `password`, `totp_cle`, `ntfy_topic`, optional `checksum`) into
  `credentials/<name>.json`, inside its own process, printing one line of JSON (`written`, `origins`,
  `carried`, `not_carried`, `origins_differ_from_source`, `origins_assumed_https`) or one line
  `error: <code>` with exit code 1. It is not an MCP tool: the fourteen stay fourteen, and no module
  of the package imports it. Its steps and refusals are in the operator guide, section 6.
- Why: retyping the values passes them through the operator's editor and eyes and the session of the
  model that says what to type. The server must not read the old format either, which would undo the
  strict schema of `credentials`.
- Taken by the session, where the text left it open:
  - the volume gets one new way to read: `Volume.read_file_at`, a private file anywhere under the
    mount point, resolved first, on the volume's device, with no link followed below the volume's
    directory; the reading it shares with the project's files is one function. A link that leads out
    of the volume is `source_not_in_volume`, a link inside it is `source_invalid`;
  - a new file is published whole by `Volume.publish_new`: written to a hidden file of the same
    directory, in mode 600, and given its name by a hard link, which fails when the name is taken. On
    a file system that cannot link, the name is taken first, exclusively, and removed if the write
    fails. The hard link was not tried on a real gocryptfs volume;
  - `credentials` offers `valid_name`, `loads_strict`, `validate` and `credentials_directory` instead
    of the command copying them; `resolve` decides nothing differently, and a test requires
    `validate` and `resolve` to agree on ten kinds of content;
  - a missing `credentials/` directory is `credential_invalid`, there being no code for it;
  - the hosts of the old file must be plain host names (no port, no capital, no scheme): `shop.example.invalid:8443`
    is refused as `origin_invalid` unless origins are given, rather than read as a port;
  - an empty user name or password counts as absent; one of another type is `source_invalid`;
  - `not_carried` counts every key of the file left behind except the list of hosts, which becomes the
    origins; the checksum counts;
  - a name that is taken is the one refusal that adds a word to its line: `error: target_exists
    <base name>`;
  - the command line is read by an `argparse` parser whose error says only `invalid_arguments`, since
    its own message repeats what was typed; the help is not offered;
  - the invariants that keep a command line and standard output out of the package name this one
    command as their exception, limited to its three options and its one line of result.
- Control: `tests/test_credential_import.py` (the file produced, mode 600 in a 700 directory, the six
  keys of the line, no value in anything printed for a success and for every refusal, the schema of
  the server unchanged, the neighbours of the origin refused, a refusal and no file created for a
  taken name, a link as source, as target and as a directory, a source outside the volume or off its
  device, rights for group or others, a wrong checksum, nothing to carry, a bad name, a bad origin,
  hosts that are not plain, a closed volume, a source of the wrong shape, a failing write, an
  argument line that is not the three options, the process itself), `tests/test_volume_files.py`,
  `tests/test_credentials_api.py`. Counter-proofs: an output that does not go through the redaction
  repeats a value (`test_printing_check_catches_an_output_that_does_not_go_through_the_redaction`); a
  refusal that repeats a value; a schema that would accept the old format; a conversion that does not
  verify the checksum; a publication that leaves half a file; a reader that judges the path as written
  and follows a link out; a publication that renames over a taken name; a command that reads before
  lowering the core file limit; a second way to write; a way out to the network or to a program.
- Set aside: reading the old format in the server; a tool that converts; a second path of resolution
  (the three are in the architecture, with what would reopen them); deleting the source after the
  conversion (not asked; the old file stays); replacing a file that exists.

## 2026-10-02 — Security gate, human confirmation, actions, evidence and downloads

Done:

- `gate.py`: the hard-coded vocabulary of the three locked categories, whole-word matching after
  normalisation, the card-field and declared-category signals (the model's category only adds),
  and `Pacer` (250 ms between actions, 200 actions and 50 pages per process by default, the
  profile read on every call).
- `confirm.py`: the text of the window built from the browser state, `kdialog` or `zenity` started
  without a shell with refusal as the default button when the tool offers it, the 90 s watchdog
  that kills the window, the client's elicitation only on the operator's declaration, one answer
  for one action.
- `cdp.py`: the five constant scripts of the actions, and `DOM.resolveNode`.
- `browser.py`: internal scripts that give up when a dialog opens.
- `actions.py`: click, fill (text or credential), select an option, keys, scroll, dialogs and
  manual evidence, through one pipeline: ceilings, identity of the mark, allowed sites, gate,
  journal line and evidence before an armed action, the human's consent, identity again, the
  gesture, settling, evidence after.
- `evidence.py`: captures and downloads written through the volume facade only, downloads named
  by the browser with an identifier and renamed from the suggestion reduced to safe characters.
- Tests: `tests/test_gate.py` (88-row table, 100-label measure), `tests/test_confirm.py` (fake
  `kdialog` and `zenity`), `tests/test_evidence.py`, `tests/test_actions.py` (fake browser),
  `tests/test_actions_integration.py` (Chromium), new invariants (no script formed in the actions,
  private evidence and download files).

Proof:

```
.venv/bin/python -m pytest -q                       # 1045 passed, 45 skipped: no browser on PATH
PATH=<dir with a chromium link>:$PATH .venv/bin/python -m pytest -q   # 1090 passed, browser tests included
.venv/bin/python -m compileall -q src               # no output, exit code 0
```

Measured:

- On 100 common button labels, the gate arms 14: the 12 a careful reader would lock, and 2 false
  positives (`Effacer le formulaire`, `Supprimer le filtre`), no miss. Known misses of the starting
  vocabulary outside that list: `Reset your password`, `Regenerate API key`, `Finaliser l'achat`,
  `Valider mon panier`.
- Against Chromium 141.0.7390.37: the download setting ends with its connection; the browser
  creates a missing download directory; the mouse release that opens a dialog is not answered
  until the dialog closes; a page capture waits while a dialog is open.

Remaining:

- The tools that expose these actions to the model, and the final journal line of each tool,
  are not wired yet.
- A download started by a page between two actions goes to the directory prepared for the last
  action; if the volume is closed in the meantime, the browser would create that directory on the
  unencrypted disk below the mount point.

## 2026-10-03 — The MCP server, its fourteen tools, the journal of every call and the guide

Done:

- `server.py`: `Dependencies` (everything the tests replace), `production_dependencies()`, the
  one factory `create_server`, the browser session (attachment, download setting closed at once
  and given back at the end), the check of every tool's arguments, the journal line of every call,
  the choice of the confirmation window or the client's own confirmation.
- `__main__.py`: umask, core files off, log to standard error through redaction, then the server
  over standard input and output.
- `tools/`: the fourteen tools of the operator's table, one file each, through the exit point.
- `guide.py`: twelve rules with their consequence in the first lines, then the reference (tools,
  error codes, limits).
- `mount.Volume.holds`, `operator_profile.environment_dirs`, the code `invalid_arguments`, the
  origin and the evidence path in action results, a listing of tabs that does not wait behind a
  dialog.
- Tests: `tests/test_server_session.py`, `tests/test_server.py` (in memory, through the SDK's
  client), `tests/test_server_process.py` (the process over standard streams, its sockets and
  limits), `tests/test_server_integration.py` (Chromium), `tests/test_guide.py`.

Proof:

```
.venv/bin/python -m pytest -q                       # 1151 passed, 52 skipped: no browser on PATH
PATH=<dir with a chromium link>:$PATH .venv/bin/python -m pytest -q   # 1203 passed, browser tests included
.venv/bin/python -m compileall -q src               # no output, exit code 0
.venv/bin/python -m mcp_server_diwall_browser < /dev/null   # exit code 0, nothing on standard output
```

Measured:

- SDK 1.25.0: a plain tool drops an unknown parameter and runs; a result can be marked as an
  error (`isError`); the client announces elicitation when it has a handler for it, and the server
  asks through `Context.elicit` with a model of one boolean; the server's version given at
  initialization is the SDK's own.
- Against Chromium 141.0.7390.37: while the server is attached and holds `deny`, a download in a
  tab of the operator is refused too; it works again once the server's connection has ended.

Remaining:

- The detailed documentation and the guides of the operator.

## 2026-10-03 — Documentation, the invariants gathered, acceptance on a fresh clone

Done:

- `README.md`: connecting the server to an MCP client, the image the model receives, what is
  tested and what is not, the known limits.
- `docs/OPERATOR_GUIDE.md`: the final layout, then what is needed, installation, the dedicated
  browser profile, the encrypted directory, the operator profile, credential files, what leaves the
  machine, what the server never does, the confirmation, backups, one troubleshooting entry per
  error code with the messages of the code, the known limits.
- `docs/ARCHITECTURE.md`: the two layers, one step, the modules, the safeguards, the reasons for
  the main choices, the decisions set aside and what would reopen them.
- `scripts/smoke_test.py` and the demo page `docs/demo/index.html`; `docs/images/observe-demo.png`
  written by it.
- `observe` says which document and which view it describes (`loader_id`, `viewport`).
- `tests/test_tools_results.py`: the result of `wait`, `select_option`, `press_key`, `close_tab`
  and `observe`, each check with a defective tool it catches; the version read from `status`.
- `tests/test_invariants.py` gathers the invariants (exit point of every production tool, nothing
  on standard output, DevTools methods and scripts, environment reads, forbidden tracked files);
  `tests/test_layout.py` checks the layout and the hygiene of the repository (module names,
  pins and lock, no optional import, no real data, comments in English without history, module
  headers). Each check has its counter-proof.
- `.github/workflows/ci.yml`: Python 3.12, install, `compileall`, the suite without browser tests.
- `requirements.lock` regenerated from the tested environment.
- The parsing test of IPv6 sockets compares addresses, not their text, which differs between
  Python 3.12 and 3.13.

Proof:

```
.venv/bin/python -m pytest -q                       # 1205 passed, 54 skipped: no browser on PATH
PATH=<dir with a chromium link>:$PATH .venv/bin/python -m pytest -q   # 1259 passed, browser tests included
.venv/bin/python -m compileall -q src               # no output, exit code 0
```

On a fresh clone, following the README and the operator guide, with Python 3.12.3:

```
.venv/bin/python -m pytest -q -m "not browser"      # 1205 passed, 54 deselected
.venv/bin/python scripts/smoke_test.py              # exit code 3 without a browser, 0 with Chromium 141
PATH=<dir with a chromium link>:$PATH .venv/bin/python -m pytest -q   # 1259 passed
```

Measured:

- Python 3.12.3 writes an IPv4-mapped IPv6 address as `::ffff:7f00:1`, Python 3.13.14 as
  `::ffff:127.0.0.1`; the server's loopback check reads the mapped address in both.
- Chromium 141 started with `--remote-debugging-port=9222` listens on `127.0.0.1:9222` only.
- Read in the source of the MCP SDK 1.25.0: its client starts a server with `HOME`, `LOGNAME`,
  `PATH`, `SHELL`, `TERM` and `USER` only. The native window needs `DISPLAY` or `WAYLAND_DISPLAY`,
  so a connection made that way needs one of them in its environment block.
- The server announces `mcp-server-diwall-browser 1.25.0` when a session opens; `status` names
  the version then current.

Remaining:

- Pin the actions of the workflow by commit hash before any publication; they are referenced by
  version tag.
- Run the operator guide on Debian with a real gocryptfs volume, a real confirmation window and the
  browser profile in the encrypted directory; none could be run in this environment.
- Check with Claude Code which environment it gives the server, and whether the confirmation
  window opens from it.

## 2026-10-03 — The keys of the viewport follow the specification

### `observe` states the viewport with the keys the specification names

Decided: the `viewport` of the `server` part of `observe` carries `width`, `height`, `scroll_x`,
`scroll_y` and `content_height`, in CSS pixels. It replaces the `x`, `y`, `width`, `height` and
`scale` that the previous entry on this subject chose.

Why: the perception specification (PER-14) names these five keys; the session that added the
viewport did not have that text and wrote the keys from the browser's own names. The image scale is
not lost: the `image` key already carries it. `content_height` is what tells a model that the page
goes on below the view, which `scale` never did.

How to check that it holds: `tests/test_tools_results.py::test_observe_states_exactly_what_the_perception_specifies` serves a page of 2000
pixels scrolled by 300 and expects exactly `{"width": 800, "height": 600, "scroll_x": 0,
"scroll_y": 300, "content_height": 2000}`; on the code before this change it fails.

Rejected: keeping `x`, `y` and `scale` next to the specified keys. A key the specification does not
name is a key a client may come to depend on, and the five keys of the specification are enough.

`counters` keeps its seven keys: the six of PER-14 and `marks` and `tree_lines`, which the perception
already gave before this change. Removing them would break a contract in use; the specification
lists the six it requires, not the only ones allowed.

## 2026-10-03 — A first run on a real volume, a real browser and a long public page

### What was run

A throw-away gocryptfs 2.5.1 volume was mounted on Debian and the server was started on an operator
profile that points at it, with Opera 136 (Chromium 152) launched on a profile kept in that volume
and a debugging port on the loopback interface. Through the MCP SDK client, the server opened the
home page of a public shopping site, filled the search field, pressed Enter, scrolled and
observed. `status` read `mounted`, `profile_encrypted: true` and `confirmation_channel: native`;
the journal received one line per call and the typed text appears in it as `<typed>` only. Through
Claude Code, `claude mcp list` showed the server connected and `status` read
`confirmation_channel: native`.

### Two findings, not yet diagnosed and not fixed

- On the results page, the observation held 150 marks (`marks_truncated`) and 400 tree lines
  (`tree_truncated`) with 1005 elements left unmarked. The buttons of the cookie banner that covered
  the lower half of the view were not among the marks, so the model could not answer the banner.
  This is the cap the specification sets; the limit is now written in the README and the guide.
- In the image of that page, several boxes do not sit on the element their mark names: the box of
  the search field is narrower than the field, and after a scroll of 500 pixels the boxes of the
  price filters lie about 200 pixels below where the filters are drawn. Marks 143 to 150 are drawn
  over the banner that covers the elements they name. The cause is not measured: the page may have
  changed layout between the snapshot and the capture, or the boxes may be computed in another
  scroll state. On the local demo page of the smoke test the boxes are aligned. Nothing was changed.

How to check that it holds, when it is looked at: run the same sequence against the same page with
`scripts/smoke_test.py --save-image` style captures before and after a scroll, and compare each
box with the element's position read from the accessibility tree in the same observation.

## 2026-10-03 — The mask check on Chrome 154, the download intermittence and the page zoom

The browser available when this was written is Chromium 141.0.7390.37 (preinstalled, Linux). The
failures reported on Chrome 154.0.8037.97 could not be replayed as such; what could be measured, and
what could not, is said under each heading.

### The mask check took anti-aliased text for a mask that overflows

What was measured, before changing anything. `docs/demo/index.html` observed through `Perception` at
three screen scales on Chromium 141, the published image read back, every group of pixels of exactly
the mask colour `(40, 40, 40)` listed (8-connected groups, whole image; the box is the field's
`DOM.getContentQuads` box scaled to the image):

| scale | image | box of the password field (image pixels) | mask group | groups apart from it |
|---|---|---|---|---|
| 1 | 1280×713 | (98.7, 153.4)–(350.7, 180.4) | 7084 px, bbox (98, 153)–(351, 181), touches the box | 0 |
| 1.5 | 1600×892 | (123.4, 192.7)–(438.4, 226.9) | 11060 px, bbox (123, 192)–(439, 227), touches the box | 0 |
| 2 | 1600×891 | (123.4, 193.0)–(438.4, 227.4) | 11060 px, bbox (123, 193)–(439, 228), touches the box | 6 (sizes 2, 1, 1, 1, 1, 1) |

- The mask does not overflow on this browser: it extends at most 0.7 pixel past the box on each side,
  which is the rounding outward of a box with fractional edges. Nothing in production was changed.
- The six groups apart from the mask at scale 2 sit at rows 41 to 66, a hundred and more pixels above
  the field; each is surrounded by `(0, 0, 0)` and `(255, 255, 255)` pixels and by pixels of 37 to 41
  grey, which is the anti-aliasing of the black heading and paragraph text. So the colour `(40, 40, 40)`
  does occur in page text by chance on a browser, here outside the 12-pixel window and so not seen
  by the check.
- The message of the failure, `the mask goes 12.7 pixels beyond the box`, is exactly what one text
  pixel of the mask colour gives at the left edge of the window at scale 1: the box starts at
  x = 98.7, the window at `floor(98.7) − 12 = 86`, and 98.7 − 86 = 12.7. The word "Password" is in
  the same `<label>` as the field, a few pixels to its left, so its glyphs are inside the window.
  Reproduced on the real image of scale 1 by painting one pixel `(40, 40, 40)` at (86, 165): the
  check as it was gives `the mask goes 12.7 pixels beyond the box`; the corrected check gives
  nothing. This shows the mechanism with the number; it is not a replay of Chrome 154's own pixels,
  which were not available here (the operator's range of columns 36 to 350 is wider than the field
  at these coordinates and is consistent with the glyphs of the label, which is an inference, not a
  measurement).

Decided: `mask_found_apart` (in `tests/test_scale_integration.py`) takes as the mask only the group of
pixels of the mask colour that is joined, by a side or a corner, to the inside of the box, looked for
inside the same 12-pixel window. The tolerance (2), the window (12) and the colour are unchanged. A
failing check still fails on a mask that goes more than the tolerance beyond the box, and on a mask
that does not cover it.

Why the joined group and not the rows wider than half the box: the group is measured on the four
sides the same way, so a mask that overflows to the left or right is seen as well as one that
overflows above or below; a row wider than half the width sees the vertical overflow only.

Rejected: raising the tolerance or narrowing the window, which would let a real overflow through; and
changing the mask colour, which would only move the chance of a collision.

How to check that it holds: `pytest -q tests/test_mask_check.py` (no browser). The same cases run
on the real check and on two checks written in the test with a defect. The check as it was first
written fails the exact-mask-with-page-pixels case; a check that only looks inside the box fails the
four overflow cases. Both defects were also introduced one at a time in `mask_group` by hand and the
cases failed. With a browser, `pytest -q tests/test_scale_integration.py` passes at 1, 1.5 and 2.

### The page zoom: sizes and boxes hold, the image and its masks do not

Measured on Chromium 141.0.7390.37 only (Chrome 154 was not available), on the demo page, at page
zooms of 100, 125, 150 and 200 % and at screen scales of 1 and 1.5 (eight browsers, each with a blank
profile).

How the zoom was made: the browser's own description of its protocol (`/json/protocol` on the
debugging port, read on the loopback interface) has no command or event that mentions a zoom, so a
page zoom cannot be set through the protocol. A zoom level written in the profile's preferences
before the start (`partition.default_zoom_level.x`, the power of 1.2 that gives the factor) reaches
the page: `devicePixelRatio` is zoom times screen scale (1.25, 1.5, 2 at a scale of 1; 1.875, 2.25, 3 at
1.5), `innerWidth` falls to 1024, 853 and 640, and `Page.getLayoutMetrics` reports `zoom` 1.25, 1.5 and
2. A per-host zoom entry for `127.0.0.1` had no effect, and the keyboard route (Ctrl +) was not tried;
whether the browser keeps the two kinds of zoom in the same way is not confirmed. The measuring
probe opened its own connection and called methods that the server's list does not allow
(`DOM.querySelector`, `Page.captureScreenshot` without a clip); the list bounds the server, not a
measurement.

What was read, at every combination:

- `Page.getLayoutMetrics`: `visualViewport.clientWidth` stays in device pixels of the whole window
  (1280 at a scale of 1, 1920 at 1.5) and `cssVisualViewport.clientWidth` falls with the zoom (1024,
  853.33, 640 at a scale of 1). Their ratio is exactly `devicePixelRatio`, so `_device_scale` is
  the screen scale times the zoom.
- `DOMSnapshot.captureSnapshot` bounds: in device pixels. The left edge of the user-name field is
  106.7 CSS px; the snapshot gives 133.38, 160.05, 213.39 at a scale of 1 and 200.06, 240.08, 320.09
  at 1.5 for zooms of 125, 150, 200 %: the ratios are 1.25, 1.5, 2 and 1.875, 2.25, 3. The document
  size it gives (`contentWidth`, `contentHeight`) is in the same unit.
- `DOM.getContentQuads` and `getBoundingClientRect` agree to the hundredth, in CSS pixels, at every
  zoom; the boxes the server rebuilds from the snapshot (`bounds` divided by the ratio) agree with
  them too, as do `viewport.width`, `height` and `content_height` with what the page says.
- Clicks: the point taken from the quads reaches the same element by `DOM.getNodeForLocation` and by
  a real `Input.dispatchMouseEvent`, with the same client coordinates, for three elements at each of
  the eight combinations (24 of 24). This was outside what was asked and is not guarded by a test.

What does not hold: the image. The server cuts the screenshot with a clip given in CSS pixels
(`cssVisualViewport`). The browser reads that clip in CSS pixels times the zoom. At 100 % the two
are the same. At 125, 150 and 200 % the image is 1/zoom of the view, from its top-left corner
(1024×570 of a 1280×713 view at 125 %), and the page is painted in it at zoom times the screen
scale, while the server places its masks and marks as if it were painted at the screen scale alone.
The proof, read from the painted page and not from a box the browser states: with the clip
multiplied by the reported zoom, the image is the whole view and the top, bottom and right edges of
the unmasked user-name field are painted within 0.4 pixel of its box times `devicePixelRatio`, at all
six zoomed combinations; with the server's clip, no border is found within 8 pixels of the box
at 125 and 200 % (at either scale) and none for the top edge at 150 %.

The gap, measured with the real server (`Perception.observe` on the demo page) as the share of the
painted password field that is mask colour in the published image:

| zoom | screen scale 1 | screen scale 1.5 |
|---|---|---|
| 100 % | 100.0 % | 100.0 % |
| 125 % | 0.0 % | 0.0 % |
| 150 % | 0.0 % | 0.0 % |
| 200 % | 0.0 % | 0.0 % |

At every zoom other than 100 % the field is published uncovered, and `capture` reads `ok`. At 125 %
and a scale of 1 the field is painted at (123, 191)–(437, 225) of the 1024×570 image and the mask is
drawn at (98, 153)–(350, 181): they do not touch. The existing scale tests cannot see this, and the audit
is clean at every zoom: it compares the outlines and masks with the browser's box times the ratio
of the image to the view, which is the server's own placement, not the painted element.

Not corrected, by decision of the brief: it is the operator's to decide. What the measurement says of
the way to close it: the clip multiplied by the zoom that `Page.getLayoutMetrics` reports gives an
image of the whole view with the masks and marks at the right ratio (image width over
`cssVisualViewport.clientWidth` is then zoom times screen scale). What was not measured: a scrolled
page at a zoom (the offset of the clip would have to follow the same unit), and `captureBeyondViewport`.
A server that refused to publish an image when `zoom` is not 1 would also close it, by failing closed.

How to check that it holds: `pytest -q tests/test_zoom_integration.py` (a browser is needed; it skips
without one). It guards what holds at the eight combinations: the zoom reaches the page; the browser
paints an element at its box times the pixel ratio; the viewport and the boxes of the demo page and of
a scrolled long page are in CSS pixels, with a counter-proof that fails when the zoom is left out of the
reading. It records what does not hold as six expected failures (the mask over the password field at
the three zooms and two scales), and the two combinations at 100 % pass as the control; the check of the
mask share is itself tried without a browser on drawn images and on a check that accepts a mask anywhere.
Remove the expected failure when the image follows the view.

### Two download tests that failed at random: the setting was closed before the browser had chosen

Measured on Chromium 141.0.7390.37, each run with a fresh browser. The two tests are
`test_a_download_that_begins_a_moment_after_the_click_ends_in_the_volume` (late) and
`test_a_download_begun_by_the_click_ends_in_the_volume_after_the_setting_is_closed` (slow).

Before any change, each test alone, in a new process, 30 times:

| test | passed | failed | how it failed |
|---|---|---|---|
| late | 23 | 7 | 6 × `condition not reached in time`, 1 × `FileNotFoundError` on a `.crdownload` file |
| slow | 22 | 8 | 8 × `condition not reached in time` |

The first kind is the one the operator saw. The second is another cause, in the test itself, below.

What was waited for, what the browser had done, and when. A probe outside the repository replayed the
bench of the two tests (fresh browser per run) and wrote on one clock the browser's download and loading
events, the server's calls on the download setting and its own waits, and every change in the volume's
download directory, then kept watching 18 seconds after the click returned. 40 runs of each case:

- late: 35 ended in the volume, 5 did not; slow: 36 did, 4 did not.
- In all 9 failures the server had done what it was meant to: `_settle` returned that a load had
  started, `wait_begin` returned `True` on `Browser.downloadWillBegin` within a millisecond of the
  event, and `deny` was then sent 0.0 to 0.2 ms after the announcement. In 8 of the 9 the browser
  sent no `Browser.downloadProgress` at all; in the ninth (slow) it sent one `inProgress` 3 ms after
  `deny` was sent. In all 9, no file was ever created in the 18 seconds and neither a completion nor a
  cancellation came: the download was refused, silently.
- In the 71 successes, the first `inProgress` came between 1.3 ms before and 4.6 ms after the moment
  `deny` was sent (late) and between 0.3 ms before and 5.0 ms after (slow; six runs sent `deny` about
  290 ms late, see the end). The first change in the download directory was seen between 1.5 ms before
  and 12.8 ms after the announcement in the 56 runs where the probe logged it (the other 15 late runs
  ended before it did). So a download for which `deny` arrived after the browser had chosen is not
  cancelled, as the earlier measurement said; one for which it arrived before is. And the first
  progress is not the moment of the choice: in the successes it can follow `deny`, and in the ninth
  failure it followed `deny` and the download died all the same.

The three causes the brief names, separated by these numbers: the browser is not slow to write (the
files of the successes appear within 13 ms of the announcement, the failures never write in 18 s); the
server does see the event (`wait_begin` returned `True` in every failure, 0.0 to 0.1 ms after it); the test does not wait less
than the server's own delay (it waits 10 s, the server's waits add to 0.8 s). The cause is a fourth one: the
browser announces a download before it has chosen the behaviour that applies to it, and the server
closed the setting at the announcement.

Proved by intervention, not by the correlation alone: with the setting closed only after the first
progress of the announced download (a wait of at most one second), late ended in the volume 40 times of
40 and slow 40 of 40; with a fixed wait of 5 ms or of 50 ms before `deny`, late 40 of 40 each. The
unchanged code, in the same probe: 35 of 40 and 36 of 40.

Decided (production, `evidence.py`): `DownloadManager.wait_begin` returns, once a download is announced,
only when the browser has reported a first progress for every download announced since the last
`prepare`, or when the same `timeout_s` has passed again (a warning is logged then). The setting is
closed right after, as before, by the same `forbid`. The call site in `actions.py` does not change.

Why this and not less: the setting keeps naming the same directory of the volume, for a few
milliseconds more, and only when a download has been announced; a download that is never taken up
costs at most one more `settle_download_start_s` (0.5 s) and the setting is closed anyway. No control is
weaker: no file can land outside the volume, and `forbid` still runs in the `finally` of every click.

How to check that it holds:

- `pytest -q tests/test_download_acknowledgement.py` (no browser): a fake browser that announces a
  download and applies the setting in force `0.05` s later. The manager keeps the download; a manager
  written in the test that returns at the announcement, as it did, loses it. On the code before the
  change three of these five tests fail (the other two are the counter-proof, which asserts the loss,
  and the check that a download never taken up does not hold the setting open).
- Each test alone, in a new process, after the change: late 130 runs, no `condition not reached`;
  slow 130 runs, 1 `condition not reached` (the first 30 runs), none in the 100 that followed. The probe
  on the changed code: slow 100 of 100, late 60 of 60. The tests with a trace of the download path
  (plugin outside the repository), slow 120 of 120, and 80 of 80 while four processes were started to
  load the processor (the load itself was not measured during the run, only at the start).
- The whole browser suite, 10 times each, on the code before and after: 2 of 10 runs failed before (one
  of each test), 0 of 10 after.

What is not explained: the one `condition not reached` of the slow test after the change (1 in 130
isolated runs, 0 in 360 traced or probed runs). Not diagnosed: the failing run was not traced. One
reading, not confirmed: the first progress is a weaker sign than the wait assumes (the ninth failure
above had one and died), so the browser may choose a little after it and a `deny` that follows it by a
fraction of a millisecond can still win rarely. What remains to try: a traced loop of the slow test
until it recurs; and, if it is that window, wait for the file the browser creates in the volume
instead of the first progress (not tried: it needs the manager to look in the volume, which the manager
does not do today).

The test that raises: 1 of the 30 late runs before the change, and 3 of the 100 after, ended in
`FileNotFoundError` from the test's own probe: it lists the files of the download directory, then reads
one; the browser renames `<id>.crdownload` to `<id>` between the two. The download itself ended in the
volume. Not changed, because the brief forbids changing an existing test to make it pass. The change
that would remove it is in `complete()` of both tests: read inside a `try` that ignores `OSError` and
go on to the next file.

Also measured, not changed: in 6 of the 36 successful slow runs `deny` left about 290 ms after the
announcement. `_settle` polls every 50 ms for a load in progress; a navigation that turns into a
download starts and ends loading within one poll, so it reports no load started and waits for its own
0.3 s limit before the wait for the download is skipped. These runs were safe, because the download had
been taken up long before; they cost the action 0.3 s.

A third test is intermittent too, with or without the change: `test_counter_proof_without_the_wait_a_download_that_begins_late_is_refused`
sets the wait to zero, so the setting is closed as soon as the load ends. Alone, alternating the code
before and after the change 80 times each: 4 failures of 80 before, 4 of 80 after. (A first run of 60 and
60 gave 0 and 3: the difference was chance, which the alternating run settled.) Not traced; the end of the
load and the announcement come within a few milliseconds of each other, the end of the load first in the
timelines above, and when the announcement comes first the browser may keep the download and the test
finds a file. Not changed. A fact worth keeping: since Python 3.12 `asyncio.wait_for(x, 0)` raises
`TimeoutError` even when `x` could finish at once, so `wait_begin(0.0)` returns `False` at once with the
code before and after the change.

Rejected: lengthening the tests' timeouts (the failures never complete in 18 s, so no wait of the test is
short); a retry around the tests, or removing an assertion; a fixed sleep before `deny` (it removes the
failure here but is a guess at the browser's speed on another machine, where the wait for the
browser's own acknowledgement is not); never sending `deny` between a gesture and the download
(it would leave the setting open when no download comes); changing `wait_begin` to return as soon as the
file exists (the file name is chosen by the browser and the volume is not read by the manager).

### What is done, with the command that shows it, and what remains

Done (Chromium 141.0.7390.37, Python 3.13.14; the suite without a browser also on Python 3.12.3):

- The mask check no longer takes page text for a mask: `pytest -q tests/test_mask_check.py` (22 passed,
  no browser) and `pytest -q tests/test_scale_integration.py tests/test_mask_check.py` (43 passed).
- The page zoom is measured, and what holds is guarded: `pytest -q tests/test_zoom_integration.py`
  (37 passed, 6 expected failures that record the mask gap).
- The cause of the random download failures is removed in the code and kept by a test:
  `pytest -q tests/test_download_acknowledgement.py` (5 passed).
- `pytest -q -m "not browser"`: 1451 passed. `pytest -q`: 1570 passed, 6 expected failures.
  `python -m compileall -q src`: no output.

Remains:

- Replay on Chrome 154: `pytest -q tests/test_scale_integration.py tests/test_zoom_integration.py`. The four
  scale tests that failed there have not been seen to fail or pass on that browser here; the mechanism
  was reproduced on Chromium 141 by painting one pixel of the mask colour into a real image.
- The decision on the page zoom, which the operator takes with the numbers above. Until then the
  operator guide and the README say to keep the zoom at 100 %.
- The one remaining `condition not reached` of the slow download test (1 in 130 alone); the read in
  `complete()` of the late download test that fails when the browser renames its file (3 in 100); the
  intermittence of the counter-proof test (4 in 80). None is traced to its end.
- The test browser tries to reach Google services in the background (the environment's proxy refused
  378 connections during 80 runs of one test); the launcher does not disable background networking.

## 2026-10-04 — The image follows the view at any page zoom; three repairs of tests

Measured on Chromium 141.0.7390.37 (headless, as root in a container, Python 3.13.14). Chrome 154 was not
available here; what the operator measured on it is quoted as such, and what was not replayed on it is
said under each heading.

### The cut of the screenshot is in CSS pixels times the page zoom

Decided (production, `perception.py`): the clip given to `Page.captureScreenshot` is the scroll offset
and the size of the view, in CSS pixels, each multiplied by `visualViewport.zoom` of the same
`Page.getLayoutMetrics` that gave the view (`_screenshot_clip`). The decoded image must be within 2
pixels, on either axis, of `visualViewport.clientWidth` by `clientHeight`, the view in device pixels
(`_image_fits_view`). A zoom that is absent, not a number, not finite or not above zero gives no
screenshot call at all (`_page_zoom`). In each case `capture` reads `unavailable`, the notice says so and
the tree is still served. The second reading, the one that compares the boxes before and after the image,
compares the zoom of the two readings too.

Why: the browser reads the clip in CSS pixels times the zoom, so a clip in plain CSS pixels cut the top
left part of the view at any zoom other than 100 % and the masks, placed for the whole view, landed
beside their fields. Measured here with a clip in CSS pixels, the size of the image on the demo page:

| zoom | view in device pixels, scale 1 | clip in CSS pixels | clip times the zoom |
|---|---|---|---|
| 100 % | 1280 × 713 | 1280 × 713 | 1280 × 713 |
| 125 % | 1280 × 713 | 1024 × 570 | 1280 × 713 |
| 150 % | 1280 × 713 | 853 × 475 | 1280 × 713 |
| 200 % | 1280 × 713 | 640 × 356 | 1280 × 713 |

At a screen scale of 1.5 the view is 1920 × 1070 and the clip in CSS pixels gives 1920 × 1070, 1536 × 855,
1280 × 713 and 960 × 534; the clip times the zoom gives 1920 × 1070 at 100, 125 and 200 % and 1919 × 1070 at
150 %. `visualViewport.zoom` and `cssVisualViewport.zoom` were both equal to the page zoom (1, 1.25, 1.5, 2);
the first is the one read, as the operator measured it on Chrome 154 (1, 1.25, 1.5, 2 at 100 to 200 %, images
of 780 × 493, 780 × 492, 780 × 493 and 780 × 493 with the clip times the zoom, in a window of 780 × 493).

How the cut relates to the view, measured on `long.html` (it has a scrollbar), unscrolled and scrolled
by 500 CSS pixels, at the eight combinations, against an unclipped capture of the same view: the image
with the clip times the zoom is the top left crop of the painted view, pixel for pixel (mean absolute
difference 0.0 in 16 of 16), and it differs by 2.1 to 5.1 from the same view stretched to its size. It is
1 pixel narrower than `visualViewport.clientWidth` at a screen scale of 1.5 (1896 against 1897) and as wide
as the view at a scale of 1. The unclipped capture is wider than the view by the scrollbar (1280 against
1265 at a scale of 1); `clientWidth` is the width without it, which is what the clip covers.

Why a guard and not a fallback: a zoom read as 1 when it is missing, or an image taken for good because the
server's own arithmetic says it should be, is the defect that was measured (0 % of the field covered, `capture`
`ok`). The size of the image is the one thing that is checked against what the browser states about the
view, and it fails closed.

Controls, all of them also run on a defective version that must fail:

- `pytest -q tests/test_perception_zoom.py` (91 tests, no browser, on a simulated page that answers at a
  zoom, `tests/fixtures/zoomed_page.py`): the clip is the offset and size times the zoom for the four zooms
  and two scales; the mask covers the field and a block of a colour found nowhere else shows where the
  browser paints it; the check fails on a clip whose offset is not multiplied and on a clip without the
  zoom; with the size guard removed, a clip without the zoom publishes a misplaced mask; a zoom that is
  absent, 0, negative, NaN, infinite, text, null, a boolean or a list gives no image and no screenshot
  call; an image 3 pixels from the view on either axis, in either direction, is withheld and one 2 pixels
  from it is not; bytes that are not an image give no image; a browser that goes wrong three ways in a row (a
  zoom left out, a zoom of 0, an image of the wrong size) never publishes one; a zoom that changes between
  the two readings withholds the image, and the check fails on a reader that sees the same zoom twice; the
  evidence image is cut the same way.
- `pytest -q -m browser tests/test_zoom_integration.py tests/test_zoom_scrolled_integration.py` (40 and 64
  tests): the six cases of the mask test pass without the expected failure; a new test requires that the
  image be published, because the old one passes when none is; on a page scrolled so that the password field
  is near the bottom of the view or in the middle of it, at the four zooms and two scales, the block of the
  colour is where the browser paints it, the mask covers the field and goes no further than 2 pixels beyond
  it, and no edge of the mask lies more than a pixel inside the field. The same check fails on a clip whose
  offset is not multiplied by the zoom (every case at a zoom other than 100 %), on a clip without the zoom
  (the image is withheld, `capture` `unavailable`), and, with the guard removed, on that clip (a misplaced
  mask is published) and on a zoom read as 1.
- Against the module as it was at the start of the session, the three checks of the image fail at every
  zoom other than 100 % (18 of 24 runs; the 6 at 100 % pass).

Rejected: refusing every image when the zoom is not 100 % (the zoom of a site is kept from one session to
the next, and the control is possible); keeping the advice to leave the zoom at 100 % as the only protection
(it rests on the operator); a wider tolerance than 2 pixels for the size; reading an absent zoom as 1.

### A box is placed with the view the browser states, not with the size of the image

The image is a crop of the view, not the view stretched to its size, and it can be a pixel short of it
(above). `render` placed a box with the ratio of the image to the view (`image.width / viewport.width`),
which is a little smaller than the browser's ratio when the image is a pixel short: a box at the far edge
moved toward the origin by up to a pixel. Measured with the real server, on a page whose password field
ends 24 CSS pixels from the right edge of the view, scrolled so that the field is near the bottom, at a
screen scale of 1.5 (the image is reduced to 1600 pixels; deviations of the mask's edges from the painted
field in pixels of the published image, negative on the right edge meaning the mask stops inside the field):

| zoom | right edge before | right edge after | left edge before | left edge after |
|---|---|---|---|---|
| 100 % | −0.46 | +0.54 | −0.98 | −0.98 |
| 125 % | +0.13 | +0.13 | −0.77 | −0.77 |
| 150 % | −0.27 | +0.73 | −1.55 | −0.55 |
| 200 % | −0.08 | +0.92 | −1.12 | −0.12 |

Before, 3 of the 4 right edges stopped inside the field (by under half a pixel here; the error is the
distance of the field from the origin times 1/1897, so it would reach a pixel at the far edge: computed, not
measured). After, none of the 16 placements measured (the two vertical places, the four zooms, the two
scales) has an edge inside its field; at a scale of 1 the two were the same (at most 1 pixel outward, by the
rounding that always goes outward). On a first version of the page, whose field ended at the right edge of
the view, the right edge of the mask stopped 0.84 pixel short of the box before and after: that is the column
the image lacks (1 pixel at full size), which no mask can cover.

Decided: `render` takes `device_view`, the size of the view in device pixels from `visualViewport` of the
same metrics (`_device_view`), and places boxes with its ratio to the view in CSS pixels. Without it, the
image is taken for the view as before. Control: `pytest -q tests/test_perception_zoom.py`, a check on four
boxes whose far edges fall half way between two device pixels, with an image a pixel short on one axis or
both: placed with the view the browser states, every mask covers its box; placed with the size of the image,
the four are a pixel short (the check fails).

Rejected: passing `_device_scale` (the factor used for the snapshot) as the ratio. Tried first, it passes
the same measures, and it breaks `test_audit_catches_a_mask_that_misses_its_field_when_the_factor_is_ignored`
of the earlier session: when that test makes `_device_scale` return 1, the boxes and the ratio are wrong
together and the mask lands right by chance, so the test no longer sees the defect it stands for. The size of
the view is a second statement of the browser that does not share the defect. Not changed: the rounding of
the height at the reduction to 1600 pixels (`round(height × scale)`), under half a pixel at the bottom edge
of the image at the most; no inward edge was measured.

### What the guide and the README said about clicks at a zoom

They said that the clicks are right at a page zoom. The only basis in the repository is the probe of the
earlier entry (24 of 24, no test). The sentence is gone; the documents say the probe was made and that no
test replays it. Not measured now either.

### What was not measured

The zoom made by the Ctrl + keys in a browser that is not headless (the protocol has no command for a zoom;
the tests write the default zoom of the profile, as before); a screen whose scale really is 1.5; the tests of
this entry on Chrome 154 (the operator measured the size of the cut there, the browser tests were not
replayed). The command for the operator: `pytest -q -m browser tests/test_zoom_integration.py tests/test_zoom_scrolled_integration.py tests/test_scale_integration.py`.

### Three repairs of tests

The three modifications of existing tests that were allowed, and no other: the expected failure of the mask
test is gone (with the sentence of its module header that spoke of a known gap); the `complete()` probe of the
two download tests; the racy counter-proof test is replaced.

The probe. The two download tests listed the download directory and read a file in it; the browser renames
`<id>.crdownload` to its final name, and the read raised `FileNotFoundError`, an error of the probe. The read is
now one helper (`holds` in `tests/fixtures/download_probe.py`) that answers false when the file is not there or
goes away; the size or the content the tests wait for, and their delay, are as before. Tested without a
browser (`tests/test_download_probe.py`): a file that goes away between the listing and the read gives false and
does not raise; a file of the right size or content gives true; one of the wrong size or content gives false;
the same check on a probe without the protection fails with `FileNotFoundError`. Each test alone, in a new
process, 200 times: `test_a_download_begun_by_the_click_ends_in_the_volume_after_the_setting_is_closed` 0
failures in 200, `test_a_download_that_begins_a_moment_after_the_click_ends_in_the_volume` 0 failures in 200
(before the change to the launcher below); and again on the final head, with the options of the launcher below, 0
failures in 200 for each. The earlier entry's reopening condition (a failure on Chrome 154, or three in 130
here) did not occur.

The counter-proof. `test_counter_proof_without_the_wait_a_download_that_begins_late_is_refused` closed the
setting at once after the click and expected a download that begins 0.2 s later to be refused. Alone, 200
runs: 4 failures (2 in 100 with a trace, 2 in 100 without; the earlier entry had 4 in 80 before the change
and 4 in 80 after). The trace (a plugin outside the repository that stamped the browser's download events,
the server's calls on the setting, the click and the files of the volume with their modification times, on
one clock): in 10 of the 100 traced runs the browser announced the download (`Browser.downloadWillBegin`),
always after the server had sent the call that closes the setting; in 8 of them it refused the download (no
progress, no file); in the other 2 (runs 35 and 98) it had already written the file: its modification time
is 624.83 and 603.24 ms on the clock, while the server saw the end of the load at 627.08 and 604.08 ms and sent
the closing at 628.00 and 604.57 ms (the file is 2.3 and 0.8 ms before the end of the load, 3.2 and 1.3 ms
before the call). In the 100 runs the call left 0.14 to 0.92 ms after the end of the load and took 0.68 to
6.07 ms to be answered. The page's response and the end of the load come together, so the browser can choose
before the server can close: that a close made at once refuses is not true of a real browser, and the test's
premise (its comment said the refusal did not depend on a race) was wrong.

Decided: the test is removed, and the property it stood for is tested where the browser's timing is not in
play, on the simulated browser that chooses after a set delay (`tests/test_download_acknowledgement.py`): a
download announced after the setting is closed is refused (no wait, nothing in the volume); one announced 50
ms after the gesture, with the wait, is taken up; and the check of the refusal, run on a manager that never
closes the setting, sees the download taken. Rejected: a retry around the test, a longer wait, or an
assertion that tolerates one file (each hides what the measure shows).

The launcher. `tests/fixtures/browser_launcher.py` (the launcher of the tests; nothing else changes) now
starts the browser with `--disable-background-networking`, `--disable-component-update` and
`--disable-sync`, and with `--no-proxy-server` and `--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE
127.0.0.1`. The environment's proxy counts the connections it refuses, shown after a command: for one run of
the 188 browser tests, 202 before any change; 181 with the three options asked for, which ask the browser
not to connect and left two attempts at each start (`www.google.com:443` and `android.clients.google.com:443`;
tried and not removed by `--no-pings`, `--disable-domain-reliability`, `--metrics-recording-only`, the
phishing-detection and Safe Browsing options, `--disable-default-apps` and `--disable-features` with a list
of services); 3 with the last two options added, all three from `scripts/smoke_test.py`, which has its own
launcher and is not touched. Resolving nothing but `127.0.0.1` is by itself not enough with a proxy in the
environment (the proxy resolves the name), hence both options. One run of each count; the variance was not
measured. The 188 tests pass with the options. Rejected: touching the launcher of `scripts/smoke_test.py` or
the browser options of the operator's own launch.

### What is done, with the command that shows it, and what remains

Done (Chromium 141.0.7390.37; Python 3.12.3 on a fresh clone of the branch, with `requirements.lock`):

- The cut is in CSS pixels times the zoom, the image is checked against the view, the zoom is compared at
  both readings: `pytest -q tests/test_perception_zoom.py` (91 passed, no browser).
- The six cases of the mask test pass, and the scrolled page holds at every zoom and scale:
  `pytest -q -m browser tests/test_zoom_integration.py tests/test_zoom_scrolled_integration.py` (104 passed,
  none expected to fail).
- The masks are placed with the view the browser states: the same file, and
  `pytest -q -m browser tests/test_scale_integration.py` (the earlier counter-proofs still fail where they must).
- The two download tests no longer fail on the rename: `pytest -q tests/test_download_probe.py` (2 passed);
  0 in 200 for each alone, twice. The replacement of the racy test:
  `pytest -q tests/test_download_acknowledgement.py` (9 passed).
- `pytest -q -m "not browser"`: 1547 passed, 188 deselected. `pytest -q`: 1735 passed in 161.98 s.
  `python -m compileall -q src`: no output. No method was added to `ALLOWED_METHODS`; the probes of this entry
  used only methods of the list (`Page.getLayoutMetrics`, `Page.captureScreenshot` with and without a clip,
  `Runtime.evaluate`), on a connection of their own.

Remains:

- Replay on Chrome 154: `pytest -q -m browser tests/test_zoom_integration.py tests/test_zoom_scrolled_integration.py tests/test_scale_integration.py`.
  Complete when the 188 tests of `-m browser` pass there; if the scrolled-page tests report a mask that stops
  more than a pixel inside its field, the rounding of the cut on that version differs from the one measured here.
- The zoom of the Ctrl + keys in a browser that is not headless. Complete when the same measure
  (`visualViewport.zoom`, the size of the image, the mask over the field) is made after pressing the keys in a
  headed browser and agrees with the profile's default zoom, or differs and is written down.
- A test that replays a click at a page zoom. Complete when `tests/` has a browser test that clicks a marked
  element at the four zooms and two scales and reaches it (the probe of the earlier entry did, 24 of 24).
- A screen whose scale really is 1.5 and not forced by `--force-device-scale-factor`. Complete when the
  scale tests are replayed on one.

## 2026-10-04 — A click lands on its target at every page zoom; the node lookup of a click reads a point of the document

Measured on Chromium 141.0.7390.37 (headless, as root in a container, Python 3.13.14 and 3.12.3). No browser was on
the `PATH` (`command -v chromium chromium-browser google-chrome google-chrome-stable brave-browser` printed nothing,
exit code 1). This environment provides a Chromium outside the `PATH`; a link named `chromium` on the `PATH` of the
session's shell, outside the repository, let the launcher of the tests find it, and the launcher is unchanged.
Chrome 154 was not available here: what the operator reported on it is quoted as such, and what was not replayed on it
is said under each heading.

Starting point: `realisation/p9-masque-et-zoom` at `ff8c433`, as the brief said; the environment named another branch and
the brief was followed. On that revision here: `pytest -q -m "not browser"` 1547 passed and 188 deselected (as root, so
the test that runs as root only passes), and `pytest -q -m browser` 188 passed in 116.51 s. The operator's own measure of
the same revision, as given with the brief: 1546 passed, 1 skipped and 188 deselected without a browser; 125 passed in
the three zoom and scale files and 188 of 188 browser tests on Google Chrome 154.0.8037.97 (Debian, Python 3.13.5); the
two download tests and the two tests of `tests/test_download_acknowledgement.py` that replace the unstable one, each
alone, 0 failures in 40 runs; with the cut of the screenshot made to leave the zoom out, 30 of the 104 cases of the two
zoom files failed.

### The click had no test; the first one found that it did not work on a scrolled page

The earlier entry recorded a probe that reached the right element 24 times out of 24 at the eight combinations of page
zoom and screen scale, and said no test replays it. That result agrees with what follows: every attempt that needs no
scroll passed on the server as it was. The new test, `tests/test_click_integration.py`, clicks by `Actions.click`, on the rig of
`tests/test_actions_integration.py` (the class and the fixture imported, with its `launched` fixture replaced by the
browser of the zoom and scale under test), the buttons of `tests/fixtures/pages/click-targets.html`: a button of 120 by
32 CSS pixels at (320, 500), one of 16 by 16 between two decoys of its size 4 pixels away on each side, and one placed at
2.5 heights of the view down (`250vh`, so at least two heights at every zoom). The page counts the clicks of each button
and, apart, the clicks that reach none (`window.__clicks`, `window.__stray_clicks`); a separate session reads them. A
click landed when its target received exactly one click, no other button any, none fell outside a button, and the click
returned no error (`assert_landed`, a function of those counts alone, `tests/fixtures/click_targets.py`). The fourth
case is the large button after the page was scrolled to put it in the middle of the view, before the observation.

On the server as it was (the production file of `ff8c433`), 8 combinations by 4 cases, 20 of the 32 attempts failed:

| case | what it is | failed at | passed at |
|---|---|---|---|
| `small` | 16 by 16, between its decoys; in view at every zoom | none | 8 of 8 |
| `large` | 120 by 32 at (320, 500) | 150 % and 200 %, at both scales (4) | 100 % and 125 %, at both scales (4) |
| `far` | at 2.5 heights of the view | 8 of 8 | none |
| `large-after-scroll` | `large`, the page scrolled first | 8 of 8 | none |

`large` fails at 150 and 200 % because the view is then 475 and 356 CSS pixels high and the button ends at 532: the
server has to scroll it in. The 12 attempts that passed are the 12 that needed no scroll, which is why the probe saw
24 of 24. Nothing was clicked in any failure: the server fails closed, but on a scrolled page it could not click.

What the browser said at a zoom of 100 % and a scale of 1, from a trace added for one run to `_click_at` and removed:

- `far`: quads `[320, 356.5, 440, 356.5, 440, 396.5, 320, 396.5]`, point (380, 376), scroll offset (0, 1426), the
  greatest the page allows. `DOM.getNodeForLocation(380, 376)` answered `No node found at given location`; the
  resulting `CdpError` left `Actions.click` (the exit point reports an exception it does not expect as
  `internal_error`; that was not run here). `document.elementFromPoint(380, 376)` gave `BUTTON#far`.
- `large-after-scroll`: quads `[320, 340, 440, 340, 440, 372, 320, 372]`, point (380, 356), offset (0, 160). The lookup
  gave node 8, the `body`; the target is 9: `element_obscured`.

Which point the lookup reads, on probes with a connection of their own (outside the server's list):

- A scan down a column at a scroll of 150 CSS pixels: the lookup says `small` for y in [310, 326), the box of the button
  in the document, at the five combinations scanned (100/1, 125/1, 150/1, 125/1.5, 150/1.5), where the box lies at view
  y [160.00, 176.00), [159.60, 175.60), [160.00, 176.00), [160.13, 176.13) and [159.78, 175.78). It is a point of the
  document in CSS pixels, at fractional zooms and scales too.
- On a page of 4000 by 2000 CSS pixels scrolled to (1300, 700), at the eight combinations: the view point gave no node
  8 times of 8, the view point plus the scroll offset, rounded once, gave the right button 8 times of 8, and the view
  point with only x moved gave no node 8 times of 8. Both axes are document coordinates.
- `cssVisualViewport.pageX` and `pageY` give the scroll offset exactly (1300.27, 700.27 at 125 % and 1.5);
  `cssLayoutViewport.pageX` and `pageY` are whole numbers (1301, 701). The server's `_viewport` reads the first.
- A first probe passed a point that was not a whole number (318.4) and did not find the button at the three combinations
  where the scroll offset is fractional (125/1, 125/1.5, 150/1.5); the cause was not examined, the server rounds its point.

The old reading was not only a refusal. On a page scrolled by 100 CSS pixels each way, with a banner fixed to the view
over the middle of a tall button, the server asked about the document point (300, 250), which lies on the button and
under no banner, accepted, and the click landed on the banner. That is `test_a_server_that_asks_for_the_node_at_the_view_point_clicks_the_banner_over_a_covered_button`, 8 of 8 combinations.

### Decided: the lookup is asked at the point of the document, and the offset is read strictly

Decided (production, `actions.py`): in `_click_at`, `DOM.getNodeForLocation` is asked at the middle of the box plus
the scroll offset of the view, rounded once; the mouse events keep the view point (with the offset in the lookup only,
the click lands in all 32 attempts of the first page and the 8 of the page scrolled in both directions). The offset is
`Actions._viewport`, which already read it for `scroll`, now with `strict=True` for the click: an offset that is
missing, null, a boolean, text or not finite is refused with `element_obscured` and a message that says the position
of the page could not be read, before any lookup or mouse event. The scroll keeps its lenient reading (an absent
offset reads 0, enough to see whether the view moved).

Why: the lookup answers for a point of the document and the box and the mouse events are in the view; on a page that is
not scrolled they coincide, which is all the earlier probe could see. Why strict: a click that cannot place its lookup
does not know what lies under the point it would click; reading 0 would ask at the view point again, silently.

The contract does not change: `Page.getLayoutMetrics` is already in `ALLOWED_METHODS` (nothing was added to it), no
error code, no shape of a result. The cost is one more `Page.getLayoutMetrics` per click.

Controls, each also run on a defective version that must fail:

- `pytest -q -m browser tests/test_click_integration.py` (264 tests). Against the production file of `ff8c433`, 36 of
  them fail: the three tests of the real path, 20 + 8 + 8 (the four cases, the page scrolled in both directions, the
  covered button); the 228 others, the counter-proofs included, pass. With the fix, all 264 pass.
- The counter-proof of the fix: the same check on a server whose offset reads 0 fails exactly where the page ends
  scrolled (20 of the 32 attempts of the first page, all 8 on the page scrolled in both directions) and passes where it
  does not; with the defect neutralised (the "defective" server reading the real offset) the 20 turn into
  `DID NOT RAISE`. A server that leaves out only the horizontal offset fails on the page scrolled in both directions, at the 8
  combinations.
- `pytest -q tests/test_click_lookup_point.py` (20 tests, no browser, so that the suite the continuous integration runs
  guards the fix): a simulated browser whose node lookup is wrapped to answer for a point of the document, as measured,
  on four pages (not scrolled, scrolled down, across, both ways); on the production file of `ff8c433` the three
  scrolled ones fail. A missing, text, null or boolean offset gives `element_obscured` with neither the lookup nor a
  mouse event sent; with the strict reading ignored, a missing, text or boolean one clicks.

Rejected: a lookup by `document.elementFromPoint` in an internal script (it reads a point of the view by the DOM
specification and would need no offset, but by that specification it does not enter frames, which was not tried, and it
replaces the method the written design of the click names; kept as the alternative if the lookup reads another point
on Chrome 154); adding the offset to y alone (x was measured to be a document
coordinate too, and a test fails on it); fixing the page or the test instead of the server.

Not measured: a click on an element inside a frame of a scrolled page; the two reads (the box, then the offset) are not
one atomic call, as the box and the lookup were not, and a page that scrolls itself between them was not tried; Chrome
154. If the lookup reads a point of the view on a version, the tests of the real path fail there for every scrolled
case, and so does the counter-proof that neutralises the offset.

### The tests

Pages and checks (`tests/fixtures/click_targets.py`, `tests/test_click_targets_page.py`, 51 tests, no browser): the page
is held to what the browser tests rely on (names, counters, sizes, places, no reference to anything outside it), each
check with variants that have the defect and are refused; the check that a click landed is refused on a click that
missed, doubled, hit a decoy, hit the page, or came back with an error.

The wrong points (`tests/test_click_integration.py`): a raw session sends the click to the point of the box, which it
reads as the server does, multiplied by the zoom, divided by it, and multiplied by the screen scale. At every
combination where the factor is not 1, 64 attempts, the click reached the page and no button (64 of 64) and the check
refused it; where the factor is 1 (32 attempts) the point is the right one and the check accepts it, and the raw
clicker at the point of the box lands at all 32 (case by combination), so that "all the wrong points fail" is not a
clicker that always misses. A click one button away from the small target (20 pixels either side) lands on the decoy
there, at the 8 combinations: the decoys are live.

Decisions, with their reason, their control and what was rejected:

- The large button is below the middle of the view. Two requirements pull one button apart: at 100 % the view is 713 CSS
  pixels high, so the button has to lie below 357 to be brought to the middle by a scroll; at 200 % it is 356, so it has
  to lie above to be wholly in view. Control: `test_the_target_page_is_laid_out_at_every_zoom_and_scale_as_the_click_checks_assume`
  and the premise of the scrolled case, which fails when the page is not scrolled. Rejected: keeping it at 310 and
  scrolling as far as the page allows (the offset is 0 at 100 %, and the offset is the point).
- `scrolled` of `tests/test_zoom_scrolled_integration.py` is not imported, as the brief said it would be: it scrolls to
  the element `password`, which the page must not have. `scroll_to_the_middle` repeats its method (scroll, wait until
  the position stops, then check where it stopped). Rejected: a `password` field in the page; patching `scroll_script`.
- `pytest.raises(AssertionError)` wraps `assert_landed`, a function of the counts, and not the whole attempt; the
  browser work and the premises (the zoom and the scale reached the page, the page is scrolled) run outside it. Reason:
  inside, a premise that fails or a probe that errors would make a counter-proof pass for the wrong reason.
- The observation of the click tests is made without an image (`Rig.observe`): the image is not part of the click, and
  the zoom files cover it.
- A second page, `tests/fixtures/pages/click-scrolled.html` (two buttons and a banner fixed to the view, shown by the
  address), is beyond the three buttons the brief listed. Reason: the fix touches the check that keeps a click from
  landing on what covers its target, and that check, and the horizontal offset, had to be shown to hold. Rejected:
  stopping at the three buttons and leaving the change to that check unguarded.
- `server_click` turns any exception of `Actions.click` into data for the check (the code of a `ToolError`, else the
  name of the exception), because the defect let a `CdpError` out; the mark is looked up before, outside the `try`, so a
  missing mark still fails as itself.
- The probes use the connection of `tests/fixtures/raw_cdp.py`, which the server's list does not bound. Among the methods
  they call, `DOM.querySelector` is not in `ALLOWED_METHODS`; `Runtime.evaluate` is, but with scripts of their own.
  Nothing was added to the list.

### Findings outside the click

- The observation leaves out a node that has no box of its own, with all that lies under it (`_walk` in `perception.py`,
  written so). Measured on Chromium 141: a page whose body has no height because its children are placed out of the flow
  gave `omitted_not_visible: 1` and no mark, though its buttons were on screen (the first draft of the click page did
  that, and its body now has a height of its own); and a page with a wrapper of no height holding a dialog fixed to the
  view,
  `<div id="modal-root"><div role="dialog" aria-label="Dialog" style="position:fixed;left:200px;top:200px;width:300px;height:120px"><button type="button" style="position:absolute;left:20px;top:20px">Confirm</button></div></div>`
  after a paragraph, gave `marks: 0`, and the same page with `style="height:40px"` on the wrapper gave `marks: 1`. This
  is not changed here: it is a decision of the perception, outside the click. How often real sites do it is not
  confirmed. The operator decides; the guide lists it among the known limits.
- The simulated browser of the action tests (`tests/fixtures/fake_cdp.py`, `hit`) reads the point of the node lookup as
  one of the view, which is the reading that was wrong. No existing test clicks on a scrolled simulated page, which is
  why they passed; they are unchanged. `tests/test_click_lookup_point.py` wraps the lookup instead of changing the
  fixture. A future test of a click on a scrolled simulated page in `tests/test_actions.py` has to take this into account.

### What is done, with the command that shows it, and what remains

Done (Chromium 141.0.7390.37; Python 3.12.3 on a fresh clone of the branch, with `requirements.lock`):

- A click of the server lands on its target at the four zooms and two scales, on a page that needs no scroll, one that
  needs the click to scroll, and one scrolled first, in both directions, and a covered button is refused:
  `pytest -q -m browser tests/test_click_integration.py` (264 passed).
- The page and the check have their own tests: `pytest -q tests/test_click_targets_page.py` (51 passed, no browser).
- The node lookup of a click is guarded without a browser: `pytest -q tests/test_click_lookup_point.py` (20 passed).
- `pytest -q -m "not browser"`: 1618 passed, 452 deselected in 72.08 s. `pytest -q`: 2070 passed in 271.63 s (Python 3.12.3, fresh clone at `e2e70e9`). `python -m compileall -q src`: no output.
  No method was added to `ALLOWED_METHODS`.

Remains:

- Replay on Chrome 154: `pytest -q -m browser tests/test_click_integration.py`, then `pytest -q -m browser`. Complete when
  the 452 tests of `-m browser` pass there. If the real-path tests fail on every scrolled case, the lookup reads another
  point on that version; the alternative is the lookup by an internal script (above).
- The zoom of the Ctrl + keys in a browser that is not headless, and a screen whose scale really is 1.5: the click tests
  have the same two limits as the zoom tests. Complete when the click tests are replayed after pressing the keys in a
  headed browser and on such a screen.
- A click on an element inside a frame of a scrolled page. Complete when a browser test scrolls `iframe.html` and clicks
  an element of its frame, and either lands or is refused.
- A page that scrolls itself between the read of the box and the read of the offset. Complete when a browser test makes
  the page scroll at that moment and the click is refused or lands, never lands elsewhere.
- The rule of the observation about a node with no box. Complete when the operator has decided to keep it or to change
  it, and a test holds the decision on the two pages above.

## 2026-10-04 — A click is checked again after the pointer moved, before it is pressed

Point of departure: `50b97a4`. Chromium 141.0.7390.37 (headless, as root with `--no-sandbox`, a link named `chromium`
outside the repository), Python 3.13.14 with `requirements.lock`; Chrome 154, on which the operator replays, was not
available here.

### What was measured before the change

The click checked what lies under its point once, before its first mouse event, then sent `mouseMoved`, `mousePressed`
and `mouseReleased` to that point. A new page, `tests/fixtures/pages/click-shifting.html`, moves each of the three
targets (large, small between two decoys, far) 60 CSS pixels down at the first `mousemove` of the document, once, and
shows a button of another name where the target was. On `50b97a4`, by `Actions.click`, at the eight combinations of page
zoom (100, 125, 150, 200 %) and screen scale (1, 1.5): 24 of 24 attempts returned no error and the intruder received the
click (`large received 0 clicks ... large-intruder received 1 clicks`, the same for `small` and `far`, eight times each),
the page having moved its target in every attempt (read apart, `marginTop` of the target is `60px`).

### The change and its decisions

`actions.py` only. After `mouseMoved` and before `mousePressed` the click reads the box of the target and the scroll
offset again (`_recheck_before_press`); if either differs from what the first check used, it asks
`DOM.getNodeForLocation` again at the view point it is about to press, plus the offset read again, and refuses with
`element_obscured` unless the node is the target or one of its descendants. If the box can no longer be read the click is
refused the same way. The press and the release go in a second call of `_gesture` marked `started`, so that a dialog
opened by `mousePressed` stays a notice and not a refusal, as before; a dialog opened by the movement ends the click.

- **Refusal, not a second aim.** Reason: the point the click was verified for is the one it presses; moving it to the new
  place of the target would send a click to a point the operator never saw checked, and the server has no way to say the
  page moved on purpose. After a refusal a click on a new observation lands (tested at the 24 combinations). Rejected:
  pressing at the target's new centre.
- **The second lookup is conditional on a change.** `tests/test_click_lookup_point.py` asserts that a click on a static
  page asks `DOM.getNodeForLocation` exactly once, and the set of internal scripts is fixed by `tests/test_cdp.py`; neither
  test could be edited, and no script could be added. An unconditional second lookup failed 7 of the existing tests
  (`asked == [one point]`, `(160, 115)` twice) and nothing else. So the lookup is repeated only when the box or the offset
  changed. Cost: a target covered by something that opens over it without the target or the view moving is not caught.
  Proposed alternative, for the operator to decide: make the second lookup unconditional and change that one assertion to
  read the first lookup only; it removes the residual above. Rejected: an internal script for `document.elementFromPoint`
  (it changes the set `test_cdp.py` pins, and it replaces the method the click names).
- The two extra readings (`DOM.getContentQuads`, `Page.getLayoutMetrics`) are the same methods the click already calls.
  No method was added to `ALLOWED_METHODS`, no error code, no result form changed; the gate, the confirmation, the download
  check and the journal of `_gesture` are untouched.

### What was measured after

- `pytest -q -m browser tests/test_click_shifting_integration.py`: 80 passed (24 land-or-refuse; refusal, nothing clicked,
  at the eight combinations; 24 second tries after a refusal; 24 counter-proofs). All 24 attempts are refused, none lands.
- The counter-proof neutralises `_recheck_before_press` and runs the same attempts: at the 24 combinations the click
  returns no error, lands on the intruder, and the check raises `AssertionError`.
- `pytest -q tests/test_click_moving_page.py`: 6 passed, no browser: a simulated page that shifts its target or scrolls at the
  first `mouseMoved` gets a refusal and no `mousePressed`; a server without the check fails the same test; a static page is
  pressed and looked up once; an element with no box after the movement is refused.
- `pytest -q tests/test_click_shifting_page.py`: 30 passed, no browser: the page contract (13 broken variants refused) and
  the judgement of a click (11 wrong outcomes refused, 4 right ones accepted).
- `pytest -q -m "not browser"`: 1654 passed, 532 deselected in 83.65 s. `pytest -q -m browser`: 532 passed in 264.20 s.
  `pytest -q`: 2186 passed in 346.46 s. `python -m compileall -q src`: no output.

### A page that moves without stopping, measured, not a test

`click-targets.html` plus the script `setInterval` every 4 ms, `scrollBy(0, 4 * direction)`, the direction reversed at both
ends (1000 CSS pixels a second); six attempts per combination and button, 144, by `Actions.click`, a fresh tab each. A
result is "landed" (no error, one click on the target, nothing else), "refused" (`element_obscured`, nothing clicked) or
"no error, nothing landed on the target".

| | landed | refused | no error, click elsewhere or lost | landed on another button |
|---|---|---|---|---|
| `50b97a4` | 64 | 0 | 80 | 0 |
| after | 55 | 82 | 7 | 0 |

By button, after: large 13 landed, 31 refused, 4 lost; small 0, 47, 1; far 42, 4, 2. The 7 that remain are clicks the page
moved in the instant between the second reading and the press; the "elsewhere" in every case was no button. This is
the window that is left, and its order of magnitude on this machine.

### Latency

Median of 20 clicks on `click-targets.html` at zoom 100 % and scale 1, by `Actions.click`, the pacer on a fake clock so
that its delay is not counted: 318.41 ms on `50b97a4`, 318.42 ms after (min 315.74 / 315.67, max 330.53 / 331.25). The
figure is almost entirely the 0.3 s the call waits for a load a click may start (`settle_start_s`); the two extra readings
are not measurable against it. No surcharge above 100 ms.

### Not changed, and why

`perception.py` and the visibility rule are untouched. The test double `fake_cdp.py` is untouched; `test_click_moving_page.py`
makes its page move by wrapping the mouse handler. The probes of the integration tests read through
`tests/fixtures/raw_cdp.py` (`DOM.querySelector` is not in the list).

### What remains

- Replay on Chrome 154: `pytest -q -m browser tests/test_click_shifting_integration.py`, then `pytest -q -m browser`.
  Complete when the 532 pass there.
- The zoom of the Ctrl + keys in a headed browser, and a screen whose scale really is 1.5: they need a person and a screen.
- The unconditional second lookup (above). Complete when the operator has decided whether to loosen the one assertion of
  `test_click_lookup_point.py` that counts lookups, and a test holds a target covered without moving.
- The window between the second reading and the press. Complete when the operator accepts the measured 7 of 144, or asks
  for a different gesture (a single dispatch of the three events is not in the protocol the list allows).

## 2026-10-04 — The second lookup before the press is made every time

Point of departure: `fc32b3e`. Chrome 154.0.8037.97, Python 3.12, `.venv` of the repository.

### What was replayed first

`pytest -q -m "not browser"`: 1653 passed, 1 skipped, 532 deselected. `pytest -q -m browser`: 532 passed in 232.79 s.
The diff of `50b97a4..fc32b3e` touches `tests/` by additions only (5 files, 498 insertions, no deletion).

### The change and its decision

The operator decided to make the second lookup systematic. `_recheck_before_press` no longer compares the box and the
offset with the first reading: after `mouseMoved` it reads the box (an element with no box is refused), reads the offset,
and asks `DOM.getNodeForLocation` at the point of the pointer, refusing with `element_obscured` unless the node is the
target or one of its descendants. Reason: a menu that opens over the target on hover leaves its box and the offset of the
view as they were, so the conditional check of the previous entry let that click through. Cost: one lookup more per click, a
method and a script that the click already uses; no method added to `ALLOWED_METHODS`, no internal script added, so
`tests/test_cdp.py` is unchanged (the previous entry expected it to be touched; it is not). Rejected: an internal script
for `document.elementFromPoint` (changes the set that `test_cdp.py` pins); keeping the conditional check and accepting the gap.

The contract the tests held was "a click asks the lookup once". It is replaced, not loosened: a click asks it twice, both
times at the middle of the box in the document (`test_click_lookup_point.py`, 7 tests, the offset-defect counter-proofs
unchanged and still failing where they must). `test_click_moving_page.py` counts two lookups on a page that does not move.

### What was measured after

- `tests/test_click_moving_page.py`, no browser: a target covered at the first movement without moving is refused and
  nothing is pressed; a server that asks again only when the box or the offset changed (the previous design, rebuilt as a
  test double) fails that test and still refuses the two pages that move.
- `tests/test_click_covering_integration.py`, Chrome 154, new page `tests/fixtures/pages/click-covering.html`: the click is
  refused as covered and neither button receives anything; with the check neutralised, or with the conditional check, the
  cover receives the click and the target none: 3 passed.
- `pytest -q`: 2192 passed, 1 skipped in 309.26 s. `python -m compileall -q src`: no output.
- The page that scrolls without stopping (1000 CSS pixels a second, 144 clicks at the eight combinations, six per
  combination and button, a fresh tab each): 90 landed, 48 refused, 6 returned no error with the click landing nowhere, none on
  another button. The conditional check measured 55, 82 and 7 on Chromium 141 on another machine; the unconditional lookup
  does not widen the window in a measurable way (6 of 144). The script of this measure is not kept in the repository.

### What remains

- The window between the last lookup and the press: 6 of 144 here. Complete when the operator accepts it or asks for a
  different gesture (a single dispatch of the three events is not in the protocol the list allows).
- The zoom of the Ctrl + keys in a headed browser, and a screen whose scale really is 1.5: they need a person and a screen.

## 2026-10-04 — The window between the last lookup and the press is accepted

Decision (the operator delegated it): accepted. Reason: measured 6 of 144 clicks lost with no error on a page that
scrolls 1000 CSS pixels a second, none on another button, and the protocol the allow-list permits has no single dispatch of
the three mouse events. A lost click is a click that did nothing; the harm to avoid is a click on the wrong element, and
none was seen. Check that it still holds: replay the measure of the previous entry; reopen if a click ever lands on another
element, or if one dispatch of the three events becomes allowed.

## 2026-10-15 — A protocol error reading the box of the click target is a refused click

Done:

- `Actions._centre` turns a `CdpError` of `DOM.getContentQuads` into `element_obscured`, in one place;
  `_recheck_before_press` no longer converts it. Before, the read made before the pointer moved let the
  error out as `internal_error`; only the read after the movement was converted.
- A result `internal_error` logs the type name and, for a `CdpError`, its code
  (`tool click failed with CdpError (code -32000)`); never its text or its stack.
- No automatic retry of the click: a second click can duplicate an action.

Proof:

- `tests/test_output.py::test_a_protocol_error_that_escapes_is_logged_by_type_and_code_and_never_by_text`
  failed before (the line had no `-32000`), passes now.
- `tests/test_click_protocol_error.py`: a double whose `DOM.getContentQuads` raises at the first call
  failed before (`CdpError: -32000` left `click`), passes now: `element_obscured`, no `mousePressed`.
- `tests/test_click_footer_integration.py`, Chrome 155.0.8059.79, a footer link under the view, twenty
  clicks each in a new tab: 20 landed, 0 `internal_error`, before and after. The defect of one click in
  eleven (REX-4) was not reproduced; the conversion rests on the reading of the code and on the double.

## The gate's vocabulary: four labels added

`Finaliser l'achat` and `Valider mon panier` arm the payment category; `Reset your password` and
`Regenerate API key` arm the change of a secret. They were the four known misses of the starting
vocabulary.

- The apostrophe, straight or typographic, is not a letter or a digit: `normalize` turns it into a
  space, so both read `finaliser l achat` and match the same phrase.
- Proof: the four rows of `LABEL_TABLE` (and the typographic apostrophe variant) failed before
  (`5 failed, 129 passed`), pass now; four neighbouring labels that must stay open
  (`Finaliser l'inscription`, `Valider mon compte`, `Reset your search`, `Regenerate API docs`) were
  not armed before and are not now. The measure on one hundred common buttons is unchanged: 14 armed,
  2 false positives, no miss.
- `pytest -q -m "not browser"`: 1666 passed, 1 skipped, 536 deselected.

## Browser suite replayed on Chrome 155 and Chromium 155

`pytest -q -m browser` (536 tests), then the four click, scale and zoom files on their own, each
with one browser forced through the `PATH` (a launcher named `google-chrome` placed first; the
tests pick the first of `google-chrome`, `google-chrome-stable`, `chromium`, `chromium-browser`,
`brave-browser` found, `tests/fixtures/browser_launcher.py`; no code changed). The smoke test
printed the browser attached each time.

| Browser | `-m browser` | click (264) | scale (21) | zoom (43) | click shifting (80) |
|---|---|---|---|---|---|
| Google Chrome 155.0.8059.79 | 536 passed, 0 failed, 0 skipped, 223 s | 264 passed | 21 passed | 43 passed | 80 passed |
| Chromium 155.0.8059.39 (Debian 13) | 536 passed, 0 failed, 0 skipped, 229 s | 264 passed | 21 passed | 43 passed | 80 passed |

- Versions differ from those the plan expected (Chrome 155.0.8059.39, Chromium 154.0.8037.92):
  `google-chrome --version` reads 155.0.8059.79 and `chromium --version` reads 155.0.8059.39. No
  Chromium 154 is on the machine (Playwright's copies are 136 and 151; Brave 155.1.97.56; Opera
  137). Chromium 154 is therefore not covered by this run; the specification asks for 154 or later.
- No test failed, so no cause (target changed, test wrong, code regressed) is to be separated.

## Filtered observation: `region` and `contains`

`observe` takes two optional parameters, `region` (one landmark: banner, navigation, main,
contentinfo, complementary, form, search, dialog) and `contains` (a text). The filter is
`observation_filter.py`; `perception.build` applies it to the walk of the page before the caps of 150
marks and 400 tree lines, and reads the tree lines after the sensitive fields were withheld, so a text
that is only the value of a password field returns nothing.

- Proof: `tests/test_perception_filter.py` (18 tests, `TypeError` before the code, 18 passed after);
  with the filter reading raw values, before the withholding, the two password tests fail
  (`2 failed, 1 passed`), which is the counter-proof the test carries.
- Without a parameter the output is unchanged (`test_without_a_parameter_the_output_is_the_one_of_before`,
  and `check_observe` of `tests/test_tools_results.py`, which pins the counter keys); the list of tools
  stays at fourteen (`test_the_fourteen_tools_and_nothing_else`).
- The model's guide says where `tab_id` and `snapshot_id` live (`tests/test_guide.py`); the manual
  does in section 7 (`grep -c "tab_id" docs/OPERATOR_GUIDE.md` reads 2).
- `pytest -q -m "not browser"`: 1687 passed, 1 skipped, 538 deselected. The browser tests of the
  perception (`tests/test_perception_integration.py`, `tests/test_ranking_integration.py`): 31 passed.

## Subdomain wildcard in the allowed origins

`allowed_origins` and `confirm_each_change` accept `https://*.example.test`: a type of its own,
`OriginPattern` (`origin.py`), distinct from `Origin`, read by `origin_allowed`. The profile refuses
`*`, `https://*`, `https://*.test`, `https://a.*.test` and `*.example.test` (`profile_invalid`,
`bad_origin`); `local_model_origins` and the credential files keep exact origins
(`credentials.py` is unchanged and still refuses a wildcard with `credential_invalid`).

- Proof: the tests were written first and failed at import (`OriginPattern` and `parse_origin_pattern`
  absent from `origin.py`); after the code, the 44 tests selected by `-k "wildcard or subdomain"`
  pass (`tests/test_origin.py`, `tests/test_operator_profile.py`, `tests/test_credentials.py`,
  `tests/test_server.py`, `tests/test_actions.py`).
- Counter-proof: with `credentials.py` made to parse and compare with the wildcard type, 3 tests fail
  (`test_a_credential_file_bound_to_a_wildcard_is_refused`,
  `test_a_wildcard_next_to_an_exact_origin_refuses_the_whole_file` and the `bad_origin` row of
  `test_schema_violations_are_refused`); the file was restored.
- `status` gives the entries as written; an origin covered by a wildcard of `confirm_each_change`
  asks for a confirmation (`tests/test_actions.py`), and no credential reaches a subdomain.
- `pytest -q -m "not browser"`: 1741 passed, 1 skipped, 543 deselected. Browser tests of the wait and
  of the perception (`test_wait_state_integration.py`, `test_perception_integration.py`): 26 passed.

## Import of a whole directory of credential files

`credential_import --source-dir <absolute path>` converts each `*.json` of a directory of the
encrypted volume, one after the other in alphabetical order, through the same six steps
(`_import_file`, shared with `--source`/`--name`). Its options exclude `--source`, `--name` and
`--origin` (`invalid_arguments`). The target name is the base name without extension, checked by
`credentials.valid_name` (`name_invalid` for that file). One line of JSON per file on the standard
output: the line of a single file, or `{"file": ..., "error": ...}`; the exit code is 1 when one file
at least is refused. A sub-directory is ignored; a link is listed and refused (`source_invalid`).
`Volume.list_directory_at` (`mount.py`) lists under the same path rules as `read_file_at`
(`_contained_real`, extracted from it).

- Proof: the 12 new tests of `tests/test_credential_import.py` were written first and failed
  (`error: invalid_arguments`, the option did not exist); after the code, `tests/test_credential_import.py`
  reads 108 passed. The case of the control: three files, one in mode 644 and one with neither user name
  nor password, give one written file, two refusals, three lines and exit code 1.
- Counter-proof: with the output function replaced by one that does not redact
  (`test_directory_printing_check_catches_an_output_that_does_not_go_through_the_redaction`), a file
  named after a value prints it and the test shows it.
- Invariant of `tests/test_invariants.py`: the option set of the command is now four (`--source-dir`).
- `pytest -q -m "not browser"`: 1757 passed, 1 skipped, 543 deselected.

## The summary of a `<details>` gets a mark

`MARKABLE_ROLES` (`perception.py`) gains `DisclosureTriangle`, the role Chrome gives to `<summary>`.
Before it, a `<details>` was a control that the model saw in the tree and could not name with a mark.

- Measured on Google Chrome 155.0.8059.79, local page `tests/fixtures/pages/details.html`
  (`<details><summary>Plus</summary><p>Texte</p></details>`), `Accessibility.getFullAXTree`: the node of
  the summary has the role `DisclosureTriangle`, the name `Plus`, and the properties `focusable: true`,
  `expanded: false`. The paragraph is not in the tree while the element is closed.
- Proof: the two tests of `tests/test_summary_integration.py` were written first and failed without
  the role (`assert 0 == 1` on the elements named `Plus`, then `no mark named 'Plus'`; `marks: 0`). With
  it: one element `DisclosureTriangle "Plus"`, `expanded` absent from its `state`; after a click on its
  mark, `expanded` is in its `state` and the paragraph is in the tree.
- Other tests: none pins a count that the role changes (no test page held a `<details>`). `pytest -q -m
  "not browser"`: 1757 passed, 1 skipped, 545 deselected; `pytest -q` complete on Chrome 155.0.8059.79:
  2302 passed, 1 skipped.

## A change of the origin lists leaves a trace

The profile is read again on every call, so a client with a shell could add an origin to
`allowed_origins` and nothing recorded it. `profile_watch.py` now compares the three origin lists
(`allowed_origins`, `confirm_each_change`, `local_model_origins`) once per call, in `compare`, and
nowhere else.

- When a list differs from what the previous call saw, or, at the first call, from the fingerprint of
  the last run, the journal gets one line `{"event": "profile_changed", "changes": {...}}` that names
  the origins added and removed, and `status` carries the same text in `server.notices`. No other
  field of the profile is read or written.
- The fingerprint is `journal/profile-origins.json` in the encrypted directory (mode 600, directory
  700), replaced whole by `Volume.replace_file`. With the volume closed nothing is read or written,
  the reference does not move, and the change is written when the volume opens.
- Proof: `tests/test_profile_trace.py` was written first; before the wiring 11 of its 17 tests
  failed (`ValueError: not enough values to unpack (expected 1, got 0)` on the line that was not
  written, `FileNotFoundError` on the fingerprint); with it, 17 passed.
- `pytest -q -m "not browser"`: 1774 passed, 1 skipped, 545 deselected.

## The tabs a stopped process left open can be closed

A server process that stops leaves its tabs open, and the next one knew none of them: twenty tabs
stayed in one session and no `close_tab` could reach them. `tab_state.py` keeps in the encrypted
directory the browser's identifiers of the tabs a process holds (`run/tabs.json`, mode 600, directory
700, with the process that holds each one), and `TabRegistry` uses it.

- At the first `list_tabs` with the volume open, the identifiers of processes that are gone, and that
  still exist in the browser, come back as `previous_session` tabs: a new `tab_id`, the origin read
  at each listing, no `adopted`. They are kept in `TabRegistry._previous`, apart from the owned tabs
  that every other tool resolves, so those tools answer `tab_not_owned` by construction; `close_tab`
  closes them. Closing is not driving.
- Only an identifier that the server wrote itself is approached (`Target.attachToTarget`, then
  `Page.getFrameTree`); `Target.getTargets` is not in the method list, so the title and the address
  of the operator's tabs never enter the server.
- A process that is still running keeps its tabs: each entry names the process (number, start time
  from `/proc/<pid>/stat`, instance), and the entries of a process that is gone are the ones offered.
- Volume closed: the file is neither read nor written and nothing is `previous_session`; the tabs come
  back at the next `list_tabs` with the volume open. A missing, damaged or oversized (64 KiB) file
  reads as empty.
- Proof: `tests/test_previous_tabs.py` was written first. The collection failed (`ModuleNotFoundError:
  No module named 'mcp_server_diwall_browser.tab_state'`); with only the start-time helper in place,
  30 of its 33 tests failed (`assert 0 == 3` on the tabs listed, `FileNotFoundError` on
  `run/tabs.json`); with the code, 33 passed. The search for every target identifier in the results of
  both processes and in the journal is empty.
- Real browser: `tests/test_previous_tabs_integration.py` (2 tests, Google Chrome 155.0.8059.79): a
  first process opens three tabs and stops; a second lists three `previous_session` tabs of one origin
  and closes one; a third lists two and closes them; the browser holds the tabs it had before.
- An existing test pins the fields of `TabInfo`, so the new tabs have their own `PreviousTabInfo`
  and `list_previous_tabs`; `list_tabs` the tool gives both.

## The complete suite on Chrome 155

`pytest -q` with the browser tests, Google Chrome 155.0.8059.79 on the `PATH`, Python 3.12.11,
revision of the tabs of a stopped process:

```
2355 passed, 1 skipped, 1 warning in 320.37s (0:05:20)
```

The skipped test changes the owner of a file and needs root (`tests/test_credentials.py:161`). Without
the browser tests: `1808 passed, 1 skipped, 547 deselected` (1774 before the session, 34 more: 33 of
`tests/test_previous_tabs.py` and 1 of `tests/test_guide.py`; the 2 browser tests of
`tests/test_previous_tabs_integration.py` bring the browser tests to 547).

## Editable zones: `fill` writes in them, long values are read in full

`fill` refused every element but `input` and `textarea`, and `observe` cut a value to 120 characters,
so the editors of social sites (a textbox with `contenteditable`) could neither be written nor read.
`ElementRef` has a field `editable` (default false): true for an element of role `textbox` whose
`contenteditable` is empty, `true` or `plaintext-only`. `fill` accepts a text on it, refuses
`credential_ref` on it (`unsupported_element`, before any resolution) and still refuses a `div` of role
`textbox` that is not editable. The scripts of `cdp.py` keep their list: `select_text` takes a second
branch (a selection range over the content of an editable zone). The value of a `textarea` or of an
editable zone goes up to `LONG_VALUE_LIMIT` (4000), the other fields keep 120, the tree lines keep 200.

- Lines: the text goes whole to `Input.insertText`, with its line breaks. Measured first, on
  `tests/fixtures/pages/editable.html` (Chrome 155.0.8059.84): three lines in an editor that counts a send on
  Enter alone give three lines and a count of 0; the Enter key of `press_key` on the same editor gives 1.
  `plaintext-only` keeps three lines too. Shift+Enter was not needed, so no key with a modifier was added.
- Proof: `tests/test_editable_integration.py` (11 tests) was written first; all 11 failed (`ElementRef` had no
  `editable`, `unsupported_element` on every fill, 120 instead of 800); three of them (the Enter control, the
  non-editable `div`, the secret) failed only on the missing attribute, their refusal or count being the same
  before. Then 11 passed. A first draft of the detection took an absent attribute for an empty one and made every
  `input` editable: the test of the 120-character field caught it.
- Complete suite, Google Chrome 155.0.8059.84: `2366 passed, 1 skipped, 1 warning in 326.90s (0:05:26)`, against
  2355 passed and 1 skipped before: the 11 new tests, no new failure. Without the browser tests:
  `1808 passed, 1 skipped, 558 deselected`.
- Real professional social network (dedicated Opera, session open, nothing saved or sent, every tab closed): not completed. The form
  `/in/<profile>/edit/forms/summary/new/` read as a tree of one line (`RootWebArea`), `frames_masked: 1`,
  `omitted_not_visible: 47`, with or without `?profileFormEntryPoint=PROFILE_SECTION`, after waits of 30 and 25 s;
  the profile page rendered only its top (no About section, no experience section, 97 lines); `scroll` (wheel, `dy` or `to`)
  answered `browser_unreachable` on every tab while `press_key` Enter answered `ok`; on a content search result,
  `press_key` Enter on the Comment button gave `ok` and no comment editor appeared in the tree after 4 s. The only
  textbox filled on the real site was the search field (`input`, value 64 characters read back, nothing
  submitted). Not measured: why (the wrapper-without-height rule of PER-12 is one candidate, an unpainted tab or
  a change on the site are others).

## A click on a target covered by its own pseudo-element is no longer refused

`Actions._require_target_at` accepted the node found at the click point only if it was the target or a
descendant (`contains`). A `::before` or `::after` of the target or of a descendant is not a descendant
for `contains`, though the browser sends the click to its element: 4 of the 4 local pages with such a
pseudo-element were refused (`element_obscured`, nothing clicked) while a raw click reached the button.

- The node met is described (`DOM.describeNode`), and the target is described with `depth: -1`; the node is
  accepted when it is a pseudo-element listed under the target or one of its descendants. No script of the
  page runs. The pseudo-element of an ancestor, a sibling `div`, a full-view `div` and a full-view frame
  that takes the pointer are still refused with no click received.
- A refusal carries `server.origin` (it was `null` on every refusal that went through the gate) and
  `server.touched` (`tag` or `pseudo`, matched against `[a-z][a-z0-9-]{0,31}`, else `other`); the journal
  line adds `touched` only when the refusal has one.
- Proof: `tests/test_click_pseudo_integration.py` (13 tests, written first: 7 failed on the old code, the 3
  false refusals among them), `tests/test_journal.py` (1 test added). The three click files of the
  operator's guide: 347 passed.

## Example paths name no user

The README, its three translations, the operator guide and nine test files wrote paths under the home
directory of an example user, `alice`. That user does not exist and has no place in what is published.
The 104 lines of the tree, by kind: 68 documentation examples (README 5, each translation 5, the guide
48), 33 test values (`tests/test_operator_profile.py` 20, `tests/test_mount.py` 7, `tests/conftest.py` 3,
`tests/fixtures/action_support.py` 2, `tests/test_credential_import.py` 1), 3 lines of the definition of
the real-data check (`tests/test_layout.py`). None of the 104 is a reference to a private document.

- What is written now. A command of the documentation writes `~/...`, or `"$HOME/..."` where the
  shell does not expand `~` (a path glued to `--user-data-dir=`, a path in quotes). The two files that
  need an absolute path, the operator profile and the block of an MCP client, are written by a command
  whose here-document is not quoted: the shell puts the reader's home directory in the file. A test
  value is a made-up absolute path outside `/home` (`/srv/vaults/Main`, `/srv/p`), or `tmp_path` when
  the test reads the environment or touches a file. The clone address of the guide is the one of the
  project.
- Why. The server takes an absolute path and expands neither `~` nor `$HOME` (`_absolute_path` raises
  `path_not_absolute`), so a literal `~` in the profile is refused and a client does not expand it
  either. The here-document gives the reader's real path, names nobody, and the example runs as
  written, as the documentation rules ask.
- Control. `scripts/rejouer-exemples-guide.py` of the project's workspace plays each block taken from
  the guide, the four READMEs, the four site pages of connection and `static/instructions.md` on a
  throwaway home: the profile it writes is loaded by `load_profile` with the paths of that home, each
  client block is valid JSON whose command is an executable file, `claude mcp add` keeps the absolute
  paths in the configuration of that home, and `claude mcp list` starts the server and says
  `Connected`; 0 failures. `tests/test_layout.py`: the home-path pattern refuses `/home` followed by
  anything, `alice` included, and two planted lines (a path of the example user, and the bare prefix)
  are caught; the old pattern caught neither.
- Set aside. A placeholder name after `/home` (still a home path, and forbidden by the
  documentation rules). Literal absolute paths outside `/home` in the documentation (`/srv/...`): every
  reader would first create directories owned by another account for the sake of the example, and the
  layout would no longer be theirs. An expansion of `~` and `$HOME` by the server: it changes the
  loader of a security profile, outside this change. `alice` kept as an exception of the check: the
  check would let the one name through that must go. A temporary directory for constants of a test
  module: there is none at import time, hence the fixed `/srv/...` values.
- Found while replaying. `mkdir -m 700 ~/.config/mcp-server-diwall-browser` failed on a home without
  `~/.config`; the command is now `mkdir -p -m 700`.
- `alice` stays where it is the value typed into a form of the demonstration page or a login in a
  credential example: it is data of the page, not the account of a machine.
- Tests, `pytest -q` on the tree of this change, Python 3.12.11, Google Chrome 155.0.8059.84:
  2383 passed, 1 skipped, 1 warning in 343.88s (0:05:43), against 2381 before; without the browser tests, 1812
  passed, 1 skipped, 571 deselected in 95.19s, against 1810: the two planted lines of the real-data check.
  The numbers of the four READMEs, of the guide and of the installation page of the site (four languages)
  follow. Nothing of the server changed.

## Operator guide and architecture in French

`docs/fr-FR/OPERATOR_GUIDE.md` and `docs/fr-FR/ARCHITECTURE.md` translate the two English sources. The
packages ship them under `usr/share/doc/mcp-server-diwall-browser/fr/` (one list of delivered files,
shared by the four families), and the French README and manual page point to them.

- How. The code blocks of the source are masked, the text around them is translated, and the blocks are put
  back from the source: a command is never retyped. The one diagram that is a layout, not a command, keeps
  its lines, its strokes and its paths, and its labels are translated. The typography is the French one
  (non-breaking space before `:`, `;`, `?`, `!` and `%`, guillemets, thin space between thousands, sentence
  case in titles), and the text reports what was measured, it claims nothing else.
- Control. A comparison of each translation with its source reads: the sequence of titles, paragraphs,
  bullets, table rows and blocks; the blocks, character for character; the code spans, the link targets, the
  numbers (written as in French, read back as in English); no home path, no word of the private notes. 0
  differences for both guides. Each defect planted in a copy of the source (a title removed, a character
  changed in a block, a number, a span, a link, a table row, a layout line) is caught. The commands were
  replayed on a throwaway home: the clone from the local repository, the virtual environment and
  `pip install -e ".[dev]"`, then the suite without a browser, which gives `1812 passed, 1 skipped, 571
  deselected, 1 warning`, the numbers the guide announces. The blocks that were not replayed (system
  packages, mounting and unmounting a FUSE volume, an editor, a browser) are named with their reason.
- Found while translating. The table of modules of `docs/ARCHITECTURE.md` named 19 of the 22 modules
  (`observation_filter`, `profile_watch` and `tab_state` were missing), and its list of decisions set aside
  still held the search by text in `observe` that `region` and `contains` have since replaced: both are
  rewritten, and the comparison now reads the table against the package. The default port is written as a
  code span (`9222`), so that no thousands separator can be read into it. The example journal line names
  `workstation` and `operator`, no longer an account of a machine.
- Set aside. A test of the module table in the suite: it adds tests, and the numbers of four READMEs, two
  guides and four pages of the site follow every test added (the check stays in the workspace, run with
  the comparison of the guides). A translation made by another model: the code would still be retyped, and
  the wording of a public text is the author's.

## Operator guide and architecture in German

`docs/de-DE/OPERATOR_GUIDE.md` and `docs/de-DE/ARCHITECTURE.md` translate the two English sources, as the
French ones do. The packages ship them under `usr/share/doc/mcp-server-diwall-browser/de/` (the same list of
delivered files for the four families), and the German README and manual page point to them.

- How. The same method as the French guides: the code blocks of the source are masked, the text around
  them is translated from the English source (never from the French), and the blocks are put back from the
  source. The messages of the server stay in French, as the server writes them. The typography is the German
  one: „…“ for quotation marks, the half-em dash with spaces, a non-breaking space in `z. B.` and before an
  abbreviated unit, the decimal comma, and a non-breaking space between thousands from five digits on.
- Control. The comparison of each translation with its source, the same as for French, gives 0 differences
  for both guides; it also reads the German typography and refuses `beweisen`, `Beweis` and `KI`. Each defect
  planted in a copy of the source is caught, and so is each defect planted in a German text (straight
  quotation mark, long dash, decimal point, abbreviation or unit without a non-breaking space, English word).
- Found while translating. The German README and manual page said *Marke* in some places and
  *Markierung* in others; the README now says *Markierung*, as the manual page and the site do.

## Operator guide and architecture in Spanish

`docs/es-ES/OPERATOR_GUIDE.md` and `docs/es-ES/ARCHITECTURE.md` translate the two English sources, as the
French and German ones do. The packages ship them under `usr/share/doc/mcp-server-diwall-browser/es/` (the same
list of delivered files for the four families), and the Spanish README and manual page point to them.

- How. The same method as the French and German guides: the code blocks of the source are masked, the text
  around them is translated from the English source (never from the French or the German), and the blocks are
  put back from the source. The messages of the server stay in French, as the server writes them. The
  typography is the Spanish one: `«…»` for quotation marks, `¿…?` and `¡…!` opened and closed, a non-breaking
  space before an abbreviated unit and before `%`, the decimal comma, and a non-breaking space between
  thousands from five digits on (none for four).
- Control. The comparison of each translation with its source, the same as for French and German, gives 0
  differences for both guides; it also reads the Spanish typography and refuses the verbs *demostrar* and
  *demuestra*, *evidencia*, *prueba de que* and *probar que* (*prueba* also means a test, which the guides use
  everywhere, so only its sense of proof is refused), and `IA`. Each defect planted in a copy of the source is
  caught, and so is each defect planted in a Spanish text (straight or English quotation marks, a space inside
  the guillemets, a full stop before the closing guillemet, a question or exclamation mark without its opening
  sign, a unit or `%` without a non-breaking space, a decimal point, a point between thousands, an English or
  French word, a capital letter inside a title).

## Cold installation of the guide

- What. The installation commands of the operator guide were played from a fresh clone, as an ordinary user
  with `sudo`, in a clean Debian 13 container and a clean Ubuntu 24.04 container. The guide's `apt` command
  installed no browser, so the smoke test stopped with "no Chromium-family browser found" (code 3) on both.
  The four guides now give the browser: `sudo apt install chromium` on Debian 13, and the `.deb` file of Google
  Chrome on Ubuntu 24.04, where the `chromium` package does not exist (`chromium-browser` only installs a Snap
  launcher).
- Control. After the change, the commands copied from the guide give, on both systems, 1812 tests passed
  without a browser and a smoke test whose result is conforming (Chromium 155.0.8059.79 on Debian 13, Google
  Chrome 155.0.8059.84 on Ubuntu 24.04).

## First launch with the setup assistant

- What. A first user had no volume and no profile, and the server's refusals named no next step (a model told the
  operator it could not work without an encrypted directory, without looking at the machine). `mcp-server-diwall-browser-setup`
  (`src/mcp_server_diwall_browser/setup.py`) is a program the human runs in a terminal: `check` reads the machine and ends
  on the next command, `create` (durable, or `--temporary` in memory under `XDG_RUNTIME_DIR`) makes or adopts a gocryptfs
  volume and writes the profile only after it has seen the volume mounted, `open`, `browser` and `close` do the rest;
  `close` stops the browser before it unmounts, never lazily. The terminal goes to gocryptfs: the assistant never reads the
  password. `status` gives `next_command` by state, the refusals of the mount name the sub-command that lifts them (and no
  key or file name), and the rule of the model's guide sends a model with a shell to `check`. The guide opens on a "First
  launch" section; the README, the manual page, the site and the installation notice of the four package families say the
  server does not work without an encrypted directory, what the trial costs and that the client is restarted.
- Control. The tests of the assistant (`tests/test_setup.py`, 50), the new status tests and the guide's rule were seen to
  fail before the code (the module did not import; 11 tests failed). Then 1877 passed, 1 skipped, 571 deselected without a
  browser, and 2448 passed, 1 skipped with Google Chrome 155.0.8059.84. With the real gocryptfs 2.5.1 in a pseudo-terminal
  on throw-away volumes (`scripts/rejouer-premier-lancement.py`): `create --temporary`, `status` read `mounted`, `browser`
  attached Chrome (`profile_encrypted: true`), `close` left no volume in memory and no browser profile file on the disk,
  then a durable `create`, `close` and `open`. In a clean Debian 13 container, `check` gave `sudo apt install gocryptfs fuse3`,
  the command succeeded and `check` no longer gave it.
- What the tests of the package taught. The invariants of the package named no program that creates a volume, starts a
  process or reads the environment: `setup.py` is now their one named exception, with a new test that no module of the server
  imports it. A tracked file may not hold an address other than the project's, so the code names no external address.
- Not measured. The report of a swap area on a machine that has one; `browser` with Brave, Chromium or Opera; the messages
  are in French only.

## Origin policy: strict, discovery, open

- What. The list of sites bounded what the model reads and acts on, and nothing let the operator open it a little: a model that
  reasoned well on a professional social network and on a job site was stopped only by the list. The key `origin_policy` of the profile now chooses
  between `strict` (the list alone, the default and what a profile without the key does), `discovery` (a window of the server asks
  the operator, once per origin: `Refuser`, `Cette séance`, `Ajouter à la liste`) and `open` (every public origin; `localhost`, the
  `.local` and `.localhost` names and the addresses that are not routable on the Internet stay on the list). One module,
  `origin_policy.py`, decides; `perception.py` and `actions.py` ask it and no longer compare an origin with the list. A wrong
  value is `profile_invalid`. The refusal `origin_not_allowed` names the origin and says what the operator can do, for a reading and
  for an action alike. The journal carries the policy on every line and each answer of the window is a line `origin_decision`;
  `status` gives `origin_policy`, `session_origins` and, under `open`, a note that every page goes to the provider. A change of the
  policy in the profile leaves `profile_changed` like a change of a list.
- The windows, measured with the real programs in a virtual X screen answered by keystrokes. `zenity` places the default on the
  cancel button (`--default-cancel`) and prints the label of an extra button, so three named answers fit. `kdialog` has no
  `--defaultno` (it answers with an unknown-option error), its `--yesno` puts the focus on the first button, and its `--yesnocancel` makes
  Escape the third answer: a list with one entry checked (`--radiolist`) is the only form where Enter and Escape both give the
  refusal. Its text is rich text, where a line break is a space: the lines are joined by `<br>` after the text is escaped. The
  confirmation window of a locked action took the same form: before, `kdialog` gave the focus to `Autoriser`. A `zenity` that cannot
  place the default on the refusal shows no window.
- The write. `Ajouter à la liste` is the one write of the profile by the server (`operator_profile.add_allowed_origin`): the file
  is read again with the checks of `load_profile`, the result is validated, written in mode 600 next to the profile and put in place
  with `os.replace`. The invariants of the package name that module and those two functions as the only writers outside the volume.
- Control. The tests were seen to fail before the code (the modules did not import, the profile and guide tests failed). After:
  2019 passed, 1 skipped, 583 deselected without a browser; 2602 passed, 1 skipped with Google Chrome 155.0.8059.84, among them the
  12 tests of `tests/test_origin_policy_integration.py` (the server started by its entry point, a real browser, fake window programs).
  The real-data check of the repository refused the private addresses and `.local` names of the tests until they were written from parts.
- Not measured. A person answering the new form of the windows on a real screen; `kdialog` under Wayland with the Plasma theme.

## Independent audit of the first published version: eight corrections

- What. An audit of the tag by two models of other families gave six confirmed findings; the search for the sisters of each
  gave two more. All eight are corrected, each by a test seen to fail first.
  - A password reference (`credential_ref` with `password`) is refused in a field the server does not deem sensitive
    (`sensitive_value_refused`): a text field named "access code" took the password, and the published image showed it.
  - A click is checked after the press. Between the last lookup and the press a page keeps running, and a script that swaps the
    button under the pointer sent the press elsewhere. After `mousePressed` the server asks the browser which element the press
    reached (the script `is_pressed`, `:active`); if it is not the target or one of its descendants, `mouseReleased` goes to a
    point outside the view and the click is refused with `element_obscured`.
  - Enter of `press_key` and the text of `fill` are guarded: sisters of the click, found by the search the closing protocol asks
    for. The browser keeps nothing that names the target of a key or of a text, so a listener of the window, the first of the
    capture phase, is put in the page for the time of the input (`guard_input`, lifted by `release_input_guard`) and cancels any
    key or `beforeinput` whose path does not go through the checked element.
  - A letter of another alphabet that looks like a Latin one (Cyrillic, Greek) is read as that letter before a text of the page
    is compared with a word: one module, `confusables.py`, called by the gate, by the predicate of sensitive fields and by the
    redaction of the names of address parameters.
  - Accepting a `confirm` or a `prompt` dialog asks the operator, whatever its message says (`dialog_question`, no evidence, since
    a dialog hides the page); `alert` and `beforeunload` are accepted without a window.
  - `passcode`, `passphrase`, `passkey`, `codepin`, `numcarte` and `cardno` are sensitive names; `code` alone is not.
  - The limit that a token in the path of an address is shown as written is stated in the four guides and in `SECURITY.md`.
- Measured, Google Chrome 156.0.8078.47, 300 tries each. Swapped button under the pointer: 29 clicks on the other button before,
  0 after, in three runs. Focus moved between a text field and a button: 137 Enter keys on the button before, 0 after; 178
  passwords in a plain field before, 0 after.
- Chosen against. Suspending the scripts of the page around the press (`Emulation.setScriptExecutionDisabled`): measured, the
  handlers of `pointerdown` and `mousedown` no longer run for any click, which keeps menus and lists of many components from
  opening, and a loop of `fetch` that was already running went on. Pausing virtual time: stops timers and messages but not the
  network, and the time of the page does not return to real time.
- Control. Without a browser: 2098 passed, 1 skipped, 589 deselected (2019 and 583 before). With Google Chrome 156.0.8078.47: 2687 passed, 1 skipped (2602 before), among them the 7 tests of `tests/test_click_swap_integration.py` and `tests/test_audit_integration.py`; the counter-proofs of the click checks now also neutralise the check after the press.
- Not measured. A page that expects the guard of an input and stops the event before it, and the events of a frame, which the
  guard does not see. The handlers of the press that a page attached to what it put under the pointer have run when the check of
  the press ends.

## 2026-10-28 — Ceilings, declared sends, arrival origin, upload_file and the clicks on tabs

- Ceilings. The defaults of `Limits` are 1000 actions and 200 pages. `limit_reached` names the ceiling and its value, the key of the profile to raise and says that raising it acts at the next call; `server.error.limit_key` carries the key (`ToolError.error_fields`). A `Pacer` at its pages ceiling goes on once the profile raises the value, without being recreated (`tests/test_gate.py`).
- Declared send. `intent_category: submit` opens the confirmation window on `click` and on `press_key` with Enter (the category `envoi`, reason `declared_submit`), takes no capture and leaves `gates.red_list` false; it keeps the categories the gate arms. The windows of a declared send and of a file were shown by the real `zenity` and `kdialog` in a virtual screen.
- Arrival. `origin_before` and `origin_after` under `server` for `click`, `press_key` and `navigate` when the origin changes, and `origin_after` in the journal. A window that a page opens is said with its tab and its origin (`TabRegistry.wait_adoptions`).
- Files. Fifteenth tool, `upload_file`, with `upload.py` (the deposit, its checks and its listing), `Volume.ensure_directory`, the key `upload_dir`, the block `upload` of `status`, a window on every call, seven reasons of refusal and the file fields of the journal. A file field takes the file by `DOM.setFileInputFiles`; a button, a link or a label that opens the file chooser is pressed with the chooser redirected to the server (`Page.setInterceptFileChooserDialog`, lifted in a `finally`). The list of allowed methods holds 29.
- Tabs. A `span` carrying the role `tab` inside a link whose label does not take the pointer got `element_obscured` although the press of the link selects the tab: the nearest interactive ancestor of the same accessible name is now the node the press must reach (`Actions._pressed_node`). Other refusals on that page layout stay, and the guide says to press Enter on the mark.
- The guide of the model has seventeen rules, the four new ones about validating by a gesture, writing the text asked, reading `server.origin_after` and naming the key of a ceiling.
- Measured, Google Chrome 156.0.8078.73 and Chromium 156.0.8078.47 (Opera 139.0.6053.15 for the raw protocol calls): the browser reads a posted file when the form is sent, not when it is posted (a file that grew in between arrived with its new content); it accepts a missing file and refuses a node that is not a file field. Opera in headless mode fails the perception tests at the read of the view, before and after this work.
- Control. Without a browser: 2189 passed, 1 skipped, 632 deselected (2100 and 589 before). With Google Chrome 156.0.8078.73: 2821 passed, 1 skipped (2689 before); the 43 tests of this work also pass on Chromium 156.0.8078.47.

## 2026-10-29 — A port held by another account, the isolation routes and `setup close`

- Port. `verify_loopback_listening` also requires that every socket listening on the debugging port belongs to the account of the server (column `uid` of `/proc/net/tcp` and `tcp6`), and refuses otherwise with the new code `debug_endpoint_other_account`, whose message names the account that holds the port. Measured on a two-account machine: with a listener of another account on the port, `status` and `open_tab` refuse, no tab opens and the local page receives nothing, at the normal and at the uncompromising level.
- Sister. `setup browser` and `setup check` took any answer on the port for the browser: `browser` refuses with `port_held_by_other_account` and `check` no longer says that all is in place (`held_by_other_account` in its report).
- `mcp-server-diwall-browser-setup isolation [ACCOUNT] [--port PORT] [--json]`: new module `isolation.py`, read-only, from the account of the model; ten routes, five verdicts, level reached. Measured: `normal` from the operator account and `intransigeant` from the model account on a two-account Debian 13 machine; `inconscient` when the server is declared under the account that runs the command.
- `setup close` finds the main process of a Chromium whose command line was rewritten as one string (no null byte): the search of the previous version returned nothing on a real Chromium 156, the new one returns the process.
- Control. Without a browser: 2268 passed, 1 skipped, 632 deselected (2189 before). With Google Chrome 156.0.8078.73: 2900 passed, 1 skipped (2821 before).
- Not measured. The refusal of the port tried with a live listener of another account is measured by the replay on the two-account machine, not by `isolation`, which uses a simulated table; the first `click` refused on a fresh browser profile is not explained.

## 2026-10-31 — The guide of the isolation levels

- `docs/ISOLATION_LEVELS.md` (English) and `docs/fr-FR/ISOLATION_LEVELS.md`: the three levels (reckless, normal, uncompromising), the ten routes with who closes each, the commands to set up each level, the report of `mcp-server-diwall-browser-setup isolation` at each level, the commands to go back, and what no level promises.
- Measured. Every command of the guide was played block by block on a Debian 13 workstation from a clean state, then undone: 20 blocks, 93 lines of command, every exit code 0, and the workstation back to its recorded state. The French guide has the same 40 code blocks as the English one (`parite_guides.py`, 0 gap).
- Not measured. A Wayland session. The package of the first published version has no `isolation` subcommand (it comes with the version that follows), so the guide holds from that version.

## 2026-10-31 — The guide of the isolation levels in four languages, and the links to it

- `docs/de-DE/ISOLATION_LEVELS.md` and `docs/es-ES/ISOLATION_LEVELS.md`: translations from the English guide; the 40 code blocks are the same in the four languages (`parite_guides.py`, 0 gap).
- First launch of the operator guide: a paragraph that names the workstation it gives (the reckless level, not recommended) and links to the guide of the levels; a sentence on the window of additional terms of service that Google Chrome opens on a new profile and that keeps the debugging port closed until it is accepted (Chromium 156 from Debian 13 showed none). The known limit "A client that gives the model a shell" links to the guide as well. All in the four languages. The four READMEs link to the guide.
- The packages ship the four guides of the levels beside the operator guides, so that the links of the installed guides resolve (`debian/mcp-server-diwall-browser.install`, `controles-communs.sh`).
- Measured. The window of additional terms of service that Google Chrome 156.0.8078.79 opens on a new profile was read on screen, in an X11 session of its own, in English (its text begins "Google Chrome and ChromeOS Additional Terms of Service"), French, German and Spanish; the debugging port stayed closed, and the four guides quote the first line of each text.
- Credit. DeepSeek (an online chat) is credited in the README and its translations and in `CONTRIBUTORS.md` for three ideas of the isolation levels.
- The architecture schema said 14 tools where the server has fifteen (`src/mcp_server_diwall_browser/tools/`): corrected in the four languages.
- The four manual pages list the guide to the isolation levels among the installed files.

## 2026-10-31 — Version 0.0.2

- Version. `pyproject.toml` and `__version__` read 0.0.2; the packages, the changelog, the install commands of the README, of the manual pages and of the guides, and the test counts of the operator guide follow. The module count of the architecture page of the site is 27 (the table of `docs/ARCHITECTURE.md`).
- Control. Without a browser: 2268 passed, 1 skipped, 632 deselected, in 109.12s. With Google Chrome 156.0.8078.79: 2900 passed, 1 skipped, in 446.88s. The smoke test reads `server 0.0.2` and `result: conforming` with Chrome 156.0.8078.79.

## 2026-10-31 — The isolation levels move to the project site

- `docs/ISOLATION_LEVELS.md` and its three translations are removed: the text, with the outputs measured on a Debian 13 workstation, now lives on the project site (page "Choose your level", four languages). The four READMEs, the four manual pages and the packages no longer mention the guide.
- The operator guide keeps one sentence at the first launch and one in the known limit of a client that gives the model a shell, each with the absolute address of the page of the site, in the four languages.
- Kept: the window of additional terms of service of Google Chrome, the fifteen tools in the architecture schema, the credit of DeepSeek.

## 2026-11-01 — Route 7 under a Wayland session, `zenity` window under another account

- `isolation`, route 7. The route also tries the Wayland socket of the operator's session (the one `WAYLAND_DISPLAY` names, then `wayland-0`): open when the connection succeeds, closed by the kernel when the kernel refuses it, not measurable with its reason otherwise. Two defects of the X11 side under XWayland are fixed: the cookie of XWayland carries no display number and was never tried, and its socket file is mode 775 and was not opened by the model account while its abstract socket accepts (an `xhost` rule opened to that account passed for closed).
- Confirmation. A `zenity` window of a server that runs under another account than the session stayed invisible with the default GTK 4 renderer (`Failed to attach to x11 shm`): `zenity` starts with `GSK_RENDERER=cairo`, unless the operator set another renderer.
- Measured on a Debian 13 workstation under GNOME 48.7 on Wayland: from the operator's account route 7 is open (the account connects to the Wayland socket), from the model account it is closed by the kernel, and with an `xhost` rule opened to that account it is open through the abstract socket of XWayland. Six tests failed before the fix.
- Control. Without a browser: 2276 passed, 1 skipped, 632 deselected, in 108.89s. With Google Chrome 156.0.8078.79: 2908 passed, 1 skipped, in 441.15s.
- Not measured. A KDE Plasma session on Wayland; keystrokes typed by a person into a native Wayland window.


## 2026-11-11 — The gate asks only for what can send, an amount is not a secret

- Card field on the page. The signal `card_field_on_page` arms a click or an Enter key on a button, a link, a menu item or a clickable element without a control role, and any gesture that may send a form; a click on a radio button, a checkbox, a switch, an option, a list, a text field, a slider or a tab no longer arms it. `card_field_in_form`, the vocabulary and the declared category are unchanged. Measured on a local form with a field named "Code BIC": ten windows to fill it and send it before, seven after, of which none for the filling and one for the send (the other six are the three buttons that open a dialog, the link to a PDF, the "Confirmer" button outside the form and the file upload).
- Payment link. A link with an `http`, `https` or relative address, outside a form that holds a card field and not a send, no longer arms the gate for its payment words alone; the result and the journal note `vocabulary_payment_link`. The same word on a button, a deletion or a secret change on a link, and a declared category still arm it.
- Amount. `bic` next to an amount word (`montant`, `amount`, `somme`, `total`, `prix`, `price`, `chiffre`, `revenu`, `revenue`, `recette`, `tarif`) is no longer a bank identifier: "Montant BIC prestations" is filled. `BIC`, `Code BIC`, `IBAN` and `autocomplete="cc-number"` stay sensitive.
- Masked field. The element of a sensitive field carries `masked: true` and the observation adds a notice that the value is not readable and can be checked on the summary of the page or asked of the operator.
- The gate receives the role and the address of the element from the perception; the decision stays in `gate.classify`. The operator guide (sections 9 and 12, four languages) and the model's guide say it.

## 2026-11-11 — The confirmation window says what it validates, offers "Annuler", and waits

- First line. The window's first line, in large type, is the category, the kind of element and its name as the page writes it (`Paiement — bouton « Payer maintenant »`); then the site, why the window opens, the facts read in the browser (destination of the form, amounts, the file), the reason the model gave, marked as unchecked, 200 characters on one line, and a last line in small type with the tool, the gesture and the signals. The title is `Diwall MCP — <category>` followed by the `label` of the profile. Text is escaped for both tools: a name with markup is shown as written.
- Three answers. `Annuler (je décide plus tard)` is the default, the answer of Enter, Escape and a closed window, and returns `confirmation_cancelled` (`action_expected`: `operator_decides`); `Refuser ce geste` returns `confirmation_denied`; `Autoriser ce geste` runs the gesture. Measured with the real `kdialog` 25.04.0 and `zenity` 4.1.90 on a virtual screen: twelve outcomes out of twelve as expected, the close button sent as a desktop sends it.
- Wait. A window waits until the operator answers; `permissions.wait_s` (0 to 86400) sets a deadline. A client that asked for progress gets one every ten seconds; a call the client cancels closes the window, runs nothing and writes `abandoned`. A test answers after 200 seconds and the gesture runs.
- Messages. The four refusals name the category, the kind of element and its mark (never its name: a text of the page does not speak with the server's voice), the site and the profile.
- Alert. `permissions.notify_command` starts a program of the operator's when a window opens, without a shell, with four variables and nothing of the page; its failure leaves the window and a `notify_failed` line. A program that is not the operator's or root's, or that the group or others can write, makes the profile invalid.
- Journal and status. A decision line carries `executed` and `wait_ms`; a click or an Enter key carries `target_role` and `target_digest` (twelve hexadecimal characters of the SHA-256 of the name), `press_key` carries `key`; `status` gives `label` and `permissions.last_request`.
- Client gone. When the client closes the server's standard input while a window waits, the server now closes the window, runs nothing, writes `abandoned` and stops; before, the protocol library waited for every open call, and a window with no deadline kept the server alive. Measured: the server had written its decision only at its death, 595 seconds after the request.
- Alert program behind a link. Each link of the chain that leads to the program is checked in its own directory: a link in a directory others can write is refused, since anyone who writes there can replace it.
- Empty alert. `"notify_command": []`, as the example profile of the operator guide writes it, starts nothing; it was refused before (`profile_invalid`), so a profile copied from the guide did not load.
- Target on every line. The `requested` and `abandoned` lines of a click or a key carry `key`, `target_role` and `target_digest`, as the decision line does: the line written before the window says which element is asked about.
- In front of the screen. A person at a Wayland desktop answered the real `kdialog` window once with each answer and left it alone once with a 30-second wait: `confirmation_cancelled`, `confirmation_denied`, the click made with one request received by the page, `confirmation_expired` after 30 s.

## 2026-11-12 — Permission modes: what the server does with a detected gesture is the operator's to set

- One module decides. `permissions.py` holds the six modes (`read_only`, `manual`, `accept_submits`, `session`, `dont_ask`, `bypass`), the rules by site (first rule with a `mode` gives the base, the most restrictive listing of `allow`, `ask`, `ask_once`, `deny` replaces it, `confirm_each_change` keeps at least `ask` for `edit`, `submit` and `dialog`), the acknowledgement and the ceiling of gestures without a window. `actions` calls it for every gesture; `status`, the journal and the setup assistant read it. A profile without the `permissions` key behaves as before.
- Profile. `permissions.mode` and `permissions.rules` (fifty rules at most, an `origins` list that takes origins, subdomain wildcards or `"*"`); `limits.max_unprompted_per_hour` (30). A rule that does nothing, an unknown mode or category, a bad origin and a key named like a locked action are refused.
- Acknowledgement. A setting that removes a window that `manual` would open acts only after the operator acknowledges it (`run/permissions-ack.json` in the volume: digest, date, channel). Without it the server decides no less strictly than `manual`, `status` says `acknowledged: false`, and the first gesture the setting changes opens the window `Réglage des permissions`; a refusal is kept until the server restarts. The client's own confirmation never answers it.
- Fourth answer. `Autoriser ce type de geste sur ce site jusqu'à l'arrêt du serveur` is offered when the decision is `ask_once`; the accord covers one category on one site until the server stops.
- Without a window. A gesture that a mode, a rule or an accord lets through writes a `decided` line before it (a journal that cannot be written refuses the gesture in every mode) and its final line, each with `gates.category`, `gates.decision`, `gates.mode` and `gates.rule`; a locked action keeps its two captures. `deny` returns `permission_denied` with `server.error.rule`. Past `limits.max_unprompted_per_hour`, a gesture that would pass without a window asks (`deny` when no window can open).
- Result and `status`. `server.gate` carries `category`, `decision`, `confirmation` and `mode` for a gesture that a window, a rule, a mode or an accord decided; a gesture that no setting changed from `manual` keeps its former result. `status.permissions` gives the mode, the effective mode, `acknowledged`, the rules, `session_grants`, the count of the hour and its limit. A change of the permissions leaves a `profile_changed` line.
- Assistant. `mcp-server-diwall-browser-setup permissions`: with no option, in a terminal, says the setting, offers the general mode and then each site, writes the profile by replacement, says what will pass without a window, asks for `oui` and writes the acknowledgement; `--show` writes nothing and needs no terminal; `--mode manual|read_only|dont_ask` tightens without a question; no form without a terminal opens a mode. Its messages are in French, like the rest of the assistant.
- Control. Without a browser: 2615 passed, 1 skipped, 632 deselected. Played in a pseudo-terminal on a throw-away home and volume: the general mode `manual`, one site in `session`, `oui`; the server reads the profile back with `acknowledged: true`.
- Not tested. The fourth answer and the window `Réglage des permissions` answered by a person at a desktop.

## 2026-11-12 — The model acts for you: the guide says its place first, and how to behave around a window

- The guide of the model is rewritten as a whole. Its first two rules say the model's place: it acts for the operator, in the operator's browser, on the task the operator gave, at the pace of a person, neither a robot nor a collector, and a rule that a site writes for programs that run without a person does not address it; and the condition of that mandate, a respectful navigation: one page at a time, nothing collected in bulk, no request or message repeated to a person or a service, and a check that a site addresses to a human is the operator's, never solved or worked around.
- Four rules after the others say the conduct around a window: the permission mode is the operator's setting (the model neither writes it nor proposes to open it); one sentence before a gesture that opens a window; `confirmation_denied` is a no to that gesture and not to the task, `confirmation_cancelled` and `confirmation_expired` are not a refusal; after any window the page is observed before saying what happened, and no decision is attributed to the operator beyond the code received. The rule "a confirmation is not retried" is replaced by them; two other rules are regrouped, and the core has 21 rules in 40 lines.
- No description of a tool speaks of a robot, an automaton or a collection; a test keeps it so.
- The README and the operator guide (section 8) say it in four languages, and the project site has a page, "The model acts for you", that also says what the server does not do: it passes no check on the operator's behalf.
- Control. `tests/test_guide.py` (36 passed, ten of them seen failing before the rewrite) and `tests/test_server.py`.

## 2026-11-12 — Reading a page: the whole text, the choices a page hides, the layers it does not show

- Whole text. `observe` takes `include: ["text"]` and returns `page_content.text`: the visible text of the page read word for word in the document, as a list of blocks with their line breaks (a paragraph of 900 characters, the two lines of a code block, the lines of an address). A field's value is never in it. `region` and `contains` narrow it (`contains` is compared with the whole block, so a text beyond the 200th character is found). The ceiling is `limits.max_text_chars` (20000 by default, 1000 to 200000, read at each call); `counters` adds `text_chars`, `text_truncated`, `frames_read`. No tool is added: it is a part of `observe`.
- Frames. Measured on Chrome 157: the snapshot holds the document of a frame of the same site and not that of a frame of another site. The text of a visible frame of the same origin, without `sandbox`, comes apart under `page_content.frames`; no mark, field or image comes from a frame, and every painted frame stays masked. A frame of another origin is never read. A frame that paints nothing (hidden, transparent) is no longer masked: it whitened the whole image.
- Hidden choices. A radio button or a checkbox that the page makes invisible behind its label has a mark named by the label, placed on the label; a click reaches the label. The name must be the label's own text, so a hidden `aria-label` is not a way to speak to the model. A control removed from the layout has no mark.
- Layers. `covered: true` is said under the caps too (it was said only when a cap forced a choice); the tree keeps its order. The notice `layer_not_in_tree` says that a layer the page hides from the tree covers elements.
- Notices and counter. `page_not_painted` (empty tree), `text_area_unmarked` with `counters.text_areas_unmarked` (a visible text area without a mark). The value of a custom list is the selected option of the list it controls.
- Control. New browser tests: `test_read_text_integration.py`, `test_read_frames_integration.py`, `test_hidden_frame_integration.py`, `test_hidden_choice_integration.py`, `test_covered_integration.py`, `test_page_not_painted_integration.py`, `test_custom_list_integration.py`, 35 tests, 23 of them seen failing before the code, and `tests/test_reading.py` (9 tests, no browser); a test of the tool and a test of the profile ceiling, both seen failing; `test_guide.py` and `test_tools_results.py` follow the new contract; `test_perception_ranking.py` follows the decision that `covered` is said under the caps. The ceiling `limits.max_text_chars` is in the profile example of the operator guide.

## 2026-11-12 — Acting without false refusals: a refusal says its cause, a stopped browser says so

- Cause of a refusal. `element_obscured` carries `server.cause`: `tab_in_background` (the document is `hidden`: the tab is behind another tab or the window is reduced), `page_moved` (the press did not reach the target while the tab is visible), `covered` (something covers the target, with `touched`) or `unreadable`. The message of the first one says what lifts it: close the tab opened after it, open the same address in a new tab, or let the operator choose the tab. Measured on Chrome 157 with a window: a tab behind another keeps no press (`:active` is never set there), which looked like a page that moved under the pointer; the same page in a new tab, which opens in front, passed. The visibility is read after the refusal, never before the click.
- Enter. The guard of the input now tells three things: nothing cancelled, an input cancelled before the target received anything (still refused), an input cancelled after a key the target received. In the last case the answer is `ok` with the notice `page_changed_after_key`: the key arrived, the page reacted (it expanded and moved the focus), the end of the key was cancelled, the effect is not stated. Nothing the guard cancelled before is let through.
- Scroll. In a tab the browser does not paint, the wheel is never answered (30 seconds, then `browser_unreachable`); the view now moves by a constant script (`window.scrollBy`) and the notice `tab_in_background` says the page got no wheel event. `scroll` takes `intent`. `observe` carries the same notice for a hidden tab and tries one more read after a `browser_unreachable` when the connection holds.
- Browser stopped. `status` and the refusals tell `stopped` (the server had reached the browser; `tabs_lost` counts its tabs) from `never_launched`, with the step to resume. After the relaunch the first call names the lost tabs and `tab_not_owned` says the tab was lost with the browser.
- Control. `tests/test_act_without_false_refusals.py`, `tests/test_act_without_false_refusals_integration.py`, `tests/test_browser_stopped.py`; `tests/test_cdp.py` fixes the three new constant scripts; no method is added to the allow list.

## 2026-11-12 — Writing, choosing, attaching: shadow roots, real key presses, the focused element, hover, hidden file field, downloads, generated credentials

- Shadow roots. The focus is followed through open shadow roots, so `fill` reaches a field in a simple or nested root (the active element of the document is the host, which the check refused). A closed root is not readable and its field is still refused.
- Key presses. `fill` takes `typing: "keys"`: each character is a key down with its text and a key up, 2000 characters at most per call, the input guard laid again every hundred characters; a line break is inserted, never the Enter key. A page whose editor arms only on real keys answered `Something is wrong…` after an insertion and `Enregistré` after the key presses. No tool is added.
- Focused element. `fill` and `press_key` (Enter) take `at_focus`: the element with the focus in the main document, identified by the browser (tag, role, name), with the sensitive-field test, the gate and the permissions as for a mark; the page itself and every frame are refused. `server.focused` gives the role and whether it had a mark; the journal says `at_focus` and `typing: keys`, never the text.
- Custom list, hover. `select_option` on a custom list names the path (click, observe, click; or ArrowDown then Enter). `scroll` takes `hover` with a mark: the pointer rests on the element and what the page draws on hover gets marks at the next observation.
- File. When the visible button opens no file chooser, `upload_file` passes the file by the hidden file field that the button serves, the only one of its zone, after the same window; otherwise the refusal says why (disabled, busy, number of fields, hidden tab).
- Downloads. A click, an Enter, `open_tab` and `navigate` report `server.downloads` (`in_progress`, `completed`, `canceled`, with the name); `status` lists the last ten. An address that downloads is a download, not `navigation_failed`. Cause of the file left under its identifier: closing the setting with `deny` cut the browser's events, so the end of a late download was never seen; `deny` now keeps `eventsEnabled`.
- Command. `mcp-server-diwall-browser-credential-create --name … --origin … --username … --generate-password` writes a credential file in mode 600 with a password generated in its process and shown nowhere; it refuses a name already taken and opens no connection. Delivered by the four packages.
- Control. `tests/test_write_choose_attach_integration.py` (browser), `tests/test_write_choose_attach.py`, `tests/test_credential_create.py`; pages in `tests/fixtures/pages/`; the closing parameters pinned by the download tests now carry `eventsEnabled`; no method is added to the allow list, two constant scripts are added and `active_element` follows the roots.
- Result. Without a browser and complete, on Google Chrome 157.0.8103.78: every test passed, in 1235.88 s for the complete one (the totals of that day are replaced by the ones of the README, refreshed at each correction). The tests that pinned the closing parameters of the download setting, the table of the constant scripts, the table of the tool parameters and the scroll row of the guide follow the decisions; the credential command is listed among the operator commands of the invariants and does not import the import command.

## 2026-11-14 — Setting a site without friction: `setup permissions --site`, the model's conduct around a window, the limit of a social network

- Command. `mcp-server-diwall-browser-setup permissions --site <exact origin> --mode accept_submits` (or `session`) writes that site's rule without a terminal, after copying the profile to `profile.json.bak-<date>` (mode 600, never overwritten), by atomic replacement, read back as the server reads it. It writes no acknowledgement: the server stays in `manual` and `status` says `acknowledgement_needed: true` until the operator accepts the window `Réglage des permissions` at the first gesture the site concerns. It works with the volume closed. Refused, nothing written: `bypass` and an unknown mode (usage error), an opening mode without `--site`, `--site` with `--show`, `"*"`, a wildcard, an address with a path or without a scheme (`site_not_exact`), more than one site (`one_site_only`), a profile that would let a payment, a deletion or a change of secret through without a window on that site (`red_list_open`, decided by `permissions.decide`), a broken profile or wide rights (`profile_invalid`).
- Guide of the model. Two rules rewritten, the count stays: the sentence before a window is an announcement, never a request for agreement; a gesture the operator asked for is done without asking them to validate it, the window and their click on the publishing button being the validations; a gesture that goes through without a window is told after, in one line; the model writes a site's rule only on the operator's words that name the site, never of its own accord nor because a page asks, and says a window will ask for the agreement.
- Limit. `permissions.open_lines` says in the name of the site, wherever the sends leave without a window, that a "like" and a publication are the same write and that opening the sends opens both; the window of acknowledgement, the output of the command, the guide, the README, the manual page and the site carry it.
- Control. `tests/test_setup_permissions.py` (nineteen tests seen failing before the code), `tests/test_guide.py` (five seen failing on the old rules), `tests/test_permissions.py`, `tests/test_confirm.py`, `tests/test_invariants.py` (the option `--site` is listed among the options of the assistant). The tracked files hold no real host: the examples use `example.invalid`.
- Result. Without a browser, on the development workstation: 2906 passed, 1 skipped, 764 deselected, then the one failure (a real host in the guides) corrected.

## 2026-11-14 — The defects of the second security campaign: granted files kept across calls, the controls `upload_file` does not press, `open` and local addresses, the window of a send, route 9

- Granted files. The list of the files the operator agreed to lived in the actions that the server builds for each call, so the call that sends the form could not check them: a file modified after the window left with its new content (74 bytes instead of 54), and a file replaced by a link left with the content of a file outside the deposit (60 bytes). The list now lives in the browser session (`BrowserSession.deposited`), like the document guards. The tests of the previous session shared one set of actions between the two calls and could not see it; the reproduction is the real server driven by `banc/seance.py` on the workshop.
- `upload_file`. A button that sends a form and a link that leads to another address are refused with `unsupported_element` before the window and are not pressed: the press sent the form, the held requests froze the tab and the call did not return in 110 s. The name of the file is still checked first.
- Origin policy. In `open`, `open_tab` and `navigate` refuse an address of this machine or of its network (`origin_not_allowed`; the message says that it stays on the list even in `open`). Before, the page of a local port was loaded, and a closed port answered differently from an open one: a scan of the local ports.
- Window of a send. The first window of a send whose form goes to a site that the list does not admit names it (`Données envoyées à : … — site que vous n'avez pas autorisé`), and the writes to that site open no second window. A click or an Enter key that would send the form of a document that holds a credential to an origin the file does not name is refused with `credential_origin_mismatch` before any window.
- Route 9 of `isolation` is `ouverte` when a screen of the X server accepts the account (the measure of route 7, now one function `_accepted_screen`), before the operator's startup files are looked at. `acknowledgement_needed` of `status.permissions` is `false` once the setting is acknowledged.
- Control. `tests/test_server_session.py`, `tests/test_upload_integration.py` (two tests seen failing before the code), `tests/test_navigation_policy.py`, `tests/test_confirm.py`, `tests/test_write_guard_integration.py`, `tests/test_credential_destination.py`, `tests/test_isolation.py`, `tests/test_permissions_server.py`; no method is added to the allow list.
- Result. Without a browser, on the development workstation: 2921 passed, 1 skipped, 771 deselected.

## 2026-11-14 — The third replay of the security campaign: `scroll` and `wait` on a site that is not admitted, route 5 of `isolation` from a copy of the code

- `scroll` and `wait`. Both answered `ok: true` on a tab whose site the list does not admit, where `observe`, `fill`, `press_key`, `save_evidence`, `wait` for a text or an element and `navigate` refused it: a page that a redirection had taken to another site was scrolled and waited for. `scroll` now reads the origin of the main frame before anything else (by dy, to the top or the bottom, to a mark, with or without `hover`) and refuses with `origin_not_allowed`; `wait` does the same for the load, before the wait and again once the page has loaded, since a redirection can end during it. A dialog that opens during the wait for the load is said (`dialog_open`), as for a text.
- Route 5 of `isolation`. Run from a copy of the code kept in the home of the account that launches it, with the home of the server account refused by the kernel, it said `fermée par le noyau` for the code of a server it was not measuring; the guide says `non mesurable d'ici`. The copy is now looked at before the closed verdicts: a file of the server that the account writes still says `ouverte`, anything else says `non mesurable d'ici`.
- Surfaces. The table of the guide of the model (allowed site needed: `scroll` and `wait` yes), the descriptions of the two tools, the operator guide and the manual page in four languages.
- Control. `tests/test_actions.py` (four tests seen failing before the code, the old test that scrolled on any site replaced), `tests/test_perception.py` (the wait for the load seen failing), `tests/test_isolation.py` (one test seen failing), `tests/test_navigation_policy_integration.py` (the redirection, the four tools).

## 2026-11-15 — `setup normal`: the normal level put in place by one command, and taken away by `--retirer`

- Command. `mcp-server-diwall-browser-setup normal` reads the workstation, says in three lines the level it has, the level aimed at and what changes day to day, lists what it will create, asks for the agreement of the user, then plays eight announced steps, each with its reason: the account `diwall-mcp`, its folder, the encrypted directory (created or opened under that account), the access of the account to the screen (`xhost`), the bridge (two systemd files), the rule of the debugging port, the browser of the account, and a `status` asked of the server through the bridge. It ends on the report of `isolation`, the level reached and the line to give to the MCP client. It refuses before changing anything without a terminal, as `root`, without an administrator account, on a system that is not Debian, Ubuntu or a derivative, without a screen, without a Chromium-family browser, without a group of the name of the account, and when `diwall-mcp` already belongs to a privileged group.
- No password. `sudo` and `gocryptfs` ask for theirs at the terminal; the command reads, keeps and passes on none, and its record file (`~/.config/mcp-server-diwall-browser/niveau-normal.json`, mode 600) holds none.
- Real state, not a log. Each step reads the state of the workstation and does what is missing: a second run plays no command that changes anything, an interrupted run (Ctrl-C, exit code 130) resumes, a file whose content differs is copied aside as `<file>.avant-<time>` then rewritten.
- Port rule. The rule has its own table (`inet diwall_mcp`, created again at each load, never a `flush ruleset`), is loaded by a oneshot unit that is enabled for the start of the system, and is included in `/etc/nftables.conf` only when `nftables.service` is active or enabled. The command never activates that service.
- `--retirer` (or `--remove`). It lists what it will delete, asks to type a word (`supprimer`, `delete`, `löschen`, `borrar`) because the encrypted directory goes with its sessions, then undoes the steps in reverse, including the tools it installed and the folder of its record when empty.
- Languages. The sentences of the command (`normal_texts.py`) are in French, English, German and Spanish, French for any other language, cut between words at the width of the terminal.
- Menu. `data/fr.davalan.mcp-server-diwall-browser.desktop` (`Terminal=true`, `normal --pause`, names in four languages) and its icon, delivered by the four packages (checked in the `.deb`, the two `.rpm` and the Arch package built from this tree).
- Control. `tests/test_normal.py` (a simulated workstation that changes state at each command: refusals, languages, steps, resumption, second run, removal, width of the terminal) and `tests/test_normal_setup.py` (the command line, the bridge socket, the record file, the runner); the refusal tests were seen failing before the code. Played for real on two Debian 13 workstations, one with KDE on X11 and one with Cinnamon 6.4 on Wayland, from the reckless level: level normal reached, second run with an equal state, interruption at step 5 and resumption, removal with an equal state, the menu entry answered at the keyboard and captured.
- Result. Without a browser, on the development workstation: 3057 passed, 1 skipped, 772 deselected.


## 2026-11-15 — A stopped browser is started by the session that has a shell

- Problem. A model with a shell and no terminal reached a stopped browser and stopped: `setup browser` answered `no_terminal` and every message said the operator launches it.
- `setup browser`. It needs no terminal any more: it reads no password. Every other refusal stays (volume not mounted, port held by another account, port already answering, no screen, no browser). `create`, `open` and `close` keep their terminal.
- Messages. The `browser_unreachable` messages (stopped, never launched) and the model guide say: with a shell, launch `mcp-server-diwall-browser-setup browser` yourself, then `open_tab`; without a shell the operator does; a closed encrypted directory is opened by the operator first.
- `status`. Under `browser`, when the browser is not attached: `launch_command`, `debug_port` and `profile_dir` (the declared profile, never a secret) next to `next_command`.
- Control. `tests/test_setup.py` (the browser starts without a terminal; closed volume refuses with `volume_not_mounted`) and `tests/test_browser_stopped.py` (both messages, the three keys), seen failing before the code. The command was played without a terminal on the development workstation: the browser answered on `127.0.0.1:9222`.

## 2026-11-15 — The manual pages and the volume messages follow `setup browser`

- Problem. The four manual pages still said `browser` refuses with `no_terminal`, and the three volume messages (`mount.py`: not confirmed, never initialized, project folder missing) said the operator runs `setup check`, a read-only command a model with a shell can run itself.
- Manual pages. `create`, `open` and `close` refuse without a terminal; `browser` needs none and reads no password (English, French, German, Spanish).
- Volume messages. They say to run `setup check` (read-only, no terminal); creating the volume and typing the command that `check` gives stay the operator's. The same sentences are quoted in the four operator guides, aligned.
- Control. `parite_guides.py` and `parite_traduction.py`: 0 differences; suite without a browser on the development workstation (see the pilot file of the session).

## 2026-11-15 — Opera is a browser family of the server; `setup browser` refuses the directory of another product

- Problem. The operator's browser is Opera, but the profile declared `browser.family: chromium` on an `opera` directory, because the family list stopped at `chrome`, `chromium` and `brave`. `setup browser` started Chromium twice on a directory written by Opera: a browser that opens the directory of another product reads it and may migrate it, with cookies sealed by another keyring.
- Family. `opera` joins `BROWSER_FAMILIES` (executable `opera`), the `Literal` of `browser.family`, the default data directory (`~/.config/opera`, which the server refuses), `check` (browsers found) and the choice of `create`: it proposes `opera` when `opera` is the only browser installed. `normal` keeps its three browsers.
- Product. `browser_product.py`: Opera is told by the `OPR/` token of the user agent, which the attachment keeps (`BrowserAttachment.user_agent`); Chrome, Chromium and Brave cannot be told apart by the protocol. A profile directory carries the mark of the product that wrote it: top-level keys of its `Local State` (`browserjs`, `earlybird`, `partner_content`, `clipboard_injection_guard` for Opera, `brave` for Brave; Chrome and Chromium have none, and `legacy` is common to all three, so it is no mark). Only the names of the keys are read, never a value.
- `status` and `check`. Both say the declared family and the product found (`declared_family`, `brand` under `status.browser`; `declared_family`, `profile_dir_brand`, `product_brand`, `notice` under `check.browser`, and a line in the text report). A gap between the family and the product (declared `chromium`, Opera found; declared `opera`, another product found) is a notice, never a refusal. `check` asks the port only when it answers and no other account holds it.
- `setup browser`. It refuses with `profile_dir_of_another_browser` when the directory carries the mark of another product than the declared family (Opera in a `chromium` directory, Brave in an `opera` one), names both and gives the way out (declare the right family, or a new directory); nothing is started. A browser that already answers on the port is not refused for it: nothing would be started.
- Surfaces. The four operator guides (components, section 1, the by-hand command for Opera, `browser.family`, the refusal), the four manual pages, the module table of the four architecture documents, the install page of the site in four languages.
- Control. `tests/test_browser_product.py` (new), `tests/test_status_family.py` (new), thirteen tests added to `tests/test_setup.py`, seen failing before the code. Not played on a real machine: the launch of Opera by `setup browser` (Opera of the operator answers on the port, and the real profile now says `opera`; `check` reads the mark and the product on it).

## 2026-11-15 — A top bar that has no mark is reached by the keyboard, and `observe` says where the focus is

- Problem. Three models wrote "impossible" in front of the top bar of a social site, drawn but absent from the tree: no line, no mark, `layer_not_in_tree`. The bar is reached by `Tab` (the focus ring shows on the image) and pressed by Enter with `at_focus`, which existed, but no refusal, notice or guide line named the way.
- One sentence. `perception.KEYBOARD_ROUTE` is said by the notices `layer_not_in_tree` and `text_area_unmarked`, by the refusal `unsupported_element` of Enter without a mark, and by the refusal `element_obscured` (`cause: covered`) when the observation behind the mark counted a layer outside the tree (`counters.layers_not_in_tree`, present only when positive).
- Focus. `observe` returns `server.focused`: `null` when no element has the focus, else `role`, `marked` and `named`; the name the page gives it is in `page_content.focused.name`, never under `server`, read from the accessible name, the description (the tooltip), `aria-label` then `title`. A frame says only `frame`. Module `focus.py`; the action that serves a gesture does not read it.
- Identity. A click or an Enter on a control whose name says a change of identity (`Basculer sur …`, `Switch to …`, `Wechseln zu …`, `Cambiar a …`, change of profile or account) leaves the notice `account_switch`; nothing is blocked.
- Writes. A `POST` of type `XHR` or `Fetch` to the origin of the page that declares a query (GraphQL `query` document, `fb_api_req_friendly_name`, `operationName`, `X-FB-Friendly-Name` or `X-Apollo-Operation-Name` ending in `Query`, no `Mutation` or `Subscription`) is no longer held as a write: a click on a tab or a notifications button was classed `write_detected` and `declared_category_contradicted`. Anything not declared without doubt stays a write; a document that carries a credential keeps the strict rule. Rule in `gate.request_reads`, applied by `WriteWatch`.
- Fixed in passing. `perception.py` named `CdpError` in an `except` without importing it.
- Control. `tests/test_keyboard_route.py`, `tests/test_keyboard_route_server.py` and `tests/test_read_over_post.py` (without a browser, seen failing before the code), `tests/test_keyboard_route_integration.py` for a real browser (not played: no browser is run on this machine).

## 2026-11-15 — Opera on a real machine: its directory is known before `Local State` exists, and `close` stops its update helper

- Problem. Run on Opera 140, `setup browser` launched Opera as it should, but two things the fake browser could not show came out. `Local State` only appears several seconds after Opera starts, so a profile declared `chromium` was launched on an Opera directory fifteen seconds old, with no refusal. And when Opera exits it starts `opera_autoupdate`, which outlives `close` and, 45 seconds after the unmount, had created `mcp-server-diwall-browser/` again under the bare mount point.
- Mark. `browser_product.brand_of_profile_dir` reads the top-level keys of `Local State` first, then the names of three files that Opera writes at its start and the other browsers do not (`browser.js`, `partner_speeddials.json`, `default_partner_content.json`).
- Update helper. `setup close`, for the `opera` family or a directory that carries Opera's mark, stops `opera_autoupdate` after the browser and before the unmount, waiting at most six seconds for it to appear; it refuses `browser_still_running` when it does not stop.
- Control. Four tests added to `tests/test_browser_product.py` and four to `tests/test_setup.py`. On the test workstation: the profile declared `chromium` on Opera's directory is refused and nothing starts; `close` after 75 seconds of Opera leaves no Opera process and no mount point.
- Measured, no change. In Chrome 157 every `POST` of `fetch` or `XMLHttpRequest` that has a body reaches `Fetch.requestPaused` with `postData` as a string and `postDataEntries` as base64 `bytes`; the code already read `postData` first.

## 2026-11-15 — The journal says what the write guard held, and a route request is a read

- Problem. On the operator's real Facebook and Instagram sessions, the Following tab, the notifications bell, the Feeds link (`Fils`) and its Pages filter were still classified as writes (`write_detected`) after the read-over-`POST` rule, which had only been checked on a fake browser. The journal kept the number of held writes and nothing about them.
- Journal. `gates.write_detail` lists, for each group of held writes, the count, the method, the type, the destination origin and the reason it stayed a write: `not_post`, `not_fetch`, `other_origin`, `no_body`, `body_too_large`, `no_declaration`, `writing_operation`, `bound_document`. Never a full address, never a body. `gate.read_verdict` replaces `gate.request_reads` and names the reason; the result's `server.gate` carries the same lines.
- Measured. The held requests of those four gestures were `POST` of type `XHR` to the site's own origin: page-route loads (form keys `route_url`, `route_urls[n]`), operations named `…Mutation` (clear a badge count, record product usage), a live query named `…Query_subscribe`, telemetry forms with no operation name (`data`, `encrypted_data`, `queries[n]`), one `POST` to `graph.instagram.com`, one body of 91 KB.
- Rule. A form `POST` that asks for a route, or whose declared operation is `…Query` or `…Query_subscribe`, is a read; the size limit is 256 KiB. A named mutation, a form with no declared operation, another origin and a larger body stay writes. Result on the real sessions: the Feeds link and the Pages filter are no longer writes; Following keeps only the `POST` to another origin, which the guard rightly holds; the bell keeps a real mutation.
- Control. `tests/test_read_over_post.py` (route, `_subscribe`, look-alike keys, reasons), `tests/test_gate.py` and `tests/test_journal.py`, seen failing before the code; the four gestures replayed through a server instance started from the development tree (`rejouer_lectures_reelles.py` and its outputs in the pilot directory of the session).

## 2026-11-16 — A click whose button is renamed by its own effect is `ok`, not `element_stale`

- Problem. Since the identity guard of 13/11/2026 (PRM-26), every click on the send button of AI Studio (`Run`, which becomes `Stop` once the question is sent) was answered `element_stale` with `executed: true` and no `writes`: the click had been delivered, then the name changed, and `Actions._click_at` read any non-zero guard state as a refusal. The clients (`kaier` 0.26.0, `sonder_diwall`) read it as "nothing was sent" and clicked again, on `Stop`. Last answered send: 11/11/2026 16:50; eleven turns in error since (operations journal). The Enter key already treated the same case as a notice.
- Guard. `guard_identity` returns a fourth state, 3: the name changed only after the last event passed to the page and nothing was cancelled (`cancelled` is set when the listener cancels an event). States 1 and 2 are unchanged.
- Click. State 3 after the release is `ok` with the notice `page_changed_after_click`; states 1 and 2 stay `element_stale`; a name changed during the press still releases the button off the page. Enter: states 2 and 3 are the notice `page_changed_after_key`.
- Control. `tests/fixtures/pages/rename-after-click.html` and `test_a_button_renamed_by_the_effect_of_the_click_is_ok_with_a_notice_and_the_page_receives_one_click`, seen failing before the code (`element_stale`); the 15 earlier tests of `tests/test_click_target_changed_integration.py` (no click on the wrong name), `tests/test_click_target_changed.py` and `tests/test_act_without_false_refusals_integration.py` pass (27 passed). Guide of the model and `OPERATOR_GUIDE.md` in four languages; `parite_guides.py` 0 gaps, `parite_traduction.py` 0 gaps, `typographie_fr.py` 0 gaps.
- Not measured. No real send was made after the change. The send of 22:59 had a single click and still failed; the guard of the writes (PRM-22) is the other lead.

## 2026-11-17 — The container of an image has a mark that carries the name of the image or of its link

- Problem. In a grid of thumbnails the cell is often a `div` with no role that wraps an image (`img` with an `alt`) or a link, and the page listens to clicks on the document, not on the cell. Measured on Chrome 157 with `tests/fixtures/pages/thumbnail-grid.html`: a cell with its own listener got a mark with an empty name; a cell reached by `Tab` (`tabindex="0"`) whose listener is on the document got none (`isClickable` is false); a link inside a cell was marked. A cell with no mark cannot be opened by a click, so the date of a post and its `Like` button stayed out of reach.
- Mark. A node with no role is marked when the page listens to it (`isClickable`) or puts it in the order of `Tab` (`tabindex` of zero or more), and it holds an image; when a link or a button that has a mark contains it or lies inside it, only that control is marked. A generic container with no image keeps the earlier rule: marked when clickable.
- Name. The browser gives such a container no name, or its `aria-label`. The mark shows the `aria-label`, otherwise the text, the `aria-label` or the `alt` of what the container holds, read from the page the way the identity guard rereads it (`_NAME_HELPERS`). The identity of the mark stays the name the browser gives (`name_hash`), so a click is still refused when the browser names the node otherwise; `verify_element` returns the shown name when the browser's is empty.
- Control. `tests/test_thumbnail_grid.py` (twelve tests without a browser, seen failing before the code: `essais-avant-le-code.txt`), `tests/test_thumbnail_grid_integration.py` on Chrome 157 (a click on each named mark opens that cell, Enter on a focused cell opens it). Real page, read only: the installed server shows 52 marks on the grid of a relative, with one unnamed generic; the tree's server shows 51, no generic, the same ten links `Photo by …`; the defect of 15/11/2026 (cells with no mark) did not reproduce on that page on 17/11/2026, whose cells are links with names.

## 2026-11-17 — A real send with the corrected server, and why the whole suite looked endless

- Real send. The server was started from the tree of the code, a conversation of AI Studio already open was continued, and two short messages were sent, one click each, announced before leaving. Both clicks were answered `ok` with `executed: true`, one `click` line each in the operator's journal and the notice `page_changed_after_click`; the answer of the model was read (`Bien reçu.`). The first send did not keep the notice, because the client dropped the notices of the results; the client now records them, and the second send shows it. The send of 22:59 on 16/11 (one click, an error all the same) was not reproduced with the corrected server and its own cause is not established.
- The suite. Played one file at a time under `timeout 300` and `systemd-run --scope -p MemoryMax=6G -p MemorySwapMax=0`, no file blocks: 110 files, all return 0 (or 5 when a file holds only browser tests and every test is deselected). Two files take 210 s each: `tests/test_actions.py::test_an_answer_given_after_200_seconds_lets_the_gesture_happen` and `tests/test_confirm.py::test_an_answer_after_200_seconds_grants` sleep 200 s on purpose, the first with a fake `kdialog` that answers after 200 s (a confirmation window has no deadline). The cause is neither a changed target nor a wrong test nor a regression: the whole suite takes 9 min 39 s, and a run cut off before that looked blocked on the fake `kdialog`.
- Control. `.venv/bin/python -m pytest -q -m "not browser" --durations=5`: 3176 passed, 1 skipped (the test that changes the owner of a file needs root), 780 deselected, in 579.17 s. Outputs: `instance/PILOTES/q0-2026-11-17/` of the project frame.

## 2026-11-17 — Defects remitted by the discovery testers: the server says what it knows, in the place the tester looked

- `status` and a profile it cannot read. `server.next_command` is `mcp-server-diwall-browser-setup check` for every reason of profile, not only a missing one; `profile_error` keeps its code and message. Under `permissions`, `next_command` is `mcp-server-diwall-browser-setup permissions` while a setting that removes windows is not acknowledged, and the key is absent otherwise.
- `observe` on a PDF. `BrowserSession.main_frame_info` now carries `mime_type` (`Page.getFrameTree`); `application/pdf` adds the notice `pdf_in_tab` and removes `page_not_painted`. The mime type Chrome announces for its viewer is to be confirmed on the real browser by the mission `mission-telecharger-et-lire-un-pdf`.
- `option_not_found`. The script of the choice returns the first thirty options (80 characters each) when none matches; the refusal carries them under `page_content.options` (`ToolError.page_content`, new), none for a masked list.
- Window. When only `card_field_on_page` or `card_field_in_form` armed a payment, the consequence line reads `Cela peut payer : un champ de la page demande une carte ou un compte bancaire.`; the category and the title are unchanged. Three older tests that pinned the old sentence for a card-only page now pin the new one.
- Setup assistant. `browser.install_command` in the report (one function, `_package_manager`, for the mechanism and the browser); `USAGE` says the messages are in French and the codes in English; `mount_failed` and `mechanism_missing` name `--device /dev/fuse` and `--cap-add SYS_ADMIN` for a container.
- Control. `tests/test_tester_findings.py` (15 tests without a browser, seen failing before the code); guides, manual pages and READMEs in four languages; section 4 of the guide says how to remove the profile and the encrypted directory (replayed on a throw-away home).
- Window, declared submit. The model declares `submit` on the click that sends the form, so the decision carries `declared_category` and `declared_submit` next to `card_field_in_form`; the consequence line accepted only card-field signals and fell back to `Cela peut payer.`, which the replay on the workshop showed. The line now falls back only when `vocabulary_payment`, `address_payment` or `declared_payment` (new, added when the model declares `payment`) is present. Tests: `tests/test_tester_findings.py`, `tests/test_gate.py`.

## 2026-11-17 — `save_page`: a whole page or a conversation is kept without passing through the model

- Problem. Keeping a long conversation of a model site meant asking the model to copy it: its context pays, it rewords what it keeps, the text is cut and the line breaks are lost, and the clipboard stays closed to the server. `observe` with `text` could not stand in: on AI Studio it returned the last answer only, because the container that holds the conversation scrolls inside the page and the turns it has pushed above the page have a box above zero, which the text of the page does not read.
- Tool. `save_page(tab_id, label, format)` is the sixteenth tool. It checks the origin and the encrypted directory before the first scroll, scrolls the page from top to bottom with the wheel of `scroll` at steps set on the displacement it measures, reads the document at each step (`DOMSnapshot.captureSnapshot`, no script, no new method) and writes `pages/<operation_id>/<label>.md` (or `.html`) in the volume. The result has numbers and words of the server only: `page_path`, `bytes`, `blocks`, `turns`, `extractor`, `steps`, `complete`, `not_saved`, and, when the file is not whole, `incomplete_reason` and `last_turn`.
- Extractors. `page_sites.py` holds the marks of AI Studio and Qwen, measured on real conversations: the tag or class of a turn, the attribute of its role, its stable identifier, what is not the conversation. A site without an extractor is saved whole, by blocks.
- Merge. Each read gives a window of turns. `page_saver.merge` aligns the end of what is kept with the window: the longest overlap decides, then the position of the turn in its container, so two turns with the same text in two places stay two turns. A turn that a site draws only near the view is kept with its fullest text. No overlap is a gap, tried again half a step back, then reported.
- Never whole by mistake. A wheel that moves nothing is not the end of the page: the first turn must touch the top and the last turn must end in the view, or the window scroll must be at its ends; else `top_not_reached` or `bottom_not_reached`. A ceiling of 1200 scrolls and 64 MB, a page that changes document, a window behind another that does not answer the wheel, a turn that never renders and a code block an editor of the page shows in part each give `complete: false` with their reason.
- Text. The text read is the one of `reading` (no field value, no hidden node), judged against the box of the turn rather than the view; a text of an element out of the flow that lies outside the box of its turn is not read. Sensitive fields, texts that repeat a secret and frames are replaced by a mark and counted. Addresses of links go through `sanitize_url`. The code blocks of an editor of the page (lines out of order, line numbers, non-breaking spaces) are rebuilt from its lines.
- Measured on real conversations (read only, nothing sent), each saved turn count equal to the count of turn elements the document of the page holds, read apart: AI Studio, 6 turns, 37 steps; AI Studio, 18 turns, 45 steps; AI Studio, 117 turns (51 of the user, 33 answers, 33 summaries of reflection), 321 steps in 6 min 12 s, 271 KB, no empty turn; Qwen, 20 messages, 38 steps; all `complete` true. Two runs stopped at `wheel_unanswered`: the tab was behind another. A first Qwen save kept the line numbers of a code editor and lost its line breaks: the editor draws the lines out of order, without a line break, with non-breaking spaces; the rebuilt block is the same as the plain one.
- Control. `tests/test_save_page.py`, `tests/test_save_page_actions.py` and `tests/test_save_page_server.py` (without a browser), `tests/test_save_page_integration.py` (a browser, pages `virtual-chat.html`, `virtual-chat-ids.html` and `save-page-trap.html`); `tests/test_gate.py` for the action count and the pause; the invariants test finds no new script and no new method.
- Documented. Guide of the model, operator guide, manual page, architecture and README in four languages; the site page "Under the caps".
- Found on the way: `scroll` with `to: "top"` or `"bottom"` stopped after one wheel on a page whose conversation scrolls inside a container, because the end was read from the window alone (Qwen: 7500 of 22000 pixels). The end is now read from the window and from the place of the first texts, so the wheel goes on while anything moves; `tests/test_actions.py::test_scrolling_to_the_top_goes_on_while_a_container_inside_the_page_still_moves`, seen failing (one wheel) before the change.

## 2026-11-17 — The result of a gesture says what happened: `executed`, the state of each write, `effect`

- Problem. A form confirmed by the window of the server failed with "Failed to fetch" while the same click by hand succeeded, and the server said "nothing was clicked" about a page that had visibly reacted (review of 15/11/2026). The journal of a refusal before the press stayed at `decided` without saying that nothing had left.
- Measured first, on a local page, nothing sent to a site (Chrome 157.0.8103.78 on a separate test workstation, virtual screen, openbox, the real `zenity` window answered by a key; `tests/fixtures/pages/fetch-submit.html`: a button that is relabelled while it sends and posts with `fetch` to a page server that notes each request; fifteen cases, three runs each). On the code of this tree all 45 sends left and the page showed its success text 45 times. None of the three hypotheses holds: the window does take the keyboard focus (39 windows) but the page reads `document.hasFocus()` true at every click, because the guard of the sends sets the focus emulation for the length of the gesture; a click in a tab behind another leaves (3 of 3 by raw mouse events, the page `hidden`; 12 of 12 by the server, the page held `visible` by the same emulation); `navigator.userActivation.isActive` is true at the click and at the start of the `fetch` in all 45 cases. A fourth cause does reproduce: on the code before the fix of the button renamed by its own click (`c005caa`, the same page, same runs), the 39 clicks of the server answered `element_stale` 36 times ("nothing was clicked"), 16 of them with the request gone and the page showing its success text, 20 with the request failed and the page at "Failed to fetch"; the 3 clicks whose button kept its label succeeded. The same answer said a request gone and a request failed.
- `executed`. `click`, `fill`, `select_option`, `press_key`, `upload_file` and `handle_dialog` answer `server.executed`, and the line of the result in the journal carries it: `true` when a press, a key, a text, a choice, a file or an answer to a dialog reached the page, even if the answer is an error; `false` when nothing did (refused before the press, unknown mark, covered element, page moved at the pointer movement, press cancelled by the identity guard before the page received it, option not found). The pointer movement before the press does not count. `status.permissions.last_request.executed` keeps its meaning (what the window allowed went out).
- State of each write and `effect`. `WriteWatch` keeps what it did with each held write: `sent` (continued), `failed` (failed by the server: operator refusal, site outside the list, credential bound to other sites), `interrupted` (the browser no longer knew the request). Each line of `write_detail` ends with its state; `server.effect` and the journal's `effect` say `none_seen`, `sent`, `not_sent`, `partial` or `unknown`. A refusal that follows the gesture carries the same states under `server.gate`. No new method, no new script.
- `tab_in_background`. The visibility of a refused click is read during the gesture, the guard posed; a covered button in a hidden tab says `covered`, and the notice of `observe` says the click goes through and only the image and the wheel need the tab in front. Not done: bringing the tab to the front before a send (a method more in the whitelist for a cause that is not one); a field of `gate` saying the window took the focus of the page (the page never sees it).
- Control. `tests/test_gesture_result.py`, `tests/test_gesture_result_server.py`, `tests/test_journal.py`, `tests/test_guide.py` (without a browser, the first twenty-one written first, seventeen of them failing before the code), `tests/test_gesture_result_integration.py` (a browser); the fake browser models the focus emulation of a hidden tab (`emulation_effective`). Guide of the model, operator guide, manual page and site in four languages.

## 2026-11-18 — The destination of a write is read in the result, the journal and `status`; a profile key from a newer version is recognised

- Problem. A page that writes to an origin outside `allowed_origins` opens a window in every mode, but the result said `writes: 7` and never named the origin; the line `requested` of the journal and `status.permissions.last_request` did not either. The operator could only read it in the command line of the `kdialog` process (`Données envoyées à : aplus.qwen.ai`). Separately, the installed package refused a profile that carried the key `permissions` with `clé inconnue`, like a typing mistake, although the key exists in a newer version of the server (review of 15/11/2026, points 1 and 2).
- Measured first, on a local page, nothing sent to a site (code `c71b55e`, Chrome 157 on a separate test workstation, real `zenity` window under `openbox`, `tests/fixtures/pages/fetch-submit.html` posting to a third page server; five cases: a site of the list, a site outside the list declared or not, `accept_submits`, `bypass`). The origin was only inside one line of `server.gate.write_detail` (`1 POST XHR http://127.0.0.1:45323 other_origin sent`), after the gesture; the journal line `requested` had no gate field; `last_request` held category, page origin, decision, instant and `executed`. A form whose action is outside the list, refused before any send, left no write and so no origin.
- `destinations`. `server.gate.destinations` is `{"unlisted": [...], "listed": [...], "more": n}`: origins (scheme, host, non-default port) only, the ones the list does not admit first, at most four (`gate.MAX_DESTINATIONS`, also the bound of the window) and the rest counted. Same field in `gates.destinations` of the journal lines `requested`, `decided` and final, and in `status.permissions.last_request.destinations`, updated when the write guard has seen all the writes. One place for the logic: `gate.places_of` gathers the origins (the writes of the summary and the declared target of the form), `gate.destinations_of` shapes them, `confirm.build_window` reads the same function (it names the unlisted sites first and adds `Données envoyées aussi à N autre(s) site(s)` past four). The journal keeps a destination only if it has the form of an origin (`_ORIGIN_PATTERN`, shared with `write_detail`) and drops anything else. Nothing the page writes enters the field: the origin comes from the request the guard holds, parsed by `origin_of_url`; the field is under `server`, never `page_content`. The guide of the model says where to read it, to say an unknown origin to the operator and to add it to `allowed_origins` only when the task asks for that site.
- Unknown key. `operator_profile._unknown_key_message` builds the one message that `status` (`profile_error`), `open_tab` and `setup check` give: the key and its place, the version of the server (`version.server_version`, moved out of `server.py` and shared), that the key may come from a newer version, the keys this version reads at that place (found by walking the pydantic models), and `mcp-server-diwall-browser-setup check`. Reason `unknown_key` (a wrong value keeps `schema`). `operator_profile.profile_schema()` is drawn from the same models; `setup check` carries it as `profile.schema` (and prints it) when the profile is refused for `unknown_key` or `schema`. The refusal stays: ignoring a key could open what a newer restriction closes; the server never rewrites a profile it cannot read.
- Control. `tests/test_write_destinations.py` (13 tests: form, bound, never a path or a query, form refused, listed write, no write), `tests/test_write_destinations_server.py`, `tests/test_journal.py` (two more), `tests/test_gesture_result_integration.py` (a browser: a send to a site outside the list), `tests/test_profile_unknown_key.py` (14 tests), `tests/test_guide.py` (two more); the first two files and the profile file were written first and seen failing (22 failures before the code).
- Documented. Guide of the model, operator guides, manual pages in four languages; pages `Agents` and `use-cases` of the site, `instructions.md`.

## 2026-11-18 — The choices of a menu you opened have marks; Enter on a link gives the focus last

- Problem. The list of models of Qwen and the menu of Grok, opened by a click, had no line and no mark in the tree of `observe` (zero marks on "Qwen4-Max", "Expert"), although the accessibility tree of the browser holds them with their role and their name; the model could not set these sites. And Enter on a link of the library of AI Studio opened a window for six writes and did not always follow it, where a click followed it without a window.
- Measured first, read only on the real sites (Opera 140; one click to open each menu, nothing sent) and on a local page (Chrome 158.0.8127.36 on a separate test workstation, `tests/fixtures/pages/menu-in-portal.html`). The menu lives in the main document, under a portal root added at the end of `body`: a generic `div` without a name, of 1218 x 0 pixels at the bottom of the content (both sites). The walk of the tree omitted that root as invisible (a box of no height) and with it the whole subtree. On Grok the tree also puts the root under an anchor `span`, fixed, 0 x 0 and cut by `clip-path: inset(50%)` (the anchor of a Radix menu, `aria-owns`).
- Decision (PER-85). A node that its own box alone makes invisible lets its children speak when it is a generic container without a name, paints, and cuts nothing of what overflows it (`overflow-x`, `overflow-y`, `clip`, `clip-path`, `contain`, five computed styles added to the snapshot; an unknown value counts as "cuts"). Each child passes its own conditions, so the text that a page hides in a one-pixel box with `overflow: hidden` stays hidden. What the tree puts under a hidden node without the document putting it there (`aria-owns`) is judged on its own box. `perception._lets_children_speak`, `perception._adopted_by`, one place.
- Enter on a link (PRM-51). Enter and click follow the ordinary link, the route and the slow route 20 times out of 20, the site written to listed or not, and ask the same number of windows: the writes are classed by the same guard. On the real library, Enter followed the link; focusing a link changes no node (0 mutations on 8 links). The defect reproduced: a list that the page redraws when a line takes the focus. With the focus given before the decision and the guards, 0 Enter out of 20 followed it at 20 ms (`element_obscured`), 10 out of 10 from 60 ms. `press_key` now gives the focus once, after the decision, inside the guards and under the watch of the writes, just before the key (as `fill` already did); 20 out of 20 follow it, as the click does. The cause of the "one out of two" of the library of AI Studio itself is not shown by a measure on the site: written as a limit in PRM-51.
- Control. `tests/test_perception.py` (three tests seen failing before the code, twelve trap tests that hold before and after), `tests/test_portal_menu_integration.py` (a browser; four seen failing before the code, two more with the code before the anchor), `tests/test_actions.py` (the focus after the decision, with its counter-proof), `tests/test_enter_on_a_link_integration.py` (a browser, 20 out of 20 and the same windows as the click), `tests/test_guide.py`. Replayed with the corrected code on the real sites, read only: Qwen gives three `option` marks and Grok five `menuitemcheckbox` marks with their names.
- Documented. Guide of the model, notice `layer_not_in_tree`, operator guides and READMEs in four languages, the page "Agents" of the site in four languages.

## 2026-11-18 — The first launch waits for its port and says what asks for you; the first site needs no JSON

- Problem. Nobody had timed the path of a first user. Measured on a Debian 13 workstation, in a new account without administration rights, from `apt install` to the first `observe` of a local page (published package 0.0.2, its module replaced by the code of the tree, Google Chrome 158 on a virtual screen with a window manager, two passes of each state): `apt` 50.7 s with two lines of output, the report 0.9 s, the trial volume 2.3 s, then `browser` returned `Navigateur lancé` in 0.9 s while the first window of Google Chrome (its terms of use) kept the debugging port closed, 60 s without an answer measured; `status` told the model that the browser `doit être lancé` with its flags, and nothing told the operator that a window was waiting. Once the window was accepted, the first site was refused (`strict`, no site) and admitting it meant editing `profile.json` (four gestures; a missing comma makes the whole profile invalid). The first page of the new profile then took 17 s to load through the server (25.3 s in the browser alone, the next pages 0.2 to 0.4 s). Machine time of the path after `apt`: 26.0 s, sixteen gestures.
- Cause of the slow first page, measured on a local page: the browser waits for a secrets service on the session bus (`org.freedesktop.secrets`) that does not answer before its first access to the key store. Chrome 158 and Chromium 156: 25.3 s without a flag, 0.6 s and 1.1 s with `--password-store=basic`, 0.6 s with no session bus. The same symptom was the "15 to 26 s of a fresh Chromium" measured on the Raspberry Pi 4.
- Decision (three). `setup browser` waits for the port (10 s, 40 s on a new Google Chrome profile), says before it waits what a new Chrome profile opens (the terms-of-use window, then a welcome window whose two boxes are ticked) and that the server never accepts for the operator, says when the port answers or why it may not, and ends on the two steps that remain; the model-side `browser_unreachable` says the same cause. `setup allow ADDRESS` writes one exact origin in `allowed_origins` through the one writer of that list (`operator_profile.add_allowed_origin`, which now says whether it added), asks for a terminal like `create`, and the refusals of a site that is not admitted name the command. `setup browser` starts the browser with `--password-store=basic`. Written with their reason, their check and what was set aside (`--no-first-run`, `discovery` by default) in the specification of the encrypted directory.
- Control. `tests/test_setup.py` (twenty new tests, twenty-seven cases, seen failing before the code: the wait with its two delays, the first-start message before the wait, the cause when the port stays closed, no wait when it already answers, the two remaining steps, the flag, `allow` (added, reduced to its origin, not written twice, a terminal required, eight refused forms, one address, no profile, the policy untouched) and its usage line, the terminal line of the report, a real process that opens its port late for the real wait; four planted defects, each caught), `tests/test_origin_policy.py` and `tests/test_browser_stopped.py` (the messages), `tests/test_invariants.py` and `tests/test_operator_profile.py` (the one writer of the list now includes the command the operator types). After the change, same account and conditions, two passes: 11.2 s of machine time, thirteen gestures, first page 1.3 s.
- Documented. Operator guides, READMEs and manual pages in four languages (the new paragraph of the first launch, the command, the flag, the refusals, the slow first page of the known limits), the three pages of the site that describe the first launch in four languages, the guide of the model (two rules), the package notice (the duration of the two slow steps).

## 2026-11-18 — A file reaches the entry of a menu, and three presses the guard refused wrongly now pass

- Problem. `upload_file` did not attach a file to Qwen (the visible "+" serves a hidden field that does not feed the input area, the entry "Upload attachment" of the menu is a `menuitem` and was refused `unsupported_element`) and needed two calls on Grok. Measured on eight sites with the four files of the deposit (document, image, video, text), nothing published, no message sent.
- Decision (PER-86). The roles admitted for a control that opens the file chooser are `button`, `link`, `menuitem` and `option`; a file that went through a hidden field no longer reads as done: the notice says that the server does not see whether the page attached it, and what to do when no attachment shows. A send whose choice of file makes the page write to a site outside the list opens the decision window with the file name, size and digest (it raised a `ValueError` for lack of these fields; seen with the token count of AI Studio towards `content.googleapis.com`).
- Decision (PRM-52). The identity guard of a press holds a press as arrived when it saw `pointerdown` reach the observed control (Perplexity replaces the entry at the press, `:active` was false on a detached node), and its reference name is, besides the observed name, the DOM sources read at arming (the Instagram link "New post" takes its name from the `<title>` of an `svg` while a zero-size "Create" stays in the DOM). One constant script added, no protocol method.
- Control. `tests/test_write_choose_attach_integration.py` (two tests), `tests/test_upload_unlisted_write_integration.py`, `tests/test_press_detached_integration.py` (two tests), each seen failing before the code; `tests/test_click_swap_integration.py` and `tests/test_cdp.py` hold. Measured: Qwen, Grok, AI Studio, ChatGPT, Mistral (four files; the video is refused by Mistral itself), Perplexity (three files, then the limit of the free plan), Facebook (photo and video in the composer), Instagram (image, then a VP9 video: the browser of the workstation does not read H.264, and the site says so), AllSys (text, image, PDF; the video is over its 2 MB).
- Documented. Guide of the model, the description of `upload_file`, the operator guides in four languages.

## 2026-11-18 — The end of the installation says the way to the normal level, and the report says the level

- Problem. A user who has just installed the package did not see that a normal level exists: the closing message named only `mcp-server-diwall-browser-setup`, in English, and the report of that command said nothing of the level. Measured on a Debian 13 workstation (KDE on X11): under `sudo apt install` the closing script runs as root with no display, no session bus and no `XDG_RUNTIME_DIR`, `LANG` kept and its lines shown; under PackageKit (the daemon of a software store) it runs with `LANG=C.UTF-8` and no `SUDO_USER`, and its lines reach neither the output of `pkcon` nor the journal (0 lines out of 36 and 0). The menu entry of the package is found by a new process (GIO, `kbuildsycoca6`) right after the install, and the running Plasma session rebuilt its cache during it.
- Decision. The closing script only says, and opens nothing: a message in four languages (`LC_ALL`, then `LC_MESSAGES`, then `LANG`; English otherwise) names the menu entry and `mcp-server-diwall-browser-setup normal`, then the trial command; the same text serves the `.deb`, the `.rpm` and the Arch package. The menu entry, already shipped, is the channel of a user who installs through a store. `mcp-server-diwall-browser-setup check` adds a state line, "niveau du poste", and a `level` key to its JSON: without the account `diwall-mcp` it gives the command and the menu entry, with it it sends to `isolation`. The server says nothing of the level.
- Control. `tests/test_setup.py` (five tests and the one that ties the menu entry named by the report to the `Name[fr]` of the `.desktop` file, seen failing before the code); `scripts/paquet/verifier-message-installation.sh` (the block of the message played under `sh` in seven environments, five planted defects caught, nothing opened).
- Documented. Operator guides, READMEs and manual pages in four languages, the pages `guides/install` and `guides/choose-your-level` of the site, and `NIVEAUX_ISOLATION.md`, section 9.15.

## 2026-11-18 — The identity guard compares the exact observed name again

- Problem. The browser suite played on the workshop machine after the press-arrival change of the same day found `test_a_page_changing_the_name_every_two_milliseconds_never_receives_the_click_on_the_wrong_name` failing: 82 to 88 clicks out of about 300 reached the transfer button of a page that renames its button every 2 ms. The same test passed at the code of the session before (0 clicks, `a906699`) and failed at the code that added a reference name made of the DOM sources read at arming (`b3dd729`). Cause, measured on that local page: the page starts flipping when the pointer moves, so the sources read at arming are those of whichever name is shown at that moment; when it is the wrong one, the guard takes it as the reference and lets that name through. No reading of the DOM alone tells a legitimate hidden text from a suffix the page adds; only the comparison with the name verified by the accessibility tree is exact.
- Decision (PRM-52, rewritten). The guard compares the exact observed name again (a source equal to it), nothing else; the press that reached the observed control (`identity_guard_received`) stays. The sources of the name (`content`) no longer read what the browser does not render in a name (`hidden`, `display: none`, `visibility: hidden`, `aria-hidden`), which is what made the link of the previous change refuse: its hidden "Create" text. A control whose accessible name is written in no text the guard reads stays refused (`element_stale`, cause `target_changed`) instead of being let through by an inexact comparison. Two ways of letting such a control through were tried and withdrawn the same day: the DOM texts read at arming as a second reference (a page that renames the button every 2 ms between the verification and the arming gets its wrong name taken as the reference), then the same texts taken as a reference only after the browser said the observed name again and a mutation observer saw nothing change under the control (it still refuses the real case, and a rename made by a style sheet alone, with no text and no attribute changed, passes: `:hover`, `:active` or a `::before` content). The real case, measured on the operator's browser with the code of the tree: the navigation link "New post" of Instagram is named "New post" by the observation and by the browser before the pointer reaches it, and "New post Create" once the pointer is on it (its label is zero-size until then): the click is refused with `target_changed`, and the operator clicks it himself.
- Control. `tests/test_click_target_changed_integration.py` (the test above, now at 0 clicks on the transfer), `tests/test_press_detached_integration.py` (the link with a hidden part and the entry replaced at the press), `tests/test_click_swap_integration.py`, `tests/test_enter_on_a_link_integration.py`, the whole browser suite on the workshop machine.

## 2026-11-18 — A volume made on a processor without AES uses XChaCha20-Poly1305

- Problem. `gocryptfs` tells the operator, when it creates a volume on a Raspberry Pi 4, that the processor has no AES acceleration and suggests `-xchacha`; the setup assistant never used it. Whether that mattered for this server's use of the volume was not measured.
- Measure (Raspberry Pi 4 Model B, volume in memory, three runs per setting, medians): 200 MiB written at 59.5 MB/s by default and 104 MB/s with `-xchacha`, read at 66.9 and 135 MB/s; 4000 small files (106 MB, a browser profile) written in 6.7 and 5.0 seconds and read back cold in 4.4 and 3.0; processor time of `gocryptfs` for the same work, 21 and 12 seconds. Opening the Chromium profile in the volume took 0.6 s by default, 0.7 s with `-xchacha`, 0.6 s in a plain directory: no difference there. With AES instructions (a PC), the default is at least as fast (read 1.5 to 1.8 GB/s against 1.3 to 1.5).
- Decision. `create` (durable volume and temporary session) adds `-xchacha` to `gocryptfs -init` when `/proc/cpuinfo` has a `flags` or `Features` line without `aes`, and says so before it asks for the password; otherwise the defaults stay. The decision is made in one place, `setup._gocryptfs_init`, with `_cpu_lacks_aes`. A volume that already exists is not changed.
- Control. `tests/test_setup.py` (six tests, four failing before the code: the option on a processor without `aes`, in the durable volume and in the temporary session, with one core lacking it among cores that have it, and with a flag that only contains `aes` in its name; the defaults with `aes`, without a flag line and without the file); the real command on the Raspberry Pi 4 writes `XChaCha20Poly1305` in `FeatureFlags`.
- Sisters searched. `grep` for `gocryptfs` with `-init` in the code, the scripts and the guides: the two calls of `setup.py` go through the new function; the test fixture and the smoke test create their own volumes with `-scryptn 10` and need no cipher choice.

## 2026-11-18 — The slow first page of a fresh Chromium is the secrets service, not the network, on the Raspberry Pi 4 too

- Problem. A first run of the suite on the Raspberry Pi 4 had three tests fail on a first page that took 15 to 26 seconds; it had been put on the network of the machine because the same tests passed in a namespace without network.
- Measure (Chromium 156 on a virtual screen, nine to fifteen launches per setting): with the session bus and without the option, 25.2 to 25.8 seconds, whether the bus is the account's, a new one or the account's with the network cut off; with `--password-store=basic`, 0.8 to 1.6 seconds in fifteen launches; without a session bus and without the option, 0.8 to 1.3 seconds in six launches. The namespace of the earlier run had no session bus.
- Decision. No change of code: `browser` already starts the browser with `--password-store=basic`. The guide (section 12) says the cause and the figures; the README no longer says that the network is the cause.

## 2026-11-18 — The confirmation window answered on a virtual X11 screen and on a Wayland screen without a monitor

- Measure. The server of the working tree, a visible Chromium and the real `zenity`, on the Raspberry Pi 4, once under Xvfb with `openbox` (`xdotool`) and once under `labwc` with the headless backend, Chromium in `--ozone-platform=wayland`, `zenity` in native Wayland (`wtype`, taken from its package without installing it). Three answers each: `Oui` gave `ok` and one POST received by the page, `Non` gave `confirmation_denied` and `Plus tard` gave `confirmation_cancelled`, no POST; no window left; 0 failures in 2 × 3 scenarios.
- Limit written (guide, section 12). The keys came from a program; a person's own answer on the screen of the Raspberry Pi has not been observed, and no Raspberry Pi 5 was tried.

## 2026-11-18 — The key follows the focus by one round trip instead of three

- Problem. The complete suite on a Raspberry Pi 4 failed `test_enter_on_a_link_follows_it_every_time[redrawn-20]` in five passes out of six, and never on an x86-64 machine: the link that the page redraws 20 ms after it takes the focus was replaced before the key (`element_obscured`, the input guard refusing a key that no longer aimed at the checked element).
- Measure (page `library-route.html`, twenty Enter keys per redraw delay, from the start of the focus to the sending of the key): median 18 to 19 ms, 12 to 32 ms, because checking the focus took three waits one after the other (`DOM.focus`, `active_element`, `contains`, 6 ms each on that processor); with a redraw at 20 ms, 15 links out of 20 followed; at 40, 60 and 100 ms, 20 out of 20.
- Decision (PRM-53, SEC-95). `DOM.focus` and a new constant internal script, `focus_inside`, leave one behind the other without waiting, and the key leaves on the answer of the second: one wait between the focus and the key. `_focus_into` is the single place for Enter and for `fill`; with a text selection first (`fill`) the order stays focus, selection, check. No method is added to the protocol allow-list; the script returns a boolean.
- Control. `tests/test_actions.py` (each call answered after 50 ms: the key reaches the page within two latencies of the focus; 152 ms before the code, failing first), the `fill` call sequence, `tests/test_cdp.py` (the script table); on the Raspberry Pi 4 the gap is 10 ms (7 to 38), the redraw at 20 ms followed 20 out of 20, and the test played six times lost one Enter out of 120 (five passes out of six failed before).
- Limit written. The gap is one round trip to the browser: a page that replaces the link within it still wins the race; the key is refused and the click is the way (guide, "A page that moves the focus").
- Sisters searched. `grep` for `active_element` and `contains`: `focus.py` and `_active_node` read the focused element to find the target of `at_focus`, which needs the element and not a boolean; `_contains` serves the choice of an option. None checks that a focus landed in a target.

## 2026-11-19 — The second audit: thirteen findings corrected, each class closed

- Problem. A second independent audit of the corrected code (Claude Opus 5.5, one pass in a fresh copy) gave seventeen findings, thirteen confirmed at triage and four already covered by a written limit. None reopened a defect the first correction had closed: they were other ways to the same ends (a secret or a key that leaves for a third party, a write that leaves without a window, a text of the page that passes for the server's).
- Measure first (H1, M3). On Google Chrome 158.0.8127.36, with a frame served from another site: `inert` on the owner of the frame does not take the focus from it, nor stop it from asking again; of six ways to hide the owner (`display`, `visibility`, the attribute `hidden`, `content-visibility`, `pointer-events`, `tabindex`), each tried with a frame that calls `focus()` and one that calls `window.focus()`, only `display: none` and `hidden` held, the frame was not loaded again and its scripts did not see the owner.
- Decision (SEC-96). For the time of a text, a password or an Enter key the frame owners of the document are hidden by `display: none !important`, then shown as they were; the focus is given last; the guard counts the keys and the insertions that go through the field, and an input short of that count is refused with `element_obscured`, never answered `ok`. The origin of a credential is read again after the focus.
- Decisions of the triage kept (M1 to M5, B1 to B5, I3, I6). A link called `Payer` that makes a write is decided as a payment; a copy of a secret is redacted by its characters, not by its form (spaces, invisible characters, case, reversed, base64, hexadecimal, rot13), on the text, in shown attributes and in an element that spells it with one letter per child, and the drawings of a document that carries an identifier are masked; the words that lock an action are in four languages; a field that names the recovery of the account asks for the window of a change of secret; the name of a download from a site outside the list is not given; the quotation marks of a text of the page are removed from the window; an origin admitted for the session counts only under `discovery`; the program of the window must belong to `root` in directories that nobody else writes; five whole parameter names are redacted in addresses; a form body whose `query` key holds a mutation is a writing operation; the two tests that read `git ls-files` are skipped outside a git repository.
- Control. New tests, each seen to fail before the code: `tests/test_focus_frame_integration.py`, `tests/test_focus_frame.py`, `tests/test_payment_link_write_integration.py`, `tests/test_secret_forms.py`, `tests/test_secret_echo_forms_integration.py`, `tests/test_gate_vocabulary_languages.py`, `tests/test_autosave_field_integration.py`, `tests/test_download_origin_name.py`, `tests/test_download_unlisted_integration.py`, `tests/test_confirm_page_text.py`, `tests/test_tracked_files.py`, and additions to `tests/test_origin_policy.py`, `tests/test_output.py`, `tests/test_read_over_post.py`, `tests/test_perception.py`, `tests/test_setup.py`.
- Limit written (guide, sections 7 and 12). A frame in a closed shadow root cannot be found from the page: the input goes to it and the answer is a refusal, not `ok`. A field that a site saves by itself and that names nothing of the account is still sent without a window. A label in another language than the four is not locked.
- Sisters searched. Every place that hands an input to the focus goes through one context; the six frame owners are named once in `perception.FRAME_TAGS` and once in the constant script, which a test compares; the registry that holds the forms of a secret has one entry point for the four places that register one; the programs `setup check` reports for the window follow the same search as the server.

## 2026-11-23 — Version 0.0.2: the overall check finds three defects, the suite on a Raspberry Pi 4 as well

- Problem. The overall check of the version replayed the complete suite on three machines (Debian 13: the development workstation without a browser, an x86-64 test workstation with Google Chrome 158.0.8127.36, a Raspberry Pi 4 Model B 8 GB with Chromium 156.0.8078.79). At code `e52411a`: 3857 passed and 1 skipped without a browser, 4763 passed and 3 skipped on the x86-64 test workstation (59 min 59 s), 4760 passed, 3 skipped and 3 failed on the Raspberry Pi (60 min 31 s).
- Measure first. The three failures of the Raspberry Pi reproduce under load: the two tests (the scrolling of `save_page` and the confirmed send) failed 7 times out of 8 passes when three loops kept the processor of the machine busy; the smoke test failed on every pass, `open_tab` returning `browser_unreachable` because the browser started by the script kept the secrets service of the session bus (25 s for the first page).
- Decision. `save_page` waits for the view to stop moving after each scroll (two equal readings of the position, 50 ms apart, 2 s at most) before it reads the document again: on a loaded machine the wheel was answered after the new reading, and two readings no longer had a turn in common (`gap`). The smoke test starts its browser with `--password-store=basic`. Two send tests read the page server after the request has arrived and not at the instant of the click.
- Control. Under the same load on the Raspberry Pi: the `save_page` test passes 6 times out of 6, the file of the send tests 4 times out of 4, the smoke test passes. Commits `abb06ca`, `72d5a0d`, `6bab076`.
- Decision. A `tab` role carried by a `div`, an `i` or a `strong` inside a link whose label does not take the pointer receives the click, like that of a `span`: the check of the replacement nodes no longer requires the `span` tag, it excludes the controls (`a`, `button`, `input`, `select`, `textarea`, `summary`, `option`, `label`). Control: three tests of `tests/test_click_tab_integration.py` failed with `element_obscured` on the code from before, the 19 click tests pass afterwards (x86-64 test workstation, commits `dbd0a86` then `85d1fe5`). This limit is no longer written anywhere.
- Limit written. `opencode mcp list` (OpenCode 2.4.0) returns "No MCP servers configured" even on the operator's real configuration: the connection of OpenCode cannot be measured without a model with this command; the managed service of OpenCode listens on a fixed port that the operator's service already holds.
- Sisters searched. The other tests that read a page server right after a gesture (`grep sent_posts`): `test_gesture_result_integration.py` alone, corrected in both places.

## 2026-11-24 — Version 0.0.2: a test of the upload mechanism raced on Google Chrome 158

- Problem. At the local tag of that day, the complete suite on the x86-64 test workstation (Google Chrome 158.0.8127.88) failed once: `test_a_script_that_reads_a_file_changed_in_size_after_the_post_is_refused_by_the_browser` read `read 3000` instead of `error NotReadableError`. Alone, the test failed 2 times out of 19; on Chromium 156 it passed 6 times out of 6.
- Measure first. Four variants of the same page, 40 passes each on Chrome 158: the file changed at once after the post, 38 refusals and 2 reads of the new content; the size read before the change (it answers 1000), 40 refusals; the size read after the change (it answers 3000), 40 refusals; the change written 0.5 s after the post, 40 refusals. The browser takes its view of the file a few instants after `DOM.setFileInputFiles` returns; a change written before that is read as it is. No product code is involved: `upload_file` checks the file itself (hash, size) and the deposit is writable by nobody else.
- Decision. The test reads the size of the file before it changes it, which has the view taken, and waits for the answer of the page instead of sleeping 0.5 s. Control: 40 passes out of 40 on Chrome 158 (`testeurs-decouverte/campagnes-execution/d6-2026-11-24/`).
- Sisters searched. `test_the_browser_reads_the_file_when_the_form_is_sent_and_not_when_it_is_posted` changes the file at once too and asserts the new content, which the form takes whatever the view: it is replayed 40 times with the first one.

## 2026-11-25 — Version 0.0.2: the window and the permission setting in five languages

- Problem. A German operator read the confirmation window in French: its sentences were written in `confirm.py` and `permissions.py`, and the language of the machine changed nothing.
- Measure first. 710 French sentences in 24 modules (`scripts/relever-phrases-operateur.py`): 52 in `confirm.py`, 39 of them the window, 19 in `permissions.py`; the others are the refusals and the assistant. Real `kdialog` 25.04 and `zenity` windows opened in the five languages on an X screen and, for `zenity`, on a Wayland screen without a monitor, captured and read: 45 windows out of 45 answered as expected.
- Decision. One catalogue, `i18n/`, one file per language, every sentence under a key with its `{fields}`; the language is the `language` key of the profile, else the first of `LC_ALL`, `LC_MESSAGES` and `LANG`, else English, and every `zh*` locale gives Chinese; without a font that draws Chinese the window is said in English. Only `confirm.py` reads the environment and starts a program (the invariants test says so): the choice of the language and the search for a font live there, `i18n` reads and starts nothing. A name written by the page loses the quotation marks of every language (Chinese, Japanese, full-width) and is bounded by its displayed width, not by its length.
- Measured. `kdialog` ignores `--ok-label` and `--cancel-label` on its list; its `LANGUAGE` variable chooses the language of its two buttons, which the server sets for the window. A `zenity` permission window without a width is cut again by the toolkit and taller than an 800-pixel screen; it gets `--width=680`. A service unit receives `LANG` from the system, not the language of the operator's session; without it the server says English.
- Control. `tests/test_i18n.py`, `tests/test_confirm_languages.py` and `tests/test_language_server.py` seen failing before the code; ten planted defects each caught.
- Sisters searched. The alert program of the profile gets four variables and no sentence: nothing to translate. The refusals returned to the model and the assistant are still French until their own pass; `setup.py` passes the French language to `permissions.py` meanwhile.

## 2026-11-25 — Version 0.0.2: the refusals, the assistant and the installation in five languages

- Problem. The window spoke the operator's language, but a refusal returned in `server.error`, the lines of `setup check`, the questions of `setup permissions`, the help of `credential-create` and the end-of-installation message of the packages were still French or English only.
- Measure first. 658 French sentences in 22 modules outside the catalogue (`tests/test_operator_phrases.py` failed on them before the code), then three more without an accent or a common word (`erreur interne du serveur`, `erreur inconnue`, `basculer sur`, the last one a search word) once the control looked for French function words too; the English message of `credential_ref` had escaped the first control, which a second one (no `ToolError` or `Refused` carries its message written in full) caught.
- Decision. Every sentence moves to the catalogue `i18n/`, under a key with its fields; the code says it with `i18n.say(key, **fields)`, in the language that the server sets once per tool call (the `language` key of the profile, else the locale of the process) and the assistant once per command. `normal_texts.py` is gone: its 72 sentences are in the catalogue under `normal_…` with the Chinese added. A sentence is never said when a module is imported (`tests/test_operator_phrases.py::test_no_sentence_is_said_when_a_module_is_imported`): the language is not known yet. `normal` runs the account of the server with `LC_MESSAGES` set to the operator's language and writes it into that account's profile by the new command `setup language CODE`, because the server of the reserved account has no locale. The word typed to confirm is the one of the language shown (`oui`, `yes`, `ja`, `sí`, `是`; `supprimer`, `delete`, `löschen`, `borrar`, `删除`). The label that the image draws over a frame is the English `frame not shown to the model` in every language: a font that draws it exists everywhere, a Chinese one does not.
- Not translated, on purpose. The error codes, the JSON keys, the journal, the guide of the model, the lines `created:` and `error:` of the credential commands (a program reads them) and what `gocryptfs` prints (a third-party program).
- Control. `tests/test_operator_phrases.py` (three controls and their planted defects), `tests/test_language_errors.py` (27 tests: the refusals of the server in the five languages, through the server), `tests/test_language_setup.py` (36 tests: the assistant in the five languages); the end-to-end replay on a separate test workstation plays the first launch and three refusals in each language through the commands a user types.
- Sisters searched. Module-level constants and default arguments that held a sentence (`FIRST_START_NOTICE`, `_require_terminal`) were found by the import control; `KEYBOARD_ROUTE`, `LAYER_NOT_IN_TREE_NOTICE` and the marks of a saved page became calls. The guides, the manual pages and the architecture are updated by `scripts/edit_guides_k2.py` and `scripts/edit_man_k2.py`: the quoted messages are the English ones in the four languages, as the window words were.

## 2026-11-25 — Version 0.0.2: the server made for a client that runs code over the tools

- Problem. A client may let the model write code that chains the tool calls. A result came as text only, nothing described it, and the guarantees had only been tried one call at a time.
- Measure first. With the same code under a client: three identical clicks sent three times, two clicks in one tab both ran. By the tests written before the code (23 failing): the lock of one gesture per tab was recreated at every call and held nothing through the server; two windows could be open at once; a call cancelled during the window of a held write failed one write and let the others leave when the suspension was lifted; a read of the browser swallowed the cancellation and the abandoned gesture went on to its end; an unknown tool or a failure outside the tool body answered without the envelope, with the text of the exception. The published version 0.0.2 holds none of the write guard, so none of this.
- Decision. Every result comes as text and as `structuredContent`, with an output schema per tool, kept short because one client shows it to the model (the first form, 51 KB, left no tool in its catalogue). What holds between calls lives in the browser session; one window at a time; each call runs in its own task, cancelled once, so that its cleanup goes to the end, and nothing that acts leaves for an abandoned call; a click or a key that sent something, or was a send, payment, deletion or secret change, or did not finish, is not made again on that element before an observation (`gesture_already_executed`). A click that sends nothing is made again freely, as before.
- Found on the way, older than this change: the script that lifts the click guard waited up to 30 seconds when the click had started the navigation of a form that the server held, because the page cannot answer until the decision (measured on the test bench, one run in a few). It no longer delays the decision.
- Control. `tests/test_code_mode_results.py`, `tests/test_code_mode_guarantees.py`; every result of the whole suite is validated against the schema of its tool (`tests/conftest.py`); a scripted client on the pages of the test bench, hostile pages included, with the real browser.
- Limits. The code sandbox of a client may have a network of its own that the server never sees; a write that a page makes after the gesture is outside its window.


## 2026-11-26 — Version 0.0.2: two tests that measured the machine as much as the guard

- Problem. On a loaded Raspberry Pi 4 two browser tests could fail while the guard held: a list renamed every 2 ms received only 8 choices under its right name in 300 draws, where the test asked 10; Enter on a link that the page redraws 20 ms after the focus lost the race once in 20.
- Measure first. Reproduced at will by a plugin that imposes on every call what load imposes now and then (the key leaves 40 ms later; the list holds its right name at one choice in forty): both old tests failed, on the Debian machine and on the Raspberry Pi 4, and no choice was ever made under the wrong name.
- Decision. The events of the page now happen at a chosen instant of the gesture. The redraw is owed from the focus and played once the key or the click has acted; for the link, the test records that the check of the focus leaves before the answer of the focus and that nothing else precedes the key, which is what decides the race on any machine. The tests that draw at random keep their floor of ten gestures that arrive and their zero on the wrong name, and draw until the floor is reached, 3000 draws at most. No threshold is lower.
- Control. New tests: a list renamed after every check of the server receives no choice; a link redrawn before the key arrives is refused and nothing is followed. Each guard was broken on purpose in a copy and seen to fail its test: the name no longer read at the choice, the check sent after the answer of the focus, one more call before the key, the input guard cut.

## 2026-11-26 — Version 0.0.2: Chinese labels the gate and the field detector did not read

- Problem. The documentation was to say that the locking words cover five languages. Chinese was read for some labels only: "提交订单" (submit order), "确认订单" (confirm order), "结账" (checkout), "退订" (unsubscribe) or "授权" (authorize) opened no window, and a text field named "卡号" (card number), "验证码" (verification code) or "密码" without the password type was neither masked nor refused to a plain text, since the field detector split names into Latin letters only.
- Measure first. The Chinese equivalents of the labels tested in the four other languages, added to the test before any change: 51 failed. Twenty Chinese field names: 60 failures over `name`, `aria-label` and `placeholder`.
- Decision. The Chinese vocabulary of `gate.py` covers, simplified and traditional, what the other languages cover. `sensitive_field.py` looks for Chinese expressions as substrings of the name with its spaces removed, card numbers marked as card fields. The lists lean towards locking, as the others do; "撤销" (undo), "注销" (sign out) and "订购记录" (order history) stay free, each with its test.
- Control. `tests/test_gate_vocabulary_languages.py`, `tests/test_sensitive_field.py`; the suite without a browser.
- Limits. A label in a sixth language is not locked; the Chinese lists were read by no native speaker; a page that names a field only by an image or by text outside the field escapes both.
- Documentation. The Chinese README (`docs/zh-CN/`); the other READMEs say the languages of the messages and the client that runs code over the tools; guides and architectures say five languages.
- Review of the Chinese. Gemini 4 Hydrogen (AI Studio) read the Chinese README, the website pages and the whole catalogue and made 22 remarks, each checked against the English: one sentence said the opposite of the guard (a request sent before the adoption of a window was said not "recorded" instead of not held), the usage text named the French option, and the secret change was called a key change, which narrowed it. Terms are now the same everywhere (操作者, 您, 列表, 正常, 机密变更). No native speaker read the Chinese.
- Found by replaying the isolation levels in each language. In English, German and Spanish, `normal` told its reader to ignore the lines `Étape suivante`, French, while the assistant prints them in the reader's language: each catalogue now quotes its own label, with its test. The messages of the package scripts (progress, rebuild, failures of `pip`, removal) were English in every language; they follow the locale, as the closing message does.

## 2026-11-26 — Version 0.0.2: simplified Chinese is a full language

- Problem. Chinese had the product messages and the README only: no operator guide, no architecture, no man page, no PDF manual, three pages of the website.
- Decision. Simplified Chinese carries every surface of the four other languages: guide, architecture, man page, manual and the whole website. The README no longer states a narrower scope. The Chinese guides are installed with the package under `zh-CN/`, the man page under `zh_CN`.
- Found while translating. The isolation paragraph of the four guides quoted the verdicts and the levels in French or as code, and the paragraph of `normal` listed four languages with French as the fallback: both now say what the program prints in the language of the page.
- Control. `scripts/parite_guides.py`: eight translated guides, 0 difference; its trial plants a forbidden word and an English comma in Chinese text and sees both caught. The outputs of the Chinese page of the isolation levels were replayed on a workstation in the Chinese locale.
- Limits. No native speaker read the new Chinese pages.

## 2026-11-27 — Version 0.0.2: the work keeps this number, package revision 2

- Decision. What follows the `0.0.2-1` packages ships as version 0.0.2, not as a new version. The packages built from it carry revision `0.0.2-2`, so that `apt` replaces an installed `0.0.2-1`.
- Consequence. The code, the guides and the changelog of the packages say 0.0.2; the build scripts read the revision from the changelog instead of writing `-1`.


## 2026-11-27 — Review before the packages, demonstration in five languages

- Found by the review. A Chinese field name cut by an invisible sign or a punctuation mark escaped the mask, while the confirmation lock read it. An observation started while a payment was still running let a client that runs code click the same button a second time. The program that lists the fonts was looked up along the `PATH` without the trust check that the window programs have.
- Decision. The Chinese names of sensitive fields are compared on the folded text reduced to letters and digits, as the lock does. An observation started while a gesture of the tab runs releases nothing. The font list program is taken only from a trusted directory; without one the window speaks English instead of Chinese.
- Control. `tests/test_sensitive_field.py`, `tests/test_code_mode_guarantees.py` (the second click of a payment was made on the code from before), `tests/test_confirm_languages.py`; each seen failing before the change.
- Demonstration. A film of 34 seconds in each of the five languages, taken with the real confirmation window left ten minutes without an answer: the page received nothing, and Enter picked the default answer, Later. The films replace those of the former window.
- READMEs. The version, licence and platform badges are back: the test of the tracked files lets through the address of static badges of `img.shields.io` and no other path of that host.

## 2026-11-28 — Version 0.0.2, package revision 3

- Found by hand. A refusal that fell after the gesture had reached the page still said that nothing was executed. Without the acknowledgement of a permission setting, a refusal and `status` named the manual mode when a closing mode decided. The notice of changed permission rules listed every rule that a change shifted.
- Found by the review of those corrections. When the audit journal could not be written after a gesture had reached the page, the refusal and the guide given to the model said that nothing had reached it.
- Decision. Each of these messages says what really happened. The packages carry revision `0.0.2-3`; the version stays 0.0.2.
- Control. `tests/test_refusal_after_gesture.py`, `tests/test_refusal_names_the_mode.py`, `tests/test_profile_rule_order.py`, each seen failing before its change.

## 2026-12-22 — A page with an empty tree, and what an observation costs

- Found in use. An application that gives its `body` no height and `overflow: hidden` returned an empty tree. A long page took much of the model's context, and the same control, the same draft and the same notice came back several times.
- Decision. The `overflow` that the browser applies to the window no longer hides anything. A container with no role and no name that repeats one named control has no mark; a long draft is given once, with its length; the background tab notice is given whole once per tab; `observe` takes `role`; the guide says what to ask for. No ceiling is added.
- Measured. Twenty public pages, recorded once and rebuilt by both codes: no named control lost. On a real client, an image is about 1500 tokens, `contains` brings an observation of 13000 to 19000 tokens down to 3000 to 4600, `role` to about 1900.
- Control. `tests/test_empty_body_integration.py`, `tests/test_observe_cost_integration.py`, `tests/test_perception.py`, `tests/test_guide.py`, each defect seen failing before its change.

## 2026-12-22 — What the site answered to a send

- Found in use. A click in `dont_ask` answered `not_sent`, and a reload of the page showed that the effect had happened. The two writes seen had failed; what followed was not watched.
- Measured. `interceptResponse` on `Fetch.continueRequest`, set on a released write only, gives 200, 302, 403, 500 and a cut connection (`responseErrorReason`), with no new protocol method. A request that a service worker sends is not paused by the `Fetch` domain of the page; on the worker target it is, but not when the worker has just been started.
- Decision. Each released write of `write_detail` carries its status code or `network_error`; `server.answer` sums them up. `not_sent` is said only when every failed write was a form submission, no service worker holds the page and every frame was held; otherwise `unknown`.
- Control. `tests/test_site_answer_integration.py` (fourteen of fifteen seen failing before the code), `tests/test_site_answer.py`, `tests/test_write_guard.py`, `tests/test_gesture_result.py`, `tests/test_journal.py`. Median of thirty clicks on the local page, before and after: 589 and 592 ms without a send, 607 and 614 ms with a `fetch`, 669 and 677 ms with a form.

## 2026-12-23 — Where a page can send, and what the server says of it

- Found. A form reached another site through a button, a base address, a backslash or a tab that the server read as the page's own site; a form sent to a new window left before any decision; a redirection that keeps the method carried a write to a site that no one had accepted; a form could change while the window was open. A WebSocket and a shared worker sent while `effect` said `none_seen`.
- Measured, Google Chrome 159.0.8154.112. A content policy added to a document by a `meta` element, then removed, still holds `form-action` for a new window and `connect-src` for a new WebSocket. A new window cannot be held before its first request. The session of a shared worker cannot suspend its requests, but `Network.setBlockedURLs` with patterns stops them, and a browser-level attachment takes the worker before its first line; that blocking does not stop a WebSocket. The history of a new window says `form_submit` only for a form that posts.
- Decision. The browser says where a form sends, through the accessors of its own prototypes. A credential needs a page with no WebSocket to another site; its document gets the policy, and the shared workers of the site are confined. `Network.enable` stays set on the tabs of the server: it is the only way to know the open WebSockets; no header and no content of it is read. What cannot be held is said `unknown` and written in the limits.
- Set aside. Cutting every WebSocket in `read_only`: an open one cannot be cut, and the promise would be half kept. Cutting WebRTC: it breaks calls. Binding a credential beyond its document: it breaks sites after the login, and a hostile page of the right site can use its own server.
- Control. `tests/test_send_ways_integration.py` (28 of 40 seen failing on the code before), `tests/test_hidden_words_and_labels.py`, `tests/test_read_over_post.py`, `tests/test_download_window.py`, `tests/test_confirm.py`, `tests/test_operator_profile.py`.

## 2026-12-23 — A prompt that turns between the last check and the press

- Found by the complete suite. A field whose prompt turns every second was refused (`element_stale`) once on a busy machine. The refusal was already there before the corrections of the audit: in a loop on a busy machine, both codes refuse it.
- Cause. The guard set in the page compared the name of the field with the one read just before. A prompt that turned between that reading and the press made another name.
- Decision. For a field that its prompt named at the observation, the guard no longer reads the prompt. It still refuses when the tag, the role, the type or the title changes, or when a label appears.
- Control. `tests/test_right_control_integration.py`: a prompt that turns every 2 ms (seen failing on the code before), seven changes under the guard. Ninety-six passes in a loop on four processes, no refusal.

## 2026-12-24 — The limits of a shared worker end with the tab, and a refused limit closes the worker

- Found by reading the code before the release. The shared workers held for a credential stayed held when its tab was closed, in the tabs of the operator too, or while a tab of another site carried a credential. A second credential with fewer sites did not narrow a worker already held. When the browser refused the limit, the worker kept its access without a word.
- Found too. A download of the operator that was cancelled, too large or not settled was still told to the model. After an abandoned `hand_over`, or one whose window could not open, `status` said that a request was waiting.
- Decision. The limits of a worker are worked out again from the documents still open; a worker the browser does not limit is closed.
- Control. `tests/test_shared_workers.py` (5 seen failing on the code before), `tests/test_download_window.py` (3 seen failing), `tests/test_hand_over.py` (2 seen failing); `tests/test_send_ways_integration.py`, 40 passed on Google Chrome 159.0.8154.112.

## 2026-12-24 — Nine defects of the code review before the release

- Found by a review of the changes since `v0.0.3`; each one has a test seen failing on the code before (`365f668`).
- A secret. A sensitive editable area inside `pre` or `code` was written in clear by `save_page`. A token in a fragment placed before a question mark, alone in a fragment, or in an address encoded twice, was not redacted.
- A destination. For Enter, the window named the action of the form, not the site its default button sends to. It names the site the browser really sends to, a new window included.
- Refused for nothing. A help text that speaks of a password closed an e-mail, address or date field. A security code said received by message made a payment page. A clickable card with its own text beside its button had no mark.
- A download. One started by a frame of the page, or by a window the server had not taken yet, was held for the operator's. Limit measured, written in the guide: a frame inside a frame of another site is not announced between two gestures, its file is kept without being told.
- A saved page. A line that changes in place (a timer) was written once per reading. A container that opens at its end (`column-reverse`) was not read from its start.
- Control. `tests/test_send_ways_integration.py`, `tests/test_download_owner_integration.py`, `tests/test_save_page.py`, `tests/test_save_page_complete_integration.py`, `tests/test_hidden_words_and_labels.py`, `tests/test_perception.py`. The two groups written again after their first failure were played again on the code before: the two tests of the default button and four tests of the downloads fail there, the two that hold on both codes are the nested frame of another site and the tab of the operator.
- The test of the window a page opens showed nothing at first: the server had taken the window before the download began. It now holds the taking until the download starts, and fails on the code before.
- Suites at the code `6ba1f3f`, Debian 13, Python 3.12.11, Google Chrome 159.0.8154.112: 5056 passed, 1 skipped, 1057 deselected in 846.80s (0:14:06) (without a browser); 6113 passed, 1 skipped in 2472.91s (0:41:12) (complete).
