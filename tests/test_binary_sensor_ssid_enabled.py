"""Tests for the site-wide SSID enabled binary sensor.

An SSID can be switched off in the WLAN configuration (``ssidEnable``) while
its broadcast flag stays on; the broadcast switch does not show that state.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

from custom_components.omada_open_api.binary_sensor import (
    OmadaSsidEnabledBinarySensor,
    _build_ssid_enabled_sensors,
)
from custom_components.omada_open_api.const import DOMAIN
from custom_components.omada_open_api.coordinator import OmadaSiteCoordinator

from .conftest import TEST_SITE_ID, TEST_SITE_NAME

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

GUEST_SSID = {
    "ssidId": "ssid_guest",
    "wlanId": "wlan_001",
    "ssidName": "vendeg",
    "ssidEnable": False,
    "broadcast": True,
}
HOME_SSID = {
    "ssidId": "ssid_home",
    "wlanId": "wlan_001",
    "ssidName": "HomeWiFi",
    "ssidEnable": True,
    "broadcast": True,
}


def _make_coordinator(hass: HomeAssistant, ssids: list[dict]) -> OmadaSiteCoordinator:
    """Build a site coordinator holding the given SSID rows."""
    coord = OmadaSiteCoordinator(
        hass=hass,
        api_client=MagicMock(),
        site_id=TEST_SITE_ID,
        site_name=TEST_SITE_NAME,
    )
    coord.data = {"ssids": ssids, "site_id": TEST_SITE_ID}
    return coord


async def test_ssid_enabled_reflects_ssid_enable_flag(hass: HomeAssistant) -> None:
    """Disabled in WLAN config → off, even though broadcast is on."""
    coord = _make_coordinator(hass, [GUEST_SSID, HOME_SSID])
    guest = OmadaSsidEnabledBinarySensor(coord, GUEST_SSID)
    home = OmadaSsidEnabledBinarySensor(coord, HOME_SSID)

    assert guest.is_on is False
    assert home.is_on is True
    assert guest.available is True

    coord.data = {"ssids": [{**GUEST_SSID, "ssidEnable": True}, HOME_SSID]}
    assert guest.is_on is True


async def test_ssid_enabled_identity_and_availability(hass: HomeAssistant) -> None:
    """Unique ID, site-device link, name placeholder; unavailable when gone."""
    coord = _make_coordinator(hass, [GUEST_SSID])
    sensor = OmadaSsidEnabledBinarySensor(coord, GUEST_SSID)

    assert sensor.unique_id == f"omada_open_api_{TEST_SITE_ID}_ssid_ssid_guest_enabled"
    assert sensor.translation_key == "ssid_enabled"
    assert sensor.translation_placeholders == {"ssid_name": "vendeg"}
    assert sensor.device_info["identifiers"] == {(DOMAIN, f"site_{TEST_SITE_ID}")}

    coord.data = {"ssids": []}
    assert sensor.available is False
    coord.data = {"ssids": [GUEST_SSID]}
    coord.last_update_success = False
    assert sensor.available is False


async def test_build_ssid_enabled_sensors_adds_each_ssid_once(
    hass: HomeAssistant,
) -> None:
    """New SSIDs get one sensor; known ones and rows without IDs are skipped."""
    coord = _make_coordinator(hass, [GUEST_SSID, HOME_SSID, {"ssidName": "broken"}])
    known: set[str] = set()

    first = _build_ssid_enabled_sensors(coord, known)
    second = _build_ssid_enabled_sensors(coord, known)

    assert sorted(s.unique_id for s in first) == [
        f"omada_open_api_{TEST_SITE_ID}_ssid_ssid_guest_enabled",
        f"omada_open_api_{TEST_SITE_ID}_ssid_ssid_home_enabled",
    ]
    assert second == []
