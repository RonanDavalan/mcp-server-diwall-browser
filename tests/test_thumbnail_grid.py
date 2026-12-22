"""Une grille de vignettes sur le banc sans navigateur : le conteneur cliquable d'une image a un repère qui porte son nom.

Un conteneur sans rôle (``generic``) qui enveloppe une image n'a pas de nom d'accessibilité ; le modèle ne peut ni le désigner
ni savoir quelle vignette il ouvre. Le repère existe quand le conteneur est cliquable ou atteint par ``Tab`` et qu'aucun
contrôle déjà repéré ne le contient ni ne s'y trouve ; son nom est celui que la page donne au conteneur, à l'image ou au lien.
"""

from __future__ import annotations

from fixtures.page_model import El, Page, link, text
from test_perception import built

from mcp_server_diwall_browser import perception


def picture(alt: str, box: tuple[float, float, float, float]) -> El:
    return El("IMG", attrs={"alt": alt}, role="image", name=alt, box=box)


def cell(
    *children: El,
    box: tuple[float, float, float, float],
    attrs: dict[str, str] | None = None,
    clickable: bool = False,
    ax_name: str = "",
) -> El:
    return El("DIV", attrs=attrs or {}, role="generic", name=ax_name, box=box, clickable=clickable, children=list(children))


def marks(page: Page) -> list[dict[str, object]]:
    return [element.public for element in built(page).elements]


def test_a_clickable_container_of_an_image_is_marked_with_the_name_of_the_image() -> None:
    page = Page("Grille", [cell(picture("Photo A, un chat", (10, 10, 100, 100)), box=(10, 10, 100, 100), clickable=True)])
    (only,) = marks(page)
    assert only["role"] == "generic" and only["name"] == "Photo A, un chat" and only["clickable_generic"] is True


def test_a_container_reached_by_tab_is_marked_even_when_the_page_listens_elsewhere() -> None:
    page = Page("Grille", [cell(picture("Photo B, un chien", (10, 10, 100, 100)), box=(10, 10, 100, 100), attrs={"tabindex": "0"})])
    (only,) = marks(page)
    assert only["role"] == "generic" and only["name"] == "Photo B, un chien" and only["clickable_generic"] is True


def test_the_label_the_page_gives_the_container_wins_over_the_alt_of_its_image() -> None:
    page = Page(
        "Grille",
        [cell(picture("", (10, 10, 100, 100)), box=(10, 10, 100, 100), attrs={"tabindex": "0", "aria-label": "Vidéo D, la mer"})],
    )
    (only,) = marks(page)
    assert only["name"] == "Vidéo D, la mer"


def test_a_container_that_nothing_names_is_still_marked_with_an_empty_name() -> None:
    page = Page("Grille", [cell(picture("", (10, 10, 100, 100)), box=(10, 10, 100, 100), attrs={"tabindex": "0"})])
    (only,) = marks(page)
    assert only["name"] == "" and only["clickable_generic"] is True


def test_a_negative_tabindex_is_not_a_control() -> None:
    page = Page("Grille", [cell(picture("Photo", (10, 10, 100, 100)), box=(10, 10, 100, 100), attrs={"tabindex": "-1"})])
    assert marks(page) == []


def test_an_image_in_a_container_nobody_listens_to_has_no_mark() -> None:
    page = Page("Grille", [cell(picture("Décor F", (10, 10, 100, 100)), box=(10, 10, 100, 100))])
    assert marks(page) == []


def test_a_link_in_a_container_is_the_only_mark() -> None:
    inner = El("A", attrs={"href": "#c"}, role="link", name="Photo C, un arbre", box=(10, 10, 100, 100), clickable=True, children=[picture("Photo C, un arbre", (10, 10, 100, 100))])
    page = Page("Grille", [cell(inner, box=(10, 10, 100, 100), attrs={"tabindex": "0"}, clickable=True)])
    assert [(item["role"], item["name"]) for item in marks(page)] == [("link", "Photo C, un arbre")]


def test_a_container_that_holds_a_button_is_not_marked_twice() -> None:
    inner = El("BUTTON", attrs={"type": "button"}, role="button", name="Aimer", box=(20, 20, 30, 20), clickable=True, children=[text("Aimer", (20, 20, 30, 16))])
    page = Page("Grille", [cell(picture("Photo", (10, 10, 100, 100)), inner, box=(10, 10, 100, 100), attrs={"tabindex": "0"})])
    assert [item["role"] for item in marks(page)] == ["button"]


