"""Tests for per-person Wi-Fi time budget logic."""

from __future__ import annotations

import datetime as dt
from typing import TYPE_CHECKING

from homeassistant.helpers import entity_registry as er

from custom_components.omada_open_api.budget import (
    EnforcementAction,
    PersonBudgetState,
    add_minutes,
    compute_action,
    compute_kb_per_minute,
    is_exceeded,
    is_unknown_client,
    refill,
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
    now = dt.datetime(2026, 11, 11, 10, 0, tzinfo=dt.UTC)
    reset_time = dt.time(0, 0)
    state = PersonBudgetState(daily_minutes=60, last_reset="2026-11-11")

    idle_state = update_budget(
        state, active=False, elapsed_seconds=120, now=now, reset_time=reset_time
    )
    assert idle_state.accumulated_seconds == 0

    active_state = update_budget(
        idle_state, active=True, elapsed_seconds=120, now=now, reset_time=reset_time
    )
    assert active_state.accumulated_seconds == 120


def test_update_budget_resets_after_daily_boundary() -> None:
    """Crossing the configured reset time starts a fresh accumulation."""
    reset_time = dt.time(0, 0)
    state = PersonBudgetState(
        daily_minutes=60, accumulated_seconds=3500, last_reset="2026-11-10"
    )
    now_next_day = dt.datetime(2026, 11, 11, 0, 5, tzinfo=dt.UTC)

    new_state = update_budget(
        state, active=True, elapsed_seconds=60, now=now_next_day, reset_time=reset_time
    )

    assert new_state.last_reset == "2026-11-11"
    assert new_state.accumulated_seconds == 60


def test_update_budget_preserves_manual_switches_across_reset() -> None:
    """hard_block, block_override and daily_minutes survive a reset untouched."""
    reset_time = dt.time(0, 0)
    state = PersonBudgetState(
        daily_minutes=90,
        accumulated_seconds=3600,
        last_reset="2026-11-10",
        hard_block=True,
        block_override=True,
    )
    now_next_day = dt.datetime(2026, 11, 11, 0, 5, tzinfo=dt.UTC)

    new_state = update_budget(
        state, active=False, elapsed_seconds=0, now=now_next_day, reset_time=reset_time
    )

    assert new_state.accumulated_seconds == 0
    assert new_state.daily_minutes == 90
    assert new_state.hard_block is True
    assert new_state.block_override is True


def test_add_minutes_gives_back_time_clamped_at_zero() -> None:
    """A top-up reduces accumulated usage but never below zero."""
    state = PersonBudgetState(daily_minutes=60, accumulated_seconds=300)

    topped_up = add_minutes(state, 4)
    assert topped_up.accumulated_seconds == 60  # 300s - 4*60s

    over_topped_up = add_minutes(topped_up, 10)
    assert over_topped_up.accumulated_seconds == 0


def test_refill_resets_accumulated_usage_only() -> None:
    """Refill zeroes today's usage without touching the other fields."""
    state = PersonBudgetState(
        daily_minutes=60, accumulated_seconds=3600, hard_block=True
    )

    refilled = refill(state)

    assert refilled.accumulated_seconds == 0
    assert refilled.hard_block is True  # unrelated manual switch untouched


def test_remaining_and_exceeded_respect_unlimited_budget() -> None:
    """daily_minutes=0 means unlimited: never exceeded, remaining reported as 0."""
    unlimited = PersonBudgetState(daily_minutes=0, accumulated_seconds=999999)

    assert is_exceeded(unlimited) is False
    assert remaining_seconds(unlimited) == 0


def test_remaining_and_exceeded_at_budget_limit() -> None:
    """Hitting the configured limit exactly counts as exceeded, with 0 remaining."""
    state = PersonBudgetState(daily_minutes=1, accumulated_seconds=60)

    assert is_exceeded(state) is True
    assert remaining_seconds(state) == 0


def test_compute_action_hard_block_wins_over_everything() -> None:
    """A manual hard_block always blocks while enforcement is on at all."""
    state = PersonBudgetState(daily_minutes=60, hard_block=True, block_override=True)

    action = compute_action(state, exceeded=False, global_enforce=True)

    assert action is EnforcementAction.BLOCK


def test_compute_action_exceeded_throttles_by_default() -> None:
    """An exceeded budget throttles (not blocks) when nothing overrides it."""
    state = PersonBudgetState(daily_minutes=60)

    action = compute_action(state, exceeded=True, global_enforce=True)

    assert action is EnforcementAction.THROTTLE


def test_compute_action_override_suppresses_throttle_not_hard_block() -> None:
    """block_override lifts the throttle but does not affect a hard_block."""
    overridden = PersonBudgetState(daily_minutes=60, block_override=True)
    assert (
        compute_action(overridden, exceeded=True, global_enforce=True)
        is EnforcementAction.NONE
    )

    both = PersonBudgetState(daily_minutes=60, block_override=True, hard_block=True)
    assert (
        compute_action(both, exceeded=True, global_enforce=True)
        is EnforcementAction.BLOCK
    )


def test_compute_action_global_enforce_off_is_a_full_stop() -> None:
    """Global enforce off overrides even a manual hard_block — pure observe mode."""
    state = PersonBudgetState(daily_minutes=60, hard_block=True)

    action = compute_action(state, exceeded=True, global_enforce=False)

    assert action is EnforcementAction.NONE


def test_compute_kb_per_minute_normal_delta() -> None:
    """A positive byte delta over one minute converts to KB/minute."""
    start = dt.datetime(2026, 11, 12, 10, 0, tzinfo=dt.UTC)
    end = start + dt.timedelta(minutes=1)

    rate = compute_kb_per_minute(0, start, 1024 * 500, end)

    assert rate == 500.0


def test_compute_kb_per_minute_counter_rollback_reads_as_zero() -> None:
    """A smaller counter than before (device reconnected) reads as 0, not negative."""
    start = dt.datetime(2026, 11, 12, 10, 0, tzinfo=dt.UTC)
    end = start + dt.timedelta(minutes=1)

    rate = compute_kb_per_minute(1024 * 1000, start, 1024 * 10, end)

    assert rate == 0.0


def test_is_unknown_client_true_for_an_unlisted_mac() -> None:
    """A MAC that is neither a known person's nor exempt is unknown."""
    assert is_unknown_client(
        "AA", "SomeSSID", known_macs=set(), exempt_macs=set(), exempt_ssids=set()
    )


def test_is_unknown_client_false_when_known() -> None:
    """A MAC resolved for a budgeted person is never unknown."""
    assert not is_unknown_client(
        "AA", None, known_macs={"AA"}, exempt_macs=set(), exempt_ssids=set()
    )


def test_is_unknown_client_false_when_exempt_mac() -> None:
    """An exempt infrastructure MAC is never unknown."""
    assert not is_unknown_client(
        "AA", None, known_macs=set(), exempt_macs={"AA"}, exempt_ssids=set()
    )


def test_is_unknown_client_false_on_exempt_ssid() -> None:
    """Any client on an exempt SSID (e.g. guest) is never unknown, whatever its MAC."""
    assert not is_unknown_client(
        "AA", "Guest", known_macs=set(), exempt_macs=set(), exempt_ssids={"Guest"}
    )


def test_is_unknown_client_wired_client_ignores_empty_ssid() -> None:
    """A wired client (no SSID) is judged on its MAC alone, never SSID-exempted."""
    assert is_unknown_client(
        "AA", None, known_macs=set(), exempt_macs=set(), exempt_ssids={"Guest"}
    )
