# Changelog

## Unreleased

* Fix: no more first footfall warning (or ×5 exobio estimate) in populated or colonised systems. The game marks planets there as never visited even when they have settlements, and the journal only says which planet has a settlement once you approach one.
* Unsold total: the carto/bio split next to it leaves out a part that is zero (no more `0 BIO`), as it already did for vouchers.
* Planet row for planets you did not scan, with data from EDSM (gravity, temperature, atmosphere, day and orbit, materials). It is marked `EDSM` and has its own setting, on by default. Useful in the bubble, where you rarely scan planets yourself. First discovery, first footfall and bio stay game data only.
* Switching an EDSM setting off now removes its data from the bar at once, without a restart.
* Fix: false `NO SCOOP IN RANGE` and too high fuel estimates after a new FSD, engineering or another ship. The fuel model now only uses jumps made with the current ship and FSD (it starts over when the ship, FSD or maximum jump range changes), and a route leg longer than your jump range from a neutron star or white dwarf counts as a supercharged jump (distance ÷ 4 or ÷ 1.5).
* Star tile: one small dot per other star you scanned in the system, nearest first; blue if you can scoop it, grey if not.
* Bio predictions show a likely value instead of the best case. The bio bodies list showed the highest possible value (for example 172M for a planet that paid 41M), which made the first footfall bonus look missing. Now: per genus the median of the species that can grow there, and before a surface scan one signal counts as Bacterium (the most common genus) and the others as an average genus. The bio total and the planet's exobio tile show the likely value with the full range below it; the green "valuable" colour follows the likely value.
* Estimated bio values carry a `≈` everywhere, also in the bio bodies list; it disappears once the value is exact. The prediction now uses the species you already scanned on a body instead of every species of that genus.

## 1.0.0 (2026-12-13)

First public release.

* HUD-style dashboard bar at the top of the screen, one row per topic: main bar (system, route and your ship), station, planet, missions and warnings. Rows slide out from behind the row above and fold back behind it.
* Main bar, exploration: value of the exploration and exobiology data you have not sold yet plus unredeemed vouchers, system value (and its value after mapping), star class and scoopability, bodies scanned, first discoveries, bio signals, the predicted bio value of the whole system and a list of bio bodies sorted by predicted value.
* Main bar, route and ship: jumps and light years left, fuel needed (fitted on your own jumps), scoop timer, optional neutron/white dwarf counter, cargo hold gauge (amber from 75 %, red from 90 %) and hull (only when damaged). Fuel and cargo keep showing your ship while you are in the SRV or on foot.
* Warnings row (dark grey, at the bottom, only when needed), each warning with a backlight pulsing in its own colour: last chance to scoop, last scoopable star, no scoop in range and no discovery scan yet (only while you fly the ship), no repair or refuel at this station, and first footfall still available (blue).
* Station row, while docked or for a targeted station in this system (from your own last visit, or EDSM): own icon per station type, pad and distance, where to sell your data (Universal Cartographics and Vista Genomics, minding the 20 ly rule of UC), services, faction, cargo value at this market.
* Planet row: gravity, temperature and atmosphere, solar day and orbit, local time after a one-time calibration, rare materials (optional), species with sample pips, exobiology value and estimate, sample distance with a compass to your previous sample.
* Mission row: active missions out of 20 and the total reward, next expiry, destinations, mission cargo and passengers, the active mission.
* Optional EDSM lookups, each behind its own setting and always marked in the bar: stations you never docked at, and the estimated value of the whole system (`FSS`/`MAP`). Only the system name is sent.
* One consistent, anti-aliased icon language. A tile lights up briefly when its value changes; the bar dims while hardpoints are deployed and stays centred when it changes width.
* Every tile can be switched on or off in EDMC's settings.

### Development

* `tools/check.py` runs every automatic check: tests, `tests/test_conventions.py` (the rules from AGENTS.md that code can verify) and flake8. GitHub Actions runs it on every push and pull request (Python 3.11 and 3.13).
* `tools/canvas_snapshot.py` shows whether a change alters what the bar draws; `tools/render_demo.py` renders the README screenshots from synthetic data.
