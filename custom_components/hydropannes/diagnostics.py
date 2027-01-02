"""Diagnostics support for Hydro-Pannes.

Exposes coordinator state and recent API history for the HA diagnostics download feature.  All sensitive fields (lieu de consommation ID) are masked before being returned so the report is safe to share publicly in GitHub issues.

Note: a custom partial-masking helper is used instead of the standard ``async_redact_data`` so that the last 4 digits remain visible — this keeps multi-location reports diagnosable while still hiding the identifier.
"""

from __future__ import annotations

import copy
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .coordinator import HydroPannesConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: HydroPannesConfigEntry
) -> dict[str, Any]:
    """Build a diagnostics report for a config entry.

    The report contains:
    - Config entry metadata (entry_id, version, title).
    - Coordinator health: last update success, polling interval, API compatibility flag, last success timestamp if available, and lifetime poll/change/error counters with the last error details.
    - The current API payload (redacted).
    - The last API_HISTORY_SIZE distinct payloads with timestamps (redacted).
    """
    coordinator = entry.runtime_data
    last_error = coordinator.last_error
    if last_error:
        # Some aiohttp errors quote the URL they failed on, which ends with the number.
        message = last_error["message"].replace(
            coordinator.lieu_conso, _mask(coordinator.lieu_conso)
        )
        last_error = {**last_error, "message": message}

    coordinator_info: dict[str, Any] = {
        "last_update_success": coordinator.last_update_success,
        "update_interval": str(coordinator.update_interval),
        # Indicates whether the last API response had the expected schema.
        "api_compatible": coordinator.api_compatible,
        # Lifetime counters (reset on each HA restart).
        "total_polls": coordinator.total_polls,
        "total_changes": coordinator.total_changes,
        "total_errors": coordinator.total_errors,
        # None if no error has occurred since the last HA restart.
        "last_error": last_error,
        # UTC timestamp of the last successful fetch, or None before the first.
        "last_success_time": (
            coordinator.last_success_time.isoformat() if coordinator.last_success_time else None
        ),
    }

    # Deep-copy each history snapshot before redacting so the coordinator's in-memory data is never mutated by the diagnostics call.
    api_history = [
        {
            "timestamp": snapshot["timestamp"],
            "data": _redact_data(snapshot["data"]),
        }
        for snapshot in coordinator.api_history
    ]

    return {
        "entry": {
            "entry_id": entry.entry_id,
            "version": entry.version,
            "minor_version": entry.minor_version,
            "domain": entry.domain,
            # User-chosen, so it can be a street address.
            "title": "**REDACTED**",
            "data": {"lieu_consommation": _mask(coordinator.lieu_conso)},
            "options": dict(entry.options),
        },
        "coordinator": coordinator_info,
        "current_data": _redact_data(dict(coordinator.data.raw)) if coordinator.data else None,
        "api_history": api_history,
    }


def _redact_data(data: dict[str, Any]) -> dict[str, Any]:
    """Return a deep copy of an API payload with ``idLieuConso`` masked.

    Uses deepcopy to ensure the original coordinator data is never modified, even if the dict contains nested mutable objects (e.g. the interruptions list).
    """
    if not data:
        return {}

    redacted = copy.deepcopy(data)

    if "idLieuConso" in redacted:
        redacted["idLieuConso"] = _mask(str(redacted["idLieuConso"]))

    # The municipality code tells which town the location is in.
    for interruption in redacted.get("interruptions") or []:
        if isinstance(interruption, dict) and "codeMunicipal" in interruption:
            interruption["codeMunicipal"] = "**REDACTED**"

    return redacted


def _mask(lieu: str) -> str:
    """Hide a consumption location number except for its last 4 digits."""
    return f"****{lieu[-4:]}" if len(lieu) > 4 else "****"
