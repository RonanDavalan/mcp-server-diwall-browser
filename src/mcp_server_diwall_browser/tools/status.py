"""Outil status : ce qui est configuré, ouvert, rattaché et autorisé, sans agir.

Pourquoi ce module existe :
    Avant toute chose, le modèle et l'opérateur doivent savoir ce qui bloque : un profil manquant,
    un répertoire chiffré fermé, un navigateur qui ne répond pas. Cet outil fonctionne même sans
    rien de configuré.
"""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING, Any

from .. import bounds, browser_product
from ..cdp import CdpError
from ..evidence import server_downloads
from ..mount import SETUP_COMMAND, next_command, verdict_error
from .. import permissions
from ..operator_profile import ENV_VAR, Profile, standard_profile_path
from ..origin import entry_listed
from ..output import ToolError, ToolOutput, tool
from ..server import ToolArguments, server_version
from ..upload import describe_deposit

if TYPE_CHECKING:
    from ..server import ToolContext

NAME = "status"

PROFILE_ENCRYPTED_NOTE = (
    "The browser profile path the operator declared lies in the mounted volume. This is what the profile "
    "says, not a proof of where the browser keeps its data."
)


OPEN_POLICY_NOTE = (
    "origin_policy open: every page the model visits is read, and goes to the model's provider with the rest of "
    "what the model sees; local addresses and names stay on the list. This is the operator's choice."
)
OPEN_LOCAL_POLICY_NOTE = (
    "origin_policy open: open_local is true, so every page the model visits is read, those of this machine and of its network included, "
    "and goes to the model's provider with the rest of what the model sees; the browser's debugging port stays refused. "
    "This is the operator's choice."
)


COMPACT_ORIGINS_ABOVE = 25
COMPACT_ORIGINS_NOTE = (
    "The list is long: only the origins with a particular setting (confirm_each_change, local_model_only) are named here, the others "
    "are counted in allowed_origins_count. A site that is not on the list is refused with origin_not_allowed, which names its origin."
)


class Arguments(ToolArguments):
    pass


def _permissions_state(ctx: ToolContext, profile: Profile) -> dict[str, Any]:
    """Ce que l'opérateur a réglé et ce qui est en vigueur : le mode, l'accusé, les règles telles qu'écrites, les accords de
    séance (site et catégorie), l'attente, le compte de l'heure et la dernière demande. Jamais un texte de page."""
    state = ctx.state
    state.forget_if_browser_lost()
    setting = profile.permissions
    needs = permissions.opens_up(setting, profile.confirm_each_change)
    acknowledged = permissions.is_acknowledged(state.volume(profile), setting, profile.confirm_each_change)
    rules = []
    for rule in setting.rules:
        written: dict[str, Any] = {"origins": list(rule.origins)}
        if rule.mode is not None:
            written["mode"] = rule.mode
        if rule.always:
            written["always"] = True
        for name in permissions.LISTS:
            if getattr(rule, name):
                written[name] = list(getattr(rule, name))
        rules.append(written)
    block = {
        "mode": setting.mode,
        "effective_mode": permissions.unacknowledged_mode(setting.mode) if needs and not acknowledged else setting.mode,
        "acknowledgement_needed": needs and not acknowledged,
        "acknowledged": acknowledged,
        "rules": rules,
        "session_grants": state.guard.session_grants(),
        "wait_s": setting.wait_s,
        "notify_command": bool(setting.notify_command),
        "unprompted_last_hour": state.guard.unprompted_count(),
        "unprompted_limit": profile.limits.max_unprompted_per_hour,
        "last_request": None if state.requests.last is None else copy.deepcopy(state.requests.last),
    }
    if not setting.require_ack:
        block["require_ack"] = False
    if needs and not acknowledged:
        block["next_command"] = f"{SETUP_COMMAND} permissions"
    return block


def _journal_state(ctx: ToolContext, profile: Profile) -> dict[str, str]:
    """Si une ligne pourrait s'écrire maintenant : sans elle, tout appel autre que status est refusé."""
    try:
        ctx.state.journal(profile).probe()
    except ToolError:
        return {"state": "unavailable", "next_command": f"{SETUP_COMMAND} check"}
    return {"state": "available"}


