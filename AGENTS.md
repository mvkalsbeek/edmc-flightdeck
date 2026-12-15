# AGENTS.md — instructions for AI coding agents

This repository is an EDMarketConnector (EDMC) plugin for Elite Dangerous. It draws a HUD-style dashboard over the game: one row per topic (main bar, station, planet, missions, warnings). Read this whole file before you change anything, also when your task looks small: most rules below exist because a small change once broke them.

## How to work here

1. Read **Rules** and **Decisions** first. A decision is not a mistake to fix: change one only when the owner (Melvin) asks for it, and then update its entry in the same commit.
2. Look at how the code around your change already does it, and keep it that way. Clean up what your change makes stale (comments, dead code, docs).
3. Finish with the **Definition of done** at the end of this file. In your report, paste the output of `python tools/check.py` and explain every `WARN` line (done, or why it does not apply).

## Rules (never break these)

1. **Game data first.** Use the journal, Status.json, NavRoute/Market/Cargo json or other 100 % reliable sources. Third-party data (EDSM, Spansh, Inara) only behind its own setting, and always recognisable in the bar.
2. **The only network call is the optional EDSM lookups** (`Plugin.maybe_lookup`), in a worker thread that never touches Tk. Ask once per system, fail quietly. Only the system name is sent: never commander data.
3. **Privacy (this repo is public).** Never commit real journal data: commander names, real system or location history, missions, balances, file paths with user names. Tests and screenshots use `tests/fixtures.py` or other clearly fake data (`Demo Sector AB-C d1-2`). `settings.json`, `calibrations.json` and `*.log` stay git-ignored.
4. **Game logic lives in `exo_core.py`** (no Tk, no EDMC imports, standard library only), with a test for every behaviour. `load.py` only draws what `hud_data()` returns. That includes deciding *whether* something shows (warnings, thresholds): that is logic.
5. **One row per topic.** A new topic becomes a new row, not extra tiles in the main bar. Everything about your own ship (fuel, cargo hold, hull) lives in the main bar.
6. **Every tile has its own icon**, in the icon language below. Exceptions are listed under Decisions and in `SHARED_ICONS`/`WARNING_SUBJECT` in `tests/test_conventions.py`.
7. **Never change a tile's text to draw attention** (the bar would jump in width). A changed value gets a backlight instead (`GLOW_KEYS`).
8. **All user-visible text is English**; overlay labels are UPPERCASE in the small font; credits are written `CR`. Code comments in English.
9. **Python ≥ 3.11, standard library only** (EDMC bundles Python 3.13; plugins cannot pip-install).
10. **Docs move with the code**: README tile tables, screenshots and CHANGELOG are part of every change (see Definition of done).

`tests/test_conventions.py` checks what code can check: rule 2 (URLs), 3 (no private files tracked), 4 (imports), 6, 7 (no clocks in `GLOW_KEYS`), 8 (warning labels) and 10 (README tile tables, open CHANGELOG section). The rest is up to you.

## Decisions (and why)

