"""Tests for OmadaSiteCoordinator client fetching and assignment."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from unittest.mock import AsyncMock, MagicMock

from custom_components.omada_open_api.coordinator import OmadaSiteCoordinator

from .conftest import TEST_SITE_ID, TEST_SITE_NAME

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


def _make_clients() -> list[dict[str, Any]]:
    """Return sample client list."""
    return [
        {
            "name": "WiFi Laptop",
            "mac": "CC:00:00:00:00:01",
            "ip": "10.0.0.1",
            "wireless": True,
            "ap_mac": "AP-MAC-01",
            "switch_mac": None,
            "gateway_mac": None,
        },
        {
            "name": "Wired Desktop",
            "mac": "CC:00:00:00:00:02",
            "ip": "10.0.0.2",
            "wireless": False,
            "ap_mac": None,
            "switch_mac": "SW-MAC-01",
            "gateway_mac": None,
        },
        {
            "name": "Gateway Client",
            "mac": "CC:00:00:00:00:03",
            "ip": "10.0.0.3",
            "wireless": False,
            "ap_mac": None,
            "switch_mac": None,
            "gateway_mac": "GW-MAC-01",
        },
        {
            "name": "Orphan Client",
            "mac": "CC:00:00:00:00:04",
            "ip": "10.0.0.4",
            "wireless": False,
            "ap_mac": None,
            "switch_mac": None,
            "gateway_mac": None,
        },
    ]


def _make_devices() -> dict[str, dict[str, Any]]:
    """Return sample device dict."""
    return {
        "AP-MAC-01": {"name": "Office AP", "type": "ap"},
        "SW-MAC-01": {"name": "Core Switch", "type": "switch"},
        "GW-MAC-01": {"name": "Main Gateway", "type": "gateway"},
    }


def test_assign_clients_basic() -> None:
    """Test basic client-to-device assignment."""
    devices = _make_devices()
    clients = _make_clients()

    OmadaSiteCoordinator._assign_clients_to_devices(devices, clients)

    assert len(devices["AP-MAC-01"]["connected_clients"]) == 1
    assert devices["AP-MAC-01"]["connected_clients"][0]["name"] == "WiFi Laptop"

    assert len(devices["SW-MAC-01"]["connected_clients"]) == 1
    assert devices["SW-MAC-01"]["connected_clients"][0]["name"] == "Wired Desktop"

    assert len(devices["GW-MAC-01"]["connected_clients"]) == 1
    assert devices["GW-MAC-01"]["connected_clients"][0]["name"] == "Gateway Client"


def test_assign_clients_orphan_not_added() -> None:
    """Test that a client with no device MAC is not assigned anywhere."""
    devices = _make_devices()
    clients = _make_clients()

    OmadaSiteCoordinator._assign_clients_to_devices(devices, clients)

    total = sum(len(d["connected_clients"]) for d in devices.values())
    assert total == 3  # Orphan excluded


def test_assign_clients_empty() -> None:
    """Test assignment with empty client list."""
    devices = _make_devices()

    OmadaSiteCoordinator._assign_clients_to_devices(devices, [])

    for dev in devices.values():
        assert dev["connected_clients"] == []


def test_assign_clients_unknown_device() -> None:
    """Test that clients with unknown parent MACs are skipped."""
    devices = _make_devices()
    clients = [
        {
            "name": "Unknown Parent",
            "mac": "CC:00:00:00:00:FF",
            "ip": "10.0.0.99",
            "wireless": True,
            "ap_mac": "UNKNOWN-AP",
            "switch_mac": None,
            "gateway_mac": None,
        },
    ]

    OmadaSiteCoordinator._assign_clients_to_devices(devices, clients)

    total = sum(len(d["connected_clients"]) for d in devices.values())
    assert total == 0


def test_gateway_wired_clients_counts_direct_lan_clients() -> None:
    """Test that a wired client plugged directly into a gateway LAN port is counted.

    When a client has gateway_mac set but no switch_mac, it is directly
    connected to the gateway (not through a downstream switch).  The
    gateway's wired_clients sensor should count these direct-LAN clients.

    Clients routed through a downstream switch have switch_mac set instead
    and are therefore assigned to the switch, NOT the gateway.  That is
    correct and intentional — the gateway wired_clients sensor reflects
    only direct-gateway connections.
    """
    devices = _make_devices()
    clients = [
        {
            "name": "Direct LAN Client",
            "mac": "CC:00:00:00:00:D1",
            "ip": "10.0.0.10",
            "wireless": False,
            "ap_mac": None,
            "switch_mac": None,
            "gateway_mac": "GW-MAC-01",
        },
    ]

    OmadaSiteCoordinator._assign_clients_to_devices(devices, clients)

    # Direct-gateway wired client must land in the gateway bucket.
    assert len(devices["GW-MAC-01"]["connected_clients"]) == 1
    assert devices["GW-MAC-01"]["connected_clients"][0]["name"] == "Direct LAN Client"

    # Switch and AP must be untouched.
    assert len(devices["SW-MAC-01"]["connected_clients"]) == 0
    assert len(devices["AP-MAC-01"]["connected_clients"]) == 0


def test_wired_client_via_switch_not_assigned_to_gateway() -> None:
    """Test that a wired client behind a switch is NOT counted on the gateway.

    This documents the semantics of the gateway wired_clients sensor: it
    shows 0 when all wired clients are connected via a downstream switch.
    That is correct behaviour — the clients belong to the switch, not the
    gateway.
    """
    devices = _make_devices()
    clients = [
        {
            "name": "Switch-Connected Client",
            "mac": "CC:00:00:00:00:D2",
            "ip": "10.0.0.11",
            "wireless": False,
            "ap_mac": None,
            "switch_mac": "SW-MAC-01",
            "gateway_mac": "GW-MAC-01",
        },
    ]

    OmadaSiteCoordinator._assign_clients_to_devices(devices, clients)

    # Client is behind a switch — must go to the switch, not the gateway.
    assert len(devices["SW-MAC-01"]["connected_clients"]) == 1
    assert len(devices["GW-MAC-01"]["connected_clients"]) == 0


def test_assign_clients_wireless_prefers_ap() -> None:
    """Test wireless client with ap_mac goes to AP, not switch."""
    devices = _make_devices()
    clients = [
        {
            "name": "Dual Client",
            "mac": "CC:00:00:00:00:DD",
            "ip": "10.0.0.55",
            "wireless": True,
            "ap_mac": "AP-MAC-01",
            "switch_mac": "SW-MAC-01",
            "gateway_mac": None,
        },
    ]

    OmadaSiteCoordinator._assign_clients_to_devices(devices, clients)

    assert len(devices["AP-MAC-01"]["connected_clients"]) == 1
    assert len(devices["SW-MAC-01"]["connected_clients"]) == 0


# ---------------------------------------------------------------------------
# SSID and activity fields in all_clients
# ---------------------------------------------------------------------------


async def _refresh_with_clients(
    hass: HomeAssistant,
    mock_api_client: MagicMock,
    clients: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Refresh a site coordinator with the given raw clients."""
    mock_api_client.get_clients = AsyncMock(
        return_value={"data": clients, "totalRows": len(clients), "currentPage": 1}
    )
    coordinator = OmadaSiteCoordinator(
        hass=hass,
        api_client=mock_api_client,
        site_id=TEST_SITE_ID,
        site_name=TEST_SITE_NAME,
    )
    await coordinator.async_refresh()
    assert coordinator.last_update_success is True
    result: list[dict[str, Any]] = coordinator.data["all_clients"]
    return result


