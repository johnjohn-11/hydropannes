"""Tests of what the Info-pannes site shows for a location: statuses, steps, causes and windows."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from custom_components.hydropannes.api import (
    Cause,
    EndKind,
    Interruption,
    InterventionStep,
    LocationState,
    RestorationStep,
    ServiceStatus,
    UrgencyLevel,
)

from .helpers import hours_from_now, make_interruption, make_payload


def state(**payload_kwargs: Any) -> LocationState:
    return LocationState.from_payload(make_payload(**payload_kwargs))


def read(**fields: Any) -> Interruption:
    return Interruption.from_dict(make_interruption(**fields))


def planned(**fields: Any) -> dict[str, Any]:
    return make_interruption(interruptionPlanifiee=True, **fields)


# ---------------------------------------------------------------------------
# service_status
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        pytest.param({"etat": "A"}, ServiceStatus.NO_OUTAGE, id="fed_without_interruption"),
        pytest.param({"etat": "N"}, ServiceStatus.OUTAGE, id="not_fed_without_interruption"),
        pytest.param({"etat": "Z"}, None, id="unknown_root_status"),
        pytest.param(
            {"etat": "A", "interruptions": [make_interruption()]},
            ServiceStatus.OUTAGE,
            id="out_of_sync",
        ),
        pytest.param(
            {"etat": "N", "interruptions": [make_interruption()]},
            ServiceStatus.OUTAGE,
            id="outage",
        ),
        pytest.param(
            {"etat": "N", "interruptions": [make_interruption(niveauUrgence="P")]},
            ServiceStatus.MAJOR_OUTAGE,
            id="major_outage",
        ),
        pytest.param(
            {
                "etat": "N",
                "interruptions": [make_interruption()],
                "repriseGraduellePossible": True,
            },
            ServiceStatus.GRADUAL_RESTORATION,
            id="gradual_restoration",
        ),
        pytest.param(
            {"etat": "A", "interruptions": [make_interruption(dateFin=hours_from_now(-1))]},
            ServiceStatus.RESTORED,
            id="restored",
        ),
        pytest.param(
            {
                "etat": "A",
                "interruptions": [
                    planned(
                        etat="R",
                        dateDebutReport=hours_from_now(24),
                        dateFinReport=hours_from_now(26),
                    )
                ],
            },
            ServiceStatus.PLANNED_POSTPONED,
            id="planned_postponed",
        ),
        pytest.param(
            {"etat": "A", "interruptions": [planned(etat="A", dateDebut=hours_from_now(2))]},
            ServiceStatus.PLANNED_CANCELLED,
            id="planned_cancelled",
        ),
        pytest.param(
            {"etat": "A", "interruptions": [planned(dateFin=hours_from_now(-1))]},
            ServiceStatus.PLANNED_TERMINATED,
            id="planned_terminated",
        ),
        pytest.param(
            {"etat": "N", "interruptions": [planned(dateFin=hours_from_now(2))]},
            ServiceStatus.PLANNED_IN_PROGRESS,
            id="planned_in_progress",
        ),
        pytest.param(
            {
                "etat": "A",
                "interruptions": [planned(dateDebut=hours_from_now(2), dateFin=hours_from_now(4))],
            },
            ServiceStatus.PLANNED_UPCOMING,
            id="planned_upcoming",
        ),
        pytest.param(
            {"etat": "A", "interruptions": [make_interruption(etat="Z")]},
            ServiceStatus.NO_OUTAGE,
            id="unplanned_with_unknown_status",
        ),
    ],
)
def test_service_status(payload: dict[str, Any], expected: ServiceStatus | None) -> None:
    assert state(**payload).service_status is expected


# ---------------------------------------------------------------------------
# intervention_step
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        pytest.param({"etat": "A"}, None, id="no_interruption"),
        pytest.param(
            {"etat": "A", "interruptions": [planned(etat="A", dateFin=hours_from_now(-1))]},
            InterventionStep.PLANNED_CANCELLED,
            id="cancelled_even_once_past",
        ),
        pytest.param(
            {"etat": "A", "interruptions": [make_interruption(dateFin=hours_from_now(-1))]},
            InterventionStep.RESTORED,
            id="restored",
        ),
        pytest.param(
            {
                "etat": "A",
                "interruptions": [
                    planned(
                        etat="R",
                        dateDebutReport=hours_from_now(24),
                        dateFinReport=hours_from_now(26),
                    )
                ],
            },
            InterventionStep.PLANNED_POSTPONED,
            id="postponed",
        ),
        pytest.param(
            {"etat": "N", "interruptions": [make_interruption(repriseGraduellePossible=True)]},
            InterventionStep.GRADUAL_RESTORATION,
            id="gradual_restoration",
        ),
        pytest.param(
            {"etat": "N", "interruptions": [planned(dateFin=hours_from_now(2))]},
            InterventionStep.RESTORATION_EXPECTED,
            id="planned_in_progress_with_end",
        ),
        pytest.param(
            {"etat": "N", "interruptions": [planned()]},
            InterventionStep.WORK_IN_PROGRESS,
            id="planned_in_progress_without_end",
        ),
        pytest.param(
            {"etat": "A", "interruptions": [planned(dateDebut=hours_from_now(2))]},
            InterventionStep.PLANNED_UPCOMING,
            id="planned_upcoming",
        ),
        pytest.param(
            {
                "etat": "N",
                "interruptions": [make_interruption(codeIntervention="L", niveauUrgence="P")],
            },
            InterventionStep.WORK_BY_PRIORITY,
            id="crew_on_site_during_major_outage",
        ),
        pytest.param(
            {"etat": "N", "interruptions": [make_interruption(codeIntervention="L")]},
            InterventionStep.WORK_IN_PROGRESS,
            id="crew_on_site",
        ),
        pytest.param(
            {"etat": "N", "interruptions": [make_interruption(codeIntervention="R")]},
            InterventionStep.CREW_ASSIGNED,
            id="crew_on_the_way",
        ),
        pytest.param(
            {"etat": "N", "interruptions": [make_interruption(codeIntervention="N")]},
            InterventionStep.ASSESSMENT,
            id="no_crew",
        ),
        pytest.param(
            {"etat": "N", "interruptions": [make_interruption(typeFinPrevue="U")]},
            InterventionStep.RESTORATION_UNDER_ASSESSMENT,
            id="end_type_without_intervention_code",
        ),
        pytest.param(
            {"etat": "N", "interruptions": [make_interruption(typeFinPrevue="F")]},
            InterventionStep.END_UNDETERMINED,
            id="end_undetermined",
        ),
        pytest.param(
            {"etat": "N", "interruptions": [make_interruption()]},
            InterventionStep.ASSESSMENT,
            id="no_code_at_all",
        ),
    ],
)
def test_intervention_step(payload: dict[str, Any], expected: InterventionStep | None) -> None:
    assert state(**payload).intervention_step is expected


# ---------------------------------------------------------------------------
# restoration_step
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        pytest.param({"etat": "A"}, None, id="no_interruption"),
        pytest.param(
            {"etat": "A", "interruptions": [make_interruption()]},
            None,
            id="out_of_sync",
        ),
        pytest.param(
            {"etat": "N", "interruptions": [planned(dateFinEstimeeMax=hours_from_now(2))]},
            RestorationStep.EXPECTED,
            id="planned_in_progress_with_estimate",
        ),
        pytest.param(
            {"etat": "N", "interruptions": [planned()]},
            RestorationStep.UNDER_ASSESSMENT,
            id="planned_in_progress_without_estimate",
        ),
        pytest.param(
            {"etat": "N", "interruptions": [planned(dateFinEstimeeMax=hours_from_now(-1))]},
            RestorationStep.UNDER_ASSESSMENT,
            id="planned_in_progress_estimate_past",
        ),
        pytest.param(
            {
                "etat": "N",
                "interruptions": [make_interruption(dateFinEstimeeMax=hours_from_now(3))],
            },
            RestorationStep.EXPECTED,
            id="estimate_ahead",
        ),
        pytest.param(
            {
                "etat": "N",
                "interruptions": [make_interruption(dateFinEstimeeMax=hours_from_now(-1))],
            },
            RestorationStep.UNDER_REVISION,
            id="estimate_past",
        ),
        pytest.param(
            {"etat": "N", "interruptions": [make_interruption(codeIntervention="L")]},
            RestorationStep.UNDER_REVISION,
            id="crew_on_site_without_estimate",
        ),
        pytest.param(
            {"etat": "N", "interruptions": [make_interruption(codeIntervention="A")]},
            RestorationStep.UNDER_ASSESSMENT,
            id="no_estimate",
        ),
    ],
)
def test_restoration_step(payload: dict[str, Any], expected: RestorationStep | None) -> None:
    assert state(**payload).restoration_step is expected


@pytest.mark.parametrize(
    ("is_planned", "expires", "expired_step"),
    [
        pytest.param(False, (10, 45), RestorationStep.UNDER_REVISION, id="outage"),
        pytest.param(True, (10, 40), RestorationStep.UNDER_ASSESSMENT, id="planned"),
    ],
)
def test_estimate_expires_half_an_hour_after_its_rounded_time(
    is_planned: bool, expires: tuple[int, int], expired_step: RestorationStep
) -> None:
    """An estimate at 10:07 is rounded to 10:15, or 10:10 for a planned interruption, and expires 30 minutes later."""
    hour, minute = expires
    now = datetime(2026, 1, 15, hour + 5, minute, tzinfo=UTC)  # UTC-5 in Hydro-Québec's time zone
    payload = make_payload(
        etat="N",
        interruptions=[
            make_interruption(
                etat="C",
                interruptionPlanifiee=is_planned,
                dateDebut="2026-01-15T08:00:00-05:00",
                dateFinEstimeeMax="2026-01-15T10:07:00-05:00",
            )
        ],
    )
    assert LocationState.from_payload(payload, now=now).restoration_step is RestorationStep.EXPECTED
    later = now + timedelta(minutes=1)
    assert LocationState.from_payload(payload, now=later).restoration_step is expired_step


# ---------------------------------------------------------------------------
# time_to_restoration
# ---------------------------------------------------------------------------


def test_time_to_restoration_counts_down_to_the_estimate() -> None:
    now = datetime(2026, 1, 15, 15, 0, tzinfo=UTC)
    payload = make_payload(
        etat="N",
        interruptions=[
            make_interruption(
                etat="C",
                dateDebut="2026-01-15T08:00:00-05:00",
                dateFinEstimeeMax="2026-01-15T12:30:00-05:00",
            )
        ],
    )
    remaining = LocationState.from_payload(payload, now=now).time_to_restoration
    assert remaining == timedelta(hours=2, minutes=30)


@pytest.mark.parametrize(
    "payload",
    [
        pytest.param({"etat": "A"}, id="no_interruption"),
        pytest.param(
            {"etat": "A", "interruptions": [make_interruption(dateFin=hours_from_now(-1))]},
            id="terminated",
        ),
        pytest.param(
            {
                "etat": "A",
                "interruptions": [
                    planned(dateDebut=hours_from_now(2), dateFinEstimeeMax=hours_from_now(4))
                ],
            },
            id="not_under_way",
        ),
        pytest.param({"etat": "N", "interruptions": [make_interruption()]}, id="no_estimate"),
        pytest.param(
            {
                "etat": "N",
                "interruptions": [make_interruption(dateFinEstimeeMax=hours_from_now(-1))],
            },
            id="estimate_past",
        ),
    ],
)
def test_time_to_restoration_is_none(payload: dict[str, Any]) -> None:
    assert state(**payload).time_to_restoration is None


# ---------------------------------------------------------------------------
# Root status
# ---------------------------------------------------------------------------


def test_power_off_follows_the_root_status() -> None:
    assert state(etat="N").power_off is True
    assert state(etat="A").power_off is False


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        pytest.param({"etat": "N"}, True, id="not_fed"),
        pytest.param({"etat": "A"}, False, id="fed"),
        pytest.param(
            {"etat": "A", "interruptions": [make_interruption()]},
            True,
            id="fed_with_outage_under_way",
        ),
    ],
)
def test_service_problem(payload: dict[str, Any], expected: bool) -> None:
    assert state(**payload).service_problem is expected


@pytest.mark.parametrize(
    ("payload", "expected"),
    [
        pytest.param(
            {"etat": "A", "interruptions": [make_interruption()]},
            True,
            id="unplanned_under_way_whatever_the_root",
        ),
        pytest.param(
            {"etat": "A", "interruptions": [planned(etat="P")]},
            False,
            id="fed",
        ),
        pytest.param(
            {"etat": "N", "interruptions": [planned()]},
            True,
            id="not_fed_without_end",
        ),
        pytest.param(
            {"etat": "N", "interruptions": [planned(dateFin=hours_from_now(1))]},
            True,
            id="not_fed_with_end_ahead",
        ),
        pytest.param(
            {"etat": "N", "interruptions": [planned(dateFin=hours_from_now(-1))]},
            True,
            id="not_fed_with_end_past",
        ),
        pytest.param({"etat": "N"}, True, id="not_fed_without_interruption"),
        pytest.param({"etat": "A"}, False, id="fed_without_interruption"),
    ],
)
def test_has_ongoing_interruption(payload: dict[str, Any], expected: bool) -> None:
    assert state(**payload).has_ongoing_interruption is expected


# ---------------------------------------------------------------------------
# Interruption
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        pytest.param("N", UrgencyLevel.NORMAL, id="normal"),
        pytest.param("M", UrgencyLevel.MAJOR, id="major"),
        pytest.param("P", UrgencyLevel.MAJOR, id="purs"),
        pytest.param("Z", None, id="unknown"),
        pytest.param(None, None, id="absent"),
    ],
)
def test_urgency(code: str | None, expected: UrgencyLevel | None) -> None:
    assert read(niveauUrgence=code).urgency is expected


@pytest.mark.parametrize(
    ("code", "expected"),
    [
        pytest.param("21", Cause.LIGHTNING, id="string"),
        pytest.param(54, Cause.POLE_COLLISION, id="integer"),
        pytest.param("58", Cause.UNDETERMINED, id="unmapped"),
        pytest.param(None, Cause.UNDETERMINED, id="absent"),
    ],
)
def test_cause(code: Any, expected: Cause) -> None:
    assert read(codeCause=code).cause is expected


def test_end_shown_is_the_new_end_once_postponed() -> None:
    intr = read(
        interruptionPlanifiee=True,
        etat="R",
        dateFin="2026-01-15T12:00:00-05:00",
        dateDebutReport="2026-01-20T08:00:00-05:00",
        dateFinReport="2026-01-20T12:00:00-05:00",
    )
    assert intr.has_new_window is True
    assert intr.end_kind is EndKind.POSTPONED
    assert intr.display_end == intr.postponed_end
    assert intr.estimated_end_earliest is None


def test_end_shown_is_the_actual_end() -> None:
    intr = read(dateFin=hours_from_now(-1), dateFinEstimeeMax=hours_from_now(1))
    assert intr.has_new_window is False
    assert intr.end_kind is EndKind.ACTUAL
    assert intr.display_end == intr.end


def test_end_shown_is_the_latest_estimate() -> None:
    intr = read(dateFinEstimeeMin=hours_from_now(1), dateFinEstimeeMax=hours_from_now(3))
    assert intr.end_kind is EndKind.ESTIMATED
    assert intr.display_end == intr.estimated_end_max
    assert intr.estimated_end_earliest == intr.estimated_end_min


def test_estimate_given_as_a_single_time_has_no_range() -> None:
    estimate = hours_from_now(2)
    intr = read(dateFinEstimeeMin=estimate, dateFinEstimeeMax=estimate)
    assert intr.estimated_end_earliest is None


def test_no_end_to_show() -> None:
    intr = read()
    assert intr.end_kind is None
    assert intr.display_end is None


def test_elapsed_runs_to_now_while_under_way() -> None:
    now = datetime(2026, 1, 15, 15, 0, tzinfo=UTC)
    intr = read(dateDebut="2026-01-15T08:00:00-05:00")
    assert intr.elapsed(now) == timedelta(hours=2)


def test_elapsed_stops_at_the_end() -> None:
    intr = read(dateDebut="2026-01-15T08:00:00-05:00", dateFin="2026-01-15T09:30:00-05:00")
    assert intr.elapsed() == timedelta(hours=1, minutes=30)


@pytest.mark.parametrize("end", [pytest.param(1, id="ahead"), pytest.param(-1, id="past")])
def test_elapsed_runs_to_now_while_under_way_with_an_end(end: int) -> None:
    now = datetime.now(UTC)
    intr = read(
        dateDebut=(now - timedelta(hours=2)).isoformat(),
        dateFin=(now + timedelta(hours=end)).isoformat(),
        etat="C",
    )
    assert intr.elapsed(now) == timedelta(hours=2)


def test_elapsed_is_never_negative() -> None:
    intr = read(dateDebut="2026-01-15T08:00:00-05:00", dateFin="2026-01-15T07:00:00-05:00")
    assert intr.elapsed() == timedelta(0)


@pytest.mark.parametrize(
    "start",
    [pytest.param(None, id="no_start"), pytest.param(hours_from_now(2), id="start_ahead")],
)
def test_elapsed_is_none_before_the_start(start: str | None) -> None:
    assert read(dateDebut=start).elapsed() is None


def test_long_planned_interruption_may_restore_gradually() -> None:
    intr = read(
        interruptionPlanifiee=True,
        grapActif=True,
        dureePrevu=480,
        dateFin="2026-01-15T16:00:00-05:00",
    )
    assert intr.may_restore_gradually is True
    assert intr.latest_end == datetime(2026, 1, 16, 2, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    "fields",
    [
        pytest.param({"dureePrevu": 479, "dateFin": hours_from_now(4)}, id="short"),
        pytest.param({"dateFin": hours_from_now(4)}, id="no_duration"),
        pytest.param({"dureePrevu": 480}, id="no_end"),
    ],
)
def test_no_latest_end(fields: dict[str, Any]) -> None:
    assert read(interruptionPlanifiee=True, grapActif=True, **fields).latest_end is None


@pytest.mark.parametrize("grap", [pytest.param(False, id="false"), pytest.param(None, id="absent")])
def test_long_planned_without_grap_actif_shows_no_window(grap: bool | None) -> None:
    intr = planned(dureePrevu=480, dateDebut=hours_from_now(20), dateFin=hours_from_now(28))
    root = {} if grap is None else {"grapActif": grap}
    s = state(etat="A", interruptions=[intr], **root)
    assert s.planned is not None
    assert s.planned.may_restore_gradually is False
    assert s.planned.latest_end is None


def test_root_grap_actif_reaches_planned_interruptions_only() -> None:
    long_planned = planned(dureePrevu=480, dateDebut=hours_from_now(20), dateFin=hours_from_now(28))
    outage = make_interruption(dureePrevu=480)
    s = state(etat="N", interruptions=[long_planned, outage], grapActif=True)
    by_planned = {i.planned: i for i in s.interruptions}
    assert by_planned[True].may_restore_gradually is True
    assert by_planned[True].latest_end == by_planned[True].end + timedelta(hours=5)
    assert by_planned[False].gradual_restoration_active is False


def test_fallback_window_of_a_confirmed_interruption() -> None:
    intr = read(
        interruptionPlanifiee=True,
        dateDebutReport="2026-01-20T08:00:00-05:00",
        dateFinReport="2026-01-20T12:00:00-05:00",
    )
    assert intr.fallback_window == (intr.postponed_start, intr.postponed_end)


@pytest.mark.parametrize(
    "fields",
    [
        pytest.param({}, id="no_report_dates"),
        pytest.param({"etat": "R", "dateDebutReport": hours_from_now(24)}, id="postponed"),
    ],
)
def test_no_fallback_window(fields: dict[str, Any]) -> None:
    assert read(interruptionPlanifiee=True, **fields).fallback_window is None


# ---------------------------------------------------------------------------
# Notices and interruptions of the service, told apart as on the site
# ---------------------------------------------------------------------------


def _notice(start: float, end: float, etat: str = "P", **fields: Any) -> dict[str, Any]:
    return planned(
        idInterruption={"site": "ORL", "typeObjet": "A", "noInterruption": 1, "noSection": 1},
        etat=etat,
        dateDebut=hours_from_now(start),
        dateFin=hours_from_now(end),
        **fields,
    )


def _planned_cut(etat: str = "C", **fields: Any) -> dict[str, Any]:
    return planned(
        idInterruption={"site": "ORL", "typeObjet": "I", "noInterruption": 2, "noSection": 1},
        etat=etat,
        **fields,
    )


@pytest.mark.parametrize("other_etat", ["A", "P"], ids=["cancelled", "confirmed"])
@pytest.mark.parametrize("other_first", [True, False], ids=["listed_first", "listed_last"])
def test_planned_cut_wins_over_a_notice_whatever_the_order(
    other_etat: str, other_first: bool
) -> None:
    under_way = _planned_cut(dateFinEstimeeMax=hours_from_now(3))
    tomorrow = _notice(24, 28, other_etat)
    s = state(etat="N", interruptions=[tomorrow, under_way][:: 1 if other_first else -1])
    assert s.service_status is ServiceStatus.PLANNED_IN_PROGRESS
    assert s.intervention_step is InterventionStep.WORK_IN_PROGRESS
    assert s.restoration_step is RestorationStep.EXPECTED
    assert s.current is not None and s.current.raw is under_way


def test_planned_cut_over_is_terminated() -> None:
    s = state(etat="A", interruptions=[_planned_cut("T", dateFin=hours_from_now(-1))])
    assert s.service_status is ServiceStatus.PLANNED_TERMINATED
    assert s.intervention_step is InterventionStep.RESTORED
    assert s.pending_planned == ()


@pytest.mark.parametrize(
    "notice",
    [
        pytest.param(_notice(-1, 3), id="confirmed"),
        pytest.param(
            _notice(
                -100, -96, "R", dateDebutReport=hours_from_now(-1), dateFinReport=hours_from_now(3)
            ),
            id="postponed",
        ),
        pytest.param(_notice(24, 28, "A"), id="cancelled"),
    ],
)
def test_power_off_with_only_a_notice_is_an_outage_without_details(notice: dict[str, Any]) -> None:
    s = state(etat="N", interruptions=[notice])
    assert s.out_of_sync is True
    assert s.service_status is ServiceStatus.OUTAGE
    assert s.current is None


@pytest.mark.parametrize(
    "other",
    [
        pytest.param(_notice(-30, -26, "A"), id="cancelled"),
        pytest.param(_notice(24, 28), id="tomorrow"),
    ],
)
def test_earliest_pending_notice_is_shown(other: dict[str, Any]) -> None:
    open_window = _notice(-1, 3)
    s = state(etat="A", interruptions=[other, open_window])
    assert s.planned is not None and s.planned.raw is open_window
    assert s.service_status is ServiceStatus.PLANNED_UPCOMING


def test_past_notice_stays_upcoming_as_long_as_it_is_listed() -> None:
    past = _notice(-30, -26)
    s = state(etat="A", interruptions=[past])
    assert s.service_status is ServiceStatus.PLANNED_UPCOMING
    assert s.intervention_step is InterventionStep.PLANNED_UPCOMING
    assert [i.raw for i in s.pending_planned] == [past]


@pytest.mark.parametrize("past_first", [True, False], ids=["listed_first", "listed_last"])
def test_past_notice_comes_after_the_pending_ones(past_first: bool) -> None:
    """The site shows a past notice first and lists the next one under it. A single state shows the next one."""
    past, tomorrow = _notice(-30, -26), _notice(24, 28)
    cancelled = _notice(12, 16, "A")
    listed = [past, cancelled, tomorrow][:: 1 if past_first else -1]
    s = state(etat="A", interruptions=listed)
    assert s.planned is not None and s.planned.raw is tomorrow
    assert [i.raw for i in s.pending_planned] == [tomorrow, past]


def test_past_notice_does_not_hide_a_restoration() -> None:
    restored = make_interruption(etat="T", dateFin=hours_from_now(-1))
    s = state(etat="A", interruptions=[_notice(-30, -26), restored])
    assert s.service_status is ServiceStatus.RESTORED


def test_postponed_notice_stays_postponed_after_its_new_window() -> None:
    notice = _notice(
        -100, -96, "R", dateDebutReport=hours_from_now(-6), dateFinReport=hours_from_now(-2)
    )
    s = state(etat="A", interruptions=[notice])
    assert s.service_status is ServiceStatus.PLANNED_POSTPONED
    assert s.intervention_step is InterventionStep.PLANNED_POSTPONED


@pytest.mark.parametrize(("etat", "suffix"), [("R", "Report"), ("E", "Decalage")])
def test_new_window_under_way_counts_as_ongoing(etat: str, suffix: str) -> None:
    new_window = {f"dateDebut{suffix}": hours_from_now(-1), f"dateFin{suffix}": hours_from_now(3)}
    s = state(etat="N", interruptions=[_notice(-100, -96, etat, **new_window)])
    assert s.has_ongoing_interruption is True


def test_outage_under_way_with_a_past_end_is_not_restored() -> None:
    intr = make_interruption(etat="C", codeIntervention="L", dateFin=hours_from_now(-1))
    s = state(etat="N", interruptions=[intr])
    assert s.service_status is ServiceStatus.OUTAGE
    assert s.intervention_step is InterventionStep.RESTORATION_EXPECTED


def test_gradual_flag_does_not_apply_to_a_notice() -> None:
    s = state(etat="A", interruptions=[_notice(24, 28)], repriseGraduellePossible=True)
    assert s.service_status is ServiceStatus.PLANNED_UPCOMING
    assert s.intervention_step is InterventionStep.PLANNED_UPCOMING


def test_terminated_major_outage_outranks_a_regular_one_once_fed() -> None:
    """The site ranks major outages first, terminated ones included once the location is fed."""
    major = make_interruption(etat="T", niveauUrgence="M", dateFin=hours_from_now(-1))
    regular = make_interruption(etat="C")
    s = state(etat="A", interruptions=[regular, major])
    assert s.service_status is ServiceStatus.RESTORED
    assert s.current is not None and s.current.raw is major
    assert state(etat="N", interruptions=[regular, major]).service_status is ServiceStatus.OUTAGE


def test_terminated_outage_starts_with_the_overlapping_one() -> None:
    """The site moves the start back over overlapping sections, once terminated too."""
    first = make_interruption(etat="T", dateDebut=hours_from_now(-5), dateFin=hours_from_now(-2))
    second = make_interruption(etat="T", dateDebut=hours_from_now(-3), dateFin=hours_from_now(-1))
    s = state(etat="A", interruptions=[first, second])
    assert s.current is not None and s.current.raw is second
    assert s.current.start == datetime.fromisoformat(first["dateDebut"])


@pytest.mark.parametrize(
    ("code", "step"),
    [("N", InterventionStep.ASSESSMENT), ("L", InterventionStep.WORK_BY_PRIORITY)],
)
def test_major_planned_cut_follows_the_outage_steps(code: str, step: InterventionStep) -> None:
    """The site picks the outage tracker for a major interruption, planned or not."""
    cut = _planned_cut(
        niveauUrgence="M", codeIntervention=code, dateFinEstimeeMax=hours_from_now(-2)
    )
    s = state(etat="N", interruptions=[cut])
    assert s.service_status is ServiceStatus.MAJOR_OUTAGE
    assert s.intervention_step is step
    assert s.restoration_step is RestorationStep.UNDER_REVISION


@pytest.mark.parametrize("code", [None, "Z"], ids=["missing", "unknown"])
def test_outage_without_a_known_intervention_code_is_under_assessment(code: str | None) -> None:
    s = state(etat="N", interruptions=[make_interruption(etat="C", codeIntervention=code)])
    assert s.intervention_step is InterventionStep.ASSESSMENT
