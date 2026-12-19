"""Tests for exo_core using synthetic journal data only.

Run with:  python -m pytest -q   (or:  python tests/test_core.py)
"""
from __future__ import annotations

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "FlightDeck"))
sys.path.insert(0, HERE)

import exo_core as c  # noqa: E402
import fixtures as fx  # noqa: E402


def build(events=None, status=True):
    st = c.ExoState()
    for e in events if events is not None else fx.scenario_exploration():
        st.journal(e)
    if status:
        st.status(fx.status_on_foot())
    return st


def test_system_counts():
    d = c.hud_data(build())["system"]
    assert d["name"] == fx.SYS_A["name"]
    assert (d["scanned"], d["total"]) == (4, 6)
    assert d["new"] == 2
    assert d["bio_signals"] == 3 and d["bio_bodies"] == 1
    assert d["scoopable"] is True
    assert d["value"] > 0 and d["value_full"] >= d["value"]


def test_other_stars_nearest_first_with_scoopable():
    assert c.hud_data(build())["system"]["other_stars"] == []   # only the arrival star scanned
    ev = fx.scenario_exploration() + fx.companion_stars()
    ev += [fx.fsdjump(fx.SYS_B, 30), fx.fsdjump(fx.SYS_A, 31)]   # still known after a revisit
    d = c.hud_data(build(ev))["system"]
    assert d["star"] == "K3" and d["scoopable"] is True
    assert d["other_stars"] == [{"cls": "M", "scoopable": True}, {"cls": "DA", "scoopable": False},
                                {"cls": "T", "scoopable": False}]


def test_revisit_keeps_earlier_scans():
    ev = fx.scenario_exploration()
    ev.append(fx.fsdjump(fx.SYS_B, 30))
    ev.append(fx.fsdjump(fx.SYS_A, 31))
    st = build(ev)
    assert c.hud_data(st)["system"]["scanned"] == 4


def test_exobio_progress_and_unsold():
    st = build()
    b = st.bodies[1]
    assert b.species["Bacterium Aurasus"]["stage"] == 3
    assert b.species["Stratum Tectonicas"]["stage"] == 1
    # first footfall possible -> x5
    assert st.unsold_bio == [("Bacterium Aurasus", 1_000_000 * 5)]
    st.journal({"timestamp": fx.ts(40), "event": "SellOrganicData",
                "BioData": [{"Species_Localised": "Bacterium Aurasus", "Value": 1_000_000, "Bonus": 4_000_000}]})
    assert st.unsold_bio == []


def test_prediction_respects_dss_genera():
    st = build()
    lo, hi, sel, likely = c.predict_value(st.bodies[1])
    assert set(sel) == {"Bacterium", "Stratum", "Tussock"}
    assert 0 < lo <= likely <= hi


