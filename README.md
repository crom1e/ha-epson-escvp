# Epson ESC/VP.net for Home Assistant

Local control of Epson home-cinema projectors (primary target: EH-TW9400 / Home Cinema 5050UB /
Pro Cinema 6050UB; other ESC/VP21 models degrade gracefully) with first-class **lens memory recall
with your own aliases**. Pure `asyncio`, no external requirements. Not part of the official Home Assistant bundle.

## Install
[![Open your Home Assistant instance and open this repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=crom1e&repository=ha-epson-escvp&category=integration)

Direct link: https://my.home-assistant.io/redirect/hacs_repository/?owner=crom1e&repository=ha-epson-escvp&category=integration

**HACS:** HACS → Integrations → ⋮ → Custom repositories → add `https://github.com/crom1e/ha-epson-escvp` as *Integration* (or use the link above) → install → restart.
**Manual:** copy `custom_components/epson_escvp` to your `config/custom_components/` and restart.
Then: Settings → Devices & services → Add integration → *Epson ESC/VP.net*.

## Projector setup
Menu → Network → Network Settings: enable network control, and set *Standby Mode: Communication On*
so the projector can be switched on from standby. Port is 3629. An ESC/VP.net password is optional
(password support is best-effort and untested on real hardware).

## Lens memories
Configure → *Lens memories*: name the slots (1–10) you use. Empty slots are hidden; aliases must be unique.
"Probe slots now" recalls every slot (the lens will move) and names the ones that respond `Memory N`.

* `select.<device>_lens_memory` recalls a slot (blocks ~13–18 s while the lens moves) and shows the active one.
  The projector can't report the active slot, so positions are **learned** after each recall and matched
  (within the configured tolerance) against live zoom/focus/shift values. No match → `unknown`.
* One `button` per named slot, **disabled by default** (the select already does the same). Enable them in the entity settings if you want a row of buttons or to use them in automations.
* Services: `epson_escvp.recall_lens_memory`, `save_lens_memory` (overwrites, needs `confirm: true`),
  `learn_lens_positions`, and admin-only `send_command` (raw command, returns `{"reply": ...}`).

## Entities
Power switch; selects (lens memory, source, aspect, colour mode); remote; sensors (power state, lamp hours,
lens zoom/focus/shifts, error, signal); buttons (slot recall, rediscover, lens nudges – off by default).
Optional features (A/V mute, freeze, 4K enhancement, gamma, frame interpolation, picture numbers, …) are
created only if the projector answers the query during **capability discovery**, which runs the first time
the projector is on (re-run with the *Rediscover capabilities* button). Picture-setting numbers are disabled by default.
Unknown codes show as `Code XX`. `ERR` replies (typical in standby / without signal) never make entities unavailable.

### Verified on an EH-TW9400
Verified against real hardware: `PWR`, `SOURCE`/`SOURCELIST`, `ASPECT`, `CMODE`, `LAMP`, lens queries, `POPLP`,
`PUSHLP`, `MUTE`, `KEY` (menu/up/down/back), and the picture queries/settings `BRIGHT`, `CONTRAST`, `SHARP`,
`DENSITY`, `TINT`, `CTEMP`, `GAMMA` (20-24), `IMGPRESET` (00-05), `DYNRANGE` (00-01), `LUMINANCE` (00-02), `IRIS` (00-02).

Not supported on that model (answer `ERR`): `FREEZE`, `FI`, `HDRMODE`, `RESOL`, `MEMLD`, signal-format queries.
**HDR/SDR cannot be detected over ESC/VP.net** on this model; no sensor is provided for it.
`ERR?` only answers a bare `ERR`, so the error sensor is created only on models where `ERR=xx` works.
`OVSCAN` and `4KENHANCE` can be read but their set commands were rejected during testing.
Names for image presets and dynamic range are generic (`Preset N`, `Mode N`); other models may differ - use
`send_command` to experiment.

## Examples
```yaml
automation:
  - alias: Scope lens for 2.39:1 content
    triggers:
      - trigger: state
        entity_id: sensor.cinema_aspect_ratio   # your own sensor
        to: "2.39"
    actions:
      - action: select.select_option
        target: { entity_id: select.projector_lens_memory }
        data: { option: Scope }
```
Dashboard: a tile card with the *Select options* feature on the lens memory select, or a row of the per-slot buttons.

## Development
```
python -m venv .venv && .venv/bin/pip install pytest-homeassistant-custom-component ruff
.venv/bin/pytest --cov
```
Tests run against a fake ESC/VP.net server (`tests/conftest.py`). CI runs hassfest, HACS validation and pytest.
