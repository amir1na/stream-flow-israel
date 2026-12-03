# Stream Flow Risk Map — project record

Built 2 December 2026. Live map: https://amir1na.github.io/stream-flow-israel · Repo: https://github.com/amir1na/stream-flow-israel

## Goal

Estimate, for personal use, which streams in Israel may flow during rain events, with emphasis on the arid south where flash floods hit uninhabited areas that have few rain gauges. Output is a phone-friendly map.

## Key decisions and why

- **Data source: IMS rain radar.** Rain gauges are sparse in the south, so radar gives the only full spatial coverage. Radar underestimates there (4 May 2025: radar ~1 mm at Samar vs a 24 mm gauge reading; Dimona ~15 vs 30–40 mm), so correcting it against stations is planned and essential before trusting thresholds.
- **Radar correction by distance from the radar only (decided 3 Dec 2026).** A check of 13 rain days (Dec 2024 to Dec 2026, 83 IMS gauges, daily totals) found the radar reads well below the gauges. Most of the error is fixed per location (52% of the variance, versus 8% storm-to-storm), and it grows with distance from the radar at Beit Dagan, including in the Upper Galilee and the deep south. Amir chose a distance-only correction: ×2.0 up to 105 km, growing by exp(0.032 per km) beyond that, capped at ×8 (reached at about 150 km). No intensity term: the apparent intensity dependence was mostly regression to the mean. Distance-only explains about half as much of the error as a per-location correction would (r² 0.29 vs 0.54). Code: `correction_factor()` in `src/radar.py`, applied in `src/update.py` to every accumulation before the basin means and rain layer.
- **Analysis A: per-basin rain vs thresholds.** Rain is summed over IMS drainage basins (139 basins) for the last 6, 24 and 72 hours and compared to green/yellow/red thresholds.
- **Display 1: basin map on the phone.** Basins colored by flow likelihood.
- **Basins colored by the mean, not the max.** Coloring a whole basin by its wettest point was rejected: a local downpour shouldn't color an entire basin. The mean represents the basin as a whole.
- **Where the heavy rain fell: accumulated-rain layer (option "A").** Rather than dots or stream propagation, the radar total is painted where it fell, as an on/off layer that follows the selected time window.
- **Streams layer.** The 379 named IMS streams, tap for name and where they drain; on/off.
- **Hosting: public GitHub repo + GitHub Pages.** Free; only code and the map are public, no secrets in the repo.
- **Update timer: cron-job.org.** GitHub's built-in schedule never fired for this repo (tried three cron settings, including one edited by Amir; cause unknown). An external timer calls GitHub's API every 30 minutes instead.

## How it works

1. A timer at cron-job.org (minutes :08 and :38, every hour) sends a POST to GitHub's `workflow_dispatch` API for the workflow `Update map` (id 438145407).
2. GitHub Actions runs `src/update.py`:
   - downloads IMS radar frames (one every 5 minutes, ~11 KB PNG each) for the last 72 hours, reusing a cache of earlier frames;
   - decodes each frame's colors into rain rate (mm/h) using the IMS color scale;
   - sums rain per pixel for 6/24/72 h (missing frames are filled proportionally);
   - computes per-basin mean and max, writes `data/latest.json`;
   - renders the accumulated-rain images `data/heat6.png`, `heat24.png`, `heat72.png`.
3. The site (`docs/`) is deployed to GitHub Pages. The page loads the JSON and images and draws the map with Leaflet.

A run takes about 2 minutes.

## Data sources (IMS website files, undocumented)

- Radar frame: `https://ims.gov.il/sites/default/files/ims_data/map_images/IMSRadar4GIS/IMSRadar4GIS_YYYYMMDDHHMM_0.png` — filename time is Israel local time; 940×940 px, ~0.6 km/pixel; transparent = no rain; archive available back to about Dec 2024.
- Image bounds: lat 29.4469–34.5319, lon 31.7663–37.8648, Web Mercator rows.
- Color scale (mm/h): 0.1, 0.2, 0.7, 1.2, 2, 4, 6, 9, 13, 18, 24, 30, 40, 50, 100, 200 (decoded by nearest color on the scale, log-interpolated).
- Basins: `.../geojson_files/basins_v12.1.geojson` (139 basins).
- Streams: `.../geojson_files/streams_v1.geojson` (379 streams).

