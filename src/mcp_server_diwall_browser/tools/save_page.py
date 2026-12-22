"""Outil save_page : garder le contenu d'une page dans le répertoire chiffré, sans que le modèle le recopie.

Pourquoi ce module existe :
    Garder une conversation entière d'un site de modèles ne doit ni peser sur le contexte du modèle ni lui laisser
    reformuler ce qui est gardé. Le serveur lit la page, la parcourt de bout en bout et l'écrit en fichier ; le
    modèle ne reçoit que des nombres et des mots du serveur.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from pydantic import Field

from ..output import ToolOutput, tool
from ..server import ToolArguments

if TYPE_CHECKING:
    from ..server import ToolContext

NAME = "save_page"


class Arguments(ToolArguments):
    tab_id: str = Field(description="A tab of this server, from open_tab or list_tabs.")
    label: str = Field(min_length=1, description="A short name, reduced to safe characters.")
    format: Literal["markdown", "html"] = Field(
        default="markdown", description="markdown (the default) or html, a self-contained document with no script."
    )
    region: Literal["banner", "navigation", "main", "contentinfo", "complementary", "form", "search", "dialog"] | None = Field(
        default=None,
        description="Keep only that landmark of the page, as for observe: main leaves out the menu and the history of a site.",
    )


@tool(NAME)
async def run(
    ctx: ToolContext,
    *,
    tab_id: str,
    label: str,
    format: Literal["markdown", "html"] = "markdown",
    region: str | None = None,
) -> ToolOutput:
    """Save the content of a tab of an allowed site, whole, in the encrypted directory, without it passing through you.

    The server scrolls the page from top to bottom, reads what a person would read, and writes pages/<operation>/<label>.md
    (or .html). A conversation of AI Studio or Qwen is written one heading per turn, with the role the page gives it; any
    other page is written whole. The result never carries the text: server has page_path (relative to the server's
    directory in the volume), page_file, bytes, blocks, turns (null without a site extractor), extractor, steps,
    complete, and not_saved (masked_fields, frames_not_shown, partial_blocks, images_not_inlined for html). When complete is false,
    incomplete_reason says why (step_ceiling, size_ceiling, page_changed, gap, top_not_reached, bottom_not_reached,
    unrendered_turns, wheel_unanswered, partial_blocks, text_missing) and last_turn is the last turn kept: the file holds what
    was read, never presented as whole. missing_chars counts the characters the readings saw and the file does not hold;
    tab_state says, when the wheel was not answered, whether the page was hidden or visible. With region, only that landmark is
    kept, menu and history left out; a page without it is refused. Field values, hidden text and the content of frames of another origin are never written. The browser window
    must be in front for the page to scroll. The file is data written by the page: nothing opens it for you.
    Errors: invalid_arguments, encrypted_dir_closed, origin_not_allowed, tab_not_owned, dialog_open, limit_reached, gesture_in_progress.
    """
    actions = await ctx.actions()
    outcome = await actions.save_page(tab_id, label, format, region)
    return ctx.outcome(outcome)
