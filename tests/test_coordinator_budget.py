"""Tests for OmadaBudgetCoordinator enforcement and persistence."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock, patch

from homeassistant.util import dt as dt_util

from custom_components.omada_open_api.api import OmadaApiError
from custom_components.omada_open_api.budget import (
    PersonBudgetConfig,
    PersonBudgetState,
)
from custom_components.omada_open_api.const import DOMAIN
from custom_components.omada_open_api.coordinator import OmadaBudgetCoordinator

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

PERSON_ID = "person.kid"
CLIENT_MAC = "AA:BB:CC:DD:EE:01"


def _today_as_last_reset() -> str:
    """Return today's local date — a reset_time of midnight's current period.

    Keeps a pre-seeded PersonBudgetState from looking stale (and being
    reset back to 0) when a test hands the coordinator a tick at the real
    current wall-clock time.
    """
    return dt_util.now().date().isoformat()


def _make_client_coordinator(
    mac: str, *, blocked: bool = False, rate_limited: bool = False
) -> MagicMock:
    """Return a fake OmadaClientCoordinator holding one client.

    The client-list entry carries no rate-limit state, matching the real
    controller; `rate_limited` is reported only by the per-client detail.
    """
    coord = MagicMock()
    coord.site_id = "site-1"
    coord.data = {mac: {"blocked": blocked}}
    coord.api_client.block_client = AsyncMock()
    coord.api_client.unblock_client = AsyncMock()
    coord.api_client.set_client_rate_limit = AsyncMock()
    coord.api_client.clear_client_rate_limit = AsyncMock()
    coord.api_client.get_client_detail = AsyncMock(
        return_value={
            "mac": mac,
            "blocked": blocked,
            "rateLimit": {
                "enable": True,
                "downEnable": rate_limited,
                "upEnable": rate_limited,
            },
        }
    )
    coord.api_client.get_clients = AsyncMock(return_value={"data": [], "totalRows": 0})
    return coord


def _make_coordinator(
    hass: HomeAssistant,
    client_coordinator: MagicMock,
    *,
    enforce: bool,
    daily_minutes: int = 1,
) -> OmadaBudgetCoordinator:
    store = MagicMock()
    store.async_load = AsyncMock(return_value=None)
    store.async_save = AsyncMock()
    coordinator = OmadaBudgetCoordinator(
        hass=hass,
        client_coordinators=[client_coordinator],
        persons=[
            PersonBudgetConfig(
                person_entity_id=PERSON_ID,
                name="Kid",
                default_daily_minutes=daily_minutes,
            )
        ],
        reset_time=dt.time(0, 0),
        store=store,
    )
    coordinator.enforce = enforce
    coordinator._resolve_person_macs = lambda person_id: {CLIENT_MAC}
    hass.states.async_set(
        PERSON_ID, "home", {"device_trackers": ["device_tracker.kid_phone"]}
    )
    return coordinator


def _exceeded_state(**overrides: object) -> PersonBudgetState:
    """Return a state that is already over its 1-minute budget today."""
    defaults: dict[str, object] = {
        "daily_minutes": 1,
        "accumulated_seconds": 3600,
        "last_reset": _today_as_last_reset(),
    }
    defaults.update(overrides)
    return PersonBudgetState(**defaults)  # type: ignore[arg-type]


async def test_budget_coordinator_throttles_when_exceeded_and_enforced(
    hass: HomeAssistant,
) -> None:
    """An exceeded, enforced budget rate-limits (not blocks) every tracked MAC."""
    client_coordinator = _make_client_coordinator(CLIENT_MAC)
    coordinator = _make_coordinator(hass, client_coordinator, enforce=True)
    coordinator.states[PERSON_ID] = _exceeded_state()

    await coordinator._async_update_data()

    client_coordinator.api_client.set_client_rate_limit.assert_awaited_once_with(
        "site-1",
        CLIENT_MAC,
        coordinator.throttle_down_kbps,
        coordinator.throttle_up_kbps,
    )
    client_coordinator.api_client.block_client.assert_not_awaited()


async def test_budget_coordinator_hard_block_wins_over_throttle(
    hass: HomeAssistant,
) -> None:
    """A manual hard_block fully blocks instead of throttling, even if exceeded."""
    client_coordinator = _make_client_coordinator(CLIENT_MAC)
    coordinator = _make_coordinator(hass, client_coordinator, enforce=True)
    coordinator.states[PERSON_ID] = _exceeded_state(hard_block=True)

    await coordinator._async_update_data()

    client_coordinator.api_client.block_client.assert_awaited_once_with(
        "site-1", CLIENT_MAC
    )
    client_coordinator.api_client.set_client_rate_limit.assert_not_awaited()


async def test_budget_coordinator_block_override_suppresses_throttle(
    hass: HomeAssistant,
) -> None:
    """block_override counts usage but enforces nothing while it's on."""
    client_coordinator = _make_client_coordinator(CLIENT_MAC)
    coordinator = _make_coordinator(hass, client_coordinator, enforce=True)
    coordinator.states[PERSON_ID] = _exceeded_state(block_override=True)

    await coordinator._async_update_data()

    client_coordinator.api_client.set_client_rate_limit.assert_not_awaited()
    client_coordinator.api_client.block_client.assert_not_awaited()


