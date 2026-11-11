"""Tests for per-person Wi-Fi time budget logic."""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING

from homeassistant.helpers import entity_registry as er

from custom_components.omada_open_api.budget import (
    PersonBudgetConfig,
    PersonBudgetState,
    is_exceeded,
    remaining_seconds,
    resolve_person_macs,
    update_budget,
)
from custom_components.omada_open_api.const import DOMAIN

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

CLIENT_MAC = "AA:BB:CC:DD:EE:01"
AP_MAC = "AA:BB:CC:DD:EE:99"


def _register_client_tracker(hass: HomeAssistant, mac: str) -> str:
    """Register this integration's client device_tracker entity for `mac`."""
    registry = er.async_get(hass)
    entry = registry.async_get_or_create(
        "device_tracker",
        DOMAIN,
        f"{DOMAIN}_{mac}",
        suggested_object_id=f"client_{mac}",
    )
    return entry.entity_id


def _register_infra_tracker(hass: HomeAssistant, mac: str) -> str:
    """Register this integration's infrastructure device_tracker for `mac`."""
    registry = er.async_get(hass)
    entry = registry.async_get_or_create(
        "device_tracker",
        DOMAIN,
        f"{DOMAIN}_device_{mac}",
        suggested_object_id=f"device_{mac}",
    )
    return entry.entity_id


def test_resolve_person_macs_returns_linked_client_mac(hass: HomeAssistant) -> None:
    """A person's own client tracker resolves back to its MAC."""
    tracker_entity_id = _register_client_tracker(hass, CLIENT_MAC)
    hass.states.async_set(
        "person.kid", "home", {"device_trackers": [tracker_entity_id]}
    )

    assert resolve_person_macs(hass, "person.kid") == {CLIENT_MAC}


def test_resolve_person_macs_excludes_infra_and_foreign_trackers(
    hass: HomeAssistant,
) -> None:
    """Infrastructure trackers and other platforms' trackers are not people's clients."""
    client_entity_id = _register_client_tracker(hass, CLIENT_MAC)
    infra_entity_id = _register_infra_tracker(hass, AP_MAC)
    registry = er.async_get(hass)
    foreign_entry = registry.async_get_or_create(
        "device_tracker", "mobile_app", "foreign-unique-id"
    )

    hass.states.async_set(
        "person.kid",
        "home",
        {
            "device_trackers": [
                client_entity_id,
                infra_entity_id,
                foreign_entry.entity_id,
            ]
        },
    )

    assert resolve_person_macs(hass, "person.kid") == {CLIENT_MAC}


def test_resolve_person_macs_no_person_state(hass: HomeAssistant) -> None:
    """An unknown person entity resolves to no MACs."""
    assert resolve_person_macs(hass, "person.ghost") == set()


def test_update_budget_accumulates_only_while_active() -> None:
    """Elapsed time is only added to the total while the person is active."""
    config = PersonBudgetConfig(
        person_entity_id="person.kid", name="Kid", daily_minutes=60
    )
    now = dt.datetime(2026, 11, 11, 10, 0, tzinfo=dt.UTC)
    reset_time = dt.time(0, 0)
    state = PersonBudgetState(last_reset="2026-11-11")

    idle_state = update_budget(
        config, state, active=False, elapsed_seconds=120, now=now, reset_time=reset_time
    )
    assert idle_state.accumulated_seconds == 0

    active_state = update_budget(
        config,
        idle_state,
        active=True,
        elapsed_seconds=120,
        now=now,
        reset_time=reset_time,
    )
    assert active_state.accumulated_seconds == 120


def test_update_budget_resets_after_daily_boundary() -> None:
    """Crossing the configured reset time starts a fresh accumulation."""
    config = PersonBudgetConfig(
        person_entity_id="person.kid", name="Kid", daily_minutes=60
    )
    reset_time = dt.time(0, 0)
    state = PersonBudgetState(accumulated_seconds=3500, last_reset="2026-11-10")
    now_next_day = dt.datetime(2026, 11, 11, 0, 5, tzinfo=dt.UTC)

    new_state = update_budget(
        config,
        state,
        active=True,
        elapsed_seconds=60,
        now=now_next_day,
        reset_time=reset_time,
    )

    assert new_state.last_reset == "2026-11-11"
    assert new_state.accumulated_seconds == 60


def test_update_budget_carries_blocked_flag_across_reset() -> None:
    """blocked_by_budget survives the reset so the caller knows to unblock."""
    config = PersonBudgetConfig(
        person_entity_id="person.kid", name="Kid", daily_minutes=60
    )
    reset_time = dt.time(0, 0)
    state = PersonBudgetState(
        accumulated_seconds=3600, last_reset="2026-11-10", blocked_by_budget=True
    )
    now_next_day = dt.datetime(2026, 11, 11, 0, 5, tzinfo=dt.UTC)

    new_state = update_budget(
        config,
        state,
        active=False,
        elapsed_seconds=0,
        now=now_next_day,
        reset_time=reset_time,
    )

    assert new_state.blocked_by_budget is True
    assert new_state.accumulated_seconds == 0


def test_remaining_and_exceeded_respect_unlimited_budget() -> None:
    """daily_minutes=0 means unlimited: never exceeded, remaining reported as 0."""
    unlimited = PersonBudgetConfig(
        person_entity_id="person.adult", name="Adult", daily_minutes=0
    )
    state = PersonBudgetState(accumulated_seconds=999999)

    assert is_exceeded(unlimited, state) is False
    assert remaining_seconds(unlimited, state) == 0


def test_remaining_and_exceeded_at_budget_limit() -> None:
    """Hitting the configured limit exactly counts as exceeded, with 0 remaining."""
    config = PersonBudgetConfig(
        person_entity_id="person.kid", name="Kid", daily_minutes=1
    )
    state = PersonBudgetState(accumulated_seconds=60)

    assert is_exceeded(config, state) is True
    assert remaining_seconds(config, state) == 0
