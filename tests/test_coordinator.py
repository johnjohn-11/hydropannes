"""Coordinator tests using pytest-homeassistant-custom-component.

Covers adaptive polling, change detection/history, and the retry/error paths, driving the real coordinator against a stubbed API (aioclient_mock).
"""

from __future__ import annotations

from datetime import timedelta
import logging
from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import UpdateFailed
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry, async_capture_events

from custom_components.hydropannes.api.const import API_URL
from custom_components.hydropannes.const import (
    CONF_LIEU_CONSO,
    CONF_NOM_LIEU,
    DOMAIN,
    EVENT_DATA_CHANGED,
    UPDATE_INTERVAL,
)
from custom_components.hydropannes.coordinator import (
    ACTIVE_OUTAGE_UPDATE_INTERVAL,
    MAX_RETRIES,
    HydroPannesDataUpdateCoordinator,
)

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

LIEU = "0123456789"

ACTIVE_PAYLOAD = [
    {
        "etat": "N",
        "idLieuConso": LIEU,
        "interruptions": [
            {"dateDebut": "2024-01-01T00:00:00-05:00", "interruptionPlanifiee": False}
        ],
    }
]
IDLE_PAYLOAD = [{"etat": "A", "idLieuConso": LIEU, "interruptions": []}]


@pytest.fixture(autouse=True)
def _auto_enable_custom_integrations(enable_custom_integrations):
    """Allow Home Assistant to load this custom integration during tests."""
    yield


def _coordinator(hass: HomeAssistant) -> HydroPannesDataUpdateCoordinator:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=LIEU,
        data={CONF_LIEU_CONSO: LIEU, CONF_NOM_LIEU: "Maison"},
    )
    entry.add_to_hass(hass)
    return HydroPannesDataUpdateCoordinator(hass, entry)


class _FakeResponse:
    """Async context manager standing in for an aiohttp response."""

    def __init__(self, status: int, payload: object = None) -> None:
        self.status = status
        self._payload = payload

    async def __aenter__(self) -> _FakeResponse:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def json(self, **_kwargs: object) -> object:
        return self._payload


async def test_polling_speeds_up_during_active_outage(hass: HomeAssistant, aioclient_mock) -> None:
    """An active outage switches the coordinator to the fast interval."""
    aioclient_mock.get(API_URL.format(LIEU), json=ACTIVE_PAYLOAD)
    coordinator = _coordinator(hass)

    await coordinator._async_update_data()

    assert coordinator.update_interval == timedelta(seconds=ACTIVE_OUTAGE_UPDATE_INTERVAL)


