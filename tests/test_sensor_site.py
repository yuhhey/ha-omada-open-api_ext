"""Tests for OmadaSiteSensor entity - site-level aggregation sensors."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import MagicMock

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.const import UnitOfDataRate

from custom_components.omada_open_api.const import DOMAIN
from custom_components.omada_open_api.coordinator import OmadaSiteCoordinator
from custom_components.omada_open_api.sensor import (
    SITE_SENSORS,
    OmadaSiteSensor,
    OmadaSiteSsidSensor,
    _build_ssid_sensors,
)

from .conftest import TEST_SITE_ID, TEST_SITE_NAME

# Sample client data for testing
SAMPLE_CLIENTS: list[dict[str, Any]] = [
    {
        "name": "Laptop",
        "mac": "CC:00:00:00:00:01",
        "ip": "10.0.0.1",
        "wireless": True,
        "guest": False,
    },
    {
        "name": "Phone",
        "mac": "CC:00:00:00:00:02",
        "ip": "10.0.0.2",
        "wireless": True,
        "guest": True,
    },
    {
        "name": "Printer",
        "mac": "CC:00:00:00:00:03",
        "ip": "10.0.0.3",
        "wireless": False,
        "guest": False,
    },
    {
        "name": "Desktop",
        "mac": "CC:00:00:00:00:04",
        "ip": "10.0.0.4",
        "wireless": False,
        "guest": False,
    },
    {
        "name": "Tablet",
        "mac": "CC:00:00:00:00:05",
        "ip": "10.0.0.5",
        "wireless": True,
        "guest": True,
    },
]

SAMPLE_POE_BUDGET: dict[str, dict[str, Any]] = {
    "AA-BB-CC-DD-EE-02": {
        "total_power": 250.0,
        "total_power_used": 45.3,
        "total_percent_used": 18.1,
    },
    "AA-BB-CC-DD-EE-04": {
        "total_power": 370.0,
        "total_power_used": 112.7,
        "total_percent_used": 30.5,
    },
}


def _build_site_data(
    all_clients: list[dict[str, Any]] | None = None,
    poe_budget: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build coordinator data dict with site-level data."""
    return {
        "devices": {},
        "poe_ports": {},
        "poe_budget": poe_budget or {},
        "ssids": [],
        "ap_ssid_overrides": {},
        "wan_status": {},
        "all_clients": all_clients or [],
        "site_id": TEST_SITE_ID,
        "site_name": TEST_SITE_NAME,
    }


def _create_site_sensor(
    hass: HomeAssistant,
    data: dict[str, Any],
    description_key: str,
) -> OmadaSiteSensor:
    """Create an OmadaSiteSensor with a mock coordinator."""
    coordinator = OmadaSiteCoordinator(
        hass=hass,
        api_client=MagicMock(),
        site_id=TEST_SITE_ID,
        site_name=TEST_SITE_NAME,
    )
    coordinator.data = data

    description = next(d for d in SITE_SENSORS if d.key == description_key)

    return OmadaSiteSensor(
        coordinator=coordinator,
        description=description,
    )


# ---------------------------------------------------------------------------
# Total clients
# ---------------------------------------------------------------------------


async def test_site_total_clients(hass: HomeAssistant) -> None:
    """Test site total clients returns count of all clients."""
    data = _build_site_data(all_clients=SAMPLE_CLIENTS)
    sensor = _create_site_sensor(hass, data, "site_total_clients")
    assert sensor.native_value == 5


async def test_site_total_clients_attrs(hass: HomeAssistant) -> None:
    """Test site total clients has client list attribute."""
    data = _build_site_data(all_clients=SAMPLE_CLIENTS)
    sensor = _create_site_sensor(hass, data, "site_total_clients")
    attrs = sensor.extra_state_attributes
    assert attrs is not None
    assert len(attrs["clients"]) == 5
    names = {c["name"] for c in attrs["clients"]}
    assert "Laptop" in names
    assert "Desktop" in names


async def test_site_total_clients_empty(hass: HomeAssistant) -> None:
    """Test site total clients returns 0 when no clients."""
    data = _build_site_data(all_clients=[])
    sensor = _create_site_sensor(hass, data, "site_total_clients")
    assert sensor.native_value == 0


# ---------------------------------------------------------------------------
# Wired clients
# ---------------------------------------------------------------------------


