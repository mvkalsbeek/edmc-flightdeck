"""Checks for the rules in AGENTS.md that code can verify.

Each test names the rule it guards. When a test fails, fix the code or the docs, not the test,
unless the rule itself changed: then change AGENTS.md (with the reason) in the same commit.

Run with:  python -m pytest -q   (or:  python tests/test_conventions.py)
"""
from __future__ import annotations

import ast
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
PKG = os.path.join(ROOT, "FlightDeck")
sys.path.insert(0, PKG)

import exo_core  # noqa: E402
import load  # noqa: E402


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


LOAD_SRC = _read("FlightDeck", "load.py")
TILE_KEYS = [k for k, _, _ in load.TILES]
WARNING_KEYS = {key for key, _ in exo_core.WARNINGS.values()}

# Icons that two tiles may share, with the reason (AGENTS.md, "Decisions").
SHARED_ICONS = {
    "i_leaf_q": ({"est_best", "p_exobio"}, "predicted bio value: the system total and this planet's estimate"),
}
# A warning shows the icon of the tile it is about; the triangle (i_alert) is for warnings only.
WARNING_SUBJECT = {"w_repair": "hull", "w_refuel": "fuel"}
WARNING_ICON_FN = {"alert": "i_alert", "wrench": "i_wrench", "fuel": "i_fuel", "foot": "i_foot"}
CLOCKS = {"m_expiry", "scoop_timer", "p_localtime"}   # change all the time: never in GLOW_KEYS
README_SECTIONS = {"Main bar": "### Main bar", "Warnings": "### Warnings row", "Station": "### Station row",
                   "Planet": "### Planet row", "Missions": "### Mission row"}


def _tile_icons():
    """{tile key: {icon function}} from the tile(...) calls in render_bar."""
    out = {}
    for key, fn in re.findall(r'tile\("(\w+)",\s*(i_\w+)\(', LOAD_SRC):
        out.setdefault(key, set()).add(fn)
    # icons chosen first and passed as a variable: icon = i_x(...) ... tile("key", icon, ...)
    for m in re.finditer(r"\bicon = (i_\w+)\(", LOAD_SRC):
        key = re.compile(r'tile\("(\w+)",\s*icon\b').search(LOAD_SRC, m.end())
        assert key, f"{m.group(1)}: no tile() uses it"
        out.setdefault(key.group(1), set()).add(m.group(1))
    for kind, (icon, _, _) in load.WARNING_LOOK.items():
        out.setdefault(exo_core.WARNINGS[kind][0], set()).add(WARNING_ICON_FN[icon])
    return out


def test_every_tile_is_registered():
    # "Every new tile needs a key in TILES and a tile("<key>", ...) call"
    called = set(re.findall(r'tile\("(\w+)"', LOAD_SRC)) | WARNING_KEYS
    assert len(TILE_KEYS) == len(set(TILE_KEYS)), "duplicate key in TILES"
    assert called - set(TILE_KEYS) == set(), f"tile() without a TILES entry: {called - set(TILE_KEYS)}"
    assert set(TILE_KEYS) - called == set(), f"TILES entry that is never drawn: {set(TILE_KEYS) - called}"
    assert set(load.TILE_DEFAULTS) == set(TILE_KEYS)


def test_glow_keys():
    # "leave clocks and timers out of GLOW_KEYS"
    assert load.GLOW_KEYS <= set(TILE_KEYS), f"unknown GLOW_KEYS: {load.GLOW_KEYS - set(TILE_KEYS)}"
    assert not load.GLOW_KEYS & CLOCKS, f"clocks in GLOW_KEYS: {load.GLOW_KEYS & CLOCKS}"


def test_warnings_have_a_look_and_uppercase_text():
    # warnings are decided in exo_core.WARNINGS and drawn with load.WARNING_LOOK
    assert set(exo_core.WARNINGS) == set(load.WARNING_LOOK)
    for kind, (key, sev) in exo_core.WARNINGS.items():
        assert sev in ("red", "amber", "good"), kind
        assert dict((k, row) for k, _, row in load.TILES)[key] == "Warnings", f"{key} not in the Warnings group"
        icon, big, small = load.WARNING_LOOK[kind]
        assert icon in WARNING_ICON_FN, f"{kind}: unknown icon {icon}"
        small = small.format(v=1.0)
        assert big == big.upper() and small == small.upper(), f"{kind}: labels are UPPERCASE"


def test_one_icon_per_tile():
    # "Every tile has its own icon. Do not reuse an icon for a different element."
    users = {}
    for key, fns in _tile_icons().items():
        for fn in fns:
            users.setdefault(fn, set()).add(key)
    alert_users = users.pop("i_alert", set())
    assert alert_users <= WARNING_KEYS, f"the warning triangle outside the warnings row: {alert_users - WARNING_KEYS}"
    for fn, keys in users.items():
        keys = {WARNING_SUBJECT.get(k, k) for k in keys}   # a warning counts as the tile it is about
        if len(keys) > 1:
            allowed = SHARED_ICONS.get(fn, (set(),))[0]
            assert keys == allowed, f"{fn} is used by {sorted(keys)}: give each tile its own icon"


