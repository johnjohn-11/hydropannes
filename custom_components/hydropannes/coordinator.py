"""Data update coordinator for Hydro-Pannes.

The coordinator is responsible for:
- Polling the Hydro-Québec Info-pannes API.
- Switching to faster polling (ACTIVE_OUTAGE_UPDATE_INTERVAL) during an active outage and back to the normal interval once it clears.
- Retrying transient HTTP 5xx errors and timeouts up to MAX_RETRIES times.
- Raising UpdateFailed once retries are exhausted, so entities become unavailable and the failure is visible (standard HA behaviour).
- Maintaining an in-memory ring buffer (api_history) of the last API_HISTORY_SIZE distinct payloads for diagnostics.
- Firing a ``hydropannes_data_changed`` bus event, carrying the full payload, whenever a location's data changes, so users can log or react to changes from their own automations.
- Detecting API structure changes (missing root fields) and flagging unknown interruption fields when Hydro-Québec evolves their schema.
- Tracking poll/error/change statistics exposed via the diagnostics report.
"""

from __future__ import annotations

from collections import deque
from datetime import timedelta
import logging
from typing import TYPE_CHECKING, Any, NoReturn

from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)
from homeassistant.util import dt as dt_util

from .api import (
    HydroPannesClient,
    HydroPannesConnectionError,
    HydroPannesError,
    HydroPannesInvalidResponseError,
    HydroPannesLocationNotFoundError,
    HydroPannesServerError,
    HydroPannesStatusError,
    HydroPannesTimeoutError,
    LocationState,
    ServiceStatus,
    missing_root_fields,
    unknown_interruption_fields,
    unknown_root_fields,
)
from .const import (
    CONF_LIEU_CONSO,
    DOMAIN,
    EVENT_DATA_CHANGED,
    UPDATE_INTERVAL,
)

if TYPE_CHECKING:
    from datetime import datetime

    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant

_LOGGER = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Tuning constants
# ---------------------------------------------------------------------------

MAX_RETRIES = 2
RETRY_DELAY = 2  # seconds between retry attempts
REQUEST_TIMEOUT = 10  # seconds per attempt

# Faster polling interval used while at least one active outage is detected.
ACTIVE_OUTAGE_UPDATE_INTERVAL = 60  # seconds

# Maximum number of distinct API payloads retained in the in-memory ring buffer.
API_HISTORY_SIZE = 5


type HydroPannesConfigEntry = ConfigEntry[HydroPannesDataUpdateCoordinator]


def issue_ids(entry_id: str) -> tuple[str, str]:
    """Return the ids of the schema-change and invalid-response repair issues of an entry."""
    return f"api_incompatible_{entry_id}", f"api_invalid_response_{entry_id}"