async def test_polling_uses_normal_interval_without_outage(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """No active outage keeps the coordinator on the normal interval."""
    aioclient_mock.get(API_URL.format(LIEU), json=IDLE_PAYLOAD)
    coordinator = _coordinator(hass)

    await coordinator._async_update_data()

    assert coordinator.update_interval == timedelta(seconds=UPDATE_INTERVAL)


async def test_polling_speeds_up_when_the_outage_has_no_detail_yet(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """A location without power is polled fast even while no interruption is listed."""
    payload = [{"etat": "N", "idLieuConso": LIEU, "interruptions": []}]
    aioclient_mock.get(API_URL.format(LIEU), json=payload)
    coordinator = _coordinator(hass)

    await coordinator._async_update_data()

    assert coordinator.update_interval == timedelta(seconds=ACTIVE_OUTAGE_UPDATE_INTERVAL)


async def test_status_change_time(hass: HomeAssistant, aioclient_mock, freezer) -> None:
    """Only a change of the overall status moves the time, not the first poll, a failed one or an unknown status."""
    coordinator = _coordinator(hass)
    url = API_URL.format(LIEU)

    async def poll(**answer: object) -> None:
        freezer.tick(180)
        aioclient_mock.clear_requests()
        aioclient_mock.get(url, **answer)
        with patch("custom_components.hydropannes.api.client.asyncio.sleep"):
            await coordinator.async_refresh()

    await poll(json=IDLE_PAYLOAD)
    assert coordinator.status_changed_at is None

    await poll(json=ACTIVE_PAYLOAD)
    changed = coordinator.status_changed_at
    assert changed == dt_util.utcnow()

    await poll(json=ACTIVE_PAYLOAD)
    await poll(status=500)
    await poll(json=[{"etat": "?", "idLieuConso": LIEU, "interruptions": []}])
    await poll(json=ACTIVE_PAYLOAD)
    assert coordinator.status_changed_at == changed

    await poll(status=500)
    await poll(json=IDLE_PAYLOAD)
    assert coordinator.status_changed_at == dt_util.utcnow()


async def test_change_detection_and_history(hass: HomeAssistant, aioclient_mock) -> None:
    """Identical consecutive payloads are counted once and stored once."""
    aioclient_mock.get(API_URL.format(LIEU), json=IDLE_PAYLOAD)
    coordinator = _coordinator(hass)

    await coordinator.async_refresh()
    assert coordinator.total_changes == 1
    assert len(coordinator.api_history) == 1

    # Same payload again: no new change recorded, history unchanged.
    await coordinator.async_refresh()
    assert coordinator.total_changes == 1
    assert len(coordinator.api_history) == 1
    assert coordinator.total_polls == 2


async def test_change_fires_event_with_payload(hass: HomeAssistant, aioclient_mock) -> None:
    """A payload change fires hydropannes_data_changed once, carrying the payload."""
    events = async_capture_events(hass, EVENT_DATA_CHANGED)
    aioclient_mock.get(API_URL.format(LIEU), json=IDLE_PAYLOAD)
    coordinator = _coordinator(hass)

    # The first payload after a start is not a change.
    await coordinator.async_refresh()
    assert events == []

    aioclient_mock.clear_requests()
    aioclient_mock.get(API_URL.format(LIEU), json=ACTIVE_PAYLOAD)
    await coordinator.async_refresh()
    assert len(events) == 1
    assert events[0].data["lieu_consommation"] == LIEU
    assert events[0].data["data"]["idLieuConso"] == LIEU

    # Unchanged payload on the next poll fires no further event.
    await coordinator.async_refresh()
    assert len(events) == 1


async def test_persistent_server_error_raises_and_records(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """A persistent 5xx exhausts retries, raises UpdateFailed, records the error."""
    aioclient_mock.get(API_URL.format(LIEU), status=500)
    coordinator = _coordinator(hass)

    with (
        patch("custom_components.hydropannes.api.client.asyncio.sleep"),
        pytest.raises(UpdateFailed),
    ):
        await coordinator._async_update_data()

    assert coordinator.total_errors == 1
    assert coordinator.last_error is not None
    assert coordinator.last_error["message"]
    assert len(aioclient_mock.mock_calls) == MAX_RETRIES + 1


async def test_persistent_timeout_is_retried_then_fails(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """A timeout is retried like a 5xx before the update fails."""
    aioclient_mock.get(API_URL.format(LIEU), exc=TimeoutError())
    coordinator = _coordinator(hass)

    with (
        patch("custom_components.hydropannes.api.client.asyncio.sleep"),
        pytest.raises(UpdateFailed),
    ):
        await coordinator._async_update_data()

    assert len(aioclient_mock.mock_calls) == MAX_RETRIES + 1
    assert coordinator.total_errors == 1


async def test_transient_server_error_recovers_on_retry(hass: HomeAssistant) -> None:
    """A 5xx followed by a good answer succeeds within the same update."""
    responses = iter([_FakeResponse(503), _FakeResponse(200, IDLE_PAYLOAD)])
    session = MagicMock()
    session.get.side_effect = lambda _url, **_kwargs: next(responses)

    with (
        patch("custom_components.hydropannes.api.client.asyncio.sleep"),
        patch(
            "custom_components.hydropannes.coordinator.async_get_clientsession",
            return_value=session,
        ),
    ):
        coordinator = _coordinator(hass)
        result = await coordinator._async_update_data()

    assert result.raw == IDLE_PAYLOAD[0]
    assert session.get.call_count == 2
    assert coordinator.total_errors == 0


async def test_client_error_fails_without_retry(hass: HomeAssistant, aioclient_mock) -> None:
    """A 4xx fails immediately without entering the retry loop."""
    aioclient_mock.get(API_URL.format(LIEU), status=404)
    coordinator = _coordinator(hass)

    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()

    # One poll attempt, no retries for a client error.
    assert coordinator.total_polls == 1
    assert len(aioclient_mock.mock_calls) == 1


async def test_unknown_interruption_field_warns_once(
    hass: HomeAssistant, aioclient_mock, caplog
) -> None:
    """An unknown interruption field is reported once, not on every poll.

    During an outage the coordinator polls every 60 s, so warning per poll would flood the log for the whole duration of the panne.
    """
    payload = [
        {
            "etat": "N",
            "idLieuConso": LIEU,
            "interruptions": [
                {
                    "dateDebut": "2024-01-01T00:00:00-05:00",
                    "interruptionPlanifiee": False,
                    "champTotalementNouveau": 1,
                }
            ],
        }
    ]
    aioclient_mock.get(API_URL.format(LIEU), json=payload)
    coordinator = _coordinator(hass)

    with caplog.at_level(logging.WARNING):
        for _ in range(5):
            await coordinator._async_update_data()

    warnings = [r for r in caplog.records if "New API fields detected" in r.message]
    assert len(warnings) == 1
    assert "champTotalementNouveau" in warnings[0].message


async def test_last_success_time_is_recorded(hass: HomeAssistant, aioclient_mock) -> None:
    """A successful fetch records the timestamp the DerniereMAJ sensor reads."""
    aioclient_mock.get(API_URL.format(LIEU), json=IDLE_PAYLOAD)
    coordinator = _coordinator(hass)

    assert coordinator.last_success_time is None

    await coordinator._async_update_data()

    assert coordinator.last_success_time is not None


async def test_last_success_time_untouched_by_failure(hass: HomeAssistant, aioclient_mock) -> None:
    """A failed fetch leaves the previous success timestamp in place."""
    aioclient_mock.get(API_URL.format(LIEU), json=IDLE_PAYLOAD)
    coordinator = _coordinator(hass)
    await coordinator._async_update_data()
    first = coordinator.last_success_time

    aioclient_mock.clear_requests()
    aioclient_mock.get(API_URL.format(LIEU), status=404)
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()

    assert coordinator.last_success_time == first


async def test_invalid_payload_shape_marks_incompatible(
    hass: HomeAssistant, aioclient_mock
) -> None:
    """A non-list payload is rejected and flags the API as incompatible."""
    aioclient_mock.get(API_URL.format(LIEU), json={"not": "a list"})
    coordinator = _coordinator(hass)

    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()

    assert coordinator.api_compatible is False


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param(["x"], id="texte"),
        pytest.param([None], id="null"),
        pytest.param([[]], id="liste"),
    ],
)
async def test_non_object_first_item_is_invalid_response(
    hass: HomeAssistant, aioclient_mock, payload
) -> None:
    """A list whose first item is not an object keeps the Repairs issue up.

    Clearing the issue before checking the item would leave the user with every entity unavailable and nothing in Repairs explaining why.
    """
    aioclient_mock.get(API_URL.format(LIEU), json={"not": "a list"})
    coordinator = _coordinator(hass)
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()

    aioclient_mock.clear_requests()
    aioclient_mock.get(API_URL.format(LIEU), json=payload)
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()

    issue_id = f"api_invalid_response_{coordinator.config_entry.entry_id}"
    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is not None
    assert coordinator.api_compatible is False


async def test_missing_fields_logged_after_invalid_response(
    hass: HomeAssistant, aioclient_mock, caplog
) -> None:
    """Missing root fields are logged even when an invalid payload came first."""
    aioclient_mock.get(API_URL.format(LIEU), json={"not": "a list"})
    coordinator = _coordinator(hass)
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()

    aioclient_mock.clear_requests()
    aioclient_mock.get(API_URL.format(LIEU), json=[{"idLieuConso": LIEU}])
    with caplog.at_level(logging.ERROR):
        for _ in range(3):
            await coordinator._async_update_data()

    errors = [r for r in caplog.records if "missing fields" in r.message]
    assert len(errors) == 1


@pytest.mark.parametrize(
    ("mock_kwargs", "key", "placeholders"),
    [
        pytest.param({"status": 404}, "api_status", {"status": "404"}, id="http_404"),
        pytest.param(
            {"status": 503},
            "api_server_error",
            {"status": "503", "attempts": str(MAX_RETRIES + 1)},
            id="http_503",
        ),
        pytest.param(
            {"exc": TimeoutError()}, "api_timeout", {"attempts": str(MAX_RETRIES + 1)}, id="delai"
        ),
        pytest.param({"json": {"not": "a list"}}, "invalid_response", {}, id="reponse_invalide"),
        pytest.param({"text": "<html>"}, "invalid_response", {}, id="corps_pas_json"),
    ],
)
async def test_failure_carries_a_translation_key(
    hass: HomeAssistant, aioclient_mock, mock_kwargs, key, placeholders
) -> None:
    """Each failure cause has its own translated message instead of an English cause in a translated sentence."""
    aioclient_mock.get(API_URL.format(LIEU), **mock_kwargs)
    coordinator = _coordinator(hass)

    with (
        patch("custom_components.hydropannes.api.client.asyncio.sleep"),
        pytest.raises(UpdateFailed) as err,
    ):
        await coordinator._async_update_data()

    assert err.value.translation_key == key
    assert err.value.translation_placeholders == placeholders


async def test_unknown_root_field_warns_once(hass: HomeAssistant, aioclient_mock, caplog) -> None:
    """A root field such as etatReprise, which the site reads for a gradual restoration, is reported once."""
    payload = [{**IDLE_PAYLOAD[0], "etatReprise": "E"}]
    aioclient_mock.get(API_URL.format(LIEU), json=payload)
    coordinator = _coordinator(hass)

    with caplog.at_level(logging.WARNING):
        for _ in range(3):
            await coordinator._async_update_data()

    warnings = [r for r in caplog.records if "payload root" in r.message]
    assert len(warnings) == 1
    assert "etatReprise" in warnings[0].message


async def test_known_root_fields_do_not_warn(hass: HomeAssistant, aioclient_mock, caplog) -> None:
    payload = [
        {
            **IDLE_PAYLOAD[0],
            "date": "2026-10-02T00:00:00.000+00:00",
            "repriseGraduellePossible": False,
            "declencheurReprise": False,
        }
    ]
    aioclient_mock.get(API_URL.format(LIEU), json=payload)
    coordinator = _coordinator(hass)

    with caplog.at_level(logging.WARNING):
        await coordinator._async_update_data()

    assert "payload root" not in caplog.text