async def test_budget_coordinator_observe_only_enforces_nothing(
    hass: HomeAssistant,
) -> None:
    """With the global enforce switch off, nothing is throttled or blocked."""
    client_coordinator = _make_client_coordinator(CLIENT_MAC)
    coordinator = _make_coordinator(hass, client_coordinator, enforce=False)
    coordinator.states[PERSON_ID] = _exceeded_state(hard_block=True)

    await coordinator._async_update_data()

    client_coordinator.api_client.block_client.assert_not_awaited()
    client_coordinator.api_client.set_client_rate_limit.assert_not_awaited()


async def test_budget_coordinator_clears_throttle_once_no_longer_exceeded(
    hass: HomeAssistant,
) -> None:
    """Falling back under budget lifts a previously-applied throttle."""
    client_coordinator = _make_client_coordinator(CLIENT_MAC, rate_limited=True)
    coordinator = _make_coordinator(hass, client_coordinator, enforce=True)
    coordinator.states[PERSON_ID] = PersonBudgetState(
        daily_minutes=60, accumulated_seconds=0, last_reset=_today_as_last_reset()
    )

    await coordinator._async_update_data()

    client_coordinator.api_client.clear_client_rate_limit.assert_awaited_once_with(
        "site-1", CLIENT_MAC
    )


async def test_budget_coordinator_skips_throttle_already_in_effect(
    hass: HomeAssistant,
) -> None:
    """A client whose detail already shows the throttle isn't PATCHed again."""
    client_coordinator = _make_client_coordinator(CLIENT_MAC, rate_limited=True)
    coordinator = _make_coordinator(hass, client_coordinator, enforce=True)
    coordinator.states[PERSON_ID] = _exceeded_state()

    await coordinator._async_update_data()

    client_coordinator.api_client.get_client_detail.assert_awaited_once_with(
        "site-1", CLIENT_MAC
    )
    client_coordinator.api_client.set_client_rate_limit.assert_not_awaited()


async def test_budget_coordinator_observe_only_leaves_clients_untouched(
    hass: HomeAssistant,
) -> None:
    """Observe-only never lifts a block or throttle someone else applied."""
    client_coordinator = _make_client_coordinator(
        CLIENT_MAC, blocked=True, rate_limited=True
    )
    coordinator = _make_coordinator(hass, client_coordinator, enforce=False)
    coordinator.states[PERSON_ID] = PersonBudgetState(
        daily_minutes=60, accumulated_seconds=0, last_reset=_today_as_last_reset()
    )

    await coordinator._async_update_data()

    client_coordinator.api_client.get_client_detail.assert_not_awaited()
    client_coordinator.api_client.unblock_client.assert_not_awaited()
    client_coordinator.api_client.clear_client_rate_limit.assert_not_awaited()


async def test_budget_coordinator_throttles_when_detail_unavailable(
    hass: HomeAssistant,
) -> None:
    """An unreadable client detail still applies the (idempotent) throttle."""
    client_coordinator = _make_client_coordinator(CLIENT_MAC)
    client_coordinator.api_client.get_client_detail.side_effect = OmadaApiError(
        "detail failed"
    )
    coordinator = _make_coordinator(hass, client_coordinator, enforce=True)
    coordinator.states[PERSON_ID] = _exceeded_state()

    await coordinator._async_update_data()

    client_coordinator.api_client.set_client_rate_limit.assert_awaited_once()


_DT_UTIL_NOW = "custom_components.omada_open_api.coordinator.dt_util.now"


async def test_budget_coordinator_activity_requires_traffic_above_threshold(
    hass: HomeAssistant,
) -> None:
    """A connected-but-idle client (low traffic rate) never accrues budget usage."""
    client_coordinator = _make_client_coordinator(CLIENT_MAC)
    client_coordinator.data[CLIENT_MAC]["traffic_down"] = 0
    client_coordinator.data[CLIENT_MAC]["traffic_up"] = 0
    coordinator = _make_coordinator(hass, client_coordinator, enforce=False)
    coordinator.active_kb_per_minute = 200
    coordinator.states[PERSON_ID] = PersonBudgetState(
        daily_minutes=60, last_reset=_today_as_last_reset()
    )

    tick_0 = dt_util.now()
    with patch(_DT_UTIL_NOW, return_value=tick_0):
        await coordinator._async_update_data()  # First tick: establishes the baseline.

    # One minute later, traffic barely moved — well under the KB/minute threshold.
    client_coordinator.data[CLIENT_MAC]["traffic_down"] = 1024  # 1 KB total
    with patch(_DT_UTIL_NOW, return_value=tick_0 + dt.timedelta(minutes=1)):
        await coordinator._async_update_data()

    assert coordinator.states[PERSON_ID].accumulated_seconds == 0


