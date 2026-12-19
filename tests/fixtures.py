"""Synthetic journal data for tests and demo screenshots.

Everything here is made up: system names, bodies, missions and positions do not
come from a real commander's journal. Keep it that way (see AGENTS.md).
"""
from __future__ import annotations

SYS_A = {"name": "Demo Sector AB-C d1-2", "addr": 1111111111}
SYS_B = {"name": "Demo Sector XY-Z b3-4", "addr": 2222222222}
SYS_C = {"name": "Demo Sector QR-S c5-6", "addr": 3333333333}


def ts(minute: int, second: int = 0) -> str:
    return f"3310-01-01T12:{minute:02d}:{second:02d}Z"


def fsdjump(sys, minute, dist=34.5, fuel_used=4.3, fuel_level=80.0):
    return {"timestamp": ts(minute), "event": "FSDJump", "StarSystem": sys["name"], "SystemAddress": sys["addr"],
            "StarPos": [0, 0, 0], "JumpDist": dist, "FuelUsed": fuel_used, "FuelLevel": fuel_level}


def loadout(minute, ship_id=7, fsd="int_hyperdrive_size5_class5", max_jump=55.0):
    return {"timestamp": ts(minute), "event": "Loadout", "Ship": "explorer", "ShipID": ship_id,
            "FuelCapacity": {"Main": 32.0, "Reserve": 0.5}, "MaxJumpRange": max_jump,
            "Modules": [{"Slot": "FrameShiftDrive", "Item": fsd}]}


def route_from(stars):
    """NavRoute entries from [(class, x)], starting in SYS_A; positions on a line, x in ly."""
    return [{"StarSystem": SYS_A["name"] if i == 0 else f"Demo Sector RT-{i} a{i}",
             "SystemAddress": SYS_A["addr"] if i == 0 else 9100 + i,
             "StarPos": [float(x), 0.0, 0.0], "StarClass": cls} for i, (cls, x) in enumerate(stars)]


def star_scan(sys, minute, star_type="K", subclass=3, discovered=True, body_id=0, suffix="A", dist=0.0):
    return {"timestamp": ts(minute, 5 + body_id), "event": "Scan", "ScanType": "AutoScan",
            "BodyName": f"{sys['name']} {suffix}", "BodyID": body_id, "StarSystem": sys["name"],
            "SystemAddress": sys["addr"], "DistanceFromArrivalLS": dist,
            "StarType": star_type, "Subclass": subclass, "StellarMass": 0.8, "Radius": 5e8,
            "WasDiscovered": discovered, "WasMapped": False}


def companion_stars():
    """Three more stars in SYS_A: one you can scoop, a white dwarf and a brown dwarf (farthest first)."""
    s = SYS_A
    return [star_scan(s, 9, "T", 6, body_id=22, suffix="D", dist=91000.0),
            star_scan(s, 9, "M", 2, body_id=20, suffix="B", dist=1200.0),
            star_scan(s, 9, "DA", 5, body_id=21, suffix="C", dist=48000.0)]


def planet_scan(sys, minute, body_id, suffix, cls="High metal content body", atmo_type="CarbonDioxide",
                atmo="thin carbon dioxide atmosphere", temp=185.0, gravity_g=0.12, landable=True,
                terraform="", discovered=True, footfalled=False, volcanism="", mass=0.05,
                rotation=180000.0, orbit=900000.0, tidal=False, parents=None):
    return {"timestamp": ts(minute, 10 + body_id), "event": "Scan", "ScanType": "Detailed",
            "BodyName": f"{sys['name']} {suffix}", "BodyID": body_id,
            "Parents": parents or [{"Star": 0}],
            "StarSystem": sys["name"], "SystemAddress": sys["addr"], "DistanceFromArrivalLS": 450.0,
            "TidalLock": tidal, "TerraformState": terraform, "PlanetClass": cls, "Atmosphere": atmo,
            "AtmosphereType": atmo_type, "Volcanism": volcanism, "MassEM": mass, "Radius": 2_000_000.0,
            "SurfaceGravity": gravity_g * 9.80665, "SurfaceTemperature": temp, "SurfacePressure": 1500.0,
            "Landable": landable,
            "Materials": [{"Name": "iron", "Percent": 20.0}, {"Name": "polonium", "Percent": 1.1}],
            "OrbitalPeriod": orbit, "RotationPeriod": rotation, "WasDiscovered": discovered,
            "WasMapped": False, "WasFootfalled": footfalled}