async def test_all_clients_include_ssid_and_activity(
    hass: HomeAssistant, mock_api_client: MagicMock
) -> None:
    """Test that wireless clients carry their SSID and activity rates."""
    clients = await _refresh_with_clients(
        hass,
        mock_api_client,
        [
            {
                "mac": "CC-00-00-00-00-01",
                "active": True,
                "wireless": True,
                "ssid": "Home",
                "activity": 1500,
                "uploadActivity": 300,
            }
        ],
    )
    assert clients[0]["ssid"] == "Home"
    assert clients[0]["activity"] == 1500
    assert clients[0]["upload_activity"] == 300


async def test_all_clients_missing_ssid_and_activity_are_none(
    hass: HomeAssistant, mock_api_client: MagicMock
) -> None:
    """Test that absent or empty fields become None rather than 0."""
    clients = await _refresh_with_clients(
        hass,
        mock_api_client,
        [{"mac": "CC-00-00-00-00-02", "active": True, "wireless": False, "ssid": ""}],
    )
    assert clients[0]["ssid"] is None
    assert clients[0]["activity"] is None
    assert clients[0]["upload_activity"] is None


def test_assign_clients_stamps_device_name() -> None:
    """Test that each assigned client records its parent device's name."""
    devices = _make_devices()
    clients = _make_clients()

    OmadaSiteCoordinator._assign_clients_to_devices(devices, clients)

    by_name = {c["name"]: c for c in clients}
    assert by_name["WiFi Laptop"]["device_name"] == "Office AP"
    assert by_name["Wired Desktop"]["device_name"] == "Core Switch"
    assert by_name["Gateway Client"]["device_name"] == "Main Gateway"
    assert "device_name" not in by_name["Orphan Client"]


def _iot_devices() -> dict[str, Any]:
    """Return an AP and a switch with clients on two SSIDs and a wire."""
    devices: dict[str, Any] = {
        "AP-MAC-01": {
            "name": "Office AP",
            "type": "ap",
            "connected_clients": [
                {"name": "Plug", "wireless": True, "ssid": "IoT"},
                {"name": "Phone", "wireless": True, "ssid": "Home"},
            ],
        },
        "SW-MAC-01": {
            "name": "Core Switch",
            "type": "switch",
            "connected_clients": [{"name": "Desktop", "wireless": False}],
        },
    }
    return devices


def test_stamp_iot_ssid_clients_on_aps() -> None:
    """Test that APs get the IoT SSID and only its clients."""
    devices = _iot_devices()

    OmadaSiteCoordinator._stamp_iot_ssid_clients(devices, "IoT")

    ap = devices["AP-MAC-01"]
    assert ap["iot_ssid"] == "IoT"
    assert [c["name"] for c in ap["iot_ssid_clients"]] == ["Plug"]
    assert "iot_ssid" not in devices["SW-MAC-01"]


def test_stamp_iot_ssid_clients_without_ssid() -> None:
    """Test that nothing is stamped while no IoT SSID is configured."""
    devices = _iot_devices()

    OmadaSiteCoordinator._stamp_iot_ssid_clients(devices, None)

    assert "iot_ssid" not in devices["AP-MAC-01"]
    assert "iot_ssid_clients" not in devices["AP-MAC-01"]
