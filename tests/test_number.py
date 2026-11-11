"""Tests for the Wi-Fi budget daily-minutes number entity."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from custom_components.omada_open_api.budget import (
    PersonBudgetConfig,
    PersonBudgetState,
)
from custom_components.omada_open_api.number import (
    OmadaPersonBudgetDailyMinutesNumber,
    _setup_wifi_budget_numbers,
)

PERSON_ID = "person.kid"


def _make_coordinator(**state_overrides: object) -> MagicMock:
    """Return a fake OmadaBudgetCoordinator holding one configured person."""
    coordinator = MagicMock()
    coordinator.last_update_success = True
    coordinator.persons = {
        PERSON_ID: PersonBudgetConfig(
            person_entity_id=PERSON_ID, name="Kid", default_daily_minutes=60
        )
    }
    defaults: dict[str, object] = {"daily_minutes": 60}
    defaults.update(state_overrides)
    coordinator.states = {PERSON_ID: PersonBudgetState(**defaults)}  # type: ignore[arg-type]
    coordinator.async_set_daily_minutes = AsyncMock()
    return coordinator


def test_native_value_reflects_live_state() -> None:
    """The number reports the person's current daily budget."""
    coordinator = _make_coordinator(daily_minutes=90)
    entity = OmadaPersonBudgetDailyMinutesNumber(coordinator, PERSON_ID)

    assert entity.native_value == 90.0


async def test_set_native_value_calls_coordinator() -> None:
    """Changing the number asks the coordinator to live-edit the budget."""
    coordinator = _make_coordinator()
    entity = OmadaPersonBudgetDailyMinutesNumber(coordinator, PERSON_ID)

    await entity.async_set_native_value(45)

    coordinator.async_set_daily_minutes.assert_awaited_once_with(PERSON_ID, 45)


def test_unavailable_without_a_state() -> None:
    """A person with no resolved state (not yet polled) is unavailable."""
    coordinator = _make_coordinator()
    coordinator.states = {}
    entity = OmadaPersonBudgetDailyMinutesNumber(coordinator, PERSON_ID)

    assert entity.available is False
    assert entity.native_value is None


def test_setup_skips_when_no_budget_coordinator() -> None:
    """The setup helper is a no-op when the budget feature isn't configured."""
    added: list[object] = []

    _setup_wifi_budget_numbers(None, added.extend)

    assert added == []


def test_setup_creates_one_number_per_person() -> None:
    """The setup helper creates one entity per configured person."""
    coordinator = _make_coordinator()
    added: list[object] = []

    _setup_wifi_budget_numbers(coordinator, added.extend)

    assert len(added) == 1
    assert isinstance(added[0], OmadaPersonBudgetDailyMinutesNumber)
