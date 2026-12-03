"""Compute per-basin radar rain for the last 6/24/72 h and write docs/data/latest.json."""
import json, os, sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import numpy as np
sys.path.insert(0, os.path.dirname(__file__))
import radar

HERE = os.path.dirname(__file__)
OUT = os.path.join(HERE, "..", "docs", "data")
CACHE = os.environ.get("RADAR_CACHE", os.path.join(HERE, "..", ".cache", "radar"))
WINDOWS = [1, 6, 24, 72]

def main(end=None):
    tz = ZoneInfo("Asia/Jerusalem")
    if end is None:
        now = datetime.now(tz).replace(tzinfo=None)
        end = now.replace(second=0, microsecond=0) - timedelta(minutes=now.minute % 5)
    # Empty cache files mark frames IMS returned 404 for; drop them so each run asks again.
    if os.path.isdir(CACHE):
        for f in os.listdir(CACHE):
            fp = os.path.join(CACHE, f)
            if os.path.getsize(fp) == 0: os.remove(fp)
    radar.set_time_budget(int(os.environ.get("FETCH_BUDGET_S", "480")))
    g = json.load(open(os.path.join(HERE, "basins.geojson")))
    lab = radar.basin_labels(g)
    nb = len(g["features"])
    res = {"updated_local": end.strftime("%Y-%m-%d %H:%M"), "windows": {}, "basins": [{} for _ in range(nb)]}
    os.makedirs(OUT, exist_ok=True)
    corr = radar.correction_factor()
    res["corrected"] = True
    for h in WINDOWS:
        acc, ok, n = radar.accumulate(end - timedelta(hours=h), end, CACHE)
        acc = acc * corr
        radar.heat_png(acc, os.path.join(OUT, f"heat{h}.png"))
        res["windows"][str(h)] = {"frames_ok": ok, "frames_expected": n}
        for i, s in enumerate(radar.basin_stats(acc, lab, nb)):
            res["basins"][i][f"mean{h}"] = round(s["mean"], 1) if s["mean"] is not None else None
            res["basins"][i][f"max{h}"] = round(s["max"], 1) if s["max"] is not None else None
    season(end, lab, nb, corr, res)
    zones = json.load(open(os.path.join(HERE, "zones.json")))
    for i, z in enumerate(zones): res["basins"][i]["zone"] = z
    os.makedirs(OUT, exist_ok=True)
    json.dump(res, open(os.path.join(OUT, "latest.json"), "w"), ensure_ascii=False, separators=(",", ":"))
    # prune cache older than 4 days
    cutoff = (end - timedelta(days=4)).strftime("%Y%m%d%H%M")
    if os.path.isdir(CACHE):
        for f in os.listdir(CACHE):
            if f[:12] < cutoff: os.remove(os.path.join(CACHE, f))
    print(json.dumps(res["windows"]))

def season(end, lab, nb, corr, res, max_days=3):
    """Season-to-date corrected basin rain since 1 Oct: running daily total kept in the radar cache,
    falling back to the committed seed. Adds up to max_days completed days per run, plus today so far."""
    start = datetime(end.year if end.month >= 10 else end.year - 1, 10, 1)
    best = None
    for fp in (os.path.join(CACHE, "season.json"), os.path.join(HERE, "season_seed.json")):
        if os.path.exists(fp):
            s = json.load(open(fp))
            if s.get("start") == start.strftime("%Y-%m-%d") and (best is None or s["through"] > best["through"]): best = s
    if best is None:
        best = {"start": start.strftime("%Y-%m-%d"), "through": (start - timedelta(days=1)).strftime("%Y-%m-%d"), "total": [0.0] * nb}
    today = datetime(end.year, end.month, end.day)
    d = datetime.strptime(best["through"], "%Y-%m-%d") + timedelta(days=1)
    added = 0
    while d < today and added < max_days:
        acc, ok, n = radar.accumulate(d, d + timedelta(days=1), CACHE)
        if ok < 0.8 * n: break
        for i, st in enumerate(radar.basin_stats(acc * corr, lab, nb)):
            best["total"][i] = round(best["total"][i] + (st["mean"] or 0), 2)
        best["through"] = d.strftime("%Y-%m-%d"); d += timedelta(days=1); added += 1
    os.makedirs(CACHE, exist_ok=True)
    json.dump(best, open(os.path.join(CACHE, "season.json"), "w"))
    part = [0.0] * nb
    if d >= today and end > today:
        acc, ok, n = radar.accumulate(today, end, CACHE)
        part = [st["mean"] or 0 for st in radar.basin_stats(acc * corr, lab, nb)]
    for i in range(nb): res["basins"][i]["season"] = round(best["total"][i] + part[i])
    res["season_through"] = best["through"]

if __name__ == "__main__":
    end = datetime.strptime(sys.argv[1], "%Y%m%d%H%M") if len(sys.argv) > 1 else None
    main(end)
