"""Outil upload_file : déposer un fichier du dépôt de l'opérateur dans un champ de fichier d'une page.

Pourquoi ce module existe :
    Une candidature n'est complète qu'avec ses pièces, et un fichier attaché à un formulaire part vers un site. Le
    modèle ne choisit qu'un nom dans le dépôt que l'opérateur a rempli lui-même, ne lit jamais le contenu et ne
    reçoit jamais le chemin ; chaque envoi passe par une fenêtre du serveur, pour ce fichier et cette fois seulement.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import Field

from ..output import ToolOutput, tool
from ..server import ToolArguments, intent_field

if TYPE_CHECKING:
    from ..server import ToolContext

NAME = "upload_file"


class Arguments(ToolArguments):
    tab_id: str = Field(description="A tab of this server, from open_tab or list_tabs.")
    snapshot_id: str = Field(description="The observation the mark comes from.")
    mark: int = Field(ge=1, description="The mark of a file field, or of the visible control that opens the file chooser of the page.")
    file: str = Field(
        max_length=255,
        description="The name of one file placed in the operator's deposit, as status lists it; a bare name, no path.",
    )
    intent: str = intent_field()


@tool(NAME)
async def run(ctx: ToolContext, *, tab_id: str, snapshot_id: str, mark: int, file: str, intent: str) -> ToolOutput:
    """Put one file of the operator's deposit into a file field of an allowed site, after the operator allows it.

    The operator puts the files in the deposit; status lists their names and sizes under upload. The mark is a
    file field, or the visible button, label or menu entry (role menuitem or option) that opens the page's file chooser
    (the server presses it with the chooser redirected; a menu is opened first with click). Every call opens a window of the server with the file name, its size, the start of its
    digest, the site and where the form sends: one answer covers one file, once. You never read the file and never
    get its path. One file per call; a field for several files takes several calls.
    Refused at once, with no window and nothing sent: upload_file_refused with server.error.reason outside_dir
    (the name is not a bare name of the deposit), link, not_regular, too_large (over limits.upload_max_bytes), empty,
    not_found, or changed (the file changed after the window); unsupported_element for an element that is neither
    a file field nor a control that opens the file chooser, and for a button that sends a form or a link to another
    address (neither is pressed); origin_not_allowed; encrypted_dir_closed.
    Errors: confirmation_denied, confirmation_cancelled, confirmation_expired, confirmation_unavailable, journal_unavailable, element_stale,
    snapshot_stale, element_obscured, limit_reached.
    Code that chains calls reads server.executed before its next gesture and never repeats one in a loop; a refusal may reach it as an error whose message is the whole result in JSON.
    The answer says executed: false when nothing of the gesture reached the page (observe again, then retry) and executed: true when it did (never repeat it blindly: observe to read what changed).
    """
    actions = await ctx.actions()
    outcome = await actions.upload_file(tab_id, snapshot_id, mark, file, intent=intent)
    return ctx.outcome(outcome)
