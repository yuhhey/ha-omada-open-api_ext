"""Tests for the site-wide SSID broadcast binary sensor.

The broadcast flag only says whether an SSID is advertised; whether the SSID is
served at all is the ``ssidEnable`` switch.
"""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

from homeassistant.const import EntityCategory

from custom_components.omada_open_api.binary_sensor import (
    OmadaSsidBroadcastBinarySensor,
    _build_ssid_broadcast_sensors,
)
from custom_components.omada_open_api.const import DOMAIN
from custom_components.omada_open_api.coordinator import OmadaSiteCoordinator

from .conftest import TEST_SITE_ID, TEST_SITE_NAME

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

HIDDEN_SSID = {
    "ssidId": "ssid_hidden",
    "wlanId": "wlan_001",
    "ssidName": "hidden",
    "ssidEnable": True,
    "broadcast": False,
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


async def test_ssid_broadcast_reflects_broadcast_flag(hass: HomeAssistant) -> None:
    """Hidden SSID → off, advertised SSID → on, and it follows refreshes."""
    coord = _make_coordinator(hass, [HIDDEN_SSID, HOME_SSID])
    hidden = OmadaSsidBroadcastBinarySensor(coord, HIDDEN_SSID)
    home = OmadaSsidBroadcastBinarySensor(coord, HOME_SSID)

    assert hidden.is_on is False
    assert home.is_on is True
    assert hidden.available is True

    coord.data = {"ssids": [{**HIDDEN_SSID, "broadcast": True}, HOME_SSID]}
    assert hidden.is_on is True


async def test_ssid_broadcast_identity_and_availability(hass: HomeAssistant) -> None:
    """Unique ID, site-device link, diagnostic category; unavailable when gone."""
    coord = _make_coordinator(hass, [HIDDEN_SSID])
    sensor = OmadaSsidBroadcastBinarySensor(coord, HIDDEN_SSID)

    assert sensor.unique_id == (
        f"omada_open_api_{TEST_SITE_ID}_ssid_ssid_hidden_broadcast"
    )
    assert sensor.translation_key == "ssid_broadcast"
    assert sensor.translation_placeholders == {"ssid_name": "hidden"}
    assert sensor.entity_category is EntityCategory.DIAGNOSTIC
    assert sensor.device_info["identifiers"] == {(DOMAIN, f"site_{TEST_SITE_ID}")}

    coord.data = {"ssids": []}
    assert sensor.available is False
    coord.data = {"ssids": [HIDDEN_SSID]}
    coord.last_update_success = False
    assert sensor.available is False


async def test_build_ssid_broadcast_sensors_adds_each_ssid_once(
    hass: HomeAssistant,
) -> None:
    """New SSIDs get one sensor; known ones and rows without IDs are skipped."""
    coord = _make_coordinator(hass, [HIDDEN_SSID, HOME_SSID, {"ssidName": "broken"}])
    known: set[str] = set()

    first = _build_ssid_broadcast_sensors(coord, known)
    second = _build_ssid_broadcast_sensors(coord, known)

    assert sorted(s.unique_id for s in first) == [
        f"omada_open_api_{TEST_SITE_ID}_ssid_ssid_hidden_broadcast",
        f"omada_open_api_{TEST_SITE_ID}_ssid_ssid_home_broadcast",
    ]
    assert second == []