async def test_budget_coordinator_activity_counts_above_threshold(
    hass: HomeAssistant,
) -> None:
    """A high traffic rate between two ticks counts as active usage."""
    client_coordinator = _make_client_coordinator(CLIENT_MAC)
    client_coordinator.data[CLIENT_MAC]["traffic_down"] = 0
    client_coordinator.data[CLIENT_MAC]["traffic_up"] = 0
    coordinator = _make_coordinator(hass, client_coordinator, enforce=False)
    coordinator.active_kb_per_minute = 200
    coordinator.states[PERSON_ID] = PersonBudgetState(
        daily_minutes=60, last_reset=_today_as_last_reset()
    )

    tick_0 = dt_util.now()
    with patch(_DT_UTIL_NOW, return_value=tick_0):
        await coordinator._async_update_data()  # First tick: establishes the baseline.

    # One minute later, ~1000 KB/min of traffic — well above the threshold.
    client_coordinator.data[CLIENT_MAC]["traffic_down"] = 1024 * 1000
    with patch(_DT_UTIL_NOW, return_value=tick_0 + dt.timedelta(minutes=1)):
        await coordinator._async_update_data()

    assert coordinator.states[PERSON_ID].accumulated_seconds > 0


async def test_async_set_daily_minutes_persists_live_edit(hass: HomeAssistant) -> None:
    """Setting daily minutes live updates state and persists it."""
    client_coordinator = _make_client_coordinator(CLIENT_MAC)
    coordinator = _make_coordinator(hass, client_coordinator, enforce=False)

    with patch.object(coordinator, "async_request_refresh", new=AsyncMock()):
        await coordinator.async_set_daily_minutes(PERSON_ID, 90)

    assert coordinator.states[PERSON_ID].daily_minutes == 90
    coordinator._store.async_save.assert_awaited()


async def test_async_set_hard_block_persists(hass: HomeAssistant) -> None:
    """Toggling the hard-block switch updates and persists state."""
    client_coordinator = _make_client_coordinator(CLIENT_MAC)
    coordinator = _make_coordinator(hass, client_coordinator, enforce=False)

    with patch.object(coordinator, "async_request_refresh", new=AsyncMock()):
        await coordinator.async_set_hard_block(PERSON_ID, True)

    assert coordinator.states[PERSON_ID].hard_block is True


async def test_async_add_minutes_reduces_accumulated_usage(hass: HomeAssistant) -> None:
    """A top-up button reduces today's accumulated usage."""
    client_coordinator = _make_client_coordinator(CLIENT_MAC)
    coordinator = _make_coordinator(hass, client_coordinator, enforce=False)
    coordinator.states[PERSON_ID] = PersonBudgetState(
        daily_minutes=60, accumulated_seconds=600
    )

    with patch.object(coordinator, "async_request_refresh", new=AsyncMock()):
        await coordinator.async_add_minutes(PERSON_ID, 5)

    assert coordinator.states[PERSON_ID].accumulated_seconds == 300


async def test_async_refill_resets_accumulated_usage(hass: HomeAssistant) -> None:
    """Refill zeroes today's accumulated usage."""
    client_coordinator = _make_client_coordinator(CLIENT_MAC)
    coordinator = _make_coordinator(hass, client_coordinator, enforce=False)
    coordinator.states[PERSON_ID] = PersonBudgetState(
        daily_minutes=60, accumulated_seconds=3600
    )

    with patch.object(coordinator, "async_request_refresh", new=AsyncMock()):
        await coordinator.async_refill(PERSON_ID)

    assert coordinator.states[PERSON_ID].accumulated_seconds == 0


async def test_budget_coordinator_action_none_unblocks_hard_block_lifted(
    hass: HomeAssistant,
) -> None:
    """Turning off a hard_block lifts a block the coordinator itself applied."""
    client_coordinator = _make_client_coordinator(CLIENT_MAC, blocked=True)
    coordinator = _make_coordinator(hass, client_coordinator, enforce=True)
    coordinator.states[PERSON_ID] = PersonBudgetState(
        daily_minutes=60, accumulated_seconds=0, last_reset=_today_as_last_reset()
    )

    await coordinator._async_update_data()

    client_coordinator.api_client.unblock_client.assert_awaited_once_with(
        "site-1", CLIENT_MAC
    )


UNKNOWN_MAC = "FF:FF:FF:FF:FF:FF"


