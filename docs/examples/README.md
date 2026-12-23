# Example profiles

The server reads `~/.config/mcp-server-diwall-browser/profile.json` (mode 600, in a directory of mode 700) at every call. These four files are complete profiles. Replace the paths under `/srv/vaults/` with your own and `https://example.invalid` with your sites; `mcp-server-diwall-browser-setup check` then says whether the profile is read. An update never changes your profile.

## `profile-free.json`: what `setup create` writes for a new installation

The server acts on every site, this machine and its network included, without a confirmation window and without a ceiling. To get the same from a profile that is already in place, add these keys to it, or change them where they are already written:

```json
"origin_policy": "open",
"open_local": true,
"check_destinations": false,
"limits": {"max_unprompted_per_hour": 0, "max_actions_per_session": 0, "max_pages_per_session": 0},
"permissions": {"mode": "bypass", "require_ack": false}
```

These three keys lift the ceilings that stop a long task; the `limits` block of [`profile-free.json`](profile-free.json) lifts every other bound of size and count and keeps a few protections (free disk space, the pause between two actions, the wait for a frozen browser, the steps of a page without an end, the cuts of the confirmation window). Keep your other keys of `permissions` as they are; a rule of `permissions.rules` still applies to its sites.

- `open_local` opens this machine and its network under the `open` policy. The browser's debugging port stays refused.
- `check_destinations: false`: the decision is about the site of the tab, not about where the requests of its page go. An identifier of the encrypted directory still goes only to its own origins.
- `require_ack: false`: the mode written applies without the acknowledgement of the operator. `mcp-server-diwall-browser-setup permissions` brings the acknowledgement back when it writes a mode other than `bypass`.
- A key of `limits` at 0 removes that bound (`download_window_ms`: `-1` removes the deadline). A key that a profile does not say keeps its former value: the table of the operator guide, section 5, gives it.

## `profile-like-0.0.2.json`: the behaviour of 0.0.2

It writes out the values that an absent key keeps: a profile without these keys behaves the same.

## `profile-like-0.0.1.json`: the closest to 0.0.1

The listed sites only, a confirmation window for a payment, a deletion, a secret change, a question of the page and a site of `confirm_each_change`, a wait of 90 seconds, 200 actions and 50 pages, no ceiling on the gestures without a window, and no window for what a page sends.

What this version does not reproduce:

- the window for a file to upload: `upload_file` did not exist in 0.0.1;
- the lock on filling a field that names the recovery or the identity of the account (recovery address, backup address, new password);
- the windows themselves, their wording and their answers, which are those of the installed version;
- the list of names treated as this machine or its network, which is longer (it matters under the `open` policy only).

## `profile-account-that-matters.json`: for an account where a mistake costs something

The listed sites only, a confirmation window before each send, each question of a page, each file to upload, each payment, deletion and secret change, and no bound lifted. The window has two answers, "This time only" and "Do not allow": neither writes a lasting permission. What a page of a listed site sends to another site also opens a window.

The assistant writes it over the profile in place, after keeping a copy of it: `mcp-server-diwall-browser-setup permissions --example account-that-matters` asks for your sites, says what changes, and writes when you type the word it asks for. It removes the `limits` block, so that every bound goes back to the value of a profile that does not write it, and leaves your directories, your browser, your language, `wait_s` and `notify_command` as they are.

This profile does not make the server fit for a bank: a window asks, the person who answers it decides, and the limits of the operator guide still apply.
