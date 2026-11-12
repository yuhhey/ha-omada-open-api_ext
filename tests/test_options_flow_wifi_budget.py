"""Tests for the Wi-Fi budget options-flow step."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import patch

from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er

from custom_components.omada_open_api.const import (
    CONF_BUDGET_ACTIVE_KB_PER_MINUTE,
    CONF_BUDGET_BLOCK_UNKNOWN_MACS,
    CONF_BUDGET_EXEMPT_MACS,
    CONF_BUDGET_EXEMPT_SSIDS,
    CONF_BUDGET_PERSONS,
    CONF_BUDGET_RESET_TIME,
    CONF_BUDGET_THROTTLE_DOWN_KBPS,
    CONF_BUDGET_THROTTLE_UP_KBPS,
    CONF_ENABLE_WIFI_BUDGET,
    DEFAULT_BUDGET_THROTTLE_DOWN_KBPS,
    DEFAULT_BUDGET_THROTTLE_UP_KBPS,
    DOMAIN,
)

from .test_options_flow import _create_config_entry

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

CLIENT_MAC = "AA:BB:CC:DD:EE:01"


def _register_eligible_person(hass: HomeAssistant) -> None:
    """Link `person.kid` to one of this integration's client trackers."""
    registry = er.async_get(hass)
    tracker_entry = registry.async_get_or_create(
        "device_tracker",
        DOMAIN,
        f"{DOMAIN}_{CLIENT_MAC}",
        suggested_object_id="kid_phone",
    )
    hass.states.async_set(
        "person.kid",
        "home",
        {"friendly_name": "Kid", "device_trackers": [tracker_entry.entity_id]},
    )


async def test_wifi_budget_aborts_without_eligible_persons(
    hass: HomeAssistant,
) -> None:
    """With no person linked to a tracked client, the step aborts."""
    entry = _create_config_entry(hass)

    with patch("custom_components.omada_open_api.async_setup_entry", return_value=True):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "wifi_budget"}
    )

    assert result["type"] == FlowResultType.ABORT
    assert result["reason"] == "no_budget_persons"


async def test_wifi_budget_saves_selected_person_with_default_minutes(
    hass: HomeAssistant,
) -> None:
    """Selecting an eligible person saves it with the 60-minute default."""
    _register_eligible_person(hass)
    entry = _create_config_entry(hass)

    with patch("custom_components.omada_open_api.async_setup_entry", return_value=True):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {"next_step_id": "wifi_budget"}
    )
    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "wifi_budget"

    with patch("custom_components.omada_open_api.async_setup_entry", return_value=True):
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                CONF_ENABLE_WIFI_BUDGET: True,
                CONF_BUDGET_PERSONS: ["person.kid"],
                CONF_BUDGET_RESET_TIME: "00:00",
            },
        )

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_ENABLE_WIFI_BUDGET] is True
    assert entry.options[CONF_BUDGET_PERSONS]["person.kid"] == {
        "name": "Kid",
        "daily_minutes": 60,
    }
    # Throttle/activity fields default when not explicitly submitted.
    assert entry.options[CONF_BUDGET_THROTTLE_DOWN_KBPS] == (
        DEFAULT_BUDGET_THROTTLE_DOWN_KBPS
    )
    assert (
        entry.options[CONF_BUDGET_THROTTLE_UP_KBPS] == DEFAULT_BUDGET_THROTTLE_UP_KBPS
    )


async def test_wifi_budget_saves_custom_throttle_values(hass: HomeAssistant) -> None:
    """Explicit throttle/active-threshold values are saved as submitted."""
    _register_eligible_person(hass)
    entry = _create_config_entry(hass)

    with patch("custom_components.omada_open_api.async_setup_entry", return_value=True):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"next_step_id": "wifi_budget"}
        )
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                CONF_ENABLE_WIFI_BUDGET: True,
                CONF_BUDGET_PERSONS: ["person.kid"],
                CONF_BUDGET_RESET_TIME: "04:00",
                CONF_BUDGET_THROTTLE_DOWN_KBPS: 128,
                CONF_BUDGET_THROTTLE_UP_KBPS: 64,
                CONF_BUDGET_ACTIVE_KB_PER_MINUTE: 300,
            },
        )

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_BUDGET_THROTTLE_DOWN_KBPS] == 128
    assert entry.options[CONF_BUDGET_THROTTLE_UP_KBPS] == 64
    assert entry.options[CONF_BUDGET_ACTIVE_KB_PER_MINUTE] == 300


