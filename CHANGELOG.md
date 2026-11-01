# Changelog

Generated from the changelog of the packages. Do not edit by hand.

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

