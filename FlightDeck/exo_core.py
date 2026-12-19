"""FlightDeck - core logic (no Tk, testable on its own).

Tracks what has been scanned, mapped and sampled in the current system and
on the current planet, and turns that into overlay data.
"""
from __future__ import annotations

import math
import re
import statistics

# ---------------------------------------------------------------------------
# Exobiology: base value (Vista Genomics) and minimum distance between samples
# ---------------------------------------------------------------------------
SPECIES_VALUE = {
    "Aleoida Arcus": 7252500, "Aleoida Coronamus": 6284600, "Aleoida Gravis": 12934900,
    "Aleoida Laminiae": 3385200, "Aleoida Spica": 3385200,
    "Amphora Plant": 1628800, "Bark Mound": 1471900, "Crystalline Shards": 1628800,
    "Bacterium Acies": 1000000, "Bacterium Alcyoneum": 1658500, "Bacterium Aurasus": 1000000,
    "Bacterium Bullaris": 1152500, "Bacterium Cerbrus": 1689800, "Bacterium Informem": 8418000,
    "Bacterium Nebulus": 5289900, "Bacterium Omentum": 4638900, "Bacterium Scopulum": 4934500,
    "Bacterium Tela": 1949000, "Bacterium Verrata": 3897000, "Bacterium Vesicula": 1000000,
    "Bacterium Volu": 7774700,
    "Cactoida Cortexum": 3667600, "Cactoida Lapis": 2483600, "Cactoida Peperatis": 2483600,
    "Cactoida Pullulanta": 3667600, "Cactoida Vermis": 16202800,
    "Clypeus Lacrimam": 8418000, "Clypeus Margaritus": 11873200, "Clypeus Speculumi": 16202800,
    "Concha Aureolas": 7774700, "Concha Biconcavis": 16777600, "Concha Labiata": 2352400,
    "Concha Renibus": 4572400,
    "Electricae Pluma": 6284600, "Electricae Radialem": 6284600,
    "Fonticulua Campestris": 1000000, "Fonticulua Digitos": 1804100, "Fonticulua Fluctus": 20000000,
    "Fonticulua Lapida": 3111000, "Fonticulua Segmentatus": 19010800, "Fonticulua Upupam": 5727600,
    "Frutexa Acus": 7774700, "Frutexa Collum": 1639800, "Frutexa Fera": 1632500,
    "Frutexa Flabellum": 1808900, "Frutexa Flammasis": 10326000, "Frutexa Metallicum": 1632500,
    "Frutexa Sponsae": 5988000,
    "Fumerola Aquatis": 6284600, "Fumerola Carbosis": 6284600, "Fumerola Extremus": 16202800,
    "Fumerola Nitris": 7500900,
    "Fungoida Bullarum": 3703200, "Fungoida Gelata": 3330300, "Fungoida Setisis": 1670100,
    "Fungoida Stabitis": 2680300,
    "Osseus Cornibus": 1483000, "Osseus Discus": 12934900, "Osseus Fractus": 4027800,
    "Osseus Pellebantus": 9739000, "Osseus Pumice": 3156300, "Osseus Spiralis": 2404700,
    "Recepta Conditivus": 14313700, "Recepta Deltahedronix": 16202800, "Recepta Umbrux": 12934900,
    "Stratum Araneamus": 2448900, "Stratum Cucumisis": 16202800, "Stratum Excutitus": 2448900,
    "Stratum Frigus": 2637500, "Stratum Laminamus": 2788300, "Stratum Limaxus": 1362000,
    "Stratum Paleas": 1362000, "Stratum Tectonicas": 19010800,
    "Tubus Cavas": 11873200, "Tubus Compagibus": 7774700, "Tubus Conifer": 2415500,
    "Tubus Rosarium": 2637500, "Tubus Sororibus": 5727600,
    "Tussock Albata": 3252500, "Tussock Capillum": 7025800, "Tussock Caputus": 3472400,
    "Tussock Catena": 1766600, "Tussock Cultro": 1766600, "Tussock Divisa": 1766600,
    "Tussock Ignis": 1849000, "Tussock Pennata": 5853800, "Tussock Pennatis": 1000000,
    "Tussock Propagito": 1000000, "Tussock Serrati": 4447100, "Tussock Stigmasis": 19010800,
    "Tussock Triticum": 7774700, "Tussock Ventusa": 3277700, "Tussock Virgam": 14313700,
}
GENUS_FALLBACK_VALUE = {  # when the species is not (yet) known
    "Brain Tree": 1593700, "Anemone": 1499900, "Sinuous Tubers": 1514500,
}
GENUS_RANGE_M = {
    "Aleoida": 150, "Bacterium": 500, "Cactoida": 300, "Clypeus": 150, "Concha": 150,
    "Electricae": 1000, "Fonticulua": 500, "Frutexa": 150, "Fumerola": 100, "Fungoida": 300,
    "Osseus": 800, "Recepta": 150, "Stratum": 500, "Tubus": 800, "Tussock": 200,
    "Brain Tree": 100, "Anemone": 100, "Bark Mound": 100, "Amphora Plant": 100,
    "Sinuous Tubers": 100, "Crystalline Shards": 100,
}
FIRST_FOOTFALL_MULT = 5


def species_value(species: str, genus: str = "") -> int:
    if species in SPECIES_VALUE:
        return SPECIES_VALUE[species]
    for key, val in GENUS_FALLBACK_VALUE.items():
        if key.lower() in (species + " " + genus).lower():
            return val
    return 0


def genus_range(genus: str, species: str = "") -> int:
    for key, val in GENUS_RANGE_M.items():
        if key.lower() in (genus + " " + species).lower():
            return val
    return 0


# ---------------------------------------------------------------------------
# Cartographic value (MattG's formula / Frontier forums, Odyssey)
# ---------------------------------------------------------------------------
def _planet_k(cls: str, terraformable: bool) -> int:
    if cls == "Metal rich body":
        return 21790
    if cls == "Ammonia world":
        return 96932
    if cls == "Sudarsky class I gas giant":
        return 1656
    if cls in ("High metal content body", "Sudarsky class II gas giant"):
        return 9654 + (100677 if terraformable else 0)
    if cls in ("Earthlike body", "Water world"):
        return 64831 + (116295 if (terraformable or cls == "Earthlike body") else 0)
    return 300 + (93328 if terraformable else 0)


def planet_value(cls, mass, terraformable, first_disc, mapped=False, first_map=False, efficient=False):
    k = _planet_k(cls, terraformable)
    q = 0.56591828
    mult = 1.0
    if mapped:
        if first_disc and first_map:
            mult = 3.699622554
        elif first_map:
            mult = 8.0956
        else:
            mult = 10.0 / 3.0
        if efficient:
            mult *= 1.25
    value = max(500.0, (k + k * q * (mass or 0) ** 0.2) * mult)
    if mapped:
        value += max(value * 0.3, 555)
    if first_disc:
        value *= 2.6
    return int(round(value))


def star_value(star_type: str, mass, first_disc):
    st = (star_type or "")
    if st in ("N", "H") or st.startswith("SupermassiveBlackHole"):
        k = 22628
    elif st.startswith("D"):
        k = 14057
    else:
        k = 1200
    v = k + (mass or 0) * k / 66.25
    if first_disc:
        v *= 2.6
    return int(round(v))


SHORT_CLASS = {
    "Earthlike body": "ELW", "Water world": "WW", "Ammonia world": "AW",
    "High metal content body": "HMC", "Metal rich body": "MR", "Rocky body": "rocky",
    "Icy body": "icy", "Rocky ice body": "rocky-ice",
    "Sudarsky class I gas giant": "GG I", "Sudarsky class II gas giant": "GG II",
    "Sudarsky class III gas giant": "GG III", "Sudarsky class IV gas giant": "GG IV",
    "Sudarsky class V gas giant": "GG V", "Gas giant with water based life": "GG water-life",
    "Gas giant with ammonia based life": "GG NH3-life", "Helium rich gas giant": "GG He-rich",
    "Water giant": "water giant",
}


def is_scoopable(star_class: str) -> bool:
    return bool(re.match(r"^[OBAFGKM](\d|_|$)", star_class or ""))


def fsd_boost(star_class: str) -> float:
    """Jump range factor of an FSD supercharge from this star: 4 (neutron), 1.5 (white dwarf), else 1."""
    sc = str(star_class or "")
    return 4.0 if sc == "N" else (1.5 if sc.startswith("D") else 1.0)


JUMP_RANGE_TOL = 0.01   # MaxJumpRange change (fraction) that starts a new jump history for the fuel model


def load_json(path: str):
    """Read a companion JSON file (Market.json etc.), or None."""
    import json
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


STATION_TYPES = {
    "coriolis": "CORIOLIS", "orbis": "ORBIS", "ocellus": "OCELLUS", "outpost": "OUTPOST",
    "asteroidbase": "ASTEROID BASE", "megaship": "MEGASHIP", "fleetcarrier": "FLEET CARRIER",
    "craterport": "SURFACE PORT", "crateroutpost": "SURFACE OUTPOST", "onfootsettlement": "SETTLEMENT",
    "surfacestation": "SURFACE PORT", "bernal": "OCELLUS", "dodec": "DODEC",
    "spacestationdock": "STATION", "planetaryconstructiondepot": "CONSTRUCTION",
    "spaceconstructiondepot": "CONSTRUCTION",
}


def station_type_label(t: str) -> str:
    return STATION_TYPES.get((t or "").lower(), (t or "STATION").upper())


# FSSSignalDiscovered SignalType -> journal StationType
SIGNAL_STATION_TYPES = {
    "stationcoriolis": "Coriolis", "stationoneilorbis": "Orbis", "stationbernalsphere": "Bernal",
    "stationoneilcylinder": "Ocellus", "outpost": "Outpost", "stationasteroid": "AsteroidBase",
    "stationmegaship": "MegaShip", "megaship": "MegaShip", "fleetcarrier": "FleetCarrier",
    "stationdodec": "Dodec",
}

# EDSM station type -> journal StationType
EDSM_STATION_TYPES = {
    "coriolis starport": "Coriolis", "orbis starport": "Orbis", "ocellus starport": "Ocellus",
    "dodec starport": "Dodec", "outpost": "Outpost", "planetary port": "CraterPort",
    "planetary outpost": "CraterOutpost", "asteroid base": "AsteroidBase", "mega ship": "MegaShip",
    "fleet carrier": "FleetCarrier", "odyssey settlement": "OnFootSettlement",
    "space construction depot": "SpaceConstructionDepot",
    "planetary construction depot": "PlanetaryConstructionDepot",
}

# EDSM "otherServices" names (lower case, matched as substrings) -> journal StationServices
EDSM_SERVICES = (
    ("universal cartographics", "exploration"), ("vista genomics", "vistagenomics"),
    ("refuel", "refuel"), ("repair", "repair"), ("restock", "rearm"), ("rearm", "rearm"),
    ("material trader", "materialtrader"), ("technology broker", "techbroker"),
    ("interstellar factors", "facilitator"), ("black market", "blackmarket"),
)

# biggest landing pad per station type, when the pad counts are unknown
_NO_LARGE_PAD = {"outpost", "crateroutpost"}


_CALLSIGN = re.compile(r"\b([A-Z0-9]{3}-[A-Z0-9]{3})$", re.I)


def max_pad(st: dict) -> str | None:
    """Largest landing pad of a station: 'L', 'M', 'S' or None when unknown."""
    pads = st.get("pads") or {}
    if pads:
        for k, letter in (("Large", "L"), ("Medium", "M"), ("Small", "S")):
            if pads.get(k):
                return letter
        return None
    t = (st.get("type") or "").lower()
    if not t:
        return None
    if t in _NO_LARGE_PAD:
        return "M"
    return "L"


UC_MIN_DIST_LY = 20.0   # Universal Cartographics does not buy data from systems closer than this


