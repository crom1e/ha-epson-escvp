"""Integration tests against the fake projector."""

from __future__ import annotations

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.epson_escvp.client import EpsonAuthError, EpsonClient, EpsonConnectionError
from custom_components.epson_escvp.const import DOMAIN

from .conftest import FakeProjector


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _eid(hass: HomeAssistant, domain: str, suffix: str) -> str:
    reg = er.async_get(hass)
    for e in reg.entities.values():
        if e.platform == DOMAIN and e.domain == domain and e.unique_id.endswith(suffix):
            return e.entity_id
    raise AssertionError(f"{domain} {suffix} not found")


# ---- client ------------------------------------------------------------
async def test_client_errors(projector: FakeProjector) -> None:
    with pytest.raises(EpsonConnectionError):
        await EpsonClient("127.0.0.1", 1).command("PWR?")
    projector.password = "secret"
    with pytest.raises(EpsonAuthError):
        await EpsonClient("127.0.0.1", projector.port, "bad").command("PWR?")
    assert (await EpsonClient("127.0.0.1", projector.port, "secret").command("PWR?")).startswith("PWR=")


# ---- config flow ---------------------------------------------------------
async def test_flow_ok_and_duplicate(hass: HomeAssistant, projector: FakeProjector) -> None:
    data = {"host": "127.0.0.1", "port": projector.port, "password": ""}
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert r["type"] is FlowResultType.FORM
    r = await hass.config_entries.flow.async_configure(r["flow_id"], data)
    assert r["type"] is FlowResultType.CREATE_ENTRY
    assert r["result"].unique_id == "TESTSERIAL"
    await hass.async_block_till_done()
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], data)
    assert r["type"] is FlowResultType.ABORT
    assert r["reason"] == "already_configured"


