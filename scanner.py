import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, time as dt_time
from zoneinfo import ZoneInfo

import pandas as pd
import requests

WIB = ZoneInfo("Asia/Jakarta")
MAX_WORKERS = 2
TICKER_FILE = "tickers.txt"
API_BASE_URL = "https://stock.arjum.com"
API_KEY = __import__("os").getenv("IDX_EDGE_API_KEY", "").strip()
REQUEST_GAP_SECONDS = 1.2


def fetch_idx_tickers():
    """Read the manually maintained IDX universe from tickers.txt."""
    try:
        with open(TICKER_FILE, "r", encoding="utf-8") as ticker_file:
            raw_lines = ticker_file.read().splitlines()
    except OSError as exc:
        raise RuntimeError(f"Gagal membaca {TICKER_FILE}: {exc}") from exc

    tickers = set()
    invalid_lines = []

    for line_number, raw in enumerate(raw_lines, 1):
        code = raw.strip().upper()
        if not code or code.startswith("#"):
            continue
        if code.endswith(".JK"):
            code = code[:-3]
        if 3 <= len(code) <= 5 and code.isalpha():
            tickers.add(f"{code}.JK")
        else:
            invalid_lines.append(f"{line_number}:{raw}")

    if not tickers:
        raise RuntimeError(f"{TICKER_FILE} kosong atau tidak berisi kode saham valid.")

    if invalid_lines:
        print("Baris ticker diabaikan karena format tidak valid:", ", ".join(invalid_lines[:20]))

    print(f"Daftar saham manual dimuat: {len(tickers)} ticker dari {TICKER_FILE}")
    return sorted(tickers), f"manual file: {TICKER_FILE}"

def calc_indicators(df):
    df = df.copy().dropna()
    close, high, low = df["Close"], df["High"], df["Low"]

    df["EMA20"] = close.ewm(span=20, adjust=False).mean()

    ema_fast = close.ewm(span=10, adjust=False).mean()
    ema_slow = close.ewm(span=20, adjust=False).mean()
    df["MACD"] = ema_fast - ema_slow
    df["Signal"] = df["MACD"].ewm(span=7, adjust=False).mean()

    prev_close = close.shift(1)
    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)

    atr = tr.ewm(alpha=1 / 2, adjust=False, min_periods=2).mean()
    hl2 = (high + low) / 2
    upper = hl2 + atr
    lower = hl2 - atr

    st = pd.Series(index=df.index, dtype=float)
    direction = pd.Series(index=df.index, dtype=bool)

    for i in range(len(df)):
        if i == 0 or pd.isna(atr.iloc[i]):
            st.iloc[i] = upper.iloc[i]
            direction.iloc[i] = False
            continue

        prev_dir = direction.iloc[i - 1]

        if prev_dir:
            lower.iloc[i] = max(lower.iloc[i], lower.iloc[i - 1])
        else:
            upper.iloc[i] = min(upper.iloc[i], upper.iloc[i - 1])

        if close.iloc[i] > upper.iloc[i - 1]:
            direction.iloc[i] = True
        elif close.iloc[i] < lower.iloc[i - 1]:
            direction.iloc[i] = False
        else:
            direction.iloc[i] = prev_dir

        st.iloc[i] = lower.iloc[i] if direction.iloc[i] else upper.iloc[i]

    df["Supertrend"] = st
    df["ST_Bullish"] = direction
    return df