Settled choices. Do not undo them without being asked; when one changes, change its entry too.
* **EDSM is on by default** (station lookup, system value estimate and planets you did not scan), each behind its own setting. The owner tried off-by-default first (`aca17ed`) and chose on (`fd0c99f`): the data is useful and always marked, so it cannot be mistaken for game data.
* **How EDSM data is marked:** the station row says `EDSM`, and so does the first shown tile of a planet row with EDSM data; the EDSM value estimate is the only `FSS`/`MAP` text. The word EDSM was dropped from the value tile to keep it narrow; FlightDeck's own estimate uses `→`.
* **Warnings row:** neutral dark grey (`WARN_ACCENT`/`WARN_BG`), always the bottom row (`ROW_RANK`), only shown while there is a warning. Each warning's backlight keeps pulsing in its own colour: red = bad (`WARN_TEXT`), amber = heads-up (`CARGO_AMBER`: last scoopable star, `HONK!`), blue = good news (`FOOTFALL_BLUE`: first footfall).
* **First footfall is a warning**, in blue, not a planet-row tile: it is a now-or-never chance.
* **Scoop, fuel and `HONK!` warnings only while you fly the ship** (not landed, docked, in the SRV or on foot): there they cannot be acted on.
* **Icons in the warnings row:** the warning triangle is for warnings only. A warning about another tile shows that tile's icon: `NO REPAIR` the hull wrench, `NO FUEL` the fuel gauge.
* **`i_leaf_q` is shared** by the bio total (`est_best`) and the planet's exobio estimate (`p_exobio`): the same quantity (predicted bio value) for the system and for one planet.
* **Hull tile only when damaged, cargo hold only with cargo on board, bio total only with more than one open bio body**: tiles that would say "nothing to see" stay away.
* **The mission counter is part of the mission row**, not the main bar: everything about missions in one row (owner's decision).
* **Unsold total includes unredeemed vouchers** and shows the carto/bio/voucher split stacked next to it (only the parts that are not zero): it is what you lose when the ship is destroyed.
* **Vouchers without an amount in the journal are left out**, not shown as `+?` or estimated (owner's decision). Settlement data packages from Abandoned Data Logs are one: see Domain notes.

## Layout

```text
FlightDeck/               <- the plugin folder users copy into EDMC's plugins dir
  load.py                  EDMC entry points + Tk rendering (bar and legacy panels) + settings UI
  softraster.py            tiny pure-Python anti-aliasing rasterizer (Tk on Windows draws shapes without AA)
  exo_core.py              all game logic, no Tk: journal/status parsing, values, predictions, route, missions, warnings
  fonts/                   Orbitron + Saira Semi Condensed (OFL 1.1, keep the OFL-*.txt files next to them)
tests/
  fixtures.py              synthetic journal events (made-up systems/missions)
  test_core.py             tests for exo_core
  test_conventions.py      the rules of this file that code can check
tools/
  check.py                 every automatic check of the definition of done, in one command
  canvas_snapshot.py       does a change alter what the bar draws? (any OS, no screenshots)
  render_demo.py           renders docs/screenshots/*.png from the fixtures under Xvfb
docs/screenshots/          README images (generated, synthetic data only)
```

## Architecture

* **`exo_core.ExoState`** is the single source of truth.
  * `journal(entry)` takes journal events. `status(entry, now=None)` takes Status.json contents.
  * `hud_data(state)` returns a plain dict with `system`, `route`, `planet`, `missions`, `station`, `scoop`, `hold`, `ship`, `unsold` and `warnings`. That dict is what the bar renders.
  * `warnings(state, d)` decides which warnings apply (kinds in `WARNINGS`: settings key and severity); `hull_level`/`hold_level` give the amber/red levels.
  * `lines(...)` produces text lines for the legacy `panels` layout and the EDMC main-window summary.
* **`load.py`** contains:
  * The EDMC hooks: `plugin_start3`, `plugin_app`, `journal_entry`, `dashboard_entry`, `plugin_prefs`, `prefs_changed` and `plugin_stop`.
  * The `Plugin` singleton `P`, which owns the Tk `Toplevel` overlay and its canvas.
  * `render_bar()`, which builds a list of *tiles*. Each tile is an icon, a big text and a small label. Rows are separated by `("ROW", palette, kind)` markers (kinds: main, station, planet, missions, warnings). The layout code then:
    1. orders the rows by `ROW_RANK` (main on top, warnings at the bottom) in `_animate_rows`,
    2. centres the rows,
    3. stretches upper rows so that every row fits inside the slanted lower edge of the row above.
  * `WARNING_LOOK`: icon and texts per warning kind.
* On startup the plugin replays **all** journals in the journal folder, read-only. Unsold data since the last sale and scans from earlier visits depend on this. The replay takes about 0.5 s for roughly 16 MB.
* Per-system knowledge is cached in `ExoState.system_cache` when you jump away. The game does not resend `Scan` events on a revisit.
* Overlay window on Windows: `overrideredirect`, `-topmost`, `-transparentcolor`, `-alpha`, plus `WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE` through ctypes, which makes it click-through. Fonts are loaded privately with `AddFontResourceExW(FR_PRIVATE)`.
* In the bar layout the window size comes only from `place_bar` (`pack_propagate(False)`), and `_check_bar` re-applies it ~120 ms later if Windows kept a stale size or position. The log line "bar window was ..., wanted ..." means that check had to fix it. Keep canvas sizes whole pixels (`int(math.ceil(...))`): `place_bar` centres the window from them.

## Conventions

* **Icon language.** All icons follow the same rules, so they read as one set:
  * Box and grid: every icon fits an `ic` x `ic` box (left edge `x`, centred on `cy`) and is drawn on a 12-unit grid with `P(x, gx, gy)` / `pts(...)` (`u = ic / 12`).
  * One stroke weight: `SW` for every line and outline (helpers `ln`, `ring`, `box`, `poly`). Never pass another `width`.
  * Outline style. Solid fill only for amounts (`level`), small dots (`dot`, r <= 1.5u), the warning triangle, the compass needle and the star's class colour.
  * One colour per icon: the tile's state colour (accent, good, amber, warn). Empty or inactive structure uses the row's `faint`/`line`.
  * Straight lines and 45/60 degree angles, square ends, no rounded corners; no text inside icons except `CR`, `!` and `?`.
  * Anti-aliased: icons go through `soft(key, body)`, which records the draw calls, renders them once with `softraster` into a cached `PhotoImage` and reuses it. Put every parameter that changes the picture (colour, quantised fill level, angle) in `key`. Text in icons (`glyph`) stays a canvas text item. The slanted row ends are AA images too (`_slant_image`). The caches are cleared in `build_overlay`, because a `PhotoImage` belongs to one Tk interpreter.
  * Icons that read palette colours inside their draw function must capture the palette when they are created (`P_ = pal`), because `pal` changes per row.
  * Station types each have their own icon (`station_kind` + `i_station(col, target, stype)`); the target variant draws the same icon at 0.62 scale inside target-lock corners.
  * Check new icons on the contact sheet `docs/screenshots/icons.png` (made by `tools/render_demo.py`).
* **Row animation:** rows never pop in or out. `_animate_rows` keeps a row that disappears (its tiles plus that render's `set_cy`) and slides it up behind the row above; new rows slide down. First the slide, then the rows above change width (`slide`/`wfac`). Draw rows bottom-up so each row covers the one behind it. Animation frames come from `_schedule_anim` (16 ms), progress is time-based (`ROW_ANIM_S`).
* **Colours per row** (the four topic colours can be changed in Settings; each row has its own dark background tint):
  * main = orange `#ff7100`
  * station = purple `#c59bff` (while docked, or for a targeted station in this system)
  * planet = green `#4fd46a`
  * missions = blue `#3fb6ff`
  * warnings = fixed grey row, see Decisions. Warning tiles pulse (`pulse=True`, `PULSE_S`) for as long as they are shown.

  Within any row, red `#ff3b30` (palette `warn`) marks a bad value and blue (palette `good`) a good one.
* **Tiles:** icon + number first; the small line is short or empty. A tile whose value changes gets a backlight: the row colour fades in behind it and out again (`glow_level`, `GLOW_KEYS`; leave clocks and timers out of `GLOW_KEYS`). The backlight is a feathered rounded-rectangle light (`softraster.glow_alpha`/`glow_rows`). It is animated by `_glow_tick` (every `GLOW_FRAME_MS`, `GLOW_STEPS` brightness steps), which only swaps the glow image and the icon image of the lit tile: never redraw the whole bar per animation frame. Icons are cached as transparent layers (`softraster.render_layer`) and composited onto a background (`composite`), so an icon on a glow costs well under a millisecond.
* **Every new tile needs:**
  1. a key in `TILES` (label and group) in `load.py`,
  2. a `tile("<key>", ...)` call (or, for a warning, a kind in `exo_core.WARNINGS` and its look in `WARNING_LOOK`),
  3. a default in `TILE_DEFAULTS` if it should start disabled,
  4. a row in the README tile table of its row.
* **EDSM plumbing:** `Plugin.maybe_lookup` starts the lookups (stations, estimated system value, bodies); `tick()` hands the answer to `ExoState.set_online_stations` / `set_edsm_value` / `set_online_bodies`. Keep each switchable in Settings; `prefs_changed` drops a lookup's data when it is switched off.
* **EDSM bodies** (`edsm_bodies`, `ExoState.online_bodies`) are separate `Body` objects that stay `scanned=False`. `hud_data` uses them only for the physical data of a planet you did not scan (`planet["source"] == "edsm"`). Never merge them into `ExoState.bodies`: values, discovery, footfall and bio must stay game data.

## Testing

```bash
python tools/check.py        # tests, convention checks and flake8 in one go
python -m pytest -q          # or: python tests/test_core.py and python tests/test_conventions.py
```

* Add a test in `tests/test_core.py` for every behaviour change in `exo_core.py`. Build the events you need in `fixtures.py`. Keep the `__main__` block the last thing in a test file.
* `python tools/canvas_snapshot.py --base HEAD` compares everything the bar draws in the demo scenarios with a git revision. Use it to show that a refactor changes nothing visible; it works on Windows and never reads your journals.
* To make screenshots, run `xvfb-run -a -s "-screen 0 1600x1200x24" python3 tools/render_demo.py` (Linux or WSL). It needs `python3-tk`, ImageMagick and the fonts installed in `~/.fonts`. Then look at the PNGs in `docs/screenshots/`.
* To test against a real journal locally, point `exo_core.replay_file()` at your own files. Do not copy them into the repo.

## Definition of done (every change)

Do all of these before you call a change finished:

1. `python tools/check.py` passes (tests, conventions, flake8). Add a test for new logic in `exo_core.py`.
2. Update `README.md` in the same change: the tile table of the affected row, the short-label legend, and the settings list when settings change. Every row keeps a screenshot followed by its tile table.
3. Regenerate the screenshots with `tools/render_demo.py` when anything visible changes (bars, rows, icon sheet and the settings page), and look at them. If you cannot run it, say so in your report, together with the output of `tools/canvas_snapshot.py`. Extend `tests/fixtures.py` (synthetic data only) if a new tile does not show up in the demo.
4. Add a line to `CHANGELOG.md` under an "Unreleased" heading (or the version being prepared).
5. Update this file when you change a rule, a decision or anything it describes.
6. Commit and push to `main`.

## Releasing

1. Bump `VERSION` in `load.py` (strict semver, no `v`), give the CHANGELOG section its version and date, commit and push. CI must be green.
2. Build the zip from that commit: `git archive --format=zip --prefix=FlightDeck/ --add-file=LICENSE --prefix= -o dist/FlightDeck-X.Y.Z.zip HEAD FlightDeck`. The MIT licence must be inside the zip. The zip holds the commit id, so the same commit always gives the same SHA256 and any new commit a new zip.
3. Upload the zip to VirusTotal; its link is `https://www.virustotal.com/gui/file/<sha256>`. Install the zip in EDMC and try it.
4. Tag the commit `vX.Y.Z` and publish a GitHub release with the zip attached (`gh release create`).
5. Update `plugins/FlightDeck.json` in [EDCD/EDMC-Plugin-Registry](https://github.com/EDCD/EDMC-Plugin-Registry) with a PR (one file per PR, see its `docs/CONTRIBUTING.md`): `pluginVer`, `pluginZip`, `pluginHash`, `pluginVT`, `pluginLastUpdate` and `pluginLastTestedEDMC`. Its standards (`docs/STANDARDS.md`) apply to every release. Every release needs this PR: EDMC does not pick up new versions from our repo.
   * The PR changes only `plugins/FlightDeck.json`, never `master_plugin_list.json` (the registry regenerates it after the merge).
   * It is merged automatically, without a reviewer, when all its checks pass (zip downloads, SHA256 matches `pluginHash`, VirusTotal clean, `pluginVT` points at the same hash), `pluginVer` is higher than the listed one, `pluginZip` is attached to a release of this repo, the PR is opened by the repo owner or a GitHub user in `pluginAuthors`, and `pluginName`, `pluginDirName`, `pluginMainLink`, `pluginAuthors` and `pluginLicense` are unchanged. The PR's "Auto-merge eligibility" check lists any condition that fails. Changing one of those five fields on purpose means a manual review.
   * Keep `autoUpdateEnabled` and `autoInstallEnabled` at `false` until the registry says EDMC supports them. EDMC's future auto-update compares the plugin's `VERSION` with `pluginVer`, which is why `VERSION` must stay strict semver.

## Domain notes

* Journal reference: the Frontier "Player Journal" manual. Relevant events:
  * Exploration: `Scan`, `FSSDiscoveryScan`, `FSSAllBodiesFound`, `FSSBodySignals`, `SAASignalsFound`, `SAAScanComplete`, `ScanBaryCentre`, `ScanOrganic`
  * Sales and death: `SellOrganicData`, `MultiSellExplorationData`, `Died`
  * Travel and route: `NavRoute` (the route itself is in `NavRoute.json`), `FSDJump`, `Loadout`
  * Missions: `Mission*`, `Missions`, `Cargo`
* Status.json flag bits in use (position comes from the `Latitude`/`Longitude` keys):
  * `Flags` bit 1: landed
  * `Flags` bit 4: supercruise; bit 6: hardpoints deployed; bit 27: analysis mode (combat dimming in `load.py`)
  * `Flags` bit 11: scooping fuel
  * `Flags` bit 26: in SRV
  * `Flags2` bit 0: on foot
  * `GuiFocus`: hide the bar on the galaxy and system map
* Fuel per jump (`fuel_model`) is `c · d^p`, fitted on your own unboosted `FSDJump`s made with the current ship and FSD: a `Loadout` with another `ShipID`, FSD module or `MaxJumpRange` (beyond `JUMP_RANGE_TOL`) starts the jump history over. A route leg from a neutron star or white dwarf that is longer than `MaxJumpRange` counts as a supercharged jump of `d / fsd_boost(...)`.
* Vouchers (`_voucher_event`): the amount comes from `Bounty`, `FactionKillBond`/`CapShipBond`, `CodexEntry` (`VoucherAmount`) and `DatalinkVoucher`. A settlement data package (scanning Abandoned Data Logs: `DataScanned` with `$Datascan_AbandonedDataLog;`) logs no amount, so it is not counted. **Open check:** its amount should show up in `RedeemVoucher` when it is redeemed, probably with `Type` `settlement`; confirm that against a real redemption. `_VOUCHER_TYPES` maps `settlement`, `scannable` and `trade` all to `data`, so redeeming a settlement package (never added) may also clear an unredeemed `DatalinkVoucher`. Give `settlement` its own kind once a real redemption confirms that.
* Exobiology: species values are in `SPECIES_VALUE`, minimum colony distances in `GENUS_RANGE_M`. The ×5 first-footfall bonus applies when the body's `WasFootfalled` was false, and stays when you make that first footfall yourself (`own_footfall`). `WasFootfalled: false` is not trusted on bodies with a settlement (`ApproachSettlement`, `footfall_taken`) nor anywhere in a populated or colonised system (`Population` > 0, `ExoState.populated`).
* Species prediction rules (`SPECIES_RULES`) are approximate. If you tighten them, keep `test_predict_species_keeps_known_valid_species` green and add the case you know to it.
* Solar day: `1/(1/P − 1/T)`, where `P` is the sidereal rotation and `T` is the orbital period, around the star, of the branch the body sits in. That can be a barycentre's period from `ScanBaryCentre`. Local time requires a user calibration, because the journal has no rotation phase.