async def test_wifi_budget_rejects_invalid_reset_time(hass: HomeAssistant) -> None:
    """A malformed reset time re-shows the form with an error, unsaved."""
    _register_eligible_person(hass)
    entry = _create_config_entry(hass)

    with patch("custom_components.omada_open_api.async_setup_entry", return_value=True):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

        result = await hass.config_entries.options.async_init(entry.entry_id)
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"next_step_id": "wifi_budget"}
        )
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                CONF_ENABLE_WIFI_BUDGET: True,
                CONF_BUDGET_PERSONS: ["person.kid"],
                CONF_BUDGET_RESET_TIME: "25:99",
            },
        )

    assert result["type"] == FlowResultType.FORM
    assert result["errors"]["base"] == "invalid_reset_time"
    assert CONF_BUDGET_PERSONS not in entry.options


async def test_wifi_budget_unknown_macs_shows_live_ssids(hass: HomeAssistant) -> None:
    """The unknown-devices step offers SSIDs extracted from the live client list."""
    entry = _create_config_entry(hass)

    with patch("custom_components.omada_open_api.async_setup_entry", return_value=True):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    with patch(
        "custom_components.omada_open_api.config_flow.OmadaOptionsFlowHandler"
        "._get_clients",
        return_value=[
            {"mac": "AA-BB-CC-DD-EE-01", "wireless": True, "ssid": "Guest"},
        ],
    ):
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"next_step_id": "wifi_budget_unknown_macs"}
        )

    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "wifi_budget_unknown_macs"
    schema_keys = [str(k) for k in result["data_schema"].schema]
    assert CONF_BUDGET_EXEMPT_SSIDS in schema_keys


async def test_wifi_budget_unknown_macs_saves_parsed_exempt_macs(
    hass: HomeAssistant,
) -> None:
    """Comma-separated exempt MACs are saved as a list; SSIDs as submitted."""
    entry = _create_config_entry(hass)

    with patch("custom_components.omada_open_api.async_setup_entry", return_value=True):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    with patch(
        "custom_components.omada_open_api.config_flow.OmadaOptionsFlowHandler"
        "._get_clients",
        return_value=[{"mac": "AA-BB-CC-DD-EE-01", "wireless": True, "ssid": "Guest"}],
    ):
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"next_step_id": "wifi_budget_unknown_macs"}
        )
        result = await hass.config_entries.options.async_configure(
            result["flow_id"],
            {
                CONF_BUDGET_BLOCK_UNKNOWN_MACS: True,
                CONF_BUDGET_EXEMPT_MACS: " AA-BB-CC-DD-EE-10 , AA-BB-CC-DD-EE-11 ",
                CONF_BUDGET_EXEMPT_SSIDS: ["Guest"],
            },
        )

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert entry.options[CONF_BUDGET_BLOCK_UNKNOWN_MACS] is True
    assert entry.options[CONF_BUDGET_EXEMPT_MACS] == [
        "AA-BB-CC-DD-EE-10",
        "AA-BB-CC-DD-EE-11",
    ]
    assert entry.options[CONF_BUDGET_EXEMPT_SSIDS] == ["Guest"]


async def test_wifi_budget_unknown_macs_tolerates_fetch_failure(
    hass: HomeAssistant,
) -> None:
    """A client-fetch failure still shows the form, with no SSID options."""
    entry = _create_config_entry(hass)

    with patch("custom_components.omada_open_api.async_setup_entry", return_value=True):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    result = await hass.config_entries.options.async_init(entry.entry_id)
    with patch(
        "custom_components.omada_open_api.config_flow.OmadaOptionsFlowHandler"
        "._get_clients",
        side_effect=TimeoutError,
    ):
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"next_step_id": "wifi_budget_unknown_macs"}
        )

    assert result["type"] == FlowResultType.FORM
    assert result["step_id"] == "wifi_budget_unknown_macs"
