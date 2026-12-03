"""Fetch IMS Envista station metadata and rain (10-minute) for a date range.

Usage: python src/stations.py FROM TO OUTDIR   (dates YYYY-MM-DD, local, inclusive)
Auth: env IMS_TOKEN, or a proxy-injected Authorization header. Writes OUTDIR/stations.json and OUTDIR/rain.csv
(station_id, datetime, rain_mm, valid).
"""
import csv, json, os, sys, time, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor

BASE = "https://api.ims.gov.il/v1/envista"

def get(path):
    tok = os.environ.get("IMS_TOKEN", "").strip()
    # Without IMS_TOKEN, the request goes out unauthenticated and the Claude
    # environment's network secret for api.ims.gov.il adds the header.
    req = urllib.request.Request(BASE + path, headers={"Authorization": "ApiToken " + tok} if tok else {})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                body = r.read()
                return json.loads(body) if body else None
        except urllib.error.HTTPError as e:
            print(f"HTTP {e.code} on {path}", file=sys.stderr)
            if e.code in (204, 404): return None
            time.sleep(3)
        except Exception as e:
            print(f"{type(e).__name__} on {path}: {e}", file=sys.stderr)
            time.sleep(3)
    return None

def main(d_from, d_to, out):
    os.makedirs(out, exist_ok=True)
    st = get("/stations") or []
    json.dump(st, open(os.path.join(out, "stations.json"), "w"), ensure_ascii=False)
    jobs = []
    for s in st:
        if not s.get("active", True): continue
        for ch in s.get("monitors", []):
            if ch.get("name") == "Rain" and ch.get("active", True):
                jobs.append((s["stationId"], ch["channelId"]))
    f, t = d_from.replace("-", "/"), d_to.replace("-", "/")
    def fetch(job):
        sid, cid = job
        d = get(f"/stations/{sid}/data/{cid}?from={f}&to={t}")
        rows = []
        for rec in (d or {}).get("data", []):
            for ch in rec.get("channels", []):
                if ch.get("id") == cid:
                    rows.append((sid, rec["datetime"], ch.get("value"), ch.get("valid")))
        return rows
    with ThreadPoolExecutor(4) as ex: res = list(ex.map(fetch, jobs))
    with open(os.path.join(out, "rain.csv"), "w", newline="") as fh:
        w = csv.writer(fh); w.writerow(["station_id", "datetime", "rain_mm", "valid"])
        for rows in res: w.writerows(rows)
    print(f"stations {len(st)}, rain channels {len(jobs)}, rows {sum(len(r) for r in res)}")

if __name__ == "__main__":
    main(*sys.argv[1:4])