def edsm_value(data) -> dict | None:
    """EDSM's estimated system value: {"fss": scanned only, "map": with all bodies mapped}."""
    if not isinstance(data, dict):
        return None
    out = {}
    for k, key in (("estimatedValue", "fss"), ("estimatedValueMapped", "map")):
        v = data.get(k)
        out[key] = int(v) if isinstance(v, (int, float)) and v > 0 else 0
    if not out["fss"] and not out["map"]:
        return None
    out["map"] = max(out["map"], out["fss"])
    return out


def edsm_stations(data) -> dict:
    """Turn an EDSM api-system-v1/stations answer into {name lower: station dict}.

    Field names as documented by EDSM; anything missing is simply left empty."""
    out: dict[str, dict] = {}
    if not isinstance(data, dict):
        return out
    for x in data.get("stations") or []:
        if not isinstance(x, dict) or not x.get("name"):
            continue
        sv = set()
        if x.get("haveMarket"):
            sv.add("commodities")
        if x.get("haveShipyard"):
            sv.add("shipyard")
        if x.get("haveOutfitting"):
            sv.add("outfitting")
        for o in x.get("otherServices") or []:
            o = str(o).lower()
            for needle, key in EDSM_SERVICES:
                if needle in o:
                    sv.add(key)
        fac = x.get("controllingFaction") or {}
        upd = x.get("updateTime") or {}
        out[str(x["name"]).lower()] = {
            "name": x["name"], "type": EDSM_STATION_TYPES.get(str(x.get("type") or "").lower(), ""),
            "market_id": x.get("marketId"), "pad": None, "dist_ls": x.get("distanceToArrival"),
            "services": sv, "faction": fac.get("name", "") if isinstance(fac, dict) else "",
            "faction_state": "", "government": x.get("government") or "",
            "allegiance": x.get("allegiance") or "", "economy": x.get("economy") or "",
            "pads": {}, "source": "edsm",
            "updated": upd.get("information") if isinstance(upd, dict) else None,
        }
    return out


def _num(x: dict, key: str, scale: float = 1.0):
    v = x.get(key)
    return v * scale if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def edsm_bodies(data) -> dict:
    """Turn an EDSM api-system-v1/bodies answer into {BodyID: Body} for its planets.

    Units become the journal's (m/s², m, s, Pa). These bodies stay unscanned (scanned=False), so they
    never count towards cartographic values or the system: they only fill the planet row, marked EDSM."""
    out: dict[int, Body] = {}
    if not isinstance(data, dict):
        return out
    for x in data.get("bodies") or []:
        if not isinstance(x, dict) or x.get("type") != "Planet" or not isinstance(x.get("bodyId"), int):
            continue
        b = Body(x["bodyId"], str(x.get("name") or ""))
        b.cls = str(x.get("subType") or "")
        b.mass = _num(x, "earthMasses") or 0.0
        b.radius = _num(x, "radius", 1000.0) or 0.0                  # km
        b.gravity = _num(x, "gravity", 9.80665) or 0.0               # G
        b.temp = _num(x, "surfaceTemperature") or 0.0
        b.pressure = _num(x, "surfacePressure", 101325.0)            # atmospheres
        atmo = str(x.get("atmosphereType") or "").lower()
        b.atmo = "" if atmo in ("", "no atmosphere") else atmo
        volc = str(x.get("volcanismType") or "")
        b.volcanism = "" if volc.lower() in ("", "no volcanism") else volc
        b.landable = bool(x.get("isLandable"))
        b.terraformable = x.get("terraformingState") == "Candidate for terraforming"
        b.dist_ls = _num(x, "distanceToArrival") or 0.0
        b.orbital_period = _num(x, "orbitalPeriod", 86400.0)         # days
        b.rotation_period = _num(x, "rotationalPeriod", 86400.0)
        b.tidal_lock = bool(x.get("rotationalPeriodTidallyLocked"))
        mats = x.get("materials")
        b.materials = {str(k): float(v) for k, v in mats.items()
                       if isinstance(v, (int, float))} if isinstance(mats, dict) else {}
        b.parents = [(k, v) for p in x.get("parents") or [] if isinstance(p, dict) for k, v in p.items()]
        out[b.id] = b
    return out


def load_navroute(path: str):
    import json
    try:
        with open(path, "r", encoding="utf-8") as f:
            return list(json.load(f).get("Route") or [])
    except (OSError, ValueError):
        return None


RARE_MATS = {"antimony": 4, "polonium": 4, "ruthenium": 4, "technetium": 4, "tellurium": 4, "yttrium": 4,
             "cadmium": 3, "mercury": 3, "molybdenum": 3, "niobium": 3, "tin": 3, "tungsten": 3}
ELEMENT_SYMBOL = {"antimony": "Sb", "polonium": "Po", "ruthenium": "Ru", "technetium": "Tc", "tellurium": "Te",
                  "yttrium": "Y", "cadmium": "Cd", "mercury": "Hg", "molybdenum": "Mo", "niobium": "Nb",
                  "tin": "Sn", "tungsten": "W"}


def fmt_period(secs) -> str:
    if secs is None:
        return "—"
    s = abs(float(secs))
    if s >= 86400 * 365.25 * 2:
        return f"{s / (86400 * 365.25):.1f}y"
    if s >= 86400 * 2:
        return f"{s / 86400:.1f}d"
    return f"{s / 3600:.1f}h"


ATMO_FORMULA = [("sulphur dioxide", "SO₂"), ("carbon dioxide", "CO₂"), ("silicate vapour", "SiO₂"),
                ("ammonia", "NH₃"), ("water", "H₂O"), ("methane", "CH₄"), ("nitrogen", "N₂"),
                ("oxygen", "O₂"), ("argon", "Ar"), ("neon", "Ne"), ("helium", "He"), ("metallic vapour", "Fe")]


def atmo_short(text: str) -> str:
    """'thin carbon dioxide atmosphere' -> 'CO₂'; 'argon-rich' -> 'Ar+'; empty for no atmosphere."""
    t = (text or "").lower().replace(" atmosphere", "").strip()
    if not t or t == "none":
        return ""
    for name, f in ATMO_FORMULA:
        if name in t:
            out = f + ("+" if "rich" in t else "")
            if "thick" in t:
                out = "THICK " + out
            if t.startswith("hot"):
                out = "HOT " + out
            return out
    return t.upper()[:10]


def fmt_dur(secs) -> str:
    if secs is None:
        return "—"
    secs = max(0, int(secs))
    d, r = divmod(secs, 86400)
    h, r = divmod(r, 3600)
    m = r // 60
    if d:
        return f"{d}d {h}h"
    if h:
        return f"{h}h {m:02d}m"
    return f"{m}m"


def fmt_range(lo: float, hi: float) -> str:
    def short(v):
        if v >= 1e6:
            return f"{v/1e6:.0f}" if v >= 1e7 else f"{v/1e6:.1f}"
        return f"{v/1e3:.0f}k"
    if lo >= hi:
        return fmt_cr(hi)
    if hi >= 1e6 and lo >= 1e6:
        return f"{short(lo)}–{short(hi)}M"
    return f"{fmt_cr(lo)}–{fmt_cr(hi)}"


def fmt_estimate(v: float, lo: float, hi: float) -> str:
    """A predicted value: '≈' in front while it is a guess, plain once the range is a single value."""
    return fmt_cr(v) if lo >= hi else "≈" + fmt_cr(v)


def fmt_cr(v: float) -> str:
    v = float(v)
    if v >= 1e9:
        return f"{v/1e9:.2f}B"
    if v >= 1e6:
        return f"{v/1e6:.1f}M"
    if v >= 1e3:
        return f"{v/1e3:.0f}k"
    return f"{v:.0f}"


