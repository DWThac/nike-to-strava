# 👟 Nike Run Club → Strava

> Bulk-import your entire Nike Run Club history into Strava.

Nike doesn't offer a data export and has no public API. This tool uses the same private JSON API the Nike app uses — you grab a bearer token from your logged-in browser session, the script pages through your activities, converts each one to a GPX file (preserving GPS, elevation, and heart rate), and uploads to Strava.

---

## Setup

### 1. Install dependencies
```bash
pip3 install -r requirements.txt
```

### 2. Connect Strava
```bash
python3 setup_strava.py
```
Create a Strava app at https://www.strava.com/settings/api (Authorization Callback Domain: `localhost`), paste the Client ID and Secret, then authorize in the browser.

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

### Preview before uploading
```bash
python3 sync_nrc.py --dry-run
```

### Test with a small batch
```bash
python3 sync_nrc.py --limit 3
```

### Upload everything
```bash
python3 sync_nrc.py
```

### Only activities since a date
```bash
python3 sync_nrc.py --since 2023-01-01
```

### Resume after rate-limit / token-expiry
Just re-run the same command. `synced.db` records what's done and the script skips it.

---

## What gets uploaded

- **Outdoor runs with GPS**: full GPX with track points, timestamps, elevation, and heart rate (when available).
- **Indoor / treadmill runs (no GPS)**: skipped by default. Pass `--include-indoor` if you want them logged (note: GPX can't represent a treadmill run perfectly — Strava will get the time/date but no distance trace).

---

## Files

| File | Purpose |
|---|---|
| `sync_nrc.py` | Main sync script |
| `setup_strava.py` | Strava OAuth setup |
| `setup_nike.py` | Capture Nike bearer token |
| `requirements.txt` | Python dependencies |
| `.env` | Strava + Nike credentials *(gitignored)* |
| `synced.db` | Upload history *(gitignored)* |

---

## Caveats

- Nike's API is private and undocumented. If they change endpoints, this script breaks.
- The bearer token expires; this is a one-shot historical migration, not a daemon.
- Strava enforces 100 uploads / 15min, 1,000 / day. The script stops cleanly on rate limits and resumes on next run.
