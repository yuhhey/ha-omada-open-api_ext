"""Tests for config entry migration (removal of the legacy Wi-Fi budget)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.omada_open_api import async_migrate_entry
from custom_components.omada_open_api.const import CONF_SELECTED_CLIENTS, DOMAIN

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_LEGACY_BUDGET_OPTIONS = {
    "enable_wifi_budget": True,
    "budget_persons": {"person.anna": {"name": "Anna", "daily_minutes": 60}},
    "budget_reset_time": "00:00",
    "budget_throttle_down_kbps": 64,
    "budget_throttle_up_kbps": 32,
    "budget_active_kb_per_minute": 200,
    "budget_block_unknown_macs": True,
    "budget_exempt_macs": ["AA-BB-CC-DD-EE-FF"],
    "budget_exempt_ssids": ["Guest"],
    "budget_usage_log": True,
}


def _legacy_entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        entry_id="legacy_entry",
        version=1,
        minor_version=1,
        options={
            CONF_SELECTED_CLIENTS: ["11-22-33-44-55-66"],
            **_LEGACY_BUDGET_OPTIONS,
        },
    )
    entry.add_to_hass(hass)
    return entry


async def test_migrate_drops_legacy_budget_options(hass: HomeAssistant) -> None:
    """Migration removes every budget option and keeps unrelated ones."""
    entry = _legacy_entry(hass)

    assert await async_migrate_entry(hass, entry) is True

    assert dict(entry.options) == {CONF_SELECTED_CLIENTS: ["11-22-33-44-55-66"]}
    assert entry.minor_version == 2


async def test_migrate_removes_budget_devices_and_store(
    hass: HomeAssistant, hass_storage: dict[str, Any]
) -> None:
    """Migration removes person budget devices and the persisted budget state."""
    entry = _legacy_entry(hass)
    registry = dr.async_get(hass)
    budget_device = registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "budget_person.anna")},
    )
    client_device = registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, "11-22-33-44-55-66")},
    )
    store_key = f"{DOMAIN}_budget_{entry.entry_id}"
    hass_storage[store_key] = {"version": 1, "key": store_key, "data": {}}

    assert await async_migrate_entry(hass, entry) is True

    assert registry.async_get(budget_device.id) is None
    assert registry.async_get(client_device.id) is not None
    assert store_key not in hass_storage


async def test_migrate_rejects_newer_major_version(hass: HomeAssistant) -> None:
    """A config entry from a newer major version is not downgraded."""
    entry = MockConfigEntry(domain=DOMAIN, version=2, minor_version=1)
    entry.add_to_hass(hass)

    assert await async_migrate_entry(hass, entry) is False