Check: rerunning 4 May 2025 reproduced the earlier research result (Kedem basin mean 12.2 mm, David 11.4 mm over 24 h).

## Thresholds (literature-based starting values, decided 3 Dec 2026)

Basis (literature review, 3 Dec 2026): in the desert, rocky slopes run off from a few mm and flow is intensity-driven (Yair; Negev studies); in the semi-arid northern Negev about 7 mm per event; in Mediterranean basins, rain depth plus season wetness control flow, with about 230 mm of season rain before streams start (Dalia/Taninim). Land cover (forest, urban) has no usable numbers and is not used.

Each basin has a climate zone (`src/zones.json`), from the mean seasonal rain of 83 IMS gauges over 2024-25 and 2025-26, spread to basins by distance weighting: desert < 200 mm/yr (57 basins), semi-arid 200–350 (30), Mediterranean > 350 (52). Those two seasons were somewhat below normal (2024-25 was dry), so borderline basins may lean drier.

Yellow/red thresholds, corrected basin mean rain in mm:

| Zone | 1 h | 6 h | 24 h | 72 h |
|---|---|---|---|---|
| Desert | 1/3 | 2/5 | 2/6 | 3/8 |
| Semi-arid | 1.5/4 | 3/8 | 4/10 | 6/15 |
| Mediterranean | 3/8 | 5/12 | 10/25 | 15/35 |

Calibrated 3 Dec 2026 against Amir's list of streams that flowed on 2 Dec 2026 (corrected peak basin means): Sorek upper 31 mm/24h; Prat 15, Og 13, Kidron 9, Qumran 6; Ashalim 21, Admon 20, Tze'elim 8, upper Besor 8.5, lower Zin/North Arava 7; upper Zin and Ashosh flowed at only 2.7 mm basin mean (large desert basins dilute local cells). Thresholds set so every listed stream is at least yellow. One storm, flow-only list (no false-alarm check), almost no Mediterranean data: refine with more events.

Season wetness (REMOVED 3 Dec 2026 at Amir's request; code kept, `wet()` returns 1; season total still computed and shown in popups): season rain since 1 October per basin, from the corrected radar. Thresholds ×2 below 100 mm, easing linearly to ×1 at 230 mm. The total was back-calculated for 1 Oct to 2 Dec 2026 (`src/season_seed.json`) and is then kept as a running daily total in the Actions radar cache (`.cache/radar/season.json`); if that cache is lost, the job falls back to the seed and catches up 3 days per run. Set in `docs/index.html` (`TH`, `wet()`).

Rain-layer color scale (mm): 1, 3, 5, 10, 20, 35, 60; areas below 1 mm are transparent.

## Files

```
.github/workflows/update.yml   GitHub Actions: build data + deploy Pages (runs on dispatch, push, and a cron that does not fire)
src/radar.py                   download, decode, accumulate, basin rasterizing, heat images
src/update.py                  computes 6/24/72 h data and writes docs/data/
src/basins.geojson             full-resolution IMS basins (used for computation)
docs/index.html                the map page (Hebrew, RTL, phone layout)
docs/basins.json, streams.json simplified basins and streams for the map
docs/vendor/                   Leaflet 1.9.4 (bundled, no external CDN)
docs/data/                     generated on each run, not in git
```

## Operating it

- **Refresh now:** GitHub → Actions → Update map → Run workflow. Or "Test run" in cron-job.org.
- **Timer stopped?** Check the job's history in cron-job.org. A 401/403 response usually means the token expired or was revoked.
- **Token renewal:** the fine-grained token `map-timer` expires about 2 December 2027. Create a new one with the same scope (repository `stream-flow-israel` only, permission Actions: Read and write), then replace the value in the cron-job.org job's `Authorization: Bearer …` header.
- **Change thresholds or look:** edit `docs/index.html` and push; each push redeploys.

## Open items

- **Station data:** the IMS station API (`api.ims.gov.il`) is still blocked in the Claude cloud environment STREAM. It needs to be added under Allowed domains, and the IMS API token stored there as a secret (`IMS_TOKEN`), never pasted in chat.
- **Calibrated thresholds:** replace the provisional thresholds per basin or region using the corrected rain and known flow events.
- **GitHub schedule:** the cron in `update.yml` never fired. It's harmless to leave; if it ever starts working, updates would just run twice.
