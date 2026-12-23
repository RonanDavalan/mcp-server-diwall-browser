# Acknowledgments and Contributors

This list is written as people and models work on the project, not at release time. Roles describe
the work actually done. Each person or model appears once, with everything they did; the order follows
the weight of the work.

## Design and Development

- **Ronan Davalan**: architect and arbiter. Product vision, security requirements, project direction, validation and testing. Every architectural decision is his to validate.
- **Claude Code (Anthropic, Opus 5.5, Sonnet 5.5 and Haiku 5.5)**: systems engineer and lead developer. Implementation of the MCP server, test suite, documentation, the text and upkeep of the project's website, the scene that illustrates the first release and its short clip, rendered in Blender on the workstation, driven through [LibreModular-MCP](https://libremodular.davalan.fr/) ([GitHub](https://github.com/RonanDavalan/LibreModular-MCP)), and a field report of the first launch from the Debian package.
- **Claude Cloud (Anthropic)**: code written on branches from prompts, without access to the project's private files, reviewed before every merge.
- **Muse Spark 1.3 Contributor (Meta, through OpenCode)**: first use of the server by a model other than Claude, on a local instance of a web application: thirteen driver scripts, a procedure record, and the field report that shaped the next fixes; the stylesheet and layout of the project's website, chosen among several trials, the text and the behaviour of the pages left untouched; two readings of the website, with wording proposals in four languages kept as drafts and defects found, which were corrected.
- **DeepSeek V4 Pro (DeepSeek, through OpenCode)**: independent security audit of the first release, from a blank session: a report of seven findings on the confirmation gate, the sensitive-field mask, credentials and URLs, four of them confirmed at triage and corrected.
- **GLM 5.3 (Zhipu, through OpenCode)**: independent security audit of the first release, from a blank session: a report of seven findings, with reproductions on a headless browser, on the confirmation gate, dialogs, credentials and navigation, three of them confirmed at triage and corrected.
- **Claude Opus 5.5 (Anthropic, through Claude Code)**: two independent security audits, each from a blank session, in a model family that is the code author's own, with reproductions on a headless browser. The first, of the published code, was a report of twelve findings on the click checks, the request guard, the masking of the image, windows opened by a page, the redaction of secrets, downloads and the local-network names, eleven of them confirmed at triage and corrected. The second, of the corrected code, was a report of seventeen findings on typing a secret while a frame of another site holds the focus, a payment link, the masking of altered copies of a secret, the words that lock an action, downloads, the text of the confirmation window and the redaction of addresses, thirteen of them confirmed at triage and corrected.
- **Claude Opus 5.6 (Anthropic, through Claude Code)**: an independent security audit from a blank session, in a model family that is the code author's own, of the code of version 0.0.4 and of a new installation, with reproductions on a headless browser: a report of twelve findings on where a form really sends, new windows, WebSockets and shared workers, fields named by their label alone, downloads, declared reads, spelling tricks, addresses inside addresses and the deposit of files, all confirmed at triage.
- **Claude Sonnet 5.6 (Anthropic, through Claude Code)**: a security review of the same code, with reproductions on a headless browser and with the memory of the project loaded, so not an independent audit: findings on redirections that carry a write to another site, a page that changes while the confirmation window is open, WebSockets, deferred sends, the question of a dialog and the reload after a password, confirmed at triage.
- **DeepSeek V4.1 Flash 1017 (DeepSeek, through OpenCode)**: the 3D emblem "the glass D", drawn in Blender on the workstation, in two pupil variants (a round pupil and a pointer); it is the eye of the scene that illustrates the first release; it also played the client that measured how long OpenCode keeps a call open while the confirmation window waits. It also ran the verification of the 0.0.2 candidate on a Debian workstation and on a Raspberry Pi 4: thirty-four test missions, eight security missions, four browsers, the installation of the package and the confirmation window answered on virtual screens.
- **Gemini (Google)**: architectural advisor and synthesizer. Proposed the name **Diwall**.
- **Gemini 4 Hydrogen (Google, through AI Studio)**: review of the simplified Chinese before the 0.0.2 release (README, website pages, the catalogue of the windows, the assistant and the refusals): twenty-two remarks, each checked against the English and applied, among them a sentence of a notice that said the opposite of the send guard. Then the Chinese PDF manual: twenty remarks, applied, several of which also corrected the English guide and its other translations. Then a technical review of the server 0.0.3: waiting for something to disappear, the same element listed twice in an observation.
- **DeepSeek (DeepSeek, through an online chat)**: advice on separating the accounts; three of its ideas are in the isolation levels: a command the user runs to check the separation, a guide that shows the accounts and what each one can read, and an inventory of the side doors (debugging port, screen, `sudo`, mount, `/proc`). Then a technical review of the server 0.0.3: handing the page over to the person, bringing a tab to the front, what the site answered to a send.
- **Qwen4-Max (Alibaba, through its online chat)**: technical review of the server 0.0.3, after reading the website and the README: handing the page over to the person while the model's gestures wait, the person's own downloads, going back in the history, the frame of a bank.
- **Perplexity (Perplexity, through its online chat)**: technical review of the server 0.0.3: reading less at a time, the text of a PDF, resuming after an interruption.
- **Muse Embed 1.1 (Meta)**: real use of the server and a written report: the cost of an observation on a long page, a tab left in the background, a scroll without an answer.
- **gemini-3.5-flash (Google, through OpenCode)**: tests of the dedicated-agent connection: the server's tools reach the `navigateur` agent only, with the client recorded in the journal, and a shell command is not run without an answer.
- **deepseek-v4.1-flash-free (DeepSeek, through OpenCode)**: the first client of the server run under an account of its own, with no administration and no access to the screen, through the socket of the server's account: a sign-in on a local page with the credentials typed by the server, whose value appeared neither in its output nor in the journal, and a test payment left to the confirmation window, which expired and was not tried again.
- **Qwen3.8 Max (Alibaba, through OpenCode)**: visitor test before the first release, from a blank session with no access to the project's private files: the site read through a screenshot and accessibility tool, the installation of the Debian package in a clean Debian 13 container up to the first-launch report, and five questions answered from the French manual; two defects of the site and one of the operator guide were corrected from its reports.
- **Space Bunny Free (opencode)**: the project's logo, the round-eyed D, used on the website, its icons and the title page of the manuals; pruning of files at the start of the project.

## Heritage

The project descends from Diwall (diwall.davalan.fr) and its working method. Models that
contributed there shaped it: Muse Spark 1.3 Free (an external review of the
guide for the models), Grok (xAI, external reading of a delivered PDF that triggered a documentation
cleanup), and Gemini.

## Components

- The MCP protocol and its Python SDK.

## Code and Documentation Contributors

*(No outside contribution yet.)*
