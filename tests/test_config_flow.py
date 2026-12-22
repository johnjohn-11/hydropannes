"""End-to-end config-flow tests using pytest-homeassistant-custom-component.

These drive the real Home Assistant flow machinery (unlike the model unit tests, which stub the coordinator). The Hydro-Québec API is never contacted:
validate_lieu_conso, search_lieux_conso and async_setup_entry are patched, and the lookup parsing tests answer through aioclient_mock, so no socket is opened.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import patch

from homeassistant import config_entries
from homeassistant.data_entry_flow import FlowResultType, InvalidData
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.hydropannes.api import Location
from custom_components.hydropannes.api.const import API_URL, SEARCH_URL
from custom_components.hydropannes.config_flow import (
    AmbiguousAddress,
    CannotConnect,
    InvalidFormat,
    InvalidLieuConso,
    search_lieux_conso,
    validate_lieu_conso,
)
from custom_components.hydropannes.const import (
    CONF_CODE_POSTAL,
    CONF_LIEU_CONSO,
    CONF_NOM_LIEU,
    CONF_NUMERO_CIVIQUE,
    DOMAIN,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

_VALIDATE = "custom_components.hydropannes.config_flow.validate_lieu_conso"
_SETUP = "custom_components.hydropannes.async_setup_entry"
_SEARCH = "custom_components.hydropannes.config_flow.search_lieux_conso"


@pytest.fixture(autouse=True)
def _auto_enable_custom_integrations(enable_custom_integrations):
    """Allow Home Assistant to load this custom integration during tests."""
    yield


async def _start(hass: HomeAssistant, path: str):
    """Open the setup flow and pick a path from its menu."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.MENU
    return await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": path})


def _lieu(numero: str, appartement: str = "") -> Location:
    """Build one lookup result as the client returns it."""
    return Location.from_dict(_lieu_data(numero, appartement))


def _lieu_data(numero: str, appartement: str = "") -> dict:
    """Build one lookup result shaped like the API's answer."""
    rue = "75, boulevard René-Lévesque Ouest"
    return {
        "lieuConsommation": numero,
        "adresseFormateePourChoixRue": f"{rue}, Montréal",
        "adresseFormateePourChoixAppartementFr": f"{appartement}-{rue}" if appartement else rue,
        "adresseCompleteFr": f"{rue}, Montréal, Qc H2Z&nbsp;1A4",
        "eligible": True,
    }


async def test_user_flow_creates_entry(hass: HomeAssistant) -> None:
    """A valid number creates a config entry titled with the location name."""
    result = await _start(hass, "numero")
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "numero"

    with (
        patch(_VALIDATE, return_value=None),
        patch(_SETUP, return_value=True),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_LIEU_CONSO: "0123456789", CONF_NOM_LIEU: "Maison"},
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    # The supplied name becomes the entry title and is not copied into data.
    assert result["title"] == "Maison"
    assert result["data"] == {CONF_LIEU_CONSO: "0123456789"}
    assert CONF_NOM_LIEU not in result["data"]


async def test_user_flow_strips_whitespace(hass: HomeAssistant) -> None:
    """Leading/trailing whitespace on the number is stripped before storage."""
    result = await _start(hass, "numero")
    with (
        patch(_VALIDATE, return_value=None) as validate,
        patch(_SETUP, return_value=True),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_LIEU_CONSO: "  0123456789  ", CONF_NOM_LIEU: "Maison"},
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_LIEU_CONSO] == "0123456789"
    # validate_lieu_conso receives the already-stripped number.
    assert validate.call_args.args[1] == "0123456789"


async def test_user_flow_strips_name(hass: HomeAssistant) -> None:
    """The name is stripped before it becomes the title, and a blank one is refused."""
    result = await _start(hass, "numero")
    with pytest.raises(InvalidData):
        await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_LIEU_CONSO: "0123456789", CONF_NOM_LIEU: "   "}
        )

    with patch(_VALIDATE, return_value=None), patch(_SETUP, return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_LIEU_CONSO: "0123456789", CONF_NOM_LIEU: "  Maison "}
        )
        await hass.async_block_till_done()

    assert result["title"] == "Maison"