def test_likely_value_is_median_species_per_known_genus():
    st = build()
    b = st.bodies[1]
    _, _, sel, likely = c.predict_value(b)
    mult = c.FIRST_FOOTFALL_MULT if not b.was_footfalled else 1
    medians = [sorted(c.species_value(s) for s in sps) for sps in sel.values()]
    expect = sum((v[(len(v) - 1) // 2] + v[len(v) // 2]) / 2 for v in medians) * mult
    assert likely == round(expect)


def test_estimate_marked_only_while_it_is_a_guess():
    assert c.fmt_estimate(41_100_000, 20_000_000, 60_000_000) == "≈41.1M"
    assert c.fmt_estimate(41_100_000, 41_100_000, 41_100_000) == "41.1M"
    # once every species on a body is known, the range is a single value: no '≈' any more
    st = build()
    b = st.bodies[1]
    lo, hi, _, likely = c.predict_value(b)
    assert lo < hi and c.fmt_estimate(likely, lo, hi).startswith("≈")
    b.species["Tussock Caputus"] = {"genus": "Tussock", "stage": 1, "samples": [], "variant": ""}
    lo, hi, _, likely = c.predict_value(b)
    assert lo == hi == likely and not c.fmt_estimate(likely, lo, hi).startswith("≈")


def test_likely_value_without_dss_is_not_the_optimistic_top():
    # bio signals from the FSS only: the genera are not known yet
    st = build([e for e in fx.scenario_exploration() + fx.extra_bio()
                if e["event"] not in ("SAASignalsFound", "ScanOrganic")])
    b = st.bodies[5]
    assert not b.genuses
    lo, hi, sel, likely = c.predict_value(b)
    assert len(sel) > b.bio_count   # more genera can occur than there are signals
    assert lo <= likely < hi
    mult = c.FIRST_FOOTFALL_MULT if not b.was_footfalled else 1
    meds = {g: c.statistics.median([c.species_value(s) for s in sps]) * mult for g, sps in sel.items()}
    # Bacterium can grow here: that is the one signal, not an average genus
    assert b.bio_count == 1 and c.COMMON_GENUS in sel
    assert likely == round(meds[c.COMMON_GENUS])
    # two signals: Bacterium plus the average of the other genera
    b.bio_count = 2
    rest = [v for g, v in meds.items() if g != c.COMMON_GENUS]
    assert c.predict_value(b)[3] == round(meds[c.COMMON_GENUS] + sum(rest) / len(rest))
    b.bio_count = 1
    # the bio list shows and sorts by it
    d = c.hud_data(st)["system"]
    open_ = [x for x in d["bio_list"] if not x["done"]]
    assert [x["likely"] for x in open_] == sorted((x["likely"] for x in open_), reverse=True)


def test_sample_distance_and_compass():
    st = build(status=False)
    st.status(fx.status_on_foot(lat=10.0, lon=20.0))
    st.journal({"timestamp": fx.ts(21), "event": "ScanOrganic", "ScanType": "Sample",
                "Genus_Localised": "Stratum", "Species_Localised": "Stratum Tectonicas",
                "SystemAddress": fx.SYS_A["addr"], "Body": 1})
    st.status(fx.status_on_foot(lat=10.02, lon=20.0, heading=0))
    smp = c.hud_data(st)["planet"]["sample"]
    assert smp["need"] == 500
    assert 600 < smp["dist"] < 800          # 0.02 deg on a 2000 km radius body ~ 698 m
    assert abs(smp["bearing"] - 180) < 1    # previous sample is due south


def test_route_and_fuel():
    st = build()
    st.route = fx.navroute()
    ri = st.route_info()
    assert ri["jumps"] == 4 and round(ri["ly"]) == 120
    assert ri["next_scoop"] == 1             # M star right after us
    assert ri["need_total"] > 0


def test_last_chance_warning():
    st = build()
    st.route = fx.navroute()
    for r in st.route[1:]:
        r["StarClass"] = "TTS"               # nothing scoopable ahead
    st.fuel_main = 5.0
    ri = st.route_info()
    assert ri["last_chance"] is True


def test_scoop_timer():
    st = build()
    st.tank = 32.0
    for i in range(6):
        st.status({"Flags": 1 << 11, "Fuel": {"FuelMain": 10 + 0.5 * i}}, now=100 + i)
    info = st.scoop_info(now=105)
    assert abs(info["rate"] - 0.5) < 1e-6
    assert abs(info["eta"] - (32 - 12.5) / 0.5) < 1e-6


def test_missions():
    ev = fx.missions() + fx.scenario_exploration()
    st = build(ev)
    mi = st.mission_info()
    assert mi["count"] == 2 and mi["cargo"] == 8
    assert mi["here"] == 1                    # the gold delivery goes to the current system
    st.journal({"timestamp": fx.ts(50), "event": "MissionCompleted", "MissionID": 2})
    assert st.mission_info()["count"] == 1


def test_solar_day_and_local_time():
    st = build()
    b = st.bodies[1]
    sd = st.solar_day(b)
    # 1/(1/P - 1/T) with P=180000 s, T=900000 s
    assert abs(sd - 1 / (1 / 180000 - 1 / 900000)) < 1e-6
    cal = {"t0": 0.0, "lon0": 20.0, "kind": "sunrise"}
    assert abs(st.local_time(b, cal, 0.0, 20.0) - 6.0) < 1e-9
    assert abs(st.local_time(b, cal, sd / 4, 20.0) - 12.0) < 1e-9


def test_value_formula_sanity():
    # an unmapped, already-discovered icy body is worth a few hundred credits
    assert 300 < c.planet_value("Icy body", 0.01, False, False) < 1000
    # first discovery multiplies by 2.6
    assert c.planet_value("Water world", 0.5, False, True) > 2 * c.planet_value("Water world", 0.5, False, False)


def test_station_row():
    st = build(fx.missions() + fx.scenario_exploration() + fx.docked())
    st.set_market(fx.market())
    st.status({"Flags": 1, "Flags2": 0, "Fuel": {"FuelMain": 21.0}})
    si = st.station_info()
    assert si["name"] == "Demo Station" and si["pad"] == 7
    assert si["has"]["uc"] and si["has"]["vg"] and not si["has"]["mattrader"]
    # all cartographic data is from this system: UC here will not buy it (20 ly rule)
    assert si["carto"] == 0 and si["carto_near"] > 0 and si["sell_here"] == si["bio"]
    st.unsold_carto[(4242, 1)] = 1000          # a far away system
    st.sys_pos[4242] = (500.0, 0.0, 0.0)
    st.unsold_carto[(4343, 1)] = 700           # 12 ly away: too close
    st.sys_pos[4343] = (12.0, 0.0, 0.0)
    si = st.station_info()
    assert si["carto"] == 1000 and si["sell_here"] == 1000 + si["bio"]
    assert abs(si["hull"] - 0.87) < 1e-9 and round(si["fuel_missing"]) == 11
    assert si["hold"] == (23, 32)   # from the Cargo inventory (8 mission + 15 other)
    cg = si["cargo"]  # mission cargo (gold) is excluded
    assert cg["count"] == 15 and cg["sellable"] == 12 and cg["no_demand"] == 3 and cg["value"] == 12 * 51000
    st.journal({"timestamp": fx.ts(40), "event": "RepairAll", "Cost": 1000})
    assert st.station_info()["hull"] == 1.0
    st.journal({"timestamp": fx.ts(41), "event": "Undocked", "StationName": "Demo Station"})
    assert st.station_info() is None


def test_target_station():
    st = build(fx.scenario_exploration() + fx.docked())
    st.journal({"timestamp": fx.ts(41), "event": "Undocked", "StationName": "Demo Station"})
    assert st.station_info() is None
    addr = fx.SYS_A["addr"]
    # a station you visited before: services from that visit, no pad number, largest pad
    st.status({"Flags": 1, "Destination": {"System": addr, "Body": 9, "Name": "Demo Station"}})
    si = st.station_info()
    assert si["target"] and si["source"] == "visit" and si["known"]
    assert si["pad"] is None and si["max_pad"] == "L" and si["has"]["uc"] and si["has"]["vg"]
    assert st.wants_online() is None
    # a body or a station in another system is not a station target
    body = next(iter(st.bodies.values())).name
    st.status({"Flags": 1, "Destination": {"System": addr, "Body": 1, "Name": body}})
    assert st.station_info() is None
    st.status({"Flags": 1, "Destination": {"System": 42, "Body": 0, "Name": "Far Away Port"}})
    assert st.station_info() is None and st.wants_online() is None
    # an unknown station: only its FSS signal until EDSM answers
    st.journal({"timestamp": fx.ts(42), "event": "FSSSignalDiscovered", "SystemAddress": addr,
                "SignalName": "Nowhere Hub", "SignalType": "Outpost", "IsStation": True})
    st.status({"Flags": 1, "Destination": {"System": addr, "Body": 12, "Name": "Nowhere Hub"}})
    si = st.station_info()
    assert si["source"] == "signal" and not si["known"] and si["max_pad"] == "M"
    assert st.wants_online() == (addr, fx.SYS_A["name"])
    st.set_online_stations(addr, fx.edsm_stations())
    si = st.station_info()
    assert si["source"] == "edsm" and si["known"] and si["type"] == "Outpost" and si["max_pad"] == "M"
    assert si["has"]["uc"] and not si["has"]["vg"] and si["has"]["refuel"] and si["has"]["rearm"]
    assert si["faction"] == "Demo Free Traders" and si["dist_ls"] == 880
    assert st.wants_online() is None
    # a fleet carrier you docked at before, now in this system and targeted by its full name
    st.journal({"timestamp": fx.ts(43), "event": "Docked", "StationName": "Q7X-2LB", "StationType": "FleetCarrier",
                "StarSystem": "Elsewhere", "SystemAddress": 77, "MarketID": 3700000001,
                "StationServices": ["dock", "refuel", "repair", "exploration"], "LandingPads": {"Large": 8}})
    st.journal({"timestamp": fx.ts(44), "event": "Undocked", "StationName": "Q7X-2LB"})
    st.status({"Flags": 1, "Destination": {"System": addr, "Body": 13, "Name": "DEMO HAULER Q7X-2LB"}})
    si = st.station_info()
    assert si["target"] and si["type"] == "FleetCarrier" and si["has"]["uc"] and si["max_pad"] == "L"
    # no target, no row
    st.status({"Flags": 1})
    assert st.station_info() is None


def test_footfall_state():
    st = build()
    assert c.hud_data(st)["planet"]["footfall"] is True
    st.bodies[1].was_footfalled = True
    assert c.hud_data(st)["planet"]["footfall"] is False
    st.bodies[1].landable = False
    assert c.hud_data(st)["planet"]["footfall"] is None
    # a settlement on the body: the game's WasFootfalled flag is not trusted, also after a rescan
    st = build()
    st.journal({"timestamp": fx.ts(50), "event": "ApproachSettlement", "Name": "Demo Outpost", "BodyID": 1,
                "SystemAddress": fx.SYS_A["addr"], "BodyName": st.bodies[1].name})
    assert c.hud_data(st)["planet"]["footfall"] is False
    st.journal(fx.planet_scan(fx.SYS_A, 51, 1, "1", discovered=False))
    assert c.hud_data(st)["planet"]["footfall"] is False
    # a populated (or colonised) system: WasFootfalled false is not trusted before you reach a settlement
    ev = fx.scenario_exploration()
    ev = [dict(e, Population=12000) if e["event"] == "FSDJump" and e["SystemAddress"] == fx.SYS_A["addr"] else e
          for e in ev]
    st = build(ev)
    assert c.hud_data(st)["planet"]["footfall"] is False
    assert "first_footfall" not in _kinds(st)
    # stepping out yourself takes it too, but what you analyse there still earns the x5 bonus
    st = build()
    st.journal({"timestamp": fx.ts(52), "event": "Disembark", "SRV": False, "OnPlanet": True, "BodyID": 1,
                "SystemAddress": fx.SYS_A["addr"], "Body": st.bodies[1].name})
    assert c.hud_data(st)["planet"]["footfall"] is False
    st.journal({"timestamp": fx.ts(53), "event": "ScanOrganic", "ScanType": "Analyse", "Genus_Localised": "Stratum",
                "Species_Localised": "Stratum Tectonicas", "SystemAddress": fx.SYS_A["addr"], "Body": 1})
    assert ("Stratum Tectonicas", c.species_value("Stratum Tectonicas") * 5) in st.unsold_bio


def test_ship_info_and_edsm_value():
    st = build(fx.scenario_exploration() + fx.docked())
    st.status({"Flags": 1, "Fuel": {"FuelMain": 21.0}})
    sh = c.hud_data(st)["ship"]
    assert sh["docked"] and sh["repair"] and sh["refuel"] and abs(sh["hull"] - 0.87) < 1e-9
    assert round(sh["fuel_missing"]) == 11
    st.journal({"timestamp": fx.ts(41), "event": "Undocked", "StationName": "Demo Station"})
    sh = c.hud_data(st)["ship"]
    assert not sh["docked"] and sh["fuel_missing"] is None and abs(sh["hull"] - 0.87) < 1e-9
    # EDSM estimated value: asked once per system, shown with the system
    assert st.wants_value() == (fx.SYS_A["addr"], fx.SYS_A["name"])
    answer = {"name": fx.SYS_A["name"], "estimatedValue": 900000, "estimatedValueMapped": 3200000,
              "valuableBodies": []}
    st.set_edsm_value(fx.SYS_A["addr"], answer)
    assert st.wants_value() is None
    assert c.hud_data(st)["system"]["edsm_value"] == {"fss": 900000, "map": 3200000}
    assert c.edsm_value([]) is None and c.edsm_value({"estimatedValue": 0}) is None


def test_edsm_bodies_for_a_planet_you_did_not_scan():
    found = c.edsm_bodies(fx.edsm_bodies())
    assert sorted(found) == [6, 7]   # planets only; no BodyID or no dict: skipped
    b6 = found[6]
    assert abs(b6.gravity / 9.80665 - 0.31) < 1e-9 and b6.radius == 1_800_000 and not b6.scanned
    assert abs(b6.pressure - 0.02 * 101325) < 1e-6 and b6.rotation_period == 2.5 * 86400 and b6.tidal_lock
    assert b6.atmo == "thin carbon dioxide" and b6.volcanism == "" and found[7].atmo == ""
    assert c.edsm_bodies([]) == {} and c.edsm_bodies({"bodies": None}) == {}

    st = build(fx.scenario_exploration())
    addr, name = fx.SYS_A["addr"], fx.SYS_A["name"]
    st.journal({"timestamp": fx.ts(60), "event": "ApproachBody", "StarSystem": name, "SystemAddress": addr,
                "Body": name + " 6", "BodyID": 6})
    assert st.wants_bodies() == (addr, name)
    assert c.hud_data(st)["planet"] is None   # not scanned and nothing from EDSM yet: no planet row
    before = c.hud_data(st)["system"]["value"], dict(st.unsold_carto)
    st.set_online_bodies(addr, fx.edsm_bodies())
    assert st.wants_bodies() is None          # asked once per system
    d = c.hud_data(st)
    pl = d["planet"]
    assert pl["source"] == "edsm" and pl["name"] == "6" and round(pl["gravity"], 2) == 0.31 and pl["temp"] == 172
    assert pl["footfall"] is None and not pl["first_disc"] and not pl["first_footfall"]   # game data only
    assert [n for n, _ in pl["rare"]] == ["Polonium", "Tin"]
    # tidally locked moon: its year is its parent planet's orbit, which EDSM also knows
    assert abs(pl["solar_day"] / 86400 - 1 / (1 / 2.5 - 1 / 400)) < 1e-6
    # EDSM bodies never count as your own scans
    assert (d["system"]["value"], st.unsold_carto) == before
    # once you scan it yourself, the game's data wins
    st.journal(fx.planet_scan(fx.SYS_A, 61, 6, "6", gravity_g=0.5))
    pl = c.hud_data(st)["planet"]
    assert pl["source"] == "game" and round(pl["gravity"], 2) == 0.5


def test_vouchers():
    st = build()
    for ev in ({"event": "Bounty", "TotalReward": 100000}, {"event": "FactionKillBond", "Reward": 20000},
               {"event": "CodexEntry", "VoucherAmount": 50000}, {"event": "CodexEntry", "VoucherAmount": 50000},
               {"event": "RedeemVoucher", "Type": "codex", "Amount": 50000},
               {"event": "RedeemVoucher", "Type": "bounty", "Amount": 999999}):
        st.journal(dict(ev, timestamp=fx.ts(60)))
    assert st.vouchers == {"bounty": 0, "bond": 20000, "codex": 50000}
    assert c.hud_data(st)["unsold"]["vouchers"] == 70000
    # the split next to the total leaves out parts that are zero
    st.unsold_carto, st.unsold_bio = {(1, 2): 12000}, []
    assert c.hud_data(st)["unsold"]["split"] == [("carto", 12000), ("vouchers", 70000)]
    st.journal({"timestamp": fx.ts(61), "event": "Died"})
    assert c.hud_data(st)["unsold"]["split"] == []
    assert c.hud_data(st)["unsold"]["vouchers"] == 0
    # redeemed at Interstellar Factors: Amount is after the broker's 25 % cut, the voucher is gone in full
    st.journal({"timestamp": fx.ts(62), "event": "Bounty", "TotalReward": 1000})
    st.journal({"timestamp": fx.ts(63), "event": "RedeemVoucher", "Type": "bounty", "Amount": 750,
                "BrokerPercentage": 25.0})
    assert c.hud_data(st)["unsold"]["vouchers"] == 0


def test_route_boost_stars():
    st = build()
    st.route = fx.navroute()
    st.route[1]["StarClass"], st.route[3]["StarClass"] = "N", "DA"
    bo = st.route_info()["boost"]
    assert bo == {"n": 1, "wd": 1, "next": "N"}
    st.route = fx.navroute()
    assert st.route_info()["boost"] == {"n": 0, "wd": 0, "next": None}


def test_new_species_log_discards_unfinished_one():
    st = build()
    b = st.bodies[1]

    def scan(minute, kind, species, genus):
        st.journal({"timestamp": fx.ts(minute), "event": "ScanOrganic", "ScanType": kind, "Body": 1,
                    "SystemAddress": fx.SYS_A["addr"], "Species_Localised": species, "Genus_Localised": genus})
    scan(40, "Log", "Bacterium Demo", "Bacterium")
    scan(41, "Log", "Tussock Demo", "Tussock")
    assert b.species["Bacterium Demo"]["stage"] == 0 and b.species["Bacterium Demo"]["samples"] == []
    assert b.species["Tussock Demo"]["stage"] == 1
    # a finished species is not affected
    finished = [r for r in b.species.values() if r["stage"] >= 3]
    scan(42, "Log", "Bacterium Demo", "Bacterium")
    assert all(r["stage"] >= 3 for r in finished) and b.species["Tussock Demo"]["stage"] == 0


def test_bio_total_adds_up_open_bodies():
    st = build(fx.scenario_exploration() + fx.extra_bio())
    d = c.hud_data(st)["system"]
    open_ = [b for b in d["bio_list"] if not b["done"] and b["hi"] > 0]
    assert len(open_) >= 2
    bt = d["bio_total"]
    assert bt["n"] == len(open_)
    assert bt["lo"] == sum(b["lo"] for b in open_) and bt["hi"] == sum(b["hi"] for b in open_)
    assert bt["likely"] == sum(b["likely"] for b in open_)


def test_srv_keeps_ship_fuel_and_cargo():
    st = build(status=False)
    st.status({"Flags": 1 << 1, "Flags2": 0, "Fuel": {"FuelMain": 31.5, "FuelReservoir": 0.6}, "Cargo": 12.0})
    st.status({"Flags": 1 << 26, "Flags2": 0, "Fuel": {"FuelMain": 0.0, "FuelReservoir": 0.4}, "Cargo": 2.0})
    assert st.in_srv and st.fuel_main == 31.5 and st.cargo_used == 12.0
    st.status({"Flags": 0, "Flags2": 1, "Oxygen": 1.0})
    assert st.on_foot and st.fuel_main == 31.5


def _body(**kw):
    """One scanned body (BodyID 1) in SYS_A, built from a synthetic Scan event."""
    st = build([fx.fsdjump(fx.SYS_A, 1), fx.planet_scan(fx.SYS_A, 2, 1, "1", **kw)], status=False)
    return st.bodies[1]


def test_species_rules_are_consistent():
    atms, bts = set(c._ATM.values()), set(c._BT.values())
    for sp, (a, tmin, tmax, gmax, bt, vreq) in c.SPECIES_RULES.items():
        assert sp in c.SPECIES_VALUE, f"{sp}: no value"
        assert c._genus_of(sp) in c.GENUS_RANGE_M, f"{sp}: no colony range"
        assert a is c.ANY or set(a) <= atms, f"{sp}: unknown atmosphere {a}"
        assert bt is c.ANY or set(bt.split()) <= bts, f"{sp}: unknown body type {bt}"
        assert 0 <= tmin <= tmax and gmax > 0, f"{sp}: bad range"
        assert vreq in (None, "any", "far") or vreq.islower(), f"{sp}: bad volcanism rule {vreq}"


def test_predict_species_keeps_known_valid_species():
    # bodies with conditions where these species are known to grow: tightening a rule must not drop them
    cases = [
        (dict(cls="High metal content body", atmo_type="CarbonDioxide", temp=185.0, gravity_g=0.12),
         {"Bacterium Aurasus", "Stratum Tectonicas", "Tussock Caputus", "Osseus Fractus"}),
        (dict(cls="Rocky body", atmo_type="Ammonia", atmo="thin ammonia atmosphere", temp=170.0, gravity_g=0.1),
         {"Bacterium Alcyoneum", "Stratum Laminamus", "Tussock Catena"}),
        (dict(cls="Icy body", atmo_type="Neon", atmo="thin neon atmosphere", temp=50.0, gravity_g=0.05),
         {"Bacterium Acies", "Fonticulua Segmentatus"}),
        (dict(cls="Rocky body", atmo_type="Helium", atmo="thin helium atmosphere", temp=40.0, gravity_g=0.05),
         {"Bacterium Nebulus"}),
    ]
    for kw, expected in cases:
        got = set(c.predict_species(_body(**kw)))
        assert expected <= got, f"{kw}: missing {expected - got}"
    # high gravity rules out the low-gravity genera, not Stratum Tectonicas
    got = c.predict_species(_body(atmo_type="CarbonDioxide", temp=200.0, gravity_g=0.4))
    assert "Stratum Tectonicas" in got and not any(s.startswith(("Aleoida", "Tussock")) for s in got)
    # Bacterium Tela needs volcanism
    assert "Bacterium Tela" not in c.predict_species(_body())
    assert "Bacterium Tela" in c.predict_species(_body(volcanism="minor silicate vapour geysers volcanism"))
    # no atmosphere or not landable: no prediction
    assert c.predict_species(_body(atmo_type="", atmo="")) == []
    assert c.predict_species(_body(landable=False)) == []


def test_fuel_model_fits_own_jumps():
    st = c.ExoState()
    assert st.fuel_model() is None                       # no jumps yet
    st.jumps = [(d, 0.01 * d ** 2.2) for d in (10.0, 20.0, 30.0, 40.0, 50.0)]
    cc, p = st.fuel_model()
    assert abs(p - 2.2) < 1e-9 and abs(cc - 0.01) < 1e-9
    st.jumps = st.jumps[:3]                              # too few jumps to fit: exponent from the FSD size
    assert st.fuel_model()[1] == 2.45


def test_fuel_model_starts_over_with_another_ship_or_fsd():
    st = c.ExoState()
    st.journal(fx.loadout(0))
    for i in range(3):
        st.journal(fx.fsdjump(fx.SYS_B, 1 + i))
    assert len(st.jumps) == 3
    st.journal(fx.loadout(5, max_jump=55.3))             # same ship, range within JUMP_RANGE_TOL: keep
    assert len(st.jumps) == 3 and st.max_jump == 55.3
    st.journal(fx.loadout(6, max_jump=70.0))             # engineered FSD or lighter ship
    assert st.jumps == [] and st.max_jump == 70.0
    st.journal(fx.fsdjump(fx.SYS_B, 7))
    st.journal(fx.loadout(8, ship_id=8, max_jump=70.0))  # another ship
    assert st.jumps == []
    st.journal(fx.fsdjump(fx.SYS_B, 9))
    st.journal(fx.loadout(10, ship_id=8, fsd="int_hyperdrive_size6_class5", max_jump=70.0))
    assert st.jumps == []


def test_route_fuel_counts_boosted_legs_shorter():
    st = build(status=False)
    st.status({"Flags": 0, "Flags2": 0, "Fuel": {"FuelMain": 45.0}})   # enough for 41 t, not for 309 t
    st.jumps = [(d, 0.002 * d ** 2.2) for d in (20.0, 30.0, 40.0, 50.0, 60.0)]
    st.max_jump = 60.0
    # white dwarf 90 ly (boosted: 60), neutron 200 ly (boosted: 50), white dwarf 40 ly (in range: no boost)
    st.route = fx.route_from([("DA", 0), ("N", 90), ("DC", 290), ("L", 330), ("M", 360)])

    def need(d):
        return 0.002 * d ** 2.2 * 1.10
    ri = st.route_info()
    assert abs(ri["need_to_next_scoop"] - (need(60) + need(50) + need(40) + need(30))) < 1e-6
    assert "no_scoop_in_range" not in _kinds(st)
    st.max_jump = None                                   # range unknown: every leg counts in full
    assert abs(st.route_info()["need_total"] - sum(need(d) for d in (90, 200, 40, 30))) < 1e-6
    assert "no_scoop_in_range" in _kinds(st)


def test_uc_does_not_buy_data_within_20_ly():
    st = build(status=False)
    here = st.address
    st.sys_pos.update({here: (0.0, 0.0, 0.0), 1: (19.9, 0.0, 0.0), 2: (20.0, 0.0, 0.0)})
    st.unsold_carto = {(here, 1): 100, (1, 1): 200, (2, 1): 400, (3, 1): 800}   # system 3: position unknown
    assert st.carto_too_close() == 300


def _kinds(st, **kw):
    return [w["kind"] for w in c.hud_data(st, **kw)["warnings"]]


def test_warnings_honk_and_footfall():
    st = build()                                         # on foot on a planet nobody has set foot on
    assert _kinds(st) == ["first_footfall"]
    w = c.hud_data(st)["warnings"][0]
    assert w["key"] == "p_footfall" and w["severity"] == "good"
    assert _kinds(st, show_planet=False) == []           # a hidden row hides its warning too
    # no discovery scan yet: HONK! only while you fly the ship
    ev = [e for e in fx.scenario_exploration() if e["event"] not in ("FSSDiscoveryScan", "Touchdown")]
    st = build(ev, status=False)
    st.status({"Flags": 0, "Flags2": 0, "Fuel": {"FuelMain": 24.0}})
    assert "honk" in _kinds(st)
    st.status({"Flags": 1 << 1, "Flags2": 0, "Fuel": {"FuelMain": 24.0}})   # landed
    assert "honk" not in _kinds(st)


def test_warnings_scoop_only_while_flying():
    st = build(status=False)
    st.route = fx.navroute()
    for r in st.route[1:]:
        r["StarClass"] = "TTS"                           # nothing scoopable ahead
    st.status({"Flags": 0, "Flags2": 0, "Fuel": {"FuelMain": 5.0}})
    assert "last_chance" in _kinds(st)
    w = next(w for w in c.hud_data(st)["warnings"] if w["kind"] == "last_chance")
    assert w["key"] == "alerts" and w["severity"] == "red"
    for flags, flags2 in ((1 << 1, 0), (1 << 26, 0), (0, 1)):   # landed, in the SRV, on foot
        st.status({"Flags": flags, "Flags2": flags2, "Fuel": {"FuelMain": 5.0}})
        assert "last_chance" not in _kinds(st)


def test_warnings_no_repair_no_refuel():
    st = build(fx.scenario_exploration() + fx.docked())
    st.status({"Flags": 1, "Flags2": 0, "Fuel": {"FuelMain": 21.0}})
    assert not {"no_repair", "no_refuel"} & set(_kinds(st))   # this station repairs and refuels
    st.station["services"] -= {"repair", "refuel"}
    ws = {w["kind"]: w for w in c.hud_data(st)["warnings"]}
    assert abs(ws["no_repair"]["value"] - 0.87) < 1e-9 and round(ws["no_refuel"]["value"]) == 11
    st.hull = 1.0                                        # undamaged: nothing to repair
    st.status({"Flags": 1, "Flags2": 0, "Fuel": {"FuelMain": 31.8}})   # less than REFUEL_MIN_T missing
    assert not {"no_repair", "no_refuel"} & set(_kinds(st))


def test_hull_and_hold_levels():
    assert [c.hull_level(h) for h in (None, 1.0, 0.8, 0.79, 0.5, 0.49)] == [None, None, None, "amber", "amber", "red"]
    assert [c.hold_level(f) for f in (0.0, 0.74, 0.75, 0.89, 0.9, 1.0)] == [None, None, "amber", "amber", "red", "red"]


if __name__ == "__main__":   # keep this block last: tests defined below it would never run
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("ok  ", name)
            except Exception as e:   # an error counts as a failure too, and the other tests still run
                fails += 1
                print("FAIL", name, type(e).__name__, e)
    sys.exit(1 if fails else 0)
