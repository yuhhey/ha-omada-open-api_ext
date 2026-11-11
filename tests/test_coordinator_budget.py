"""Tests for OmadaBudgetCoordinator enforcement and persistence."""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock

from homeassistant.util import dt as dt_util

from custom_components.omada_open_api.budget import (
    PersonBudgetConfig,
    PersonBudgetState,
)
from custom_components.omada_open_api.coordinator import OmadaBudgetCoordinator

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

PERSON_ID = "person.kid"
CLIENT_MAC = "AA:BB:CC:DD:EE:01"


def _today_as_last_reset() -> str:
    """Return today's local date — a reset_time of midnight's current period.

    Keeps a pre-seeded PersonBudgetState from looking stale (and being
    reset back to 0) when a test hands the coordinator a tick at the real
    current wall-clock time.
    """
    return dt_util.now().date().isoformat()


def _make_client_coordinator(mac: str, *, active: bool, blocked: bool) -> MagicMock:
    """Return a fake OmadaClientCoordinator holding one client."""
    coord = MagicMock()
    coord.site_id = "site-1"
    coord.data = {mac: {"active": active, "blocked": blocked}}
    coord.api_client.block_client = AsyncMock()
    coord.api_client.unblock_client = AsyncMock()
    return coord


def _make_coordinator(
    hass: HomeAssistant,
    client_coordinator: MagicMock,
    *,
    enforce: bool,
    daily_minutes: int = 1,
) -> OmadaBudgetCoordinator:
    store = MagicMock()
    store.async_load = AsyncMock(return_value=None)
    store.async_save = AsyncMock()
    coordinator = OmadaBudgetCoordinator(
        hass=hass,
        client_coordinators=[client_coordinator],
        persons=[
            PersonBudgetConfig(
                person_entity_id=PERSON_ID, name="Kid", daily_minutes=daily_minutes
            )
        ],
        reset_time=dt.time(0, 0),
        store=store,
    )
    coordinator.enforce = enforce
    hass.states.async_set(
        PERSON_ID, "home", {"device_trackers": ["device_tracker.kid_phone"]}
    )
    return coordinator


async def test_budget_coordinator_blocks_client_once_exceeded(
    hass: HomeAssistant,
) -> None:
    """An exceeded, enforced budget blocks every MAC the person is linked to."""
    client_coordinator = _make_client_coordinator(
        CLIENT_MAC, active=True, blocked=False
    )
    coordinator = _make_coordinator(hass, client_coordinator, enforce=True)
    coordinator.states[PERSON_ID] = PersonBudgetState(
        accumulated_seconds=3600, last_reset=_today_as_last_reset()
    )

    # Patch the MAC resolution so the test doesn't need a real entity registry
    # entry — the coordinator's own resolution is covered in test_budget.py.
    coordinator._resolve_person_macs = lambda person_id: {CLIENT_MAC}

    await coordinator._async_update_data()

    client_coordinator.api_client.block_client.assert_awaited_once_with(
        "site-1", CLIENT_MAC
    )


async def test_budget_coordinator_does_not_block_when_observe_only(
    hass: HomeAssistant,
) -> None:
    """With enforcement off, an exceeded budget never calls block_client."""
    client_coordinator = _make_client_coordinator(
        CLIENT_MAC, active=True, blocked=False
    )
    coordinator = _make_coordinator(hass, client_coordinator, enforce=False)
    coordinator._resolve_person_macs = lambda person_id: {CLIENT_MAC}

    # Force the state to already be over budget before the tick.
    coordinator.states[PERSON_ID] = PersonBudgetState(
        accumulated_seconds=3600, last_reset=_today_as_last_reset()
    )

    await coordinator._async_update_data()

    client_coordinator.api_client.block_client.assert_not_awaited()


async def test_budget_coordinator_unblocks_after_reset(hass: HomeAssistant) -> None:
    """A budget-blocked client is unblocked once a new period starts."""
    client_coordinator = _make_client_coordinator(
        CLIENT_MAC, active=False, blocked=True
    )
    coordinator = _make_coordinator(hass, client_coordinator, enforce=True)
    coordinator._resolve_person_macs = lambda person_id: {CLIENT_MAC}

    coordinator.states[PERSON_ID] = PersonBudgetState(
        accumulated_seconds=3600,
        last_reset="2000-01-01",  # forces a reset on the next tick
        blocked_by_budget=True,
    )

    await coordinator._async_update_data()

    client_coordinator.api_client.unblock_client.assert_awaited_once_with(
        "site-1", CLIENT_MAC
    )
