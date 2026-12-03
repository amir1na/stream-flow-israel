"""IMS radar (IMSRadar4GIS) download, decode to mm/h, and per-basin accumulation."""
import io, json, os, time, urllib.request
from datetime import datetime, timedelta
import numpy as np
from PIL import Image

URL = "https://ims.gov.il/sites/default/files/ims_data/map_images/IMSRadar4GIS/IMSRadar4GIS_{t}_0.png"
BASINS_URL = "https://ims.gov.il/sites/default/files/ims_data/geojson_files/basins_v12.1.geojson"
N, S, W, E = 34.5318966003582659, 29.4468656950938161, 31.7662931774178858, 37.864813247553009
# N/S are latitudes, W/E longitudes; rows are Web Mercator.
SIZE = 940
RAMP = [(0.1,"0165ef"),(0.2,"00c3c9"),(0.7,"00a09b"),(1.2,"008c4d"),(2,"00b02c"),(4,"01d31c"),
        (6,"12f218"),(9,"7cff21"),(13,"fefd19"),(18,"ffcf00"),(24,"ffa800"),(30,"ff7d01"),
        (40,"fb3f00"),(50,"e10a12"),(100,"d00078"),(200,"ff00fe")]

def _ramp_samples(per_seg=200):
    vals, cols = [], []
    for (v0,c0),(v1,c1) in zip(RAMP[:-1], RAMP[1:]):
        a = np.array([int(c0[i:i+2],16) for i in (0,2,4)],float)
        b = np.array([int(c1[i:i+2],16) for i in (0,2,4)],float)
        f = np.linspace(0,1,per_seg,endpoint=False)[:,None]
        cols.append(a+(b-a)*f); vals.append(np.exp(np.log(v0)+(np.log(v1)-np.log(v0))*f[:,0]))
    last = RAMP[-1]
    cols.append(np.array([[int(last[1][i:i+2],16) for i in (0,2,4)]],float)); vals.append(np.array([last[0]]))
    return np.concatenate(vals), np.concatenate(cols)
_RV, _RC = _ramp_samples()

def decode(png_bytes):
    """Return float32 (940,940) mm/h; 0 where transparent."""
    im = np.asarray(Image.open(io.BytesIO(png_bytes)).convert("RGBA"))
    out = np.zeros(im.shape[:2], np.float32)
    m = im[...,3] > 0
    if not m.any(): return out
    rgb = im[m][:,:3].astype(np.int32)
    key = (rgb[:,0]<<16)|(rgb[:,1]<<8)|rgb[:,2]
    uk, inv = np.unique(key, return_inverse=True)
    uc = np.stack([(uk>>16)&255,(uk>>8)&255,uk&255],1).astype(float)
    d = ((uc[:,None,:]-_RC[None,:,:])**2).sum(-1)
    out[m] = _RV[d.argmin(1)][inv]
    return out

_DEADLINE = float("inf")

def set_time_budget(seconds):
    """Stop downloading new frames after this many seconds (cached frames still count)."""
    global _DEADLINE
    _DEADLINE = time.monotonic() + seconds

def _now_local():
    from zoneinfo import ZoneInfo
    return datetime.now(ZoneInfo("Asia/Jerusalem")).replace(tzinfo=None)

def fetch(t, cache_dir):
    """t: naive datetime in Israel local time, minute multiple of 5. Returns bytes or None."""
    s = t.strftime("%Y%m%d%H%M"); p = os.path.join(cache_dir, s+".png")
    # A missing (404) frame is cached as an empty file only once it is old enough
    # that IMS will not publish it later; recent 404s are retried on every run.
    recent = t > _now_local() - timedelta(hours=3)
    if os.path.exists(p):
        b = open(p,"rb").read()
        if b or not recent: return b or None
    if time.monotonic() > _DEADLINE: return None   # out of time budget for this run
    for attempt in range(2):
        try:
            with urllib.request.urlopen(URL.format(t=s), timeout=15) as r: b = r.read()
            break
        except urllib.error.HTTPError as e:
            if e.code == 404: b = b""; break
            time.sleep(2)
        except Exception: time.sleep(2)
    else: return None
    if b or not recent:
        os.makedirs(cache_dir, exist_ok=True); open(p,"wb").write(b)
    return b or None

