"""Le parcours d'une page de bout en bout et son enregistrement en un fichier, sans que le texte passe par le modèle.

Pourquoi ce module existe :
    Une conversation longue ne tient pas dans une lecture : le conteneur de la page défile en interne, et les
    sites de modèles ne gardent dans le document que les tours proches de la vue, ou ne rendent leur contenu que
    près d'elle. Ce module remonte au début, descend d'un pas réglé sur le déplacement mesuré, lit la page à
    chaque pas et fusionne les lectures : chaque tour est gardé une fois, dans l'ordre de la page, reconnu par son
    identifiant stable ou par l'empreinte de son rôle et de son texte, alignée sur ce qui est déjà gardé, la
    position départageant deux tours de même texte. Il ne rend jamais « complet » ce qu'il n'a pas pu lire en entier.
"""

from __future__ import annotations

import html
import json
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from typing import Any, Literal, Protocol

from . import bounds, i18n
from .origin import Origin
from .output import bounded_text, redact_text, sanitize_url
from .page_markup import (
    HTML_POLICY,
    HTML_STYLE,
    Tally,
    Unit,
    page_units,
    plain_text,
    render_html_blocks,
    render_markdown_blocks,
    turn_units,
)
from .page_sites import SiteExtractor, extractor_for
from .perception import Box, Dom

MAX_STEPS = 1200
MAX_BYTES = 64 * 1024 * 1024
MAX_HTML_IMAGE_CHARS = 8 * 1024 * 1024
TITLE_LIMIT = 300
# Le rendu récursif des blocs suit leur imbrication : cette taille de document ne la borne pas.
RENDER_NODES = 100_000
MIN_STEP_PX = 100
MAX_STEP_PX = 5000
# La part de la fenêtre d'affichage dont un pas déplace la page : le reste est la marge où deux lectures se recouvrent.
STEP_FRACTION = 0.8
FIRST_STEP_FRACTION = 0.5
STABLE_READS = 2
HYDRATION_TRIES = 3
INCOMPLETE_REASONS = (
    "step_ceiling",
    "size_ceiling",
    "page_changed",
    "gap",
    "top_not_reached",
    "bottom_not_reached",
    "unrendered_turns",
    "partial_blocks",
    "wheel_unanswered",
    "text_missing",
)
# La marge, en pixels CSS, dont le premier tour peut dépasser le haut de la vue et le dernier le bas pour que le bout soit atteint.
EDGE_SLACK_PX = 16
# Deux versions d'un même bloc : ses voisins à la même distance, à l'arrondi près, et quatre cinquièmes du texte en commun, chiffres exclus.
SAME_PLACE_PX = 2
NEARLY_SAME = 0.8
COMPARED_CHARS = 2000
_DIGITS = re.compile(r"\d+")
Format = Literal["markdown", "html"]


class WheelUnanswered(Exception):
    """Le navigateur n'a pas répondu à la molette ; ``tab_state`` est la visibilité du document à cet instant."""

    def __init__(self, tab_state: str | None = None) -> None:
        super().__init__(tab_state)
        self.tab_state = tab_state


class PageChanged(Exception):
    """L'onglet n'est plus sur le document que l'enregistrement a commencé de lire."""


@dataclass(frozen=True)
class Ceilings:
    """Les bornes d'un enregistrement ; lues des constantes du module à la création, pour qu'un essai les abaisse."""

    max_steps: int = field(default_factory=lambda: bounds.of("save_page_max_steps", MAX_STEPS) or 0)
    max_bytes: int = field(default_factory=lambda: bounds.of("save_page_max_bytes", MAX_BYTES) or 0)


@dataclass(frozen=True)
class Reading:
    """Une lecture du document : ce que le navigateur en a rendu à cet instant."""

    dom: Dom
    origin: Origin
    loader_id: str
    url: str
    title: str
    viewport: Box
    within: set[int] | None = None


class PageDriver(Protocol):
    async def read(self) -> Reading: ...

    async def wheel(self, dy: int) -> None: ...

    async def pace(self) -> None: ...

    async def settle(self) -> None: ...


