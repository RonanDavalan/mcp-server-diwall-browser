# Security Policy

mcp-server-diwall-browser acts in a browser where its operator is signed in, and handles
credentials kept in an encrypted directory. A vulnerability here has a real cost for whoever runs
it: this policy exists so that it is reported before it is exploited.

## Supported versions

Only the latest published release is supported. A fix lands in the next release, not as a backport
to an older tag.

## Reporting a vulnerability

**Do not open a public GitHub issue.** A public issue discloses the vulnerability before a fix
exists, exposing everyone who runs the server.

Report privately through GitHub Security Advisories:
<https://github.com/RonanDavalan/mcp-server-diwall-browser/security/advisories/new>

If that path is unavailable to you, open a regular issue that asks for another private contact,
without any detail of the vulnerability.

What counts as a vulnerability here includes a page whose content makes the server act, a secret
that reaches a tool result, a log or a capture, a way around the list of allowed sites or around a confirmation window that the profile asks for, a gesture or a reading made in a tab handed to the operator, something of a site's answer other than its status code that reaches the model or the journal, and a debugging port that the
server accepts although it is reachable beyond the loopback interface.

## What to expect

- An acknowledgement within **72 hours**.
- A coordinated disclosure made in good faith is never met with legal action.
- A fix ships as a normal release once checked. The report stays private until then, and you are
  credited in the release notes if you wish.

## What the safeguards promise

From version 0.0.3 a new installation is free: every site, no confirmation window, no ceiling. A model that acts without asking under those settings is not a vulnerability; getting around a list, a window or a ceiling that the profile sets is one. A page can carry a text written for the model: to keep a payment or a deletion behind a window, choose `Ask me before acting` in `mcp-server-diwall-browser-setup permissions`, or give the model an account of its own.



- What a page sends by a WebSocket, a shared worker, a service worker, WebRTC or the first request of a window that its script opens is not held by the confirmation window, in any mode, `read_only` included; the result of a gesture says `unknown` when one of the first two or such a window may have sent something. Section 12 of the operator guide says each case.
- A credential is guarded against a page of the right site that sends it elsewhere: its forms, its writes, its WebSockets and its shared workers reach only the origins that the file names, as long as the document lasts. It is not guarded against that site itself when its own scripts are hostile.
- The encrypted directory protects as much as its password does: whoever has the password reads its content, and a weak or reused password protects little.
- The safeguards are those measured on the date of this version, by the tests and measurements this document names. A model more recent than the ones tried can find a way around them that no trial has seen.
- Whoever does not want these safeguards will find other MCP servers that drive a browser without them.

## Scope

This policy covers the code of this repository, `src/mcp_server_diwall_browser/` and its tests. It
does not cover:

- unofficial forks or modified copies;
- versions older than the current release (see "Supported versions");
- the browser, the MCP client, the language model and its provider, or gocryptfs, which are
  separate programs with their own policies;
- a secret that a site writes in the path of an address, which the server shows as written (a limit
  stated in the operator guide, "Known limits");
- the project's website, a separate codebase.