def accumulate(start, end, cache_dir, workers=6):
    """Sum rain (mm) over [start,end) local time. Returns (mm array, n_frames_ok, n_frames_expected)."""
    from concurrent.futures import ThreadPoolExecutor
    ts, t = [], start
    while t < end: ts.append(t); t += timedelta(minutes=5)
    with ThreadPoolExecutor(workers) as ex: bs = list(ex.map(lambda x: fetch(x, cache_dir), ts))
    acc = np.zeros((SIZE,SIZE), np.float32); ok = 0
    for b in bs:
        if b: acc += decode(b)*(5/60); ok += 1
    if ok and ok < len(ts): acc *= len(ts)/ok   # fill gaps proportionally
    return acc, ok, len(ts)

def pixel_lonlat():
    """Lon/lat of pixel centers, (940,) each: lon per column, lat per row."""
    lon = W + (np.arange(SIZE)+0.5)/SIZE*(E-W)
    yN = np.log(np.tan(np.pi/4+np.radians(N)/2)); yS = np.log(np.tan(np.pi/4+np.radians(S)/2))
    y = yN + (np.arange(SIZE)+0.5)/SIZE*(yS-yN)
    lat = np.degrees(2*np.arctan(np.exp(y))-np.pi/2)
    return lon, lat

# Radar-vs-gauge correction by distance from the radar (Beit Dagan), fitted on
# 13 rain days Dec 2024-Dec 2026 (83 IMS gauges, daily totals): x2.0 up to 105 km,
# then growing x exp(0.032 per km), capped at x8.
RADAR_SITE = (32.0, 34.82)
CORR_BASE, CORR_D0, CORR_K, CORR_CAP = 2.0, 105.0, 0.032, 8.0

def correction_factor():
    """(940,940) multiplier applied to radar accumulations."""
    lon, lat = pixel_lonlat()
    dy = (lat[:, None] - RADAR_SITE[0]) * 111.0
    dx = (lon[None, :] - RADAR_SITE[1]) * 111.0 * np.cos(np.radians(RADAR_SITE[0]))
    d = np.hypot(dx, dy)
    return np.minimum(CORR_BASE * np.exp(CORR_K * np.maximum(0, d - CORR_D0)), CORR_CAP).astype(np.float32)

def basin_labels(geojson):
    """Label raster: index into features, -1 outside. Uses pixel centers."""
    import shapely.geometry as sg, shapely
    lon, lat = pixel_lonlat()
    LON, LAT = np.meshgrid(lon, lat)
    lab = np.full((SIZE,SIZE), -1, np.int16)
    for i,f in enumerate(geojson["features"]):
        g = sg.shape(f["geometry"]); x0,y0,x1,y1 = g.bounds
        c = (lon>=x0)&(lon<=x1); r = (lat>=y0)&(lat<=y1)
        sub = (slice(np.where(r)[0].min(), np.where(r)[0].max()+1), slice(np.where(c)[0].min(), np.where(c)[0].max()+1))
        inside = shapely.contains_xy(g, LON[sub], LAT[sub])
        lab[sub][inside] = i
    return lab

def basin_stats(acc, lab, nb):
    out = []
    for i in range(nb):
        v = acc[lab==i]
        out.append(dict(n=int(v.size), mean=float(v.mean()) if v.size else None, max=float(v.max()) if v.size else None,
                        p90=float(np.percentile(v,90)) if v.size else None))
    return out

HEAT_STOPS = [(1,(1,101,239)),(3,(0,195,201)),(5,(0,176,44)),(10,(254,253,25)),(20,(255,125,1)),(35,(225,10,18)),(60,(208,0,120))]

def heat_png(acc, path):
    """Colorize accumulated mm (transparent below 1 mm) and save as PNG in radar pixel grid."""
    from PIL import Image
    lv = np.log(np.clip(acc, 1, 60)); sv = np.log([s[0] for s in HEAT_STOPS]); cols = np.array([s[1] for s in HEAT_STOPS], float)
    img = np.zeros((SIZE, SIZE, 4), np.uint8)
    for k in range(3): img[..., k] = np.interp(lv, sv, cols[:, k]).astype(np.uint8)
    img[..., 3] = np.where(acc >= 1, 120 + np.interp(lv, sv, np.linspace(0, 110, len(HEAT_STOPS))), 0).astype(np.uint8)
    Image.fromarray(img).save(path, optimize=True)
