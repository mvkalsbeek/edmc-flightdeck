"""Render README screenshots from synthetic data (no real journal needed).

Linux:   xvfb-run -a -s "-screen 0 1600x1200x24" python3 tools/render_demo.py
Needs:   python3-tk, ImageMagick (`import`), and the fonts from FlightDeck/fonts
         installed for the X server (e.g. copy them to ~/.fonts and run fc-cache).
Writes:  docs/screenshots/*.png (bars, rows, icon sheet, settings page)
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
import tkinter as tk

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "FlightDeck"))
sys.path.insert(0, os.path.join(ROOT, "tests"))

import fixtures as fx  # noqa: E402
import load  # noqa: E402

OUT = os.path.join(ROOT, "docs", "screenshots")


def fresh_plugin():
    load.P.__init__()
    load.P.__dict__.pop("_icon_cache", None)
    load.P.__dict__.pop("_slant_cache", None)
    load.P.__dict__.pop("_glow_cache", None)
    load.P.plugin_dir = tempfile.mkdtemp()
    return load.P


def scenario(name):
    P = fresh_plugin()
    st = P.state
    events = fx.missions() + fx.scenario_exploration() if name in ("full", "docked") else fx.scenario_exploration()
    found = {"timestamp": fx.ts(9, 40), "event": "FSSAllBodiesFound", "SystemName": fx.SYS_A["name"],
             "SystemAddress": fx.SYS_A["addr"], "Count": 9}   # with the extra bio bodies and stars
    for e in events + fx.extra_bio() + fx.companion_stars() + [found]:
        st.journal(e)
    st.route = fx.navroute()
    if name == "full":
        st.vouchers = {"codex": 150_000}
        st.set_edsm_value(fx.SYS_A["addr"], {"estimatedValue": 3_100_000, "estimatedValueMapped": 14_200_000})
        st.status(fx.status_on_foot(lat=10.0, lon=20.0))
        st.journal({"timestamp": fx.ts(21), "event": "ScanOrganic", "ScanType": "Sample",
                    "Genus_Localised": "Stratum", "Species_Localised": "Stratum Tectonicas",
                    "SystemAddress": fx.SYS_A["addr"], "Body": 1})
        st.status(fx.status_on_foot(lat=10.012, lon=20.004, heading=40))
        b = st.bodies[1]
        b.was_footfalled = False   # nobody landed here yet: FIRST FOOTFALL! in the warnings row
        st.calibrations[st.body_key(b)] = {"t0": time.time() - st.solar_day(b) * 0.1, "lon0": 20.0, "kind": "sunrise"}
    elif name == "docked":
        for e in fx.docked():
            st.journal(e)
        st.set_market(fx.market())
        st.status({"Flags": 1 << 0, "Flags2": 0, "Fuel": {"FuelMain": 21.0}, "Cargo": 23.0})
    elif name == "target":
        # in supercruise with a station targeted that you never visited (data from EDSM)
        st.current_body_id, st.current_body_name = None, ""
        st.journal({"timestamp": fx.ts(42), "event": "FSSSignalDiscovered", "SystemAddress": fx.SYS_A["addr"],
                    "SignalName": "Nowhere Hub", "SignalType": "Outpost", "IsStation": True})
        st.set_online_stations(fx.SYS_A["addr"], fx.edsm_stations())
        # ...near a planet you did not scan: its planet row comes from EDSM as well
        st.journal({"timestamp": fx.ts(43), "event": "ApproachBody", "StarSystem": fx.SYS_A["name"],
                    "SystemAddress": fx.SYS_A["addr"], "Body": fx.SYS_A["name"] + " 6", "BodyID": 6})
        st.set_online_bodies(fx.SYS_A["addr"], fx.edsm_bodies())
        st.status({"Flags": (1 << 4), "Flags2": 0, "Fuel": {"FuelMain": 24.0},
                   "Destination": {"System": fx.SYS_A["addr"], "Body": 12, "Name": "Nowhere Hub"}})
    elif name == "scoop":
        # in space, scooping at the last scoopable star with a low tank
        st.current_body_id, st.current_body_name = None, ""
        for r in st.route[1:]:
            r["StarClass"] = "TTS"
        now = time.monotonic()
        for i in range(6):
            st.status({"Flags": (1 << 11), "Flags2": 0, "Fuel": {"FuelMain": 6 + 0.4 * i}}, now=now - 5 + i)
    elif name == "system":
        st.current_body_id, st.current_body_name = None, ""
        st.status({"Flags": 0, "Flags2": 0, "Fuel": {"FuelMain": 24.0}})
    return P


def shoot(name, rows=None):
    """Screenshot the whole bar, plus one image per row kind listed in rows ({kind: filename})."""
    P = scenario(name)
    root = tk.Tk()
    root.geometry("1x1+0+800")
    load.plugin_app(tk.Frame(root))
    path = os.path.join(OUT, f"bar-{name}.png")

    def done():
        P.tick()
        root.update()
        w, height = int(P.canvas.cget("width")), int(P.canvas.cget("height")) + 2   # every row, fully shown
        x = (P.top.winfo_screenwidth() - w) // 2
        subprocess.run(["import", "-window", "root", "-crop", f"{w}x{height}+{x}+0", "+repage", path], check=True)
        for kind, fname in (rows or {}).items():
            for k, rx, ry, rw, rh in P.row_boxes:
                if k == kind:
                    out = os.path.join(OUT, fname)
                    subprocess.run(["import", "-window", "root", "-crop", f"{int(rw)}x{rh}+{x + int(rx)}+{ry}",
                                    "+repage", out], check=True)
                    print("wrote", out)
        load.plugin_stop()
        root.destroy()

    root.after(800, done)
    root.mainloop()
    print("wrote", path)


def shoot_icons():
    """Contact sheet of every icon, to check the icon language (docs/screenshots/icons.png)."""
    P = fresh_plugin()
    P.icon_sheet = True
    root = tk.Tk()
    root.geometry("1x1+0+800")
    load.plugin_app(tk.Frame(root))
    path = os.path.join(OUT, "icons.png")

    def done():
        P.tick()
        P.render()
        root.update()
        w, h = int(P.canvas.cget("width")), int(P.canvas.cget("height"))
        x = (P.top.winfo_screenwidth() - w) // 2
        subprocess.run(["import", "-window", "root", "-crop", f"{w}x{h}+{x}+0", "+repage", path], check=True)
        load.plugin_stop()
        root.destroy()

    root.after(800, done)
    root.mainloop()
    print("wrote", path)


def shoot_settings():
    """The plugin's settings page as EDMC shows it (docs/screenshots/settings.png)."""
    fresh_plugin()
    root = tk.Tk()
    root.geometry("+0+0")
    frame = load.plugin_prefs(root, "", False)
    frame.pack(anchor="nw")
    path = os.path.join(OUT, "settings.png")

    def done():
        root.update()
        w, h = frame.winfo_reqwidth(), frame.winfo_reqheight()
        subprocess.run(["import", "-window", "root", "-crop", f"{w}x{h}+{root.winfo_rootx()}+{root.winfo_rooty()}",
                        "+repage", path], check=True)
        root.destroy()

    root.after(800, done)
    root.mainloop()
    print("wrote", path)


if __name__ == "__main__":
    os.makedirs(OUT, exist_ok=True)
    shoot("system")
    shoot("scoop", rows={"warnings": "row-warnings.png"})
    shoot("full", rows={"main": "row-main.png", "planet": "row-planet.png", "missions": "row-missions.png",
                        "warnings": "row-warnings-footfall.png"})
    shoot("docked", rows={"station": "row-station.png"})
    shoot("target", rows={"station": "row-station-target.png", "planet": "row-planet-edsm.png"})
    shoot_icons()
    shoot_settings()