@dataclass
class SavedPage:
    data: bytes
    blocks: int
    turns: int | None
    extractor: str | None
    steps: int
    complete: bool
    reason: str | None
    last_turn: int
    not_saved: dict[str, int] = field(default_factory=dict)
    missing_chars: int = 0
    tab_state: str | None = None


@dataclass
class MergeOutcome:
    gap: bool = False
    added: int = 0


class _Stop(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


# --- fusion des lectures -------------------------------------------------------------------


def merge(kept: list[Unit], window: list[Unit]) -> MergeOutcome:
    """Ajouter à ce qui est gardé ce que la lecture montre de nouveau, et compléter ce qu'elle montre mieux.

    La fin de ce qui est gardé doit se retrouver dans la lecture : c'est le recouvrement qui prouve qu'aucun tour
    n'a été sauté. Plusieurs places possibles (des tours de même texte) : le recouvrement le plus long gagne, puis la
    position la plus proche.
    """
    if not kept:
        kept.extend(window)
        return MergeOutcome(added=len(window))
    if not window:
        return MergeOutcome(gap=True)
    last = kept[-1]
    best: tuple[int, float, int] | None = None
    for end, unit in enumerate(window):
        if unit.key != last.key:
            continue
        run = 1
        while run < len(kept) and end - run >= 0 and kept[-1 - run].key == window[end - run].key:
            run += 1
        candidate = (run, -abs(unit.pos - last.pos), end)
        if best is None or candidate[:2] > best[:2]:
            best = candidate
    if best is None:
        return MergeOutcome(gap=True)
    run, _distance, end = best
    for offset in range(run):
        _improve(kept[-1 - offset], window[end - offset])
    fresh = window[end + 1 :]
    added = _insert_missed(kept, window[: end + 1]) + len(fresh)
    kept.extend(fresh)
    return MergeOutcome(added=added)


def _steady(before: list[Unit], window: list[Unit]) -> list[str]:
    """Reconnaître, d'une lecture à la suivante, le bloc dont le texte change sur place (un minuteur, un compteur) : il garde la clé
    qu'il avait, et n'est donc gardé qu'une fois. Rend les lignes de ses versions, qui ne manqueront pas au fichier.

    Un bloc seul, entre des voisins inchangés, à la même distance d'eux, et presque le même texte : une ligne nouvelle qu'une
    liste rend à la place d'une autre ne remplit pas ces conditions et reste un bloc à part.
    """
    old_keys, new_keys = {unit.key for unit in before}, {unit.key for unit in window}
    places: dict[str, list[int]] = {}
    for index, unit in enumerate(before):
        places.setdefault(unit.key, []).append(index)
    versions: list[str] = []

    def beside(i: int, j: int, step: int) -> bool | None:
        """Le même voisin à la même distance ; ``None`` quand les deux lectures s'arrêtent là."""
        a, b = i + step, j + step
        if not 0 <= a < len(before) and not 0 <= b < len(window):
            return None
        if not (0 <= a < len(before) and 0 <= b < len(window)):
            return False
        return before[a].key == window[b].key and abs((before[a].pos - before[i].pos) - (window[b].pos - window[j].pos)) <= SAME_PLACE_PX

    for j, unit in enumerate(window):
        if unit.keyed or unit.key in old_keys:
            continue
        for i in [0] if j == 0 else [index + 1 for index in places.get(window[j - 1].key, [])]:
            if i >= len(before) or before[i].keyed or before[i].key in new_keys:
                continue
            sides = (beside(i, j, -1), beside(i, j, 1))
            if False in sides or True not in sides or not _nearly_same(before[i], unit):
                continue
            versions += [*_lines(before[i]), *_lines(unit)]
            unit.key = before[i].key
            break
    return versions


def _nearly_same(one: Unit, other: Unit) -> bool:
    texts = [_DIGITS.sub("", plain_text(unit.blocks)) for unit in (one, other)]
    return texts[0] == texts[1] or max(map(len, texts)) <= COMPARED_CHARS and SequenceMatcher(None, *texts).ratio() >= NEARLY_SAME


def _insert_missed(kept: list[Unit], seen: list[Unit]) -> int:
    """Mettre à leur place les blocs qu'une page a rendus entre des blocs déjà gardés ; rend leur nombre."""
    # La fin de ce qui est gardé suffit : une lecture ne montre rien de plus ancien que quelques fois sa taille.
    start = max(0, len(kept) - 3 * len(seen) - 50)
    matcher = SequenceMatcher(None, [unit.key for unit in kept[start:]], [unit.key for unit in seen], autojunk=False)
    added = 0
    matched = False
    for tag, _i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            matched = True
        # Rien avant le premier bloc reconnu : ce qui le précède dans la lecture n'a pas de place sûre.
        elif matched and tag in ("insert", "replace"):
            kept[start + i2 + added : start + i2 + added] = seen[j1:j2]
            added += j2 - j1
    return added


def _improve(kept: Unit, seen: Unit) -> None:
    """Garder la version d'un tour qui porte le plus de texte : un tour peut n'être rendu qu'une fois près de la vue."""
    if seen.text_len > kept.text_len:
        kept.blocks, kept.text_len, kept.tally, kept.box = seen.blocks, seen.text_len, seen.tally, seen.box
        kept.role = seen.role or kept.role
        kept.variant = seen.variant or kept.variant
    kept.pos = seen.pos


# --- le parcours ---------------------------------------------------------------------------


class _Walk:
    def __init__(self, driver: PageDriver, ceilings: Ceilings, region: str | None = None) -> None:
        self.region = region
        self.driver = driver
        self.ceilings = ceilings
        self.kept: list[Unit] = []
        self.steps = 0
        self.reason: str | None = None
        self.first: Reading | None = None
        self.extractor: SiteExtractor | None = None
        self.mode: Literal["turns", "page"] = "page"
        self.step_px = 0
        self.stuck: set[str] = set()
        self.phase: Literal["top", "down"] = "top"
        self.seen: set[str] = set()
        self.last: list[Unit] = []
        self.tab_state: str | None = None

    async def run(self) -> None:
        try:
            await self._to_top()
            self.phase = "down"
            await self._down()
        except _Stop as stop:
            self.reason = stop.reason
        except WheelUnanswered as unanswered:
            self.reason = "wheel_unanswered"
            self.tab_state = unanswered.tab_state
        except PageChanged:
            self.reason = "page_changed"
        # Sans molette, le document se lit encore : ce qu'il contient déjà est gardé.
        if self.reason == "wheel_unanswered" or (not self.kept and self.reason not in (None, "page_changed")):
            await self._salvage()
        if self.reason is None and self.stuck and any(unit.keyed and unit.text_len == 0 and unit.key in self.stuck for unit in self.kept):
            self.reason = "unrendered_turns"

    async def _salvage(self) -> None:
        """Un enregistrement arrêté avant le parcours garde au moins ce que la page montre."""
        try:
            _reading, window = await self._read()
        except (_Stop, PageChanged, WheelUnanswered):
            return
        merge(self.kept, window)

    # --- lecture ------------------------------------------------------------------------

    async def _read(self) -> tuple[Reading, list[Unit]]:
        reading = await self.driver.read()
        if self.first is None:
            self.first = reading
            self.extractor = extractor_for(reading.origin.canonical)
            if self.extractor is not None and not self.extractor.turns(reading.dom):
                self.extractor = None
            self.mode = "turns" if self.extractor is not None else "page"
            self.step_px = _clamp(int(_view_height(reading) * FIRST_STEP_FRACTION))
        elif reading.loader_id != self.first.loader_id or reading.origin != self.first.origin:
            raise _Stop("page_changed")
        if self.mode == "turns":
            assert self.extractor is not None
            window = turn_units(reading.dom, reading.origin, self.extractor, reading.within)
        else:
            window = page_units(reading.dom, reading.origin, reading.within)
        versions = _steady(self.last, window)
        self.last = window
        for unit in window:
            self.seen.update(_lines(unit))
        self.seen.difference_update(versions)
        return reading, window

    async def _wheel(self, dy: int) -> None:
        if self.ceilings.max_steps and self.steps >= self.ceilings.max_steps:
            raise _Stop("top_not_reached" if self.phase == "top" else "step_ceiling")
        self.steps += 1
        await self.driver.wheel(dy)
        await self.driver.pace()

    # --- jusqu'au début de la page --------------------------------------------------------

    async def _to_top(self) -> None:
        previous: tuple[Any, ...] | None = None
        stable = 0
        settled = False
        while True:
            reading, window = await self._read()
            signature = _signature(reading, window)
            stable = stable + 1 if signature == previous else 0
            previous = signature
            if stable >= STABLE_READS:
                if settled:
                    if not _at_top(reading, window):
                        raise _Stop("top_not_reached")
                    return
                # Un site qui charge l'historique en haut de page le charge pendant cette attente.
                await self.driver.settle()
                settled = True
                stable = 0
                previous = None
                continue
            await self._wheel(-self.step_px)

    # --- du début à la fin ------------------------------------------------------------------

    async def _down(self) -> None:
        reading, window = await self._read()
        window = await self._hydrated(reading, window)
        merge(self.kept, window)
        previous = _signature(reading, window)
        stable = 0
        settled = False
        while True:
            await self._wheel(self.step_px)
            reading, window = await self._read()
            window = await self._hydrated(reading, window)
            signature = _signature(reading, window)
            stable = stable + 1 if signature == previous else 0
            self._calibrate(previous, signature, reading)
            outcome = merge(self.kept, window)
            if outcome.gap:
                await self._back_off()
            previous = signature
            if self._oversized():
                raise _Stop("size_ceiling")
            if stable >= STABLE_READS:
                if settled:
                    if not _at_bottom(reading, window):
                        raise _Stop("bottom_not_reached")
                    return
                await self.driver.settle()
                settled = True
                stable = 0
                previous = None

    async def _back_off(self) -> None:
        """Un trou entre deux lectures : reculer d'un demi-pas pour retrouver le recouvrement, sinon l'enregistrement est incomplet."""
        half = max(MIN_STEP_PX, self.step_px // 2)
        await self._wheel(-half)
        reading, window = await self._read()
        window = await self._hydrated(reading, window)
        if merge(self.kept, window).gap:
            raise _Stop("gap")
        self.step_px = half

    async def _hydrated(self, reading: Reading, window: list[Unit]) -> list[Unit]:
        """Un tour qu'un site ne rend que près de la vue se lit un instant après son arrivée : attendre qu'il le soit."""
        for _attempt in range(HYDRATION_TRIES):
            empty = [unit for unit in window if unit.keyed and unit.text_len == 0 and _in_view(unit, reading.viewport)]
            if not empty:
                return window
            await self.driver.settle()
            reading, window = await self._read()
        self.stuck.update(unit.key for unit in window if unit.keyed and unit.text_len == 0 and _in_view(unit, reading.viewport))
        return window

    def _calibrate(self, before: tuple[Any, ...] | None, after: tuple[Any, ...], reading: Reading) -> None:
        """Régler le pas sur le déplacement mesuré d'un tour présent dans les deux lectures."""
        if before is None or before == after:
            return
        moved = _displacement(before, after)
        if moved is None or moved < 1:
            return
        ratio = moved / max(1, self.step_px)
        if 0.25 <= ratio <= 6:
            self.step_px = _clamp(int(_view_height(reading) * STEP_FRACTION / ratio))

    def _oversized(self) -> bool:
        return bool(self.ceilings.max_bytes) and sum(unit.text_len + 64 for unit in self.kept) > self.ceilings.max_bytes


def _clamp(value: int) -> int:
    return max(MIN_STEP_PX, min(MAX_STEP_PX, value))


def _scrolls_in_window(reading: Reading) -> bool:
    return reading.dom.content_height > reading.viewport.height + 2


def _main_scroller(reading: Reading) -> tuple[float, float, float] | None:
    """Le conteneur que la molette, tournée au centre de la vue, fait défiler : le plus grand qui couvre ce centre,
    sinon le plus grand qui occupe au moins le quart de la vue. Un menu ou un bloc de code qui défilent à part ne
    disent rien de la fin de la page."""
    view = reading.viewport
    x, y = view.x + view.width / 2, view.y + view.height / 2
    under: tuple[float, int] | None = None
    large: tuple[float, int] | None = None
    for index in reading.dom.scrollers:
        box = reading.dom.nodes[index].box
        if box is None:
            continue
        area = box.width * box.height
        if box.x <= x < box.right and box.y <= y < box.bottom and (under is None or area > under[0]):
            under = (area, index)
        if area >= view.width * view.height / 4 and (large is None or area > large[0]):
            large = (area, index)
    chosen = under or large
    return reading.dom.scrollers[chosen[1]] if chosen is not None else None


def _view_height(reading: Reading) -> float:
    scroller = _main_scroller(reading)
    return reading.viewport.height if scroller is None else min(reading.viewport.height, scroller[2])


def _at_top(reading: Reading, window: list[Unit]) -> bool:
    """Le début de la page est atteint : la fenêtre et le conteneur qui défile sont en haut ; sans rectangle de
    défilement, le premier tour touche le haut."""
    scroller = _main_scroller(reading)
    if scroller is not None and scroller[0] > EDGE_SLACK_PX:
        return False
    if _scrolls_in_window(reading):
        return reading.viewport.y <= 2
    if scroller is not None:
        return True
    first = next((unit for unit in window if unit.box is not None), None)
    return first is None or first.box.y >= -EDGE_SLACK_PX  # type: ignore[union-attr]


def _at_bottom(reading: Reading, window: list[Unit]) -> bool:
    """La fin de la page est atteinte : la fenêtre et le conteneur qui défile sont en bas ; sans rectangle de
    défilement, le dernier tour finit dans la vue."""
    scroller = _main_scroller(reading)
    if scroller is not None and scroller[0] + scroller[2] < scroller[1] - EDGE_SLACK_PX:
        return False
    if _scrolls_in_window(reading):
        return reading.viewport.y + reading.viewport.height >= reading.dom.content_height - 2
    if scroller is not None:
        return True
    last = next((unit for unit in reversed(window) if unit.box is not None), None)
    return last is None or last.box.bottom <= reading.viewport.height + EDGE_SLACK_PX  # type: ignore[union-attr]


def _in_view(unit: Unit, viewport: Box) -> bool:
    return unit.box is not None and unit.box.bottom > 0 and unit.box.y < viewport.height


def _signature(reading: Reading, window: list[Unit]) -> tuple[Any, ...]:
    """Ce qui bouge quand la page défile et ne bouge pas quand elle ne le peut plus : la fenêtre, les conteneurs qui
    défilent, les premiers tours et leur place."""
    head = tuple((unit.key, round(unit.box.y) if unit.box is not None else round(unit.pos)) for unit in window[:3])
    scrolls = tuple(round(reading.dom.scrollers[index][0]) for index in sorted(reading.dom.scrollers))
    scroller = _main_scroller(reading)
    return (reading.loader_id, len(window), round(reading.viewport.y), head, scrolls, None if scroller is None else scroller[0])


def _displacement(before: tuple[Any, ...], after: tuple[Any, ...]) -> float | None:
    if before[5] is not None and after[5] is not None:
        return abs(after[5] - before[5]) + abs(after[2] - before[2]) or None
    for key, y in before[3]:
        for other, z in after[3]:
            if key == other:
                return abs(z - y) + abs(after[2] - before[2])
    return abs(after[2] - before[2]) or None


def _lines(unit: Unit) -> list[str]:
    return [line for line in (" ".join(raw.split()) for raw in plain_text(unit.blocks).split("\n")) if line]


def _missing(seen: set[str], units: list[Unit]) -> int:
    """Le nombre de caractères que les lectures ont vus et que ce qui est gardé n'a pas."""
    kept = {line for unit in units for line in _lines(unit)}
    absent = seen - kept
    if not absent:
        return 0
    joined = "\n".join(kept)
    return sum(len(line) for line in absent if line not in joined)


# --- écriture ------------------------------------------------------------------------------


async def save_page(
    driver: PageDriver,
    *,
    today: Callable[[], str],
    fmt: Format = "markdown",
    ceilings: Ceilings | None = None,
    region: str | None = None,
) -> SavedPage:
    walk = _Walk(driver, ceilings or Ceilings(), region)
    await walk.run()
    assert walk.first is not None
    return _document(walk, fmt, today())


def _document(walk: _Walk, fmt: Format, day: str) -> SavedPage:
    assert walk.first is not None
    units = walk.kept
    tally = Tally()
    for unit in units:
        tally.add(unit.tally)
    if walk.reason is None and tally.partial:
        walk.reason = "partial_blocks"
    missing = _missing(walk.seen, units)
    if walk.reason is None and missing:
        walk.reason = "text_missing"
    complete = walk.reason is None
    turns = len(units) if walk.mode == "turns" else None
    header = _header(walk, day, complete, turns, missing)
    if fmt == "html":
        body, tally = _html_body(units, walk.mode == "turns", tally)
        text = _html_document(walk.first.title, header, body)
    else:
        text = _markdown_document(header, units, walk.mode == "turns")
    data = redact_text(text).encode("utf-8")
    not_saved = {"masked_fields": tally.masked, "frames_not_shown": tally.frames, "partial_blocks": tally.partial}
    if fmt == "html":
        not_saved["images_not_inlined"] = tally.images
    return SavedPage(
        data=data,
        blocks=sum(len(unit.blocks) for unit in units),
        turns=turns,
        extractor=walk.extractor.name if walk.extractor is not None else None,
        steps=walk.steps,
        complete=complete,
        reason=walk.reason,
        last_turn=len(units),
        not_saved=not_saved,
        missing_chars=missing,
        tab_state=walk.tab_state,
    )


def _header(walk: _Walk, day: str, complete: bool, turns: int | None, missing: int) -> list[tuple[str, str]]:
    assert walk.first is not None
    title = redact_text(bounded_text(walk.first.title, bounds.of("max_title_chars", TITLE_LIMIT)))
    rows = [
        ("source", sanitize_url(walk.first.url)),
        ("title", json.dumps(title, ensure_ascii=False)),
        ("saved", day),
        ("extractor", walk.extractor.name if walk.extractor is not None else "null"),
        ("turns", "null" if turns is None else str(turns)),
        ("complete", "true" if complete else "false"),
    ]
    if walk.region is not None:
        rows.append(("region", walk.region))
    if walk.reason is not None:
        rows.append(("incomplete_reason", walk.reason))
    if missing:
        rows.append(("missing_chars", str(missing)))
    if walk.tab_state is not None:
        rows.append(("tab_state", walk.tab_state))
    return rows


def _turn_title(rank: int, unit: Unit, shift: int = 0) -> str:
    role = unit.role or "turn"
    suffix = f" — {unit.variant}" if unit.variant else ""
    return f"{rank}. {role}{suffix}"


@bounds.deep_recursion(RENDER_NODES)
def _markdown_document(header: list[tuple[str, str]], units: list[Unit], turns: bool) -> str:
    parts = ["---\n" + "\n".join(f"{key}: {value}" for key, value in header) + "\n---"]
    if turns:
        for rank, unit in enumerate(units, start=1):
            body = render_markdown_blocks(unit.blocks, heading_shift=2) or i18n.say("mark_turn_without_text")
            parts.append(f"## {_turn_title(rank, unit)}\n\n{body}")
    else:
        body = render_markdown_blocks([block for unit in units for block in unit.blocks])
        if body:
            parts.append(body)
    return "\n\n".join(parts) + "\n"


@bounds.deep_recursion(RENDER_NODES)
def _html_body(units: list[Unit], turns: bool, tally: Tally) -> tuple[str, Tally]:
    budget = bounds.of("save_page_max_images_total_chars", MAX_HTML_IMAGE_CHARS) or sys.maxsize
    dropped = Tally(masked=tally.masked, frames=tally.frames, images=tally.images, partial=tally.partial)
    sections = []
    for rank, unit in enumerate(units, start=1):
        blocks, budget, extra = _limit_images(unit.blocks, budget)
        dropped.images += extra
        content = render_html_blocks(blocks, heading_shift=2 if turns else 0)
        if turns:
            role = unit.role or "turn"
            sections.append(
                f'<section class="turn" data-role="{_attribute(role)}"><h2>{_attribute(_turn_title(rank, unit))}</h2>\n{content}\n</section>'
            )
        else:
            sections.append(content)
    return "\n".join(sections), dropped


def _html_document(title: str, header: list[tuple[str, str]], body: str) -> str:
    clean = html.escape(redact_text(bounded_text(title, bounds.of("max_title_chars", TITLE_LIMIT))))
    meta = "".join(f"<li><b>{html.escape(key)}</b> {html.escape(value)}</li>" for key, value in header)
    return (
        "<!doctype html>\n<html><head><meta charset=\"utf-8\">"
        f'<meta http-equiv="Content-Security-Policy" content="{HTML_POLICY}">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f"<title>{clean}</title><style>{HTML_STYLE}</style></head><body>\n"
        f'<header><h1>{clean}</h1><ul class="meta">{meta}</ul></header>\n{body}\n</body></html>\n'
    )


def _attribute(value: str) -> str:
    return html.escape(value, quote=True)


def _limit_images(blocks: list[tuple[Any, ...]], budget: int) -> tuple[list[tuple[Any, ...]], int, int]:
    """Les blocs dont les images en `data:` tiennent dans ce qui reste du plafond, et le nombre d'images laissées de côté."""
    dropped = 0

    def inline(run: list[Any]) -> list[Any]:
        nonlocal budget, dropped
        out: list[Any] = []
        for item in run:
            if isinstance(item, str):
                out.append(item)
            elif item[0] == "img" and item[2]:
                if len(item[2]) <= budget:
                    budget -= len(item[2])
                    out.append(item)
                else:
                    dropped += 1
                    out.append(("img", item[1], None))
            elif item[0] in ("strong", "em"):
                out.append((item[0], inline(item[1])))
            elif item[0] == "a":
                out.append(("a", item[1], inline(item[2])))
            else:
                out.append(item)
        return out

    def block(item: tuple[Any, ...]) -> tuple[Any, ...]:
        kind = item[0]
        if kind == "p":
            return ("p", inline(item[1]))
        if kind == "h":
            return ("h", item[1], inline(item[2]))
        if kind == "list":
            return ("list", item[1], [[block(inner) for inner in entry] for entry in item[2]])
        if kind == "quote":
            return ("quote", [block(inner) for inner in item[1]])
        if kind == "table":
            return ("table", [[(header, [block(inner) for inner in cell]) for header, cell in row] for row in item[1]])
        return item

    return [block(item) for item in blocks], budget, dropped


def summary(saved: SavedPage) -> dict[str, Any]:
    """Les champs du résultat de l'outil : des nombres et des mots du serveur, jamais un texte de la page."""
    fields: dict[str, Any] = {
        "bytes": len(saved.data),
        "blocks": saved.blocks,
        "turns": saved.turns,
        "extractor": saved.extractor,
        "steps": saved.steps,
        "complete": saved.complete,
        "not_saved": dict(saved.not_saved),
    }
    if saved.tab_state is not None:
        fields["tab_state"] = saved.tab_state
    if not saved.complete:
        fields["incomplete_reason"] = saved.reason
        fields["last_turn"] = saved.last_turn
        if saved.missing_chars:
            fields["missing_chars"] = saved.missing_chars
    return fields
