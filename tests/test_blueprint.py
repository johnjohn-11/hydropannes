"""Notifications sent by the blueprint."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
import shutil
from typing import TYPE_CHECKING, Any

from homeassistant.helpers import entity_registry as er
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
    async_mock_service,
)

from custom_components.hydropannes.api.const import API_URL
from custom_components.hydropannes.const import CONF_LIEU_CONSO, DOMAIN

from .conftest import hours_from_now, iso, make_interruption, make_payload

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant, ServiceCall

LIEU = "0123456789"
BLUEPRINT = (
    Path(__file__).parents[1] / "blueprints" / "automation" / "hydropannes" / "notifications.yaml"
)
LAST_POLL_NOTE = "avant le premier relevé"


@pytest.fixture(autouse=True)
def _auto_enable_custom_integrations(enable_custom_integrations):
    """Allow Home Assistant to load this custom integration during tests."""
    yield


@pytest.fixture(autouse=True)
def _no_retry_delay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("custom_components.hydropannes.coordinator.RETRY_DELAY", 0)


def no_outage() -> dict[str, Any]:
    return make_payload(etat="A")


def outage() -> dict[str, Any]:
    return make_payload(etat="N", interruptions=[make_interruption(etat="C")])


def restored() -> dict[str, Any]:
    end = dt_util.utcnow().isoformat()
    return make_payload(etat="A", interruptions=[make_interruption(etat="T", dateFin=end)])


def planned(start: float, end: float) -> dict[str, Any]:
    """Announce a planned interruption, its dates given in hours from now."""
    return make_payload(
        etat="A",
        interruptions=[
            make_interruption(
                interruptionPlanifiee=True,
                etat="P",
                dateDebut=hours_from_now(start),
                dateFin=hours_from_now(end),
            )
        ],
    )


def unknown() -> dict[str, Any]:
    return make_payload(etat="?")


def answer(aioclient_mock, payload: dict[str, Any] | None) -> None:
    """Make the API answer a payload, or fail without one."""
    aioclient_mock.clear_requests()
    if payload is None:
        aioclient_mock.get(API_URL.format(LIEU), status=500)
    else:
        aioclient_mock.get(API_URL.format(LIEU), json=[payload])


async def poll(
    hass: HomeAssistant, aioclient_mock, freezer, entry, payload: dict[str, Any] | None
) -> None:
    freezer.tick(timedelta(minutes=3))
    answer(aioclient_mock, payload)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()


async def start(
    hass: HomeAssistant, aioclient_mock, payload: dict[str, Any], details: tuple[str, ...] = ()
):
    """Set the integration up with the blueprint watching it, return the entry and the notifications.

    ``details`` are the detail sensors to watch too, by unique id suffix.
    """
    answer(aioclient_mock, payload)
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id=LIEU,
        data={CONF_LIEU_CONSO: LIEU},
        title="Maison",
        version=2,
        minor_version=3,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    folder = Path(hass.config.path("blueprints/automation/hydropannes"))
    await hass.async_add_executor_job(lambda: folder.mkdir(parents=True, exist_ok=True))
    await hass.async_add_executor_job(shutil.copy, BLUEPRINT, folder / BLUEPRINT.name)
    sensor, *updates = (
        er.async_get(hass).async_get_entity_id("sensor", DOMAIN, f"{entry.entry_id}_{suffix}")
        for suffix in ("info_pannes", *details)
    )
    calls = async_mock_service(hass, "notify", "notify")
    automation = {
        "use_blueprint": {
            "path": f"hydropannes/{BLUEPRINT.name}",
            "input": {"outage_sensors": [sensor], "update_sensors": updates},
        }
    }
    assert await async_setup_component(hass, "automation", {"automation": automation})
    await hass.async_block_till_done()
    return entry, calls


def icons(calls: list[ServiceCall]) -> list[str]:
    return [call.data["title"].split()[0] for call in calls]


@pytest.mark.parametrize(
    ("first", "then", "expected"),
    [
        pytest.param(no_outage, [outage], ["❌"], id="outage"),
        pytest.param(no_outage, [None, outage], ["❌"], id="outage_found_once_back"),
        pytest.param(no_outage, [None, None, outage], ["❌"], id="outage_after_two_failures"),
        pytest.param(no_outage, [unknown, outage], ["❌"], id="outage_after_unknown"),
        pytest.param(outage, [None, restored], ["✅"], id="restoration_found_once_back"),
        pytest.param(outage, [None, outage], [], id="same_outage_back"),
        pytest.param(outage, [unknown, outage], [], id="same_outage_after_unknown"),
        pytest.param(no_outage, [None, no_outage], [], id="still_no_outage"),
        pytest.param(
            no_outage, [outage, None, outage, None, restored], ["❌", "✅"], id="each_change_once"
        ),
    ],
)
async def test_change_during_failed_polls_is_notified(
    hass: HomeAssistant, aioclient_mock, freezer, first, then, expected
) -> None:
    entry, calls = await start(hass, aioclient_mock, first())
    for payload in then:
        await poll(hass, aioclient_mock, freezer, entry, payload() if payload else None)
    assert icons(calls) == expected


async def test_reload_during_an_outage_is_not_notified(
    hass: HomeAssistant, aioclient_mock, freezer
) -> None:
    entry, calls = await start(hass, aioclient_mock, outage())
    freezer.tick(timedelta(minutes=3))
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert calls == []


async def test_unseen_outage_note_needs_a_known_previous_state(
    hass: HomeAssistant, aioclient_mock, freezer
) -> None:
    """The note says the outage ended before any poll saw it, which a failed poll cannot tell."""
    entry, calls = await start(hass, aioclient_mock, no_outage())
    await poll(hass, aioclient_mock, freezer, entry, restored())
    await poll(hass, aioclient_mock, freezer, entry, no_outage())
    await poll(hass, aioclient_mock, freezer, entry, None)
    await poll(hass, aioclient_mock, freezer, entry, restored())
    assert [LAST_POLL_NOTE in call.data["message"] for call in calls] == [True, False]


@pytest.mark.parametrize(
    ("details", "then", "expected"),
    [
        pytest.param(("date_debut", "datefin"), (72, 76), ["📅"], id="start_and_end"),
        pytest.param(("date_debut", "datefin"), (24, 30), ["🕐"], id="end_only"),
        pytest.param(("date_debut", "datefin"), (25, 28), ["📅"], id="start_only"),
        pytest.param(("datefin",), (72, 76), ["🕐"], id="start_not_watched"),
    ],
)
async def test_moved_planned_interruption_is_notified_once(
    hass: HomeAssistant, aioclient_mock, freezer, details, then, expected
) -> None:
    moved = planned(*then)
    entry, calls = await start(hass, aioclient_mock, planned(24, 28), details)
    await poll(hass, aioclient_mock, freezer, entry, moved)
    freezer.tick(timedelta(seconds=2))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert icons(calls) == expected


@pytest.mark.parametrize(("seconds", "expected"), [(10, "10 s"), (60, "1min"), (5400, "1h 30min")])
async def test_restoration_gives_the_duration(
    hass: HomeAssistant, aioclient_mock, freezer, seconds, expected
) -> None:
    end = dt_util.utcnow()
    began = iso(end - timedelta(seconds=seconds))
    over = make_interruption(etat="T", dateDebut=began, dateFin=iso(end))
    entry, calls = await start(hass, aioclient_mock, outage())
    await poll(hass, aioclient_mock, freezer, entry, make_payload(etat="A", interruptions=[over]))
    assert f"⏱️ Durée : {expected}" in calls[0].data["message"].splitlines()
