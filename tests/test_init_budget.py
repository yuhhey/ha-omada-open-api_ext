"""Tests for Wi-Fi budget coordinator wiring in async_setup_entry."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import entity_registry as er

from custom_components.omada_open_api.const import (
    CONF_BUDGET_PERSONS,
    CONF_ENABLE_WIFI_BUDGET,
    CONF_SELECTED_CLIENTS,
    DOMAIN,
)

from .test_init import _build_entry, _patch_api_client

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

CLIENT_MAC = "11-22-33-44-55-AA"


def _link_person_to_client_tracker(hass: HomeAssistant, mac: str) -> None:
    """Register this integration's client tracker and link a person to it."""
    registry = er.async_get(hass)
    tracker_entry = registry.async_get_or_create(
        "device_tracker",
        DOMAIN,
        f"{DOMAIN}_{mac}",
        suggested_object_id="client_kid_phone",
    )
    hass.states.async_set(
        "person.kid", "home", {"device_trackers": [tracker_entry.entity_id]}
    )


async def test_setup_entry_creates_budget_coordinator_for_linked_person(
    hass: HomeAssistant,
) -> None:
    """A person linked to a tracked client gets a configured budget coordinator."""
    _link_person_to_client_tracker(hass, CLIENT_MAC)

    entry = _build_entry(
        hass,
        data_overrides={CONF_SELECTED_CLIENTS: [CLIENT_MAC]},
        options={
            CONF_ENABLE_WIFI_BUDGET: True,
            CONF_BUDGET_PERSONS: {"person.kid": {"name": "Kid", "daily_minutes": 60}},
        },
    )
    patcher, _mock_client = _patch_api_client()

    with patcher:
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    budget_coordinator = entry.runtime_data.budget_coordinator
    assert budget_coordinator is not None
    assert "person.kid" in budget_coordinator.persons
    assert budget_coordinator.persons["person.kid"].daily_minutes == 60


async def test_setup_entry_without_enable_toggle_skips_budget_coordinator(
    hass: HomeAssistant,
) -> None:
    """Without CONF_ENABLE_WIFI_BUDGET, no budget coordinator is created."""
    _link_person_to_client_tracker(hass, CLIENT_MAC)

    entry = _build_entry(
        hass,
        data_overrides={CONF_SELECTED_CLIENTS: [CLIENT_MAC]},
        options={
            CONF_BUDGET_PERSONS: {"person.kid": {"name": "Kid", "daily_minutes": 60}},
        },
    )
    patcher, _mock_client = _patch_api_client()

    with patcher:
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.budget_coordinator is None


async def test_setup_entry_without_configured_persons_skips_budget_coordinator(
    hass: HomeAssistant,
) -> None:
    """Enabling the feature with no configured persons creates no coordinator."""
    entry = _build_entry(
        hass,
        data_overrides={CONF_SELECTED_CLIENTS: [CLIENT_MAC]},
        options={CONF_ENABLE_WIFI_BUDGET: True},
    )
    patcher, _mock_client = _patch_api_client()

    with patcher:
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.budget_coordinator is None
