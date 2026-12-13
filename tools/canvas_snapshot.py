"""Did my change alter what the bar draws? Compare the canvas of every demo scenario before and after.

    python tools/canvas_snapshot.py --base HEAD      # current files against a git revision
    python tools/canvas_snapshot.py --out a.json     # write a snapshot; compare two with --compare a.json b.json

A snapshot lists every canvas item of the render_demo scenarios (type, coordinates, text, colour, font)
and a hash of each image's pixels, with animations frozen on a fake clock. Use it to show that a refactor
changes nothing visible, without screenshots (works on Windows too). Font metrics differ per machine, so
only compare snapshots made on the same machine. It never reads your journals and never goes online.
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tarfile
import tempfile
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, ".."))
SCENES = ("system", "scoop", "full", "docked", "target", "icons")


def snapshot(root):
    import time as _time
    import tkinter as tk
    sys.path.insert(0, os.path.join(root, "tools"))
    import render_demo as rd   # imports load and the fixtures from `root`
    load = rd.load
    clock = [1000.0]
    fake = types.ModuleType("time")
    fake.__getattr__ = lambda n: getattr(_time, n)
    fake.monotonic = lambda: clock[0]
    load.time = fake   # glow, pulse and row slides only see this clock

    def dump(P, tkroot):
        cv, items = P.canvas, []
        for i in cv.find_all():
            d = {"t": cv.type(i), "xy": [round(v, 1) for v in cv.coords(i)]}
            for opt in ("text", "fill", "outline", "anchor", "font", "width"):
                try:
                    v = cv.itemcget(i, opt)
                except tk.TclError:
                    continue
                if v not in ("", None):
                    d[opt] = v
            if "font" in d:   # Tk's font names (font32) are counters: record the font itself
                d["font"] = str(tkroot.tk.call("font", "actual", d["font"]))
            if d["t"] == "image":
                data = tkroot.tk.call(cv.itemcget(i, "image"), "data")
                d["img"] = hashlib.md5(str(data).encode()).hexdigest()[:10]
            items.append(d)
        return {"size": [cv.cget("width"), cv.cget("height")], "items": items}

    res = {}
    for name in SCENES:
        if name == "icons":
            P = rd.fresh_plugin()
            P.icon_sheet = True
        else:
            P = rd.scenario(name)
        tkroot = tk.Tk()
        tkroot.geometry("1x1+0+800")
        load.plugin_app(tk.Frame(tkroot))   # no mainloop: its timers (EDSM lookup, ticks) never fire
        for step in range(3):
            clock[0] = 1000.0 + 10 * step     # far enough apart for every animation to finish
            P.dirty = True
            P.tick()
            tkroot.update_idletasks()
        if name == "icons":
            P.render()
            tkroot.update_idletasks()
        res[name] = dump(P, tkroot)
        load.plugin_stop()
        tkroot.destroy()
    return res


def compare(a, b):
    same = True
    for name in SCENES:
        x, y = a.get(name), b.get(name)
        if x == y:
            print(f"same      {name}")
            continue
        same = False
        print(f"DIFFERENT {name}: size {x and x['size']} -> {y and y['size']}")
        xi, yi = (x or {}).get("items", []), (y or {}).get("items", [])
        shown = 0
        for k in range(max(len(xi), len(yi))):
            p, q = (xi[k] if k < len(xi) else None), (yi[k] if k < len(yi) else None)
            if p != q and shown < 8:
                print(f"   item {k}:\n     before {p}\n     after  {q}")
                shown += 1
    print("\nno visible change" if same else "\nthe drawing changed: regenerate the screenshots and look at them")
    return 0 if same else 1


def main(argv):
    if "--snapshot-to" in argv:   # internal: snapshot of the tree at --root, written to a file
        root = argv[argv.index("--root") + 1]
        with open(argv[argv.index("--snapshot-to") + 1], "w", encoding="utf-8") as f:
            json.dump(snapshot(root), f, ensure_ascii=False)
        return 0
    if "--compare" in argv:
        i = argv.index("--compare")
        with open(argv[i + 1], encoding="utf-8") as f1, open(argv[i + 2], encoding="utf-8") as f2:
            return compare(json.load(f1), json.load(f2))
    if "--out" in argv:
        out = argv[argv.index("--out") + 1]
        with open(out, "w", encoding="utf-8") as f:
            json.dump(snapshot(ROOT), f, ensure_ascii=False)
        print("wrote", out)
        return 0
    if "--base" in argv:
        rev = argv[argv.index("--base") + 1]
        with tempfile.TemporaryDirectory() as tmp:
            tar = os.path.join(tmp, "base.tar")
            subprocess.run(["git", "archive", "-o", tar, rev, "FlightDeck", "tests", "tools"], cwd=ROOT, check=True)
            base_dir = os.path.join(tmp, "base")
            with tarfile.open(tar) as t:
                t.extractall(base_dir, filter="data")
            files = {}
            for label, root in (("base", base_dir), ("now", ROOT)):
                files[label] = os.path.join(tmp, f"{label}.json")
                # each snapshot in its own process: both trees have modules named load/exo_core
                subprocess.run([sys.executable, os.path.abspath(__file__), "--snapshot-to", files[label],
                                "--root", root], check=True)
            with open(files["base"], encoding="utf-8") as f1, open(files["now"], encoding="utf-8") as f2:
                print(f"canvas: {rev} -> working tree")
                return compare(json.load(f1), json.load(f2))
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
