import json
import os
import sys
from datetime import date, timedelta

import pandas as pd
import requests

BASE_URL = "https://stock.arjum.com"
TICKERS = ["BBCA", "BBRI", "BMRI", "TLKM", "ASII"]
API_KEY = os.getenv("IDX_EDGE_API_KEY", "").strip()
MAX_STALE_CALENDAR_DAYS = 10

if not API_KEY:
    print("ERROR: GitHub Secret IDX_EDGE_API_KEY belum tersedia.")
    sys.exit(1)

headers = {
    "X-API-Key": API_KEY,
    "Accept": "application/json",
}

success = 0
fresh = 0
today = date.today()
freshness_cutoff = today - timedelta(days=MAX_STALE_CALENDAR_DAYS)

for ticker in TICKERS:
    url = f"{BASE_URL}/api/history/{ticker}"
    try:
        response = requests.get(url, headers=headers, timeout=30)
        print(f"\n=== {ticker}: HTTP {response.status_code} ===")
        response.raise_for_status()
        payload = response.json()

        rows = payload.get("rows") if isinstance(payload, dict) else None
        if not isinstance(rows, list) or not rows:
            print("ERROR: respons tidak memiliki array rows berisi data.")
            continue

        frame = pd.DataFrame(rows)
        if "date" not in frame.columns:
            print("ERROR: respons tidak memiliki kolom date.")
            continue

        dates = pd.to_datetime(frame["date"], errors="coerce").dropna()
        if dates.empty:
            print("ERROR: tidak ada tanggal candle yang valid.")
            continue

        oldest = dates.min().date()
        latest = dates.max().date()
        print(f"Jumlah bar: {len(rows)}")
        print(f"Rentang tanggal data: {oldest} sampai {latest}")

        if latest < freshness_cutoff:
            print(
                f"STALE DATA: candle terbaru lebih lama dari "
                f"{MAX_STALE_CALENDAR_DAYS} hari kalender "
                f"(batas minimal {freshness_cutoff})."
            )
            continue

        required = {"open", "high", "low", "close", "volume"}
        missing = required.difference(frame.columns)
        if missing:
            print("ERROR: kolom OHLCV hilang:", ", ".join(sorted(missing)))
            continue

        print("Data OHLCV dan tanggal terbaru lolos pemeriksaan.")
        success += 1
        fresh += 1

    except (requests.RequestException, ValueError, TypeError) as exc:
        print(f"ERROR: {exc}")

print(
    f"\nRingkasan: {fresh}/{len(TICKERS)} ticker memiliki data "
    f"OHLCV valid dan cukup baru (batas {MAX_STALE_CALENDAR_DAYS} hari)."
)
if fresh != len(TICKERS):
    sys.exit(1)
