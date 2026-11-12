"""Number platform for Omada Open API integration."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import UnitOfTime
from homeassistant.helpers.entity import DeviceInfo  # type: ignore[attr-defined]

from .const import DOMAIN, ICON_BUDGET
from .coordinator import OmadaBudgetCoordinator
from .entity import OmadaEntity

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback

    from .types import OmadaConfigEntry

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 1


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OmadaConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Omada number entities from a config entry."""
    rd = entry.runtime_data
    _setup_wifi_budget_numbers(rd.budget_coordinator, async_add_entities)


def _setup_wifi_budget_numbers(
    coordinator: OmadaBudgetCoordinator | None,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Create one daily-minutes number per configured person.

    The set of budgeted persons is fixed at config time, so this needs no
    dynamic-discovery listener. A no-op when the budget feature isn't
    configured.
    """
    if coordinator is None:
        return
    entities = [
        OmadaPersonBudgetDailyMinutesNumber(coordinator, person_entity_id)
        for person_entity_id in coordinator.persons
    ]
    if entities:
        async_add_entities(entities)


class OmadaPersonBudgetDailyMinutesNumber(
    OmadaEntity[OmadaBudgetCoordinator], NumberEntity
):
    """Live-editable daily Wi-Fi budget, in minutes, for one tracked person.

    The options flow only *seeds* this value for a newly-added person;
    once a person's state exists, this entity is the authoritative source
    — matching the standalone app's "latest change wins" rule.
    """

    _attr_native_min_value = 0
    _attr_native_max_value = 1440
    _attr_native_step = 1
    _attr_native_unit_of_measurement = UnitOfTime.MINUTES
    _attr_mode = NumberMode.BOX
    _attr_icon = ICON_BUDGET
    _attr_translation_key = "wifi_budget_daily_minutes"

    def __init__(
        self, coordinator: OmadaBudgetCoordinator, person_entity_id: str
    ) -> None:
        """Initialize the daily-minutes number for `person_entity_id`."""
        super().__init__(coordinator)
        self._person_entity_id = person_entity_id
        config = coordinator.persons[person_entity_id]
        self._attr_unique_id = f"{DOMAIN}_budget_{person_entity_id}_daily_minutes"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"budget_{person_entity_id}")},
            name=config.name,
            manufacturer="Wi-Fi Budget",
            model="Person Budget",
        )

    @property
    def native_value(self) -> float | None:
        """Return the person's current daily budget, in minutes."""
        state = self.coordinator.states.get(self._person_entity_id)
        if state is None:
            return None
        return float(state.daily_minutes)

    @property
    def available(self) -> bool:
        """Return if entity is available."""
        return (
            self.coordinator.last_update_success
            and self._person_entity_id in self.coordinator.states
        )

    async def async_set_native_value(self, value: float) -> None:
        """Set the person's daily budget, in minutes."""
        await self.coordinator.async_set_daily_minutes(
            self._person_entity_id, int(value)
        )