def test_icons_use_one_stroke_weight_and_softraster():
    # "One stroke weight: SW ... Never pass another width"; "icons go through soft(key, body)"
    sec = LOAD_SRC[LOAD_SRC.index("# ---- icons ----"):LOAD_SRC.index("def scoop_tile")]
    blocks = [b for b in re.split(r"\n        def ", sec) if b.startswith("i_")]
    assert len(blocks) > 20
    for b in blocks:
        name = b.split("(")[0]
        assert "return soft(" in b, f"{name}: icons are drawn through soft()"
        assert not re.search(r"\bwidth\s*=", b), f"{name}: no own line width, use SW"
        assert "cv.create_" not in b, f"{name}: draw with the helpers (ln, ring, box, ...), not on the canvas"


def test_core_stays_free_of_ui_and_network():
    # "Keep exo_core.py free of Tk and EDMC imports"; standard library only
    for fn in ("exo_core.py", "softraster.py"):
        tree = ast.parse(_read("FlightDeck", fn))
        mods = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        mods |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
        bad = mods & {"tkinter", "config", "myNotebook", "load", "requests", "urllib", "http", "socket"}
        assert not bad, f"{fn} imports {bad}"


def test_only_network_call_is_edsm():
    # "the only online call is the optional EDSM lookups"
    for fn in os.listdir(PKG):
        if fn.endswith(".py"):
            for url in re.findall(r"https?://[^\s\"']+", _read("FlightDeck", fn)):
                assert url.startswith("https://www.edsm.net/"), f"{fn}: unexpected URL {url}"


def test_readme_has_a_screenshot_and_a_table_row_per_tile():
    # "Every row keeps a screenshot followed by its tile table"; the tile table lists every tile
    readme = _read("README.md")
    for group, heading in README_SECTIONS.items():
        start = readme.index(heading)
        end = readme.find("\n### ", start + 1)
        sec = readme[start:end if end > 0 else None]
        table = re.search(r"\| Tile \| What it shows \|\n\|---\|---\|\n((?:\|.*\|\n?)+)", sec)
        assert "![" in sec and table, f"README {heading}: needs a screenshot and a tile table"
        assert sec.index("![") < table.start(), f"README {heading}: screenshot before the table"
        rows = len(table.group(1).strip().splitlines())
        n = sum(1 for _, _, row in load.TILES if row == group)
        assert rows == n, f"README {heading}: {rows} table rows for {n} tiles in TILES"


def test_changelog_top_section_is_open():
    # "Add a line to CHANGELOG.md under an Unreleased heading (or the version being prepared)"
    top = re.search(r"^## (.+)$", _read("CHANGELOG.md"), re.M).group(1)
    assert top.startswith("Unreleased") or top.startswith(load.VERSION), \
        f"CHANGELOG starts with '{top}': add an 'Unreleased' section or bump VERSION ({load.VERSION})"


def test_test_runner_block_is_last():
    # the plain runner (python tests/test_x.py) only sees tests defined above it
    for fn in os.listdir(HERE):
        if fn.startswith("test_") and fn.endswith(".py"):
            src = _read("tests", fn)
            m = re.search(r'^if __name__ == "__main__"', src, re.M)
            assert not m or "\ndef test_" not in src[m.start():], f"{fn}: a test below the __main__ block never runs"


def test_loads_like_edmc_with_own_modules():
    # EDMC 6 imports the plugin as <dir>.load and puts the plugin folder on sys.path. A plain "import exo_core"
    # would be shared by all plugins (EDMC PLUGINS.md, "Common Resources"): ours must come from our own package.
    code = (
        "import importlib, sys\n"
        f"sys.path.append({ROOT!r}); sys.path.append({PKG!r})\n"
        "m = importlib.import_module('.load', 'FlightDeck')\n"
        "assert m.exo_core.__name__ == 'FlightDeck.exo_core', m.exo_core.__name__\n"
        "assert m.softraster.__name__ == 'FlightDeck.softraster', m.softraster.__name__\n"
        "assert 'exo_core' not in sys.modules and 'softraster' not in sys.modules\n"
        "assert sys.path[0] != " + repr(PKG) + ", 'plugin folder pushed to the front of sys.path'\n"
    )
    p = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr.strip().splitlines()[-1]


def test_no_private_files_tracked():
    # Privacy rules: never commit real journal data or per-user runtime files
    try:
        files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        return   # not a git checkout (e.g. the release zip)
    bad = re.compile(r"(^|/)(Journal\..*\.log|.*\.log|settings\.json|calibrations\.json|Status\.json|"
                     r"NavRoute\.json|Market\.json|Cargo\.json)$")
    found = [f for f in files.splitlines() if bad.search(f)]
    assert not found, f"private/runtime files in git: {found}"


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
