# EDMC FlightDeck

An [EDMarketConnector](https://github.com/EDCD/EDMarketConnector) (EDMC) plugin for **Elite Dangerous: Odyssey** that shows a compact, HUD-styled dashboard bar at the top centre of your screen. It covers exploration, exobiology, routes and fuel, stations, missions, and the planet you are on.

![Full dashboard: main bar, planet row, mission row and warnings row](docs/screenshots/bar-full.png)

*All screenshots are rendered from synthetic test data (`tools/render_demo.py`).*

The plugin only **reads** your journal files. It does not need an extra overlay plugin: it draws its own transparent, click-through, always-on-top window.

## Features

Each topic gets its own row. Rows only appear when they are relevant: they slide out from behind the row above and fold back behind it when they are no longer needed. Every tile can be switched off. The bar is designed to be read like the game's own HUD: icons, numbers and colour first, with short labels only where an icon is not enough. Icons and the slanted row edges are drawn anti-aliased, so they stay smooth at any size.

Short labels: `→9.5M` value after mapping · `TOTAL 55M–295M` lowest to highest possible bio value of the whole system · `−14T ✔` fuel needed to reach the destination · `↓1d 0h` / `↑` time to sunset / sunrise · `○10.4d` orbital period · `<500` / `≥500` sample distance against the colony range · `1/3 +95M ≈117M` species done, value in progress, likely value · `≈` in front of a value: an estimate (left out once all species are known) · `CAL?` local time not calibrated yet.

### Main bar (orange)
The system you are in, your route, and everything about your own ship.

![Main bar](docs/screenshots/row-main.png)

| Tile | What it shows |
|---|---|
| **CR · UNSOLD** | Estimated value of exploration and exobiology data you have not sold yet, plus unredeemed vouchers (codex, bounties, combat bonds, data links). This is what you would lose if your ship is destroyed. Next to it the split, stacked: carto, bio and vouchers, each only when it is not zero. Exobiology is exact. Cartographics is a conservative estimate. |
| **System value** | Cartographic value of what you have scanned, plus what it is worth if you map the valuable bodies (`→9.5M`, ELW/WW/AW/terraformables). When EDSM knows more bodies than you scanned, its estimate for the whole system is shown instead: `FSS 3.1M · MAP 14.2M` (scanned only, and with every body mapped). The `FSS`/`MAP` labels only appear for the EDSM estimate; FlightDeck's own estimate uses `→`. Notable bodies follow after a `·` (`ELW`, `WW`, `AW`, `TF`). |
| **Star** | Star class with its colour, and a blue ring if you can scoop it. Below it one small dot per other star you scanned in the system, nearest first: blue if you can scoop it, grey if not. |
| **Bodies** | Ring gauge showing bodies scanned out of bodies found, e.g. `4/6`. It shows `?` for the total until you do a discovery scan (the `HONK!` warning reminds you). Scans from earlier visits are remembered. |
| **First disc** | Number of bodies nobody has discovered before. |
| **Bio** | Biological signals in the system and how many bodies they are on. |
| **Bio total** | Likely value of all bio in the system that you have not finished yet, added up, with the full range from lowest to highest possible below it. Only shown when more than one body is still open (with one, the bio bodies list already says it). |
| **Bio bodies** | The bodies with bio signals, most valuable first: body name, one dot per signal and the likely value (`≈`, see *Accuracy notes*). Finished bodies are dimmed with `✔`. Up to 3 bodies, then `+N`. Use it after an FSS to see where to land. |
| **Route** | Jumps and light years left to the destination of your plotted route. |
| **Boost stars** | Neutron stars (`N`) and white dwarfs (`WD`) on the route ahead; turns blue when the next jump is one. Off by default. |
| **Fuel** | Fuel gauge of your ship and the fuel needed to reach the destination. Consumption is fitted from your own recent jumps with this ship and FSD, plus a 10 % margin. A route leg longer than your jump range from a neutron star or white dwarf counts as a supercharged jump. In the SRV and on foot it keeps showing your ship's tank. |
| **Scoop timer** | While scooping: a countdown until the tank is full, and the scoop rate. |
| **Cargo hold** | Gauge of how full your ship's cargo hold is (`23T /32`): amber from 75 %, red from 90 %. Only shown with cargo on board. |
| **Hull** | Only shown when the hull is damaged. Hull integrity: amber below 80 %, red below 50 %. |

![Scooping at the last scoopable star of a route](docs/screenshots/bar-scoop.png)

### Warnings row (dark grey, only when something needs your attention)
![Warnings row: last chance to scoop](docs/screenshots/row-warnings.png) ![Warnings row: first footfall](docs/screenshots/row-warnings-footfall.png)

Always the bottom row, under the mission row too. It slides out when a warning comes up. The row itself is a neutral dark grey, like a dashboard; the light behind each warning keeps pulsing in the warning's own colour (red, amber or blue) so you do not miss it.

| Tile | What it shows |
|---|---|
| **Scoop / fuel** | `SCOOP · LAST CHANCE`: the next scoopable star on the route is out of range with your current fuel. `SCOOP · LAST STAR` (amber): this is the last scoopable star of the route. `FUEL · NO SCOOP IN RANGE`: you cannot reach a scoopable star. Only while you fly the ship, not when landed, docked, in the SRV or on foot. |
| **Honk** | `HONK! · DISCOVERY SCAN` (amber): you have not done a discovery scan in this system yet. Only while you fly the ship. |
| **No repair** | Docked with a damaged hull at a station that cannot repair. |
| **No refuel** | Docked with fuel to take on at a station without refuel. |
| **First footfall** | `FIRST FOOTFALL!` in blue, on the planet you are at, when nobody has set foot there yet, so exobiology is worth ×5. Bodies with a settlement and planets in populated or colonised systems never show it: the game reports them as not footfalled, but that flag is not reliable there. |

### Station row (purple, while docked or with a station targeted)
![Station row](docs/screenshots/row-station.png)

When you target a station in the current system, the row shows that station before you get there. The station icon then sits inside target-lock corners, and the pad tile shows the largest pad (`PAD M` means no large pad).

![Station row for a targeted station](docs/screenshots/row-station-target.png)

Where the targeted station's data comes from:
1. **Your own last visit.** FlightDeck reads all your journals at startup, so every station you ever docked at is known, as it was at that visit.
2. **EDSM** (explicit setting, on by default), for stations you never visited. The row then says `EDSM`. FlightDeck asks EDSM once per system for the station list. EDSM data comes from other players and can be out of date, for example missing a recently added Vista Genomics. Switch it off in Settings to use game data only; FlightDeck then sends nothing.
   Fleet carriers are matched on their callsign, so a carrier you docked at before is recognised in any system.
3. **Only the name.** Offline and never visited: the row shows the name and `?`, without services.

Cargo value only appears while docked.

| Tile | What it shows |
|---|---|
| **Station** | The icon shows the type: ring = Coriolis/Orbis/Ocellus, spine with modules = outpost, flat deck with tower = fleet carrier, long hull = megaship, rock = asteroid base, frame = construction site, dome on the horizon = Odyssey settlement, crater = surface port, building with mast = surface outpost. Then the station name, your landing pad (or the largest pad, for a target) and the distance from the star. |
| **Sell here** | How much of your unsold data you can sell at this station (Universal Cartographics does not buy data from systems within 20 ly, so that is left out), Red `NO UC` / `NO VISTA` means you carry data that this station cannot buy. |
| **Services** | Universal Cartographics, Vista Genomics, refuel, repair, rearm, shipyard, outfitting, material trader, technology broker, interstellar factors and black market. Services the station has are lit. |
| **Faction** | Controlling faction, allegiance and faction state. The icon shows the allegiance: star = Federation, crown = Empire, linked nodes = Alliance, open ring = Independent, square = other. These are FlightDeck's own symbols, not the game's logos. |
| **Cargo value** | Value of your non-mission cargo at this market, tonnes sellable, and tonnes without demand (`✖`). Appears after you open the commodity market. |

### Planet row (green, near or on a planet)
![Planet row](docs/screenshots/row-planet.png)

Where the planet's data comes from:
1. **Your own scan** (FSS, or the scan when you arrive in a system). This is always used when you have it.
2. **EDSM** (explicit setting, on by default), for a planet you did not scan. In the bubble you rarely scan planets yourself. The first tile then says `EDSM`. FlightDeck asks EDSM once per system for its bodies, when you are near a planet you did not scan. Only the physical data comes from EDSM: gravity, temperature, atmosphere, day and orbit, and materials. First discovery, first footfall and bio signals stay game data only, and EDSM bodies never count towards your system or unsold value. Switch it off in Settings to use game data only.

![Planet row with data from EDSM](docs/screenshots/row-planet-edsm.png)

| Tile | What it shows |
|---|---|
| **Gravity** | Surface gravity (red above 2.5 g) and whether you are landed. |
| **Temperature** | Surface temperature, atmosphere and pressure. |
| **Local time** | Local solar time and time until sunrise or sunset, after a one-time calibration (see below). |
| **Solar day** | Length of a day, calculated from rotation *and* the orbit around the star, plus the orbital period. Tidally locked and retrograde bodies are marked. |
| **Rare materials** | Grade 3 and 4 materials on the body. Off by default. |
| **Species** | Each species on the planet with 3 sample pips. Unknown species show as `????`. |
| **Exobio** | Exobiology value collected so far, the value still in progress and the likely value. Before your first sample: the likely value, with the range from lowest to highest possible below it. |
| **Sample distance** | Distance to your previous sample of the current species against the genus' minimum colony distance, with a compass arrow pointing to that sample. |

### Mission row (blue, only with active missions, below the other rows)
![Mission row](docs/screenshots/row-missions.png)

| Tile | What it shows |
|---|---|
| **Missions** | Active missions out of 20, and the total reward. Red at 20, the most the game allows. |
| **Next expiry** | The next mission to expire, with a countdown. It turns red under 1 hour. |
| **Destinations** | Number of destination systems. It shows `✔ IN SYSTEM` or `✔ HERE` (turn in at this station) when relevant. |
| **Mission cargo** | Mission cargo and passengers. It warns about wanted passengers and illegal cargo. |
| **Active mission** | Details for the mission going to your FSD target, your route destination or your current system. |

### Species prediction
For planets with bio signals, the plugin predicts which species can grow there. It uses atmosphere, temperature, gravity, body type and volcanism. If you have done a DSS, it only uses the genera that the DSS found. The prediction is a value **range** that tells you whether landing is worth it. The rules are approximate.

Vista Genomics pays for every species on every body. The same species on another planet pays the full value again, even in the same system, so FlightDeck counts every body in full. Only the same species twice on one body does not count.

## Installation

1. Install [EDMC](https://github.com/EDCD/EDMarketConnector/releases) 6.1 or later (tested with 6.1.2 on Windows 11).
2. Download `FlightDeck-<version>.zip` from the [latest release](https://github.com/mvkalsbeek/edmc-flightdeck/releases/latest). In EDMC, open **File → Settings → Plugins → Open** and extract the zip there, so you get a `FlightDeck` folder in that plugins folder.
   On Windows this is usually `%LOCALAPPDATA%\EDMarketConnector\plugins\`.
3. Restart EDMC.
4. Run Elite Dangerous in **Borderless** or **Windowed** mode. A topmost window cannot draw over exclusive fullscreen.

By default the bar is only visible while Elite has focus, and it hides on the galaxy and system map.

The overlay needs **Windows**: a transparent, click-through window is a Windows feature. On Linux and macOS the plugin loads, but the bar is drawn in an ordinary opaque window.

## Settings

Open **EDMC → Settings → FlightDeck**:

![Settings](docs/screenshots/settings.png)

* Every tile can be switched on or off.
* **Hardpoints deployed**: `dim` (default) fades the bar while your hardpoints are out, `hide` hides it, `off` does nothing.
* **Light up on change**: when a value changes, a soft light in the row's colour glows up behind its tile and fades out again.
* **Use EDSM** (third-party data, each on by default and recognisable in the bar: `EDSM` in the station and planet rows, `FSS`/`MAP` in the value tile):
  * for **targeted stations** you never docked at;
  * for the **estimated system value**, asked once per system after a jump;
  * for **planets you did not scan**, asked once per system when you are near one.

  Only the system name is sent. Switching one off removes its data from the bar at once; switch all three off to use game data only.
* Position (offset from the top or centre), font size, opacity, and the margin between the rows.
* Colours of the main, station, planet and mission rows. Change them if you recoloured your HUD.
* `panels` layout: the older vertical text panels, as an alternative to the bar.

Settings are stored in `FlightDeck/settings.json`.

### Calibrating local time
The journal contains rotation and orbital periods, but not the planet's current rotation *phase*. To get local time:

1. Land on, or fly low over, the planet.
2. When you see the sun rise, reach its highest point, or set, click **Sunrise**, **Noon** or **Sunset** under *Mark sun* in the EDMC window.

You only need to do this once per planet, because orbits and rotation are deterministic. Calibrations are stored in `calibrations.json`. Sunrise and sunset are approximated as 06:00 and 18:00 local solar time, so expect deviations at high latitudes or on strongly tilted bodies.

## Accuracy notes
* Cartographic values use the community formula and come out a bit lower than what Universal Cartographics actually pays, because system-completion bonuses are not included. Treat them as a lower bound.
* Exobiology base values match Vista Genomics payouts.
* Predicted bio values (≈) are a likely value, not the best case: per genus the median of the species that can grow there. Before a surface scan (DSS) tells which genera are there, one signal counts as Bacterium when it can grow there (it is by far the most common genus) and the others as an average genus. The range below it runs from the cheapest to the most valuable possibility. A species you scanned counts as the only one of its genus; once all species on a body are known the value is exact and loses its `≈`.
* Only journals in your journal folder are known to the plugin. Systems scanned before your oldest journal are not remembered.
* Settlement data packages (the voucher you get for scanning Abandoned Data Logs) are not in the unsold total: the game does not write their value to the journal until you redeem them.

## Development
See [AGENTS.md](AGENTS.md) for the architecture, conventions and how to test.

```bash
python tools/check.py               # tests, convention checks and flake8 in one go
python -m pytest -q                 # or: python tests/test_core.py and python tests/test_conventions.py
python tools/canvas_snapshot.py --base HEAD   # did a change alter what the bar draws? (any OS)
xvfb-run -a -s "-screen 0 1600x1200x24" python3 tools/render_demo.py   # regenerate screenshots
```

## License
Code: [MIT](LICENSE). Fonts: [Orbitron](FlightDeck/fonts/OFL-Orbitron.txt) and [Saira Semi Condensed](FlightDeck/fonts/OFL-Saira.txt), under the SIL Open Font License 1.1.

Elite Dangerous is a trademark of Frontier Developments plc. This project is not affiliated with or endorsed by Frontier Developments.
