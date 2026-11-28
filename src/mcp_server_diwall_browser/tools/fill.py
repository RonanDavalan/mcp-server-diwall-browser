"""Outil fill : taper un texte, ou un identifiant du répertoire chiffré, dans un champ repéré.

Pourquoi ce module existe :
    Un secret tapé par le modèle passe par son contexte et par celui du fournisseur. Un champ sensible
    n'est rempli que depuis le répertoire chiffré, lié à l'origine que le navigateur rapporte au moment
    de la frappe ; la valeur ne revient jamais dans aucun résultat.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

from pydantic import Field, model_validator

from ..output import ToolOutput, tool
from ..server import ToolArguments, intent_field

if TYPE_CHECKING:
    from ..server import ToolContext

NAME = "fill"


class CredentialReference(ToolArguments):
    key: Literal["username", "password"] = Field(description="Which value of the credential to type.")
    name: str | None = Field(default=None, max_length=64, description="Name of the credential file, when several exist.")


class Arguments(ToolArguments):
    tab_id: str = Field(description="A tab of this server, from open_tab or list_tabs.")
    snapshot_id: str | None = Field(default=None, description="The observation the mark comes from.")
    mark: int | None = Field(default=None, ge=1, description="The mark of the field, from that observation.")
    at_focus: bool = Field(
        default=False,
        description="Type into the element that has the focus in the main document when no mark exists for it; no snapshot_id, no mark.",
    )
    typing: Literal["insert", "keys"] = Field(
        default="insert",
        description="insert (default) puts the text in at once; keys types it character by character, as key presses, for an editor that saves only after real keys (2000 characters at most).",
    )
    text: str | None = Field(default=None, description="Text for an ordinary field.")
    credential_ref: CredentialReference | None = Field(
        default=None, description="A credential of the encrypted directory, for a sensitive field."
    )
    intent: str = intent_field()

    @model_validator(mode="after")
    def _one_value(self) -> Arguments:
        if (self.text is None) == (self.credential_ref is None):
            raise ValueError("either text or credential_ref")
        if self.typing == "keys" and self.credential_ref is not None:
            raise ValueError("typing keys takes text, never credential_ref")
        if self.at_focus == (self.snapshot_id is not None or self.mark is not None) or (
            not self.at_focus and (self.snapshot_id is None or self.mark is None)
        ):
            raise ValueError("a mark with its snapshot_id, or at_focus, never both")
        return self


@tool(NAME)
async def run(
    ctx: ToolContext,
    *,
    tab_id: str,
    snapshot_id: str | None,
    mark: int | None,
    at_focus: bool,
    typing: str,
    text: str | None,
    credential_ref: Any,
    intent: str,
) -> ToolOutput:
    """Type into a marked text field of an allowed site: either text, or credential_ref for a credential.

    A sensitive field (password, card, code) refuses text: only credential_ref fills it, from the encrypted
    directory, and only on the origin the credential is bound to. A password enters only a field the server
    deems sensitive, never a plain text field. The value is never returned; the result
    says <typed> or <secret:username>/<secret:password>. Refused at once while a dialog is open
    (element_obscured, action_expected handle_dialog).
    typing keys sends each character as a key press, for an editor that saves only after real keys; a line
    break is inserted, never the Enter key. at_focus targets the element that has the focus when it has no
    mark: never inside a frame, a sensitive field is refused as usual, and server.focused says what it was.
    Errors: sensitive_value_refused, credential_not_bound, credential_ambiguous, credential_invalid,
    encrypted_dir_closed, unsupported_element, element_stale, snapshot_stale, origin_not_allowed.
    Code that chains calls reads server.executed before its next gesture and never repeats one in a loop; a refusal may reach it as an error whose message is the whole result in JSON.
    The answer says executed: false when nothing of the gesture reached the page (observe again, then retry) and executed: true when it did (never repeat it blindly: observe to read what changed).
    """
    reference = None
    if credential_ref is not None:
        reference = {key: value for key, value in dict(credential_ref).items() if value is not None}
    actions = await ctx.actions()
    outcome = await actions.fill(
        tab_id, snapshot_id, mark, text=text, credential_ref=reference, intent=intent, typing=typing, at_focus=at_focus
    )
    return ctx.outcome(outcome)