def scenario_exploration():
    """A system with an honk, a few scans, bio signals, DSS genera and a sampled species."""
    s = SYS_A
    ev = [
        {"timestamp": ts(0), "event": "Loadout", "Ship": "explorer", "FuelCapacity": {"Main": 32.0, "Reserve": 0.5},
         "Modules": [{"Slot": "FrameShiftDrive", "Item": "int_hyperdrive_size5_class5"}]},
        fsdjump(SYS_C, 1, dist=30.0, fuel_used=3.1),
        fsdjump(SYS_B, 2, dist=36.0, fuel_used=4.6),
        fsdjump(s, 3, dist=33.0, fuel_used=3.9, fuel_level=24.0),
        star_scan(s, 3),
        {"timestamp": ts(4), "event": "FSSDiscoveryScan", "Progress": 0.4, "BodyCount": 6, "NonBodyCount": 0,
         "SystemName": s["name"], "SystemAddress": s["addr"]},
        planet_scan(s, 5, 1, "1", discovered=False),
        planet_scan(s, 5, 2, "2", cls="Water world", atmo_type="", atmo="", landable=False, terraform="Terraformable",
                    discovered=False, mass=0.6, temp=290.0),
        planet_scan(s, 5, 3, "3", cls="Rocky body", atmo_type="", atmo="", temp=120.0),
        {"timestamp": ts(6), "event": "FSSBodySignals", "BodyName": s["name"] + " 1", "BodyID": 1,
         "SystemAddress": s["addr"], "Signals": [{"Type": "$SAA_SignalType_Biological;", "Count": 3}]},
        {"timestamp": ts(8), "event": "SAAScanComplete", "BodyName": s["name"] + " 1", "SystemAddress": s["addr"],
         "BodyID": 1, "ProbesUsed": 4, "EfficiencyTarget": 5},
        {"timestamp": ts(8, 1), "event": "SAASignalsFound", "BodyName": s["name"] + " 1", "SystemAddress": s["addr"],
         "BodyID": 1, "Signals": [{"Type": "$SAA_SignalType_Biological;", "Count": 3}],
         "Genuses": [{"Genus": "$Codex_Ent_Bacterial_Genus_Name;", "Genus_Localised": "Bacterium"},
                     {"Genus": "$Codex_Ent_Stratum_Genus_Name;", "Genus_Localised": "Stratum"},
                     {"Genus": "$Codex_Ent_Tussocks_Genus_Name;", "Genus_Localised": "Tussock"}]},
        {"timestamp": ts(9), "event": "ApproachBody", "StarSystem": s["name"], "SystemAddress": s["addr"],
         "Body": s["name"] + " 1", "BodyID": 1},
        {"timestamp": ts(10), "event": "Touchdown", "StarSystem": s["name"], "SystemAddress": s["addr"],
         "Body": s["name"] + " 1", "BodyID": 1, "OnPlanet": True, "OnStation": False,
         "Latitude": 10.0, "Longitude": 20.0, "PlayerControlled": True},
    ]
    for st_, minute in (("Log", 12), ("Sample", 14), ("Analyse", 16)):
        ev.append({"timestamp": ts(minute), "event": "ScanOrganic", "ScanType": st_,
                   "Genus": "$Codex_Ent_Bacterial_Genus_Name;", "Genus_Localised": "Bacterium",
                   "Species": "$Codex_Ent_Bacterial_01_Name;", "Species_Localised": "Bacterium Aurasus",
                   "SystemAddress": s["addr"], "Body": 1})
    ev.append({"timestamp": ts(18), "event": "ScanOrganic", "ScanType": "Log",
               "Genus": "$Codex_Ent_Stratum_Genus_Name;", "Genus_Localised": "Stratum",
               "Species": "$Codex_Ent_Stratum_07_Name;", "Species_Localised": "Stratum Tectonicas",
               "SystemAddress": s["addr"], "Body": 1})
    return ev


