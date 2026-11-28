"""Outil navigate : charger une adresse http ou https dans un onglet du serveur.

Pourquoi ce module existe :
    Charger une adresse suit la politique d'origines : une adresse d'un site que l'opérateur n'a pas admis n'est pas
    chargée, et aucune requête ne part vers lui. Le schéma est contrôlé, le chargement est attendu, jamais un réseau calme.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from pydantic import Field

from ..browser import BLANK, DialogBlocking, check_navigable, origin_label
from ..evidence import navigate_or_download, page_downloads, server_downloads
from ..gestures import one_gesture
from ..output import ToolOutput, current_operation_id, new_operation_id, tool
from ..server import ToolArguments, intent_field

if TYPE_CHECKING:
    from ..server import ToolContext

NAME = "navigate"


class Arguments(ToolArguments):
    tab_id: str = Field(description="A tab of this server, from open_tab or list_tabs.")
    url: str = Field(description="http or https address to load.")
    intent: str = intent_field()


@tool(NAME)
async def run(ctx: ToolContext, *, tab_id: str, url: str, intent: str) -> ToolOutput:
    """Load an http or https address in a tab of this server and wait for its load.

    Returns the origin the browser reports and loaded (false when the load did not end in time). When the
    tab was on another site before, origin_before and origin_after name the two origins. An address that downloads a file
    is a download, not a failed navigation: the result is ok with loaded false, server.downloads (number, state), page_content.downloads (the name the page proposes) and a notice;
    the file lands in the encrypted directory, which must be open.
    Every mark of the tab becomes stale. Counts against the action and page ceilings. One page at a time, nothing collected
    in bulk; refused while another gesture of the tab runs (gesture_in_progress).
    Refused at once while a dialog is open (element_obscured, action_expected handle_dialog).
    An address of a site the operator has not admitted is refused before any request leaves (origin_not_allowed): with the
    origin policy discovery, the operator is asked first, and a refusal holds for the session. A navigation the page starts
    itself (a redirection, a link) is not refused: what it reaches is read only on an admitted site.
    Errors: forbidden_scheme, origin_not_allowed, navigation_failed, tab_not_owned, limit_reached.
    """
    session = await ctx.browser()
    with one_gesture(session.gesturing, tab_id):
        await ctx.pacer.before_action(NAME)
        registry = session.registry
        tab = registry.get(tab_id)
        registry.ensure_no_dialog(tab)
        origin_before = origin_label(await registry.main_frame_info(tab, stop_on_dialog=True))
        await ctx.origin_policy.require_navigation(check_navigable(url))
        navigation = await navigate_or_download(registry, session.downloads, tab, url, current_operation_id() or new_operation_id())
        session.memory.forget(tab_id)
        server: dict[str, Any] = {"tab_id": tab.tab_id, "loaded": navigation.loaded}
        if navigation.downloads:
            server["downloads"] = server_downloads(navigation.downloads)
        try:
            server["origin"] = origin_label(await registry.main_frame_info(tab, stop_on_dialog=True))
        except DialogBlocking:
            server["origin"] = None
            server["dialog_open"] = True
        # D'une page vierge, ou d'un site à lui-même, il n'y a rien à dire : la clé dit un changement de site.
        if origin_before not in (None, BLANK) and server["origin"] not in (None, origin_before):
            server["origin_before"] = origin_before
            server["origin_after"] = server["origin"]
        server["notices"] = [*navigation.notices, *registry.drain_notices()]
        return ToolOutput(server=server, page_content=page_downloads(navigation.downloads))