async def test_site_wired_clients(hass: HomeAssistant) -> None:
    """Test site wired clients returns only wired count."""
    data = _build_site_data(all_clients=SAMPLE_CLIENTS)
    sensor = _create_site_sensor(hass, data, "site_wired_clients")
    assert sensor.native_value == 2


async def test_site_wired_clients_attrs(hass: HomeAssistant) -> None:
    """Test site wired clients has only wired clients in attribute."""
    data = _build_site_data(all_clients=SAMPLE_CLIENTS)
    sensor = _create_site_sensor(hass, data, "site_wired_clients")
    attrs = sensor.extra_state_attributes
    assert attrs is not None
    assert len(attrs["clients"]) == 2
    names = {c["name"] for c in attrs["clients"]}
    assert names == {"Printer", "Desktop"}


# ---------------------------------------------------------------------------
# Wireless clients
# ---------------------------------------------------------------------------


async def test_site_wireless_clients(hass: HomeAssistant) -> None:
    """Test site wireless clients returns only wireless count."""
    data = _build_site_data(all_clients=SAMPLE_CLIENTS)
    sensor = _create_site_sensor(hass, data, "site_wireless_clients")
    assert sensor.native_value == 3


async def test_site_wireless_clients_attrs(hass: HomeAssistant) -> None:
    """Test site wireless clients has only wireless clients in attribute."""
    data = _build_site_data(all_clients=SAMPLE_CLIENTS)
    sensor = _create_site_sensor(hass, data, "site_wireless_clients")
    attrs = sensor.extra_state_attributes
    assert attrs is not None
    assert len(attrs["clients"]) == 3
    names = {c["name"] for c in attrs["clients"]}
    assert names == {"Laptop", "Phone", "Tablet"}


# ---------------------------------------------------------------------------
# PoE consumption
# ---------------------------------------------------------------------------


async def test_site_poe_consumption(hass: HomeAssistant) -> None:
    """Test site PoE consumption sums across all switches."""
    data = _build_site_data(poe_budget=SAMPLE_POE_BUDGET)
    sensor = _create_site_sensor(hass, data, "site_poe_consumption")
    # 45.3 + 112.7 = 158.0
    assert sensor.native_value == 158.0


async def test_site_poe_consumption_no_switches(hass: HomeAssistant) -> None:
    """Test site PoE consumption is 0 when no switches."""
    data = _build_site_data(poe_budget={})
    sensor = _create_site_sensor(hass, data, "site_poe_consumption")
    assert sensor.native_value == 0.0


async def test_site_poe_consumption_no_attrs(hass: HomeAssistant) -> None:
    """Test PoE consumption sensor has no client list attribute."""
    data = _build_site_data(poe_budget=SAMPLE_POE_BUDGET)
    sensor = _create_site_sensor(hass, data, "site_poe_consumption")
    assert sensor.extra_state_attributes is None


# ---------------------------------------------------------------------------
# Identity and device_info
# ---------------------------------------------------------------------------


async def test_site_sensor_unique_id(hass: HomeAssistant) -> None:
    """Test unique_id format for site sensor."""
    data = _build_site_data()
    sensor = _create_site_sensor(hass, data, "site_total_clients")
    assert sensor.unique_id == f"site_{TEST_SITE_ID}_site_total_clients"


async def test_site_sensor_device_info(hass: HomeAssistant) -> None:
    """Test device_info uses site device identifier."""
    data = _build_site_data()
    sensor = _create_site_sensor(hass, data, "site_total_clients")
    device_info = sensor._attr_device_info
    assert (DOMAIN, f"site_{TEST_SITE_ID}") in device_info["identifiers"]


# ---------------------------------------------------------------------------
# Availability
# ---------------------------------------------------------------------------


async def test_site_sensor_available(hass: HomeAssistant) -> None:
    """Test site sensor available when coordinator succeeds."""
    data = _build_site_data(all_clients=SAMPLE_CLIENTS)
    sensor = _create_site_sensor(hass, data, "site_total_clients")
    assert sensor.available is True


async def test_site_sensor_unavailable_coordinator_failure(
    hass: HomeAssistant,
) -> None:
    """Test site sensor unavailable when coordinator fails."""
    data = _build_site_data(all_clients=SAMPLE_CLIENTS)
    sensor = _create_site_sensor(hass, data, "site_total_clients")
    sensor.coordinator.last_update_success = False
    assert sensor.available is False