@tool(NAME)
async def run(ctx: ToolContext) -> ToolOutput:
    """State of the server: profile, encrypted directory, browser, allowed sites and origin policy, ceilings, confirmation.

    Works even when nothing is configured: then it says what is missing and the ways to provide it.
    Everything is under server; page_content is null.
    When something blocks, next_command names the sub-command of the setup assistant that lifts it.
    It changes nothing in the browser; it attaches to the browser if it is not attached yet.
    It never shows the content of the profile beyond the sites, their settings and the operator's declarations.
    upload lists the names and sizes of the files the operator put in the deposit that upload_file can send.
    """
    server: dict[str, Any] = {"server_version": server_version()}
    state = ctx.state
    try:
        profile = ctx.profile()
    except ToolError as exc:
        server["configured"] = False
        server["profile_error"] = {"code": exc.code, "message": exc.message}
        if exc.code == "not_configured":
            server["missing"] = "profile"
            server["how_to_provide"] = {
                "environment_variable": ENV_VAR,
                "standard_location": str(standard_profile_path()),
                "setup_command": f"{SETUP_COMMAND} create",
            }
        # Une raison de profil, quelle qu'elle soit, se lit et se lève par la même commande : elle dit où est la faute.
        server["next_command"] = f"{SETUP_COMMAND} check"
        server["operations_not_journaled"] = state.operations_not_journaled
        server["counters"] = ctx.pacer.counters()
        return ToolOutput(server=server)

    server["configured"] = True
    verdict = state.deps.mount_checker.check(profile.secrets_dir, profile.secrets_crypt_dir)
    volume: dict[str, Any] = {"state": verdict.state.value}
    if verdict.error_code is not None:
        refusal = verdict_error(verdict)
        volume["code"] = refusal.code
        if refusal.action_expected:
            volume["action_expected"] = refusal.action_expected
        volume["next_command"] = next_command(verdict)
    server["encrypted_directory"] = volume
    server["journal"] = _journal_state(ctx, profile)
    server["operations_not_journaled"] = state.operations_not_journaled

    notices: list[str] = state.drain_profile_notices()
    try:
        session = await ctx.browser()
    except (ToolError, CdpError, OSError) as exc:
        code = exc.code if isinstance(exc, ToolError) else "browser_unreachable"
        launch = f"{SETUP_COMMAND} browser"
        server["browser"] = {
            "attached": False,
            "code": code,
            "next_command": launch,
            "launch_command": launch,
            "debug_port": profile.browser.debug_port,
            "profile_dir": profile.browser.profile_dir,
            "declared_family": profile.browser.family,
        }
        if isinstance(exc, ToolError):
            server["browser"]["message"] = exc.message
            for key, name in (("browser_state", "state"), ("tabs_lost", "tabs_lost")):
                if key in exc.extra_server:
                    server["browser"][name] = exc.extra_server[key]
    else:
        described = session.attachment.describe()
        server["browser"] = {
            "attached": True,
            "product": described["product"],
            "version": described["version"],
            "declared_family": profile.browser.family,
            "brand": browser_product.brand_of_user_agent(session.attachment.user_agent),
        }
        gap = browser_product.family_gap(profile.browser.family, session.attachment.user_agent)
        if gap is not None:
            notices.append(gap)
        notices.extend(session.registry.drain_notices())
        notices.extend(session.downloads.drain_notices())
        recent = session.downloads.recent()
        if recent:
            server["downloads"] = server_downloads(recent)
    server["upload"] = describe_deposit(state.volume(profile), profile.deposit_dir)
    server["profile_encrypted"] = state.volume(profile).holds(profile.browser.profile_dir)
    server["profile_encrypted_note"] = PROFILE_ENCRYPTED_NOTE

    listed = [
        {
            "origin": origin.canonical,
            "confirm_each_change": entry_listed(origin, profile.confirm_each_change),
            "local_model_only": origin in profile.local_model_origins,
        }
        for origin in profile.allowed_origins
    ]
    if len(listed) > (bounds.of("max_named_origins", COMPACT_ORIGINS_ABOVE) or len(listed)):
        # Une longue liste coûte du contexte à chaque appel : seules les origines à régime particulier se nomment, le reste se compte.
        server["allowed_origins"] = [entry for entry in listed if entry["confirm_each_change"] or entry["local_model_only"]]
        server["allowed_origins_count"] = len(listed)
        server["allowed_origins_note"] = COMPACT_ORIGINS_NOTE
    else:
        server["allowed_origins"] = listed
    server["origin_policy"] = profile.origin_policy
    if profile.origin_policy == "open":
        server["origin_policy_note"] = OPEN_LOCAL_POLICY_NOTE if profile.open_local else OPEN_POLICY_NOTE
    if profile.open_local:
        server["open_local"] = True
    if not profile.check_destinations:
        server["check_destinations"] = False
    server["session_origins"] = list(state.origin_policy.session_origins)
    server["declarations"] = {
        "local_model_client": profile.declarations.local_model_client,
        "client_does_not_auto_confirm": profile.declarations.client_does_not_auto_confirm,
    }
    server["counters"] = ctx.pacer.counters()
    server["confirmation_channel"] = ctx.channel_name(profile)
    server["language"] = {"profile": profile.language, "shown": ctx.channel(profile).language}
    server["label"] = profile.label
    server["permissions"] = _permissions_state(ctx, profile)
    server["notices"] = notices
    return ToolOutput(server=server)
