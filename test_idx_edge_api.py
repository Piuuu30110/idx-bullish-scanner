import json
import os
import sys
import requests

BASE_URL = "https://stock.arjum.com"
TICKERS = ["BBCA", "BBRI", "BMRI", "TLKM", "ASII"]
API_KEY = os.getenv("IDX_EDGE_API_KEY", "").strip()

if not API_KEY:
    print("ERROR: GitHub Secret IDX_EDGE_API_KEY belum tersedia.")
    sys.exit(1)

headers = {
    "X-API-Key": API_KEY,
    "Accept": "application/json",
}

success = 0
for ticker in TICKERS:
    url = f"{BASE_URL}/api/history/{ticker}"
    try:
        response = requests.get(url, headers=headers, timeout=30)
        print(f"\n=== {ticker}: HTTP {response.status_code} ===")
        if response.status_code != 200:
            print("Request gagal; body:", response.text[:500])
            continue

        try:
            payload = response.json()
        except ValueError:
            print("ERROR: respons bukan JSON.")
            continue

        if isinstance(payload, dict):
            print("Top-level keys:", list(payload.keys()))
            data = payload.get("data", payload)
        else:
            data = payload

        rows = None
        if isinstance(payload, dict) and isinstance(payload.get("rows"), list):
            rows = payload["rows"]
            print("Array field: rows")
        elif isinstance(data, list):
            rows = data
        elif isinstance(data, dict):
            for key in ("rows", "items", "history", "candles", "results", "data"):
                if isinstance(data.get(key), list):
                    rows = data[key]
                    print("Array field:", key)
                    break

        if rows is None:
            print("Struktur data belum dikenali. Contoh respons:", json.dumps(payload, ensure_ascii=False)[:1000])
            continue

        print("Jumlah bar:", len(rows))
        if rows:
            print("Kolom bar pertama:", list(rows[0].keys()) if isinstance(rows[0], dict) else type(rows[0]).__name__)
            print("Contoh bar terakhir:", json.dumps(rows[-1], ensure_ascii=False)[:500])
            success += 1
        else:
            print("Tidak ada data historis.")
    except requests.RequestException as exc:
        print(f"ERROR koneksi: {exc}")

print(f"\nRingkasan: {success}/{len(TICKERS)} ticker mengembalikan bar data.")
if success != len(TICKERS):
    sys.exit(1)
