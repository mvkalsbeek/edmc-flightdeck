"""FlightDeck - EDMC plugin.

Shows exploration stats for the current system and the planet you are near
or landed on, in a transparent click-through window on top of the game, plus
a short summary in the EDMC window.

Works when Elite runs in Borderless or Windowed mode (not exclusive fullscreen).
Only reads journals; only writes settings.json and calibrations.json in its
own plugin folder.
"""
from __future__ import annotations

import json
import math
import logging
import re
import os
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk

PLUGIN_NAME = "FlightDeck"
VERSION = "1.0.0"

try:
    from config import appname, config  # type: ignore
    logger = logging.getLogger(f"{appname}.{os.path.basename(os.path.dirname(__file__))}")
except Exception:  # outside EDMC (tests)
    config = None
    logger = logging.getLogger(PLUGIN_NAME)

try:
    import myNotebook as nb  # type: ignore
except Exception:
    nb = None

_here = os.path.dirname(os.path.abspath(__file__))
try:   # EDMC imports this file as FlightDeck.load: take our modules from our own folder (EDMC PLUGINS.md)
    from . import exo_core, softraster
except ImportError:   # imported directly (tests, tools), with this folder on sys.path
    import exo_core
    import softraster

DEFAULTS = {
    "enabled": True,
    "layout": "bar",
    "bar_y": 0,
    "bar_x_offset": 0,
    "bar_margin": 10,
    "x": 40,
    "y": 220,
    "font_size": 11,
    "alpha": 0.88,
    "width": 400,
    "accent": "#ff7100",
    "mission_accent": "#3fb6ff",
    "station_accent": "#c59bff",
    "planet_accent": "#4fd46a",
    "show_system": True,
    "show_planet": True,
    "show_route": True,
    "show_unsold": True,
    "show_missions": True,
    "show_station": True,
    "edsm_value": True,          # EDSM's estimated system value under the value tile (third-party, marked)
    "online_stations": True,     # look up a targeted station you never visited on EDSM (third-party data, marked)
    "edsm_bodies": True,         # planet row from EDSM for a planet you did not scan (third-party data, marked)
    "only_when_game_focused": True,
    "hide_on_maps": True,
    "combat_mode": "dim",        # dim | hide | off, when hardpoints are deployed
    "labels_on_change": True,    # backlight a tile for a moment when its value changes (old key name)
}
GLOW_IN, GLOW_HOLD, GLOW_OUT = 0.3, 1.4, 1.8   # backlight of a tile whose value changed (seconds)
GLOW_TOTAL = GLOW_IN + GLOW_HOLD + GLOW_OUT
GLOW_FRAME_MS = 25                              # frame interval of the glow animation
GLOW_STEPS = 32                                 # brightness steps of the animation
GLOW_MAX = 0.40                                 # how far the backlight mixes the row colour into the background


def glow_level(age: float) -> float:
    """Backlight intensity 0..1 for a tile whose value changed `age` seconds ago (fade in, hold, fade out)."""
    if age < 0:
        return 0.0
    if age < GLOW_IN:
        return age / GLOW_IN
    age -= GLOW_IN + GLOW_HOLD
    if age < 0:
        return 1.0
    return max(0.0, 1.0 - age / GLOW_OUT)


ROW_ANIM_S = 0.38   # seconds for a row to slide out from / back behind the row above
ROW_RANK = {"main": 0, "station": 1, "planet": 2, "other": 3, "missions": 4, "warnings": 5}
EDSM_STATIONS = "https://www.edsm.net/api-system-v1/stations"
EDSM_VALUE = "https://www.edsm.net/api-system-v1/estimated-value"
EDSM_BODIES = "https://www.edsm.net/api-system-v1/bodies"
LOOKUP_RETRY = 600   # seconds before asking EDSM again about a system after a failure
COMBAT_DIM = 0.35   # opacity factor in combat mode "dim"
# tiles that light up briefly when their value changes (not clocks and timers, which change all the time)
GLOW_KEYS = {
    "unsold", "star", "bodies", "firstdisc", "bio", "est_best", "value", "route", "boost", "fuel", "missions",
    "m_dest", "m_cargo", "s_sell", "hull", "s_cargo", "cargo", "p_gravity", "p_temp", "p_day", "p_exobio",
}

TRANSPARENT = "#010203"
PANEL_BG = "#0d0905"
MISSION_BG = "#08182b"
PLANET_BG = "#07170c"
STATION_BG = "#150c24"
WARN_ACCENT = "#8a9099"   # warnings row: neutral dashboard grey; the warnings themselves glow in their colour
NO_SCOOP_GREY = WARN_ACCENT   # star tile: dot of another star in the system that you cannot scoop
FOOTFALL_BLUE = "#5ec8ff"   # good news in the warnings row (first footfall): HUD blue, like "good" elsewhere
WARN_BG = "#0b0c0e"
WARN_TEXT = "#ff6a60"
PULSE_S = 1.6             # one pulse of a warning's backlight (seconds)
CARGO_AMBER = "#ffc24a"   # "amber" severity: cargo hold 75-90 % full, hull below 80 %, amber warnings
# how each warning from exo_core.warnings() looks: kind -> (icon, big text, small text; {v} = its value)
WARNING_LOOK = {
    "honk": ("alert", "HONK!", "DISCOVERY SCAN"),
    "last_chance": ("alert", "SCOOP", "LAST CHANCE"),
    "last_star": ("alert", "SCOOP", "LAST STAR"),
    "no_scoop_in_range": ("alert", "FUEL", "NO SCOOP IN RANGE"),
    "no_repair": ("wrench", "NO REPAIR", "HULL {v:.0%}"),
    "no_refuel": ("fuel", "NO FUEL", "+{v:.0f}T NEEDED"),
    "first_footfall": ("foot", "FIRST FOOTFALL!", ""),
}
FONT_DIR = os.path.join(_here, "fonts")
_fonts_loaded = False


def _mix(c1: str, c2: str, t: float) -> str:
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


def _ease(t: float) -> float:
    """Smooth start and stop (ease in-out) for animations."""
    return t * t * (3 - 2 * t)


def palette(accent: str, bg: str = PANEL_BG) -> dict:
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", accent or ""):
        accent = "#ff7100"
    return {
        "accent": accent,
        "bg": bg,
        "title": _mix(accent, "#ffffff", 0.15),
        "normal": _mix(accent, "#ffffff", 0.55),
        "dim": _mix(accent, bg, 0.30),
        "line": _mix(accent, bg, 0.35),
        "faint": _mix(accent, bg, 0.82),
        "good": "#5ec8ff",   # blue = positive, as in the HUD
        "warn": "#ff3b30",
    }


def load_fonts():
    """Load the bundled OFL fonts privately for this process (Windows)."""
    global _fonts_loaded
    if _fonts_loaded or sys.platform != "win32":
        return
    _fonts_loaded = True
    try:
        import ctypes
        for fn in os.listdir(FONT_DIR):
            if fn.lower().endswith(".ttf"):
                ctypes.windll.gdi32.AddFontResourceExW(os.path.join(FONT_DIR, fn), 0x10, 0)
    except Exception as e:
        logger.debug(f"loading fonts failed: {e}")


def pick_family(root, wanted, fallbacks):
    import tkinter.font as tkfont
    for fam in [wanted] + fallbacks:
        try:
            f = tkfont.Font(root=root, family=fam, size=10)
            if f.actual("family").lower() == fam.lower():
                return fam
        except tk.TclError:
            pass
    return "Segoe UI"


TILES = [  # (key, label in settings, row)
    ("unsold", "Unsold data (CR)", "Main bar"), ("value", "System value", "Main bar"),
    ("star", "Star / scoopable", "Main bar"), ("bodies", "Bodies scanned", "Main bar"),
    ("firstdisc", "First discoveries", "Main bar"),
    ("bio", "Bio signals", "Main bar"), ("est_best", "Bio estimate (system total)", "Main bar"),
    ("bio_list", "Bio bodies (value list)", "Main bar"),
    ("route", "Route (jumps/ly)", "Main bar"),
    ("boost", "Neutron/white dwarf on route", "Main bar"), ("fuel", "Fuel", "Main bar"),
    ("scoop_timer", "Scoop timer", "Main bar"), ("alerts", "Scoop/fuel warnings", "Warnings"),
    ("w_repair", "No repair here (docked, damaged)", "Warnings"),
    ("w_refuel", "No refuel here (docked, fuel needed)", "Warnings"),
    ("w_honk", "Discovery scan not done (HONK!)", "Warnings"),
    ("p_footfall", "First footfall available", "Warnings"),
    ("cargo", "Cargo hold", "Main bar"), ("hull", "Hull (only when damaged)", "Main bar"),
    ("missions", "Mission counter", "Missions"),
    ("m_expiry", "Next expiry", "Missions"), ("m_dest", "Destinations", "Missions"),
    ("m_cargo", "Mission cargo/passengers", "Missions"), ("m_active", "Active mission", "Missions"),
    ("s_name", "Station, pad, distance", "Station"), ("s_sell", "Sell data here (UC/Vista)", "Station"),
    ("s_services", "Services", "Station"), ("s_faction", "Faction/allegiance", "Station"),
    ("s_cargo", "Cargo value here", "Station"),
    ("p_gravity", "Gravity", "Planet"), ("p_temp", "Temperature/atmosphere", "Planet"),
    ("p_day", "Day length/orbit", "Planet"), ("p_localtime", "Local time (after calibration)", "Planet"),
    ("p_materials", "Rare materials", "Planet"),
    ("p_species", "Species + samples", "Planet"),
    ("p_exobio", "Exobio value/estimate", "Planet"), ("p_sample", "Sample distance/compass", "Planet"),
]
TILE_DEFAULTS = {k: True for k, _, _ in TILES}
TILE_DEFAULTS["p_materials"] = False
TILE_DEFAULTS["boost"] = False