# ---------------------------------------------------------------------------
# Guest clients
# ---------------------------------------------------------------------------


async def test_site_guest_clients(hass: HomeAssistant) -> None:
    """Test site guest clients returns only guest count."""
    data = _build_site_data(all_clients=SAMPLE_CLIENTS)
    sensor = _create_site_sensor(hass, data, "site_guest_clients")
    assert sensor.native_value == 2


async def test_site_guest_clients_attrs(hass: HomeAssistant) -> None:
    """Test site guest clients has only guest clients in attribute."""
    data = _build_site_data(all_clients=SAMPLE_CLIENTS)
    sensor = _create_site_sensor(hass, data, "site_guest_clients")
    attrs = sensor.extra_state_attributes
    assert attrs is not None
    assert len(attrs["clients"]) == 2
    names = {c["name"] for c in attrs["clients"]}
    assert names == {"Phone", "Tablet"}


async def test_site_guest_clients_empty(hass: HomeAssistant) -> None:
    """Test site guest clients returns 0 when no guest clients."""
    clients = [
        {
            "name": "Laptop",
            "mac": "CC:00:00:00:00:01",
            "ip": "10.0.0.1",
            "wireless": True,
            "guest": False,
        }
    ]
    data = _build_site_data(all_clients=clients)
    sensor = _create_site_sensor(hass, data, "site_guest_clients")
    assert sensor.native_value == 0


# ---------------------------------------------------------------------------
# Per-SSID and wired traffic sensors
# ---------------------------------------------------------------------------

SAMPLE_SSIDS: list[dict[str, Any]] = [
    {"ssidId": "ssid-home", "wlanId": "wlan-1", "name": "Home"},
    {"ssidId": "ssid-iot", "wlanId": "wlan-1", "name": "IoT"},
]

TRAFFIC_CLIENTS: list[dict[str, Any]] = [
    {"wireless": True, "ssid": "Home", "activity": 1000, "upload_activity": 200},
    {"wireless": True, "ssid": "Home", "activity": None, "upload_activity": 50},
    {"wireless": True, "ssid": "IoT", "activity": 30, "upload_activity": None},
    {"wireless": True, "ssid": "Unknown", "activity": 9999, "upload_activity": 9},
    {"wireless": False, "ssid": None, "activity": 4000, "upload_activity": 500},
    {"wireless": False, "ssid": None, "activity": None, "upload_activity": None},
]