async def test_user_flow_bad_format_skips_unique_id(hass: HomeAssistant) -> None:
    """A malformed number is refused before the flow claims it as unique id or calls the API."""
    result = await _start(hass, "numero")
    with patch(_VALIDATE) as validate:
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_LIEU_CONSO: "123", CONF_NOM_LIEU: "Maison"}
        )

    assert result["errors"] == {CONF_LIEU_CONSO: "invalid_format"}
    assert validate.call_count == 0
    flow = hass.config_entries.flow.async_get(result["flow_id"])
    assert flow["context"].get("unique_id") is None


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        pytest.param(InvalidFormat, {CONF_LIEU_CONSO: "invalid_format"}, id="format_invalide"),
        pytest.param(CannotConnect, {"base": "cannot_connect"}, id="reseau"),
        pytest.param(InvalidLieuConso, {"base": "invalid_lieu"}, id="lieu_invalide"),
    ],
)
async def test_user_flow_errors(hass: HomeAssistant, error, expected) -> None:
    """Each validation failure maps to the right form error and re-shows it."""
    result = await _start(hass, "numero")
    with patch(_VALIDATE, side_effect=error):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_LIEU_CONSO: "0123456789", CONF_NOM_LIEU: "Maison"},
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == expected


async def test_user_flow_duplicate_aborts(hass: HomeAssistant) -> None:
    """Configuring a number that already exists aborts the flow."""
    MockConfigEntry(
        domain=DOMAIN,
        unique_id="0123456789",
        data={CONF_LIEU_CONSO: "0123456789"},
        version=2,
    ).add_to_hass(hass)

    result = await _start(hass, "numero")
    with patch(_VALIDATE, return_value=None):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_LIEU_CONSO: "0123456789", CONF_NOM_LIEU: "Chalet"},
        )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_address_flow_single_match(hass: HomeAssistant) -> None:
    """One match skips the choice and suggests the street address as the name."""
    result = await _start(hass, "adresse")
    assert result["step_id"] == "adresse"

    with patch(_SEARCH, return_value=[_lieu("0502021502")]) as search:
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_CODE_POSTAL: "h2z1a4", CONF_NUMERO_CIVIQUE: " 75 "},
        )

    # The postal code reaches the lookup in the only form it accepts.
    assert search.call_args.args[1:] == ("H2Z 1A4", "75", "")
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "nom"
    assert result["description_placeholders"] == {
        "adresse": "75, boulevard René-Lévesque Ouest, Montréal, Qc H2Z 1A4",
        "lieu_consommation": "0502021502",
    }
    suggested = {
        str(key): key.description["suggested_value"]
        for key in result["data_schema"].schema
        if key.description
    }
    assert suggested == {CONF_NOM_LIEU: "75, boulevard René-Lévesque Ouest, Montréal"}

    with patch(_SETUP, return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_NOM_LIEU: "Maison"}
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Maison"
    assert result["data"] == {CONF_LIEU_CONSO: "0502021502"}
    assert result["result"].unique_id == "0502021502"


async def test_address_flow_several_matches(hass: HomeAssistant) -> None:
    """Several matches show a choice list before naming."""
    result = await _start(hass, "adresse")
    with patch(_SEARCH, return_value=[_lieu("1111111111", "1"), _lieu("2222222222", "2")]):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_CODE_POSTAL: "H2Z 1A4", CONF_NUMERO_CIVIQUE: "75"},
        )

    assert result["step_id"] == "choix"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_LIEU_CONSO: "2222222222"}
    )
    assert result["step_id"] == "nom"

    with patch(_SETUP, return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_NOM_LIEU: "Logement 2"}
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_LIEU_CONSO: "2222222222"}


@pytest.mark.parametrize(
    ("search", "code_postal", "expected"),
    [
        pytest.param(
            {"return_value": []}, "H2Z 1A4", {"base": "adresse_introuvable"}, id="introuvable"
        ),
        pytest.param(
            {"side_effect": AmbiguousAddress}, "H2Z 1A4", {"base": "adresse_ambigue"}, id="ambigue"
        ),
        pytest.param(
            {"side_effect": CannotConnect}, "H2Z 1A4", {"base": "cannot_connect"}, id="reseau"
        ),
        pytest.param(
            {"return_value": []},
            "H2Z 1A",
            {CONF_CODE_POSTAL: "invalid_code_postal"},
            id="code_postal_invalide",
        ),
    ],
)
async def test_address_flow_errors(hass: HomeAssistant, search, code_postal, expected) -> None:
    """Each lookup failure re-shows the address form with the right error."""
    result = await _start(hass, "adresse")
    with patch(_SEARCH, **search):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_CODE_POSTAL: code_postal, CONF_NUMERO_CIVIQUE: "75"},
        )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "adresse"
    assert result["errors"] == expected


