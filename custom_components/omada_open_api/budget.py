"""Per-person Wi-Fi time budget logic.

Resolves which of this integration's client device trackers belong to each
Home Assistant `person` entity, and accumulates daily "active" seconds per
person against a configured budget — without a second, redundant MAC-to-person
mapping in this integration's own config.
"""

from __future__ import annotations

from dataclasses import dataclass
import datetime as dt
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
    """A configured daily Wi-Fi time budget for one person.

    `daily_minutes` of 0 means unlimited: the person is tracked but never
    enforced against.
    """

    person_entity_id: str
    name: str
    daily_minutes: int


@dataclass
class PersonBudgetState:
    """Persisted accumulation state for one person's budget."""

    accumulated_seconds: float = 0.0
    last_reset: str | None = None  # ISO date of the current budget period
    blocked_by_budget: bool = False


def _current_reset_period(now: dt.datetime, reset_time: dt.time) -> str:
    """Return the ISO date identifying the budget period containing `now`."""
    boundary = dt.datetime.combine(now.date(), reset_time, tzinfo=now.tzinfo)
    if now < boundary:
        boundary -= dt.timedelta(days=1)
    return boundary.date().isoformat()


def update_budget(
    config: PersonBudgetConfig,
    state: PersonBudgetState,
    *,
    active: bool,
    elapsed_seconds: float,
    now: dt.datetime,
    reset_time: dt.time,
) -> PersonBudgetState:
    """Advance one person's budget state by one coordinator tick.

    Starts a fresh period (accumulated_seconds back to 0) when `now` has
    crossed the configured daily reset time since the last tick, then adds
    `elapsed_seconds` only when the person was `active` during that span.
    """
    period = _current_reset_period(now, reset_time)
    if state.last_reset != period:
        # Carry `blocked_by_budget` across the boundary so the coordinator's
        # enforcement step still knows to unblock a person's clients once
        # their fresh period is no longer exceeded.
        state = PersonBudgetState(
            last_reset=period, blocked_by_budget=state.blocked_by_budget
        )
    if active and elapsed_seconds > 0:
        state.accumulated_seconds += elapsed_seconds
    return state


def remaining_seconds(config: PersonBudgetConfig, state: PersonBudgetState) -> float:
    """Return the seconds left in today's budget (0 when unlimited or used up)."""
    if config.daily_minutes <= 0:
        return 0.0
    return max(config.daily_minutes * 60 - state.accumulated_seconds, 0.0)


def is_exceeded(config: PersonBudgetConfig, state: PersonBudgetState) -> bool:
    """Return whether the person's daily budget has been used up.

    A `daily_minutes` of 0 (unlimited) is never exceeded.
    """
    if config.daily_minutes <= 0:
        return False
    return state.accumulated_seconds >= config.daily_minutes * 60
