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
import logging
import re
import os
import sys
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
if _here not in sys.path:
    sys.path.insert(0, _here)
import exo_core  # noqa: E402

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
    "only_when_game_focused": True,
    "hide_on_maps": True,
    "combat_mode": "dim",        # dim | hide | off, when hardpoints are deployed
    "labels_on_change": True,    # show the full label for a few seconds when a value changes
}
LABEL_SECONDS = 4
COMBAT_DIM = 0.35   # opacity factor in combat mode "dim"
# full labels, shown briefly when a tile's value changes
LONG_LABELS = {
    "unsold": "UNSOLD DATA", "star": "STAR", "bodies": "BODIES SCANNED", "firstdisc": "FIRST DISCOVERIES",
    "bio": "BIO SIGNALS", "est_best": "BEST BIO BODY", "value": "SYSTEM VALUE", "route": "JUMPS LEFT",
    "boost": "BOOST STARS", "fuel": "FUEL", "missions": "MISSIONS", "m_dest": "DESTINATIONS",
    "m_cargo": "MISSION CARGO", "s_sell": "SELL HERE", "s_ship": "HULL", "s_cargo": "CARGO VALUE", "cargo": "CARGO",
    "p_gravity": "GRAVITY", "p_temp": "TEMPERATURE", "p_day": "SOLAR DAY", "p_footfall": "FIRST FOOTFALL",
    "p_exobio": "EXOBIOLOGY",
}

TRANSPARENT = "#010203"
PANEL_BG = "#0d0905"
MISSION_BG = "#08182b"
PLANET_BG = "#07170c"
STATION_BG = "#150c24"
CARGO_AMBER = "#ffc24a"   # cargo hold 75-90 % full
FONT_DIR = os.path.join(_here, "fonts")
_fonts_loaded = False