def _ssid_data(
    ssids: list[dict[str, Any]] | None = None,
    all_clients: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build site data with SSIDs and traffic-carrying clients."""
    data = _build_site_data(
        all_clients=TRAFFIC_CLIENTS if all_clients is None else all_clients
    )
    data["ssids"] = SAMPLE_SSIDS if ssids is None else ssids
    return data


def _ssid_sensors(
    hass: HomeAssistant, data: dict[str, Any], known: set[str] | None = None
) -> dict[str, OmadaSiteSsidSensor]:
    """Build per-SSID sensors keyed by unique ID."""
    coordinator = OmadaSiteCoordinator(
        hass=hass,
        api_client=MagicMock(),
        site_id=TEST_SITE_ID,
        site_name=TEST_SITE_NAME,
    )
    coordinator.data = data
    entities = _build_ssid_sensors(coordinator, set() if known is None else known)
    return {e.unique_id: e for e in entities if isinstance(e, OmadaSiteSsidSensor)}


def _uid(ssid_id: str, key: str) -> str:
    return f"site_{TEST_SITE_ID}_ssid_{ssid_id}_{key}"


async def test_ssid_sensors_created_per_ssid(hass: HomeAssistant) -> None:
    """Test that every SSID gets clients, download, and upload sensors."""
    sensors = _ssid_sensors(hass, _ssid_data())
    assert set(sensors) == {
        _uid(ssid_id, key)
        for ssid_id in ("ssid-home", "ssid-iot")
        for key in ("clients", "download", "upload")
    }
    home = sensors[_uid("ssid-home", "download")]
    assert home.translation_key == "site_ssid_download"
    assert home.translation_placeholders == {"ssid": "Home"}
    assert home.native_unit_of_measurement == UnitOfDataRate.BYTES_PER_SECOND
    assert home.device_class == SensorDeviceClass.DATA_RATE


async def test_ssid_sensor_values_aggregate_clients(hass: HomeAssistant) -> None:
    """Test sums treat missing activity as 0 and ignore unknown SSIDs."""
    sensors = _ssid_sensors(hass, _ssid_data())
    assert sensors[_uid("ssid-home", "clients")].native_value == 2
    assert sensors[_uid("ssid-home", "download")].native_value == 1000
    assert sensors[_uid("ssid-home", "upload")].native_value == 250
    assert sensors[_uid("ssid-iot", "clients")].native_value == 1
    assert sensors[_uid("ssid-iot", "download")].native_value == 30
    assert sensors[_uid("ssid-iot", "upload")].native_value == 0


async def test_ssid_sensor_values_empty_client_list(hass: HomeAssistant) -> None:
    """Test that an SSID without clients reports zero."""
    sensors = _ssid_sensors(hass, _ssid_data(all_clients=[]))
    assert sensors[_uid("ssid-home", "clients")].native_value == 0
    assert sensors[_uid("ssid-home", "download")].native_value == 0


async def test_ssid_rename_keeps_entity_and_follows_new_name(
    hass: HomeAssistant,
) -> None:
    """Test a renamed SSID creates no new entity and keeps reporting."""
    known: set[str] = set()
    sensors = _ssid_sensors(hass, _ssid_data(), known)
    renamed = [{"ssidId": "ssid-home", "wlanId": "wlan-1", "name": "Home2"}]
    clients = [{"wireless": True, "ssid": "Home2", "activity": 70}]
    data = _ssid_data(ssids=renamed, all_clients=clients)
    assert _ssid_sensors(hass, data, known) == {}

    sensor = sensors[_uid("ssid-home", "download")]
    sensor.coordinator.data = data
    assert sensor.native_value == 70


async def test_ssid_sensor_unavailable_when_ssid_removed(
    hass: HomeAssistant,
) -> None:
    """Test that a removed SSID makes its sensors unavailable."""
    sensors = _ssid_sensors(hass, _ssid_data())
    sensor = sensors[_uid("ssid-iot", "clients")]
    sensor.coordinator.last_update_success = True
    assert sensor.available is True
    sensor.coordinator.data = _ssid_data(ssids=SAMPLE_SSIDS[:1])
    assert sensor.available is False
    assert sensor.native_value is None


async def test_site_wired_download_and_upload(hass: HomeAssistant) -> None:
    """Test wired totals sum only wired clients' activity."""
    data = _ssid_data()
    download = _create_site_sensor(hass, data, "site_wired_download")
    upload = _create_site_sensor(hass, data, "site_wired_upload")
    assert download.native_value == 4000
    assert upload.native_value == 500
    assert download.native_unit_of_measurement == UnitOfDataRate.BYTES_PER_SECOND
    empty = _create_site_sensor(hass, _ssid_data(all_clients=[]), "site_wired_upload")
    assert empty.native_value == 0


async def test_ssid_without_id_is_skipped(hass: HomeAssistant) -> None:
    """Test that an SSID record without an ID creates no sensors."""
    sensors = _ssid_sensors(hass, _ssid_data(ssids=[{"name": "NoId"}]))
    assert sensors == {}


async def test_ssid_clients_sensor_lists_clients(hass: HomeAssistant) -> None:
    """Test the SSID clients sensor lists its clients with AP and band."""
    clients = [
        {
            "name": "Sensor",
            "mac": "CC:00:00:00:00:21",
            "ip": "10.0.0.21",
            "wireless": True,
            "ssid": "IoT",
            "radio_id": 0,
            "device_name": "Hall AP",
        },
        {
            "name": "Phone",
            "mac": "CC:00:00:00:00:22",
            "ip": "10.0.0.22",
            "wireless": True,
            "ssid": "Home",
            "radio_id": 1,
            "device_name": "Hall AP",
        },
    ]
    sensors = _ssid_sensors(hass, _ssid_data(all_clients=clients))
    attrs = sensors[_uid("ssid-iot", "clients")].extra_state_attributes
    assert attrs == {
        "clients": [
            {
                "name": "Sensor",
                "mac": "CC:00:00:00:00:21",
                "ip": "10.0.0.21",
                "ap": "Hall AP",
                "band": "2.4 GHz",
            }
        ]
    }
    assert sensors[_uid("ssid-iot", "download")].extra_state_attributes is None
