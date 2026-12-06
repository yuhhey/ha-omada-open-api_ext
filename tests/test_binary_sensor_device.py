"""Tests for OmadaDeviceBinarySensor - need_upgrade (Step 2)."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

from custom_components.omada_open_api.binary_sensor import (
    DEVICE_BINARY_SENSORS,
    OmadaDeviceBinarySensor,
    device_binary_sensor_applies,
)
from custom_components.omada_open_api.const import DOMAIN
from custom_components.omada_open_api.coordinator import OmadaSiteCoordinator
from custom_components.omada_open_api.devices import process_device

from .conftest import (
    SAMPLE_DEVICE_AP,
    SAMPLE_DEVICE_SWITCH,
    TEST_SITE_ID,
    TEST_SITE_NAME,
)

AP_MAC = "AA-BB-CC-DD-EE-01"
SWITCH_MAC = "AA-BB-CC-DD-EE-02"
GATEWAY_MAC = "AA-BB-CC-DD-EE-03"


def _build_coordinator_data(devices: dict[str, dict] | None = None) -> dict:
    """Build coordinator data dict."""
    return {
        "devices": devices or {},
        "poe_ports": {},
        "poe_budget": {},
        "site_id": TEST_SITE_ID,
        "site_name": TEST_SITE_NAME,
    }


def _create_device_binary_sensor(
    hass: HomeAssistant,
    device_mac: str,
    devices: dict[str, dict],
    description_key: str,
) -> OmadaDeviceBinarySensor:
    """Create an OmadaDeviceBinarySensor with mock coordinator."""
    coordinator = OmadaSiteCoordinator(
        hass=hass,
        api_client=MagicMock(),
        site_id=TEST_SITE_ID,
        site_name=TEST_SITE_NAME,
    )
    coordinator.data = _build_coordinator_data(devices)

    description = next(d for d in DEVICE_BINARY_SENSORS if d.key == description_key)

    return OmadaDeviceBinarySensor(
        coordinator=coordinator,
        description=description,
        device_mac=device_mac,
    )


# ---------------------------------------------------------------------------
# Existing device binary sensors
# ---------------------------------------------------------------------------


async def test_status_online(hass: HomeAssistant) -> None:
    """Test status binary sensor shows online."""
    ap = dict(SAMPLE_DEVICE_AP)
    ap["status"] = 1
    data = process_device(ap)
    sensor = _create_device_binary_sensor(hass, AP_MAC, {AP_MAC: data}, "status")
    assert sensor.is_on is True


async def test_status_offline(hass: HomeAssistant) -> None:
    """Test status binary sensor shows offline."""
    ap = dict(SAMPLE_DEVICE_AP)
    ap["status"] = 0
    data = process_device(ap)
    sensor = _create_device_binary_sensor(hass, AP_MAC, {AP_MAC: data}, "status")
    assert sensor.is_on is False


# ---------------------------------------------------------------------------
# Identity and device_info
# ---------------------------------------------------------------------------


async def test_unique_id(hass: HomeAssistant) -> None:
    """Test unique_id format."""
    data = process_device(SAMPLE_DEVICE_SWITCH)
    sensor = _create_device_binary_sensor(
        hass, SWITCH_MAC, {SWITCH_MAC: data}, "status"
    )
    assert sensor.unique_id == f"{SWITCH_MAC}_status"


async def test_device_info(hass: HomeAssistant) -> None:
    """Test device_info structure."""
    data = process_device(SAMPLE_DEVICE_SWITCH)
    sensor = _create_device_binary_sensor(
        hass, SWITCH_MAC, {SWITCH_MAC: data}, "status"
    )
    device_info = sensor._attr_device_info
    assert (DOMAIN, SWITCH_MAC) in device_info["identifiers"]
    assert device_info["name"] == "Core Switch"


async def test_device_info_excludes_ip_connection(hass: HomeAssistant) -> None:
    """Test that device_info never registers the device's IP as a connection.

    SAMPLE_DEVICE_AP has an "ip" field; it must never end up in connections
    since HA's device registry merges any two devices sharing a connection
    tuple, and DHCP-recycled IPs would otherwise cause unrelated devices to
    silently merge.
    """
    data = process_device(SAMPLE_DEVICE_AP)
    sensor = _create_device_binary_sensor(hass, AP_MAC, {AP_MAC: data}, "status")
    device_info = sensor._attr_device_info
    assert ("mac", AP_MAC) in device_info["connections"]
    assert not any(conn[0] == "ip" for conn in device_info["connections"])


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------


async def test_binary_sensor_missing_device(hass: HomeAssistant) -> None:
    """Test binary sensor when device removed from coordinator."""
    data = process_device(SAMPLE_DEVICE_AP)
    sensor = _create_device_binary_sensor(hass, AP_MAC, {AP_MAC: data}, "status")
    sensor.coordinator.data = _build_coordinator_data({})
    assert sensor.is_on is False
    assert sensor.available is False


async def test_binary_sensor_coordinator_failure(hass: HomeAssistant) -> None:
    """Test unavailable when coordinator update fails."""
    data = process_device(SAMPLE_DEVICE_AP)
    sensor = _create_device_binary_sensor(hass, AP_MAC, {AP_MAC: data}, "status")
    sensor.coordinator.last_update_success = False
    assert sensor.available is False


# ---------------------------------------------------------------------------
# IoT SSID without clients
# ---------------------------------------------------------------------------


def _iot_ap(status: int, clients: list[dict]) -> dict:
    """Return processed AP data with an IoT SSID and its clients."""
    ap = dict(SAMPLE_DEVICE_AP)
    ap["status"] = status
    data = process_device(ap)
    data["iot_ssid"] = "IoT"
    data["iot_ssid_clients"] = clients
    return data


async def test_iot_ssid_no_clients_on_when_empty(hass: HomeAssistant) -> None:
    """Test the problem sensor is on while the AP has no IoT SSID client."""
    data = _iot_ap(1, [])
    sensor = _create_device_binary_sensor(
        hass, AP_MAC, {AP_MAC: data}, "iot_ssid_no_clients"
    )
    assert sensor.is_on is True
    assert sensor.device_class == "problem"
    sensor.coordinator.data = _build_coordinator_data(
        {AP_MAC: _iot_ap(1, [{"name": "Plug"}])}
    )
    assert sensor.is_on is False


async def test_iot_ssid_no_clients_unavailable_when_ap_offline(
    hass: HomeAssistant,
) -> None:
    """Test an offline AP does not raise a second, IoT-specific problem."""
    data = _iot_ap(0, [])
    sensor = _create_device_binary_sensor(
        hass, AP_MAC, {AP_MAC: data}, "iot_ssid_no_clients"
    )
    sensor.coordinator.last_update_success = True
    assert sensor.available is False


def test_device_binary_sensor_applicability() -> None:
    """Test the IoT SSID sensor applies only to APs with an IoT SSID."""
    iot = next(d for d in DEVICE_BINARY_SENSORS if d.key == "iot_ssid_no_clients")
    status = next(d for d in DEVICE_BINARY_SENSORS if d.key == "status")
    assert device_binary_sensor_applies(iot, {"type": "ap", "iot_ssid": "IoT"})
    assert not device_binary_sensor_applies(iot, {"type": "ap"})
    assert not device_binary_sensor_applies(iot, {"type": "switch", "iot_ssid": "x"})
    assert device_binary_sensor_applies(status, {"type": "switch"})