async def test_unknown_macs_gate_blocks_an_unresolved_client(
    hass: HomeAssistant,
) -> None:
    """block_unknown_macs blocks a client not resolved for any budgeted person."""
    client_coordinator = _make_client_coordinator(CLIENT_MAC)
    client_coordinator.api_client.get_clients = AsyncMock(
        return_value={"data": [{"mac": UNKNOWN_MAC, "blocked": False}], "totalRows": 1}
    )
    coordinator = _make_coordinator(hass, client_coordinator, enforce=True)
    coordinator.block_unknown_macs = True

    await coordinator._async_update_data()

    client_coordinator.api_client.block_client.assert_any_call("site-1", UNKNOWN_MAC)


async def test_unknown_macs_gate_leaves_exempt_mac_alone(hass: HomeAssistant) -> None:
    """An exempt MAC is never touched by the unknown-devices gate."""
    client_coordinator = _make_client_coordinator(CLIENT_MAC)
    client_coordinator.api_client.get_clients = AsyncMock(
        return_value={"data": [{"mac": UNKNOWN_MAC, "blocked": False}], "totalRows": 1}
    )
    coordinator = _make_coordinator(hass, client_coordinator, enforce=True)
    coordinator.block_unknown_macs = True
    coordinator.exempt_macs = {UNKNOWN_MAC.replace(":", "").replace("-", "").upper()}

    await coordinator._async_update_data()

    for call in client_coordinator.api_client.block_client.await_args_list:
        assert call.args[1] != UNKNOWN_MAC


async def test_unknown_macs_gate_leaves_exempt_ssid_alone(hass: HomeAssistant) -> None:
    """A client on an exempt SSID is never touched, whatever its MAC."""
    client_coordinator = _make_client_coordinator(CLIENT_MAC)
    client_coordinator.api_client.get_clients = AsyncMock(
        return_value={
            "data": [{"mac": UNKNOWN_MAC, "ssid": "Guest", "blocked": False}],
            "totalRows": 1,
        }
    )
    coordinator = _make_coordinator(hass, client_coordinator, enforce=True)
    coordinator.block_unknown_macs = True
    coordinator.exempt_ssids = {"Guest"}

    await coordinator._async_update_data()

    for call in client_coordinator.api_client.block_client.await_args_list:
        assert call.args[1] != UNKNOWN_MAC


async def test_unknown_macs_gate_observes_only_without_global_enforce(
    hass: HomeAssistant,
) -> None:
    """With the global enforce switch off, the gate never actually blocks."""
    client_coordinator = _make_client_coordinator(CLIENT_MAC)
    client_coordinator.api_client.get_clients = AsyncMock(
        return_value={"data": [{"mac": UNKNOWN_MAC, "blocked": False}], "totalRows": 1}
    )
    coordinator = _make_coordinator(hass, client_coordinator, enforce=False)
    coordinator.block_unknown_macs = True

    await coordinator._async_update_data()

    client_coordinator.api_client.block_client.assert_not_awaited()


async def test_unknown_macs_gate_disabled_by_default(hass: HomeAssistant) -> None:
    """With block_unknown_macs off, the gate never fetches the full client list."""
    client_coordinator = _make_client_coordinator(CLIENT_MAC)
    coordinator = _make_coordinator(hass, client_coordinator, enforce=True)

    await coordinator._async_update_data()

    client_coordinator.api_client.get_clients.assert_not_awaited()


async def test_usage_log_writes_one_row_per_person(
    hass: HomeAssistant, tmp_path: Path
) -> None:
    """With usage_log on, a tick appends a calibration row to the CSV."""
    hass.config.config_dir = str(tmp_path)
    client_coordinator = _make_client_coordinator(CLIENT_MAC)
    coordinator = _make_coordinator(hass, client_coordinator, enforce=False)
    coordinator.usage_log = True

    await coordinator._async_update_data()

    rows = _read_usage_log_rows(hass)
    assert rows[0].startswith("timestamp,person,")
    assert len(rows) == 2  # header + one row for the one configured person


async def test_usage_log_off_by_default_writes_nothing(
    hass: HomeAssistant, tmp_path: Path
) -> None:
    """With usage_log off (the default), no CSV file is created."""
    hass.config.config_dir = str(tmp_path)
    client_coordinator = _make_client_coordinator(CLIENT_MAC)
    coordinator = _make_coordinator(hass, client_coordinator, enforce=False)

    await coordinator._async_update_data()

    assert _read_usage_log_rows(hass) == []


def _read_usage_log_rows(hass: HomeAssistant) -> list[str]:
    """Return the usage-log CSV's lines, or [] if it doesn't exist yet."""
    log_path = Path(hass.config.path(DOMAIN, "wifi_budget_usage.csv"))
    if not log_path.exists():
        return []
    return log_path.read_text(encoding="utf-8").splitlines()