async def test_address_flow_duplicate_aborts(hass: HomeAssistant) -> None:
    """A found number that is already configured aborts before asking for a name."""
    MockConfigEntry(
        domain=DOMAIN,
        unique_id="0502021502",
        data={CONF_LIEU_CONSO: "0502021502"},
        version=2,
    ).add_to_hass(hass)

    result = await _start(hass, "adresse")
    with patch(_SEARCH, return_value=[_lieu("0502021502")]):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            {CONF_CODE_POSTAL: "H2Z 1A4", CONF_NUMERO_CIVIQUE: "75"},
        )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_search_lieux_conso_parses_answer(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The lookup drops ineligible and duplicate locations and sends the address as query parameters."""
    aioclient_mock.get(
        SEARCH_URL,
        json=[
            _lieu_data("0502021502"),
            _lieu_data("0502021502"),
            {**_lieu_data("3333333333"), "eligible": False},
            {"lieuConsommation": "abc"},
        ],
    )

    lieux = await search_lieux_conso(hass, "H2Z 1A4", "75", "")

    assert [lieu.id for lieu in lieux] == ["0502021502"]
    params = aioclient_mock.mock_calls[0][1].query
    assert params["codePostal"] == "H2Z 1A4"
    assert params["numeroCivique"] == "75"


@pytest.mark.parametrize(
    ("status", "body", "error"),
    [
        pytest.param(400, {"error": {"code": "BSSP0001"}}, AmbiguousAddress, id="doublons"),
        pytest.param(400, {"error": {"code": "AUTRE"}}, CannotConnect, id="autre_code_400"),
        pytest.param(
            500, {"error": {"code": "INTERNAL_SERVER_ERROR"}}, CannotConnect, id="erreur_500"
        ),
        pytest.param(200, {"inattendu": True}, CannotConnect, id="reponse_inattendue"),
    ],
)
async def test_search_lieux_conso_errors(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, status, body, error
) -> None:
    """Error answers map to the exceptions the address step turns into form errors."""
    aioclient_mock.get(SEARCH_URL, status=status, json=body)

    with pytest.raises(error):
        await search_lieux_conso(hass, "H2Z 1A4", "75", "")


async def test_validate_lieu_conso_accepts_a_known_number(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A number the API answers with a payload is accepted."""
    aioclient_mock.get(API_URL.format("0123456789"), json=[{"etat": "A"}])

    await validate_lieu_conso(hass, "0123456789")


@pytest.mark.parametrize(
    ("mock_kwargs", "error"),
    [
        pytest.param({"json": []}, InvalidLieuConso, id="reponse_vide"),
        pytest.param({"status": 503}, CannotConnect, id="http_503"),
        pytest.param({"exc": TimeoutError()}, CannotConnect, id="delai"),
    ],
)
async def test_validate_lieu_conso_errors(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, mock_kwargs, error
) -> None:
    """Each API answer maps to the exception the number step turns into a form error."""
    aioclient_mock.get(API_URL.format("0123456789"), **mock_kwargs)

    with pytest.raises(error):
        await validate_lieu_conso(hass, "0123456789")


async def test_validate_lieu_conso_rejects_a_malformed_number(hass: HomeAssistant) -> None:
    """A number that is not 10 digits is refused without calling the API."""
    with pytest.raises(InvalidFormat):
        await validate_lieu_conso(hass, "123")


async def test_reconfigure_updates_number(hass: HomeAssistant) -> None:
    """Reconfigure replaces the number and unique_id on the same entry."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="0123456789",
        data={CONF_LIEU_CONSO: "0123456789"},
        title="Maison",
        version=2,
    )
    entry.add_to_hass(hass)

    result = await entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"

    with (
        patch(_VALIDATE, return_value=None),
        patch(_SETUP, return_value=True),
    ):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_LIEU_CONSO: "9876543210"}
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data[CONF_LIEU_CONSO] == "9876543210"
    assert entry.unique_id == "9876543210"
    # The friendly name lives in the title and is untouched by reconfigure.
    assert entry.title == "Maison"


async def test_reconfigure_to_other_entry_number_aborts(hass: HomeAssistant) -> None:
    """Reconfiguring to a number owned by another entry is blocked."""
    other = MockConfigEntry(
        domain=DOMAIN,
        unique_id="1111111111",
        data={CONF_LIEU_CONSO: "1111111111"},
        version=2,
    )
    other.add_to_hass(hass)
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="0123456789",
        data={CONF_LIEU_CONSO: "0123456789"},
        version=2,
    )
    entry.add_to_hass(hass)

    result = await entry.start_reconfigure_flow(hass)
    with patch(_VALIDATE, return_value=None):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_LIEU_CONSO: "1111111111"}
        )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    # Original entry is unchanged.
    assert entry.data[CONF_LIEU_CONSO] == "0123456789"
