# AGENTS.md — instructions for AI coding agents

This repository is an EDMarketConnector (EDMC) plugin for Elite Dangerous. It draws a HUD-style dashboard over the game: one bar per topic (system/route, station, planet, missions). New topics should become a new row, not extra tiles in the main bar. Everything about your own ship (fuel, cargo hold, hull) lives in the main bar (Melvin's wish: one clear purpose per row). Read this file before you change anything.

## Layout
```
FlightDeck/               <- the plugin folder users copy into EDMC's plugins dir
  load.py                  EDMC entry points + Tk rendering (bar and legacy panels) + settings UI
  softraster.py            tiny pure-Python anti-aliasing rasterizer (Tk on Windows draws shapes without AA)
  exo_core.py              all game logic, no Tk: journal/status parsing, values, predictions, route, missions
  fonts/                   Orbitron + Saira Semi Condensed (OFL 1.1, keep the OFL-*.txt files next to them)
tests/
  fixtures.py              synthetic journal events (made-up systems/missions)
  test_core.py             tests for exo_core (pytest or plain `python tests/test_core.py`)
tools/render_demo.py       renders docs/screenshots/*.png from the fixtures under Xvfb
docs/screenshots/          README images (generated, synthetic data only)
```

## Architecture
* **`exo_core.ExoState`** is the single source of truth.
  * `journal(entry)` takes journal events. `status(entry, now=None)` takes Status.json contents.
  * `hud_data(state)` returns a plain dict with `system`, `route`, `planet`, `missions`, `scoop` and `unsold`. That dict is what the bar renders.
  * `lines(...)` produces text lines for the legacy `panels` layout and the EDMC main-window summary.
* **`load.py`** contains:
  * The EDMC hooks: `plugin_start3`, `plugin_app`, `journal_entry`, `dashboard_entry`, `plugin_prefs`, `prefs_changed` and `plugin_stop`.
  * The `Plugin` singleton `P`, which owns the Tk `Toplevel` overlay and its canvas.
  * `render_bar()`, which builds a list of *tiles*. Each tile is an icon, a big text and a small label. Rows are separated by `("ROW", palette[, kind])` markers. The layout code then:
    1. centres the rows,
    2. keeps the main bar on top and moves the mission row to the bottom (rows carry a kind: main, station, planet, missions),
    3. stretches upper rows so that every row fits inside the slanted lower edge of the row above.
* On startup the plugin replays **all** journals in the journal folder, read-only. Unsold data since the last sale and scans from earlier visits depend on this. The replay takes about 0.5 s for roughly 16 MB.
* Per-system knowledge is cached in `ExoState.system_cache` when you jump away. The game does not resend `Scan` events on a revisit.
* Overlay window on Windows: `overrideredirect`, `-topmost`, `-transparentcolor`, `-alpha`, plus `WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE` through ctypes, which makes it click-through. Fonts are loaded privately with `AddFontResourceExW(FR_PRIVATE)`.

## Conventions
* **All user-visible text is English.** That covers overlay labels, settings and the EDMC panel. Overlay labels are UPPERCASE in the small font, and credits are written as `CR`.
* **Icon language.** All icons follow the same rules, so they read as one set:
  * Box and grid: every icon fits an `ic` x `ic` box (left edge `x`, centred on `cy`) and is drawn on a 12-unit grid with `P(x, gx, gy)` / `pts(...)` (`u = ic / 12`).
  * One stroke weight: `SW` for every line and outline (helpers `ln`, `ring`, `box`, `poly`). Never pass another `width`.
  * Outline style. Solid fill only for amounts (`level`), small dots (`dot`, r <= 1.5u), the warning triangle, the compass needle and the star's class colour.
  * One colour per icon: the tile's state colour (accent, good, amber, warn). Empty or inactive structure uses the row's `faint`/`line`.
  * Straight lines and 45/60 degree angles, square ends, no rounded corners; no text inside icons except `CR`, `!` and `?`.
  * Anti-aliased: icons go through `soft(key, body)`, which records the draw calls, renders them once with `softraster` into a cached `PhotoImage` and reuses it. Put every parameter that changes the picture (colour, quantised fill level, angle) in `key`. Text in icons (`glyph`) stays a canvas text item. The slanted row ends are AA images too (`_slant_image`). The caches are cleared in `build_overlay`, because a `PhotoImage` belongs to one Tk interpreter.
  * Row animation: rows never pop in or out. `_animate_rows` keeps a row that disappears (its tiles plus that render's `set_cy`) and slides it up behind the row above; new rows slide down. First the slide, then the rows above change width (`slide`/`wfac`). Draw rows bottom-up so each row covers the one behind it. Animation frames come from `_schedule_anim` (16 ms), progress is time-based (`ROW_ANIM_S`).
* Keep canvas sizes whole pixels (`int(math.ceil(...))`): `place_bar` centres the window from them.
* In the bar layout the window size comes only from `place_bar` (`pack_propagate(False)`), and `_check_bar` re-applies it ~120 ms later if Windows kept a stale size or position. The log line "bar window was ..., wanted ..." means that check had to fix it.
  * Check new icons on the contact sheet `docs/screenshots/icons.png` (made by `tools/render_demo.py`).
* Station types each have their own icon (`station_kind` + `i_station(col, target, stype)`); the target variant draws the same icon at 0.62 scale inside target-lock corners.
* **Every tile has its own icon.** Icons are drawn with the helpers in `render_bar` (`i_*` functions). Do not reuse an icon for a different element. The red warning triangle is the only icon shared, and only by warnings. Icons that read palette colours inside their draw function must capture the palette when they are created (`P_ = pal`), because `pal` changes per row.
* Colours per row:
  * main = orange `#ff7100`
  * station = purple `#c59bff` (while docked, or for a targeted station in this system)
  * warnings = dark grey row (`WARN_ACCENT`/`WARN_BG`), always the bottom row (`ROW_RANK`); every entry glows in its own text colour (red, amber last star, blue first footfall), only while there is a warning. Which warnings apply is decided in `exo_core.warnings()` (listed in `exo_core.WARNINGS`, tested); `render_bar` only draws them with `WARNING_LOOK`. Tiles there pulse (`pulse=True`, `PULSE_S`) for as long as they are shown
  * planet = green `#4fd46a`
  * missions = blue `#3fb6ff`

  All four can be changed in Settings. Red `#ff3b30` means a warning. Each row has its own dark background tint.
* Keep tiles compact: icon + number first; the small line is short or empty. Never change a tile's text to draw attention (it makes the bar jump in width). A tile whose value changes gets a backlight instead: the row colour fades in behind it and out again (`glow_level`, `GLOW_KEYS`; leave clocks and timers out of `GLOW_KEYS`). The backlight is a feathered rounded-rectangle light (`softraster.glow_alpha`/`glow_rows`). It is animated by `_glow_tick` (every `GLOW_FRAME_MS`, `GLOW_STEPS` brightness steps), which only swaps the glow image and the icon image of the lit tile: never redraw the whole bar per animation frame. Icons are cached as transparent layers (`softraster.render_layer`) and composited onto a background (`composite`), so an icon on a glow costs well under a millisecond.
* Every new tile needs:
  1. a key in `TILES` (label and group) in `load.py`,
  2. a `tile("<key>", ...)` call,
  3. a default in `TILE_DEFAULTS` if it should start disabled.
* **Data sources (Melvin's rule):** use game data (journal, Status.json, NavRoute/Market/Cargo json) or 100% reliable sources. Third-party data (EDSM, Spansh, Inara) only behind its own explicit setting, and always recognisable in the bar (station row says `EDSM`; the EDSM value estimate is the only `FSS`/`MAP` text — Melvin dropped the word EDSM there to keep the tile narrow).
* Network: the only online call is the optional EDSM lookups (`Plugin.maybe_lookup`: stations, estimated system value), in a worker thread that never touches Tk; `tick()` hands the answer to `ExoState.set_online_stations`. Ask once per system, fail quietly, and keep it switchable in Settings. Never send commander data.
* Keep `exo_core.py` free of Tk and EDMC imports, so that it stays testable on any OS.
* Python ≥ 3.11. EDMC 6 bundles Python 3.13. Use the standard library only, because EDMC plugins cannot pip-install.
* New code comments in English. Older comments are partly in Dutch.

## Privacy rules (this repo is public)
* **Never commit real journal data.** That includes commander names, real system or location history, missions, balances and file paths with user names.
* Tests and screenshots must use `tests/fixtures.py` or other synthetic data. Use clearly fake names such as `Demo Sector AB-C d1-2`.
* `settings.json`, `calibrations.json` and `*.log` are git-ignored. Keep it that way.

## Testing
```bash
python -m pytest -q          # or: python tests/test_core.py
```
* Add a test in `tests/test_core.py` for every behaviour change in `exo_core.py`. Build the events you need in `fixtures.py`.
* To check rendering, run `xvfb-run -a -s "-screen 0 1600x1200x24" python3 tools/render_demo.py`. It needs `python3-tk`, ImageMagick and the fonts installed in `~/.fonts`. Then look at the PNGs in `docs/screenshots/`.
* To test against a real journal locally, point `exo_core.replay_file()` at your own files. Do not copy them into the repo.

## Definition of done (every change)
Do all of these before you call a change finished:

1. Run the tests (`python tests/test_core.py`) and `python -m flake8`. Both must be clean. Add a test for new logic in `exo_core.py`.
2. Update `README.md` in the same change: the tile table of the affected row, the short-label legend, and the settings list when settings change. Every row keeps a screenshot followed by its tile table.
3. Regenerate the screenshots with `tools/render_demo.py` when anything visible changes (bars, rows, icon sheet and the settings page), and look at them. Extend `tests/fixtures.py` (synthetic data only) if a new tile does not show up in the demo.
4. Add a line to `CHANGELOG.md` under an "Unreleased" heading (or the version being prepared).
5. Commit and push to `main`. When preparing a release, bump `VERSION` in `load.py` (semver), build the zip with `git archive --format=zip -o FlightDeck-X.Y.Z.zip HEAD FlightDeck`, and update `pluginVer`, `pluginHash`, `pluginVT` and `pluginLastUpdate` in the registry entry.

## Domain notes
* Journal reference: the Frontier "Player Journal" manual. Relevant events:
  * Exploration: `Scan`, `FSSDiscoveryScan`, `FSSAllBodiesFound`, `FSSBodySignals`, `SAASignalsFound`, `SAAScanComplete`, `ScanBaryCentre`, `ScanOrganic`
  * Sales and death: `SellOrganicData`, `MultiSellExplorationData`, `Died`
  * Travel and route: `NavRoute` (the route itself is in `NavRoute.json`), `FSDJump`, `Loadout`
  * Missions: `Mission*`, `Missions`, `Cargo`
* Status.json flag bits in use:
  * `Flags` bit 1: landed
  * `Flags` bit 11: scooping fuel
  * `Flags` bit 21: has lat/long
  * `Flags` bit 26: in SRV
  * `Flags2` bit 0: on foot
* Exobiology: species values are in `SPECIES_VALUE`, minimum colony distances in `GENUS_RANGE_M`, and the ×5 first-footfall bonus is applied when the body's `WasFootfalled` is false.
* Species prediction rules (`SPECIES_RULES`) are approximate. If you tighten them, keep the tests green and do not drop known-valid species.
* Solar day: `1/(1/P − 1/T)`, where `P` is the sidereal rotation and `T` is the orbital period, around the star, of the branch the body sits in. That can be a barycentre's period from `ScanBaryCentre`. Local time requires a user calibration, because the journal has no rotation phase.
