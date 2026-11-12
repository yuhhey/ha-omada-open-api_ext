"""Tests for the Wi-Fi budget switches: enforce, hard_block, override."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from custom_components.omada_open_api.budget import (
    PersonBudgetConfig,
    PersonBudgetState,
)
from custom_components.omada_open_api.switch import (
    OmadaBudgetEnforcementSwitch,
    OmadaPersonBlockOverrideSwitch,
    OmadaPersonHardBlockSwitch,
)

PERSON_ID = "person.kid"


def _make_coordinator(**state_overrides: object) -> MagicMock:
    """Return a fake OmadaBudgetCoordinator holding one configured person."""
    coordinator = MagicMock()
    coordinator.last_update_success = True
    coordinator.enforce = False
    coordinator.persons = {
        PERSON_ID: PersonBudgetConfig(
            person_entity_id=PERSON_ID, name="Kid", default_daily_minutes=60
        )
    }
    defaults: dict[str, object] = {"daily_minutes": 60}
    defaults.update(state_overrides)
    coordinator.states = {PERSON_ID: PersonBudgetState(**defaults)}  # type: ignore[arg-type]
    coordinator.async_set_enforce = AsyncMock()
    coordinator.async_set_hard_block = AsyncMock()
    coordinator.async_set_block_override = AsyncMock()
    return coordinator


async def test_enforcement_switch_reflects_and_sets_global_enforce() -> None:
    """The global switch mirrors coordinator.enforce and can toggle it."""
    coordinator = _make_coordinator()
    switch = OmadaBudgetEnforcementSwitch(coordinator)
    assert switch.is_on is False

    await switch.async_turn_on()
    coordinator.async_set_enforce.assert_awaited_once_with(True)

    await switch.async_turn_off()
    coordinator.async_set_enforce.assert_awaited_with(False)


async def test_hard_block_switch_reflects_and_sets_state() -> None:
    """The hard-block switch mirrors and sets a person's hard_block flag."""
    coordinator = _make_coordinator(hard_block=True)
    switch = OmadaPersonHardBlockSwitch(coordinator, PERSON_ID)
    assert switch.is_on is True

    await switch.async_turn_off()

    coordinator.async_set_hard_block.assert_awaited_once_with(PERSON_ID, False)


async def test_override_switch_reflects_and_sets_state() -> None:
    """The override switch mirrors and sets a person's block_override flag."""
    coordinator = _make_coordinator(block_override=False)
    switch = OmadaPersonBlockOverrideSwitch(coordinator, PERSON_ID)
    assert switch.is_on is False

    await switch.async_turn_on()

    coordinator.async_set_block_override.assert_awaited_once_with(PERSON_ID, True)


def test_person_switches_unavailable_without_a_state() -> None:
    """A person with no resolved state (not yet polled) is unavailable."""
    coordinator = _make_coordinator()
    coordinator.states = {}

    hard_block = OmadaPersonHardBlockSwitch(coordinator, PERSON_ID)
    override = OmadaPersonBlockOverrideSwitch(coordinator, PERSON_ID)

    assert hard_block.available is False
    assert hard_block.is_on is None
    assert override.available is False
    assert override.is_on is None
