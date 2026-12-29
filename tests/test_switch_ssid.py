"""Tests for SSID switches."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock

from homeassistant.exceptions import HomeAssistantError
import pytest

from custom_components.omada_open_api.api import OmadaApiError
from custom_components.omada_open_api.const import DOMAIN
from custom_components.omada_open_api.coordinator import OmadaSiteCoordinator
from custom_components.omada_open_api.switch import OmadaSsidSwitch

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


def _create_ssid_switch(
    hass: HomeAssistant,
    ssid_data: dict,
    coordinator_data: dict | None = None,
) -> OmadaSsidSwitch:
    """Helper to create an SSID switch for testing."""
    mock_api_client = MagicMock()
    mock_api_client.api_url = "https://test.example.com"
    mock_api_client.update_ssid_enable_status = AsyncMock()

    coordinator = MagicMock(spec=OmadaSiteCoordinator)
    coordinator.hass = hass
    coordinator.site_id = "site_001"
    coordinator.site_name = "Test Site"
    coordinator.api_client = mock_api_client
    coordinator.data = coordinator_data or {
        "ssids": [ssid_data],
        "site_id": "site_001",
        "site_name": "Test Site",
    }
    coordinator.last_update_success = True
    coordinator.async_request_refresh = AsyncMock()

    return OmadaSsidSwitch(
        coordinator=coordinator,
        site_device_id="site_site_001",
        ssid_data=ssid_data,
    )


async def test_ssid_switch_unique_id(hass: HomeAssistant) -> None:
    """Test SSID switch has correct unique ID."""
    ssid_data = {
        "ssidId": "ssid_001",
        "wlanId": "wlan_001",
        "ssidName": "HomeWiFi",
        "ssidEnable": True,
    }
    switch = _create_ssid_switch(hass, ssid_data)
    assert switch.unique_id == "omada_open_api_site_001_ssid_ssid_001_enabled"


async def test_ssid_switch_device_info(hass: HomeAssistant) -> None:
    """Test SSID switch links to Site device."""
    ssid_data = {
        "ssidId": "ssid_001",
        "wlanId": "wlan_001",
        "ssidName": "HomeWiFi",
        "ssidEnable": True,
    }
    switch = _create_ssid_switch(hass, ssid_data)
    device_info = switch.device_info
    assert (DOMAIN, "site_site_001") in device_info.get("identifiers", set())


async def test_ssid_switch_is_on_when_ssid_enabled(hass: HomeAssistant) -> None:
    """Test SSID switch reports on when the SSID is enabled."""
    ssid_data = {
        "ssidId": "ssid_001",
        "wlanId": "wlan_001",
        "ssidName": "HomeWiFi",
        "ssidEnable": True,
    }
    switch = _create_ssid_switch(hass, ssid_data)
    assert switch.is_on is True


async def test_ssid_switch_is_off_when_ssid_disabled(hass: HomeAssistant) -> None:
    """Test SSID switch reports off when the SSID is disabled."""
    ssid_data = {
        "ssidId": "ssid_001",
        "wlanId": "wlan_001",
        "ssidName": "HomeWiFi",
        "ssidEnable": False,
    }
    switch = _create_ssid_switch(hass, ssid_data)
    assert switch.is_on is False


async def test_ssid_switch_icon_on(hass: HomeAssistant) -> None:
    """Test SSID switch shows wifi icon when on."""
    ssid_data = {
        "ssidId": "ssid_001",
        "wlanId": "wlan_001",
        "ssidName": "HomeWiFi",
        "ssidEnable": True,
    }
    switch = _create_ssid_switch(hass, ssid_data)
    assert switch.icon == "mdi:wifi"


async def test_ssid_switch_icon_off(hass: HomeAssistant) -> None:
    """Test SSID switch shows wifi-off icon when off."""
    ssid_data = {
        "ssidId": "ssid_001",
        "wlanId": "wlan_001",
        "ssidName": "HomeWiFi",
        "ssidEnable": False,
    }
    switch = _create_ssid_switch(hass, ssid_data)
    assert switch.icon == "mdi:wifi-off"


async def test_ssid_switch_turn_on(hass: HomeAssistant) -> None:
    """Turning on enables the SSID through the dedicated enable endpoint."""
    ssid_data = {
        "ssidId": "ssid_001",
        "wlanId": "wlan_001",
        "ssidName": "HomeWiFi",
        "ssidEnable": False,
    }
    switch = _create_ssid_switch(hass, ssid_data)

    await switch.async_turn_on()

    api = switch.coordinator.api_client
    api.update_ssid_enable_status.assert_awaited_once_with("site_001", "ssid_001", True)
    assert switch.is_on is True
    switch.coordinator.async_request_refresh.assert_awaited_once()


async def test_ssid_switch_turn_off(hass: HomeAssistant) -> None:
    """Turning off disables the SSID through the dedicated enable endpoint."""
    ssid_data = {
        "ssidId": "ssid_001",
        "wlanId": "wlan_001",
        "ssidName": "HomeWiFi",
        "ssidEnable": True,
    }
    switch = _create_ssid_switch(hass, ssid_data)

    await switch.async_turn_off()

    api = switch.coordinator.api_client
    api.update_ssid_enable_status.assert_awaited_once_with(
        "site_001", "ssid_001", False
    )
    assert switch.is_on is False


async def test_ssid_switch_turn_on_permission_error(hass: HomeAssistant) -> None:
    """Test turning on SSID with permission error raises HomeAssistantError."""
    ssid_data = {
        "ssidId": "ssid_001",
        "wlanId": "wlan_001",
        "ssidName": "HomeWiFi",
        "ssidEnable": False,
    }
    switch = _create_ssid_switch(hass, ssid_data)
    switch.coordinator.api_client.update_ssid_enable_status = AsyncMock(
        side_effect=OmadaApiError("Permission denied", error_code=-1007)
    )

    with pytest.raises(HomeAssistantError, match="Permission denied"):
        await switch.async_turn_on()

    # State should not change on error
    assert switch.is_on is False


async def test_ssid_switch_turn_off_api_error(hass: HomeAssistant) -> None:
    """Test turning off SSID with API error raises HomeAssistantError."""
    ssid_data = {
        "ssidId": "ssid_001",
        "wlanId": "wlan_001",
        "ssidName": "HomeWiFi",
        "ssidEnable": True,
    }
    switch = _create_ssid_switch(hass, ssid_data)
    switch.coordinator.api_client.update_ssid_enable_status = AsyncMock(
        side_effect=OmadaApiError("API Error")
    )

    with pytest.raises(HomeAssistantError):
        await switch.async_turn_off()

    # State should not change on error
    assert switch.is_on is True


async def test_ssid_switch_async_update(hass: HomeAssistant) -> None:
    """Test SSID switch updates state from coordinator data."""
    ssid_data = {
        "ssidId": "ssid_001",
        "wlanId": "wlan_001",
        "ssidName": "HomeWiFi",
        "ssidEnable": True,
    }
    switch = _create_ssid_switch(hass, ssid_data)

    # Change coordinator data
    switch.coordinator.data = {
        "ssids": [
            {
                "ssidId": "ssid_001",
                "wlanId": "wlan_001",
                "ssidName": "HomeWiFi",
                "ssidEnable": False,  # Changed to False
            }
        ],
        "site_id": "site_001",
        "site_name": "Test Site",
    }

    await switch.async_update()

    # State should reflect coordinator data
    assert switch.is_on is False


async def test_ssid_switch_available(hass: HomeAssistant) -> None:
    """Test SSID switch availability based on coordinator."""
    ssid_data = {
        "ssidId": "ssid_001",
        "wlanId": "wlan_001",
        "ssidName": "HomeWiFi",
        "ssidEnable": True,
    }
    switch = _create_ssid_switch(hass, ssid_data)

    switch.coordinator.last_update_success = True
    assert switch.available is True

    switch.coordinator.last_update_success = False
    assert switch.available is False


async def test_ssid_switch_turn_on_permission_error_1005(
    hass: HomeAssistant,
) -> None:
    """Test turning on SSID with error_code=-1005 raises HomeAssistantError."""
    ssid_data = {
        "ssidId": "ssid_001",
        "wlanId": "wlan_001",
        "ssidName": "HomeWiFi",
        "ssidEnable": False,
    }
    switch = _create_ssid_switch(hass, ssid_data)
    switch.coordinator.api_client.update_ssid_enable_status = AsyncMock(
        side_effect=OmadaApiError("Access denied", error_code=-1005)
    )

    with pytest.raises(HomeAssistantError, match="Permission denied"):
        await switch.async_turn_on()


async def test_ssid_switch_turn_off_permission_error_1005(
    hass: HomeAssistant,
) -> None:
    """Test turning off SSID with error_code=-1005 raises HomeAssistantError."""
    ssid_data = {
        "ssidId": "ssid_001",
        "wlanId": "wlan_001",
        "ssidName": "HomeWiFi",
        "ssidEnable": True,
    }
    switch = _create_ssid_switch(hass, ssid_data)
    switch.coordinator.api_client.update_ssid_enable_status = AsyncMock(
        side_effect=OmadaApiError("Access denied", error_code=-1005)
    )

    with pytest.raises(HomeAssistantError, match="Permission denied"):
        await switch.async_turn_off()


async def test_ssid_switch_follows_coordinator_update(hass: HomeAssistant) -> None:
    """A coordinator refresh updates the state without an explicit async_update."""
    ssid_data = {
        "ssidId": "ssid_001",
        "wlanId": "wlan_001",
        "ssidName": "HomeWiFi",
        "ssidEnable": True,
    }
    switch = _create_ssid_switch(hass, ssid_data)
    switch.async_write_ha_state = MagicMock()
    assert switch.is_on is True

    switch.coordinator.data = {
        "ssids": [{**ssid_data, "ssidEnable": False}],
        "site_id": "site_001",
        "site_name": "Test Site",
    }
    switch._handle_coordinator_update()

    assert switch.is_on is False
    switch.async_write_ha_state.assert_called_once()


async def test_ssid_switch_ignores_broadcast_flag(hass: HomeAssistant) -> None:
    """A disabled SSID reads off even though its broadcast flag is on."""
    ssid_data = {
        "ssidId": "ssid_001",
        "wlanId": "wlan_001",
        "ssidName": "vendeg",
        "ssidEnable": False,
        "broadcast": True,
    }
    switch = _create_ssid_switch(hass, ssid_data)

    assert switch.is_on is False


async def test_ssid_switch_translation_key(hass: HomeAssistant) -> None:
    """The switch is named after the enabled state, not the broadcast flag."""
    ssid_data = {
        "ssidId": "ssid_001",
        "wlanId": "wlan_001",
        "ssidName": "HomeWiFi",
        "ssidEnable": True,
    }
    switch = _create_ssid_switch(hass, ssid_data)

    assert switch.translation_key == "ssid_enabled"
