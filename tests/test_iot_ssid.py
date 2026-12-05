"""Tests for the IoT SSID option: entity creation and the options step."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock, patch

from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.omada_open_api.const import (
    CONF_ACCESS_TOKEN,
    CONF_API_URL,
    CONF_CLIENT_ID,
    CONF_CLIENT_SECRET,
    CONF_IOT_SSID,
    CONF_OMADA_ID,
    CONF_REFRESH_TOKEN,
    CONF_SELECTED_APPLICATIONS,
    CONF_SELECTED_CLIENTS,
    CONF_SELECTED_SITES,
    CONF_TOKEN_EXPIRES_AT,
    DOMAIN,
)

from .conftest import (
    TEST_API_URL,
    TEST_CLIENT_ID,
    TEST_CLIENT_SECRET,
    TEST_OMADA_ID,
    TEST_SITE_ID,
    _future_token_expiry,
)
from .test_sensor_band_dynamic import AP_MAC, _patch_api_client

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant


def _entry(hass: HomeAssistant, options: dict | None = None) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        entry_id="test_iot_ssid",
        data={
            CONF_API_URL: TEST_API_URL,
            CONF_OMADA_ID: TEST_OMADA_ID,
            CONF_CLIENT_ID: TEST_CLIENT_ID,
            CONF_CLIENT_SECRET: TEST_CLIENT_SECRET,
            CONF_ACCESS_TOKEN: "valid_token",
            CONF_REFRESH_TOKEN: "valid_refresh",
            CONF_TOKEN_EXPIRES_AT: _future_token_expiry(),
            CONF_SELECTED_SITES: [TEST_SITE_ID],
            CONF_SELECTED_CLIENTS: [],
            CONF_SELECTED_APPLICATIONS: [],
        },
        options=options or {},
    )
    entry.add_to_hass(hass)
    return entry


def _registered(hass: HomeAssistant, platform: str, key: str) -> bool:
    reg = er.async_get(hass)
    return reg.async_get_entity_id(platform, DOMAIN, f"{AP_MAC}_{key}") is not None


async def test_iot_ssid_entities_created_when_configured(hass: HomeAssistant) -> None:
    """Test that a configured IoT SSID gives each AP its two entities."""
    patcher, _mock = _patch_api_client()
    entry = _entry(hass, {CONF_IOT_SSID: "IoT"})
    with patcher:
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.runtime_data.coordinators[TEST_SITE_ID].iot_ssid == "IoT"
    assert _registered(hass, "sensor", "iot_ssid_clients")
    assert _registered(hass, "binary_sensor", "iot_ssid_no_clients")


async def test_iot_ssid_entities_absent_without_option(hass: HomeAssistant) -> None:
    """Test that no IoT SSID entity exists while the option is empty."""
    patcher, _mock = _patch_api_client()
    entry = _entry(hass, {CONF_IOT_SSID: ""})
    with patcher:
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    assert entry.runtime_data.coordinators[TEST_SITE_ID].iot_ssid is None
    assert not _registered(hass, "sensor", "iot_ssid_clients")
    assert not _registered(hass, "binary_sensor", "iot_ssid_no_clients")


def _loaded_runtime(ssid_names: list[str]) -> MagicMock:
    """Return runtime data whose site coordinator knows these SSIDs."""
    coordinator = MagicMock()
    coordinator.data = {"ssids": [{"ssidId": n, "name": n} for n in ssid_names]}
    runtime = MagicMock()
    runtime.coordinators = {TEST_SITE_ID: coordinator}
    return runtime


async def test_iot_ssid_step_offers_site_ssids(hass: HomeAssistant) -> None:
    """Test the options step offers the site's SSIDs in a dropdown."""
    entry = _entry(hass, {CONF_IOT_SSID: "IoT"})
    entry.runtime_data = _loaded_runtime(["Home", "IoT"])

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert "iot_ssid" in result["menu_options"]
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "iot_ssid"}
    )

    assert result["type"] == FlowResultType.FORM
    key = next(k for k in result["data_schema"].schema if str(k) == CONF_IOT_SSID)
    assert key.default() == "IoT"
    selector = result["data_schema"].schema[key]
    values = [o["value"] for o in selector.config["options"]]
    assert values == ["", "Home", "IoT"]
    assert selector.config["mode"] == "dropdown"


async def test_iot_ssid_step_saves_choice(hass: HomeAssistant) -> None:
    """Test submitting the options step stores the chosen SSID."""
    entry = _entry(hass)
    entry.runtime_data = _loaded_runtime(["Home", "IoT"])

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "iot_ssid"}
    )
    with patch("custom_components.omada_open_api.async_setup_entry", return_value=True):
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {CONF_IOT_SSID: "IoT"}
        )

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_IOT_SSID] == "IoT"
