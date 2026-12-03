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
    os.makedirs(OUT, exist_ok=True)
    json.dump(res, open(os.path.join(OUT, "latest.json"), "w"), ensure_ascii=False, separators=(",", ":"))
    # prune cache older than 4 days
    cutoff = (end - timedelta(days=4)).strftime("%Y%m%d%H%M")
    if os.path.isdir(CACHE):
        for f in os.listdir(CACHE):
            if f[:12] < cutoff: os.remove(os.path.join(CACHE, f))
    print(json.dumps(res["windows"]))

if __name__ == "__main__":
    end = datetime.strptime(sys.argv[1], "%Y%m%d%H%M") if len(sys.argv) > 1 else None
    main(end)