def _mix(c1: str, c2: str, t: float) -> str:
    a = [int(c1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(c2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02x}" for x, y in zip(a, b))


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
    ("unsold", "Unsold data (CR)", "Main bar"), ("star", "Star / scoopable", "Main bar"),
    ("bodies", "Bodies scanned", "Main bar"), ("firstdisc", "First discoveries", "Main bar"),
    ("bio", "Bio signals", "Main bar"), ("bio_list", "Bio bodies (value list)", "Main bar"),
    ("est_best", "Best bio estimate", "Main bar"),
    ("value", "System value", "Main bar"), ("route", "Route (jumps/ly)", "Main bar"),
    ("boost", "Neutron/white dwarf on route", "Main bar"), ("fuel", "Fuel", "Main bar"),
    ("cargo", "Cargo hold", "Main bar"),
    ("scoop_timer", "Scoop timer", "Main bar"),
    ("alerts", "Scoop/fuel warnings", "Main bar"), ("missions", "Mission counter", "Main bar"),
    ("m_expiry", "Next expiry", "Missions"), ("m_dest", "Destinations", "Missions"),
    ("m_cargo", "Mission cargo/passengers", "Missions"), ("m_active", "Active mission", "Missions"),
    ("s_name", "Station, pad, distance", "Station"), ("s_sell", "Sell data here (UC/Vista)", "Station"),
    ("s_services", "Services", "Station"), ("s_faction", "Faction/allegiance", "Station"),
    ("s_ship", "Hull/refuel", "Station"), ("s_cargo", "Cargo value here", "Station"),
    ("p_gravity", "Gravity", "Planet"), ("p_temp", "Temperature/atmosphere", "Planet"),
    ("p_day", "Day length/orbit", "Planet"), ("p_localtime", "Local time (after calibration)", "Planet"),
    ("p_materials", "Rare materials", "Planet"),
    ("p_footfall", "First footfall", "Planet"), ("p_species", "Species + samples", "Planet"),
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
        self.label_until = 0.0                   # re-render when the last highlight ends
        self.cur_alpha = None
        self.labels_primed = False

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
        self.canvas.pack()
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
                self.top.geometry(f"+{int(self.settings['x'])}+{int(self.settings['y'])}")
                self.top.wm_geometry("")
                self.top.geometry(f"+{int(self.settings['x'])}+{int(self.settings['y'])}")
            except tk.TclError:
                pass

    def place_bar(self):
        try:
            w = int(self.canvas.cget("width"))
            h = int(self.canvas.cget("height"))
            sw = self.top.winfo_screenwidth()
            x = int((sw - w) / 2 + int(self.settings.get("bar_x_offset", 0)))
            # set the size explicitly too: a layered, override-redirect window does not
            # always shrink with its canvas, which left a narrower bar off-centre
            self.top.geometry(f"{w}x{h}+{x}+{int(self.settings.get('bar_y', 0))}")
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
        cv = self.canvas
        cv.delete("all")
        tiles = []   # (draw_icon(x) -> None, big, small, big_color, small_color, extra_w, custom)

        f_bigtext = tkfont.Font(family=self.body_bold_family, size=size + 1,
                                weight="bold" if self.body_bold_family == self.body_family else "normal")

        enabled = self.settings.get("tiles", {})

        now_t = time.monotonic()
        show_labels = self.settings.get("labels_on_change", True)

        def tile(key, *args, **kw):
            if key and not enabled.get(key, TILE_DEFAULTS.get(key, True)):
                return
            if key in LONG_LABELS and len(args) >= 3 and args[1] is not None:
                big = args[1]
                prev = self.label_seen.get(key)
                if prev is None:
                    # a tile that appears later also gets its label; not on the first render
                    self.label_seen[key] = (big, now_t if self.labels_primed else 0.0)
                elif prev[0] != big:
                    self.label_seen[key] = (big, now_t)
                changed_at = self.label_seen[key][1]
                if show_labels and changed_at and now_t - changed_at < LABEL_SECONDS:
                    small = args[2] or ""
                    args = (args[0], big, LONG_LABELS[key] + (" · " + small if small else "")) + tuple(args[3:])
                    self.label_until = max(self.label_until, changed_at + LABEL_SECONDS)
            _tile(*args, **kw)

        def _tile(icon, big, small, bc=None, sc=None, custom=None, cw=0, bf=None):
            tiles.append((icon, big, small, bc or pal["title"], sc or pal["dim"], custom, cw, bf or f_big))

        # ---- icons ----
        def i_star(cls, scoop):
            P_ = pal

            def f(x):
                r = ic // 2 - 2
                col = self._star_color(cls)
                if scoop:
                    cv.create_oval(x - 1, cy - r - 3, x + 2 * r + 3, cy + r + 1, outline=P_["good"])
                cv.create_oval(x + 1, cy - r - 1, x + 2 * r + 1, cy + r - 1, fill=col, outline="")
            return f

        def i_gauge(frac, col):
            P_ = pal

            def f(x):
                r = ic // 2
                box = (x, cy - r, x + 2 * r, cy + r)
                cv.create_arc(*box, start=90, extent=-359.9, style="arc", outline=P_["faint"], width=3)
                if frac > 0:
                    cv.create_arc(*box, start=90, extent=-359.9 * min(1, frac), style="arc", outline=col, width=3)
                cv.create_oval(x + r - 3, cy - 3, x + r + 3, cy + 3, fill=col, outline="")
            return f

        def i_flag(col):
            def f(x):
                cv.create_line(x + 3, cy + ic // 2, x + 3, cy - ic // 2, fill=col, width=2)
                cv.create_polygon(x + 4, cy - ic // 2, x + ic - 2, cy - ic // 4, x + 4, cy, fill=col, outline="")
            return f

        def i_leaf(col):
            def f(x):
                s = ic
                cv.create_polygon(x + 2, cy + s // 2 - 2, x + s * 0.15, cy - s * 0.1, x + s * 0.55, cy - s // 2 + 1,
                                  x + s - 2, cy - s // 2, x + s * 0.85, cy + s * 0.1, x + s * 0.45, cy + s * 0.4,
                                  smooth=True, fill=col, outline="")
                cv.create_line(x + 2, cy + s // 2 - 2, x + s * 0.7, cy - s * 0.25, fill=PANEL_BG, width=1)
            return f

        def i_diamond(col):
            def f(x):
                r = ic // 2
                cv.create_polygon(x + r, cy - r, x + 2 * r, cy, x + r, cy + r, x, cy, outline=col, fill="", width=2)
                cv.create_polygon(x + r, cy - r // 2, x + r + r // 2, cy, x + r, cy + r // 2, x + r // 2, cy,
                                  fill=col, outline="")
            return f

        def i_chevrons(col):
            def f(x):
                h = ic // 2 - 1
                for dx in (0, ic // 3 + 1):
                    cv.create_line(x + dx, cy - h, x + dx + ic // 3, cy, x + dx, cy + h, fill=col, width=3)
            return f

        def i_fuel(frac, col):
            P_ = pal

            def f(x):
                # fuel pump; the body below the window fills up with the tank level
                w, h = int(ic * 0.55), ic
                x1, top, bot = x + 1, cy - h // 2, cy + h // 2
                win = top + h // 3
                cv.create_rectangle(x1, top, x1 + w, bot, outline=col, width=2)
                cv.create_rectangle(x1 + 3, top + 3, x1 + w - 3, win - 2, outline=col)   # display window
                fh = (bot - win - 3) * max(0, min(1, frac))
                if fh > 0:
                    cv.create_rectangle(x1 + 3, bot - 2 - fh, x1 + w - 3, bot - 2, fill=col, outline="")
                hx = x1 + w
                cv.create_line(hx, top + 4, hx + 4, top + 4, hx + 6, top + 8, hx + 6, bot - 6, hx + 3, bot - 3,
                               fill=col, width=2)   # hose
                cv.create_line(x1 - 1, bot, x1 + w + 1, bot, fill=P_["line"], width=2)
            return f

        def i_alert(col):
            def f(x):
                s = ic
                cv.create_polygon(x + s // 2, cy - s // 2, x + s, cy + s // 2, x, cy + s // 2, fill=col, outline="")
                cv.create_text(x + s // 2, cy + 3, text="!", font=f_code, fill=PANEL_BG)
            return f

        def i_planet(col, landed):
            def f(x):
                r = ic // 2 - 2
                cv.create_oval(x + 3, cy - r, x + 3 + 2 * r, cy + r, outline=col, width=2,
                               fill=col if landed else "")
                cv.create_line(x - 1, cy + 3, x + 2 * r + 7, cy - 3, fill=col, width=2)
            return f

        def i_foot(col):
            def f(x):
                s = ic
                cv.create_oval(x + 2, cy - s // 2, x + s * 0.45, cy + s * 0.15, fill=col, outline="")
                cv.create_oval(x + s * 0.5, cy - s * 0.2, x + s - 2, cy + s // 2, fill=col, outline="")
            return f

        def i_cross(col):
            def f(x):
                r = ic // 2
                cv.create_oval(x + 2, cy - r + 2, x + 2 * r - 2, cy + r - 2, outline=col, width=2)
                cv.create_line(x + r, cy - r, x + r, cy + r, fill=col)
                cv.create_line(x, cy, x + 2 * r, cy, fill=col)
            return f

        f_cr = tkfont.Font(family=self.head_family, size=size + 1, weight="bold")
        while f_cr.measure("CR") > ic + 2 and f_cr.cget("size") > 6:
            f_cr.configure(size=f_cr.cget("size") - 1)

        def i_orrery(col, star_col):
            P_ = pal

            def f(x):
                r = ic // 2 + 1
                cx0 = x + r
                cv.create_oval(cx0 - r, cy - r * 0.62, cx0 + r, cy + r * 0.62, outline=P_["line"])
                cv.create_oval(cx0 - r * 0.6, cy - r * 0.36, cx0 + r * 0.6, cy + r * 0.36, outline=P_["line"])
                cv.create_oval(cx0 - 3, cy - 3, cx0 + 3, cy + 3, fill=star_col, outline="")
                cv.create_oval(cx0 + r - 3, cy - 2, cx0 + r + 2, cy + 3, fill=col, outline="")
                ox, oy = cx0 - r * 0.45, cy - r * 0.3
                cv.create_oval(ox - 2, oy - 2, ox + 2, oy + 2, fill=col, outline="")
            return f

        def i_leaf_q(col):
            def f(x):
                s = ic
                cv.create_polygon(x + 2, cy + s // 2 - 2, x + s * 0.15, cy - s * 0.1, x + s * 0.55, cy - s // 2 + 1,
                                  x + s - 2, cy - s // 2, x + s * 0.85, cy + s * 0.1, x + s * 0.45, cy + s * 0.4,
                                  smooth=True, fill="", outline=col, width=2)
                cv.create_text(x + s * 0.55, cy + 1, text="?", font=f_code, fill=col)
            return f

        def i_vial(frac, col):
            P_ = pal

            def f(x):
                w, h = ic // 2, ic
                x1 = x + ic // 4
                cv.create_line(x1 - 2, cy - h // 2, x1 + w + 2, cy - h // 2, fill=P_["line"], width=2)
                cv.create_rectangle(x1, cy - h // 2, x1 + w, cy + h // 2 - 3, outline=P_["line"])
                cv.create_oval(x1, cy + h // 2 - 7, x1 + w, cy + h // 2, outline=P_["line"])
                fh = (h - 6) * max(0, min(1, frac))
                if fh > 0:
                    cv.create_rectangle(x1 + 2, cy + h // 2 - 3 - fh, x1 + w - 2, cy + h // 2 - 3, fill=col, outline="")
            return f

        def i_stopwatch(col):
            def f(x):
                r = ic // 2 - 1
                cx0 = x + r + 1
                cv.create_oval(cx0 - r, cy - r + 2, cx0 + r, cy + r + 2, outline=col, width=2)
                cv.create_rectangle(cx0 - 2, cy - r - 2, cx0 + 2, cy - r + 1, fill=col, outline="")
                cv.create_line(cx0, cy + 2, cx0 + r * 0.55, cy - r * 0.35 + 2, fill=col, width=2)
            return f

        def i_clipboard(col):
            def f(x):
                w, h = int(ic * 0.75), ic
                x1 = x + 2
                cv.create_rectangle(x1, cy - h // 2 + 2, x1 + w, cy + h // 2, outline=col, width=2)
                cv.create_rectangle(x1 + w // 4, cy - h // 2, x1 + w - w // 4, cy - h // 2 + 4, fill=col, outline="")
                for k in range(3):
                    yy = cy - h // 2 + 8 + k * (h // 4)
                    cv.create_line(x1 + 4, yy, x1 + w - 4, yy, fill=col)
            return f

        def i_hourglass(col):
            def f(x):
                w, h = int(ic * 0.7), ic
                x1 = x + 3
                cv.create_line(x1, cy - h // 2, x1 + w, cy - h // 2, fill=col, width=2)
                cv.create_line(x1, cy + h // 2, x1 + w, cy + h // 2, fill=col, width=2)
                cv.create_line(x1 + 2, cy - h // 2, x1 + w - 2, cy + h // 2, fill=col, width=2)
                cv.create_line(x1 + w - 2, cy - h // 2, x1 + 2, cy + h // 2, fill=col, width=2)
                cv.create_polygon(x1 + w // 2 - 3, cy + h // 2 - 2, x1 + w // 2 + 3, cy + h // 2 - 2,
                                  x1 + w // 2, cy + 3,
                                  fill=col, outline="")
            return f

        def i_pin(col):
            def f(x):
                r = ic // 3
                cx0 = x + ic // 2
                cv.create_polygon(cx0 - r, cy - r // 2, cx0, cy + ic // 2, cx0 + r, cy - r // 2,
                                  fill=col, outline="")
                cv.create_oval(cx0 - r, cy - r // 2 - r, cx0 + r, cy - r // 2 + r, fill=col, outline="")
                cv.create_oval(cx0 - r // 2 + 1, cy - r // 2 - r // 2 + 1, cx0 + r // 2 - 1, cy - r // 2 + r // 2 - 1,
                               fill=PANEL_BG, outline="")
            return f

        def i_crate_pax(col):
            def f(x):
                s2 = ic // 2
                cv.create_rectangle(x + 1, cy, x + s2 + 1, cy + s2, outline=col, width=2)
                cv.create_line(x + 1, cy, x + s2 + 1, cy + s2, fill=col)
                px = x + s2 + 6
                cv.create_oval(px, cy - s2, px + s2 * 0.7, cy - s2 * 0.3, fill=col, outline="")
                cv.create_polygon(px - 2, cy + s2, px + s2 * 0.35, cy - s2 * 0.2, px + s2 * 0.7 + 2, cy + s2,
                                  fill=col, outline="")
            return f

        def i_target(col):
            def f(x):
                r = ic // 2
                cx0 = x + r
                cv.create_polygon(cx0, cy - r, cx0 + r, cy, cx0, cy + r, cx0 - r, cy, outline=col, fill="", width=2)
                cv.create_oval(cx0 - 3, cy - 3, cx0 + 3, cy + 3, fill=col, outline="")
                for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
                    cv.create_line(cx0 + dx * (r + 1), cy + dy * (r + 1), cx0 + dx * (r + 4), cy + dy * (r + 4),
                                   fill=col)
            return f

        def i_thermo(col, temp):
            def f(x):
                w = ic // 4 + 1
                x1 = x + ic // 2 - w // 2
                cv.create_rectangle(x1, cy - ic // 2, x1 + w, cy + ic // 4, outline=col, width=2)
                cv.create_oval(x1 - 3, cy + ic // 4 - 2, x1 + w + 3, cy + ic // 2 + 2, fill=col, outline="")
                lvl = max(0.1, min(1.0, (temp - 50) / 600))
                cv.create_line(x1 + w / 2, cy + ic // 4, x1 + w / 2, cy + ic // 4 - (ic * 0.7) * lvl, fill=col, width=2)
            return f

        def i_spin(col):
            def f(x):
                r = ic // 2 - 1
                cx0 = x + r + 1
                cv.create_arc(cx0 - r, cy - r, cx0 + r, cy + r, start=110, extent=300, style="arc",
                              outline=col, width=2)
                cv.create_polygon(cx0 - 2, cy - r - 4, cx0 + 5, cy - r, cx0 - 2, cy - r + 4, fill=col, outline="")
                cv.create_oval(cx0 - 2, cy - 2, cx0 + 2, cy + 2, fill=col, outline="")
            return f

        def i_hex(col):
            import math as _m

            def f(x):
                r = ic // 2
                cx0 = x + r
                pts = []
                for k in range(6):
                    a = _m.radians(60 * k + 30)
                    pts += [cx0 + r * _m.cos(a), cy + r * _m.sin(a)]
                cv.create_polygon(*pts, outline=col, fill="", width=2)
                cv.create_oval(cx0 - 3, cy - 3, cx0 + 3, cy + 3, fill=col, outline="")
            return f

        def i_sun(col, day):
            import math as _m
            P_ = pal

            def f(x):
                r = ic // 4 + 1
                cx0 = x + ic // 2
                cv.create_oval(cx0 - r, cy - r, cx0 + r, cy + r, fill=col if day else "", outline=col, width=2)
                if day:
                    for k in range(8):
                        a = _m.radians(45 * k)
                        cv.create_line(cx0 + (r + 3) * _m.cos(a), cy + (r + 3) * _m.sin(a),
                                       cx0 + (r + 6) * _m.cos(a), cy + (r + 6) * _m.sin(a), fill=col, width=2)
                else:
                    cv.create_line(x, cy + r + 4, x + ic, cy + r + 4, fill=P_["line"], width=2)
            return f

        def i_cr(col):
            def f(x):
                cv.create_text(x + ic // 2, cy, text="CR", font=f_cr, fill=col)
            return f

        def i_tag(col):
            # price tag: market value
            def f(x):
                h = ic - 4
                x1, y1 = x + 2, cy - h // 2
                cv.create_polygon(x1, y1 + h // 2, x1 + h // 2, y1, x1 + h, y1, x1 + h, y1 + h // 2,
                                  x1 + h // 2, y1 + h, outline=col, fill="", width=2)
                cv.create_oval(x1 + h - 7, y1 + 3, x1 + h - 3, y1 + 7, fill=col, outline="")
            return f

        def i_hold(frac, col):
            # cargo hold: a vertical bar of stacked blocks, filled from the bottom
            P_ = pal

            def f(x):
                w, h, n = int(ic * 0.45), ic, 6
                x1 = x + (ic - w) // 2
                bh = (h - (n - 1) * 2) / n
                lit = round(max(0.0, min(1.0, frac)) * n)
                if 0 < frac and lit == 0:
                    lit = 1
                for k in range(n):   # k = 0 is the bottom block
                    y2 = cy + h / 2 - k * (bh + 2)
                    on = k < lit
                    cv.create_rectangle(x1, y2 - bh, x1 + w, y2, fill=col if on else "",
                                        outline=col if on else P_["faint"])
            return f

        def i_allegiance(name, col):
            # own generic symbols per allegiance (deliberately not the game's logos)
            import math as _m
            a = (name or "").lower()

            def f(x):
                r = ic // 2
                cx0 = x + r
                if a == "federation":      # five-pointed star
                    pts = []
                    for k in range(10):
                        rr = r if k % 2 == 0 else r * 0.42
                        ang = -_m.pi / 2 + k * _m.pi / 5
                        pts += [cx0 + rr * _m.cos(ang), cy + rr * _m.sin(ang)]
                    cv.create_polygon(*pts, outline=col, fill="", width=2)
                elif a == "empire":        # crown
                    cv.create_polygon(cx0 - r + 1, cy + r - 3, cx0 - r + 1, cy - r + 4, cx0 - r // 2, cy,
                                      cx0, cy - r + 1, cx0 + r // 2, cy, cx0 + r - 1, cy - r + 4,
                                      cx0 + r - 1, cy + r - 3, outline=col, fill="", width=2)
                elif a == "alliance":      # three linked nodes
                    nodes = [(cx0, cy - r + 3), (cx0 - r + 3, cy + r - 4), (cx0 + r - 3, cy + r - 4)]
                    for (ax, ay), (bx, by) in zip(nodes, nodes[1:] + nodes[:1]):
                        cv.create_line(ax, ay, bx, by, fill=col, width=2)
                    for nx, ny in nodes:
                        cv.create_oval(nx - 3, ny - 3, nx + 3, ny + 3, fill=col, outline="")
                elif a == "independent":   # open ring
                    cv.create_arc(cx0 - r + 2, cy - r + 2, cx0 + r - 2, cy + r - 2, start=110, extent=320,
                                  style="arc", outline=col, width=3)
                else:                      # other / none: diamond
                    cv.create_polygon(cx0, cy - r + 2, cx0 + r - 2, cy, cx0, cy + r - 2, cx0 - r + 2, cy,
                                      outline=col, fill="", width=2)
            return f

        def i_station(col):
            def f(x):
                r = ic // 2
                cx0 = x + r
                cv.create_polygon(cx0, cy - r, cx0 + r, cy, cx0, cy + r, cx0 - r, cy, outline=col, fill="", width=2)
                cv.create_rectangle(cx0 - r // 3, cy - 2, cx0 + r // 3, cy + 2, fill=col, outline="")
            return f

        def i_upload(col):
            def f(x):
                s_ = ic - 2
                cv.create_line(x + 2, cy + s_ // 2 - 2, x + s_, cy + s_ // 2 - 2, fill=col, width=2)
                cv.create_line(x + s_ // 2 + 1, cy + s_ // 2 - 6, x + s_ // 2 + 1, cy - s_ // 2 + 4, fill=col, width=2)
                cv.create_polygon(x + s_ // 2 - 5, cy - s_ // 2 + 6, x + s_ // 2 + 7, cy - s_ // 2 + 6,
                                  x + s_ // 2 + 1, cy - s_ // 2, fill=col, outline="")
            return f

        def i_wrench(col):
            def f(x):
                r = ic // 2
                cx0 = x + r
                hx, hy = cx0 + r // 3, cy - r // 3          # head of the wrench
                cv.create_line(cx0 - r + 3, cy + r - 3, hx, hy, fill=col, width=4)
                cv.create_line(hx, hy, hx - 1, cy - r + 1, fill=col, width=3)   # jaw 1
                cv.create_line(hx, hy, cx0 + r - 1, hy + 1, fill=col, width=3)  # jaw 2
            return f

        def i_bolt(col):
            def f(x):
                w, h = ic - 6, ic
                x1 = x + 3
                cv.create_polygon(x1 + w * 0.6, cy - h // 2, x1, cy + 2, x1 + w * 0.45, cy + 2,
                                  x1 + w * 0.3, cy + h // 2, x1 + w, cy - 3, x1 + w * 0.55, cy - 3,
                                  fill=col, outline="")
            return f

        def i_arrow(col, angle):
            import math as _m
            P_ = pal

            def f(x):
                r = ic // 2
                cx0 = x + r
                cv.create_oval(cx0 - r, cy - r, cx0 + r, cy + r, outline=P_["faint"], width=2)
                a = _m.radians(angle)
                pts = []
                for px, py in ((0, -r + 2), (r * 0.5, r * 0.55), (0, r * 0.25), (-r * 0.5, r * 0.55)):
                    pts += [cx0 + px * _m.cos(a) - py * _m.sin(a), cy + px * _m.sin(a) + py * _m.cos(a)]
                cv.create_polygon(*pts, fill=col, outline="")
            return f

        def hold_tile():
            hold = hd.get("hold")
            if not hold or not hold[0]:
                return
            used, cap = hold
            frac = used / cap
            hcol = pal["warn"] if frac >= 0.9 else (CARGO_AMBER if frac >= 0.75 else pal["accent"])
            tile("cargo", i_hold(frac, hcol), f"{used:.0f}T", f"/{cap}", bc=hcol if frac >= 0.75 else None)

        # ---- unsold on board ----
        us = hd.get("unsold") or {}
        tot = (us.get("carto") or 0) + (us.get("bio") or 0)
        if tot > 0 and self.settings.get("show_unsold", True):
            small = f"{exo_core.fmt_cr(us['bio'])} BIO" if us.get("bio") else ""
            tile("unsold", i_cr(pal["accent"]), exo_core.fmt_cr(tot), small)
        # ---- system ----
        sy = hd.get("system")
        if sy:
            sc = sy["scoopable"]
            tile("star", i_star(sy["star"], sc), sy["star"] or "?", "" if sc else ("NO SCOOP" if sc is False else ""),
                 sc=pal["good"] if sc else pal["dim"])
            if sy["honked"]:
                frac = sy["scanned"] / sy["total"] if sy["total"] else 1
                col = pal["good"] if sy["complete"] and sy["scanned"] >= (sy["total"] or 0) else pal["accent"]
                tile("bodies", i_gauge(frac, col), f"{sy['scanned']}/{sy['total']}", "",
                     bc=col if col == pal["good"] else None)
            else:
                tile("bodies", i_gauge(0, pal["warn"]), f"{sy['scanned']}/?", "HONK!", bc=pal["warn"], sc=pal["warn"])
            if sy["new"]:
                tile("firstdisc", i_flag(pal["good"]), str(sy["new"]), "", bc=pal["good"])
            if sy["bio_signals"]:
                tile("bio", i_leaf(BIO), str(sy["bio_signals"]), f"{sy['bio_bodies']}×" if sy["bio_bodies"] > 1 else "",
                     bc=BIO)
            bl = sy.get("bio_list") or []
            if bl:
                # chips: body code on top, predicted value below, one dot per bio signal
                MAXC = 3
                chips, rest = bl[:MAXC], len(bl) - MAXC
                chip_w = max(f_code.measure(c["name"].upper()[:5] + " ✔") + 4 + 5 * min(c["n"], 6) for c in chips)
                chip_w = max(chip_w, f_small.measure("88.8M")) + 10
                cw_b = len(chips) * chip_w + (f_code.measure(f"+{rest}") + 6 if rest > 0 else 0)
                P_ = pal

                def draw_bio_list(x, chips=chips, rest=rest, chip_w=chip_w, P_=P_):
                    for i, c in enumerate(chips):
                        xx = x + i * chip_w
                        done = c["done"]
                        col = P_["faint"] if done else (BIO if c["hi"] >= 10_000_000 else P_["title"])
                        label = c["name"].upper()[:5] + (" ✔" if done else "")
                        cv.create_text(xx, cy - 1, text=label, anchor="sw", font=f_code, fill=col)
                        lx = xx + f_code.measure(label) + 4
                        for k in range(0 if done else min(c["n"], 6)):   # one dot per bio signal
                            cv.create_oval(lx + k * 5, cy - 7, lx + 3 + k * 5, cy - 4, fill=col, outline="")
                        val = exo_core.fmt_cr(c["hi"]) if c["hi"] else "?"
                        cv.create_text(xx, cy + 1, text=val, anchor="nw", font=f_small, fill=col)
                    if rest > 0:
                        cv.create_text(x + len(chips) * chip_w, cy, text=f"+{rest}", anchor="w", font=f_code,
                                       fill=P_["dim"])
                tile("bio_list", None, None, None, custom=draw_bio_list, cw=cw_b)
            bb = sy.get("best_bio")
            if bb and bb["hi"] > 0:
                rng = exo_core.fmt_range(bb["lo"], bb["hi"])
                tile("est_best", i_leaf_q(BIO), "≈" + rng, bb["name"].upper()[:8],
                     bc=BIO if bb["hi"] >= 10_000_000 else pal["title"])
            small = ""
            if sy["value_full"] > sy["value"]:
                small = "→" + exo_core.fmt_cr(sy["value_full"])
            if sy["special"]:
                small += " " + " ".join(sorted(set(sy["special"])))
            tile("value", i_orrery(pal["accent"], self._star_color(sy["star"])), exo_core.fmt_cr(sy["value"]), small)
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
            hold_tile()
            sco = hd.get("scoop")
            if sco:
                eta = sco.get("eta")
                if eta is None:
                    big, small = "…", ""
                elif eta < 1:
                    big, small = "FULL", ""
                else:
                    m, sec = divmod(int(round(eta)), 60)
                    big = f"{m}:{sec:02d}"
                    small = f"+{sco['rate'] * 60:.1f}T/M"
                tile("scoop_timer", i_stopwatch(pal["good"]), big, small,
                     bc=pal["good"], sc=pal["good"])
            if ri.get("last_chance"):
                tile("alerts", i_alert(pal["warn"]), "SCOOP", "LAST CHANCE", bc=pal["warn"], sc=pal["warn"])
            elif ri.get("last_scoopable"):
                tile("alerts", i_alert(pal["accent"]), "SCOOP", "LAST STAR", bc=pal["accent"])
            elif ri.get("next_scoop") and ri.get("need_to_next_scoop") is not None and fuel is not None \
                    and ri["need_to_next_scoop"] > fuel:
                tile("alerts", i_alert(pal["warn"]), "FUEL", "NO SCOOP IN RANGE", bc=pal["warn"], sc=pal["warn"])
        if not ri:
            hold_tile()
        if not ri and hd.get("scoop"):
            sco = hd["scoop"]
            tank = sco.get("tank")
            eta = sco.get("eta")
            if eta is None:
                big, small = "…", ""
            else:
                m, sec = divmod(int(round(eta)), 60)
                big, small = (f"{m}:{sec:02d}", f"+{sco['rate'] * 60:.1f}T/M") if eta >= 1 else ("FULL", "")
            tile("scoop_timer", i_stopwatch(pal["good"]), big, small, bc=pal["good"], sc=pal["good"])
        # ---- missions ----
        mi = hd.get("missions")
        base_pal = pal
        if mi and self.settings.get("show_missions", True):
            pal = palette(self.settings.get("mission_accent", "#3fb6ff"), MISSION_BG)
            pal["good"] = "#ffffff"   # positive within the blue row
            rew = exo_core.fmt_cr(mi["reward"]) if mi["reward"] else ""
            tile("missions", i_clipboard(pal["accent"]), f"{mi['count']}/20", rew,
                 bc=pal["warn"] if mi["count"] >= 20 else None)
            tiles.append(("ROW", pal, "missions"))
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
        # ---- station (while docked) ----
        si = hd.get("station")
        if si and self.settings.get("show_station", True):
            pal = palette(self.settings.get("station_accent", "#c59bff"), STATION_BG)
            pal["good"] = "#9dffb0"
            tiles.append(("ROW", pal, "station"))
            name = si["name"] if len(si["name"]) <= 24 else si["name"][:23] + "…"
            bits = []
            if si["pad"]:
                bits.append(f"PAD {si['pad']}")
            if si["dist_ls"]:
                bits.append(f"{exo_core.fmt_cr(si['dist_ls'])} LS")
            tile("s_name", i_station(pal["accent"]), name, " · ".join(bits), bf=f_bigtext)
            h = si["has"]
            # what you carry but cannot sell here
            carried = (("UC", si["carto"], h["uc"]), ("VISTA", si["bio"], h["vg"]))
            miss = [w for w, amt, ok_ in carried if amt and not ok_]
            if si["sell_here"]:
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
            tile("s_services", None, None, None, custom=draw_services, cw=cw_s)
            if si["faction"]:
                fac = si["faction"] if len(si["faction"]) <= 22 else si["faction"][:21] + "…"
                fb = [x.upper()[:12] for x in (si["allegiance"], si["faction_state"]) if x]
                tile("s_faction", i_allegiance(si["allegiance"], pal["accent"]), fac, " · ".join(fb), bf=f_bigtext)
            hull, fm = si["hull"], si["fuel_missing"]
            if hull is not None or fm is not None:
                parts = []
                warn = False
                if fm is not None:
                    if fm >= 0.5:
                        parts.append(f"+{fm:.0f}T")
                    warn = warn or (fm >= 0.5 and not h["refuel"])
                big = f"{hull * 100:.0f}%" if hull is not None else "—"
                hcol = None
                if hull is not None and hull < 0.995:
                    hcol = pal["warn"] if (hull < 0.5 or not h["repair"]) else pal["title"]
                    if not h["repair"]:
                        parts.append("NO REPAIR")
                tile("s_ship", i_wrench(hcol or pal["accent"]), big, " · ".join(parts), bc=hcol,
                     sc=pal["warn"] if warn else None)
            cg = si.get("cargo")
            if cg and cg["priced"]:   # cargo value at this market (hold gauge is in the main bar)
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
            if pl["first_footfall"]:
                tile("p_footfall", i_foot(pal["good"]), "×5", "", bc=pal["good"], sc=pal["good"])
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
                    rng = exo_core.fmt_range(pv[0], pv[1])
                    tile("p_exobio", i_leaf_q(BIO), "≈" + rng, "",
                         bc=BIO if pv[1] >= 10_000_000 else pal["title"])
                else:
                    if pv and pv[1] > 0 and pl["done"] < pl["bio"]:
                        small += f" ≈{exo_core.fmt_cr(pv[1])}"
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
        if not tiles:
            tile(None, i_star("", None), "—", "WAITING FOR JOURNAL")

        # ---- layout: row 1 = system/route, row 2 = planet, missions last ----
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
        # mission row always at the bottom
        order = sorted(range(len(rows)), key=lambda k: (k > 0, row_kinds[k] == "missions", k))
        rows = [rows[k] for k in order]
        row_pals = [row_pals[k] for k in order]
        row_kinds = [row_kinds[k] for k in order]
        self.row_boxes = []   # (kind, x, y, w, h) per drawn row, for screenshots/tests

        def tw(t):
            icon, big, small, bc, scol, custom, cw, bf = t
            return cw if custom else ic + 6 + max(bf.measure(big), f_small.measure(small) if small else 0)

        row_w = [pad * 2 + 24 + sum(tw(t) for t in r) + gap * (len(r) - 1) for r in rows]
        # the main bar is always the widest row: if a row below is wider,
        # stretch the main bar (extra space between tiles)
        gaps = [gap] * len(rows)
        sl = 12
        margin = int(self.settings.get("bar_margin", 10))
        # bottom-up: each row fits well inside the slanted lower edge of the row above
        for k in range(len(rows) - 2, -1, -1):
            target = max(row_w[k + 1:]) + 2 * (sl + margin)
            if target > row_w[k]:
                if len(rows[k]) > 1:
                    gaps[k] = gap + (target - row_w[k]) / (len(rows[k]) - 1)
                row_w[k] = target
        W = max(row_w)
        sl = 12
        for ri_, r in enumerate(rows):
            rp = row_pals[ri_]
            rw = row_w[ri_]
            x0 = (W - rw) // 2
            y0 = ri_ * H  # rows touch: no vertical gap
            ycy = y0 + cy_base
            self.row_boxes.append((row_kinds[ri_], x0, y0, rw, H))
            # background: trapezoid with slanted lower corners (HUD style)
            cv.create_polygon(x0, y0, x0 + rw, y0, x0 + rw - sl, y0 + H, x0 + sl, y0 + H, fill=rp["bg"], outline="")
            cv.create_line(x0 + sl, y0 + H - 1, x0 + rw - sl, y0 + H - 1, fill=rp["line"])
            cv.create_line(x0, y0, x0 + sl, y0 + H - 1, fill=rp["accent"])
            cv.create_line(x0 + rw - 1, y0, x0 + rw - sl - 1, y0 + H - 1, fill=rp["accent"])
            if ri_ == len(rows) - 1:
                cv.create_rectangle(W // 2 - 40, y0 + H - 3, W // 2 + 40, y0 + H - 1, fill=rp["accent"], outline="")
            x = x0 + pad + 12
            for i, t in enumerate(r):
                icon, big, small, bc, scol, custom, cw, bf = t
                w = tw(t)
                # draw functions use cy; shift it temporarily per row
                cy = ycy
                if custom:
                    custom(x)
                else:
                    icon(x)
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
        H = len(rows) * H
        cv.configure(width=W, height=H)
        self.labels_primed = True
        if self.panel_label is not None:
            lines = self.state.lines(True, True, True)
            summary = [r[0] for r in lines if r[1] not in ("head", "bar") and r[0]][:4]
            self.panel_label.configure(text="\n".join(summary))
        self.dirty = False

    def tick(self):
        try:
            if self.top is not None:
                if self.state.scooping:
                    self.dirty = True
                if self.label_until and time.monotonic() >= self.label_until:
                    self.label_until = 0.0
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
                      ("show_station", "Show station row (only while docked)"),
                      ("labels_on_change", "Show full labels for a few seconds when a value changes")]:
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
    for col, group in enumerate(("Main bar", "Station", "Planet", "Missions")):
        Lbl(tf, text=f"Tiles: {group}").grid(row=0, column=col, sticky="w", padx=(0, 18))
        rr = 1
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
    P.save_settings()
    if P.root is not None:
        P.build_overlay()
