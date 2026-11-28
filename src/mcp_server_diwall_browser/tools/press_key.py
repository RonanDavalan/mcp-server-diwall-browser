"""Outil press_key : une touche qui déplace ou valide, Entrée passant par la porte.

Pourquoi ce module existe :
    Entrée soumet un formulaire comme un clic, elle est donc contrôlée comme lui : sur un champ repéré,
    par la porte. Les autres touches ne font que déplacer, et sont limitées à une liste fixe : aucun
    raccourci, aucun caractère.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal

from pydantic import Field

from ..output import ToolOutput, tool
from ..server import ToolArguments, intent_field

if TYPE_CHECKING:
    from ..server import ToolContext

NAME = "press_key"


class Arguments(ToolArguments):
    tab_id: str = Field(description="A tab of this server, from open_tab or list_tabs.")
    key: str = Field(description="Enter, Space, Tab, Escape, ArrowUp, ArrowDown, ArrowLeft, ArrowRight, PageUp, PageDown, Home or End.")
    snapshot_id: str | None = Field(default=None, description="With mark, required for Enter and Space unless at_focus.")
    mark: int | None = Field(default=None, ge=1, description="The element Enter or Space is pressed on, required for them unless at_focus.")
    at_focus: bool = Field(
        default=False, description="Enter or Space only: press it on the element that has the focus in the main document when no mark exists."
    )
    intent: str = intent_field()
    intent_category: Literal["read", "edit", "submit", "payment", "deletion", "secret_change"] | None = Field(
        default=None,
        description="What Enter does; submit when it sends something to a third party, payment, deletion and secret_change ask the operator. It never removes a confirmation.",
    )


@tool(NAME)
async def run(
    ctx: ToolContext,
    *,
    tab_id: str,
    key: str,
    snapshot_id: str | None,
    mark: int | None,
    at_focus: bool,
    intent: str,
    intent_category: str | None,
) -> ToolOutput:
    """Press one key in a tab of an allowed site: Enter, Space, Tab, Escape, the arrows, PageUp, PageDown, Home, End.

    Space on a button, a checkbox or a radio button, even one without a name, acts as a click and is judged as one;
    it needs a mark or at_focus like Enter, and types nothing into a text field.
    Enter needs a mark: the field gets the focus after its identity is checked, and Enter in a payment
    form waits for the operator's confirmation, like a click; Enter that sends something to a third party is
    declared with intent_category submit, which opens the confirmation window. at_focus replaces the mark with the element
    that has the focus in the main document (never a frame); the server identifies it, and the gate and the permissions
    apply as for a mark. Other keys need no mark. No shortcut, no
    character typing. If the page moves the focus to another element at the last instant, the key is
    cancelled (element_obscured). Refused at once while a dialog is open (element_obscured, action_expected
    handle_dialog), and while another gesture of the tab runs (gesture_in_progress). Enter or Space on an element whose click or key
    sent something, or was a send, payment or deletion, waits for an observation (gesture_already_executed). Code that chains calls reads server.executed before its next gesture and never repeats one in a loop; a refusal may reach it as an error whose message is the whole result in JSON. Errors: unsupported_element (with the allowed keys), element_stale, snapshot_stale,
    origin_not_allowed, confirmation_denied, confirmation_cancelled, confirmation_expired, confirmation_unavailable, limit_reached.
    The answer says executed: false when nothing of the gesture reached the page (observe again, then retry) and executed: true when it did (never repeat it blindly: observe to read what changed). effect says what a gesture that reached the page made leave the browser: sent, not_sent, partial, unknown (a request was cut off) or none_seen; server.gate.write_detail gives each group of requests its state (sent, failed, interrupted) and server.gate.destinations the origins they went to.
    """
    actions = await ctx.actions()
    outcome = await actions.press_key(
        tab_id, key, snapshot_id=snapshot_id, mark=mark, intent=intent, intent_category=intent_category, at_focus=at_focus
    )
    return ctx.outcome(outcome)
