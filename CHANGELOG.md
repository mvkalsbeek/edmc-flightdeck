# Changelog

## 1.0.0 (2026-12-12)

First public release.

* HUD-style dashboard bar with one row per topic: main (system, route, fuel), station (while docked), planet and missions.
* Exploration: unsold data and unredeemed vouchers on board, star and scoopability, bodies scanned, first discoveries, system value (right next to the value on board), bio signals, the predicted bio value of the whole system and a list of bio bodies sorted by predicted value.
* Ship status in the main bar (keeps showing your ship, also in the SRV or on foot): cargo hold gauge next to fuel (amber from 75 %, red from 90 %) and hull, with repair/refuel warnings while docked.
* Optional EDSM estimate of the whole system's value (shown as `FSS` and `MAP`).
* Warnings in their own dark grey row at the bottom of the bar, each with a backlight pulsing in its own colour: last chance to scoop, no scoop in range and no discovery scan yet (only while flying the ship), no repair/refuel at this station, and (in blue) first footfall still available.
* Route: jumps and light years left, fuel needed (fitted on your own jumps), last-chance-to-scoop warning, scoop timer, optional neutron/white dwarf counter.
* Exobiology: species prediction per body, sample pips, value in progress, sample distance and compass.
* Planet: gravity, temperature and atmosphere, solar day and orbit, local time after a one-time calibration.
* Station: pad and distance, where to sell your data (UC/Vista Genomics), services, faction, cargo value at this market.
* Own icon per station type (ring station, outpost, fleet carrier, megaship, asteroid base, construction site, settlement, surface port, surface outpost).
* Station row also for a targeted station in the current system, from your own last visit, or EDSM (own setting, marked in the row).
* Missions: next expiry, destinations, mission cargo and passengers, active mission.
* One consistent icon language: 12-unit grid, one stroke weight, outline style.
* Rows slide out from behind the row above, and fold back behind it, instead of popping in and out.
* Smooth (anti-aliased) icons and slanted row edges, rendered by a small built-in rasterizer and cached.
* Compact labels; a tile lights up briefly (backlight fade) when its value changes; dims while hardpoints are deployed in combat.
* Every tile can be switched on or off in EDMC's settings.
* The bar stays centred when it changes width (a tile appearing or disappearing): the window size is set only by FlightDeck and checked again shortly after.
* Development: `python tests/test_core.py` runs every test again (two were skipped) and reports errors as failures; new tests guard the species prediction rules, the fuel model and the 20 ly rule of Universal Cartographics.
* The "no refuel here" warning no longer depends on the hull being known. Which warnings apply, and the amber/red levels of hull and cargo hold, are now decided (and tested) in the game logic instead of the drawing code.
* Development: `tools/check.py` runs every automatic check of the definition of done; `tests/test_conventions.py` checks the rules from AGENTS.md that code can verify (tile registration, one icon per tile, stroke weight, README tile tables, no UI imports in the core, EDSM as the only network call, no private files); `tools/canvas_snapshot.py` shows whether a change alters what the bar draws.
* Development: AGENTS.md reorganised into how to work, rules, decisions (with the reason for each) and reference, and brought up to date; `CLAUDE.md` points Claude-based agents to it.
* Development: GitHub Actions runs `tools/check.py` on every push and pull request (Python 3.11 and 3.13).
* The mission counter moved from the main bar to the start of the mission row, so everything about missions is in one row.
* Fix: vouchers redeemed at an Interstellar Factors no longer leave the broker's cut behind as unredeemed vouchers.