async def test_flow_errors(hass: HomeAssistant, projector: FakeProjector) -> None:
    r = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"host": "127.0.0.1", "port": 1, "password": ""})
    assert r["errors"] == {"base": "cannot_connect"}
    projector.password = "pw"
    r = await hass.config_entries.flow.async_configure(
        r["flow_id"], {"host": "127.0.0.1", "port": projector.port, "password": "no"}
    )
    assert r["errors"] == {"base": "invalid_auth"}
    r = await hass.config_entries.flow.async_configure(
        r["flow_id"], {"host": "127.0.0.1", "port": projector.port, "password": "pw"}
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY


async def test_reconfigure(hass: HomeAssistant, entry: MockConfigEntry, projector: FakeProjector) -> None:
    await _setup(hass, entry)
    r = await entry.start_reconfigure_flow(hass)
    r = await hass.config_entries.flow.async_configure(r["flow_id"], {"host": "127.0.0.1", "port": 1, "password": ""})
    assert r["errors"] == {"base": "cannot_connect"}
    r = await hass.config_entries.flow.async_configure(
        r["flow_id"], {"host": "localhost", "port": projector.port, "password": ""}
    )
    assert r["reason"] == "reconfigure_successful"
    assert entry.data["host"] == "localhost"


# ---- options flow --------------------------------------------------------
async def test_options_flow(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    await _setup(hass, entry)
    r = await hass.config_entries.options.async_init(entry.entry_id)
    base = {"tolerance": 5, "scan_interval": 20}
    r = await hass.config_entries.options.async_configure(r["flow_id"], {**base, "slot_1": "A", "slot_2": "a"})
    assert r["errors"] == {"base": "duplicate_alias"}
    r = await hass.config_entries.options.async_configure(
        r["flow_id"], {**base, "slot_1": "A", "slot_2": "", "slot_3": "", "slot_4": "D", "probe_slots": True}
    )
    assert r["type"] is FlowResultType.CREATE_ENTRY, r
    await hass.async_block_till_done()
    assert entry.options["slot_1"] == "A"
    assert entry.options["slot_2"] == "Memory 2"  # probed
    assert not entry.options.get("slot_5")
    assert hass.states.get(_eid(hass, "select", "lens_memory")).attributes["options"] == [
        "A",
        "Memory 2",
        "Memory 3",
        "D",
    ]


# ---- lens memory ---------------------------------------------------------
async def test_recall_learn_and_detect(hass: HomeAssistant, entry: MockConfigEntry, projector: FakeProjector) -> None:
    projector.delay = 0.05
    await _setup(hass, entry)
    sel = _eid(hass, "select", "lens_memory")
    state = hass.states.get(sel)
    assert state.state == "unknown"
    assert state.attributes["options"] == ["Scope", "Flat", "Wide"]
    await hass.services.async_call("select", "select_option", {"entity_id": sel, "option": "Flat"}, blocking=True)
    await hass.async_block_till_done()
    st = hass.states.get(sel)
    assert st.state == "Flat"
    assert st.attributes["slot"] == 2 and st.attributes["moving"] is False
    assert st.attributes["learned_positions"] == {"Flat": [137, 545, 666, 522]}
    assert "POPLP 02" in projector.log

    # persistence: reload keeps learned positions
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(sel).state == "Flat"

    # manual move -> unknown; within tolerance -> match
    projector.lens = [140, 545, 666, 522]
    await entry.runtime_data.async_refresh()
    assert hass.states.get(sel).state == "Flat"
    projector.lens = [200, 100, 100, 100]
    await entry.runtime_data.async_refresh()
    assert hass.states.get(sel).state == "unknown"


async def test_recall_errors(hass: HomeAssistant, entry: MockConfigEntry, projector: FakeProjector) -> None:
    await _setup(hass, entry)
    coord = entry.runtime_data
    with pytest.raises(HomeAssistantError):
        await coord.async_recall(7)  # empty slot -> ERR
    with pytest.raises(HomeAssistantError):
        await coord.async_recall(11)
    coord.moving = True
    with pytest.raises(HomeAssistantError):
        await coord.async_recall(1)
    coord.moving = False
    projector.power = "00"
    await coord.async_refresh()
    with pytest.raises(HomeAssistantError):
        await coord.async_recall(1)


async def test_slot_buttons(hass: HomeAssistant, entry: MockConfigEntry, projector: FakeProjector) -> None:
    await _setup(hass, entry)
    reg = er.async_get(hass)
    button = reg.async_get("button.epson_testserial_lens_memory_scope")
    assert button is not None and button.disabled_by is er.RegistryEntryDisabler.INTEGRATION
    reg.async_update_entity(button.entity_id, disabled_by=None)
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    await hass.services.async_call("button", "press", {"entity_id": button.entity_id}, blocking=True)
    assert "POPLP 01" in projector.log


# ---- services ------------------------------------------------------------
def _device_id(hass: HomeAssistant, entry_id: str) -> str:
    return dr.async_get(hass).async_get_device_by_identifier((DOMAIN, "TESTSERIAL"), entry_id).id


async def test_services(hass: HomeAssistant, entry: MockConfigEntry, projector: FakeProjector) -> None:
    await _setup(hass, entry)
    dev = _device_id(hass, entry.entry_id)

    def call(s, d, **kw):
        return hass.services.async_call(DOMAIN, s, {"device_id": dev, **d}, blocking=True, **kw)

    await call("recall_lens_memory", {"alias": "Wide"})
    assert projector.log[-3:].count("POPLP 03") == 1 or "POPLP 03" in projector.log
    await call("recall_lens_memory", {"slot": 1})
    with pytest.raises(ServiceValidationError):
        await call("recall_lens_memory", {"alias": "nope"})
    with pytest.raises(ServiceValidationError):
        await call("recall_lens_memory", {})
    with pytest.raises(ServiceValidationError):
        await call("save_lens_memory", {"slot": 1, "confirm": False})
    await call("save_lens_memory", {"slot": 1, "confirm": True})
    assert "PUSHLP 01" in projector.log
    await call("learn_lens_positions", {})
    assert set(entry.runtime_data.learned) == {1, 2, 3}
    res = await hass.services.async_call(
        DOMAIN, "send_command", {"device_id": dev, "command": "LAMP?"}, blocking=True, return_response=True
    )
    assert res == {"reply": "LAMP=1234"}
    res = await hass.services.async_call(
        DOMAIN, "send_command", {"device_id": dev, "command": "BOGUS 1"}, blocking=True, return_response=True
    )
    assert res == {"reply": "ERR"}
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "recall_lens_memory", {"device_id": "missing", "slot": 1}, blocking=True)


# ---- standby / discovery -------------------------------------------------
async def test_standby_then_discovery(hass: HomeAssistant, entry: MockConfigEntry, projector: FakeProjector) -> None:
    projector.power = "00"
    await _setup(hass, entry)
    coord = entry.runtime_data
    assert coord.last_update_success
    assert not coord.supported
    sw = _eid(hass, "switch", "power")
    assert hass.states.get(sw).state == "off"
    assert hass.states.get(_eid(hass, "select", "lens_memory")).state == "unavailable"
    assert hass.states.get(_eid(hass, "sensor", "lamp_hours")).state == "1234"
    assert hass.states.get(_eid(hass, "sensor", "power_state")).state == "standby"

    await hass.services.async_call("switch", "turn_on", {"entity_id": sw}, blocking=True)
    await hass.async_block_till_done()
    # discovery ran at first ON poll and reloaded the entry with new platforms
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.supported == {"MUTE", "OVSCAN", "BRIGHT", "ERR"}
    assert hass.states.get(sw).state == "on"
    assert hass.states.get(_eid(hass, "switch", "av_mute")) is not None
    assert hass.states.get(_eid(hass, "select", "overscan")).state == "Off"
    assert er.async_get(hass).async_get(_eid(hass, "number", "brightness")).disabled_by is not None

    await hass.services.async_call("switch", "turn_on", {"entity_id": _eid(hass, "switch", "av_mute")}, blocking=True)
    assert projector.values["MUTE"] == "ON"
    await hass.services.async_call("switch", "turn_off", {"entity_id": sw}, blocking=True)
    assert projector.power == "00"


async def test_selects_and_remote(hass: HomeAssistant, entry: MockConfigEntry, projector: FakeProjector) -> None:
    await _setup(hass, entry)
    src = _eid(hass, "select", "source")
    assert hass.states.get(src).state == "HDMI1"
    await hass.services.async_call("select", "select_option", {"entity_id": src, "option": "HDMI2"}, blocking=True)
    assert "SOURCE A0" in projector.log
    asp = _eid(hass, "select", "aspect")
    await hass.services.async_call("select", "select_option", {"entity_id": asp, "option": "Full"}, blocking=True)
    assert "ASPECT 40" in projector.log
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call("select", "select_option", {"entity_id": asp, "option": "Auto"}, blocking=True)
    assert hass.states.get(_eid(hass, "select", "color_mode")).state == "Cinema"
    await hass.services.async_call(
        "remote",
        "send_command",
        {"entity_id": _eid(hass, "remote", "remote"), "command": ["menu", "5A"]},
        blocking=True,
    )
    assert "KEY 03" in projector.log and "KEY 5A" in projector.log
    assert hass.states.get(_eid(hass, "sensor", "error")).state == "No error"
    assert hass.states.get(_eid(hass, "sensor", "lens_zoom")).state == "100"
    await hass.services.async_call("button", "press", {"entity_id": _eid(hass, "button", "rediscover")}, blocking=True)


async def test_connection_loss(hass: HomeAssistant, entry: MockConfigEntry, projector: FakeProjector) -> None:
    await _setup(hass, entry)
    entry.runtime_data.client.port = 1
    await entry.runtime_data.async_refresh()
    assert hass.states.get(_eid(hass, "select", "lens_memory")).state == "unavailable"


async def test_setup_failure(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, data={**entry.data, "port": 1})
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_diagnostics(hass: HomeAssistant, entry: MockConfigEntry, projector: FakeProjector) -> None:
    from custom_components.epson_escvp.diagnostics import async_get_config_entry_diagnostics

    entry.add_to_hass(hass)
    hass.config_entries.async_update_entry(entry, data={**entry.data, "password": "hunter2"})
    projector.password = "hunter2"
    await _setup(hass, entry)
    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["entry"]["host"] == "**REDACTED**"
    assert diag["entry"]["password"] == "**REDACTED**"
    assert diag["last_poll"]["power"] == "01"


async def test_multiline_reply(projector: FakeProjector) -> None:
    from custom_components.epson_escvp.client import parse_value

    reply = await EpsonClient("127.0.0.1", projector.port).command("VER?")
    assert parse_value("VER", reply) == "1.00"


async def test_review_fixes(hass: HomeAssistant, entry: MockConfigEntry, projector: FakeProjector) -> None:
    # remote is available (and can power on) in standby
    projector.power = "00"
    await _setup(hass, entry)
    remote = _eid(hass, "remote", "remote")
    assert hass.states.get(remote).state == "off"
    # probing while off -> error shown, nothing saved
    r = await hass.config_entries.options.async_init(entry.entry_id)
    r = await hass.config_entries.options.async_configure(
        r["flow_id"], {"tolerance": 5, "scan_interval": 20, "slot_1": "A", "probe_slots": True}
    )
    assert r["type"] is FlowResultType.FORM and r["errors"] == {"base": "probe_failed"}
    # slug-colliding aliases are rejected
    r = await hass.config_entries.options.async_configure(
        r["flow_id"],
        {"tolerance": 5, "scan_interval": 20, "slot_1": "Cinema 2.35", "slot_2": "cinema-2-35"},
    )
    assert r["errors"] == {"base": "duplicate_alias"}
    await hass.services.async_call("remote", "turn_on", {"entity_id": remote}, blocking=True)
    assert projector.power == "01"
    await entry.runtime_data.async_refresh()

    # learn_all skips empty slots and restores the previous slot
    coord = entry.runtime_data
    hass.config_entries.async_update_entry(entry, options={**entry.options, "slot_5": "Empty"})
    await hass.async_block_till_done()
    coord = entry.runtime_data
    await coord.async_recall(2)
    await coord.async_learn_all()
    assert set(coord.learned) == {1, 2, 3}
    assert projector.lens == [137, 545, 666, 522]

    # learned data with wrong length cannot break polling
    coord.learned[1] = [1, 2]
    await coord.async_refresh()
    assert coord.last_update_success

    # a non-empty reply to a set command is not treated as success
    assert await coord.async_set("BOGUS 1") is False


async def test_remove_entry_clears_store(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    await _setup(hass, entry)
    await entry.runtime_data.async_discover()
    assert await hass.config_entries.async_remove(entry.entry_id)
    from homeassistant.helpers.storage import Store

    assert await Store(hass, 1, f"{DOMAIN}.{entry.entry_id}").async_load() is None