def status_on_foot(lat=10.004, lon=20.003, fuel=24.0, heading=90, body=None):
    return {"timestamp": ts(20), "event": "Status", "Flags": (1 << 21), "Flags2": 1, "GuiFocus": 0,
            "Fuel": {"FuelMain": fuel, "FuelReservoir": 0.4}, "Latitude": lat, "Longitude": lon,
            "Heading": heading, "BodyName": body or (SYS_A["name"] + " 1"), "PlanetRadius": 2_000_000.0}


def navroute(current=SYS_A):
    names = [current["name"], "Demo Sector AA-A h1", "Demo Sector BB-B g2", "Demo Sector CC-C f3", "Demo Target"]
    classes = ["K", "M", "TTS", "L", "G"]
    route = []
    for i, (n, c) in enumerate(zip(names, classes)):
        route.append({"StarSystem": n, "SystemAddress": current["addr"] if i == 0 else 9000 + i,
                      "StarPos": [i * 30.0, 0.0, 0.0], "StarClass": c})
    return route


def _in(minutes: int) -> str:
    import datetime as dt
    t = dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=minutes)
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def missions():
    return [
        {"timestamp": ts(1), "event": "MissionAccepted", "Name": "Mission_Courier", "LocalisedName":
         "Deliver data to Demo Port", "DestinationSystem": "Demo Target", "DestinationStation": "Demo Port",
         "Expiry": _in(5 * 60 + 12), "Reward": 250000, "MissionID": 1},
        {"timestamp": ts(1), "event": "MissionAccepted", "Name": "Mission_Delivery", "LocalisedName":
         "Deliver 8 units of Gold", "Commodity_Localised": "Gold", "Count": 8, "DestinationSystem":
         SYS_A["name"], "DestinationStation": "Demo Station", "Expiry": _in(47),
         "Reward": 1200000, "MissionID": 2},
        {"timestamp": ts(1), "event": "Cargo", "Vessel": "Ship",
         "Inventory": [{"Name": "gold", "Count": 8, "MissionID": 2}]},
    ]


def docked():
    """Docked at a made-up station in SYS_A that buys exploration and bio data."""
    return [
        {"timestamp": ts(30), "event": "Loadout", "Ship": "explorer", "HullHealth": 0.87, "CargoCapacity": 32,
         "FuelCapacity": {"Main": 32.0, "Reserve": 0.5},
         "Modules": [{"Slot": "FrameShiftDrive", "Item": "int_hyperdrive_size5_class5"}]},
        {"timestamp": ts(31), "event": "DockingGranted", "LandingPad": 7, "MarketID": 999000111,
         "StationName": "Demo Station", "StationType": "Coriolis"},
        {"timestamp": ts(32), "event": "Docked", "StationName": "Demo Station", "StationType": "Coriolis",
         "StarSystem": SYS_A["name"], "SystemAddress": SYS_A["addr"], "MarketID": 999000111,
         "StationFaction": {"Name": "Demo Sector Pioneers", "FactionState": "Expansion"},
         "StationGovernment_Localised": "Cooperative", "StationAllegiance": "Independent",
         "StationEconomy_Localised": "High Tech", "DistFromStarLS": 1234.5,
         "StationServices": ["dock", "commodities", "refuel", "repair", "rearm", "outfitting", "shipyard",
                             "exploration", "vistagenomics", "facilitator", "missions"],
         "LandingPads": {"Small": 4, "Medium": 6, "Large": 2}},
        {"timestamp": ts(32, 30), "event": "Cargo", "Vessel": "Ship", "Inventory": [
            {"Name": "gold", "Count": 8, "MissionID": 2},
            {"Name": "tritium", "Name_Localised": "Tritium", "Count": 12},
            {"Name": "bauxite", "Name_Localised": "Bauxite", "Count": 3}]},
    ]


