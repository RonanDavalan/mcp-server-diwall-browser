"""Outil open_tab : un nouvel onglet du serveur, vierge ou sur une adresse http ou https.

Pourquoi ce module existe :
    Le serveur n'agit que dans les onglets qu'il possède. Ouvrir une adresse suit la politique d'origines :
    une adresse d'un site que l'opérateur n'a pas admis n'est pas ouverte, et aucune requête ne part vers lui.
    Cela compte contre le plafond de pages, et seules les adresses http et https sont ouvertes.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import Field

from ..browser import DialogBlocking, check_navigable, origin_label
from ..evidence import navigate_or_download, page_downloads, server_downloads
from ..output import ToolOutput, current_operation_id, new_operation_id, tool
from ..server import ToolArguments, intent_field

if TYPE_CHECKING:
    from ..server import ToolContext

NAME = "open_tab"


class Arguments(ToolArguments):
    url: str | None = Field(default=None, description="http or https address to open; a blank tab without it.")
    intent: str = intent_field()


@tool(NAME)
async def run(ctx: ToolContext, *, url: str | None, intent: str) -> ToolOutput:
    """Open a new tab, blank or on an http or https address, and wait for its load (never for a quiet network).

    Returns tab_id, the origin the browser reports, and loaded (false when the load did not end in time).
    Does not read the page: observe does. Counts against the action and page ceilings. One page at a time, nothing collected
    in bulk. An address that downloads a file
    is a download, not a failed navigation: the result is ok with loaded false, server.downloads (number, state), page_content.downloads (the name the page proposes) and a notice;
    the file lands in the encrypted directory, which must be open.
    An address of a site the operator has not admitted is refused before any request leaves (origin_not_allowed): with the
    origin policy discovery, the operator is asked first, and a refusal holds for the session.
    Errors: forbidden_scheme, origin_not_allowed, navigation_failed, limit_reached, not_configured, browser_unreachable.
    """
    session = await ctx.browser()
    await ctx.pacer.before_action(NAME)
    if url is not None:
        await ctx.origin_policy.require_navigation(check_navigable(url))
    registry = session.registry
    tab = await registry.open_tab()
    loaded = True
    downloads: list[dict[str, str]] = []
    notices: list[str] = []
    if url is not None:
        navigation = await navigate_or_download(registry, session.downloads, tab, url, current_operation_id() or new_operation_id())
        loaded, downloads, notices = navigation.loaded, navigation.downloads, navigation.notices
    server: dict[str, Any] = {"tab_id": tab.tab_id, "loaded": loaded}
    if downloads:
        server["downloads"] = server_downloads(downloads)
    try:
        server["origin"] = origin_label(await registry.main_frame_info(tab, stop_on_dialog=True))
    except DialogBlocking:
        server["origin"] = None
        server["dialog_open"] = True
    server["notices"] = [*notices, *registry.drain_notices()]
    return ToolOutput(server=server, page_content=page_downloads(downloads))
