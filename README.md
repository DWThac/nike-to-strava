# 👟 Nike Run Club → Strava

> Bulk-import your entire Nike Run Club history into Strava.

![Python](https://img.shields.io/badge/python-3.8%2B-blue?logo=python&logoColor=white)
![License](https://img.shields.io/badge/license-MIT-green)
![Platform](https://img.shields.io/badge/platform-macOS%20%7C%20Linux%20%7C%20Windows-lightgrey)

---

## Why this exists

Nike doesn't offer a data export and has no public API. This tool uses the same private JSON API the Nike app uses — you grab a bearer token from your logged-in browser session, the script pages through your activities, converts each one to a GPX file (preserving GPS, elevation, and heart rate), and uploads them straight to Strava.

It's designed as a **one-time historical migration tool**.

---

## Features

- ✅ Pulls directly from Nike's private JSON API 
- ✅ Generates fully compliant Strava GPX files on the fly
- ✅ Preserves GPS, elevation, and heart rate data
- ✅ Skips duplicates intelligently — both via a local database and Strava's own duplicate detection
- ✅ Resumable — safely re-run after hitting Strava's rate limits or Nike token expiry; already-uploaded activities are skipped
- ✅ Dry-run mode — preview what will be uploaded before committing
- ✅ Date filtering — sync only runs after a certain date
- ✅ Handles Strava's rate limits gracefully (100 uploads / 15 min, 1,000 / day)

---

## Setup

### 1. Install dependencies

```bash
pip3 install -r requirements.txt
```

### 2. Connect your Strava account

```bash
python3 setup_strava.py
```

This will:
- Ask for your Strava API **Client ID** and **Client Secret**
  *(create a free app at [strava.com/settings/api](https://www.strava.com/settings/api) — set Authorization Callback Domain to `localhost`)*
- Open your browser for Strava authorization
- Save your credentials to `.env`

### 3. Grab your Nike bearer token

```bash
python3 setup_nike.py
```

Follow the on-screen instructions. In short:
1. Log into [nike.com](https://www.nike.com) in your browser.
2. Open DevTools → Network tab → filter for `api.nike.com`.
3. Click any request → Headers → copy the `Authorization` value (the part after `Bearer `).
4. Paste it into the prompt.

> **The Nike token expires after ~1 hour.** If your sync gets interrupted, just re-run `setup_nike.py` with a fresh token and resume.

---

## Usage

### Preview before uploading (no changes made)

```bash
python3 sync_nrc.py --dry-run
```

### Test with a small batch first

```bash
python3 sync_nrc.py --limit 3
```

### Upload everything

```bash
python3 sync_nrc.py
```

### Only upload activities since a date

```bash
python3 sync_nrc.py --since 2023-01-01
```

### Re-run after hitting Strava's rate limit or Nike token expiry

Just run the same command again — `synced.db` tracks what's already been uploaded and skips it automatically.

---

## How it works

```
Nike Run Club Account
        │
        ▼
   Nike JSON API             ←  Pages through activity metadata
        │
        ▼
 Nike Detail Endpoint        ←  Downloads raw GPS/HR breadcrumbs for each run
        │
        ▼
    GPX Builder              ←  Generates a .gpx XML file in memory
        │
        ▼
  Strava API upload          ←  POST /api/v3/uploads with GPX file
        │
        ▼
     synced.db               ←  records Nike ID → Strava ID so re-runs skip duplicates
```

---

## What gets uploaded

- **Outdoor runs with GPS**: full GPX with track points, timestamps, elevation, and heart rate (when available).
- **Indoor / treadmill runs (no GPS)**: skipped by default. Pass `--include-indoor` if you want them logged (note: GPX can't represent a treadmill run perfectly — Strava will get the time/date but no distance trace).

---

## Rate limits & Caveats

- **Nike API**: Private and undocumented. If they change endpoints, this script breaks. The bearer token expires; this is a one-shot historical migration, not a daemon.
- **Strava limits**: 100 uploads per 15 minutes, 1,000 uploads per day. The script stops cleanly on rate limits and resumes on next run.

---

## Project files

| File | Purpose |
|---|---|
| `sync_nrc.py` | Main sync script |
| `setup_strava.py` | Interactive Strava OAuth setup |
| `setup_nike.py` | Capture Nike bearer token |
| `requirements.txt` | Python dependencies |
| `.env` | Strava + Nike credentials *(gitignored)* |
| `synced.db` | Upload history database *(gitignored)* |

---

## License

MIT — do whatever you like with it.