def market():
    """Market.json for the made-up station (tritium sells, bauxite has no demand)."""
    return {"MarketID": 999000111, "StationName": "Demo Station", "Items": [
        {"Name": "$tritium_name;", "SellPrice": 51000, "Demand": 900, "DemandBracket": 2},
        {"Name": "$bauxite_name;", "SellPrice": 0, "Demand": 0, "DemandBracket": 0}]}


def extra_bio():
    """Two more bio bodies in SYS_A, for the bio list in demo screenshots."""
    s = SYS_A
    return [
        planet_scan(s, 9, 4, "4 a", atmo_type="SulphurDioxide", atmo="thin sulphur dioxide atmosphere",
                    temp=165.0, gravity_g=0.08, cls="Rocky body"),
        planet_scan(s, 9, 5, "5", atmo_type="Ammonia", atmo="thin ammonia atmosphere", temp=170.0, gravity_g=0.2),
        {"timestamp": ts(9, 30), "event": "FSSBodySignals", "BodyName": s["name"] + " 4 a", "BodyID": 4,
         "SystemAddress": s["addr"], "Signals": [{"Type": "$SAA_SignalType_Biological;", "Count": 2}]},
        {"timestamp": ts(9, 31), "event": "FSSBodySignals", "BodyName": s["name"] + " 5", "BodyID": 5,
         "SystemAddress": s["addr"], "Signals": [{"Type": "$SAA_SignalType_Biological;", "Count": 1}]},
    ]


def edsm_stations():
    """A made-up answer in the shape of EDSM's api-system-v1/stations."""
    return {"id": 1, "name": SYS_A["name"], "stations": [
        {"id": 7, "marketId": 999000222, "name": "Nowhere Hub", "type": "Outpost", "distanceToArrival": 880,
         "allegiance": "Independent", "government": "Democracy", "economy": "Extraction",
         "haveMarket": True, "haveShipyard": False, "haveOutfitting": True,
         "otherServices": ["Restock", "Refuel", "Repair", "Contacts", "Universal Cartographics", "Missions"],
         "controllingFaction": {"id": 3, "name": "Demo Free Traders"},
         "updateTime": {"information": "2026-11-30 12:00:00"}},
        {"id": 8, "name": "Broken Entry"}, "not a station"]}


def edsm_bodies():
    """A made-up answer in the shape of EDSM's api-system-v1/bodies (units as EDSM gives them)."""
    return {"id": 1, "name": SYS_A["name"], "bodies": [
        {"id": 70, "bodyId": 6, "name": SYS_A["name"] + " 6", "type": "Planet", "subType": "Rocky body",
         "parents": [{"Planet": 7}, {"Star": 0}], "distanceToArrival": 1200, "isLandable": True,
         "gravity": 0.31, "earthMasses": 0.04, "radius": 1800.0, "surfaceTemperature": 172,
         "surfacePressure": 0.02, "volcanismType": "No volcanism", "atmosphereType": "Thin Carbon dioxide",
         "terraformingState": "Not terraformable", "orbitalPeriod": 2.5, "rotationalPeriod": 2.5,
         "rotationalPeriodTidallyLocked": True,
         "materials": {"Iron": 19.5, "Polonium": 1.2, "Tin": 1.4}},
        {"id": 71, "bodyId": 7, "name": SYS_A["name"] + " 7", "type": "Planet", "subType": "Gas giant",
         "parents": [{"Star": 0}], "orbitalPeriod": 400.0, "atmosphereType": "No atmosphere"},
        {"id": 72, "bodyId": 0, "name": SYS_A["name"] + " A", "type": "Star", "subType": "K (Yellow-Orange) Star"},
        {"id": 73, "name": "No body id", "type": "Planet"}, "not a body"]}