class Plugin:
    def __init__(self):
        self.settings = dict(DEFAULTS)
        self.state = exo_core.ExoState()
        self.root = None
        self.top = None
        self.frame = None
        self.canvas = None
        self.head_family = self.body_family = self.body_bold_family = "Segoe UI"
        self.panel_label = None
        self.panel_status = None
        self.gui_focus = 0
        self.dirty = True
        self.vars = {}
        self.plugin_dir = _here
        self.hardpoints = False
        self.label_seen: dict[str, tuple] = {}   # tile key -> (value, time it changed)
        self._glow = None                        # glow of the tile being drawn (dict, see render_bar)
        self._glowing: list = []                 # lit-up tiles, animated by _glow_tick
        self._glow_after = None
        self.cur_alpha = None
        self.labels_primed = False
        self._rows_anim: dict = {}     # row kind -> {"dir": +1/-1, "t0", "p0", "row", "pal", "set_cy"}
        self._anim_after = None
        self._geo_check = None   # pending _check_bar
        self._bar_geo = None     # (w, h, x, y) place_bar asked for
        self._geo_logged = -1e9
        self._lookups: dict = {}          # system address -> time of the last EDSM request
        self._online_results: list = []   # (address, answer) handed over from the lookup thread

    # ---------------- online station lookup ----------------
    def maybe_lookup(self):
        """Ask EDSM what the game cannot tell (each behind its own setting, results marked EDSM):
        the stations in this system when a targeted station is unknown, the system's estimated value,
        and the bodies of this system when you are near a planet you did not scan."""
        for setting, kind, url, wants in (("online_stations", "stations", EDSM_STATIONS, self.state.wants_online),
                                          ("edsm_value", "value", EDSM_VALUE, self.state.wants_value),
                                          ("edsm_bodies", "bodies", EDSM_BODIES, self.state.wants_bodies)):
            if self.settings.get(setting, True):
                w = wants()
                if w and w[1]:
                    self._lookup(kind, url, *w)

    def _lookup(self, kind, url, addr, name):
        now = time.monotonic()
        if now - self._lookups.get((kind, addr), -1e9) < LOOKUP_RETRY:
            return
        self._lookups[(kind, addr)] = now
        logger.info(f"EDSM {kind} lookup for {name} started")
        threading.Thread(target=self._fetch, args=(kind, url, addr, name), daemon=True).start()

    def _fetch(self, kind, url, addr, name):
        # runs in a worker thread: no Tk calls here, the result is picked up by tick()
        try:
            import requests
            r = requests.get(url, params={"systemName": name}, timeout=15,
                             headers={"User-Agent": f"EDMC-{PLUGIN_NAME}/{VERSION}"})
            r.raise_for_status()
            data = r.json()
        except Exception as e:   # offline, EDSM down, bad answer: just show what we know
            logger.info(f"EDSM {kind} lookup for {name} failed: {e}")
            return
        summary = data if kind == "value" else f"{len((data or {}).get(kind) or [])} {kind}" \
            if isinstance(data, dict) else type(data).__name__
        logger.info(f"EDSM {kind} lookup for {name}: {str(summary)[:300]}")
        self._online_results.append((kind, addr, data))

    # ---------------- settings ----------------
    def settings_path(self):
        return os.path.join(self.plugin_dir, "settings.json")

    def load_settings(self):
        try:
            with open(self.settings_path(), "r", encoding="utf-8") as f:
                self.settings.update(json.load(f))
        except (OSError, ValueError):
            pass

    def calib_path(self):
        return os.path.join(self.plugin_dir, "calibrations.json")

    def load_calibrations(self):
        try:
            with open(self.calib_path(), "r", encoding="utf-8") as f:
                self.state.calibrations.update(json.load(f))
        except (OSError, ValueError):
            pass

    def calibrate(self, kind):
        import time
        b = self.state.current_body()
        if b is None or self.state.lon is None:
            if self.panel_status is not None:
                self.panel_status.configure(text="Land or fly low over a planet first")
            return
        self.state.calibrations[self.state.body_key(b)] = {"t0": time.time(), "lon0": self.state.lon, "kind": kind,
                                                           "body": b.name}
        try:
            with open(self.calib_path(), "w", encoding="utf-8") as f:
                json.dump(self.state.calibrations, f, indent=1)
        except OSError as e:
            logger.warning(f"Could not save calibration: {e}")
        if self.panel_status is not None:
            self.panel_status.configure(text=f"Calibrated {kind} on {b.short_name(self.state.system)}")
        self.dirty = True

    def save_settings(self):
        try:
            with open(self.settings_path(), "w", encoding="utf-8") as f:
                json.dump(self.settings, f, indent=2)
        except OSError as e:
            logger.warning(f"Could not save settings: {e}")

    # ---------------- journal folder ----------------
    def journal_dir(self):
        d = None
        if config is not None:
            try:
                d = config.get_str("journaldir") or config.default_journal_dir
            except Exception:
                d = None
        if not d:
            d = os.path.join(os.path.expanduser("~"), "Saved Games", "Frontier Developments", "Elite Dangerous")
        return d

    def replay(self):
        d = self.journal_dir()
        # all journals (read-only) so unsold data since the last sale is correct
        files = exo_core.all_journals(d)
        for path in files:
            try:
                exo_core.replay_file(self.state, path)
            except OSError as e:
                logger.warning(f"Reading journal failed: {e}")
        logger.info(f"{len(files)} journals read")
        self.reload_route()
        self.reload_market()
        try:
            with open(os.path.join(d, "Status.json"), "r", encoding="utf-8") as f:
                self.state.status(json.load(f))
        except (OSError, ValueError):
            pass

    def reload_route(self):
        route = exo_core.load_navroute(os.path.join(self.journal_dir(), "NavRoute.json"))
        if route is not None:
            self.state.route = route
            self.dirty = True

    def reload_market(self):
        self.state.set_market(exo_core.load_json(os.path.join(self.journal_dir(), "Market.json")))
        self.dirty = True

    # ---------------- overlay ----------------
    def build_overlay(self):
        if self.top is not None:
            try:
                self.top.destroy()
            except tk.TclError:
                pass
        load_fonts()
        # cached PhotoImages belong to a Tk interpreter and depend on colours: rebuild them
        self._icon_cache = {}
        self._slant_cache = {}
        self._glow_cache = {}
        self.top = tk.Toplevel(self.root)
        self.top.withdraw()
        self.top.overrideredirect(True)
        self.top.attributes("-topmost", True)
        self.top.configure(bg=TRANSPARENT)
        if sys.platform == "win32":
            self.top.attributes("-transparentcolor", TRANSPARENT)
            self.top.attributes("-alpha", float(self.settings["alpha"]))
            self.cur_alpha = float(self.settings["alpha"])
        self.canvas = tk.Canvas(self.top, bg=TRANSPARENT, highlightthickness=0, bd=0)
        self.canvas.pack(anchor="nw")
        self.head_family = pick_family(self.root, "Orbitron", ["Bahnschrift", "Segoe UI"])
        self.body_family = pick_family(self.root, "Saira SemiCondensed",
                                       ["Bahnschrift SemiCondensed", "Bahnschrift", "Segoe UI"])
        self.body_bold_family = pick_family(self.root, "Saira SemiCondensed SemiBold", [self.body_family])
        self.top.geometry(f"+{int(self.settings['x'])}+{int(self.settings['y'])}")
        self.top.after(200, self.make_click_through)
        self.dirty = True

    def make_click_through(self):
        if sys.platform != "win32" or self.top is None:
            return
        try:
            import ctypes
            user32 = ctypes.windll.user32
            hwnd = user32.GetParent(self.top.winfo_id()) or self.top.winfo_id()
            GWL_EXSTYLE = -20
            style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            style |= 0x00080000 | 0x00000020 | 0x00000080 | 0x08000000  # LAYERED|TRANSPARENT|TOOLWINDOW|NOACTIVATE
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style)
        except Exception as e:
            logger.debug(f"click-through failed: {e}")

    def game_focused(self):
        if sys.platform != "win32":
            return True
        try:
            import ctypes
            user32 = ctypes.windll.user32
            hwnd = user32.GetForegroundWindow()
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf, 256)
            return buf.value.startswith("Elite - Dangerous")
        except Exception:
            return True

    def should_show(self):
        s = self.settings
        if not s["enabled"]:
            return False
        if s["hide_on_maps"] and self.gui_focus in (6, 7):  # galaxy / system map
            return False
        if s["only_when_game_focused"] and not self.game_focused():
            return False
        if s.get("combat_mode") == "hide" and self.hardpoints:
            return False
        return True

    # ---------------- drawing ----------------
    def _fit(self, font, text, maxw):
        if font.measure(text) <= maxw:
            return text
        while text and font.measure(text + "…") > maxw:
            text = text[:-1]
        return text + "…"

    def render(self):
        if self.settings.get("layout", "bar") == "bar":
            self.render_bar()
        else:
            self.render_panels()
        if self.settings.get("layout", "bar") == "bar":
            self.place_bar()
        elif self.top is not None:
            try:  # panels: drop any fixed size left over from the bar layout
                self.top.pack_propagate(True)
                self.top.geometry(f"+{int(self.settings['x'])}+{int(self.settings['y'])}")
                self.top.wm_geometry("")
                self.top.geometry(f"+{int(self.settings['x'])}+{int(self.settings['y'])}")
            except tk.TclError:
                pass

    def place_bar(self):
        try:
            self.top.update_idletasks()   # let Tk apply the canvas resize first
            w = int(round(float(self.canvas.cget("width"))))
            h = int(round(float(self.canvas.cget("height"))))
            sw = self.top.winfo_screenwidth()
            x = int((sw - w) / 2 + int(self.settings.get("bar_x_offset", 0)))
            y = int(self.settings.get("bar_y", 0))
            # the window size comes only from here, never from the canvas asking for room:
            # both at once let Windows keep a stale width for the layered window
            self.top.pack_propagate(False)
            # set the size explicitly too: a layered, override-redirect window does not
            # always shrink with its canvas, which left a narrower bar off-centre
            self._bar_geo = (w, h, x, y)
            self.top.geometry(f"{w}x{h}+{x}+{y}")
            if self._geo_check is None and self.root is not None:
                self._geo_check = self.root.after(120, self._check_bar)
        except (tk.TclError, ValueError) as e:
            logger.info(f"placing the bar failed: {e}")

    def _check_bar(self):
        """Windows sometimes keeps the old size or position of the layered window when the bar
        changes width (e.g. a tile appears): compare with what we asked for and put it right."""
        self._geo_check = None
        if self.top is None or not self._bar_geo or self.top.state() == "withdrawn":
            return
        try:
            w, h, x, y = self._bar_geo
            got = (self.top.winfo_width(), self.top.winfo_height(), self.top.winfo_x(), self.top.winfo_y())
            if got != (w, h, x, y):
                now = time.monotonic()
                if now - self._geo_logged > 60:
                    self._geo_logged = now
                    logger.info(f"bar window was {got[0]}x{got[1]}+{got[2]}+{got[3]}, "
                                f"wanted {w}x{h}+{x}+{y}: placing it again")
                self.top.wm_geometry(f"{w}x{h}+{x}+{y}")
                self.top.update_idletasks()
        except tk.TclError:
            pass

    def render_panels(self):
        import tkinter.font as tkfont
        lines = self.state.lines(self.settings["show_system"], self.settings["show_planet"],
                                 self.settings.get("show_route", True))
        # build sections
        sections = []
        for row in lines:
            text, style = row[0], row[1]
            extra = row[2] if len(row) > 2 else {}
            if style == "head":
                sections.append({"head": text, "right": extra.get("right", ""), "rows": []})
            else:
                if not sections:
                    sections.append({"head": "", "right": "", "rows": []})
                sections[-1]["rows"].append((text, style, extra))

        size = int(self.settings["font_size"])
        pal = palette(self.settings.get("accent", "#ff7100"))
        f_head = tkfont.Font(family=self.head_family, size=max(7, size - 2), weight="bold")
        f_title = tkfont.Font(family=self.body_bold_family, size=size + 2,
                              weight="bold" if self.body_bold_family == self.body_family else "normal")
        f_body = tkfont.Font(family=self.body_family, size=size)
        W = int(self.settings.get("width", 400) * max(0.6, size / 11))
        pad = 12
        lh_body = f_body.metrics("linespace") + 1
        lh_title = f_title.metrics("linespace") + 1
        lh_head = f_head.metrics("linespace") + 8
        cv = self.canvas
        cv.delete("all")
        y = 0
        for sec in sections:
            top = y
            # height first
            h = lh_head + 6
            for text, style, extra in sec["rows"]:
                h += 8 if style == "bar" else (lh_title if style == "title" else lh_body)
            h += 10
            # panel
            cv.create_rectangle(0, top, W, top + h, fill=PANEL_BG, outline="")
            # top line with slanted notch on the left (HUD-like)
            cv.create_polygon(0, top, 110, top, 102, top + 4, 0, top + 4, fill=pal["accent"], outline="")
            cv.create_line(110, top + 1, W, top + 1, fill=pal["line"])
            # header
            cv.create_text(pad, top + 8, text=sec["head"], anchor="nw", font=f_head, fill=pal["accent"])
            if sec["right"]:
                cv.create_text(W - pad, top + 8, text=sec["right"].upper(), anchor="ne", font=f_head, fill=pal["dim"])
            yy = top + lh_head + 4
            cv.create_line(pad, yy, W - pad, yy, fill=pal["faint"])
            yy += 4
            for text, style, extra in sec["rows"]:
                if style == "bar":
                    frac = max(0.0, min(1.0, extra.get("frac", 0)))
                    col = pal.get(extra.get("style", "normal"), pal["accent"])
                    if extra.get("style", "normal") == "normal":
                        col = pal["accent"]
                    cv.create_rectangle(pad, yy + 2, W - pad, yy + 5, fill=pal["faint"], outline="")
                    cv.create_rectangle(pad, yy + 2, pad + (W - 2 * pad) * frac, yy + 5, fill=col, outline="")
                    yy += 8
                    continue
                font = f_title if style == "title" else f_body
                col = {"title": pal["title"], "normal": pal["normal"], "good": pal["good"],
                       "warn": pal["warn"], "dim": pal["dim"]}.get(style, pal["normal"])
                x = pad
                if "pips" in extra:
                    n = extra["pips"]
                    ph = f_body.metrics("ascent") // 2
                    cy = yy + lh_body // 2
                    for i in range(3):
                        x0 = x + i * (ph + 3)
                        cv.create_rectangle(x0, cy - ph // 2, x0 + ph, cy + ph // 2,
                                            fill=(pal["good"] if n >= 3 else pal["accent"]) if i < n else "",
                                            outline=pal["line"])
                    x += 3 * (ph + 3) + 6
                cv.create_text(x, yy, text=self._fit(font, text, W - x - pad) if text else "",
                               anchor="nw", font=font, fill=col)
                yy += lh_title if style == "title" else lh_body
            # corner brackets at the bottom
            bot = top + h - 1
            cv.create_line(0, bot - 8, 0, bot, 10, bot, fill=pal["accent"])
            cv.create_line(W - 10, bot, W - 1, bot, W - 1, bot - 8, fill=pal["accent"])
            y = top + h + 8
        cv.configure(width=W, height=max(1, y - 8))
        if self.panel_label is not None:
            summary = [r[0] for r in lines if r[1] not in ("head", "bar") and r[0]][:4]
            self.panel_label.configure(text="\n".join(summary))
        self.dirty = False

    # ---------------- dashboard bar ----------------
    STAR_COLORS = {"O": "#9bb0ff", "B": "#aabfff", "A": "#e4e8ff", "F": "#fff4e8", "G": "#ffe680",
                   "K": "#ffb347", "M": "#ff6b4a", "L": "#b5523b", "T": "#8c4a3a", "Y": "#6e3b33",
                   "TTS": "#c2703d", "D": "#cfe8ff", "N": "#7fd4ff", "H": "#444444"}

    def _star_color(self, cls):
        if not cls:
            return "#777777"
        if cls.startswith("D"):
            return self.STAR_COLORS["D"]
        if cls.startswith("TTS") or cls.startswith("AeBe"):
            return self.STAR_COLORS["TTS"]
        return self.STAR_COLORS.get(cls[0], "#bbbbbb")

    def render_bar(self):
        import tkinter.font as tkfont
        hd = exo_core.hud_data(self.state, self.settings["show_system"], self.settings["show_planet"],
                               self.settings.get("show_route", True))
        size = int(self.settings["font_size"])
        pal = palette(self.settings.get("accent", "#ff7100"))
        BIO = "#8fe36b"
        main_pal = pal
        f_big = tkfont.Font(family=self.head_family, size=size + 1, weight="bold")
        f_small = tkfont.Font(family=self.body_family, size=max(7, size - 3))
        f_code = tkfont.Font(family=self.head_family, size=max(6, size - 4), weight="bold")
        ic = int(size * 2.1)                      # icon size
        H = f_big.metrics("linespace") + f_small.metrics("linespace") + 14
        cy = H // 2 + 1
        cy_base = cy

        def set_cy(v):
            # tiles kept from an earlier render are redrawn with that render's set_cy
            nonlocal cy
            cy = v
        cv = self.canvas
        cv.delete("all")
        tiles = []   # (draw_icon(x) -> None, big, small, big_color, small_color, extra_w, custom)

        f_bigtext = tkfont.Font(family=self.body_bold_family, size=size + 1,
                                weight="bold" if self.body_bold_family == self.body_family else "normal")

        enabled = self.settings.get("tiles", {})

        now_t = time.monotonic()
        show_glow = self.settings.get("labels_on_change", True)   # key kept for old settings files

        def tile(key, *args, pulse=False, **kw):
            if key and not enabled.get(key, TILE_DEFAULTS.get(key, True)):
                return
            glow = 0.0
            if key in GLOW_KEYS and len(args) >= 2 and args[1] is not None:
                big = args[1]
                prev = self.label_seen.get(key)
                if prev is None:
                    # a tile that appears later also lights up; not on the first render
                    self.label_seen[key] = (big, now_t if self.labels_primed else 0.0)
                elif prev[0] != big:
                    self.label_seen[key] = (big, now_t)
                changed_at = self.label_seen[key][1]
                if show_glow and changed_at and now_t - changed_at < GLOW_TOTAL:
                    glow = changed_at   # the tile lights up; _glow_tick animates it
            if pulse:
                glow = -1.0   # keeps pulsing as long as the tile is there
            _tile(*args, glow=glow, **kw)

        def _tile(icon, big, small, bc=None, sc=None, custom=None, cw=0, bf=None, glow=0.0):
            tiles.append((icon, big, small, bc or pal["title"], sc or pal["dim"], custom, cw, bf or f_big, glow))

        # ---- icons ----
        # FlightDeck icon language (see AGENTS.md): every icon sits in an ic x ic box on a 12-unit grid
        # (u = ic / 12), is drawn with ONE stroke weight (SW), outline only. Solid fill is reserved for
        # amounts (levels), small dots (r <= 1.5u), the warning triangle, the compass needle and the
        # star's class colour. One colour per icon; empty/inactive structure uses the row's "faint".
        # Icons are rendered anti-aliased by softraster.py and cached as images.
        import math as _m
        u = ic / 12.0
        SW = max(2, round(ic / 11))
        M = SW + 2                     # margin around the icon box inside the image
        REC = {"ops": [], "texts": [], "top": 0.0}
        cache = self.__dict__.setdefault("_icon_cache", {})
        if len(cache) > 400:
            cache.clear()
        layers = self.__dict__.setdefault("_layer_cache", {})
        if len(layers) > 400:
            layers.clear()
        self._glowing = []   # lit-up tiles of this render, animated by _glow_tick
        fonts = {"code": f_code, "cr": None}

        def ln(*pts, col):
            REC["ops"].append(("line", list(pts), SW, col))

        def ring(cx0, cy0, r, col):
            REC["ops"].append(("ellipse", cx0, cy0, r, r, SW, col))

        def ellipse(x1, y1, x2, y2, col):
            REC["ops"].append(("ellipse", (x1 + x2) / 2, (y1 + y2) / 2, (x2 - x1) / 2, (y2 - y1) / 2, SW, col))

        def arc(cx0, cy0, r, start, extent, col):
            REC["ops"].append(("arc", cx0, cy0, r, start, extent, SW, col))

        def box(x1, y1, x2, y2, col):
            REC["ops"].append(("closed", [x1, y1, x2, y1, x2, y2, x1, y2], SW, col))

        def poly(pts, col, smooth=False):
            REC["ops"].append(("closed", softraster.smooth_closed(pts) if smooth else list(pts), SW, col))

        def fillpoly(pts, col):
            REC["ops"].append(("fill", list(pts), col))

        def dot(cx0, cy0, r, col):
            REC["ops"].append(("disc", cx0, cy0, r, r, col))

        def rectfill(x1, y1, x2, y2, col):
            REC["ops"].append(("fill", [x1, y1, x2, y1, x2, y2, x1, y2], col))

        def level(x1, y1, x2, y2, frac, col):
            """Solid fill from the bottom of the box (x1, y1)-(x2, y2) up to frac."""
            frac = max(0.0, min(1.0, frac))
            if frac > 0:
                rectfill(x1, y2 - (y2 - y1) * frac, x2, y2, col)

        def glyph(xy, text, font, col):
            REC["texts"].append((xy[0], xy[1], text, font, col))

        def P(x, gx, gy):
            """Grid point (gx, gy in 0..12) inside the icon box that starts at x."""
            return x + gx * u, REC["top"] + gy * u

        def pts(x, *grid):
            out = []
            for gx, gy in grid:
                out += P(x, gx, gy)
            return out

        def soft(key, body, w=None):
            """Wrap an icon body: render it once (anti-aliased) per key, then place the cached image.
            The box is ic x ic, or w x ic for a wider strip (such as the star tile's dots)."""
            bg0 = pal["bg"]
            bw = int(w or ic)

            def f(x):
                side_w, side_h = int(bw + 2 * M), int(ic + 2 * M)
                ox, oy = int(round(x - M)), int(round(cy - ic / 2 - M))
                lk = (key, ic, bw)
                layer = layers.get(lk)
                if layer is None:   # the icon's anti-aliased pixels, rendered once
                    REC["ops"], REC["texts"], REC["top"] = [], [], M
                    body(M)
                    layer = layers[lk] = (softraster.render_layer(side_w, side_h, REC["ops"]), list(REC["texts"]))
                gl = self._glow   # the glow under the tile being drawn, while it is lit up
                if gl is not None:
                    img = self._icon_on_glow(lk, layer[0], ox, oy, gl)
                else:
                    k = (key, ic, bw, bg0)
                    img = cache.get(k)
                    if img is None:
                        img = cache[k] = tk.PhotoImage(width=side_w, height=side_h)
                        img.put(softraster.photo_data(softraster.composite(layer[0], bg0)))
                texts = layer[1]
                item = cv.create_image(ox, oy, image=img, anchor="nw")
                if gl is not None:
                    gl["icons"].append((item, lk, ox, oy))
                for tx, ty, t, font, col in texts:
                    cv.create_text(ox + tx, oy + ty, text=t, font=fonts[font], fill=col)
            return f

        def i_star(cls, scoop):
            P_ = pal
            colr = self._star_color(cls)

            def body(x):
                cx0, cy0 = P(x, 6, 6)
                if scoop:
                    ring(cx0, cy0, 5.5 * u, P_["good"])
                dot(cx0, cy0, 3.8 * u, colr)
            return soft(("star", colr, bool(scoop), P_["good"]), body)

        def i_gauge(frac, col):
            P_ = pal
            q = round(max(0.0, min(1.0, frac)) * 48) / 48

            def body(x):
                cx0, cy0 = P(x, 6, 6)
                ring(cx0, cy0, 5 * u, P_["faint"])
                if q >= 1:
                    ring(cx0, cy0, 5 * u, col)
                elif q > 0:
                    arc(cx0, cy0, 5 * u, 90, -360 * q, col)
                dot(cx0, cy0, 1.3 * u, col)
            return soft(("gauge", q, col, P_["faint"]), body)

        def i_flag(col):
            def body(x):
                ln(*pts(x, (2.5, 11.5), (2.5, 0.5)), col=col)
                poly(pts(x, (2.5, 1), (10.5, 3.5), (2.5, 6)), col)
            return soft(("flag", col), body)

        LEAF = ((1, 11), (1.8, 5.5), (6.5, 1), (11, 0.8), (10.2, 6.2), (5.5, 10.4))

        def i_leaf(col):
            def body(x):
                poly(pts(x, *LEAF), col, smooth=True)
                ln(*pts(x, (1, 11), (8.5, 3.5)), col=col)
            return soft(("leaf", col), body)

        def i_leaf_q(col):
            def body(x):
                poly(pts(x, *LEAF), col, smooth=True)
                glyph(P(x, 6.2, 6), "?", "code", col)
            return soft(("leaf_q", col), body)

        def i_chevrons(col):
            def body(x):
                ln(*pts(x, (1.5, 1), (6, 6), (1.5, 11)), col=col)
                ln(*pts(x, (6.5, 1), (11, 6), (6.5, 11)), col=col)
            return soft(("chevrons", col), body)

        def i_fuel(frac, col):
            q = round(max(0.0, min(1.0, frac)) * 24) / 24

            def body(x):
                # fuel pump; the body below the display fills up with the tank level
                box(*P(x, 1, 1), *P(x, 7.5, 11.5), col)
                box(*P(x, 2.8, 2.8), *P(x, 5.7, 4.8), col)
                level(*P(x, 2.6, 6.4), *P(x, 5.9, 10), q, col)
                ln(*pts(x, (7.5, 2.5), (10, 2.5), (11, 4.5), (11, 9.5), (9.5, 11)), col=col)
            return soft(("fuel", q, col), body)

        def i_alert(col):
            def body(x):
                fillpoly(pts(x, (6, 0.5), (11.8, 11.5), (0.2, 11.5)), col)
                glyph(P(x, 6, 7.6), "!", "code", PANEL_BG)
            return soft(("alert", col), body)

        def i_planet(col, landed):
            def body(x):
                cx0, cy0 = P(x, 6, 6)
                ring(cx0, cy0, 4 * u, col)
                ln(*pts(x, (0, 8), (12, 4)), col=col)
                if landed:
                    dot(*P(x, 6, 11.3), 1.3 * u, col)
            return soft(("planet", col, bool(landed)), body)

        def i_foot(col):
            def body(x):
                ellipse(*P(x, 1, 1), *P(x, 5, 7.5), col)
                ellipse(*P(x, 7, 4.5), *P(x, 11, 11), col)
            return soft(("foot", col), body)

        def i_cross(col):
            def body(x):
                cx0, cy0 = P(x, 6, 6)
                ring(cx0, cy0, 4 * u, col)
                ln(*pts(x, (6, 0), (6, 12)), col=col)
                ln(*pts(x, (0, 6), (12, 6)), col=col)
            return soft(("cross", col), body)

        f_cr = tkfont.Font(family=self.head_family, size=size + 1, weight="bold")
        while f_cr.measure("CR") > ic + 2 and f_cr.cget("size") > 6:
            f_cr.configure(size=f_cr.cget("size") - 1)
        fonts["cr"] = f_cr

        def i_orrery(col, star_col):
            P_ = pal

            def body(x):
                cx0, cy0 = P(x, 6, 6)
                ellipse(cx0 - 6 * u, cy0 - 3.8 * u, cx0 + 6 * u, cy0 + 3.8 * u, P_["line"])
                dot(cx0, cy0, 1.5 * u, star_col)
                dot(cx0 + 6 * u, cy0, 1.4 * u, col)
                dot(cx0 - 3.6 * u, cy0 - 3 * u, 1.2 * u, col)
            return soft(("orrery", col, star_col, P_["line"]), body)

        def i_vial(frac, col):
            q = round(max(0.0, min(1.0, frac)) * 24) / 24

            def body(x):
                ln(*pts(x, (2.5, 0.8), (9.5, 0.8)), col=col)
                box(*P(x, 3.8, 0.8), *P(x, 8.2, 11.5), col)
                level(*P(x, 4.8, 2.5), *P(x, 7.2, 10.5), q, col)
            return soft(("vial", q, col), body)

        def i_stopwatch(col):
            def body(x):
                cx0, cy0 = P(x, 6, 7)
                ring(cx0, cy0, 4.6 * u, col)
                ln(*pts(x, (4.5, 0.8), (7.5, 0.8)), col=col)
                ln(*pts(x, (6, 0.8), (6, 2.4)), col=col)
                ln(cx0, cy0, *P(x, 8.4, 4.8), col=col)
            return soft(("stopwatch", col), body)

        def i_clipboard(col):
            def body(x):
                box(*P(x, 1.8, 1.5), *P(x, 10.2, 11.5), col)
                box(*P(x, 4, 0.5), *P(x, 8, 2.5), col)
                for gy in (5, 7.5, 10):
                    ln(*pts(x, (3.8, gy - 0.5), (8.2, gy - 0.5)), col=col)
            return soft(("clipboard", col), body)

        def i_hourglass(col):
            def body(x):
                ln(*pts(x, (2, 0.8), (10, 0.8)), col=col)
                ln(*pts(x, (2, 11.2), (10, 11.2)), col=col)
                ln(*pts(x, (3, 0.8), (9, 11.2)), col=col)
                ln(*pts(x, (9, 0.8), (3, 11.2)), col=col)
                fillpoly(pts(x, (6, 7.5), (8, 10.6), (4, 10.6)), col)
            return soft(("hourglass", col), body)

        def i_pin(col):
            def body(x):
                poly(pts(x, (6, 11.5), (2.2, 6), (2.2, 3.8), (4, 1), (8, 1), (9.8, 3.8), (9.8, 6)), col)
                dot(*P(x, 6, 4.4), 1.4 * u, col)
            return soft(("pin", col), body)

        def i_crate_pax(col):
            def body(x):
                box(*P(x, 0.8, 5.5), *P(x, 6.2, 11.2), col)
                ln(*pts(x, (0.8, 5.5), (6.2, 11.2)), col=col)
                dot(*P(x, 9.3, 2.2), 1.5 * u, col)
                poly(pts(x, (7.2, 11.2), (7.2, 6.5), (9.3, 4.8), (11.4, 6.5), (11.4, 11.2)), col)
            return soft(("crate_pax", col), body)

        def i_target(col):
            def body(x):
                cx0, cy0 = P(x, 6, 6)
                ring(cx0, cy0, 3.6 * u, col)
                dot(cx0, cy0, 1.3 * u, col)
                for a, b in (((6, 0), (6, 2)), ((6, 10), (6, 12)), ((0, 6), (2, 6)), ((10, 6), (12, 6))):
                    ln(*pts(x, a, b), col=col)
            return soft(("target", col), body)

        def i_thermo(col, temp):
            lvl = round(max(0.15, min(1.0, (temp - 50) / 600)) * 12) / 12

            def body(x):
                box(*P(x, 4.6, 0.8), *P(x, 7.4, 7.8), col)
                ring(*P(x, 6, 9.4), 2.2 * u, col)
                level(*P(x, 5.4, 2), *P(x, 6.6, 9.4), lvl, col)
            return soft(("thermo", lvl, col), body)

        def i_spin(col):
            def body(x):
                cx0, cy0 = P(x, 6, 6)
                arc(cx0, cy0, 4.8 * u, 110, 290, col)
                ln(*pts(x, (4.2, -0.2), (6.6, 1.2), (4.6, 3.4)), col=col)
                dot(cx0, cy0, 1.3 * u, col)
            return soft(("spin", col), body)

        def i_hex(col):
            def body(x):
                cx0, cy0 = P(x, 6, 6)
                hx = []
                for k in range(6):
                    a = _m.radians(60 * k + 30)
                    hx += [cx0 + 5.5 * u * _m.cos(a), cy0 + 5.5 * u * _m.sin(a)]
                poly(hx, col)
                dot(cx0, cy0, 1.4 * u, col)
            return soft(("hex", col), body)

        def i_sun(col, day):
            P_ = pal

            def body(x):
                cx0, cy0 = P(x, 6, 6)
                ring(cx0, cy0, 2.8 * u, col)
                if day:
                    for k in range(8):
                        a = _m.radians(45 * k)
                        ln(cx0 + 4.4 * u * _m.cos(a), cy0 + 4.4 * u * _m.sin(a),
                           cx0 + 6 * u * _m.cos(a), cy0 + 6 * u * _m.sin(a), col=col)
                else:
                    ln(*pts(x, (0, 10), (12, 10)), col=P_["line"])
            return soft(("sun", col, bool(day), P_["line"]), body)

        def i_cr(col):
            def body(x):
                glyph(P(x, 6, 6), "CR", "cr", col)
            return soft(("cr", col), body)

        def i_tag(col):
            def body(x):
                poly(pts(x, (0.8, 6.5), (6.5, 0.8), (11.2, 0.8), (11.2, 5.5), (5.5, 11.2)), col)
                dot(*P(x, 8.6, 3.4), 1.2 * u, col)
            return soft(("tag", col), body)

        def i_hold(frac, col):
            # cargo hold: a frame with stacked blocks filled from the bottom
            n = 5
            lit = round(max(0.0, min(1.0, frac)) * n)
            if frac > 0 and lit == 0:
                lit = 1

            def body(x):
                box(*P(x, 3, 0.6), *P(x, 9, 11.4), col)
                x1, y_top = P(x, 4.6, 2.2)
                x2, y_bot = P(x, 7.4, 9.8)
                bh = (y_bot - y_top - (n - 1) * 1.5) / n
                for k in range(lit):   # k = 0 is the bottom block
                    y2 = y_bot - k * (bh + 1.5)
                    rectfill(x1, y2 - bh, x2, y2, col)
            return soft(("hold", lit, col), body)

        def i_allegiance(name, col):
            # own generic symbols per allegiance (deliberately not the game's logos)
            a = (name or "").lower()

            def body(x):
                cx0, cy0 = P(x, 6, 6.3)
                if a == "federation":      # five-pointed star
                    st = []
                    for k in range(10):
                        rr = 6 * u if k % 2 == 0 else 2.5 * u
                        ang = -_m.pi / 2 + k * _m.pi / 5
                        st += [cx0 + rr * _m.cos(ang), cy0 + rr * _m.sin(ang)]
                    poly(st, col)
                elif a == "empire":        # crown
                    poly(pts(x, (1, 10.5), (1, 2.5), (3.8, 6), (6, 1.5), (8.2, 6), (11, 2.5), (11, 10.5)), col)
                elif a == "alliance":      # three linked nodes
                    nodes = [(6, 1.5), (1.5, 10.5), (10.5, 10.5)]
                    poly(pts(x, *nodes), col)
                    for g in nodes:
                        dot(*P(x, *g), 1.5 * u, col)
                elif a == "independent":   # open ring
                    arc(cx0, cy0, 5 * u, 110, 320, col)
                else:                      # other / none: square
                    box(*P(x, 2, 2), *P(x, 10, 10), col)
            return soft(("allegiance", a, col), body)

        def station_kind(stype):
            t = (stype or "").lower()
            if t in ("onfootsettlement",):
                return "settlement"
            if t in ("craterport", "surfacestation"):
                return "surfaceport"
            if t == "crateroutpost":
                return "surfaceoutpost"
            if t == "outpost":
                return "outpost"
            if t == "fleetcarrier":
                return "carrier"
            if t == "megaship":
                return "megaship"
            if t == "asteroidbase":
                return "asteroid"
            if "construction" in t:
                return "construction"
            return "ring"     # Coriolis, Orbis, Ocellus, Dodec and anything unknown

        def i_station(col, target=False, stype=""):
            # one icon per station type; targeted: the same icon smaller, inside target-lock corners
            kind = station_kind(stype)
            k = 0.62 if target else 1.0

            def body(x):
                def S(gx, gy):   # grid point, scaled around the centre for the target variant
                    return P(x, 6 + (gx - 6) * k, 6 + (gy - 6) * k)

                def SP(*grid):
                    out = []
                    for g in grid:
                        out += S(*g)
                    return out
                if kind == "ring":            # ring station with its docking slot
                    ring(*S(6, 6), 5.4 * u * k, col)
                    box(*S(3.6, 5), *S(8.4, 7), col)
                elif kind == "outpost":       # spine with habitat and docking modules
                    ln(*SP((6, 0.6), (6, 11.4)), col=col)
                    box(*S(2.4, 2.6), *S(9.6, 5.6), col)
                    box(*S(3.8, 7.6), *S(8.2, 10), col)
                elif kind == "carrier":       # flat-deck hull with bridge tower
                    poly(SP((0.6, 6.4), (11.4, 6.4), (10.4, 9.4), (1.6, 9.4)), col)
                    box(*S(6.6, 2.6), *S(9, 6.4), col)
                elif kind == "megaship":      # long hull with a row of hatches
                    poly(SP((0.6, 6), (2.6, 4), (11.4, 4), (11.4, 8), (2.6, 8)), col)
                    for gx in (4.6, 7, 9.4):
                        dot(*S(gx, 6), 0.9 * u * k, col)
                elif kind == "asteroid":      # rock with a docking slot
                    poly(SP((1.2, 4.6), (4, 1.4), (6.4, 3), (9.8, 1.6), (11.2, 6.6), (8.6, 10.8), (4.6, 9.6),
                            (1.2, 8.6)), col)
                    box(*S(4.4, 5.4), *S(7.6, 6.8), col)
                elif kind == "construction":  # scaffold frame
                    box(*S(1.4, 1.4), *S(10.6, 10.6), col)
                    ln(*SP((1.4, 1.4), (10.6, 10.6)), col=col)
                    ln(*SP((10.6, 1.4), (1.4, 10.6)), col=col)
                elif kind == "settlement":    # dome on the horizon
                    ln(*SP((0.4, 9.6), (11.6, 9.6)), col=col)
                    arc(*S(6, 9.6), 4.4 * u * k, 0, 180, col)
                    dot(*S(6, 3.2), 0.9 * u * k, col)
                elif kind == "surfaceport":   # crater with the port's pad in the middle
                    ln(*SP((0.4, 5), (2.2, 5)), col=col)
                    ln(*SP((9.8, 5), (11.6, 5)), col=col)
                    arc(*S(6, 5), 3.8 * u * k, 180, 180, col)
                    ln(*SP((4.2, 6.4), (7.8, 6.4)), col=col)
                else:                         # surface outpost: building and mast on the horizon
                    ln(*SP((0.4, 10.4), (11.6, 10.4)), col=col)
                    box(*S(1.8, 6), *S(6.6, 10.4), col)
                    ln(*SP((9.2, 10.4), (9.2, 3.2)), col=col)
                    dot(*S(9.2, 2.2), 1.1 * u * k, col)
                if target:
                    for (ax, ay), (dx, dy) in (((0, 0), (1, 1)), ((12, 0), (-1, 1)), ((0, 12), (1, -1)),
                                               ((12, 12), (-1, -1))):
                        ln(*pts(x, (ax, ay + 3 * dy), (ax, ay), (ax + 3 * dx, ay)), col=col)
            return soft(("station", kind, col, target), body)

        def i_upload(col):
            def body(x):
                ln(*pts(x, (1, 11), (11, 11)), col=col)
                ln(*pts(x, (6, 8.8), (6, 1.2)), col=col)
                ln(*pts(x, (2.6, 4.6), (6, 1.2), (9.4, 4.6)), col=col)
            return soft(("upload", col), body)

        def i_wrench(col):
            def body(x):
                ln(*pts(x, (1.2, 10.8), (7.4, 4.6)), col=col)
                ln(*pts(x, (6.2, 0.8), (7.4, 4.6), (11.2, 5.8)), col=col)
            return soft(("wrench", col), body)

        def i_bolt(col):
            def body(x):
                poly(pts(x, (7.5, 0.5), (2, 7), (5.8, 7), (4.5, 11.5), (10, 5), (6.2, 5)), col)
            return soft(("bolt", col), body)

        def i_arrow(col, angle):
            P_ = pal
            q = int(round((angle or 0) / 5.0)) * 5 % 360

            def body(x):
                cx0, cy0 = P(x, 6, 6)
                r = 6 * u
                ring(cx0, cy0, r - SW / 2, P_["faint"])
                a = _m.radians(q)
                needle = []
                for px, py in ((0, -r + 2.5 * u), (r * 0.5, r * 0.55), (0, r * 0.25), (-r * 0.5, r * 0.55)):
                    needle += [cx0 + px * _m.cos(a) - py * _m.sin(a), cy0 + px * _m.sin(a) + py * _m.cos(a)]
                fillpoly(needle, col)
            return soft(("arrow", q, col, P_["faint"]), body)

        level_col = {"red": pal["warn"], "amber": CARGO_AMBER}   # severity from exo_core -> colour

        def hull_tile():
            # ship condition next to fuel and cargo; only shown when the hull is damaged
            hull = (hd.get("ship") or {}).get("hull")
            if hull is None or hull >= exo_core.HULL_DAMAGED:
                return
            col = level_col.get(exo_core.hull_level(hull))
            tile("hull", i_wrench(col or pal["accent"]), f"{hull * 100:.0f}%", "", bc=col)

        def scoop_tile():
            # while scooping: countdown until the tank is full, and the scoop rate
            sco = hd.get("scoop")
            if not sco:
                return
            eta = sco.get("eta")
            if eta is None:
                big, small = "…", ""
            elif eta < 1:
                big, small = "FULL", ""
            else:
                m, sec = divmod(int(round(eta)), 60)
                big, small = f"{m}:{sec:02d}", f"+{sco['rate'] * 60:.1f}T/M"
            tile("scoop_timer", i_stopwatch(pal["good"]), big, small, bc=pal["good"], sc=pal["good"])

        def hold_tile():
            hold = hd.get("hold")
            if not hold or not hold[0]:
                return
            used, cap = hold
            frac = used / cap
            lcol = level_col.get(exo_core.hold_level(frac))
            tile("cargo", i_hold(frac, lcol or pal["accent"]), f"{used:.0f}T", f"/{cap}", bc=lcol)

        if getattr(self, "icon_sheet", False):   # development aid: draw every icon in a grid
            nonlocal_icons = [
                ("star", i_star("K", True)), ("gauge", i_gauge(0.6, pal["accent"])), ("flag", i_flag(pal["good"])),
                ("leaf", i_leaf(BIO)), ("chevrons", i_chevrons(pal["accent"])),
                ("fuel", i_fuel(0.6, pal["accent"])), ("alert", i_alert(pal["warn"])),
                ("planet", i_planet(pal["accent"], True)), ("foot", i_foot(pal["good"])),
                ("cross", i_cross(pal["accent"])), ("orrery", i_orrery(pal["accent"], "#ffd27a")),
                ("leaf_q", i_leaf_q(BIO)), ("vial", i_vial(0.5, BIO)), ("stopwatch", i_stopwatch(pal["good"])),
                ("clipboard", i_clipboard(pal["accent"])), ("hourglass", i_hourglass(pal["accent"])),
                ("pin", i_pin(pal["accent"])), ("crate_pax", i_crate_pax(pal["accent"])),
                ("target", i_target(pal["accent"])), ("thermo", i_thermo(pal["accent"], 300)),
                ("spin", i_spin(pal["accent"])), ("hex", i_hex(pal["accent"])), ("sun", i_sun(pal["accent"], True)),
                ("cr", i_cr(pal["accent"])), ("tag", i_tag(pal["accent"])), ("hold", i_hold(0.6, pal["accent"])),
                ("fed", i_allegiance("Federation", pal["accent"])), ("emp", i_allegiance("Empire", pal["accent"])),
                ("all", i_allegiance("Alliance", pal["accent"])), ("ind", i_allegiance("Independent", pal["accent"])),
                ("other", i_allegiance("", pal["accent"])),
                ("station", i_station(pal["accent"])), ("target stn", i_station(pal["accent"], True)),
                ("outpost", i_station(pal["accent"], stype="Outpost")),
                ("carrier", i_station(pal["accent"], stype="FleetCarrier")),
                ("megaship", i_station(pal["accent"], stype="MegaShip")),
                ("asteroid", i_station(pal["accent"], stype="AsteroidBase")),
                ("constr.", i_station(pal["accent"], stype="SpaceConstructionDepot")),
                ("settlement", i_station(pal["accent"], stype="OnFootSettlement")),
                ("surf. port", i_station(pal["accent"], stype="CraterPort")),
                ("surf. outp", i_station(pal["accent"], stype="CraterOutpost")),
                ("tgt carrier", i_station(pal["accent"], True, "FleetCarrier")),
                ("upload", i_upload(pal["accent"])),
                ("wrench", i_wrench(pal["accent"])), ("bolt", i_bolt(pal["accent"])),
                ("arrow", i_arrow(pal["accent"], 40)),
            ]
            per = 8
            for k, (name, fn) in enumerate(nonlocal_icons):
                gx, gy = 14 + (k % per) * 84, 10 + (k // per) * 64
                cy = gy + ic // 2 + 4
                cv.create_rectangle(gx - 1, cy - ic // 2 - 1, gx + ic + 1, cy + ic // 2 + 1, outline="#333333")
                fn(gx)
                cv.create_text(gx + ic // 2, cy + ic // 2 + 12, text=name, font=f_small, fill=pal["dim"])
            rows_n = (len(nonlocal_icons) + per - 1) // per
            cv.configure(width=per * 84 + 10, height=rows_n * 64 + 12)
            return

        # ---- unsold on board ----
        us = hd.get("unsold") or {}
        tot = (us.get("carto") or 0) + (us.get("bio") or 0) + (us.get("vouchers") or 0)
        if tot > 0 and self.settings.get("show_unsold", True):
            # total, with the split stacked next to it: carto, bio and vouchers, each only when non-zero
            names = {"carto": "CARTO", "bio": "BIO", "vouchers": "VOUCH"}
            parts = [(exo_core.fmt_cr(v), names[k]) for k, v in us.get("split") or []]
            big_u = exo_core.fmt_cr(tot)
            lh = f_small.metrics("linespace") - 2
            vw = max(f_small.measure(v) for v, _ in parts)
            cw_u = ic + 6 + f_big.measure(big_u) + 8 + vw + 4 + max(f_small.measure(n) for _, n in parts)
            icon_u, P_ = i_cr(pal["accent"]), pal

            def draw_unsold(x, parts=parts, big_u=big_u, lh=lh, vw=vw, icon_u=icon_u, P_=P_):
                icon_u(x)
                tx = x + ic + 6
                cv.create_text(tx, cy, text=big_u, anchor="w", font=f_big, fill=P_["title"])
                cx_ = tx + f_big.measure(big_u) + 8
                top = cy - lh * len(parts) / 2
                for i, (v, n) in enumerate(parts):
                    yy = top + lh * (i + 0.5)
                    cv.create_text(cx_ + vw, yy, text=v, anchor="e", font=f_small, fill=P_["normal"])
                    cv.create_text(cx_ + vw + 4, yy, text=n, anchor="w", font=f_small, fill=P_["dim"])
            tile("unsold", None, big_u, None, custom=draw_unsold, cw=cw_u)
        # ---- system ----
        sy = hd.get("system")
        if sy:
            # system value right next to the value on board
            small = ""
            ev_ = sy.get("edsm_value")
            if ev_ and ev_["map"] > max(sy["value_full"], sy["value"]):   # EDSM knows more bodies; FSS/MAP marks it
                small = f"FSS {exo_core.fmt_cr(ev_['fss'])} · MAP {exo_core.fmt_cr(ev_['map'])}"
            elif sy["value_full"] > sy["value"]:
                small = "→" + exo_core.fmt_cr(sy["value_full"])
            if sy["special"]:
                small += (" · " if small else "") + " ".join(sorted(set(sy["special"])))
            tile("value", i_orrery(pal["accent"], self._star_color(sy["star"])), exo_core.fmt_cr(sy["value"]), small)
            sc = sy["scoopable"]
            big_s, small_s = sy["star"] or "?", "" if sc else ("NO SCOOP" if sc is False else "")
            others = sy.get("other_stars") or []
            if others:
                # the other stars you scanned here: one dot each under the class, blue if you can scoop it
                MAXS = 6
                shown, more_t = others[:MAXS], (f"+{len(others) - MAXS}" if len(others) > MAXS else "")
                flags = tuple(bool(o["scoopable"]) for o in shown)
                r_d, step_d = 1.4 * u, 3.8 * u   # dot radius (small dot of the icon language) and step
                strip_w = int(math.ceil(len(shown) * step_d))
                lead = f_small.measure(small_s) + 5 if small_s else 0
                small_w = lead + strip_w + (f_code.measure(more_t) + 2 if more_t else 0)
                cw_s = ic + 6 + max(f_big.measure(big_s), small_w)
                lh_s = f_small.metrics("linespace")
                P_ = pal

                def body_dots(x, flags=flags, lh_s=lh_s, P_=P_):
                    # centred on the small text line, kept inside the image margin
                    my = min(REC["top"] + ic / 2 + 1 + lh_s / 2, REC["top"] + ic + M - r_d - 1)
                    for i, ok in enumerate(flags):
                        dot(x + r_d + i * step_d, my, r_d, P_["good"] if ok else NO_SCOOP_GREY)
                dots_s = soft(("star_dots", flags, lh_s, P_["good"], NO_SCOOP_GREY), body_dots, w=strip_w)
                icon_s = i_star(sy["star"], sc)

                def draw_star(x, big_s=big_s, small_s=small_s, more_t=more_t, lead=lead, strip_w=strip_w,
                              icon_s=icon_s, dots_s=dots_s, P_=P_, lh_s=lh_s):
                    tx = x + ic + 6
                    dots_s(tx + lead)   # first: its image margin may overlap the icon's and the texts
                    icon_s(x)
                    cv.create_text(tx, cy - 1, text=big_s, anchor="sw", font=f_big, fill=P_["title"])
                    if small_s:
                        cv.create_text(tx, cy + 1, text=small_s, anchor="nw", font=f_small, fill=P_["dim"])
                    if more_t:
                        cv.create_text(tx + lead + strip_w + 2, cy + 1 + lh_s / 2, text=more_t, anchor="w",
                                       font=f_code, fill=P_["dim"])
                tile("star", None, big_s, None, custom=draw_star, cw=cw_s)
            else:
                tile("star", i_star(sy["star"], sc), big_s, small_s, sc=pal["good"] if sc else pal["dim"])
            if sy["honked"]:
                frac = sy["scanned"] / sy["total"] if sy["total"] else 1
                col = pal["good"] if sy["complete"] and sy["scanned"] >= (sy["total"] or 0) else pal["accent"]
                tile("bodies", i_gauge(frac, col), f"{sy['scanned']}/{sy['total']}", "",
                     bc=col if col == pal["good"] else None)
            else:
                tile("bodies", i_gauge(0, pal["dim"]), f"{sy['scanned']}/?", "")
            if sy["new"]:
                tile("firstdisc", i_flag(pal["good"]), str(sy["new"]), "", bc=pal["good"])
            if sy["bio_signals"]:
                tile("bio", i_leaf(BIO), str(sy["bio_signals"]), f"{sy['bio_bodies']}×" if sy["bio_bodies"] > 1 else "",
                     bc=BIO)
            bt = sy.get("bio_total")
            if bt and bt["n"] > 1:   # with one open body the list below already says it all
                tile("est_best", i_leaf_q(BIO), exo_core.fmt_estimate(bt["likely"], bt["lo"], bt["hi"]),
                     "TOTAL " + exo_core.fmt_range(bt["lo"], bt["hi"]),
                     bc=BIO if bt["likely"] >= 10_000_000 else pal["title"])
            bl = sy.get("bio_list") or []
            if bl:
                # chips: body code on top, likely value below (not the optimistic top), one dot per bio signal
                MAXC = 3
                chips, rest = bl[:MAXC], len(bl) - MAXC
                chip_w = max(f_code.measure(c["name"].upper()[:5] + " ✔") + 4 + 5 * min(c["n"], 6) for c in chips)
                chip_w = max(chip_w, f_small.measure("≈88.8M")) + 10
                cw_b = len(chips) * chip_w + (f_code.measure(f"+{rest}") + 6 if rest > 0 else 0)
                P_ = pal

                def draw_bio_list(x, chips=chips, rest=rest, chip_w=chip_w, P_=P_):
                    for i, c in enumerate(chips):
                        xx = x + i * chip_w
                        done = c["done"]
                        col = P_["faint"] if done else (BIO if c["likely"] >= 10_000_000 else P_["title"])
                        label = c["name"].upper()[:5] + (" ✔" if done else "")
                        cv.create_text(xx, cy - 1, text=label, anchor="sw", font=f_code, fill=col)
                        lx = xx + f_code.measure(label) + 4
                        for k in range(0 if done else min(c["n"], 6)):   # one dot per bio signal
                            cv.create_oval(lx + k * 5, cy - 7, lx + 3 + k * 5, cy - 4, fill=col, outline="")
                        val = exo_core.fmt_estimate(c["likely"], c["lo"], c["hi"]) if c["likely"] else "?"
                        cv.create_text(xx, cy + 1, text=val, anchor="nw", font=f_small, fill=col)
                    if rest > 0:
                        cv.create_text(x + len(chips) * chip_w, cy, text=f"+{rest}", anchor="w", font=f_code,
                                       fill=P_["dim"])
                tile("bio_list", None, None, None, custom=draw_bio_list, cw=cw_b)
        # ---- route ----
        ri = hd.get("route")
        if ri:
            if ri.get("off_route"):
                tile("route", i_chevrons(pal["warn"]), "—", "OFF", bc=pal["warn"], sc=pal["warn"])
            elif ri.get("jumps", 0) == 0:
                tile("route", i_chevrons(pal["good"]), "✔", "", bc=pal["good"])
            else:
                tile("route", i_chevrons(pal["accent"]), f"{ri['jumps']}", f"{ri['ly']:.0f} LY")
            bo = ri.get("boost")
            if bo and (bo["n"] or bo["wd"]):
                nxt_b = bo["next"]
                bcol = pal["good"] if nxt_b else None
                small = f"{bo['wd']} WD" if bo["wd"] else ""
                if nxt_b:
                    small = ("NEXT N" if nxt_b == "N" else "NEXT WD") + (" · " + small if small else "")
                tile("boost", i_bolt(bcol or pal["accent"]), f"{bo['n']} N", small, bc=bcol, sc=bcol)
            fuel, tank = ri.get("fuel"), ri.get("tank")
            if fuel is not None:
                ok = ri.get("fuel_left_at_dest") is None or ri["fuel_left_at_dest"] >= 0
                col = pal["accent"] if ok else pal["warn"]
                small = ""
                if ri.get("need_total") is not None and ri.get("jumps"):
                    small = f"−{ri['need_total']:.0f}T " + ("✔" if ok else f"✖ {ri.get('reach', 0)}J")
                tile("fuel", i_fuel(fuel / tank if tank else 1, col), f"{fuel:.0f}T", small,
                     bc=None if ok else pal["warn"], sc=pal["dim"] if ok else pal["warn"])
            scoop_tile()
            hold_tile()   # after fuel and the scoop timer
            hull_tile()
        if not ri:
            scoop_tile()
            hold_tile()
            hull_tile()
        # ---- missions ----
        mi = hd.get("missions")
        base_pal = pal
        if mi and self.settings.get("show_missions", True):
            pal = palette(self.settings.get("mission_accent", "#3fb6ff"), MISSION_BG)
            pal["good"] = "#ffffff"   # positive within the blue row
            tiles.append(("ROW", pal, "missions"))
            rew = exo_core.fmt_cr(mi["reward"]) if mi["reward"] else ""
            tile("missions", i_clipboard(pal["accent"]), f"{mi['count']}/20", rew,
                 bc=pal["warn"] if mi["count"] >= 20 else None)
            nx = mi.get("next")
            if nx and nx.get("left") is not None:
                urgent = nx["left"] < 3600
                tile("m_expiry", i_hourglass(pal["warn"] if urgent else pal["accent"]), exo_core.fmt_dur(nx["left"]),
                     "",
                     bc=pal["warn"] if urgent else None, sc=pal["warn"] if urgent else None)
            if mi["dests"]:
                n = len(mi["dests"])
                if mi["turn_in"]:
                    small, col = f"✔ {mi['turn_in']} HERE", pal["good"]
                elif mi["here"]:
                    small, col = f"✔ {mi['here']} IN SYSTEM", pal["good"]
                else:
                    top = max(mi["dests"].items(), key=lambda kv: kv[1])
                    small, col = top[0].upper()[:12], None
                tile("m_dest", i_pin(col or pal["accent"]), str(n), small,
                     bc=col, sc=col)
            if mi["cargo"] or mi["pax"]:
                parts = []
                if mi["cargo"]:
                    parts.append(f"{mi['cargo']}T")
                if mi["pax"]:
                    parts.append(f"{mi['pax']} PAX")
                risk = mi["wanted"] or mi["illegal"]
                small = ""
                if mi["wanted"]:
                    small = "⚠ WANTED"
                elif mi["illegal"]:
                    small = "⚠ ILLEGAL"
                tile("m_cargo", i_crate_pax(pal["warn"] if risk else pal["accent"]), " · ".join(parts), small,
                     bc=pal["warn"] if risk else None, sc=pal["warn"] if risk else None)
            am = mi.get("active")
            if am:
                title = am["title"]
                if len(title) > 20:
                    title = title[:19] + "…"
                where = am["dest_st"] or am["dest_sys"]
                bits = [f"→{where.upper()[:14]}"] if where else []
                if am.get("left") is not None:
                    bits.append(exo_core.fmt_dur(am["left"]))
                if am.get("reward"):
                    bits.append(f"{exo_core.fmt_cr(am['reward'])} CR")
                urgent = am.get("left") is not None and am["left"] < 3600
                tile("m_active", i_target(pal["good"]), title, " · ".join(bits), bc=pal["title"],
                     sc=pal["warn"] if urgent else pal["good"], bf=f_bigtext)
        pal = base_pal
        # ---- station (docked, or a targeted station in this system) ----
        si = hd.get("station")
        if si and self.settings.get("show_station", True):
            pal = palette(self.settings.get("station_accent", "#c59bff"), STATION_BG)
            pal["good"] = "#9dffb0"
            tiles.append(("ROW", pal, "station"))
            name = si["name"] if len(si["name"]) <= 24 else si["name"][:23] + "…"
            bits = []
            if si["pad"]:
                bits.append(f"PAD {si['pad']}")
            elif si["target"] and si["max_pad"]:
                bits.append(f"PAD {si['max_pad']}")   # largest pad there
            if si["dist_ls"]:
                bits.append(f"{exo_core.fmt_cr(si['dist_ls'])} LS")
            if si["target"] and not si["known"]:
                bits.append("?")   # services unknown: never visited and no online data
            elif si["source"] == "edsm":
                bits.append("EDSM")   # third-party data is always marked
            tile("s_name", i_station(pal["accent"], si["target"], si["type"]), name, " · ".join(bits), bf=f_bigtext)
            h = si["has"]
            # what you carry but cannot sell here
            carried = (("UC", si["carto"], h["uc"]), ("VISTA", si["bio"], h["vg"]))
            miss = [w for w, amt, ok_ in carried if amt and not ok_]
            if not si["known"]:
                pass
            elif si["sell_here"]:
                tile("s_sell", i_upload(pal["good"]), exo_core.fmt_cr(si["sell_here"]),
                     ("NO " + "/".join(miss)) if miss else "", bc=pal["good"], sc=pal["warn"])
            elif miss:
                tile("s_sell", i_upload(pal["warn"]), "✖", "NO " + "/".join(miss), bc=pal["warn"], sc=pal["warn"])
            svc_rows = [
                [("UC", h["uc"]), ("VISTA", h["vg"]), ("FUEL", h["refuel"]), ("REP", h["repair"]), ("ARM", h["rearm"])],
                [("SHIP", h["shipyard"]), ("OUTF", h["outfitting"]), ("MAT", h["mattrader"]),
                 ("TECH", h["techbroker"]), ("IF", h["factors"]), ("BM", h["blackmarket"])],
            ]
            cw_s = max(sum(f_code.measure(t) + 9 for t, _ in r) for r in svc_rows) - 3
            ph = f_code.metrics("linespace") + 1   # pip height
            P_ = pal

            def draw_services(x, svc_rows=svc_rows, P_=P_, ph=ph):
                # two rows of service pips, stacked around the row centre
                for ri, rowp in enumerate(svc_rows):
                    y1 = cy - ph - 1 if ri == 0 else cy + 2
                    xx = x
                    for t, on in rowp:
                        w = f_code.measure(t) + 6
                        cv.create_rectangle(xx, y1, xx + w, y1 + ph, outline=P_["accent"] if on else P_["faint"])
                        cv.create_text(xx + w // 2, y1 + ph // 2 + 1, text=t, font=f_code,
                                       fill=P_["title"] if on else P_["faint"])
                        xx += w + 3
            if si["known"]:
                tile("s_services", None, None, None, custom=draw_services, cw=cw_s)
            if si["faction"]:
                fac = si["faction"] if len(si["faction"]) <= 22 else si["faction"][:21] + "…"
                fb = [x.upper()[:12] for x in (si["allegiance"], si["faction_state"]) if x]
                tile("s_faction", i_allegiance(si["allegiance"], pal["accent"]), fac, " · ".join(fb), bf=f_bigtext)
            cg = si.get("cargo")
            if cg and cg["priced"] and not si["target"]:   # cargo value at this market (hold gauge is in the main bar)
                if cg["value"]:
                    small = f"{cg['sellable']}T" + (f" · {cg['no_demand']}T ✖" if cg["no_demand"] else "")
                    tile("s_cargo", i_tag(pal["accent"]), exo_core.fmt_cr(cg["value"]), small)
                else:
                    tile("s_cargo", i_tag(pal["warn"]), f"{cg['count']}T", "NO DEMAND", sc=pal["warn"])
        pal = base_pal
        # ---- planet ----
        pl = hd.get("planet")
        if pl:
            pal = palette(self.settings.get("planet_accent", "#4fd46a"), PLANET_BG)
            BIO = "#d9ff8f"   # lighter lime so bio stands out in the green row
            tiles.append(("ROW", pal, "planet"))  # separator
            row_start = len(tiles)
            g = f"{pl['gravity']:.2f}G" if pl["gravity"] is not None else pl["name"]
            gcol = pal["warn"] if (pl["gravity"] or 0) > 2.5 else None
            tile("p_gravity", i_planet(pal["accent"], pl["landed"]), g, "",
                 bc=gcol)
            if pl.get("temp"):
                at = exo_core.atmo_short(pl.get("atmo_text") or "")
                if pl.get("pressure") and at:
                    at += f" {pl['pressure'] / 101325:.2f}"
                tile("p_temp", i_thermo(pal["accent"], pl["temp"]), f"{pl['temp']:.0f}K", at or "VACUUM")
            lt = pl.get("local_time")
            sd = pl.get("solar_day")
            if lt is not None and sd:
                hh, mm = int(lt), int((lt % 1) * 60)
                if 6 <= lt < 18:
                    nxt, what = (18 - lt) / 24 * sd, "↓"
                else:
                    nxt, what = ((6 - lt) % 24) / 24 * sd, "↑"
                tile("p_localtime", i_sun(pal["accent"], 6 <= lt < 18), f"{hh:02d}:{mm:02d}",
                     f"{what} {exo_core.fmt_dur(nxt)}")
            if pl.get("rot_s"):
                if sd == float("inf"):
                    day, small = "∞", ""
                else:
                    day = exo_core.fmt_period(sd or pl["rot_s"])
                    small = ""
                    if pl.get("tidal"):
                        small = "LOCKED"
                    elif pl["rot_s"] < 0:
                        small = "RETRO"
                if pl.get("orbit_s"):
                    small = (small + " " if small else "") + f"○{exo_core.fmt_period(pl['orbit_s'])}"
                if lt is None and not pl.get("calibrated") and sd != float("inf"):
                    small += " · CAL?"
                tile("p_day", i_spin(pal["accent"]), day, small)
            if pl.get("rare"):
                txt = " · ".join(f"{exo_core.ELEMENT_SYMBOL.get(n.lower(), n[:2])} {p:.1f}%" for n, p in pl["rare"])
                tile("p_materials", i_hex(pal["accent"]), txt, "RARE MATERIALS")
            if pl["species"] or pl["bio"]:
                # species as codes with 3 pips
                sp_list = pl["species"][:6]
                missing = max(0, pl["bio"] - len(sp_list))
                cw = (len(sp_list) + missing) * (f_code.measure("WWWW") + 6)

                def draw_species(x, sp_list=sp_list, missing=missing):
                    step = f_code.measure("WWWW") + 6
                    for i, spd in enumerate(sp_list + [None] * missing):
                        xx = x + i * step
                        code = (spd["genus"][:4].upper() if spd else "????")
                        stage = spd["stage"] if spd else 0
                        col = BIO if stage >= 3 else (pal["title"] if stage else pal["dim"])
                        cv.create_text(xx + step // 2 - 3, cy - 6, text=code, font=f_code, fill=col)
                        pw = (step - 14) // 3
                        for k in range(3):
                            x0 = xx + 2 + k * (pw + 3)
                            cv.create_rectangle(x0, cy + 5, x0 + pw, cy + 9,
                                                fill=(BIO if stage >= 3 else pal["accent"]) if k < stage else "",
                                                outline=pal["line"])
                tile("p_species", None, None, None, custom=draw_species, cw=cw)
                val = pl["exo_done"]
                small = f"{pl['done']}/{pl['bio']}"
                if pl["exo_pending"]:
                    small += f" +{exo_core.fmt_cr(pl['exo_pending'])}"
                pv = pl.get("pred")
                if not val and not pl["exo_pending"] and pv and pv[1] > 0:
                    # the likely value, with the full range (lowest to highest possible) below it
                    tile("p_exobio", i_leaf_q(BIO), exo_core.fmt_estimate(pv[3], pv[0], pv[1]),
                         exo_core.fmt_range(pv[0], pv[1]),
                         bc=BIO if pv[3] >= 10_000_000 else pal["title"])
                else:
                    if pv and pv[1] > 0 and pl["done"] < pl["bio"]:
                        small += " " + exo_core.fmt_estimate(pv[3], pv[0], pv[1])
                    frac = pl["done"] / pl["bio"] if pl["bio"] else 0
                    tile("p_exobio", i_vial(frac, BIO), exo_core.fmt_cr(val), small,
                         bc=BIO if val else pal["title"])
            smp = pl["sample"]
            if smp:
                ok = smp["dist"] >= smp["need"]
                col = pal["good"] if ok else pal["warn"]
                icon = i_cross(col)
                if smp.get("heading") is not None and smp.get("bearing") is not None:
                    icon = i_arrow(col, smp["bearing"] - smp["heading"])
                tile("p_sample", icon, f"{smp['dist']:.0f}M", ("≥" if ok else "<") + f"{smp['need']}",
                     bc=col, sc=col)
            if pl.get("source") == "edsm":
                # third-party data is always marked: on the first planet tile shown (whichever tiles are on)
                for i in range(row_start, len(tiles)):
                    t = tiles[i]
                    if t[5] is None:   # not a custom-drawn tile
                        tiles[i] = t[:2] + ((f"{t[2]} · " if t[2] else "") + "EDSM",) + t[3:]
                        break
        # ---- warnings: own grey row at the bottom, each warning's backlight keeps pulsing ----
        # exo_core decides which warnings apply; this only draws them (WARNING_LOOK)
        warns = hd.get("warnings") or []
        if warns:
            pal = palette(WARN_ACCENT, WARN_BG)
            tiles.append(("ROW", pal, "warnings"))
            icons = {"alert": i_alert, "wrench": i_wrench, "fuel": lambda c: i_fuel(0.15, c), "foot": i_foot}
            for w in warns:
                icon_name, big, small = WARNING_LOOK[w["kind"]]
                col = {"amber": CARGO_AMBER, "good": FOOTFALL_BLUE}.get(w["severity"], WARN_TEXT)
                tile(w["key"], icons[icon_name](col), big, small.format(v=w["value"]), bc=col, sc=col, pulse=True)
            pal = main_pal
        if not tiles:
            tile(None, i_star("", None), "—", "WAITING FOR JOURNAL")

        # ---- layout: split the tiles into rows; _animate_rows orders them by ROW_RANK ----
        pad, gap = 12, 11
        rows, cur, row_pals, cur_pal = [], [], [], main_pal
        row_kinds, cur_kind = [], "main"
        for t in tiles:
            if len(t) in (2, 3) and t[0] == "ROW":
                if cur:
                    rows.append(cur)
                    row_pals.append(cur_pal)
                    row_kinds.append(cur_kind)
                cur, cur_pal, cur_kind = [], t[1], (t[2] if len(t) == 3 else "other")
            else:
                cur.append(t)
        if cur:
            rows.append(cur)
            row_pals.append(cur_pal)
            row_kinds.append(cur_kind)
        row_cy = [set_cy] * len(rows)
        rows, row_pals, row_kinds, row_cy, prog = self._animate_rows(rows, row_pals, row_kinds, row_cy)
        self.row_boxes = []   # (kind, x, y, w, h) per drawn row, for screenshots/tests

        def tw(t):
            icon, big, small, bc, scol, custom, cw, bf, _glow = t
            return cw if custom else ic + 6 + max(bf.measure(big), f_small.measure(small) if small else 0)

        row_w = [pad * 2 + 24 + sum(tw(t) for t in r) + gap * (len(r) - 1) for r in rows]
        # the main bar is always the widest row: if a row below is wider,
        # stretch the main bar (extra space between tiles)
        gaps = [gap] * len(rows)
        sl = 12
        margin = int(self.settings.get("bar_margin", 10))
        # sliding rows: first slide (vertical), then the rows above change width
        slide = [_ease(min(1.0, max(0.0, (pp - 0.35) / 0.65))) for pp in prog]
        wfac = [_ease(min(1.0, pp / 0.35)) for pp in prog]
        # bottom-up: each row fits well inside the slanted lower edge of the row above
        for k in range(len(rows) - 2, -1, -1):
            target = max((row_w[j] + 2 * (sl + margin)) * wfac[j] for j in range(k + 1, len(rows)))
            if target > row_w[k]:
                if len(rows[k]) > 1:
                    gaps[k] = gap + (target - row_w[k]) / (len(rows[k]) - 1)
                row_w[k] = target
        # whole pixels: Tk returns the width as text later. Rows still fully hidden do not count.
        W = int(math.ceil(max(w for w, sd in zip(row_w, slide) if sd > 0)))
        sl = 12
        # rows touch (no vertical gap); a sliding row hangs partly behind the row above it
        tops, y = [], 0.0
        for ri_ in range(len(rows)):
            vis = H * slide[ri_]
            tops.append(int(round(y + vis - H)))
            y += vis
        total_h = int(math.ceil(y))
        last_full = max([k for k in range(len(rows)) if slide[k] > 0] or [0])
        # draw bottom row first, so every row covers the one sliding out from behind it
        for ri_ in range(len(rows) - 1, -1, -1):
            r = rows[ri_]
            if slide[ri_] <= 0:
                continue
            rp = row_pals[ri_]
            rw = row_w[ri_]
            x0 = (W - rw) // 2
            y0 = tops[ri_]
            ycy = y0 + cy_base
            set_row_cy = row_cy[ri_]
            if slide[ri_] >= 1:
                self.row_boxes.append((row_kinds[ri_], x0, y0, rw, H))
            # background: trapezoid with slanted lower corners (HUD style)
            cv.create_polygon(x0, y0, x0 + rw, y0, x0 + rw - sl, y0 + H, x0 + sl, y0 + H, fill=rp["bg"], outline="")
            cv.create_line(x0 + sl, y0 + H - 1, x0 + rw - sl, y0 + H - 1, fill=rp["line"])
            # slanted ends as anti-aliased images on top of the (aliased) polygon
            for side in ("left", "right"):
                img, ix = self._slant_image(side, x0, rw, sl, H, rp)
                cv.create_image(ix, y0, image=img, anchor="nw")
            if ri_ == last_full:
                cv.create_rectangle(W // 2 - 40, y0 + H - 3, W // 2 + 40, y0 + H - 1, fill=rp["accent"], outline="")
            x = x0 + pad + 12
            for i, t in enumerate(r):
                icon, big, small, bc, scol, custom, cw, bf, glow = t
                w = tw(t)
                # draw functions use cy; shift it temporarily per row
                cy = ycy
                set_row_cy(ycy)
                g = gaps[ri_]
                if glow:
                    # backlight: a soft light in the row colour fades in behind the tile and out again.
                    # Only its two images change per frame (_glow_tick), the bar is not redrawn.
                    # a warning glows in its own colour (red, amber, blue), the row itself stays grey
                    grp = dict(rp, accent=bc) if glow < 0 else rp
                    gl = {"t0": glow, "x": int(x - g / 2), "y": y0 + 1, "w": int(w + g), "h": H - 3,
                          "rp": grp, "icons": []}
                    gl["lvl"] = self._glow_step(time.monotonic() - glow, glow < 0)
                    gl["item"] = cv.create_image(gl["x"], gl["y"], image=self._glow_image(gl, gl["lvl"]),
                                                 anchor="nw")
                    self._glow = gl
                    self._glowing.append(gl)
                if custom:
                    custom(x)
                    self._glow = None
                else:
                    icon(x)
                    self._glow = None
                    tx = x + ic + 6
                    if small:
                        cv.create_text(tx, cy - 1, text=big, anchor="sw", font=bf, fill=bc)
                        cv.create_text(tx, cy + 1, text=small, anchor="nw", font=f_small, fill=scol)
                    else:
                        cv.create_text(tx, cy, text=big, anchor="w", font=bf, fill=bc)
                x += w
                g = gaps[ri_]
                if i < len(r) - 1:
                    cv.create_line(x + g / 2, y0 + 9, x + g / 2, y0 + H - 9, fill=rp["faint"])
                x += g
        self.row_boxes.reverse()
        cv.configure(width=W, height=max(1, total_h))
        self.labels_primed = True
        if self._glowing and self._glow_after is None and self.root is not None:
            self._glow_after = self.root.after(GLOW_FRAME_MS, self._glow_tick)
        if self.panel_label is not None:
            lines = self.state.lines(True, True, True)
            summary = [r[0] for r in lines if r[1] not in ("head", "bar") and r[0]][:4]
            self.panel_label.configure(text="\n".join(summary))
        self.dirty = False

    @staticmethod
    def _glow_step(age, pulse=False):
        if pulse:   # warnings: a slow, endless pulse; the phase follows the clock so re-renders do not jump
            ph = (time.monotonic() % PULSE_S) / PULSE_S
            return round((0.25 + 0.75 * (0.5 - 0.5 * math.cos(2 * math.pi * ph))) * GLOW_STEPS)
        return round(glow_level(age) * GLOW_STEPS)

    def _glow_rows(self, gl, lvl):
        """Pixel rows (r, g, b) of a tile's backlight at step lvl, cached."""
        cache = self.__dict__.setdefault("_glow_cache", {})
        rp = gl["rp"]
        key = ("rows", gl["w"], gl["h"], lvl, rp["bg"], rp["accent"])
        rows = cache.get(key)
        if rows is None:
            if len(cache) > 800:
                cache.clear()
            akey = ("alpha", gl["w"], gl["h"])
            alpha = cache.get(akey)
            if alpha is None:
                alpha = cache[akey] = softraster.glow_alpha(gl["w"], gl["h"])
            rows = cache[key] = softraster.glow_rows(alpha, rp["bg"], rp["accent"], GLOW_MAX * lvl / GLOW_STEPS)
        return rows

    def _glow_image(self, gl, lvl):
        cache = self.__dict__.setdefault("_glow_cache", {})
        rp = gl["rp"]
        key = ("img", gl["w"], gl["h"], lvl, rp["bg"], rp["accent"])
        img = cache.get(key)
        if img is None:
            img = tk.PhotoImage(width=gl["w"], height=gl["h"])
            img.put(softraster.photo_data([[softraster.rgb_hex(p) for p in r] for r in self._glow_rows(gl, lvl)]))
            cache[key] = img
        return img

    def _icon_on_glow(self, lk, layer, ox, oy, gl, lvl=None):
        """An icon composited onto its piece of the tile's backlight, cached."""
        lvl = gl["lvl"] if lvl is None else lvl
        gx, gy = ox - gl["x"], oy - gl["y"]
        side_h, side_w = len(layer), len(layer[0])
        rp = gl["rp"]
        cache = self.__dict__.setdefault("_glow_cache", {})
        key = ("icon", lk, gx, gy, gl["w"], gl["h"], lvl, rp["bg"], rp["accent"])
        img = cache.get(key)
        if img is None:
            rows = self._glow_rows(gl, lvl)
            if 0 <= gx and 0 <= gy and gy + side_h <= len(rows) and gx + side_w <= len(rows[0]):
                bg = [r[gx:gx + side_w] for r in rows[gy:gy + side_h]]
            else:
                bg = rp["bg"]
            img = tk.PhotoImage(width=side_w, height=side_h)
            img.put(softraster.photo_data(softraster.composite(layer, bg)))
            cache[key] = img
        return img

    def _glow_tick(self):
        """Animate the lit-up tiles by swapping their glow and icon images; no full redraw."""
        self._glow_after = None
        now = time.monotonic()
        alive = []
        try:
            for gl in self._glowing:
                pulse = gl["t0"] < 0
                age = now - gl["t0"]
                lvl = self._glow_step(age, True) if pulse else (0 if age >= GLOW_TOTAL else self._glow_step(age))
                if lvl != gl["lvl"]:
                    gl["lvl"] = lvl
                    self.canvas.itemconfigure(gl["item"], image=self._glow_image(gl, lvl))
                    for item, lk, ox, oy in gl["icons"]:
                        layer = self.__dict__.get("_layer_cache", {}).get(lk)
                        if layer:
                            self.canvas.itemconfigure(item, image=self._icon_on_glow(lk, layer[0], ox, oy, gl, lvl))
                if pulse or age < GLOW_TOTAL:
                    alive.append(gl)
        except tk.TclError:
            alive = []
        self._glowing = alive
        if alive and self.root is not None:
            self._glow_after = self.root.after(GLOW_FRAME_MS, self._glow_tick)

    def _animate_rows(self, rows, pals, kinds, cys):
        """Add rows that are sliding away and give every row its progress (0 hidden .. 1 shown)."""
        now = time.monotonic()
        A = self._rows_anim
        first = not self.labels_primed
        present = set(kinds)
        for row, pal, kind, scy in zip(rows, pals, kinds, cys):
            if kind == "main":
                continue
            a = A.get(kind)
            if a is None:
                a = A[kind] = {"dir": 1, "t0": now - (ROW_ANIM_S if first else 0), "p0": 0.0}
            elif a["dir"] < 0:   # came back while sliding away
                a["p0"], a["t0"], a["dir"] = self._row_progress(a, now), now, 1
            a.update(row=row, pal=pal, set_cy=scy)
        for kind, a in list(A.items()):
            if kind in present:
                continue
            if a["dir"] > 0:
                a["p0"], a["t0"], a["dir"] = self._row_progress(a, now), now, -1
            if self._row_progress(a, now) <= 0:
                del A[kind]
                continue
            rows.append(a["row"])
            pals.append(a["pal"])
            kinds.append(kind)
            cys.append(a["set_cy"])
        order = sorted(range(len(rows)), key=lambda k: (ROW_RANK.get(kinds[k], 3), k))
        rows, pals, kinds, cys = ([x[k] for k in order] for x in (rows, pals, kinds, cys))
        prog = [1.0 if k == "main" else self._row_progress(A[k], now) for k in kinds]
        if any(0.0 < p < 1.0 for p in prog) or any(k not in present for k in kinds):
            self._schedule_anim()
        return rows, pals, kinds, cys, prog

    @staticmethod
    def _row_progress(a, now):
        p = a["p0"] + a["dir"] * (now - a["t0"]) / ROW_ANIM_S
        return min(1.0, max(0.0, p))

    def _schedule_anim(self):
        if self._anim_after is not None or self.root is None:
            return

        def frame():
            self._anim_after = None
            self.dirty = True
            try:
                self.render()
            except tk.TclError:
                pass
        self._anim_after = self.root.after(16, frame)

    def _slant_image(self, side, x0, rw, sl, H, rp):
        """Anti-aliased image of one slanted end of a row: background, accent edge, bottom line."""
        strip = sl + 4
        if side == "left":
            ix = int(math.floor(x0)) - 1
        else:
            ix = int(math.ceil(x0 + rw)) - strip + 1
        ox = x0 - ix                                   # row's left edge in image coordinates
        frac_l = round((ox % 1) * 4) / 4
        key = (side, strip, H, sl, frac_l, round(rw % 1 * 4) / 4, rp["bg"], rp["accent"], rp["line"])
        cache = self.__dict__.setdefault("_slant_cache", {})
        if key not in cache:
            if len(cache) > 64:
                cache.clear()
            L, R = ox, ox + rw
            ops = [("fill", [L, 0, R, 0, R - sl, H, L + sl, H], rp["bg"]),
                   ("line", [L + sl, H - 0.5, R - sl, H - 0.5], 1.0, rp["line"])]
            if side == "left":
                ops.append(("line", [L + 0.5, 0, L + sl + 0.5, H], 1.3, rp["accent"]))
            else:
                ops.append(("line", [R - 0.5, 0, R - sl - 0.5, H], 1.3, rp["accent"]))
            img = tk.PhotoImage(width=strip, height=H)
            img.put(softraster.photo_data(softraster.render(strip, H, ops, TRANSPARENT)))
            cache[key] = img
        return cache[key], ix

    def tick(self):
        try:
            if self.top is not None:
                if self.state.scooping:
                    self.dirty = True
                while self._online_results:
                    kind, addr, data = self._online_results.pop(0)
                    {"stations": self.state.set_online_stations, "value": self.state.set_edsm_value,
                     "bodies": self.state.set_online_bodies}[kind](addr, data)
                    self.dirty = True
                want = float(self.settings["alpha"])
                if self.settings.get("combat_mode") == "dim" and self.hardpoints:
                    want *= COMBAT_DIM
                if want != self.cur_alpha:
                    self.top.attributes("-alpha", want)
                    self.cur_alpha = want
                if self.dirty:
                    self.render()
                if self.should_show():
                    if self.top.state() == "withdrawn":
                        self.top.deiconify()
                        self.top.after(50, self.make_click_through)
                    self.top.attributes("-topmost", True)
                    self.top.lift()
                elif self.top.state() != "withdrawn":
                    self.top.withdraw()
        except tk.TclError:
            pass
        except Exception as e:   # never stop ticking because of one bad frame
            logger.exception(f"tick failed: {e}")
        if self.root is not None:
            self.root.after(1000, self.tick)


P = Plugin()


# ======================= EDMC hooks =======================
def plugin_start3(plugin_dir: str) -> str:
    P.plugin_dir = plugin_dir
    P.load_settings()
    P.load_calibrations()
    try:
        P.replay()
    except Exception as e:
        logger.exception(f"replay failed: {e}")
    return PLUGIN_NAME


def plugin_stop() -> None:
    if P.top is not None:
        try:
            P.top.destroy()
        except tk.TclError:
            pass
        P.top = None
    P.root = None


def plugin_app(parent: tk.Frame):
    P.root = parent.winfo_toplevel()
    frame = tk.Frame(parent)
    tk.Label(frame, text="Exploration:").grid(row=0, column=0, sticky="nw")
    P.panel_label = tk.Label(frame, text="…", justify="left", anchor="w")
    P.panel_label.grid(row=0, column=1, sticky="w")
    cal = tk.Frame(frame)
    cal.grid(row=1, column=0, columnspan=2, sticky="w")
    tk.Label(cal, text="Mark sun:").pack(side="left")
    for kind, label in (("sunrise", "Sunrise"), ("noon", "Noon"), ("sunset", "Sunset")):
        tk.Button(cal, text=label, command=lambda k=kind: P.calibrate(k), padx=4, pady=0).pack(side="left", padx=2)
    P.panel_status = tk.Label(frame, text="", anchor="w")
    P.panel_status.grid(row=2, column=0, columnspan=2, sticky="w")
    P.build_overlay()
    P.root.after(1000, P.tick)
    P.root.after(1500, P.maybe_lookup)   # Status.json may not change for a while after a restart
    return frame


def journal_entry(cmdr, is_beta, system, station, entry, state):
    try:
        if P.state.journal(entry):
            P.dirty = True
        if entry.get("event") == "NavRoute" and not entry.get("Route"):
            # the journal event has no route; it is in NavRoute.json (written just before)
            P.reload_route()
            if P.root is not None:
                P.root.after(1500, P.reload_route)  # once more, in case the file is written slightly later
            P.dirty = True
        if entry.get("event") in ("FSDJump", "Location", "CarrierJump"):
            P.maybe_lookup()
        if entry.get("event") == "Market":
            P.reload_market()   # prices are in Market.json, not in the event
        if entry.get("event") in ("Docked", "Undocked", "DockingGranted", "Cargo", "HullDamage",
                                  "RepairAll", "Repair", "Loadout", "RefuelAll", "RefuelPartial"):
            P.dirty = True
    except Exception as e:
        logger.exception(f"journal_entry error on {entry.get('event')}: {e}")


def dashboard_entry(cmdr, is_beta, entry):
    try:
        P.gui_focus = entry.get("GuiFocus", 0) or 0
        fl = entry.get("Flags") or 0
        # combat = hardpoints deployed (bit 6) in combat HUD mode. In analysis mode (bit 27) bit 6
        # means scanners/utilities are deployed, and in supercruise (bit 4) you cannot fight.
        P.hardpoints = bool(fl & (1 << 6)) and not fl & (1 << 27) and not fl & (1 << 4)
        P.state.status(entry)
        P.maybe_lookup()
        P.dirty = True
    except Exception as e:
        logger.exception(f"dashboard_entry error: {e}")


def plugin_prefs(parent, cmdr, is_beta):
    F = nb.Frame if nb else ttk.Frame
    frame = F(parent)
    s = P.settings
    P.vars = {
        "enabled": tk.BooleanVar(value=s["enabled"]),
        "show_system": tk.BooleanVar(value=s["show_system"]),
        "show_planet": tk.BooleanVar(value=s["show_planet"]),
        "show_route": tk.BooleanVar(value=s.get("show_route", True)),
        "show_unsold": tk.BooleanVar(value=s.get("show_unsold", True)),
        "show_missions": tk.BooleanVar(value=s.get("show_missions", True)),
        "show_station": tk.BooleanVar(value=s.get("show_station", True)),
        "online_stations": tk.BooleanVar(value=s.get("online_stations", True)),
        "edsm_value": tk.BooleanVar(value=s.get("edsm_value", True)),
        "edsm_bodies": tk.BooleanVar(value=s.get("edsm_bodies", True)),
        "accent": tk.StringVar(value=s.get("accent", "#ff7100")),
        "mission_accent": tk.StringVar(value=s.get("mission_accent", "#3fb6ff")),
        "station_accent": tk.StringVar(value=s.get("station_accent", "#c59bff")),
        "planet_accent": tk.StringVar(value=s.get("planet_accent", "#4fd46a")),
        "width": tk.StringVar(value=str(s.get("width", 400))),
        "only_when_game_focused": tk.BooleanVar(value=s["only_when_game_focused"]),
        "hide_on_maps": tk.BooleanVar(value=s["hide_on_maps"]),
        "layout": tk.StringVar(value="bar" if s.get("layout", "bar") == "bar" else "panels"),
        "bar_y": tk.StringVar(value=str(s.get("bar_y", 0))),
        "bar_x_offset": tk.StringVar(value=str(s.get("bar_x_offset", 0))),
        "bar_margin": tk.StringVar(value=str(s.get("bar_margin", 10))),
        "x": tk.StringVar(value=str(s["x"])),
        "y": tk.StringVar(value=str(s["y"])),
        "font_size": tk.StringVar(value=str(s["font_size"])),
        "alpha": tk.StringVar(value=str(s["alpha"])),
        "combat_mode": tk.StringVar(value=s.get("combat_mode", "dim")),
        "labels_on_change": tk.BooleanVar(value=s.get("labels_on_change", True)),
    }
    Chk = nb.Checkbutton if nb else ttk.Checkbutton
    Lbl = nb.Label if nb else ttk.Label
    r = 0
    Lbl(frame, text=f"FlightDeck v{VERSION}").grid(row=r, column=0, columnspan=2, sticky="w", padx=10, pady=(10, 4))
    r += 1
    for key, text in [("enabled", "Show overlay"), ("show_system", "Show system info"),
                      ("show_planet", "Show planet row"), ("show_route", "Show route info (jumps, ly, fuel, scoop)"),
                      ("only_when_game_focused", "Only show when Elite has focus"),
                      ("hide_on_maps", "Hide on galaxy/system map"),
                      ("show_missions", "Show mission row (only with active missions)"),
                      ("show_station", "Show station row (while docked or with a station targeted)"),
                      ("online_stations", "Use EDSM (third-party data) for targeted stations you never visited"),
                      ("edsm_value", "Use EDSM (third-party data) for the estimated system value"),
                      ("edsm_bodies", "Use EDSM (third-party data) for planets you did not scan"),
                      ("labels_on_change", "Light up a tile briefly when its value changes")]:
        Chk(frame, text=text, variable=P.vars[key]).grid(row=r, column=0, columnspan=2, sticky="w", padx=10)
        r += 1
    Lbl(frame, text="Layout").grid(row=r, column=0, sticky="w", padx=10)
    ttk.Combobox(frame, textvariable=P.vars["layout"], values=["bar", "panels"], state="readonly", width=10).grid(
        row=r, column=1, sticky="w")
    r += 1
    Lbl(frame, text="Hardpoints deployed").grid(row=r, column=0, sticky="w", padx=10)
    ttk.Combobox(frame, textvariable=P.vars["combat_mode"], values=["dim", "hide", "off"], state="readonly",
                 width=10).grid(row=r, column=1, sticky="w")
    r += 1
    for key, text in [("bar_y", "Bar: offset from top (px)"),
                      ("bar_x_offset", "Bar: horizontal offset from centre (px)"),
                      ("bar_margin", "Bar: extra margin vs. row below (px)"),
                      ("x", "Panels: position X (px)"), ("y", "Panels: position Y (px)"), ("font_size", "Font size"),
                      ("alpha", "Opacity (0.2 - 1.0)"), ("width", "Panels: width (px)"),
                      ("accent", "Main colour (hex, default #ff7100)"),
                      ("mission_accent", "Mission colour (hex, default #3fb6ff)"),
                      ("station_accent", "Station colour (hex, default #c59bff)"),
                      ("planet_accent", "Planet colour (hex, default #4fd46a)")]:
        Lbl(frame, text=text).grid(row=r, column=0, sticky="w", padx=10)
        ttk.Entry(frame, textvariable=P.vars[key], width=8).grid(row=r, column=1, sticky="w")
        r += 1
    # tiles on/off, one column per bar row
    tf = F(frame)
    tf.grid(row=r, column=0, columnspan=2, sticky="w", padx=10, pady=(10, 0))
    r += 1
    tiles_cfg = s.get("tiles", {})
    for col, groups in enumerate((("Main bar",), ("Station",), ("Planet",), ("Missions", "Warnings"))):
        rr = 0
        for group in groups:
            Lbl(tf, text=f"Tiles: {group}").grid(row=rr, column=col, sticky="w", padx=(0, 18),
                                                 pady=(8 if rr else 0, 0))
            rr += 1
            for key, label, grp in TILES:
                if grp != group:
                    continue
                v = tk.BooleanVar(value=tiles_cfg.get(key, TILE_DEFAULTS.get(key, True)))
                P.vars["tile:" + key] = v
                Chk(tf, text=label, variable=v).grid(row=rr, column=col, sticky="w", padx=(0, 18))
                rr += 1
    Lbl(frame, text="Tip: run Elite in Borderless or Windowed mode to see the overlay.").grid(
        row=r, column=0, columnspan=2, sticky="w", padx=10, pady=(8, 0))
    return frame


def prefs_changed(cmdr, is_beta):
    s = P.settings
    for key, var in P.vars.items():
        try:
            if key.startswith("tile:"):
                s.setdefault("tiles", {})[key[5:]] = bool(var.get())
            elif key in ("accent", "mission_accent", "planet_accent", "station_accent"):
                v = var.get().strip()
                s[key] = v if re.fullmatch(r"#[0-9a-fA-F]{6}", v) else DEFAULTS[key]
            elif key == "layout":
                s[key] = "bar" if var.get() == "bar" else "panels"
            elif key == "combat_mode":
                s[key] = var.get() if var.get() in ("dim", "hide", "off") else "dim"
            elif key in ("x", "y", "font_size", "width", "bar_y", "bar_x_offset", "bar_margin"):
                s[key] = int(float(var.get()))
            elif key == "alpha":
                s[key] = min(1.0, max(0.2, float(var.get())))
            else:
                s[key] = bool(var.get())
        except (ValueError, tk.TclError):
            pass
    # an EDSM lookup switched off: drop what it brought, so the bar shows game data only at once
    for key, kind, store in (("online_stations", "stations", P.state.online_stations),
                             ("edsm_value", "value", P.state.edsm_values),
                             ("edsm_bodies", "bodies", P.state.online_bodies)):
        if not s.get(key, True):
            store.clear()
            P._lookups = {k: t for k, t in P._lookups.items() if k[0] != kind}   # ask again when switched on
    P.save_settings()
    if P.root is not None:
        P.build_overlay()