def test_text_in_a_tab_stop_that_holds_no_image_has_no_mark() -> None:
    page = Page("Grille", [cell(text("Bonjour", (10, 10, 60, 16)), box=(10, 10, 100, 100), attrs={"tabindex": "0"})])
    assert marks(page) == []


def test_a_grid_of_six_cells_marks_the_five_controls_and_not_the_decoration() -> None:
    cells = [
        cell(picture("Photo A, un chat", (10, 10, 100, 100)), box=(10, 10, 100, 100), clickable=True),
        cell(picture("Photo B, un chien", (120, 10, 100, 100)), box=(120, 10, 100, 100), attrs={"tabindex": "0"}),
        cell(link("Photo C, un arbre", (230, 10, 100, 100)), box=(230, 10, 100, 100)),
        cell(picture("", (10, 120, 100, 100)), box=(10, 120, 100, 100), attrs={"tabindex": "0", "aria-label": "Vidéo D, la mer"}),
        cell(picture("", (120, 120, 100, 100)), box=(120, 120, 100, 100), attrs={"tabindex": "0"}),
        cell(picture("Décor F", (230, 120, 100, 100)), box=(230, 120, 100, 100)),
    ]
    assert [item["name"] for item in marks(Page("Grille", cells))] == [
        "Photo A, un chat",
        "Photo B, un chien",
        "Photo C, un arbre",
        "Vidéo D, la mer",
        "",
    ]


def test_the_name_the_container_shows_is_the_cleaned_text_of_its_sources() -> None:
    page = Page(
        "Grille",
        [cell(picture("  Photo​  A \n un chat ", (10, 10, 100, 100)), box=(10, 10, 100, 100), attrs={"tabindex": "0"})],
    )
    (only,) = marks(page)
    assert only["name"] == "Photo A un chat"


def test_the_identity_of_the_container_stays_the_name_the_browser_gives_it() -> None:
    result = built(Page("Grille", [cell(picture("Photo A, un chat", (10, 10, 100, 100)), box=(10, 10, 100, 100), attrs={"tabindex": "0"})]))
    (element,) = result.elements
    assert element.name == "Photo A, un chat"
    assert element.name_hash == perception.name_hash("")


def test_a_container_the_browser_already_names_keeps_its_name_and_is_marked() -> None:
    page = Page("Grille", [cell(picture("", (10, 10, 100, 100)), box=(10, 10, 100, 100), attrs={"tabindex": "0"}, ax_name="Vidéo D, la mer")])
    (only,) = marks(page)
    assert only["name"] == "Vidéo D, la mer" and only["clickable_generic"] is True


def chip(label: str, box: tuple[float, float, float, float], *extra: El, attrs: dict[str, str] | None = None) -> El:
    inner = El("SPAN", role="generic", box=box, children=[text(label, box)])
    return cell(inner, *extra, box=box, attrs={"tabindex": "0"} if attrs is None else attrs, clickable=True)


def test_a_clickable_tab_stop_with_only_text_is_named_by_it() -> None:
    page = Page("Saisie", [chip("DeepThink", (10, 10, 106, 34)), chip("Search", (130, 10, 83, 34))])
    result = built(page)
    assert [element.name for element in result.elements] == ["DeepThink", "Search"]
    assert [element.name_hash for element in result.elements] == [perception.name_hash("")] * 2


def test_a_long_text_does_not_become_the_name_of_a_tab_stop() -> None:
    page = Page("Saisie", [chip("mot " * 100, (10, 10, 300, 200))])
    (only,) = marks(page)
    assert only["name"] == ""


def test_a_clickable_container_that_tab_does_not_reach_keeps_no_name_from_its_text() -> None:
    page = Page("Saisie", [chip("Carte entière", (10, 10, 100, 100), attrs={})])
    (only,) = marks(page)
    assert only["name"] == ""


def test_a_tab_stop_that_holds_a_control_takes_no_name_from_its_text() -> None:
    inner = El("BUTTON", attrs={"type": "button"}, role="button", name="Aimer", box=(20, 20, 30, 20), clickable=True, children=[text("Aimer", (20, 20, 30, 16))])
    page = Page("Saisie", [chip("Zone", (10, 10, 100, 100), inner)])
    assert [item["name"] for item in marks(page)] == ["", "Aimer"]
