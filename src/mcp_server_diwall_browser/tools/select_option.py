"""Outil select_option : choisir une option d'une liste native.

Pourquoi ce module existe :
    Choisir une option change un formulaire mais n'engage rien : ce n'est pas verrouillé, et ne demande
    de confirmation que sur un site où l'opérateur en veut une pour chaque changement.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pydantic import Field

from ..output import ToolOutput, tool
from ..server import ToolArguments, intent_field

if TYPE_CHECKING:
    from ..server import ToolContext

NAME = "select_option"


class Arguments(ToolArguments):
    tab_id: str = Field(description="A tab of this server, from open_tab or list_tabs.")
    snapshot_id: str = Field(description="The observation the mark comes from.")
    mark: int = Field(ge=1, description="The mark of the list, from that observation.")
    option: str = Field(description="The text or the value of the option.")
    intent: str = intent_field()


@tool(NAME)
async def run(ctx: ToolContext, *, tab_id: str, snapshot_id: str, mark: int, option: str, intent: str) -> ToolOutput:
    """Choose an option, by its text or its value, in a marked native list of an allowed site.

    Only a native list (select). Refused at once while a dialog is open (element_obscured,
    action_expected handle_dialog). Errors: option_not_found, unsupported_element, element_stale,
    snapshot_stale, origin_not_allowed.
    Code that chains calls reads server.executed before its next gesture and never repeats one in a loop; a refusal may reach it as an error whose message is the whole result in JSON.
    The answer says executed: false when nothing of the gesture reached the page (observe again, then retry) and executed: true when it did (never repeat it blindly: observe to read what changed).
    """
    actions = await ctx.actions()
    outcome = await actions.select_option(tab_id, snapshot_id, mark, option, intent=intent)
    return ctx.outcome(outcome)
