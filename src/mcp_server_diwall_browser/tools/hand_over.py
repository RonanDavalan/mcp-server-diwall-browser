"""Outil hand_over : remettre un onglet à la personne le temps d'un geste qui est le sien.

Pourquoi ce module existe :
    Un code reçu, un défi visuel, un consentement : le modèle doit s'arrêter, et sans cet outil rien ne prévient la personne,
    ne lui montre l'onglet ni ne dit quand elle a fini. La fenêtre est celle du serveur ; l'onglet ne vient devant que sur son
    clic, parce qu'alors elle ne tape pas ailleurs. Tant que la remise dure, le registre refuse l'onglet à tout ce qui le lit ou
    y agit, et la réponse ne dit que la manière dont elle s'est terminée.
"""

from __future__ import annotations

import time
from typing import TYPE_CHECKING, Any

from pydantic import Field

from .. import i18n
from ..browser import DialogBlocking, origin_label
from ..confirm import NativeDialogChannel, handover_choices, handover_window, wait_reporting
from ..journal import call_fields
from ..origin_policy import origin_not_allowed
from ..output import ToolError, ToolOutput, tool
from ..server import ToolArguments

if TYPE_CHECKING:
    from ..server import BrowserSession, ToolContext

NAME = "hand_over"


class Arguments(ToolArguments):
    tab_id: str = Field(description="A tab of this server, from open_tab or list_tabs.")
    reason: str = Field(
        min_length=1,
        description="What the person has to do there, in a few words and in their language. The window shows it as your words, not verified.",
    )


@tool(NAME)
async def run(ctx: ToolContext, *, tab_id: str, reason: str) -> ToolOutput:
    """Hand a tab to the person for a step that is theirs: a code they received, a visual challenge, a consent, a step they keep
    for themselves. Never solve such a step yourself.

    A window of the server names the site and shows your reason; the person may ask to see the tab, does their part, and says
    when it is done. The call waits for them. Until it returns, every tool refuses that tab (tab_handed_over), reading included.
    Returns server.handover: done, declined (do not ask again unless they ask) or timeout; never what they typed. Then observe
    again: the marks from before no longer serve.
    Errors: handover_unavailable (no screen or no window program: ask them in the conversation instead), gesture_in_progress,
    origin_not_allowed (a blank page), tab_not_owned, tab_handed_over, limit_reached.
    """
    session = await ctx.browser()
    registry = session.registry
    _refuse_a_busy_tab(session, tab_id)
    registry.get(tab_id)
    await ctx.pacer.before_action(NAME)
    window = ctx.window(ctx.profile())
    if not window.available():
        raise ToolError("handover_unavailable", i18n.say("err_handover_unavailable"), action_expected="operator_acts_in_tab")
    registry.ensure_no_dialog(registry.get(tab_id))
    frame = await registry.main_frame_info(registry.get(tab_id))
    if frame.origin is None:
        raise origin_not_allowed(origin_label(frame))
    before = frame.origin.canonical
    # Rien n'est attendu entre ce contrôle et la remise : aucun geste ne peut se glisser entre les deux.
    _refuse_a_busy_tab(session, tab_id)
    tab = registry.get(tab_id)
    unlisted = not ctx.origin_policy.listed(frame.origin)
    entry = ctx.requests.requested(category="handover", origin=before)
    started = time.monotonic()
    try:
        with registry.handed_over(tab_id):
            ending, shown = await _ask(session, window, tab_id, before, reason, unlisted)
    except BaseException as error:
        # ``status`` ne laisse pas croire qu'une fenêtre attend encore.
        ctx.requests.decided(entry, "unavailable" if isinstance(error, ToolError) else "abandoned")
        raise
    ctx.requests.decided(entry, ending)
    call_fields().update(handover=ending, wait_ms=int((time.monotonic() - started) * 1000))
    # Ce que la personne a changé n'est connu d'aucun instantané : le modèle observe avant d'agir.
    session.perception.forget(tab_id)
    session.memory.forget(tab_id)
    server: dict[str, Any] = {"tab_id": tab_id, "handover": ending, "shown": shown, "origin": None}
    notices = [i18n.say(f"notice_handover_{ending}")]
    if tab.closed:
        notices.append(i18n.say("notice_handover_tab_closed"))
    else:
        try:
            server["origin"] = origin_label(await registry.main_frame_info(tab, stop_on_dialog=True))
        except DialogBlocking:
            server["dialog_open"] = True
        if server["origin"] not in (None, before):
            server["origin_before"], server["origin_after"] = before, server["origin"]
    server["notices"] = [*notices, *registry.drain_notices()]
    return ToolOutput(server=server)


def _refuse_a_busy_tab(session: BrowserSession, tab_id: str) -> None:
    if tab_id in session.gesturing:
        raise ToolError("gesture_in_progress", i18n.say("err_gesture_in_progress"))


async def _ask(
    session: BrowserSession, window: NativeDialogChannel, tab_id: str, origin: str, reason: str, unlisted: bool
) -> tuple[str, bool]:
    """Les deux fenêtres de la remise : comment elle s'est terminée, et si l'onglet a été montré."""
    shown = False
    while True:
        text = handover_window(origin, reason, shown=shown, unlisted=unlisted, label=window.label, language=window.language)
        answer = await wait_reporting(window.ask_handover(text, handover_choices(shown=shown, language=window.language)))
        if answer == "unavailable":
            raise ToolError("handover_unavailable", i18n.say("err_handover_unavailable"), action_expected="operator_acts_in_tab")
        if answer == "expired":
            return "timeout", shown
        if answer == "give_up":
            return "declined", shown
        if answer == "done":
            return "done", shown
        # « Montrer l'onglet » : la personne vient de cliquer, elle ne tape pas ailleurs.
        held = session.registry.held(tab_id)
        if held is None:
            return "declined", shown
        await session.registry.bring_to_front(held)
        shown = True
