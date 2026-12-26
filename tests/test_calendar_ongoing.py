"""Tests of the calendar event while the power is cut for a planned interruption."""

from __future__ import annotations

from datetime import timedelta
from unittest.mock import MagicMock

from homeassistant.util import dt as dt_util
import pytest

from custom_components.hydropannes.calendar import HydroPannesCalendar

from .conftest import FakeCoordinator, hours_from_now, make_interruption, make_payload


def _event(payload):
    calendar = HydroPannesCalendar.__new__(HydroPannesCalendar)
    calendar.coordinator = FakeCoordinator(payload)
    calendar.hass = MagicMock()
    calendar.hass.config.language = "fr"
    return calendar.event


@pytest.mark.parametrize("estimate", [hours_from_now(-0.5), None], ids=["past", "missing"])
def test_event_lasts_as_long_as_the_power_cut(estimate) -> None:
    cut = make_interruption(
        interruptionPlanifiee=True,
        etat="C",
        dateDebut=hours_from_now(-3),
        dateFinEstimeeMax=estimate,
    )
    event = _event(make_payload(etat="N", interruptions=[cut]))
    now = dt_util.now()
    assert event is not None
    assert now < event.end <= now + timedelta(minutes=16)
    assert event.end.minute % 15 == 0


@pytest.mark.parametrize(
    ("root", "etat"), [("A", "T"), ("A", "P")], ids=["restored", "past_notice"]
)
def test_event_is_over_otherwise(root: str, etat: str) -> None:
    intr = make_interruption(
        interruptionPlanifiee=True,
        etat=etat,
        dateDebut=hours_from_now(-3),
        dateFin=hours_from_now(-1),
    )
    assert _event(make_payload(etat=root, interruptions=[intr])) is None
