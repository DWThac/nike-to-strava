#!/usr/bin/env python3
"""
Capture your Nike Run Club bearer token.

Nike has no public OAuth flow for third parties, so you'll need to extract
the bearer token from your already-logged-in browser session. This is the
same approach used by every NRC exporter tool.

How to get the token:
  1. Open https://www.nike.com in your browser and log in.
  2. Open https://www.nike.com/member/inbox in the same tab.
  3. Open DevTools (F12 / Cmd+Opt+I) → Network tab.
  4. Reload the page. In the Network filter, type: api.nike.com
  5. Click any request to api.nike.com → Headers → Request Headers.
  6. Find the "Authorization" header — the value looks like:
       Bearer eyJhbGciOi.....
     Copy ONLY the long string after "Bearer " (don't include the word "Bearer").

The token typically expires after ~1 hour. If your sync is interrupted,
just re-run setup_nike.py with a fresh token and continue.
"""

from pathlib import Path

import requests

ENV_FILE = Path(__file__).parent / ".env"


def write_env(values: dict):
    existing = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text().splitlines():
            if "=" in line and not line.startswith("#"):
                k, _, v = line.partition("=")
                existing[k.strip()] = v.strip()
    existing.update(values)
    ENV_FILE.write_text("\n".join(f"{k}={v}" for k, v in existing.items()) + "\n")


def main():
    print(__doc__)
    token = input("Paste your Nike bearer token here: ").strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    if not token or len(token) < 50:
        raise SystemExit("That doesn't look like a valid token.")

    # Validate
    print("\nValidating token...")
    r = requests.get(
        "https://api.nike.com/sport/v3/me/activities/before_id/*?limit=1",
        headers={"Authorization": f"Bearer {token}"},
    )
    if r.status_code == 401:
        raise SystemExit("Token rejected (401). Make sure you copied it from a logged-in nike.com session.")
    r.raise_for_status()
    data = r.json()
    sample = (data.get("activities") or [{}])[0]
    print(f"  Token works.")
    if sample:
        print(f"  Most recent activity: {sample.get('start_epoch_ms', '?')}  type={sample.get('type', '?')}")

    write_env({"NIKE_BEARER_TOKEN": token})
    print(f"\nSaved to {ENV_FILE}")
    print("\nDone. Now run:  python3 sync_nrc.py --dry-run")


if __name__ == "__main__":
    main()
