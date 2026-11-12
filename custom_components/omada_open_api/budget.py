"""Per-person Wi-Fi time budget logic.

Resolves which of this integration's client device trackers belong to each
Home Assistant `person` entity, accumulates daily "active" seconds per
person against a budget, and decides what to enforce (throttle or a full
block) once it runs out — without a second, redundant MAC-to-person mapping
in this integration's own config.

Mirrors the `wifi_budget` standalone app's semantics so it can fully replace
it: an exhausted budget throttles (gentle — messages/notifications still get
through), a separate `hard_block` switch fully blocks regardless of budget
(e.g. bedtime), and `block_override` counts usage without enforcing it.
"""

from __future__ import annotations

import dataclasses
from dataclasses import dataclass
import datetime as dt
from enum import StrEnum
from typing import TYPE_CHECKING

from homeassistant.helpers import entity_registry as er

from .const import DOMAIN

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

_DEVICE_TRACKER_DOMAIN = "device_tracker"
_INFRA_TRACKER_MARKER = "device_"


def resolve_person_macs(hass: HomeAssistant, person_entity_id: str) -> set[str]:
    """Return this integration's client MACs linked to a `person` entity.

    Reads the person's `device_trackers` attribute and keeps only the
    entities this integration created for a network *client* (not an
    AP/switch/gateway infrastructure tracker, and not another integration's
    tracker), resolving each one back to its MAC through the entity
    registry's unique_id.
    """
    state = hass.states.get(person_entity_id)
    if state is None:
        return set()
    tracker_entity_ids: list[str] = state.attributes.get("device_trackers") or []

    registry = er.async_get(hass)
    prefix = f"{DOMAIN}_"
    macs: set[str] = set()
    for entity_id in tracker_entity_ids:
        entry = registry.async_get(entity_id)
        if entry is None or entry.platform != DOMAIN:
            continue
        if entry.domain != _DEVICE_TRACKER_DOMAIN:
            continue
        unique_id = entry.unique_id
        if not unique_id.startswith(prefix):
            continue
        candidate = unique_id[len(prefix) :]
        if candidate.startswith(_INFRA_TRACKER_MARKER):
            continue
        macs.add(candidate)
    return macs


@dataclass
class PersonBudgetConfig:
    """A configured person, as set up via the options flow.

    `default_daily_minutes` only seeds a person's live `daily_minutes` the
    first time their state is created; after that, the live value in
    `PersonBudgetState` (editable via its `number` entity) is authoritative,
    matching the standalone app's "latest change wins" rule.
    """

    person_entity_id: str
    name: str
    default_daily_minutes: int


@dataclass
class PersonBudgetState:
    """Persisted, live state for one person's budget.

    `daily_minutes` of 0 means unlimited: the person is tracked and their
    usage still counted, but never enforced against.
    """

    daily_minutes: int
    accumulated_seconds: float = 0.0
    last_reset: str | None = None  # ISO date of the current budget period
    hard_block: bool = False  # manual: always block, regardless of budget
    block_override: bool = False  # manual: count usage, never enforce


class EnforcementAction(StrEnum):
    """What a tick should make true for one person's clients."""

    NONE = "none"
    THROTTLE = "throttle"
    BLOCK = "block"


def _current_reset_period(now: dt.datetime, reset_time: dt.time) -> str:
    """Return the ISO date identifying the budget period containing `now`."""
    boundary = dt.datetime.combine(now.date(), reset_time, tzinfo=now.tzinfo)
    if now < boundary:
        boundary -= dt.timedelta(days=1)
    return boundary.date().isoformat()


def update_budget(
    state: PersonBudgetState,
    *,
    active: bool,
    elapsed_seconds: float,
    now: dt.datetime,
    reset_time: dt.time,
) -> PersonBudgetState:
    """Advance one person's budget state by one coordinator tick.

    Starts a fresh period (accumulated_seconds back to 0) when `now` has
    crossed the configured daily reset time since the last tick — `
    daily_minutes`, `hard_block`, and `block_override` all carry over
    unchanged — then adds `elapsed_seconds` only when the person was
    `active` during that span.
    """
    period = _current_reset_period(now, reset_time)
    if state.last_reset != period:
        state = dataclasses.replace(state, accumulated_seconds=0.0, last_reset=period)
    if active and elapsed_seconds > 0:
        state = dataclasses.replace(
            state, accumulated_seconds=state.accumulated_seconds + elapsed_seconds
        )
    return state


def add_minutes(state: PersonBudgetState, minutes: float) -> PersonBudgetState:
    """Give back `minutes` of budget by reducing today's accumulated usage."""
    new_accumulated = max(state.accumulated_seconds - minutes * 60, 0.0)
    return dataclasses.replace(state, accumulated_seconds=new_accumulated)


def refill(state: PersonBudgetState) -> PersonBudgetState:
    """Reset today's accumulated usage to zero, as a fresh period would."""
    return dataclasses.replace(state, accumulated_seconds=0.0)


def remaining_seconds(state: PersonBudgetState) -> float:
    """Return the seconds left in today's budget (0 when unlimited or used up)."""
    if state.daily_minutes <= 0:
        return 0.0
    return max(state.daily_minutes * 60 - state.accumulated_seconds, 0.0)


def is_exceeded(state: PersonBudgetState) -> bool:
    """Return whether the person's daily budget has been used up.

    A `daily_minutes` of 0 (unlimited) is never exceeded.
    """
    if state.daily_minutes <= 0:
        return False
    return state.accumulated_seconds >= state.daily_minutes * 60


def compute_action(
    state: PersonBudgetState, *, exceeded: bool, global_enforce: bool
) -> EnforcementAction:
    """Return what should be true for a person's clients right now.

    `hard_block` always wins when enforcement is on at all — it is a manual
    override (e.g. bedtime) independent of the budget. Otherwise an exceeded
    budget throttles unless `block_override` is set, which counts usage
    without enforcing it. The global enforce switch is a hard "do nothing"
    gate: off means observe-only, full stop, regardless of every other flag.
    """
    if not global_enforce:
        return EnforcementAction.NONE
    if state.hard_block:
        return EnforcementAction.BLOCK
    if exceeded and not state.block_override:
        return EnforcementAction.THROTTLE
    return EnforcementAction.NONE


def compute_kb_per_minute(
    prev_bytes: float, prev_ts: dt.datetime, total_bytes: float, now: dt.datetime
) -> float:
    """Return the KB/minute rate between two cumulative byte-counter samples.

    Mirrors the device traffic-rate pattern elsewhere in this integration: a
    negative delta (counter rollback, e.g. the client reconnected) reads as
    0 rather than a bogus negative rate.
    """
    elapsed = (now - prev_ts).total_seconds()
    if elapsed <= 0:
        return 0.0
    delta = total_bytes - prev_bytes
    if delta < 0:
        return 0.0
    return (delta / 1024) / (elapsed / 60)


def is_unknown_client(
    mac: str,
    ssid: str | None,
    *,
    known_macs: set[str],
    exempt_macs: set[str],
    exempt_ssids: set[str],
) -> bool:
    """Return whether `block_unknown_macs` should treat this client as unlisted.

    `mac` and the sets must already be normalized the same way (this
    function does no normalization itself, so comparisons stay exact
    regardless of how the caller chooses to normalize). A client is unknown
    unless it's one of `known_macs` (resolved for a budgeted person) or
    `exempt_macs` (infrastructure that should never be budgeted or blocked),
    or its SSID is in `exempt_ssids` (e.g. a guest network).
    """
    if mac in known_macs or mac in exempt_macs:
        return False
    if ssid and ssid in exempt_ssids:
        return False
    return True