def fetch_history(ticker):
    """Fetch daily OHLCV candles from IDX Edge PRO (one request per ticker)."""
    if not API_KEY:
        raise RuntimeError("GitHub Secret IDX_EDGE_API_KEY belum tersedia.")

    code = ticker.replace(".JK", "").strip().upper()
    # Small delay reduces burst pressure on the free API tier.
    time.sleep(REQUEST_GAP_SECONDS)
    response = requests.get(
        f"{API_BASE_URL}/api/history/{code}",
        headers={"X-API-Key": API_KEY, "Accept": "application/json"},
        timeout=30,
    )
    if response.status_code >= 400:
        detail = (response.text or "").replace("\\n", " ").strip()[:180]
        raise requests.HTTPError(
            f"IDX Edge HTTP {response.status_code}: {detail}",
            response=response,
        )
    payload = response.json()

    rows = payload.get("rows") if isinstance(payload, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ValueError("Respons API tidak memiliki rows historis.")

    df = pd.DataFrame(rows)
    required_api = ["date", "open", "high", "low", "close", "volume"]
    if not all(column in df.columns for column in required_api):
        raise ValueError("Kolom tanggal/OHLCV tidak lengkap dari API.")

    df = df[required_api].rename(
        columns={
            "open": "Open",
            "high": "High",
            "low": "Low",
            "close": "Close",
            "volume": "Volume",
        }
    )
    df["Date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.drop(columns=["date"]).set_index("Date")
    for column in ["Open", "High", "Low", "Close", "Volume"]:
        df[column] = pd.to_numeric(df[column], errors="coerce")
    df = df.dropna().sort_index()
    return df


def scan_ticker(ticker):
    try:
        df = fetch_history(ticker)
    except requests.HTTPError as exc:
        status = exc.response.status_code if exc.response is not None else "unknown"
        return None, f"IDX Edge HTTP {status}"
    except Exception as exc:
        return None, f"IDX Edge: {exc}"

    required = ["Open", "High", "Low", "Close", "Volume"]
    if not all(column in df.columns for column in required):
        return None, "Kolom OHLCV tidak lengkap"

    df = df[required].dropna()
    if len(df) < 40:
        return None, "Riwayat data kurang / tidak ada kuotasi aktif"

    now = datetime.now(WIB)
    latest_date = df.index[-1].date()
    if latest_date == now.date() and now.time() < dt_time(17, 30):
        df = df.iloc[:-1]

    if len(df) < 40:
        return None, "Candlestick harian selesai tidak mencukupi"

    df = calc_indicators(df)
    if len(df) < 4:
        return None, "Riwayat indikator tidak mencukupi"

    last = df.iloc[-1]
    prev = df.iloc[-2]

    cross_recent = False
    for i in range(len(df) - 3, len(df)):
        if i <= 0:
            continue
        previous_gap = df["MACD"].iloc[i - 1] - df["Signal"].iloc[i - 1]
        current_gap = df["MACD"].iloc[i] - df["Signal"].iloc[i]
        if previous_gap <= 0 and current_gap > 0:
            cross_recent = True

    ema_up = last["EMA20"] > prev["EMA20"]
    macd_bull = last["MACD"] > last["Signal"]
    st_bull = bool(last["ST_Bullish"]) and last["Close"] > last["Supertrend"]
    price_above_ema = last["Close"] > last["EMA20"]

    strong = price_above_ema and ema_up and macd_bull and cross_recent and st_bull
    late = price_above_ema and ema_up and macd_bull and st_bull and not cross_recent

    status = (
        "STRONG BULLISH SETUP"
        if strong
        else "BULLISH TREND — LATE SIGNAL"
        if late
        else "NOT QUALIFIED"
    )

    result = {
        "ticker": ticker.replace(".JK", ""),
        "date": str(df.index[-1].date()),
        "close": round(float(last["Close"]), 2),
        "change_pct": round(float(df["Close"].pct_change().iloc[-1] * 100), 2),
        "ema20": round(float(last["EMA20"]), 2),
        "macd": round(float(last["MACD"]), 4),
        "signal": round(float(last["Signal"]), 4),
        "supertrend": round(float(last["Supertrend"]), 2),
        "ema_up": bool(ema_up),
        "macd_bullish": bool(macd_bull),
        "macd_cross_recent": bool(cross_recent),
        "supertrend_bullish": bool(st_bull),
        "status": status,
    }
    return result, None


def main():
    now = datetime.now(WIB)
    tickers, universe_source = fetch_idx_tickers()
    # Optional small-universe override for safe validation; normal daily scans use all tickers.txt.
    import os
    selected = os.getenv("SCAN_TICKERS", "").strip()
    if selected:
        requested = {item.strip().upper().replace(".JK", "") for item in selected.split(",") if item.strip()}
        tickers = [ticker for ticker in tickers if ticker.replace(".JK", "") in requested]
        if not tickers:
            raise RuntimeError("SCAN_TICKERS tidak cocok dengan ticker di tickers.txt.")
        universe_source = f"test subset: {selected}"
    if not API_KEY:
        raise RuntimeError("GitHub Secret IDX_EDGE_API_KEY belum tersedia.")
    print(f"Universe dimuat: {len(tickers)} ticker dari {universe_source}")

    import os
    retry_failed_only = os.getenv("RETRY_FAILED_ONLY", "").strip().lower() in ("1", "true", "yes")
    previous_results = {}
    if retry_failed_only:
        try:
            with open("results.json", "r", encoding="utf-8") as previous_file:
                previous_output = json.load(previous_file)
            previous_results = {
                item["ticker"]: item for item in previous_output.get("results", [])
                if isinstance(item, dict) and item.get("ticker")
            }
            failed_before = [
                item.get("ticker", "").strip().upper()
                for item in previous_output.get("errors", [])
                if isinstance(item, dict) and item.get("ticker")
            ]
            failed_before = [ticker if ticker.endswith(".JK") else f"{ticker}.JK" for ticker in failed_before]
            if not failed_before:
                raise RuntimeError("Tidak ada ticker gagal pada results.json untuk diulang.")
            tickers = sorted(set(failed_before))
            universe_source = f"retry failed only: {len(tickers)} ticker"
            print(f"Mode retry aktif: hanya {len(tickers)} ticker yang sebelumnya gagal.")
        except (OSError, json.JSONDecodeError) as exc:
            raise RuntimeError(f"Gagal membaca hasil sebelumnya untuk retry: {exc}") from exc

    results, errors = [], []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {
            executor.submit(scan_ticker, ticker): ticker for ticker in tickers
        }
        for i, future in enumerate(as_completed(futures), 1):
            ticker = futures[future]
            try:
                result, error = future.result()
            except Exception as exc:
                result, error = None, f"Unexpected error: {exc}"

            if result:
                results.append(result)
            else:
                errors.append({"ticker": ticker, "error": error})

            if i % 50 == 0 or i == len(tickers):
                print(
                    f"Progress: {i}/{len(tickers)} | "
                    f"berhasil {len(results)} | gagal {len(errors)}"
                )

    if retry_failed_only:
        # Preserve earlier successful scans; replace only tickers retried successfully.
        merged = dict(previous_results)
        for item in results:
            merged[item["ticker"]] = item
        results = list(merged.values())
        # Keep only the prior failures that still failed during this retry.
        still_failed = {item["ticker"]: item for item in errors}
        errors = list(still_failed.values())
        output_universe_count = int(previous_output.get("universe_count", len(results) + len(errors)))
        output_total_tickers = int(previous_output.get("total_tickers", output_universe_count))
    else:
        output_universe_count = len(tickers)
        output_total_tickers = len(tickers)

    success_rate = len(results) / max(len(results) + len(errors), 1)
    if success_rate < 0.50:
        print("ERROR: kurang dari 50% data berhasil. Hasil lama dipertahankan.")
        raise SystemExit(1)

    results.sort(
        key=lambda item: (
            item["status"] == "STRONG BULLISH SETUP",
            item["macd_cross_recent"],
            item["change_pct"],
        ),
        reverse=True,
    )

    output = {
        "updated_at": now.isoformat(),
        "market_data_date": max((item["date"] for item in results), default=""),
        "universe_source": universe_source,
        "universe_fetched_at": now.isoformat(),
        "universe_count": output_universe_count,
        "total_tickers": output_total_tickers,
        "successful": len(results),
        "failed": len(errors),
        "strong_bullish": sum(
            item["status"] == "STRONG BULLISH SETUP" for item in results
        ),
        "late_signal": sum(
            item["status"] == "BULLISH TREND — LATE SIGNAL" for item in results
        ),
        "results": results,
        "errors": errors,
    }

    with open("results.json", "w", encoding="utf-8") as output_file:
        json.dump(output, output_file, indent=2, ensure_ascii=False)

    print("Scan selesai:", output["strong_bullish"], "saham bullish")


if __name__ == "__main__":
    main()
    
