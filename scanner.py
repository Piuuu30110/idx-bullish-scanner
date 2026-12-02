import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, time as dt_time
from zoneinfo import ZoneInfo

import pandas as pd
import requests
import yfinance as yf

WIB = ZoneInfo("Asia/Jakarta")
MAX_WORKERS = 4
IDX_LIST_URL = "https://www.idx.co.id/primary/ListedCompany/GetListedCompanyJson"


def fetch_idx_tickers():
    """Fetch the current listed-company universe directly from IDX."""
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; IDX-Bullish-Scanner/1.0)",
        "Accept": "application/json, text/plain, */*",
        "Referer": "https://www.idx.co.id/",
    }
    last_error = None
    for attempt in range(3):
        try:
            response = requests.get(IDX_LIST_URL, headers=headers, timeout=30)
            response.raise_for_status()
            payload = response.json()
            if isinstance(payload, dict):
                payload = payload.get("data") or payload.get("Data")
            if not isinstance(payload, list):
                raise ValueError("IDX response is not a list")

            tickers = set()
            for item in payload:
                if not isinstance(item, dict):
                    continue
                code = str(item.get("KodeEmiten") or "").strip().upper()
                # Common shares use four-letter IDX codes; ignore empty/non-stock rows.
                if len(code) == 4 and code.isalpha():
                    tickers.add(f"{code}.JK")

            if len(tickers) < 500:
                raise ValueError(f"IDX returned only {len(tickers)} valid tickers; refusing partial universe")
            return sorted(tickers)
        except Exception as exc:
            last_error = exc
            time.sleep(3 * (attempt + 1))

    raise RuntimeError(f"Unable to retrieve a complete IDX ticker universe: {last_error}")


def calc_indicators(df):
    df = df.copy().dropna()
    close, high, low = df["Close"], df["High"], df["Low"]

    df["EMA20"] = close.ewm(span=20, adjust=False).mean()

    ema_fast = close.ewm(span=10, adjust=False).mean()
    ema_slow = close.ewm(span=20, adjust=False).mean()
    df["MACD"] = ema_fast - ema_slow
    df["Signal"] = df["MACD"].ewm(span=7, adjust=False).mean()

    prev_close = close.shift(1)
    tr = pd.concat([
        high - low,
        (high - prev_close).abs(),
        (low - prev_close).abs()
    ], axis=1).max(axis=1)

    atr = tr.ewm(alpha=1/2, adjust=False, min_periods=2).mean()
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

        prev_dir = direction.iloc[i-1]

        if prev_dir:
            lower.iloc[i] = max(lower.iloc[i], lower.iloc[i-1])
        else:
            upper.iloc[i] = min(upper.iloc[i], upper.iloc[i-1])

        if close.iloc[i] > upper.iloc[i-1]:
            direction.iloc[i] = True
        elif close.iloc[i] < lower.iloc[i-1]:
            direction.iloc[i] = False
        else:
            direction.iloc[i] = prev_dir

        st.iloc[i] = lower.iloc[i] if direction.iloc[i] else upper.iloc[i]

    df["Supertrend"] = st
    df["ST_Bullish"] = direction
    return df


def scan_ticker(ticker):
    for attempt in range(3):
        try:
            df = yf.download(
                ticker, period="6mo", interval="1d",
                auto_adjust=False, progress=False, threads=False,
                timeout=20
            )
            if df is not None and not df.empty:
                break
            time.sleep(2 * (attempt + 1))
        except Exception:
            time.sleep(3 * (attempt + 1))
    else:
        return None, "Download failed"

    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)

    required = ["Open", "High", "Low", "Close", "Volume"]
    if not all(c in df.columns for c in required):
        return None, "Missing OHLCV columns"

    df = df[required].dropna()
    if len(df) < 40:
        return None, "Insufficient history / no active quote"

    now = datetime.now(WIB)
    latest_date = df.index[-1].date()
    if latest_date == now.date() and now.time() < dt_time(17, 30):
        df = df.iloc[:-1]

    if len(df) < 40:
        return None, "Insufficient completed candles"

    df = calc_indicators(df)
    if len(df) < 4:
        return None, "Insufficient indicator history"

    last = df.iloc[-1]
    prev = df.iloc[-2]

    cross_recent = False
    for i in range(len(df)-3, len(df)):
        if i <= 0:
            continue
        a = df["MACD"].iloc[i-1] - df["Signal"].iloc[i-1]
        b = df["MACD"].iloc[i] - df["Signal"].iloc[i]
        if a <= 0 and b > 0:
            cross_recent = True

    ema_up = last["EMA20"] > prev["EMA20"]
    macd_bull = last["MACD"] > last["Signal"]
    st_bull = bool(last["ST_Bullish"]) and last["Close"] > last["Supertrend"]
    price_above_ema = last["Close"] > last["EMA20"]

    strong = price_above_ema and ema_up and macd_bull and cross_recent and st_bull
    late = price_above_ema and ema_up and macd_bull and st_bull and not cross_recent

    status = "STRONG BULLISH SETUP" if strong else (
        "BULLISH TREND — LATE SIGNAL" if late else "NOT QUALIFIED"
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
        "status": status
    }
    return result, None


def main():
    now = datetime.now(WIB)
    tickers = fetch_idx_tickers()
    print(f"IDX universe loaded: {len(tickers)} listed-company tickers")

    results, errors = [], []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {executor.submit(scan_ticker, ticker): ticker for ticker in tickers}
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
                print(f"Progress: {i}/{len(tickers)} | success {len(results)} | failed {len(errors)}")

    success_rate = len(results) / max(len(tickers), 1)
    if success_rate < 0.50:
        print("ERROR: less than 50% fetched. Keeping old results.")
        raise SystemExit(1)

    results.sort(key=lambda x: (
        x["status"] == "STRONG BULLISH SETUP",
        x["macd_cross_recent"],
        x["change_pct"]
    ), reverse=True)

    output = {
        "updated_at": now.isoformat(),
        "market_data_date": max([r["date"] for r in results], default=""),
        "universe_source": "IDX official listed-company master",
        "universe_fetched_at": now.isoformat(),
        "universe_count": len(tickers),
        "total_tickers": len(tickers),
        "successful": len(results),
        "failed": len(errors),
        "strong_bullish": sum(r["status"] == "STRONG BULLISH SETUP" for r in results),
        "late_signal": sum(r["status"] == "BULLISH TREND — LATE SIGNAL" for r in results),
        "results": results,
        "errors": errors
    }

    with open("results.json", "w", encoding="utf-8") as f:
        json.dump(output, f, indent=2, ensure_ascii=False)

    print("Scan complete:", output["strong_bullish"], "bullish stocks")


if __name__ == "__main__":
    main()
