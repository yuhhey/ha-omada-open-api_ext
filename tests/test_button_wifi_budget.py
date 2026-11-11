"""Tests for the Wi-Fi budget top-up and refill buttons."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

from custom_components.omada_open_api.budget import (
    PersonBudgetConfig,
    PersonBudgetState,
)
from custom_components.omada_open_api.button import (
    OmadaPersonBudgetAddMinutesButton,
    OmadaPersonBudgetRefillButton,
    _setup_wifi_budget_buttons,
)

PERSON_ID = "person.kid"


def _make_coordinator() -> MagicMock:
    """Return a fake OmadaBudgetCoordinator holding one configured person."""
    coordinator = MagicMock()
    coordinator.last_update_success = True
    coordinator.persons = {
        PERSON_ID: PersonBudgetConfig(
            person_entity_id=PERSON_ID, name="Kid", default_daily_minutes=60
        )
    }
    coordinator.states = {PERSON_ID: PersonBudgetState(daily_minutes=60)}
    coordinator.async_add_minutes = AsyncMock()
    coordinator.async_refill = AsyncMock()
    return coordinator


async def test_add_minutes_button_gives_back_its_fixed_amount() -> None:
    """Pressing a top-up button gives back exactly its configured minutes."""
    coordinator = _make_coordinator()
    button = OmadaPersonBudgetAddMinutesButton(
        coordinator, PERSON_ID, 15, "wifi_budget_add_15_min"
    )

    await button.async_press()

    coordinator.async_add_minutes.assert_awaited_once_with(PERSON_ID, 15)


async def test_refill_button_resets_todays_usage() -> None:
    """Pressing the refill button asks the coordinator to reset usage."""
    coordinator = _make_coordinator()
    button = OmadaPersonBudgetRefillButton(coordinator, PERSON_ID)

    await button.async_press()

    coordinator.async_refill.assert_awaited_once_with(PERSON_ID)


def test_setup_creates_three_buttons_per_person() -> None:
    """+15, +30, and refill are created for every configured person."""
    coordinator = _make_coordinator()
    added: list[object] = []

    _setup_wifi_budget_buttons(coordinator, added.extend)

    assert len(added) == 3


def test_setup_skips_when_no_budget_coordinator() -> None:
    """The setup helper is a no-op when the budget feature isn't configured."""
    added: list[object] = []

    _setup_wifi_budget_buttons(None, added.extend)

    assert added == []