class HydroPannesDataUpdateCoordinator(DataUpdateCoordinator[LocationState]):
    """Coordinator managing data fetching, caching, and change notification."""

    config_entry: HydroPannesConfigEntry

    def __init__(self, hass: HomeAssistant, entry: HydroPannesConfigEntry) -> None:
        """Initialize the coordinator.

        Args:
            hass: The Home Assistant instance.
            entry: The config entry for this lieu de consommation.

        """
        self.lieu_conso: str = entry.data[CONF_LIEU_CONSO]

        self.api_compatible: bool = True

        # Stable ids for the repair issues raised for this location: one for a payload whose shape is not the expected list, one for a payload that is a list but no longer carries the expected root fields.
        self._api_issue_id, self._invalid_response_issue_id = issue_ids(entry.entry_id)

        self._invalid_response_flagged: bool = False

        # Whether missing root fields have been logged since the schema was last seen intact.  Kept apart from api_compatible, which an invalid payload also clears, so that path cannot suppress this log.
        self._missing_root_logged: bool = False

        self.api_history: deque[dict[str, Any]] = deque(maxlen=API_HISTORY_SIZE)

        # Diagnostic counters, in memory only: they restart at zero with Home Assistant. One poll is one update, whatever the number of retries it took.
        self.total_polls: int = 0
        self.total_changes: int = 0
        self.total_errors: int = 0
        self.last_error: dict[str, str] | None = None

        # UTC timestamp of the most recent successful fetch. Consumed by the "Dernière MAJ" sensor and the diagnostics report; the base DataUpdateCoordinator exposes no such attribute.
        self.last_success_time: datetime | None = None

        # When the overall status last changed, None until it changes after a start. Failed polls in between do not reset it, so an automation can tell a change found once the data is back from the same state coming back.
        self.status_changed_at: datetime | None = None
        self._last_status: ServiceStatus | None = None

        self.client = HydroPannesClient(
            async_get_clientsession(hass),
            request_timeout=REQUEST_TIMEOUT,
            max_retries=MAX_RETRIES,
            retry_delay=RETRY_DELAY,
        )

        # Interruption field names already reported as unknown, so a schema change is logged once instead of on every poll.
        self._warned_unknown_fields: set[str] = set()
        self._warned_unknown_root_fields: set[str] = set()

        super().__init__(
            hass,
            _LOGGER,
            # Home Assistant puts the name in its own update logs, so it tells the locations apart.
            name=f"{DOMAIN} {self.lieu_conso}",
            config_entry=entry,
            update_interval=timedelta(seconds=UPDATE_INTERVAL),
        )

    # -----------------------------------------------------------------------
    # Core update loop
    # -----------------------------------------------------------------------

    async def _async_update_data(self) -> LocationState:
        """Fetch the latest outage data from the Hydro-Québec API.

        On persistent failure, raises UpdateFailed; HA then marks entities unavailable and keeps retrying on the normal schedule.
        """
        self.total_polls += 1
        payload = await self._async_fetch()
        try:
            return self._process_payload(payload)
        except (AttributeError, KeyError, TypeError, ValueError) as err:
            _LOGGER.debug("Unparseable payload for lieu %s", self.lieu_conso, exc_info=True)
            self._raise_failure(f"Unexpected payload: {err}", "unexpected_payload")

    async def _async_fetch(self) -> dict[str, Any]:
        """Return the payload, the client retrying 5xx errors, timeouts and connection errors.

        A 4xx fails at once: retrying would not change the answer.
        """
        try:
            return await self.client.async_get_payload(self.lieu_conso)
        except HydroPannesServerError as err:
            self._raise_failure(
                str(err), "api_server_error", attempts=str(err.attempts), status=str(err.status)
            )
        except HydroPannesTimeoutError as err:
            self._raise_failure(str(err), "api_timeout", attempts=str(err.attempts))
        except HydroPannesConnectionError as err:
            self._raise_failure(str(err), "connection_error", attempts=str(err.attempts))
        except HydroPannesStatusError as err:
            self._raise_failure(str(err), "api_status", status=str(err.status))
        except HydroPannesLocationNotFoundError:
            self._flag_invalid_response()
            # The exception's own message is the location number, which must stay out of the log and the diagnostics.
            self._raise_failure("API returned an empty list", "invalid_response")
        except HydroPannesInvalidResponseError as err:
            # Surface this through Repairs too: the update fails, so every entity goes unavailable and none can report it.
            self._flag_invalid_response()
            self._raise_failure(str(err), "invalid_response")
        except HydroPannesError as err:
            self._raise_failure(str(err), "unexpected_payload")

    def _process_payload(self, result: dict[str, Any]) -> LocationState:
        """Update the coordinator's bookkeeping from a payload and return its reading.

        The reading is computed once per poll, at the poll time: every entity reads the same instant.
        """
        self._clear_invalid_response()
        self._check_root_fields(result)
        self._warn_unknown_root_fields(result)
        self._warn_unknown_interruption_fields(result)

        if self.data is None or result != self.data.raw:
            self.total_changes += 1
            self._append_history(result)
            # The first payload after a start or reload is not a change, so no event: an automation logging changes would otherwise get one on every restart.
            if self.data is not None:
                self._fire_change_event(result)

        state = LocationState.from_payload(result, now=dt_util.utcnow())
        self._adjust_update_interval(state)
        self._track_status(state)
        self.last_success_time = dt_util.utcnow()
        return state

    # -----------------------------------------------------------------------
    # API response validation
    # -----------------------------------------------------------------------

    def _check_root_fields(self, result: dict[str, Any]) -> None:
        """Raise or clear the schema-change repair issue from the root fields present."""
        missing_root = missing_root_fields(result)
        if not missing_root:
            # Whatever api_compatible says: the issue may have been raised by the coordinator a reload or a setup retry replaced.
            ir.async_delete_issue(self.hass, DOMAIN, self._api_issue_id)
            self.api_compatible = True
            self._missing_root_logged = False
            return

        if not self._missing_root_logged:
            # Log once per transition to avoid log spam.
            self._missing_root_logged = True
            _LOGGER.error(
                "Unrecognized or changed Hydro-Québec API structure — missing fields: %s",
                missing_root,
            )
        self.api_compatible = False
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            self._api_issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="api_schema_changed",
            translation_placeholders={"missing_fields": ", ".join(sorted(missing_root))},
        )

    def _warn_unknown_root_fields(self, result: dict[str, Any]) -> None:
        """Log root fields the integration does not know yet, once per field name."""
        new_fields = unknown_root_fields(result) - self._warned_unknown_root_fields
        if new_fields:
            self._warned_unknown_root_fields |= new_fields
            _LOGGER.warning(
                "New API fields detected at the payload root (lieu %s): "
                "%s — the Hydro-Québec schema may have evolved.",
                self.lieu_conso,
                new_fields,
            )

    def _warn_unknown_interruption_fields(self, result: dict[str, Any]) -> None:
        """Log interruption fields the integration does not know yet.

        Warns once per field name: during an outage the coordinator polls every 60 s, so warning on each poll would flood the log for as long as it lasts.
        """
        new_fields = unknown_interruption_fields(result) - self._warned_unknown_fields
        if new_fields:
            self._warned_unknown_fields |= new_fields
            _LOGGER.warning(
                "New API fields detected in an interruption (lieu %s): "
                "%s — the Hydro-Québec schema may have evolved.",
                self.lieu_conso,
                new_fields,
            )

    def _flag_invalid_response(self) -> None:
        """Mark the API incompatible and raise a repair issue.

        Called when the payload is not a non-empty list of objects. Unlike a missing root field, this also fails the update, so every entity goes unavailable and Repairs is then the only place the user can see what happened.
        """
        self.api_compatible = False
        if self._invalid_response_flagged:
            return
        self._invalid_response_flagged = True
        _LOGGER.error(
            "Hydro-Québec API returned an unexpected payload shape for lieu %s "
            "(expected a non-empty list of objects)",
            self.lieu_conso,
        )
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            self._invalid_response_issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="api_invalid_response",
        )

    def _clear_invalid_response(self) -> None:
        """Clear the invalid-response repair issue once the payload is sane.

        Whatever the flag says: the issue may have been raised by the coordinator a reload or a setup retry replaced.
        """
        self._invalid_response_flagged = False
        ir.async_delete_issue(self.hass, DOMAIN, self._invalid_response_issue_id)

    # -----------------------------------------------------------------------
    # Failure handling
    # -----------------------------------------------------------------------

    def _raise_failure(self, error_msg: str, translation_key: str, **placeholders: str) -> NoReturn:
        """Record error details for diagnostics and raise UpdateFailed.

        Raising UpdateFailed is the standard HA pattern: the coordinator keeps its previous ``data`` in memory, ``last_update_success`` becomes False, entities go unavailable, and the next scheduled refresh retries automatically.  Transient hiccups are already absorbed by the in-loop retry logic (MAX_RETRIES).

        The English ``error_msg`` goes to the log and diagnostics. The UI shows the translation of ``translation_key``, so the user never sees the English cause inside a French message.
        """
        self.total_errors += 1
        self.last_error = {
            "timestamp": dt_util.utcnow().isoformat(),
            "message": error_msg,
        }
        raise UpdateFailed(
            f"Error communicating with API: {error_msg}",
            translation_domain=DOMAIN,
            translation_key=translation_key,
            translation_placeholders=placeholders,
        )

    # -----------------------------------------------------------------------
    # History and polling management
    # -----------------------------------------------------------------------

    def _append_history(self, data: dict[str, Any]) -> None:
        """Append a timestamped snapshot to the in-memory history ring buffer.

        Called only when the payload has changed (caller guarantees this). The deque automatically evicts the oldest entry when full.
        """
        snapshot = {
            "timestamp": dt_util.utcnow().isoformat(),
            "data": data,
        }
        self.api_history.append(snapshot)
        _LOGGER.debug(
            "API data changed for lieu %s (history: %d/%d)",
            self.lieu_conso,
            len(self.api_history),
            API_HISTORY_SIZE,
        )

    def _track_status(self, state: LocationState) -> None:
        """Note when the overall status changes. An unknown status is ignored, like a failed poll."""
        status = state.service_status
        if status is None or status is self._last_status:
            return
        if self._last_status is not None:
            self.status_changed_at = dt_util.utcnow()
        self._last_status = status

    def _adjust_update_interval(self, state: LocationState) -> None:
        """Switch between fast and normal polling intervals.

        Uses ACTIVE_OUTAGE_UPDATE_INTERVAL (60 s) during an active outage for more responsive end-of-panne detection, and falls back to the normal UPDATE_INTERVAL (180 s) otherwise.
        """
        target_seconds = (
            ACTIVE_OUTAGE_UPDATE_INTERVAL if state.has_ongoing_interruption else UPDATE_INTERVAL
        )
        target = timedelta(seconds=target_seconds)
        if self.update_interval != target:
            self.update_interval = target
            _LOGGER.debug(
                "Polling interval set to %ss for lieu %s",
                target_seconds,
                self.lieu_conso,
            )

    # -----------------------------------------------------------------------
    # Change notification
    # -----------------------------------------------------------------------

    def _fire_change_event(self, data: dict[str, Any]) -> None:
        """Fire a bus event carrying the full payload on each change.

        Called only when the payload has changed (caller guarantees this). Users can subscribe to ``hydropannes_data_changed`` to log or react to changes — e.g. append them to a file via the File integration — instead of the integration writing to disk itself.
        """
        self.hass.bus.async_fire(
            EVENT_DATA_CHANGED,
            {
                "entry_id": self.config_entry.entry_id,
                "lieu_consommation": self.lieu_conso,
                "timestamp": dt_util.utcnow().isoformat(),
                "data": data,
            },
        )
