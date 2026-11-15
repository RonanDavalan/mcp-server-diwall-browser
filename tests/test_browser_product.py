"""La famille que le profil déclare et le produit que le serveur trouve : deux faits que le serveur dit, sans les confondre."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mcp_server_diwall_browser import browser_product
from mcp_server_diwall_browser.browser import check_profile_dir, default_data_dirs
from mcp_server_diwall_browser.operator_profile import BrowserSettings
from mcp_server_diwall_browser.output import ToolError

OPERA_UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0.0.0 Safari/537.36 OPR/140.0.0.0"
CHROME_UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/157.0.0.0 Safari/537.36"


def write_local_state(profile_dir: Path, keys: tuple[str, ...]) -> None:
    profile_dir.mkdir(parents=True, exist_ok=True)
    (profile_dir / "Local State").write_text(json.dumps({key: {} for key in keys}))


def test_the_profile_accepts_opera_as_a_family() -> None:
    assert BrowserSettings(family="opera", profile_dir="/srv/p").family == "opera"
    with pytest.raises(ValueError):
        BrowserSettings(family="firefox", profile_dir="/srv/p")


def test_opera_keeps_its_default_profile_under_the_config_directory(tmp_path: Path) -> None:
    assert default_data_dirs("opera", str(tmp_path)) == [str(tmp_path / ".config" / "opera")]
    default = tmp_path / ".config" / "opera"
    default.mkdir(parents=True)
    with pytest.raises(ToolError) as caught:
        check_profile_dir("opera", str(default), str(tmp_path))
    assert caught.value.code == "profile_dir_is_default"


def test_the_user_agent_names_opera_only_by_its_token() -> None:
    assert browser_product.brand_of_user_agent(OPERA_UA) == "opera"
    assert browser_product.brand_of_user_agent(CHROME_UA) is None
    assert browser_product.brand_of_user_agent("") is None
    assert browser_product.brand_of_user_agent("Mozilla/5.0 SOPR/1 Chrome/1") is None


def test_a_profile_directory_carries_the_mark_of_the_product_that_wrote_it(tmp_path: Path) -> None:
    write_local_state(tmp_path / "opera", ("browserjs", "earlybird", "os_crypt"))
    write_local_state(tmp_path / "brave", ("brave", "os_crypt"))
    write_local_state(tmp_path / "chromium", ("legacy", "os_crypt", "profile"))
    assert browser_product.brand_of_profile_dir(str(tmp_path / "opera")) == "opera"
    assert browser_product.brand_of_profile_dir(str(tmp_path / "brave")) == "brave"
    assert browser_product.brand_of_profile_dir(str(tmp_path / "chromium")) is None


@pytest.mark.parametrize("opera_file", ["browser.js", "partner_speeddials.json", "default_partner_content.json"])
def test_an_opera_directory_is_known_before_it_has_a_local_state(tmp_path: Path, opera_file: str) -> None:
    # Mesuré sur Opera 140 : le dossier reçoit ces fichiers dès le démarrage, `Local State` seulement plus tard ; un navigateur
    # arrêté entre les deux laisse un dossier d'Opera sans la clé qui le dit.
    fresh = tmp_path / "opera"
    (fresh / "Default").mkdir(parents=True)
    (fresh / opera_file).write_text("{}")
    assert not (fresh / "Local State").exists()
    assert browser_product.brand_of_profile_dir(str(fresh)) == "opera"


def test_the_files_of_a_chromium_profile_carry_no_mark_without_a_local_state(tmp_path: Path) -> None:
    chromium = tmp_path / "chromium"
    (chromium / "Default").mkdir(parents=True)
    for name in ("SingletonLock", "SingletonSocket", "BrowserMetrics-spare.pma", "Crash Reports"):
        (chromium / name).write_text("")
    assert browser_product.brand_of_profile_dir(str(chromium)) is None


def test_a_directory_without_a_readable_mark_has_none(tmp_path: Path) -> None:
    assert browser_product.brand_of_profile_dir(str(tmp_path / "absent")) is None
    (tmp_path / "empty").mkdir()
    assert browser_product.brand_of_profile_dir(str(tmp_path / "empty")) is None
    broken = tmp_path / "broken"
    broken.mkdir()
    (broken / "Local State").write_text("{not json")
    assert browser_product.brand_of_profile_dir(str(broken)) is None
    as_list = tmp_path / "list"
    as_list.mkdir()
    (as_list / "Local State").write_text("[\"browserjs\"]")
    assert browser_product.brand_of_profile_dir(str(as_list)) is None
    as_dir = tmp_path / "dir"
    (as_dir / "Local State").mkdir(parents=True)
    assert browser_product.brand_of_profile_dir(str(as_dir)) is None


def test_the_gap_between_the_declared_family_and_the_product_is_a_sentence_not_a_refusal() -> None:
    assert browser_product.family_gap("chromium", OPERA_UA) is not None
    assert "Opera" in browser_product.family_gap("chromium", OPERA_UA)  # type: ignore[operator]
    assert "chromium" in browser_product.family_gap("chromium", OPERA_UA)  # type: ignore[operator]
    gap = browser_product.family_gap("opera", CHROME_UA)
    assert gap is not None and "opera" in gap
    assert browser_product.family_gap("opera", OPERA_UA) is None
    assert browser_product.family_gap("chromium", CHROME_UA) is None
    assert browser_product.family_gap("opera", "") is None
    assert browser_product.family_gap("opera", None) is None


def test_the_refusal_names_the_product_and_the_way_out() -> None:
    message = browser_product.other_product_message("/srv/profil", "chromium", "opera")
    assert "/srv/profil" in message and "Opera" in message and "chromium" in message
    assert "browser.family" in message and "browser.profile_dir" in message
    assert browser_product.brand_of_profile_dir("/srv/profil") is None