def bearing_deg(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def haversine_m(lat1, lon1, lat2, lon2, radius_m):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * radius_m * math.asin(min(1.0, math.sqrt(a)))


# ---------------------------------------------------------------------------
# Status
# ---------------------------------------------------------------------------
class Body:
    def __init__(self, body_id, name):
        self.id = body_id
        self.name = name
        self.is_star = False
        self.cls = ""          # PlanetClass or StarType
        self.mass = 0.0
        self.radius = 0.0      # metres
        self.gravity = 0.0     # m/s2
        self.temp = 0.0
        self.atmo = ""
        self.landable = False
        self.terraformable = False
        self.was_discovered = True
        self.was_mapped = True
        self.was_footfalled = True
        self.scanned = False
        self.mapped = False
        self.efficient = False
        self.bio_count = 0
        self.geo_count = 0
        self.genuses: list[str] = []
        self.atmo_type = ""
        self.volcanism = ""
        self.dist_ls = 0.0
        self.orbital_period = None
        self.parents: list[tuple[str, int]] = []
        self.rotation_period = None
        self.tidal_lock = False
        self.pressure = None
        self.materials: dict[str, float] = {}
        # species -> dict(genus, stage, samples:[(lat,lon)])
        self.species: dict[str, dict] = {}

    # value as it is now, and if it were mapped
    def value(self, assume_mapped=False):
        if not self.scanned:
            return 0
        if self.is_star:
            return star_value(self.cls, self.mass, not self.was_discovered)
        mapped = self.mapped or assume_mapped
        efficient = self.efficient or (assume_mapped and not self.mapped)
        return planet_value(self.cls, self.mass, self.terraformable, not self.was_discovered,
                            mapped, mapped and not self.was_mapped, efficient)

    def worth_mapping(self):
        if self.is_star or not self.scanned or self.mapped:
            return False
        if "Belt" in self.name or "Ring" in self.name:
            return False
        return self.terraformable or self.cls in ("Earthlike body", "Water world", "Ammonia world")

    def short_name(self, system):
        if system and self.name.lower().startswith(system.lower()):
            s = self.name[len(system):].strip()
            return s or "*"
        return self.name


class ExoState:
    def __init__(self):
        self.seen: set = set()
        self.reset_system("", None)
        self.current_body_id = None
        self.current_body_name = ""
        self.landed = False
        self.on_foot = False
        self.in_srv = False
        self.lat = None
        self.lon = None
        self.status_radius = None
        # route & fuel
        self.route: list[dict] = []
        self.fuel_main = None
        self.tank = None
        self.fsd_size = 5
        self.jumps: list[tuple[float, float]] = []  # (distance ly, fuel t), with the current ship and FSD only
        self.jump_ship = None                       # (ShipID, FSD module) the jumps were made with
        self.max_jump = None                        # Loadout MaxJumpRange (ly)
        self.scooping = False
        self.heading = None
        # unsold data on board
        self.unsold_carto: dict[tuple, int] = {}   # (systemaddress, bodyid) -> value
        self.sys_names: dict[int, str] = {}
        self.sys_pos: dict[int, tuple] = {}   # system address -> StarPos (ly)
        self.vouchers: dict[str, int] = {}     # unredeemed vouchers per kind: bounty, bond, codex, data
        self.unsold_bio: list[tuple[str, int]] = []  # (species, value)
        self.last_sale = None  # (sale type, amount) for tests/insight
        # missions
        self.calibrations: dict[str, dict] = {}   # "addr:bodyid" -> {t0, lon0, kind}
        self.missions: dict[int, dict] = {}
        self.mission_cargo: dict[int, int] = {}
        self.docked_station = ""
        self.target_system = ""
        # station (while docked) and ship condition
        self.station: dict | None = None
        # bodies with a settlement: Scan says WasFootfalled false there, but that flag is unreliable
        self.footfall_taken: set[tuple] = set()
        # the current system has a population (also colonised systems): WasFootfalled false is not trusted
        # there either, because the journal does not say which bodies carry settlements until you approach one
        self.populated = False
        # bodies you stepped out on yourself: the first footfall is yours, so it is no longer available,
        # but your exobiology there still earns the x5 bonus (the game pays it on bodies not footfalled at scan)
        self.own_footfall: set[tuple] = set()
        # station you have targeted (Status.json Destination) and what we know about stations
        self.destination: dict | None = None
        self.station_cache: dict[str, dict] = {}     # "addr|name" -> station dict from your own visits
        self.online_stations: dict[int, dict] = {}   # system address -> {name lower: station dict}
        self.edsm_values: dict[int, dict | None] = {}   # system address -> EDSM estimate {"fss", "map"}
        self.online_bodies: dict[int, dict] = {}    # system address -> {BodyID: Body} from EDSM (never scanned)
        self.signal_stations: dict[str, str] = {}    # name lower -> StationType, from FSS signals here
        self.last_pad: tuple | None = None   # (MarketID, pad number) from DockingGranted
        self.hull: float | None = None       # 0..1
        self.cargo_items: dict[str, dict] = {}   # non-mission cargo: key -> {name, count}
        self.market: dict | None = None      # parsed Market.json: {market_id, items}
        self.cargo_cap: int | None = None    # from Loadout
        self.cargo_used: float | None = None  # from Status.json, all cargo incl. mission cargo
        self.scoop_samples: list[tuple[float, float]] = []  # (monotonic time, fuel)

    _SYS_FIELDS = ("bodies", "bary_periods", "body_count", "nonbody_count", "all_found", "star_class")

    def reset_system(self, name, address):
        # remember what we know about the previous system: on a revisit the game
        # sends no Scan events for bodies that were already scanned
        cache = self.__dict__.setdefault("system_cache", {})
        if getattr(self, "address", None) is not None:
            cache[self.address] = {f: getattr(self, f) for f in self._SYS_FIELDS}
        self.system = name
        self.address = address
        self.signal_stations = {}
        self.last_sampling = None  # species currently being sampled
        old = cache.get(address) if address is not None else None
        if old:
            for f in self._SYS_FIELDS:
                setattr(self, f, old[f])
            return
        self.bodies: dict[int, Body] = {}
        self.bary_periods: dict[int, float] = {}
        self.body_count = None
        self.nonbody_count = 0
        self.all_found = False
        self.star_class = ""

    # -- helpers ------------------------------------------------------------
    def _body(self, body_id, name=""):
        if body_id is None:
            for b in self.bodies.values():
                if b.name == name:
                    return b
            body_id = -len(self.bodies) - 1000
        b = self.bodies.get(body_id)
        if b is None:
            b = Body(body_id, name)
            self.bodies[body_id] = b
        if name and not b.name:
            b.name = name
        return b

    def current_body(self):
        if self.current_body_id is not None and self.current_body_id in self.bodies:
            return self.bodies[self.current_body_id]
        if self.current_body_name:
            for b in self.bodies.values():
                if b.name == self.current_body_name:
                    return b
        return None

    # -- journal ------------------------------------------------------------
    def journal(self, e: dict):
        ev = e.get("event")
        key = (e.get("timestamp"), ev, e.get("BodyID", e.get("Body")), e.get("Species"), e.get("ScanType"))
        if ev in ("ScanOrganic", "SAAScanComplete") and key in self.seen:
            return False  # duplicate (e.g. replay + live)
        if ev in ("ScanOrganic", "SAAScanComplete"):
            self.seen.add(key)

        if ev == "NavRoute" and e.get("Route"):
            self.route = list(e["Route"])
        elif ev == "NavRouteClear":
            self.route = []
        elif ev == "Loadout":
            cap = (e.get("FuelCapacity") or {}).get("Main")
            if cap:
                self.tank = cap
            fsd = ""
            for m in e.get("Modules", []):
                if m.get("Slot") == "FrameShiftDrive":
                    fsd = m.get("Item", "")
                    mm = re.search(r"size(\d)", fsd)
                    if mm:
                        self.fsd_size = int(mm.group(1))
            # another ship, FSD or mass (MaxJumpRange) burns fuel differently: older jumps no longer apply
            ship, rng = (e.get("ShipID"), fsd), e.get("MaxJumpRange")
            if ship != self.jump_ship or (rng and self.max_jump
                                          and abs(rng - self.max_jump) > JUMP_RANGE_TOL * self.max_jump):
                self.jumps = []
            self.jump_ship = ship
            self.max_jump = rng or None
        elif ev == "RefuelAll" or ev == "RefuelPartial":
            if self.tank and ev == "RefuelAll":
                self.fuel_main = self.tank
        if ev == "FSDJump":
            if e.get("FuelLevel") is not None:
                self.fuel_main = e["FuelLevel"]
            d, f = e.get("JumpDist"), e.get("FuelUsed")
            if d and f and not e.get("BoostUsed") and d > 1:
                self.jumps.append((float(d), float(f)))
                self.jumps = self.jumps[-25:]

        if ev in ("FSDJump", "Location", "CarrierJump") and e.get("SystemAddress"):
            self.sys_names[e["SystemAddress"]] = e.get("StarSystem", "")
            if isinstance(e.get("StarPos"), list) and len(e["StarPos"]) == 3:
                self.sys_pos[e["SystemAddress"]] = tuple(float(v) for v in e["StarPos"])
        self._voucher_event(ev, e)
        if ev == "Died":
            self.unsold_carto.clear()
            self.unsold_bio.clear()
        elif ev == "SellExplorationData" or ev == "MultiSellExplorationData":
            names = set(e.get("Systems") or []) | {x.get("SystemName") for x in e.get("Discovered") or []}
            gone = {a for a, n in self.sys_names.items() if n in names}
            sold = sum(v for k, v in self.unsold_carto.items() if k[0] in gone)
            self.unsold_carto = {k: v for k, v in self.unsold_carto.items() if k[0] not in gone}
            self.last_sale = ("carto", sold, e.get("TotalEarnings"))
        elif ev == "SellOrganicData":
            sold = 0
            for bd in e.get("BioData") or []:
                name = bd.get("Species_Localised") or bd.get("Species")
                for i, (sp, v) in enumerate(self.unsold_bio):
                    if sp == name:
                        sold += v
                        del self.unsold_bio[i]
                        break
            paid = sum((bd.get("Value", 0) + bd.get("Bonus", 0)) for bd in e.get("BioData") or [])
            self.last_sale = ("bio", sold, paid)
        self._missions_event(ev, e)
        self._station_event(ev, e)

        if ev in ("FSDJump", "Location", "CarrierJump"):
            if e.get("SystemAddress") != self.address:
                self.reset_system(e.get("StarSystem", ""), e.get("SystemAddress"))
            self.populated = (e.get("Population") or 0) > 0
            if ev == "Location" or ev == "CarrierJump":
                body = e.get("Body")
                if e.get("BodyType") == "Planet":
                    self.current_body_name = body
                    self.current_body_id = e.get("BodyID")
                else:
                    self.current_body_name, self.current_body_id = "", None
                self.landed = bool(e.get("Latitude") is not None and not e.get("Docked"))
            else:
                self.current_body_name, self.current_body_id = "", None
                self.landed = False
            return True

        sysaddr = e.get("SystemAddress")
        if sysaddr is not None and self.address is not None and sysaddr != self.address:
            if ev not in ("ScanOrganic",):
                return False

        if ev == "FSSDiscoveryScan":
            self.body_count = e.get("BodyCount")
            self.nonbody_count = e.get("NonBodyCount", 0)
            if e.get("Progress", 0) >= 1.0:
                self.all_found = True
        elif ev == "FSSAllBodiesFound":
            self.all_found = True
            self.body_count = max(self.body_count or 0, e.get("Count", 0))
        elif ev == "Scan":
            name = e.get("BodyName", "")
            if "Belt Cluster" in name or ("PlanetClass" not in e and "StarType" not in e):
                return True
            b = self._body(e.get("BodyID"), name)
            b.scanned = True
            b.is_star = "StarType" in e
            if b.is_star:
                b.cls = e.get("StarType", "")
                b.mass = e.get("StellarMass", 0)
                if e.get("DistanceFromArrivalLS", 1) == 0:
                    self.star_class = f'{b.cls}{e.get("Subclass", "")}'
            else:
                b.cls = e.get("PlanetClass", "")
                b.mass = e.get("MassEM", 0)
                b.terraformable = e.get("TerraformState") == "Terraformable"
                b.landable = bool(e.get("Landable"))
                b.atmo = e.get("Atmosphere", "") or ""
            b.radius = e.get("Radius", 0) or 0
            b.gravity = e.get("SurfaceGravity", 0) or 0
            b.temp = e.get("SurfaceTemperature", 0) or 0
            b.was_discovered = e.get("WasDiscovered", True)
            b.was_mapped = e.get("WasMapped", True)
            b.was_footfalled = (e.get("WasFootfalled", True) or self.populated
                                or (self.address, b.id) in self.footfall_taken)
            b.atmo_type = e.get("AtmosphereType", "") or ""
            b.volcanism = e.get("Volcanism", "") or ""
            b.dist_ls = e.get("DistanceFromArrivalLS", 0) or 0
            b.orbital_period = e.get("OrbitalPeriod")
            b.parents = [(list(p.keys())[0], list(p.values())[0]) for p in e.get("Parents") or []]
            b.rotation_period = e.get("RotationPeriod")
            b.tidal_lock = bool(e.get("TidalLock"))
            b.pressure = e.get("SurfacePressure")
            b.materials = {m.get("Name", ""): m.get("Percent", 0) for m in e.get("Materials") or []}
            if self.address is not None and b.id is not None:
                self.unsold_carto[(self.address, b.id)] = b.value()
        elif ev == "ScanBaryCentre":
            if e.get("BodyID") is not None and e.get("OrbitalPeriod"):
                self.bary_periods[e["BodyID"]] = e["OrbitalPeriod"]
        elif ev in ("FSSBodySignals", "SAASignalsFound"):
            b = self._body(e.get("BodyID"), e.get("BodyName", ""))
            for s in e.get("Signals", []):
                t = s.get("Type", "")
                if "Biological" in t:
                    b.bio_count = s.get("Count", 0)
                elif "Geological" in t:
                    b.geo_count = s.get("Count", 0)
            if ev == "SAASignalsFound" and e.get("Genuses"):
                b.genuses = [g.get("Genus_Localised") or g.get("Genus", "") for g in e["Genuses"]]
        elif ev == "SAAScanComplete":
            b = self._body(e.get("BodyID"), e.get("BodyName", ""))
            b.mapped = True
            b.efficient = e.get("ProbesUsed", 99) <= e.get("EfficiencyTarget", 0)
            if b.scanned and self.address is not None:
                self.unsold_carto[(self.address, b.id)] = b.value()
        elif ev in ("ApproachBody", "Touchdown", "Liftoff", "Disembark", "Embark", "ApproachSettlement"):
            if e.get("Body") and not e.get("OnStation"):
                self.current_body_name = e.get("Body")
                self.current_body_id = e.get("BodyID")
                self._body(e.get("BodyID"), e.get("Body"))
            if ev == "Touchdown":
                self.landed = True
            elif ev == "Liftoff":
                self.landed = False
            elif ev == "Disembark":
                self.on_foot = True
            elif ev == "Embark":
                self.on_foot = False
        elif ev == "Docked":
            self.current_body_name, self.current_body_id = "", None
            self.landed = False
        elif ev == "LeaveBody":
            self.current_body_name, self.current_body_id = "", None
            self.landed = False
        elif ev == "ScanOrganic":
            b = self._body(e.get("Body"), "")
            sp = e.get("Species_Localised") or e.get("Species", "?")
            genus = e.get("Genus_Localised") or e.get("Genus", "")
            rec = b.species.setdefault(sp, {"genus": genus, "stage": 0, "samples": [],
                                            "variant": e.get("Variant_Localised", "")})
            st = e.get("ScanType")
            if st == "Log":
                # the game keeps only one species in progress: logging a new one
                # discards the unfinished samples of any other species
                for ob in self.bodies.values():
                    for osp, orec in ob.species.items():
                        if (ob is not b or osp != sp) and 0 < orec["stage"] < 3:
                            orec["stage"] = 0
                            orec["samples"] = []
                rec["stage"] = max(rec["stage"], 1)
                rec["samples"] = []
            elif st == "Sample":
                rec["stage"] = min(3, max(1, rec["stage"]) + 1)
            elif st == "Analyse":
                if rec["stage"] < 3 or not rec.get("counted"):
                    mult = FIRST_FOOTFALL_MULT if (b.scanned and not b.was_footfalled) else 1
                    self.unsold_bio.append((sp, species_value(sp, genus) * mult))
                    rec["counted"] = True
                rec["stage"] = 3
            if st in ("Log", "Sample") and self.lat is not None:
                rec["samples"].append((self.lat, self.lon))
            if genus and genus not in b.genuses and len(b.genuses) < max(b.bio_count, len(b.genuses) + 1):
                b.genuses.append(genus)
            self.last_sampling = sp if st != "Analyse" else None
            if b.id is not None and self.current_body_id is None:
                self.current_body_id = b.id
        elif ev == "SellOrganicData":
            pass
        return True

    # -- Status.json ----------------------------------------------------------
    def status(self, s: dict, now: float | None = None):
        import time
        now = time.monotonic() if now is None else now
        flags = s.get("Flags", 0) or 0
        flags2 = s.get("Flags2", 0) or 0
        self.in_srv = bool(flags & (1 << 26))
        self.on_foot = bool(flags2 & 1)
        # in the SRV (and on foot) Fuel and Cargo are the SRV's own: keep the ship's last values
        in_ship = not (self.in_srv or self.on_foot)
        if in_ship and s.get("Cargo") is not None:
            self.cargo_used = float(s["Cargo"])
        fuel = (s.get("Fuel") or {}) if in_ship else {}
        if fuel.get("FuelMain") is not None:
            self.fuel_main = fuel["FuelMain"]
        self.scooping = bool(flags & (1 << 11))
        if self.scooping and fuel.get("FuelMain") is not None:
            if not self.scoop_samples or self.scoop_samples[-1][1] != fuel["FuelMain"]:
                self.scoop_samples.append((now, fuel["FuelMain"]))
            self.scoop_samples = [p for p in self.scoop_samples if now - p[0] <= 12][-30:]
        elif not self.scooping:
            self.scoop_samples = []
        if s.get("BodyName"):
            self.current_body_name = s["BodyName"]
            b = self.current_body()
            self.current_body_id = b.id if b else self.current_body_id
        self.heading = s.get("Heading")
        if "Latitude" in s:
            self.lat, self.lon = s.get("Latitude"), s.get("Longitude")
            self.status_radius = s.get("PlanetRadius")
        else:
            self.lat = self.lon = None
        self.landed = bool(flags & (1 << 1)) or self.on_foot or self.in_srv
        dest = s.get("Destination")
        self.destination = dest if isinstance(dest, dict) and dest.get("Name") else None
        return True

    def set_edsm_value(self, address, data):
        """Store EDSM's estimated value of a system (api-system-v1/estimated-value)."""
        self.edsm_values[address] = edsm_value(data)

    def wants_value(self) -> tuple | None:
        """(address, system name) when EDSM's estimated value of this system was not asked yet."""
        if self.address is None or not self.system or self.address in self.edsm_values:
            return None
        return (self.address, self.system)

    def set_online_bodies(self, address, data):
        """Store an EDSM bodies answer for a system (see edsm_bodies)."""
        self.online_bodies[address] = edsm_bodies(data)

    def wants_bodies(self) -> tuple | None:
        """(address, system name) when you are near a body you did not scan and EDSM was not asked yet."""
        if self.address is None or not self.system or self.address in self.online_bodies:
            return None
        b = self.current_body()
        if b is None or b.scanned:
            return None
        return (self.address, self.system)

    def online_body(self, b) -> "Body | None":
        """EDSM's data for body b of this system (by BodyID, else by name), or None."""
        found = self.online_bodies.get(self.address) or {}
        if b.id in found:
            return found[b.id]
        name = (b.name or "").lower()
        return next((x for x in found.values() if name and x.name.lower() == name), None)

    def set_online_stations(self, address, data):
        """Store an EDSM stations answer for a system (see edsm_stations)."""
        self.online_stations[address] = edsm_stations(data)

    def target_name(self) -> str | None:
        """Name of the targeted destination when it is something in this system (not a body)."""
        d = self.destination
        if not d or self.address is None or d.get("System") != self.address:
            return None
        name = d.get("Name_Localised") or d.get("Name") or ""
        if not name or name.startswith("$") or name.lower() == (self.system or "").lower():
            return None
        if any(b.name.lower() == name.lower() for b in self.bodies.values()):
            return None
        return name

    def target_station(self) -> dict | None:
        """The targeted station: from your own last visit, else EDSM, else just its FSS signal."""
        name = self.target_name()
        if not name:
            return None
        k = name.lower()
        st = self.station_cache.get(f"{self.address}|{k}")
        if st:
            return st
        cs = _CALLSIGN.search(name)
        if cs:   # fleet carrier: it moves, and the target shows "NAME XXX-XXX", so match on the callsign
            cs = cs.group(1).lower()
            for key, v in self.station_cache.items():
                if key.split("|", 1)[1].endswith(cs):
                    return v
        st = (self.online_stations.get(self.address) or {}).get(k)
        if st:
            return st
        if k in self.signal_stations:
            return {"name": name, "type": self.signal_stations[k], "market_id": None, "pad": None,
                    "dist_ls": None, "services": None, "faction": "", "faction_state": "", "government": "",
                    "allegiance": "", "economy": "", "pads": {}, "source": "signal"}
        return None

    def wants_online(self) -> tuple | None:
        """(address, system name) when a targeted name is unknown and EDSM was not asked yet."""
        name = self.target_name()
        if not name or self.address in self.online_stations:
            return None
        if f"{self.address}|{name.lower()}" in self.station_cache:
            return None
        return (self.address, self.system)

    # -- missions ----------------------------------------------------------------
    # -- station & ship ---------------------------------------------------------
    def _station_event(self, ev, e):
        if ev == "DockingGranted":
            self.last_pad = (e.get("MarketID"), e.get("LandingPad"))
        elif ev == "Docked" or (ev in ("Location", "CarrierJump") and e.get("Docked")):
            pad = None
            if self.last_pad and self.last_pad[0] == e.get("MarketID"):
                pad = self.last_pad[1]
            fac = e.get("StationFaction") or {}
            self.station = {
                "source": "docked",
                "name": e.get("StationName_Localised") or e.get("StationName", ""),
                "type": e.get("StationType", ""), "market_id": e.get("MarketID"), "pad": pad,
                "dist_ls": e.get("DistFromStarLS"),
                "services": {str(x).lower() for x in e.get("StationServices") or []},
                "faction": fac.get("Name", ""), "faction_state": fac.get("FactionState", ""),
                "government": e.get("StationGovernment_Localised") or "",
                "allegiance": e.get("StationAllegiance") or "",
                "economy": e.get("StationEconomy_Localised") or "",
                "pads": e.get("LandingPads") or {},
            }
            addr = e.get("SystemAddress", self.address)
            self.station_cache[f"{addr}|{self.station['name'].lower()}"] = dict(
                self.station, pad=None, source="visit", updated=e.get("timestamp"))
        elif ev in ("Undocked", "FSDJump", "Died") or (ev == "Location" and not e.get("Docked")):
            self.station = None
        if ev == "ApproachSettlement" and e.get("BodyID") is not None:
            if e.get("SystemAddress") in (None, self.address):
                self.footfall_taken.add((self.address, e["BodyID"]))
                b = self.bodies.get(e["BodyID"])
                if b:
                    b.was_footfalled = True
        elif ev == "Disembark" and e.get("OnPlanet") and e.get("BodyID") is not None:
            if e.get("SystemAddress") in (None, self.address):
                self.own_footfall.add((self.address, e["BodyID"]))
        if ev == "FSSSignalDiscovered" and e.get("IsStation") and e.get("SignalName"):
            if e.get("SystemAddress") in (None, self.address):
                t = SIGNAL_STATION_TYPES.get(str(e.get("SignalType") or "").lower(), "")
                name = e.get("SignalName_Localised") or e["SignalName"]
                self.signal_stations[name.lower()] = t
        if ev == "Loadout" and e.get("CargoCapacity") is not None:
            self.cargo_cap = int(e["CargoCapacity"])
        if ev == "Loadout" and e.get("HullHealth") is not None:
            self.hull = float(e["HullHealth"])
        elif ev == "HullDamage" and e.get("PlayerPilot", True) and not e.get("Fighter"):
            self.hull = float(e.get("Health", self.hull or 1.0))
        elif ev in ("RepairAll", "Repair"):
            items = [str(x).lower() for x in (e.get("Items") or [e.get("Item", "")])]
            if ev == "RepairAll" or any("hull" in x or x == "all" for x in items):
                self.hull = 1.0
        elif ev == "Cargo" and e.get("Inventory") is not None and e.get("Vessel", "Ship") == "Ship":
            items: dict[str, dict] = {}
            for it in e.get("Inventory") or []:
                n = int(it.get("Count", 0))
                if it.get("MissionID"):
                    continue
                k = str(it.get("Name", "")).lower()
                d = items.setdefault(k, {"name": it.get("Name_Localised") or it.get("Name", ""), "count": 0})
                d["count"] += n
            self.cargo_items = items

    def set_market(self, data: dict | None):
        """Store the contents of Market.json (sell prices for the current market)."""
        if not data:
            return
        items = {}
        for it in data.get("Items") or []:
            k = str(it.get("Name", "")).lower().replace("$", "").replace("_name;", "")
            items[k] = {"sell": int(it.get("SellPrice") or 0), "demand": int(it.get("Demand") or 0),
                        "demand_bracket": int(it.get("DemandBracket") or 0)}
        self.market = {"market_id": data.get("MarketID"), "items": items}

    # RedeemVoucher "Type" -> our voucher kind
    _VOUCHER_TYPES = {"bounty": "bounty", "combatbond": "bond", "codex": "codex", "scannable": "data",
                      "settlement": "data", "trade": "data"}

    def _voucher_event(self, ev, e):
        """Unredeemed vouchers: bounties, combat bonds, codex (exobiology/xeno) and data link vouchers."""
        add = None
        if ev == "Bounty":
            add = ("bounty", e.get("TotalReward", e.get("Reward")))
        elif ev in ("FactionKillBond", "CapShipBond"):
            add = ("bond", e.get("Reward"))
        elif ev == "CodexEntry":
            add = ("codex", e.get("VoucherAmount"))
        elif ev == "DatalinkVoucher":
            add = ("data", e.get("Reward"))
        elif ev == "RedeemVoucher":
            kind = self._VOUCHER_TYPES.get(str(e.get("Type", "")).lower())
            if kind:
                amount = float(e.get("Amount") or 0)
                broker = float(e.get("BrokerPercentage") or 0)
                if 0 < broker < 100:   # Interstellar Factors: Amount is what you got after the broker's cut
                    amount /= 1 - broker / 100
                # never below zero: vouchers earned before the oldest journal are unknown
                self.vouchers[kind] = max(0, self.vouchers.get(kind, 0) - round(amount))
        elif ev == "Died":
            self.vouchers.clear()
        if add and add[1]:
            self.vouchers[add[0]] = self.vouchers.get(add[0], 0) + int(add[1])

    def carto_too_close(self) -> int:
        """Unsold cartographic data that Universal Cartographics here will not buy: data from systems
        within 20 ly of the current system (the current system included)."""
        here = self.sys_pos.get(self.address)
        total = 0
        for (addr, _), v in self.unsold_carto.items():
            if addr == self.address:
                total += v
                continue
            pos = self.sys_pos.get(addr)
            if here and pos and sum((a - b) ** 2 for a, b in zip(here, pos)) < UC_MIN_DIST_LY ** 2:
                total += v
        return total

    def ship_info(self) -> dict:
        """Hull, and while docked whether this station can repair and refuel."""
        d = {"hull": self.hull, "docked": self.station is not None, "repair": False, "refuel": False,
             "fuel_missing": None}
        if self.station:
            sv = self.station["services"] or set()
            d["repair"], d["refuel"] = "repair" in sv, "refuel" in sv
            if self.tank and self.fuel_main is not None:
                d["fuel_missing"] = max(0.0, self.tank - self.fuel_main)
        return d

    def flying_ship(self) -> bool:
        """True while you fly the ship: not landed, docked, in the SRV or on foot."""
        return not (self.landed or self.station is not None)

    def hold(self) -> tuple | None:
        """(used t, capacity t) of the cargo hold, or None without a cargo rack."""
        if not self.cargo_cap:
            return None
        used = self.cargo_used
        if used is None:   # fall back to the last Cargo inventory
            used = sum(d["count"] for d in self.cargo_items.values()) + sum(self.mission_cargo.values())
        return (used, self.cargo_cap)

    def station_info(self) -> dict | None:
        """What matters while docked, or about the station you have targeted: pad, services,
        selling data/cargo, ship condition. "target" is True for a targeted station."""
        st = self.station
        target = False
        if not st:
            st = self.target_station()
            target = True
            if not st:
                return None
        known = st["services"] is not None
        sv = st["services"] or set()
        has = {
            "uc": "exploration" in sv, "vg": "vistagenomics" in sv,
            "refuel": "refuel" in sv, "repair": "repair" in sv, "rearm": "rearm" in sv,
            "shipyard": "shipyard" in sv, "outfitting": "outfitting" in sv,
            "mattrader": "materialtrader" in sv, "techbroker": "techbroker" in sv,
            "factors": "facilitator" in sv, "blackmarket": "blackmarket" in sv,
            "market": "commodities" in sv,
        }
        carto_near = self.carto_too_close()
        carto = sum(self.unsold_carto.values()) - carto_near   # what UC here would buy
        bio = sum(v for _, v in self.unsold_bio)
        fuel_missing = None
        if self.tank and self.fuel_main is not None:
            fuel_missing = max(0.0, self.tank - self.fuel_main)
        cargo = None
        n_cargo = sum(d["count"] for d in self.cargo_items.values())
        if n_cargo:
            cargo = {"count": n_cargo, "value": 0, "sellable": 0, "no_demand": 0, "priced": False}
            mk = self.market if self.market and self.market.get("market_id") == st["market_id"] else None
            if mk and has["market"]:
                cargo["priced"] = True
                for k, d in self.cargo_items.items():
                    m = mk["items"].get(k)
                    if m and m["sell"] > 0:
                        cargo["value"] += m["sell"] * d["count"]
                        cargo["sellable"] += d["count"]
                    else:
                        cargo["no_demand"] += d["count"]
        return {
            "target": target, "source": st.get("source", "docked"), "known": known,
            "updated": st.get("updated"), "max_pad": max_pad(st),
            "name": st["name"], "type": st["type"], "pad": st["pad"], "dist_ls": st["dist_ls"],
            "has": has, "faction": st["faction"], "faction_state": st["faction_state"],
            "government": st["government"], "allegiance": st["allegiance"], "economy": st["economy"],
            "pads": st["pads"],
            "carto": carto, "carto_near": carto_near, "bio": bio, "bio_n": len(self.unsold_bio),
            "sell_here": (carto if has["uc"] else 0) + (bio if has["vg"] else 0),
            "hull": self.hull, "fuel_missing": fuel_missing, "cargo": cargo,
            "hold": self.hold(),
        }

    def _missions_event(self, ev, e):
        if ev == "MissionAccepted":
            name = e.get("Name", "")
            dest_sys = e.get("DestinationSystem") or ""
            dest_st = e.get("DestinationStation") or e.get("DestinationSettlement") or ""
            if not dest_sys:  # e.g. donations: turn in where accepted
                dest_sys, dest_st = self.system, self.docked_station
            self.missions[e.get("MissionID")] = {
                "title": e.get("LocalisedName") or name, "name": name,
                "expiry": e.get("Expiry"), "dest_sys": dest_sys, "dest_st": dest_st,
                "reward": int(e.get("Reward") or 0), "donation": int(e.get("Donation") or 0),
                "pax": int(e.get("PassengerCount") or 0), "wanted": bool(e.get("PassengerWanted")),
                "illegal": any(w in name for w in ("Smuggle", "Illegal")),
                "commodity": e.get("Commodity_Localised") or "", "count": int(e.get("Count") or 0),
                "kills": int(e.get("KillCount") or 0),
            }
        elif ev in ("MissionCompleted", "MissionAbandoned", "MissionFailed"):
            self.missions.pop(e.get("MissionID"), None)
            self.mission_cargo.pop(e.get("MissionID"), None)
        elif ev == "MissionRedirected":
            m = self.missions.get(e.get("MissionID"))
            if m:
                m["dest_sys"] = e.get("NewDestinationSystem") or m["dest_sys"]
                m["dest_st"] = e.get("NewDestinationStation") or ""
                m["redirected"] = True
        elif ev == "Missions":
            active = {a.get("MissionID") for a in (e.get("Active") or []) + (e.get("Complete") or [])}
            for mid in list(self.missions):
                if mid not in active:
                    self.missions.pop(mid, None)
            for a in e.get("Active") or []:
                if a.get("MissionID") not in self.missions:
                    self.missions[a.get("MissionID")] = {
                        "title": a.get("Name", "Mission"), "name": a.get("Name", ""), "expiry": None,
                        "expires_in": a.get("Expires"), "seen_at": e.get("timestamp"),
                        "dest_sys": "", "dest_st": "", "reward": 0, "donation": 0, "pax": 0, "wanted": False,
                        "illegal": False, "commodity": "", "count": 0, "kills": 0}
        elif ev == "Cargo" and e.get("Inventory") is not None:
            self.mission_cargo = {}
            for it in e.get("Inventory") or []:
                if it.get("MissionID"):
                    mid = it["MissionID"]
                    self.mission_cargo[mid] = self.mission_cargo.get(mid, 0) + int(it.get("Count", 0))
        elif ev == "Docked" or (ev == "Location" and e.get("Docked")):
            self.docked_station = e.get("StationName", "")
        elif ev == "Location":
            self.docked_station = ""
        elif ev == "Undocked":
            self.docked_station = ""
        elif ev == "FSDTarget":
            self.target_system = e.get("Name", "")
        elif ev == "Died":
            self.missions.clear()
            self.mission_cargo.clear()

    def mission_info(self, now_utc=None):
        import datetime as _dt
        now = now_utc or _dt.datetime.now(_dt.timezone.utc)

        def secs_left(m):
            exp = m.get("expiry")
            if exp:
                try:
                    t = _dt.datetime.fromisoformat(exp.replace("Z", "+00:00"))
                    return (t - now).total_seconds()
                except ValueError:
                    return None
            if m.get("expires_in") is not None and m.get("seen_at"):
                try:
                    t0 = _dt.datetime.fromisoformat(m["seen_at"].replace("Z", "+00:00"))
                    return m["expires_in"] - (now - t0).total_seconds()
                except ValueError:
                    return None
            return None

        ms = []
        for mid, m in self.missions.items():
            left = secs_left(m)
            if left is not None and left < 0:
                continue
            ms.append(dict(m, id=mid, left=left))
        if not ms:
            return None
        here_sys = (self.system or "").lower()
        here_st = (self.docked_station or "").lower()
        dests: dict[str, int] = {}
        here = turn_in = 0
        for m in ms:
            if m["dest_sys"]:
                dests[m["dest_sys"]] = dests.get(m["dest_sys"], 0) + 1
            if m["dest_sys"].lower() == here_sys and here_sys:
                here += 1
                if here_st and m["dest_st"].lower() == here_st:
                    turn_in += 1
        nxt = min((m for m in ms if m["left"] is not None), key=lambda m: m["left"], default=None)
        # selected/active mission: by FSD target, route destination or current system
        active = None
        route_dest = self.route[-1].get("StarSystem", "") if self.route else ""
        for want in (self.target_system, route_dest, self.system):
            if not want:
                continue
            cands = [m for m in ms if m["dest_sys"].lower() == want.lower()]
            if cands:
                active = min(cands, key=lambda m: m["left"] if m["left"] is not None else 1e12)
                break
        return {
            "count": len(ms), "reward": sum(m["reward"] for m in ms),
            "next": nxt, "dests": dests, "here": here, "turn_in": turn_in,
            "cargo": sum(self.mission_cargo.values()), "pax": sum(m["pax"] for m in ms),
            "wanted": any(m["wanted"] for m in ms), "illegal": any(m["illegal"] for m in ms),
            "active": active,
        }

    # -- solar day & local time ----------------------------------------------------
    def body_key(self, b):
        return f"{self.address}:{b.id}"

    def year_period(self, b):
        """Orbital period around the star of the branch this body belongs to (s)."""
        chain = [("Self", b.id)] + list(b.parents)
        for i in range(len(chain) - 1):
            kind_next = chain[i + 1][0]
            if kind_next == "Star":
                kind, bid = chain[i]
                if kind == "Self":
                    return b.orbital_period
                if kind == "Null":
                    return self.bary_periods.get(bid)
                pb = self.bodies.get(bid)
                if not b.scanned and (pb is None or not pb.orbital_period):
                    # a body known from EDSM only (its row is marked EDSM): its parent may be too
                    pb = (self.online_bodies.get(self.address) or {}).get(bid) or pb
                return pb.orbital_period if pb else None
        return None

    def solar_day(self, b):
        """Length of a solar day in seconds (None if unknown, inf for permanent day/night)."""
        P = b.rotation_period
        if not P:
            return None
        T = self.year_period(b)
        if not T:
            return abs(P)
        if P > 0:
            rate = 1 / P - 1 / T
        else:
            rate = 1 / abs(P) + 1 / T
        if abs(rate) < 1e-12:
            return float("inf")
        return abs(1 / rate)

    def local_time(self, b, calib, now_unix, lon):
        """Local solar time in hours (0-24) at longitude lon, or None."""
        S = self.solar_day(b)
        if not calib or not S or S == float("inf") or lon is None:
            return None
        base = {"sunrise": 6.0, "noon": 12.0, "sunset": 18.0}.get(calib.get("kind"), 12.0)
        sign = 1 if (b.rotation_period or 1) > 0 else -1
        h = base + 24.0 * ((now_unix - calib["t0"]) / S + sign * (lon - calib["lon0"]) / 360.0)
        return h % 24.0

    # -- scooping ----------------------------------------------------------------
    def scoop_info(self, now: float | None = None):
        """dict(rate t/s, eta s, fuel) while scooping, otherwise None."""
        import time
        if not self.scooping:
            return None
        now = time.monotonic() if now is None else now
        pts = self.scoop_samples
        info = {"rate": None, "eta": None, "fuel": self.fuel_main, "tank": self.tank}
        if len(pts) >= 2 and pts[-1][0] - pts[0][0] >= 1.5:
            n = len(pts)
            mt = sum(p[0] for p in pts) / n
            mf = sum(p[1] for p in pts) / n
            stt = sum((p[0] - mt) ** 2 for p in pts)
            rate = sum((p[0] - mt) * (p[1] - mf) for p in pts) / stt if stt else 0
            if rate > 0.005:
                info["rate"] = rate
                if self.tank:
                    est_fuel = min(self.tank, pts[-1][1] + rate * max(0.0, now - pts[-1][0]))
                    info["fuel"] = est_fuel
                    info["eta"] = max(0.0, (self.tank - est_fuel) / rate)
        return info

    # -- route ------------------------------------------------------------------
    def fuel_model(self):
        """(c, p) such that fuel per jump ~= c * distance^p, fitted on own jumps."""
        p_table = {2: 2.0, 3: 2.15, 4: 2.3, 5: 2.45, 6: 2.6, 7: 2.75, 8: 2.9}
        p = p_table.get(self.fsd_size, 2.45)
        pts = [(d, f) for d, f in self.jumps if d > 1 and f > 0]
        if len(pts) >= 4:
            xs = [math.log(d) for d, _ in pts]
            ys = [math.log(f) for _, f in pts]
            mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
            sxx = sum((x - mx) ** 2 for x in xs)
            if sxx > 0.05:
                p_fit = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
                p = min(3.0, max(1.8, p_fit))
        if not pts:
            return None
        cs = sorted(f / d ** p for d, f in pts)
        c = cs[len(cs) // 2]
        return c, p

    def route_info(self):
        if not self.route or not self.address:
            return None
        idx = None
        for i, r in enumerate(self.route):
            if r.get("SystemAddress") == self.address:
                idx = i
        if idx is None:
            return {"off_route": True, "dest": self.route[-1].get("StarSystem", "?")}
        ahead = self.route[idx:]
        legs, fuel_legs = [], []
        for a, b in zip(ahead, ahead[1:]):
            pa, pb = a.get("StarPos", [0, 0, 0]), b.get("StarPos", [0, 0, 0])
            d = math.dist(pa, pb)
            legs.append(d)
            # a leg longer than the ship can jump, from a neutron star or white dwarf, is a supercharged jump:
            # it burns the fuel of a jump of d / boost
            boost = fsd_boost(a.get("StarClass", ""))
            fuel_legs.append(d / boost if self.max_jump and d > self.max_jump else d)
        info = {"off_route": False, "dest": self.route[-1].get("StarSystem", "?"),
                "jumps": len(legs), "ly": sum(legs), "here_scoopable": is_scoopable(ahead[0].get("StarClass", ""))}
        model = self.fuel_model()
        safety = 1.10
        need = [model[0] * d ** model[1] * safety for d in fuel_legs] if model else None
        info["need_total"] = sum(need) if need else None
        # next scoopable star (after this one)
        nxt = None
        for j, r in enumerate(ahead[1:], start=1):
            if is_scoopable(r.get("StarClass", "")):
                nxt = j
                break
        info["next_scoop"] = nxt
        # FSD boost stars on the route ahead: neutron stars (N) and white dwarfs (D*)
        cls_ahead = [str(r.get("StarClass", "")) for r in ahead[1:]]
        first = cls_ahead[0] if cls_ahead else ""
        info["boost"] = {"n": sum(1 for c in cls_ahead if c == "N"),
                         "wd": sum(1 for c in cls_ahead if c.startswith("D")),
                         "next": first if (first == "N" or first.startswith("D")) else None}
        info["next_scoop_class"] = ahead[nxt].get("StarClass") if nxt else None
        fuel = self.fuel_main
        if need and fuel is not None:
            # how many jumps are possible without scooping
            left, reach = fuel, 0
            for n in need:
                if n > left:
                    break
                left -= n
                reach += 1
            info["reach"] = reach
            info["fuel_left_at_dest"] = fuel - sum(need)
            to_next = sum(need[:nxt]) if nxt else sum(need)
            info["need_to_next_scoop"] = to_next
            short = to_next > fuel or (nxt is None and sum(need) > fuel)
            info["last_chance"] = bool(info["here_scoopable"] and short)
            # short without scooping, but reachable with a full tank?
            if self.tank and nxt is None and info["here_scoopable"]:
                info["last_scoopable"] = True
        elif nxt is None and info["here_scoopable"] and legs:
            info["last_scoopable"] = True
        return info

    def route_lines(self):
        ri = self.route_info()
        if not ri:
            return []
        out = []
        if ri["off_route"]:
            return [("ROUTE", "head", {}), (f"→ {ri['dest']}", "title"), ("Off the plotted route", "warn")]
        if ri["jumps"] == 0:
            return [("ROUTE", "head", {}), (f"Arrived at {ri['dest']}", "good")]
        out.append(("ROUTE", "head", {"right": f"{ri['jumps']} JUMPS · {ri['ly']:.0f} LY"}))
        out.append((f"→ {ri['dest']}", "title"))
        if self.fuel_main is not None and self.tank:
            frac = self.fuel_main / self.tank
            out.append(("", "bar", {"frac": frac, "style": "warn" if frac < 0.25 else "normal"}))
        fuel = self.fuel_main
        tank = f"/{self.tank:.0f}" if self.tank else ""
        if ri.get("need_total") is not None and fuel is not None:
            ok = ri["fuel_left_at_dest"] >= 0
            txt = f"Fuel {fuel:.1f}{tank} t · need ≈ {ri['need_total']:.1f} t → "
            if ok:
                out.append((txt + f"OK ✔ ({ri['fuel_left_at_dest']:.0f} t spare)", "good"))
            else:
                out.append((txt + f"short, enough for {ri['reach']}/{ri['jumps']} jumps", "warn"))
        elif fuel is not None:
            out.append((f"Fuel {fuel:.1f}{tank} t · usage unknown until first jump", "dim"))
        nxt = ri["next_scoop"]
        if nxt:
            extra = ""
            if ri.get("need_to_next_scoop") is not None and fuel is not None:
                extra = " ✔ in range" if ri["need_to_next_scoop"] <= fuel else " ✖ OUT OF RANGE"
            out.append((f"Next scoopable star: {nxt} jump{'s' if nxt != 1 else ''} ({ri['next_scoop_class']}){extra}",
                        "normal" if "OUT" not in extra else "warn"))
        else:
            out.append(("No more scoopable stars on route", "warn" if ri.get("fuel_left_at_dest", 0) < 0 else "dim"))
        if ri.get("last_chance"):
            out.append(("⚠ LAST CHANCE TO SCOOP — refuel here!", "warn"))
        elif ri.get("last_scoopable"):
            out.append(("⚠ Last scoopable star on route — fill up to be safe", "warn"))
        return out

    # -- display ----------------------------------------------------------------
    def lines(self, show_system=True, show_planet=True, show_route=True):
        """List of (text, style). style: title, normal, good, warn, dim."""
        out = []
        if not self.system:
            return [("EXPLORATION", "head", {}), ("Waiting for journal…", "dim")]
        bodies = [b for b in self.bodies.values() if b.scanned]
        if show_system:
            out.append(("SYSTEM", "head", {"right": self.star_class or ""}))
            out.append((self.system, "title"))
            total = self.body_count
            n = len(bodies)
            if total:
                fss = "FSS complete" if (self.all_found or n >= total) else "FSS incomplete"
                out.append((f"Bodies {n}/{total} scanned · {fss}",
                            "good" if n >= total else "normal"))
                out.append(("", "bar", {"frac": min(1.0, n / total), "style": "good" if n >= total else "normal"}))
            else:
                out.append((f"Bodies {n} scanned · no honk/FSS yet", "warn"))
            new = sum(1 for b in bodies if not b.was_discovered)
            mapped = sum(1 for b in bodies if b.mapped)
            bio_bodies = [b for b in self.bodies.values() if b.bio_count]
            bio_total = sum(b.bio_count for b in bio_bodies)
            parts = []
            if new:
                parts.append(f"{new} first discovery")
            if mapped:
                parts.append(f"{mapped} mapped")
            parts.append(f"bio {bio_total} on {len(bio_bodies)} bodies" if bio_bodies else "no bio")
            out.append((" · ".join(parts), "good" if new else "normal"))
            value_now = sum(b.value() for b in bodies)
            value_full = sum(b.value(assume_mapped=not b.is_star and not b.mapped and b.worth_mapping())
                             for b in bodies)
            exo = 0
            for b in self.bodies.values():
                for sp, r in b.species.items():
                    if r["stage"] >= 3:
                        exo += species_value(sp, r["genus"]) * (FIRST_FOOTFALL_MULT if not b.was_footfalled else 1)
            txt = f"Cartographics ≈ {fmt_cr(value_now)} CR"
            if value_full > value_now:
                txt += f" (→ {fmt_cr(value_full)} if mapped)"
            if exo:
                txt += f" · exobio {fmt_cr(exo)}"
            out.append((txt, "normal"))
            # highlights
            hl = []
            for b in sorted(self.bodies.values(), key=lambda x: x.id if x.id is not None else 0):
                tags = []
                if b.cls in SHORT_CLASS and b.cls in ("Earthlike body", "Water world", "Ammonia world"):
                    tags.append(SHORT_CLASS[b.cls])
                if b.terraformable:
                    tags.append("terra")
                if b.bio_count:
                    done = sum(1 for r in b.species.values() if r["stage"] >= 3)
                    tags.append(f"bio {done}/{b.bio_count}" if done else f"bio {b.bio_count}")
                if tags:
                    if b.mapped and not b.bio_count:
                        tags.append("✔map")
                    hl.append(f"{b.short_name(self.system)}: {' '.join(tags)}")
            if hl:
                out.append(("» " + " | ".join(hl[:6]) + (" …" if len(hl) > 6 else ""), "good"))
        if show_route:
            rl = self.route_lines()
            if rl:
                out.extend(rl)
        b = self.current_body()
        if show_planet and b is not None and not b.is_star and (b.scanned or b.bio_count or b.species):
            name = b.short_name(self.system) if self.system else b.name
            info = []
            if b.scanned:
                info.append(SHORT_CLASS.get(b.cls, b.cls))
                if b.gravity:
                    info.append(f"{b.gravity/9.80665:.2f} g")
                if b.temp:
                    info.append(f"{b.temp:.0f} K")
                info.append(b.atmo.replace(" atmosphere", "") if b.atmo else "no atmosphere")
            state = "landed" if self.landed else "nearby"
            out.append(("PLANET", "head", {"right": state.upper()}))
            out.append((b.name or name, "title"))
            if info:
                out.append((" · ".join(info), "normal"))
            flags = []
            if b.scanned:
                if not b.was_discovered:
                    flags.append("first discovery!")
                if not b.was_mapped and b.mapped:
                    flags.append("first mapped!")
                if (self.address, b.id) in self.own_footfall and not b.was_footfalled:
                    flags.append("your first footfall: ×5 exobio")
                elif not b.was_footfalled:
                    flags.append("FIRST FOOTFALL possible ×5 exobio")
                elif b.landable:
                    flags.append("already footfalled")
            if flags:
                out.append((" · ".join(flags), "good" if not b.was_footfalled or not b.was_discovered else "dim"))
            if b.bio_count or b.species:
                done = [s for s, r in b.species.items() if r["stage"] >= 3]
                out.append((f"Bio: {len(done)}/{max(b.bio_count, len(b.species))} species complete"
                            + ("" if b.mapped or b.genuses else " · DSS for genera"), "normal"))
                mult = FIRST_FOOTFALL_MULT if (b.scanned and not b.was_footfalled) else 1
                known_genus = set()
                total = 0
                for sp, r in b.species.items():
                    known_genus.add(r["genus"])
                    val = species_value(sp, r["genus"]) * mult
                    total += val if r["stage"] >= 3 else 0
                    out.append((f"{sp} · {fmt_cr(val)}", "good" if r["stage"] >= 3 else "normal",
                                {"pips": min(3, r["stage"])}))
                for g in b.genuses:
                    if g not in known_genus:
                        out.append((f"{g} (not scanned yet, {genus_range(g)} m)", "dim", {"pips": 0}))
                pending = sum(species_value(sp, r["genus"]) * mult for sp, r in b.species.items() if r["stage"] < 3)
                if total or pending:
                    out.append((f"Exobio here: {fmt_cr(total)} done"
                                + (f" · {fmt_cr(pending)} in progress" if pending else ""), "normal"))
                # distance to previous sample
                sp = self.last_sampling
                if sp and sp in b.species and self.lat is not None:
                    r = b.species[sp]
                    if 0 < r["stage"] < 3 and r["samples"]:
                        radius = self.status_radius or b.radius
                        need = genus_range(r["genus"], sp)
                        if radius and need:
                            d = min(haversine_m(self.lat, self.lon, la, lo, radius) for la, lo in r["samples"])
                            ok = d >= need
                            out.append((f"→ {sp}: {d:.0f} m / {need} m from last sample "
                                        + ("✔ far enough" if ok else "✖ too close"), "good" if ok else "warn"))
            elif b.scanned and b.landable:
                out.append(("No bio signals known" + ("" if b.mapped else " (FSS/DSS?)"), "dim"))
        return out


def parse_line(line: str):
    import json
    line = line.strip()
    if not line:
        return None
    try:
        return json.loads(line)
    except ValueError:
        return None


def replay_file(state: ExoState, path: str):
    """Read a journal file (read-only) and build up the state."""
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            e = parse_line(line)
            if e:
                state.journal(e)


_JOURNAL_RE = re.compile(r"^Journal\..*\.log$")


def all_journals(folder: str):
    import os
    try:
        files = [os.path.join(folder, f) for f in os.listdir(folder) if _JOURNAL_RE.match(f)]
    except OSError:
        return []
    files.sort(key=os.path.getmtime)
    return files


def latest_journal(folder: str):
    import os
    try:
        files = [f for f in os.listdir(folder) if _JOURNAL_RE.match(f)]
    except OSError:
        return None
    if not files:
        return None
    files.sort(key=lambda f: os.path.getmtime(os.path.join(folder, f)))
    return os.path.join(folder, files[-1])


# ---------------------------------------------------------------------------
# Structured data for the dashboard bar
# ---------------------------------------------------------------------------
def _now_unix():
    import time
    return time.time()


HULL_DAMAGED = 0.995               # below this the hull counts as damaged
HULL_AMBER, HULL_RED = 0.8, 0.5    # hull integrity below these: amber, red
HOLD_AMBER, HOLD_RED = 0.75, 0.9   # cargo hold at least this full: amber, red
REFUEL_MIN_T = 0.5                 # fuel to take on before "no refuel here" counts

# kind: (tile key in settings, severity), in the order the warnings row shows them
WARNINGS = {
    "honk": ("w_honk", "amber"),                  # no discovery scan in this system yet
    "last_chance": ("alerts", "red"),             # next scoopable star on the route is out of range
    "last_star": ("alerts", "amber"),             # this is the last scoopable star of the route
    "no_scoop_in_range": ("alerts", "red"),       # no scoopable star within reach
    "no_repair": ("w_repair", "red"),             # docked, hull damaged, station cannot repair
    "no_refuel": ("w_refuel", "red"),             # docked, fuel to take on, station has no refuel
    "first_footfall": ("p_footfall", "good"),     # nobody has set foot on this planet yet (exobio x5)
}


def hull_level(hull) -> str | None:
    """Severity of the hull integrity (0..1): None, "amber" or "red"."""
    if hull is None:
        return None
    return "red" if hull < HULL_RED else ("amber" if hull < HULL_AMBER else None)


def hold_level(frac) -> str | None:
    """Severity of how full the cargo hold is (0..1): None, "amber" or "red"."""
    return "red" if frac >= HOLD_RED else ("amber" if frac >= HOLD_AMBER else None)


def warnings(st: ExoState, d: dict) -> list[dict]:
    """What needs attention now, for the warnings row: [{"kind", "key", "severity", "value"}].
    Built from the rest of hud_data `d`, so a hidden row (show_system etc.) hides its warnings too."""
    out = []

    def add(kind, value=None):
        key, sev = WARNINGS[kind]
        out.append({"kind": kind, "key": key, "severity": sev, "value": value})
    flying = st.flying_ship()   # scoop, fuel and honk warnings only matter while you fly the ship
    sy = d.get("system")
    if sy and not sy["honked"] and flying:
        add("honk")
    ri = d.get("route")
    if ri and flying:
        fuel = ri.get("fuel")
        if ri.get("last_chance"):
            add("last_chance")
        elif ri.get("last_scoopable"):
            add("last_star")
        elif ri.get("next_scoop") and ri.get("need_to_next_scoop") is not None and fuel is not None \
                and ri["need_to_next_scoop"] > fuel:
            add("no_scoop_in_range")
    sh = d.get("ship") or {}
    if sh.get("docked"):   # docked where you cannot fix what you need
        hull = sh.get("hull")
        if hull is not None and hull < HULL_DAMAGED and not sh.get("repair"):
            add("no_repair", hull)
        fm = sh.get("fuel_missing") or 0
        if fm >= REFUEL_MIN_T and not sh.get("refuel"):
            add("no_refuel", fm)
    pl = d.get("planet")
    if pl and pl.get("footfall"):
        add("first_footfall")
    return out


def hud_data(st: ExoState, show_system=True, show_planet=True, show_route=True) -> dict:
    d: dict = {"system": None, "route": None, "planet": None, "scoop": st.scoop_info(),
               "missions": st.mission_info(), "station": st.station_info(),
               "hold": st.hold(), "ship": st.ship_info(),
               "unsold": {"carto": sum(st.unsold_carto.values()), "bio": sum(v for _, v in st.unsold_bio),
                          "bio_n": len(st.unsold_bio), "vouchers": sum(st.vouchers.values())}}
    # the split shown next to the total: only the parts you actually have
    d["unsold"]["split"] = [(k, d["unsold"][k]) for k in ("carto", "bio", "vouchers") if d["unsold"][k] > 0]
    if not st.system:
        d["warnings"] = warnings(st, d)
        return d
    bodies = [b for b in st.bodies.values() if b.scanned]
    if show_system:
        star_entry = None
        for r in st.route:
            if r.get("SystemAddress") == st.address:
                star_entry = r.get("StarClass")
        star_cls = st.star_class or (star_entry or "")
        n, total = len(bodies), st.body_count
        bio_bodies = [b for b in st.bodies.values() if b.bio_count]
        exo = 0
        for b in st.bodies.values():
            for sp, r in b.species.items():
                if r["stage"] >= 3:
                    exo += species_value(sp, r["genus"]) * (FIRST_FOOTFALL_MULT if not b.was_footfalled else 1)
        value_now = sum(b.value() for b in bodies)
        value_full = sum(b.value(assume_mapped=not b.is_star and not b.mapped and b.worth_mapping()) for b in bodies)
        special = []
        for b in st.bodies.values():
            if b.cls in ("Earthlike body", "Water world", "Ammonia world"):
                special.append(SHORT_CLASS[b.cls])
            elif b.terraformable:
                special.append("TF")
        d["system"] = {
            "name": st.system, "star": star_cls,
            "scoopable": is_scoopable(star_cls) if star_cls else None,
            "scanned": n, "total": total, "complete": bool(total and (st.all_found or n >= total)),
            "honked": total is not None,
            "new": sum(1 for b in bodies if not b.was_discovered),
            "bio_signals": sum(b.bio_count for b in bio_bodies), "bio_bodies": len(bio_bodies),
            "value": value_now + exo, "value_full": value_full + exo, "special": special,
            "edsm_value": st.edsm_values.get(st.address),
            "bio_total": None,
            # the other stars you scanned here (not the arrival star), nearest first
            "other_stars": [{"cls": b.cls, "scoopable": is_scoopable(b.cls)}
                            for b in sorted((b for b in bodies if b.is_star and b.dist_ls > 0),
                                            key=lambda b: b.dist_ls)],
        }
        # what the bio still open in this system is worth together (bodies not finished yet)
        lo_t = hi_t = li_t = n_t = 0
        for b in bio_bodies:
            done = sum(1 for r in b.species.values() if r["stage"] >= 3)
            if done >= b.bio_count:
                continue
            pv = predict_value(b)
            if pv and pv[1] > 0:
                lo_t, hi_t, li_t, n_t = lo_t + pv[0], hi_t + pv[1], li_t + pv[3], n_t + 1
        if n_t:
            d["system"]["bio_total"] = {"lo": lo_t, "hi": hi_t, "likely": li_t, "n": n_t}
        # all bio bodies, most likely value first; finished bodies last
        bl = []
        for b in bio_bodies:
            done = sum(1 for r in b.species.values() if r["stage"] >= 3)
            pv = predict_value(b)
            bl.append({"name": b.short_name(st.system), "n": b.bio_count, "done": done >= b.bio_count,
                       "hi": pv[1] if pv else 0, "lo": pv[0] if pv else 0, "likely": pv[3] if pv else 0})
        bl.sort(key=lambda x: (x["done"], -x["likely"], x["name"]))
        d["system"]["bio_list"] = bl
    if show_route:
        ri = st.route_info()
        if ri:
            ri = dict(ri)
            ri["fuel"] = st.fuel_main
            ri["tank"] = st.tank
            d["route"] = ri
    b = st.current_body()
    # a body you did not scan yourself: its physical data may come from EDSM (the row is then marked EDSM);
    # footfall, discovery and bio stay game data only
    eb = st.online_body(b) if b is not None and not b.scanned else None
    if show_planet and b is not None and not b.is_star and (b.scanned or b.bio_count or b.species or eb):
        ph = eb or b
        mult = FIRST_FOOTFALL_MULT if (b.scanned and not b.was_footfalled) else 1
        species = []
        known = set()
        for sp, r in b.species.items():
            known.add(r["genus"])
            species.append({"name": sp, "genus": r["genus"], "stage": min(3, r["stage"]),
                            "value": species_value(sp, r["genus"]) * mult})
        for g in b.genuses:
            if g not in known:
                species.append({"name": g, "genus": g, "stage": 0, "value": 0})
        sample = None
        sp = st.last_sampling
        if sp and sp in b.species and st.lat is not None:
            r = b.species[sp]
            radius = st.status_radius or ph.radius
            need = genus_range(r["genus"], sp)
            if 0 < r["stage"] < 3 and r["samples"] and radius and need:
                dist = min(haversine_m(st.lat, st.lon, la, lo, radius) for la, lo in r["samples"])
                near = min(r["samples"], key=lambda p: haversine_m(st.lat, st.lon, p[0], p[1], radius))
                sample = {"species": sp, "dist": dist, "need": need,
                          "bearing": bearing_deg(st.lat, st.lon, near[0], near[1]), "heading": st.heading}
        own_ff = (st.address, b.id) in st.own_footfall
        d["planet"] = {
            "name": b.short_name(st.system), "landed": st.landed, "source": "edsm" if eb else "game",
            "gravity": (ph.gravity / 9.80665) if ph.gravity else None, "temp": ph.temp or None,
            "atmo": bool(ph.atmo), "landable": ph.landable,
            "first_disc": b.scanned and not b.was_discovered,
            "first_footfall": b.scanned and b.landable and not b.was_footfalled and not own_ff,
            # True: nobody landed yet, False: footfall taken (also by you), None: unknown / not landable
            "footfall": (not b.was_footfalled and not own_ff) if (b.scanned and b.landable) else None,
            "bio": max(b.bio_count, len(b.species)),
            "done": sum(1 for s in species if s["stage"] >= 3),
            "species": species, "sample": sample,
            "exo_done": sum(s["value"] for s in species if s["stage"] >= 3),
            "exo_pending": sum(s["value"] for s in species if 0 < s["stage"] < 3),
            "pred": predict_value(b),
            "atmo_type": ph.atmo_type, "atmo_text": ph.atmo, "pressure": ph.pressure,
            "orbit_s": ph.orbital_period, "rot_s": ph.rotation_period, "tidal": ph.tidal_lock,
            "solar_day": st.solar_day(ph), "calibrated": st.body_key(b) in st.calibrations,
            "local_time": st.local_time(ph, st.calibrations.get(st.body_key(b)), _now_unix(), st.lon),
            "dist_ls": ph.dist_ls, "volcanism": ph.volcanism,
            "rare": sorted(((n, p) for n, p in ph.materials.items() if n.lower() in RARE_MATS),
                           key=lambda kv: (-RARE_MATS[kv[0].lower()], -kv[1]))[:2],
        }
    d["warnings"] = warnings(st, d)
    return d


# ---------------------------------------------------------------------------
# Species prediction (indicative) based on atmosphere, temperature,
# gravity, planet type and volcanism.
# ---------------------------------------------------------------------------
_ATM = {
    "CarbonDioxide": "CO2", "CarbonDioxideRich": "CO2", "Ammonia": "NH3", "AmmoniaRich": "NH3",
    "Argon": "Ar", "ArgonRich": "Ar", "Methane": "CH4", "MethaneRich": "CH4", "Neon": "Ne", "NeonRich": "Ne",
    "Nitrogen": "N2", "Oxygen": "O2", "SulphurDioxide": "SO2", "Water": "H2O", "WaterRich": "H2O",
    "Helium": "He",
}
_BT = {"Rocky body": "R", "High metal content body": "H", "Icy body": "I", "Rocky ice body": "RI",
       "Metal rich body": "M"}
ANY = None
# species: (atmospheres or ANY, tmin, tmax, gmax, planet types or ANY, volcanism keyword or None/"any")
SPECIES_RULES = {
    "Aleoida Arcus": (["CO2"], 175, 180, .27, "R H", None),
    "Aleoida Coronamus": (["CO2"], 180, 190, .27, "R H", None),
    "Aleoida Gravis": (["CO2"], 190, 196, .27, "R H", None),
    "Aleoida Laminiae": (["NH3"], 0, 999, .27, "R H", None),
    "Aleoida Spica": (["NH3"], 0, 999, .27, "R H", None),
    "Bacterium Aurasus": (["CO2"], 145, 400, 99, ANY, None),
    "Bacterium Nebulus": (["He"], 0, 999, 99, ANY, None),
    "Bacterium Scopulum": (["Ar", "CH4", "N2", "Ne"], 0, 999, 99, ANY, "carbon methane"),
    "Bacterium Acies": (["Ne"], 0, 999, 99, ANY, None),
    "Bacterium Omentum": (["Ne"], 0, 999, 99, ANY, "nitrogen ammonia"),
    "Bacterium Verrata": (["Ne"], 0, 999, 99, ANY, "water"),
    "Bacterium Vesicula": (["Ar"], 0, 999, 99, ANY, None),
    "Bacterium Alcyoneum": (["NH3"], 0, 999, 99, ANY, None),
    "Bacterium Tela": (ANY, 0, 999, 99, ANY, "any"),
    "Bacterium Volu": (["O2"], 0, 999, 99, ANY, None),
    "Bacterium Bullaris": (["CH4"], 0, 999, 99, ANY, None),
    "Bacterium Informem": (["N2"], 0, 999, 99, ANY, None),
    "Bacterium Cerbrus": (["H2O", "SO2"], 0, 999, 99, ANY, None),
    "Cactoida Cortexum": (["CO2"], 180, 196, .27, "R H", None),
    "Cactoida Lapis": (["NH3"], 0, 999, .27, "R H", None),
    "Cactoida Peperatis": (["NH3"], 0, 999, .27, "R H", None),
    "Cactoida Pullulanta": (["CO2"], 180, 196, .27, "R H", None),
    "Cactoida Vermis": (["H2O"], 0, 999, .27, "R H", None),
    "Clypeus Lacrimam": (["CO2", "H2O"], 190, 999, .27, "R H", None),
    "Clypeus Margaritus": (["CO2", "H2O"], 190, 999, .27, "R H", None),
    "Clypeus Speculumi": (["CO2", "H2O"], 190, 999, .27, "R H", "far"),
    "Concha Aureolas": (["NH3"], 0, 999, .27, "R H", None),
    "Concha Biconcavis": (["N2"], 0, 999, .27, "R H", None),
    "Concha Labiata": (["CO2"], 0, 190, .27, "R H", None),
    "Concha Renibus": (["CO2", "H2O"], 180, 196, .27, "R H", None),
    "Electricae Pluma": (["He", "Ne", "Ar"], 0, 999, .27, "I", None),
    "Electricae Radialem": (["He", "Ne", "Ar"], 0, 999, .27, "I", None),
    "Fonticulua Campestris": (["Ar"], 0, 999, .27, "I RI", None),
    "Fonticulua Upupam": (["Ar"], 0, 999, .27, "I RI", None),
    "Fonticulua Lapida": (["N2"], 0, 999, .27, "I RI", None),
    "Fonticulua Fluctus": (["O2"], 0, 999, .27, "I RI", None),
    "Fonticulua Segmentatus": (["Ne"], 0, 999, .27, "I RI", None),
    "Fonticulua Digitos": (["CH4"], 0, 999, .27, "I RI", None),
    "Frutexa Acus": (["CO2"], 0, 196, .27, "R", None),
    "Frutexa Collum": (["SO2"], 0, 999, .27, "R H", None),
    "Frutexa Fera": (["CO2"], 0, 196, .27, "R", None),
    "Frutexa Flabellum": (["NH3"], 0, 999, .27, "R", None),
    "Frutexa Flammasis": (["NH3"], 0, 999, .27, "R", None),
    "Frutexa Metallicum": (["CO2", "NH3", "H2O"], 0, 999, .27, "H", None),
    "Frutexa Sponsae": (["H2O"], 0, 999, .27, "R", None),
    "Fumerola Aquatis": (ANY, 0, 999, .27, "I RI", "water"),
    "Fumerola Carbosis": (ANY, 0, 999, .27, "I RI", "carbon methane"),
    "Fumerola Extremus": (ANY, 0, 999, .27, "R H RI", "silicate metallic rocky"),
    "Fumerola Nitris": (ANY, 0, 999, .27, "I RI", "nitrogen ammonia"),
    "Fungoida Bullarum": (["Ar", "N2"], 0, 999, .27, ANY, None),
    "Fungoida Gelata": (["CO2", "H2O"], 180, 999, .27, "R H", None),
    "Fungoida Setisis": (["NH3", "CH4"], 0, 999, .27, "R H RI", None),
    "Fungoida Stabitis": (["CO2", "H2O"], 0, 999, .27, "R H", None),
    "Osseus Cornibus": (["CO2"], 180, 196, .27, "R H", None),
    "Osseus Discus": (["H2O", "NH3", "CH4", "Ar"], 0, 999, .27, "R H RI", None),
    "Osseus Fractus": (["CO2"], 180, 190, .27, "R H", None),
    "Osseus Pellebantus": (["CO2"], 190, 198, .27, "R H", None),
    "Osseus Pumice": (["Ar", "CH4", "N2"], 0, 999, .27, "R H RI", None),
    "Osseus Spiralis": (["NH3"], 0, 999, .27, "R H", None),
    "Recepta Conditivus": (["SO2"], 0, 999, .27, "I RI", None),
    "Recepta Deltahedronix": (["SO2"], 0, 999, .27, "R H", None),
    "Recepta Umbrux": (["SO2"], 0, 999, .27, ANY, None),
    "Stratum Araneamus": (["SO2"], 165, 999, .6, "R", None),
    "Stratum Cucumisis": (["SO2", "CO2"], 190, 999, .6, "R", None),
    "Stratum Excutitus": (["SO2", "CO2"], 165, 190, .6, "R", None),
    "Stratum Frigus": (["SO2", "CO2"], 190, 999, .6, "R", None),
    "Stratum Laminamus": (["NH3"], 165, 999, .6, "R", None),
    "Stratum Limaxus": (["SO2", "CO2"], 165, 190, .6, "R", None),
    "Stratum Paleas": (["CO2", "NH3", "H2O", "O2"], 165, 999, .6, "R", None),
    "Stratum Tectonicas": (["CO2", "NH3", "Ar", "O2", "SO2", "H2O"], 165, 999, .6, "H", None),
    "Tubus Cavas": (["CO2"], 0, 999, .15, "R", None),
    "Tubus Compagibus": (["CO2"], 0, 999, .15, "R H", None),
    "Tubus Conifer": (["CO2"], 0, 999, .15, "R H", None),
    "Tubus Rosarium": (["NH3"], 0, 999, .15, "R H", None),
    "Tubus Sororibus": (["CO2", "NH3"], 0, 999, .15, "H", None),
    "Tussock Albata": (["CO2"], 175, 180, .27, "R H", None),
    "Tussock Capillum": (["Ar", "CH4"], 0, 999, .27, "R RI", None),
    "Tussock Caputus": (["CO2"], 181, 190, .27, "R H", None),
    "Tussock Catena": (["NH3"], 0, 999, .27, "R H", None),
    "Tussock Cultro": (["NH3"], 0, 999, .27, "R H", None),
    "Tussock Divisa": (["NH3"], 0, 999, .27, "R H", None),
    "Tussock Ignis": (["CO2"], 160, 170, .27, "R H", None),
    "Tussock Pennata": (["CO2"], 145, 155, .27, "R H", None),
    "Tussock Pennatis": (["CO2"], 0, 196, .27, "R H", None),
    "Tussock Propagito": (["CO2"], 0, 196, .27, "R H", None),
    "Tussock Serrati": (["CO2"], 170, 175, .27, "R H", None),
    "Tussock Stigmasis": (["SO2"], 0, 999, .27, "R H", None),
    "Tussock Triticum": (["CO2"], 190, 196, .27, "R H", None),
    "Tussock Ventusa": (["CO2"], 155, 160, .27, "R H", None),
    "Tussock Virgam": (["H2O"], 0, 999, .27, "R H", None),
}


def _genus_of(species: str) -> str:
    return species.split(" ")[0]


def predict_species(b: "Body", tolerance=3.0):
    """List of possible species for a body (indicative)."""
    if not b.scanned or b.is_star or not b.landable:
        return []
    atm = _ATM.get(b.atmo_type.replace(" ", ""), None) if b.atmo_type else None
    if atm is None:
        return []
    g = (b.gravity or 0) / 9.80665
    t = b.temp or 0
    bt = _BT.get(b.cls, "?")
    volc = (b.volcanism or "").lower()
    out = []
    for sp, (atms, tmin, tmax, gmax, bts, vreq) in SPECIES_RULES.items():
        if atms is not ANY and atm not in atms:
            continue
        if not (tmin - tolerance <= t <= tmax + tolerance):
            continue
        if g > gmax + 0.02:
            continue
        if bts is not ANY and bt not in bts.split():
            continue
        if vreq == "far":
            if (b.dist_ls or 0) < 2500:
                continue
        elif vreq == "any":
            if not volc:
                continue
        elif vreq:
            if not volc or not any(w in volc for w in vreq.split()):
                continue
        out.append(sp)
    return out


COMMON_GENUS = "Bacterium"   # by far the most common genus: on nearly every bio body where it can grow


def predict_value(b: "Body"):
    """(low, high, {genus: [species]}, likely) for the bio on a body, or None.
    low/high are the extremes (a species you scanned is the only one of its genus); likely takes
    the median species of each genus and, before a DSS tells which genera are there, Bacterium
    (if it can grow here) plus the average other genus that can occur here for the remaining
    signals (not the most valuable ones)."""
    n = b.bio_count
    if not n:
        return None
    cands = predict_species(b)
    by_genus: dict[str, list[str]] = {}
    for sp in cands:
        by_genus.setdefault(_genus_of(sp), []).append(sp)
    known = [g.split(" ")[0] for g in b.genuses]
    if known:
        sel = {g: by_genus.get(g) or [s for s in SPECIES_RULES if _genus_of(s) == g] for g in known}
    else:
        sel = by_genus
    for sp, rec in b.species.items():   # a species you scanned settles its genus
        sel[rec.get("genus") or _genus_of(sp)] = [sp]
    if not sel:
        return None
    mult = FIRST_FOOTFALL_MULT if (b.scanned and not b.was_footfalled) else 1
    ranges, medians = [], {}
    for g, sps in sel.items():
        vals = [species_value(s) for s in sps] or [species_value("", g)]
        ranges.append((min(vals) * mult, max(vals) * mult))
        medians[g] = statistics.median(vals) * mult
    if known:
        lo = sum(r[0] for r in ranges)
        hi = sum(r[1] for r in ranges)
        likely = sum(medians.values())
    else:
        k = min(n, len(ranges))
        lo = sum(sorted(r[0] for r in ranges)[:k])
        hi = sum(sorted((r[1] for r in ranges), reverse=True)[:k])
        # one signal is almost always the common genus when it can grow here; the rest an average genus
        sure = [medians.pop(COMMON_GENUS)] if COMMON_GENUS in medians else []
        rest = list(medians.values())
        likely = sum(sure) + ((k - len(sure)) * sum(rest) / len(rest) if rest else 0)
    return lo, hi, sel, round(likely)
