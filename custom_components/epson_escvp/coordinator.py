"""Data coordinator, lens memory logic and capability discovery."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import slugify

from .client import EpsonClient, EpsonError, parse_sourcelist
from .const import (
    CONF_SCAN_INTERVAL,
    CONF_SLOT_PREFIX,
    CONF_TOLERANCE,
    CORE_KEYS,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_TOLERANCE,
    DISCOVERY_KEYS,
    DOMAIN,
    LENS_KEYS,
    POWER_TIMEOUT,
    PWR_ON,
    RECALL_TIMEOUT,
    SLOT_COUNT,
)

_LOGGER = logging.getLogger(__name__)
STORAGE_VERSION = 1

type EpsonConfigEntry = ConfigEntry[EpsonCoordinator]


@dataclass
class EpsonData:
    """One poll's worth of data."""

    power: str | None = None
    lamp: int | None = None
    values: dict[str, str | None] = field(default_factory=dict)
    sources: dict[str, str] = field(default_factory=dict)
    lens: dict[str, int | None] = field(default_factory=dict)
    active_slot: int | None = None


def _to_int(value: str | None) -> int | None:
    try:
        return int(value) if value is not None else None
    except ValueError:
        return None


class EpsonCoordinator(DataUpdateCoordinator[EpsonData]):
    """Polls the projector and owns lens-memory state."""

    config_entry: EpsonConfigEntry

    def __init__(self, hass: HomeAssistant, entry: EpsonConfigEntry, client: EpsonClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)),
        )
        self.client = client
        self.serial: str | None = entry.unique_id
        self.firmware: str | None = None
        self.moving = False
        self.supported: set[str] = set()
        self.learned: dict[int, list[int]] = {}
        self.last_power: str | None = None
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry.entry_id}")
        self._discovered = False

    # ----- options helpers -------------------------------------------------
    @property
    def aliases(self) -> dict[int, str]:
        """Slot -> alias for named slots, in slot order."""
        out: dict[int, str] = {}
        for slot in range(1, SLOT_COUNT + 1):
            name = (self.config_entry.options.get(f"{CONF_SLOT_PREFIX}{slot}") or "").strip()
            if name:
                out[slot] = name
        return out

    @property
    def tolerance(self) -> int:
        return int(self.config_entry.options.get(CONF_TOLERANCE, DEFAULT_TOLERANCE))

    def slot_for_alias(self, alias: str) -> int | None:
        for slot, name in self.aliases.items():
            if name == alias or slugify(name) == slugify(alias):
                return slot
        return None

    # ----- persistence -----------------------------------------------------
    async def async_load(self) -> None:
        data = await self._store.async_load() or {}
        self.supported = set(data.get("supported", []))
        self._discovered = bool(data.get("discovered", False))
        self.learned = {
            int(k): [int(x) for x in v]
            for k, v in data.get("learned", {}).items()
            if isinstance(v, list) and len(v) == len(LENS_KEYS)
        }
        self.firmware = data.get("firmware")

    async def _async_save(self) -> None:
        await self._store.async_save(
            {
                "supported": sorted(self.supported),
                "discovered": self._discovered,
                "learned": {str(k): v for k, v in self.learned.items()},
                "firmware": self.firmware,
            }
        )

    # ----- polling ---------------------------------------------------------
    async def _async_update_data(self) -> EpsonData:
        try:
            return await self._poll()
        except EpsonError as err:
            raise UpdateFailed(f"Error talking to projector: {err}") from err

    async def _poll(self) -> EpsonData:
        data = EpsonData()
        # One connection per poll. Extra queries simply answer ERR while the projector is off.
        keys = ["PWR", "LAMP", "SOURCELIST", *CORE_KEYS, *LENS_KEYS, *sorted(self.supported)]
        values = await self.client.query_many(list(dict.fromkeys(keys)))
        data.power = values.pop("PWR")
        data.lamp = _to_int(values.pop("LAMP"))
        self.last_power = data.power
        previous_sources = self.data.sources if self.data else {}
        if data.power != PWR_ON:
            data.sources = previous_sources
            return data

        if not self._discovered:
            await self.async_discover()
            values = await self.client.query_many(list(dict.fromkeys([*keys, *sorted(self.supported)])))
            values.pop("PWR", None)
            values.pop("LAMP", None)
        data.sources = parse_sourcelist(values.pop("SOURCELIST", None)) or previous_sources
        data.values = values
        data.lens = {k: _to_int(values.get(k)) for k in LENS_KEYS}
        data.active_slot = self._match_slot(data.lens)
        return data

    def _match_slot(self, lens: dict[str, int | None]) -> int | None:
        live = [lens.get(k) for k in LENS_KEYS]
        if any(v is None for v in live) or self.moving:
            return None
        best: tuple[int, int] | None = None
        for slot, pos in self.learned.items():
            if slot not in self.aliases or len(pos) != len(live):
                continue
            diffs = [abs(a - b) for a, b in zip(live, pos, strict=False)]  # type: ignore[operator]
            if max(diffs) <= self.tolerance and (best is None or sum(diffs) < best[1]):
                best = (slot, sum(diffs))
        return best[0] if best else None

    # ----- discovery -------------------------------------------------------
    async def async_discover(self) -> None:
        """Probe optional queries (projector must be on) and store the result."""
        found = {k for k, v in (await self.client.query_many(list(DISCOVERY_KEYS))).items() if v is not None}
        ver = await self.client.query_many(["VER"])
        self.firmware = ver["VER"] or self.firmware
        changed = found != self.supported
        self.supported = found
        self._discovered = True
        await self._async_save()
        if changed and self.config_entry.state is ConfigEntryState.LOADED:
            self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)

    # ----- actions ---------------------------------------------------------
    async def async_set(self, command: str, timeout: float = 10) -> bool:
        """Send a set command; True when accepted (':' without ERR)."""
        reply = await self.client.command(command, timeout)
        return reply == ""

    async def async_power(self, on: bool) -> None:
        try:
            ok = await self.async_set("PWR ON" if on else "PWR OFF", POWER_TIMEOUT)
        except EpsonError as err:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="command_failed") from err
        if not ok:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="command_rejected")
        await self.async_request_refresh()

    async def _read_lens(self) -> list[int] | None:
        vals = await self.client.query_many(list(LENS_KEYS))
        ints = [_to_int(vals[k]) for k in LENS_KEYS]
        return None if any(v is None for v in ints) else ints  # type: ignore[return-value]

    async def async_recall(self, slot: int) -> None:
        """Recall lens memory ``slot`` (blocks until the lens stops)."""
        if not 1 <= slot <= SLOT_COUNT:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="invalid_slot")
        if self.moving:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="lens_moving")
        if self.last_power != PWR_ON:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="not_powered_on")
        self.moving = True
        self.async_update_listeners()
        try:
            try:
                ok = await self.async_set(f"POPLP {slot:02X}", RECALL_TIMEOUT)
            except EpsonError as err:
                raise HomeAssistantError(translation_domain=DOMAIN, translation_key="command_failed") from err
            if not ok:
                raise HomeAssistantError(
                    translation_domain=DOMAIN,
                    translation_key="slot_empty",
                    translation_placeholders={"slot": str(slot)},
                )
            await self._learn_current(slot)
        finally:
            self.moving = False
        await self.async_request_refresh()

    async def _learn_current(self, slot: int) -> None:
        try:
            pos = await self._read_lens()
        except EpsonError:
            return
        if pos:
            self.learned[slot] = pos
            await self._async_save()

    async def async_save_slot(self, slot: int) -> None:
        """Store the current lens position in the projector's memory (PUSHLP)."""
        if not 1 <= slot <= SLOT_COUNT:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="invalid_slot")
        try:
            ok = await self.async_set(f"PUSHLP {slot:02X}", 30)
        except EpsonError as err:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="command_failed") from err
        if not ok:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="command_rejected")
        await self._learn_current(slot)
        await self.async_request_refresh()

    async def async_learn_all(self) -> None:
        """Recall every named slot once to learn positions, then restore the previous one.

        Empty slots are skipped; the previous slot is restored even if a recall fails.
        """
        previous = self.data.active_slot if self.data else None
        try:
            for slot in self.aliases:
                try:
                    await self.async_recall(slot)
                except HomeAssistantError as err:
                    if err.translation_key != "slot_empty":
                        raise
        finally:
            if previous is not None and previous in self.aliases and self.last_power == PWR_ON:
                await self.async_recall(previous)

    async def async_probe_slots(self) -> list[int]:
        """Recall every slot, return those that respond (the lens WILL move)."""
        if self.last_power != PWR_ON:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="not_powered_on")
        if self.moving:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="lens_moving")
        ok_slots: list[int] = []
        self.moving = True
        self.async_update_listeners()
        try:
            for slot in range(1, SLOT_COUNT + 1):
                try:
                    if await self.async_set(f"POPLP {slot:02X}", RECALL_TIMEOUT):
                        ok_slots.append(slot)
                except EpsonError as err:
                    raise HomeAssistantError(translation_domain=DOMAIN, translation_key="command_failed") from err
        finally:
            self.moving = False
        await self.async_request_refresh()
        return ok_slots

    async def async_raw(self, command: str, timeout: float) -> str:
        try:
            reply = await self.client.command(command, timeout)
        except EpsonError as err:
            raise HomeAssistantError(translation_domain=DOMAIN, translation_key="command_failed") from err
        return reply or "OK"

    @callback
    def value(self, key: str) -> str | None:
        return self.data.values.get(key) if self.data else None
